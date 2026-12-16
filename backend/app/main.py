"""FastAPI entrypoint: REST for create/join, WebSocket for live play, static React build."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .config import load_env

load_env()  # must run before anything reads LLM_* / DATABASE_URL / MAFIA_* settings

from .manager import GameManager  # noqa: E402
from .models import GameError, Phase  # noqa: E402

logging.basicConfig(level=logging.INFO)

manager: GameManager = GameManager()


def _check_websocket_support() -> None:
    """The game is WebSocket-only; warn loudly if uvicorn has no WebSocket backend."""
    import importlib.util

    if not any(importlib.util.find_spec(m) for m in ("websockets", "wsproto")):
        logging.getLogger("uvicorn.error").error(
            "No WebSocket library installed - the game cannot work. "
            "Run: pip install -r requirements.txt   (or: pip install websockets)"
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    _check_websocket_support()
    restored = await manager.startup()
    log = logging.getLogger("uvicorn.error")
    log.info(
        "ai.Mafia ready - database: %s, LLM chat: %s%s",
        manager.store.kind,
        f"on ({manager.llm.model})" if manager.llm else "off (template chat; set LLM_API_KEY to enable)",
        f", resumed {restored} saved game(s)" if restored else "",
    )
    yield
    await manager.shutdown()


app = FastAPI(title="ai.Mafia", lifespan=lifespan)


class NameBody(BaseModel):
    name: str


def _session(room, player) -> dict:
    return {"gameId": room.game.id, "playerId": player.id, "token": player.token}


@app.get("/api/health")
def health() -> dict:
    return {
        "ok": True,
        "games": len(manager.rooms),
        "llm": manager.llm is not None,
        "database": manager.store.kind,
    }


@app.get("/api/stats")
async def stats() -> dict:
    """Public counter: unique Game IDs created so far."""
    return {"games": await asyncio.to_thread(manager.store.game_count)}


@app.post("/api/games")
async def create_game(body: NameBody) -> dict:
    try:
        room, host = manager.create(body.name)
    except GameError as exc:
        raise HTTPException(400, str(exc))
    return _session(room, host)


@app.post("/api/games/{game_id}/join")
async def join_game(game_id: str, body: NameBody) -> dict:
    try:
        room, player = manager.join(game_id, body.name)
    except GameError as exc:
        raise HTTPException(400, str(exc))
    return _session(room, player)


@app.get("/api/games/{game_id}")
def game_info(game_id: str) -> dict:
    room = manager.get(game_id)
    if room is None:
        raise HTTPException(404, "We couldn't find a game with that code.")
    g = room.game
    return {"gameId": g.id, "phase": g.phase.value, "players": len(g.players), "open": g.phase == Phase.LOBBY and len(g.players) < 10}


@app.get("/api/games/{game_id}/summary")
async def game_summary(game_id: str) -> dict:
    """Saved summary of a game. Roles and human/AI identities appear only once the game has ended."""
    if not manager.store.enabled:
        raise HTTPException(404, "Game history needs a database (set DATABASE_URL).")
    summary = await asyncio.to_thread(manager.store.summary, game_id.strip().upper())
    if summary is None:
        raise HTTPException(404, "We couldn't find a saved game with that code.")
    return summary


@app.websocket("/ws/{game_id}")
async def ws_endpoint(ws: WebSocket, game_id: str, pid: str = "", token: str = "") -> None:
    room = manager.get(game_id)
    player = room.game.players.get(pid) if room else None
    if room is None or player is None or not player.is_human or player.token != token:
        await ws.close(code=4401)
        return
    await ws.accept()
    await room.connect(pid, ws)
    try:
        while True:
            data = await ws.receive_json()
            try:
                await room.handle(pid, data if isinstance(data, dict) else {})
            except GameError as exc:
                await ws.send_json({"type": "error", "message": str(exc)})
    except WebSocketDisconnect:
        pass
    except Exception:
        logging.getLogger("mafia.ws").exception("websocket error")
    finally:
        await room.disconnect(pid, ws)


# ---- serve the built React app (production) -------------------------------
DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        target = (DIST / path).resolve()
        if path and target.is_file() and DIST in target.parents:
            return FileResponse(target)
        return FileResponse(DIST / "index.html")

