"""Room management: one Game + AI orchestrator + live WebSocket connections."""
from __future__ import annotations

import asyncio
import logging
import os
import random
import time
from typing import Awaitable, Callable, Optional

from fastapi import WebSocket

from .ai import AIOrchestrator
from .engine import Game
from .llm import LLMClient
from .models import GameError, Phase, Timings
from .store import Store, make_store

log = logging.getLogger("mafia.room")

TICK = 0.25
AI_TICK = 0.5
IDLE_TTL = 60 * 60 * 3  # drop rooms nobody touched for 3 hours
PERSIST_EVERY = 1.0  # seconds between database saves (only when something changed)


class Room:
    def __init__(self, game: Game, llm: Optional[LLMClient], pace: float, store: Optional[Store] = None):
        self.game = game
        self.store = store or Store()
        self.saved_version = -1
        self._save_lock = asyncio.Lock()
        self.ai = AIOrchestrator(game, llm=llm, pace=pace, typing=True)
        self.sockets: dict[str, set[WebSocket]] = {}
        self.last_sent = -1
        self.last_activity = time.time()
        self._tasks: list[asyncio.Task] = []
        self.closed = False
        self.on_close: Optional[Callable[["Room"], Awaitable[None]]] = None  # set by GameManager

    # ---------------------------------------------------------- lifecycle
    def start(self) -> None:
        self._tasks = [
            asyncio.create_task(self._game_loop()),
            asyncio.create_task(self._ai_loop()),
            asyncio.create_task(self._persist_loop()),
        ]

    def stop(self) -> None:
        for t in self._tasks:
            t.cancel()
        self.ai.cancel()  # agents still "typing" must not post into a closed room

    async def _game_loop(self) -> None:
        while True:
            try:
                self.game.tick()
                await self.flush()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("game loop error")
            await asyncio.sleep(TICK)

    async def _ai_loop(self) -> None:
        while True:
            try:
                await self.ai.step()
                await self.flush()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("ai loop error")
            await asyncio.sleep(AI_TICK)

    async def _persist_loop(self) -> None:
        while True:
            await asyncio.sleep(PERSIST_EVERY)
            try:
                await self.persist()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("persist loop error")

    async def persist(self, force: bool = False) -> None:
        """Save the game if it changed (no-op without a database). Never raises into the game."""
        if not self.store.enabled:
            return
        async with self._save_lock:
            if not force and self.game.version == self.saved_version:
                return
            version = self.game.version
            snapshot = self.game.to_snapshot()  # built on the event loop thread = consistent
            try:
                await asyncio.to_thread(self.store.save, snapshot)
                self.saved_version = version
            except Exception:
                log.exception("could not save game %s (will retry)", self.game.id)

    # ---------------------------------------------------------- transport
    async def connect(self, pid: str, ws: WebSocket) -> None:
        self.sockets.setdefault(pid, set()).add(ws)
        self.game.players[pid].connected = True
        self.game._bump()
        self.last_activity = time.time()
        await self.flush(force=True)

    async def disconnect(self, pid: str, ws: WebSocket) -> None:
        conns = self.sockets.get(pid, set())
        conns.discard(ws)
        if not conns:
            self.sockets.pop(pid, None)
            if pid in self.game.players:
                self.game.players[pid].connected = False
                self.game._bump()
        await self.flush()

    async def flush(self, force: bool = False) -> None:
        """Push each connected player their own filtered view when state changed."""
        if not force and self.game.version == self.last_sent:
            return
        self.last_sent = self.game.version
        for pid, conns in list(self.sockets.items()):
            payload = {"type": "state", "state": self.game.view_for(pid)}
            for ws in list(conns):
                try:
                    await ws.send_json(payload)
                except Exception:
                    conns.discard(ws)

    async def close(self, message: str) -> None:
        """Shut the room down: tell every player, drop their sockets, stop the loops."""
        if self.closed:
            return
        self.closed = True
        self.stop()
        payload = {"type": "stopped", "message": message}
        for conns in list(self.sockets.values()):
            for ws in list(conns):
                try:
                    await ws.send_json(payload)
                    await ws.close(code=4402)
                except Exception:
                    pass  # that player is already gone
        self.sockets.clear()
        if self.on_close:
            await self.on_close(self)

    async def handle(self, pid: str, data: dict) -> None:
        """Dispatch a client action. Raises GameError for rule violations."""
        g = self.game
        self.last_activity = time.time()
        kind = data.get("type")
        if kind == "stop":
            g._require_host(pid)
            await self.close("The host stopped the game. Create or join a new game to play again.")
            return
        if self.closed:
            return
        if kind == "chat":
            g.post_group(pid, str(data.get("text", "")))
        elif kind == "dm":
            g.post_dm(pid, str(data.get("to", "")), str(data.get("text", "")))
        elif kind == "vote":
            g.cast_vote(pid, str(data.get("target", "")))
        elif kind == "night":
            g.night_action(pid, str(data.get("target", "")))
        elif kind == "ready":
            g.set_ready(pid, bool(data.get("ready", True)))
        elif kind == "ack_role":
            g.ack_role(pid)
        elif kind == "invite_ai":
            g.fill_with_ai(pid)
        elif kind == "clear_ai":
            g.clear_ai(pid)
        elif kind == "start":
            g.start(pid)
        elif kind == "ping":
            return
        else:
            raise GameError("Unknown action.")
        g.tick()
        await self.flush()


class GameManager:
    def __init__(
        self,
        timings: Optional[Timings] = None,
        llm: Optional[LLMClient] = None,
        pace: Optional[float] = None,
        store: Optional[Store] = None,
    ):
        self.rooms: dict[str, Room] = {}
        self.timings = timings or Timings.from_env()
        self.llm = llm if llm is not None else LLMClient.from_env()
        self.pace = float(os.getenv("MAFIA_AI_PACE", "1.0")) if pace is None else pace
        self._rng = random.Random()
        # An explicit store (tests) is used as-is; otherwise startup() builds one from DATABASE_URL.
        self._auto_store = store is None
        self.store: Store = store or Store()
        self.restore_age = float(os.getenv("MAFIA_RESTORE_HOURS", "6")) * 3600

    # ---------------------------------------------------------- persistence
    async def startup(self) -> int:
        """Connect to the database (if configured) and resume recent games. Returns games restored."""
        if self._auto_store:
            self.store = await asyncio.to_thread(make_store, os.getenv("DATABASE_URL"))
        return await self.restore()

    async def restore(self) -> int:
        if not self.store.enabled:
            return 0
        try:
            snapshots = await asyncio.to_thread(self.store.load_recent, self.restore_age)
        except Exception:
            log.exception("could not load saved games")
            return 0
        restored = 0
        for snap in snapshots:
            if snap["id"] in self.rooms:
                continue
            try:
                game = Game.from_snapshot(snap)
                self.store.prime(snap)
                room = Room(game, self.llm, self.pace, self.store)
                room.on_close = self._discard
                room.saved_version = game.version  # in-memory state == what is in the database
                room.ai.rehydrate()
                self.rooms[game.id] = room
                room.start()
                restored += 1
            except Exception:
                log.exception("could not restore game %s", snap.get("id"))
        if restored:
            log.info("Restored %d saved game(s) from the database", restored)
        return restored

    def _new_id(self) -> str:
        while True:
            gid = f"MAF-{self._rng.randint(0, 999999):06d}"
            if gid not in self.rooms and not self.store.exists(gid):  # codes stay unique across restarts
                return gid

    def create(self, host_name: str):
        self.sweep()
        game = Game(self._new_id(), timings=Timings(**vars(self.timings)))
        try:
            self.store.record_game(game.id)
        except Exception:
            log.exception("could not record game id %s for the counter", game.id)
        host = game.add_human(host_name, host=True)
        room = Room(game, self.llm, self.pace, self.store)
        room.on_close = self._discard
        self.rooms[game.id] = room
        room.start()
        return room, host

    async def _discard(self, room: Room) -> None:
        """A stopped game is removed from memory and from the database (it is not resumed on restart)."""
        self.rooms.pop(room.game.id, None)
        if self.store.enabled:
            try:
                async with room._save_lock:
                    await asyncio.to_thread(self.store.delete, room.game.id)
            except Exception:
                log.exception("could not delete stopped game %s", room.game.id)

    def get(self, game_id: str) -> Optional[Room]:
        return self.rooms.get((game_id or "").strip().upper())

    def join(self, game_id: str, name: str):
        room = self.get(game_id)
        if room is None:
            raise GameError("We couldn't find a game with that code.")
        player = room.game.add_human(name)
        return room, player

    def sweep(self) -> None:
        now = time.time()
        for gid, room in list(self.rooms.items()):
            idle = now - room.last_activity > IDLE_TTL and not room.sockets
            if idle:
                room.stop()
                del self.rooms[gid]

    async def shutdown(self) -> None:
        for room in self.rooms.values():
            room.stop()
        for room in self.rooms.values():  # final save so a clean restart loses nothing
            await room.persist(force=True)
        if self.llm:
            await self.llm.aclose()
        await asyncio.to_thread(self.store.close)
