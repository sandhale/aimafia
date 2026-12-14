"""Server-authoritative Mafia game engine.

All hidden information (roles, night actions, investigations) lives here and is
only ever exposed through :meth:`Game.view_for` (humans) and
:meth:`Game.agent_view` (AI agents), both of which filter by viewer.
"""
from __future__ import annotations

import random
import re
import secrets
import time
from dataclasses import asdict, dataclass, field
from typing import Callable, Optional

from .models import (
    KILL_EMOJI,
    ROLE_DECK,
    TOTAL_PLAYERS,
    GameError,
    Message,
    NightState,
    Phase,
    Player,
    Role,
    Timings,
)

MAX_TEXT = 280
NAME_RE = re.compile(r"^[\w][\w .'\-]{1,15}$", re.UNICODE)
NIGHT_ROLES = (Role.MAFIA, Role.DETECTIVE, Role.DOCTOR)

# (name, personality key) - first nine come from the design doc's AI roster.
AI_ROSTER = [
    ("Alex", "aggressive"),
    ("Sophia", "analytical"),
    ("Jordan", "defensive"),
    ("Emma", "quiet"),
    ("Noah", "persuasive"),
    ("Olivia", "reactive"),
    ("Liam", "strategic"),
    ("Ava", "skeptical"),
    ("Ethan", "unpredictable"),
    ("Maya", "analytical"),
    ("Lucas", "aggressive"),
    ("Zoe", "reactive"),
    ("Kai", "quiet"),
    ("Isla", "persuasive"),
]


@dataclass
class AgentView:
    """Everything an AI agent is allowed to know. Never contains foreign roles."""

    me: str
    name: str
    role: Role
    phase: Phase
    round: int
    players: list  # [{id, name, alive}]
    group: list  # list[Message]
    dms: list  # list[Message] visible to me
    votes: dict
    vote_history: list
    deaths: list
    notebook: list  # my investigation results (detective only)
    night_acted: bool
    seconds_left: float


class Game:
    def __init__(
        self,
        game_id: str,
        timings: Optional[Timings] = None,
        rng: Optional[random.Random] = None,
        clock: Callable[[], float] = time.time,
    ):
        self.id = game_id
        self.timings = timings or Timings()
        self.rng = rng or random.Random()
        self.clock = clock
        self.players: dict[str, Player] = {}
        self.host_id: Optional[str] = None
        self.phase = Phase.LOBBY
        self.round = 0
        self.phase_started = self.clock()
        self.deadline: Optional[float] = None
        self.messages: list[Message] = []
        self._msg_seq = 0
        self.votes: dict[str, str] = {}
        self.vote_history: list[dict] = []
        self.deaths: list[dict] = []
        self.night = NightState()
        self.notebook: dict[str, list[dict]] = {}
        self.winner: Optional[str] = None
        self.version = 0
        self.created_at = self.clock()
        self._recent: dict[str, list[float]] = {}
        # Append-only, server-side audit log (votes, night actions, eliminations...).
        # Persisted to the database; never sent to clients while the game is live.
        self.events: list[dict] = []


    # ------------------------------------------------------------------ utils
    def _bump(self) -> None:
        self.version += 1

    def _event(self, kind: str, **data) -> None:
        self.events.append(
            {"seq": len(self.events) + 1, "ts": self.clock(), "round": self.round, "phase": self.phase.value, "kind": kind, "data": data}
        )

    def _post(self, **kw) -> Message:
        self._msg_seq += 1
        msg = Message(id=self._msg_seq, ts=self.clock(), round=self.round, **kw)
        self.messages.append(msg)
        self._bump()
        return msg

    def _system(self, text: str, kind: str = "system") -> Message:
        return self._post(channel="group", author_id=None, text=text, kind=kind)

    def get(self, pid: str) -> Player:
        p = self.players.get(pid)
        if p is None:
            raise GameError("Unknown player.")
        return p

    def alive_players(self) -> list[Player]:
        return [p for p in self.players.values() if p.alive]

    def alive_humans(self) -> list[Player]:
        return [p for p in self.players.values() if p.alive and p.is_human]

    def humans(self) -> list[Player]:
        return [p for p in self.players.values() if p.is_human]

    def _spectator_speed(self) -> bool:
        return not self.alive_humans()

    @staticmethod
    def _clean(text: str) -> str:
        text = " ".join((text or "").split())
        if not text:
            raise GameError("Message is empty.")
        return text[:MAX_TEXT]

    def _rate_limit(self, pid: str) -> None:
        now = self.clock()
        window = [t for t in self._recent.get(pid, []) if now - t < 10.0]
        if len(window) >= 8:
            raise GameError("Slow down a little 🙂")
        window.append(now)
        self._recent[pid] = window

    # ----------------------------------------------------------------- lobby
    def _validate_name(self, name: str) -> str:
        name = " ".join((name or "").split())
        if not NAME_RE.match(name):
            raise GameError("Pick a display name between 2 and 16 characters.")
        if any(p.name.lower() == name.lower() for p in self.players.values()):
            raise GameError("That name is already taken in this game.")
        return name

    def add_human(self, name: str, host: bool = False) -> Player:
        if self.phase != Phase.LOBBY:
            raise GameError("This game has already started.")
        if len(self.players) >= TOTAL_PLAYERS:
            raise GameError("This game is full.")
        name = self._validate_name(name)
        p = Player(
            id="p" + secrets.token_hex(4),
            name=name,
            is_human=True,
            tone=len(self.players),
            is_host=host,
            token=secrets.token_urlsafe(16),
        )
        self.players[p.id] = p
        if host:
            self.host_id = p.id
        self._bump()
        return p

    def _require_host(self, pid: str) -> None:
        if pid != self.host_id:
            raise GameError("Only the host can do that.")

    def fill_with_ai(self, by: str) -> int:
        """Fill every open seat with an AI agent (host only)."""
        self._require_host(by)
        if self.phase != Phase.LOBBY:
            raise GameError("The roster is locked.")
        taken = {p.name.lower() for p in self.players.values()}
        pool = [r for r in AI_ROSTER if r[0].lower() not in taken]
        added = 0
        while len(self.players) < TOTAL_PLAYERS and pool:
            name, personality = pool.pop(0)
            p = Player(
                id="a" + secrets.token_hex(4),
                name=name,
                is_human=False,
                tone=len(self.players),
                personality=personality,
            )
            self.players[p.id] = p
            added += 1
        self._retone()
        self._bump()
        return added

    def clear_ai(self, by: str) -> int:
        """Remove AI agents so more friends can join (host only, lobby only)."""
        self._require_host(by)
        if self.phase != Phase.LOBBY:
            raise GameError("The roster is locked.")
        ai_ids = [pid for pid, p in self.players.items() if not p.is_human]
        for pid in ai_ids:
            del self.players[pid]
        self._retone()
        self._bump()
        return len(ai_ids)

    def _retone(self) -> None:
        for i, p in enumerate(self.players.values()):
            p.tone = i

    def start(self, by: str) -> None:
        self._require_host(by)
        if self.phase != Phase.LOBBY:
            raise GameError("The game has already started.")
        if len(self.players) != TOTAL_PLAYERS:
            raise GameError("ai.Mafia needs exactly 10 players. Invite AI agents to fill the seats.")
        deck = list(ROLE_DECK)
        self.rng.shuffle(deck)
        for p, role in zip(self.players.values(), deck):
            p.role = role
        self.round = 0
        self._set_phase(Phase.ROLE_REVEAL, self.timings.role_reveal)
        self._system("🌆 Welcome to Midnight City. Roles have been dealt in secret.", "announce")

    # ---------------------------------------------------------------- phases
    def _set_phase(self, phase: Phase, seconds: Optional[float]) -> None:
        self.phase = phase
        self.phase_started = self.clock()
        self.deadline = self.phase_started + seconds if seconds is not None else None
        self._event("phase", phase=phase.value, seconds=seconds)
        self._bump()

    def _duration(self, normal: float, spectator: float) -> float:
        return spectator if self._spectator_speed() else normal

    def _begin_day(self) -> None:
        self.round += 1
        self.votes = {}
        for p in self.players.values():
            p.ready_to_vote = False
        self._set_phase(Phase.DAY, self._duration(self.timings.day, self.timings.spectator_day))
        self._system(f"☀️ Day {self.round} - the town square is open. Who is the Mafia?", "announce")

    def _begin_voting(self) -> None:
        self.votes = {}
        self._set_phase(Phase.VOTING, self._duration(self.timings.vote, self.timings.spectator_vote))
        self._system("🗳️ Time to vote! Each living player gets one vote.", "announce")

    def _begin_night(self) -> None:
        self.night = NightState()
        self._set_phase(Phase.NIGHT, self._duration(self.timings.night, self.timings.spectator_night))
        self._system("🌙 Night falls. The city goes quiet...", "announce")

    def _night_actors(self) -> list[Player]:
        return [p for p in self.alive_players() if p.role in NIGHT_ROLES]

    def tick(self) -> bool:
        """Advance timers/phases. Returns True if anything changed."""
        changed = False
        while self._advance():
            changed = True
        return changed

    def _advance(self) -> bool:
        now = self.clock()
        timed_out = self.deadline is not None and now >= self.deadline
        if self.phase == Phase.ROLE_REVEAL:
            humans = self.humans()
            if timed_out or all(p.ack_role for p in humans):
                self._begin_day()
                return True
        elif self.phase == Phase.DAY:
            humans = self.alive_humans()
            if timed_out or (humans and all(p.ready_to_vote for p in humans)):
                self._begin_voting()
                return True
        elif self.phase == Phase.VOTING:
            alive = self.alive_players()
            if timed_out or all(p.id in self.votes for p in alive):
                self._resolve_vote()
                return True
        elif self.phase == Phase.NIGHT:
            elapsed = now - self.phase_started
            actors = self._night_actors()
            done = all(p.id in self.night.acted for p in actors)
            early = self.timings.night_min is not None and done and elapsed >= self.timings.night_min
            if timed_out or early:
                self._resolve_night()
                return True
        return False

    # --------------------------------------------------------------- actions
    def ack_role(self, pid: str) -> None:
        p = self.get(pid)
        if self.phase == Phase.ROLE_REVEAL and not p.ack_role:
            p.ack_role = True
            self._bump()

    def set_ready(self, pid: str, ready: bool = True) -> None:
        p = self.get(pid)
        if self.phase != Phase.DAY:
            raise GameError("You can only ask to vote during the day.")
        if not p.alive:
            raise GameError("Spectators can't vote.")
        p.ready_to_vote = ready
        self._bump()

    def post_group(self, pid: str, text: str) -> Message:
        p = self.get(pid)
        if self.phase not in (Phase.DAY, Phase.VOTING):
            raise GameError("The town square is closed right now.")
        if not p.alive:
            raise GameError("Eliminated players can only spectate.")
        text = self._clean(text)
        self._rate_limit(pid)
        return self._post(channel="group", author_id=pid, text=text)

    def post_dm(self, pid: str, to_id: str, text: str) -> Optional[Message]:
        """Send a private message. Returns the delivered message, or None when the
        text was consumed as a secret 💀 kill command."""
        p = self.get(pid)
        q = self.get(to_id)
        if self.phase not in (Phase.DAY, Phase.VOTING, Phase.NIGHT):
            raise GameError("Private chat isn't available right now.")
        if not p.alive or not q.alive:
            raise GameError("You can only whisper to players who are still in the game.")
        if pid == to_id:
            raise GameError("You can't message yourself.")
        text = self._clean(text)
        # Secret action: the skull is never delivered, only acknowledged to the Mafia.
        if self.phase == Phase.NIGHT and p.role == Role.MAFIA and text == KILL_EMOJI:
            self.night_action(pid, to_id)
            return None
        self._rate_limit(pid)
        return self._post(channel="dm", author_id=pid, to_id=to_id, text=text)

    def cast_vote(self, pid: str, target_id: str) -> None:
        p = self.get(pid)
        t = self.get(target_id)
        if self.phase != Phase.VOTING:
            raise GameError("Voting isn't open.")
        if not p.alive:
            raise GameError("Eliminated players can't vote.")
        if not t.alive:
            raise GameError("That player is already out.")
        if pid == target_id:
            raise GameError("You can't vote for yourself.")
        self.votes[pid] = target_id
        self._event("vote", voter=pid, target=target_id)
        self._bump()

    def night_action(self, pid: str, target_id: str) -> Optional[dict]:
        p = self.get(pid)
        t = self.get(target_id)
        if self.phase != Phase.NIGHT:
            raise GameError("Night actions only work at night.")
        if not p.alive or p.role not in NIGHT_ROLES:
            raise GameError("You have no night action.")
        if not t.alive:
            raise GameError("That player is already out.")
        result = None
        if p.role == Role.MAFIA:
            if t.role == Role.MAFIA:
                raise GameError("You must target a living non-Mafia player.")
            self.night.mafia_target = target_id
            self._post(
                channel="dm",
                author_id=None,
                to_id=pid,
                peer_id=target_id,
                kind="system",
                text=f"💀 Kill request submitted for {t.name}.",
            )
        elif p.role == Role.DOCTOR:
            self.night.doctor_target = target_id
        else:  # detective
            if pid in self.night.acted:
                raise GameError("You already investigated someone tonight.")
            if pid == target_id:
                raise GameError("Investigate someone else.")
            self.night.detective_target = target_id
            result = {"round": self.round, "targetId": target_id, "isMafia": t.role == Role.MAFIA}
            self.notebook.setdefault(pid, []).append(result)
        self.night.acted.add(pid)
        self._event("night_action", actor=pid, role=p.role.value, target=target_id, result=result)
        self._bump()
        return result

    # ------------------------------------------------------------ resolution
    def _eliminate(self, p: Player, how: str) -> None:
        p.alive = False
        p.died_round = self.round
        p.died_by = how
        self.deaths.append({"id": p.id, "round": self.round, "by": how})
        self._event("elimination", player=p.id, by=how)

    def _resolve_vote(self) -> None:
        tally: dict[str, int] = {}
        for target in self.votes.values():
            tally[target] = tally.get(target, 0) + 1
        out = None
        if tally:
            top = max(tally.values())
            leaders = [t for t, c in tally.items() if c == top]
            if len(leaders) == 1:
                out = self.players[leaders[0]]
        self.vote_history.append({"round": self.round, "votes": dict(self.votes), "eliminated": out.id if out else None})
        if out:
            self._eliminate(out, "vote")
            self._system(f"🗳️ {out.name} received the most votes and is out of the game.", "announce")
        else:
            self._system("🤝 The vote ended in a tie. Nobody is eliminated - everyone survives this round.", "announce")
        if not self._check_win():
            self._begin_night()

    def _resolve_night(self) -> None:
        n = self.night
        victim = self.players.get(n.mafia_target) if n.mafia_target else None
        self._event(
            "night_result",
            target=victim.id if victim else None,
            saved=bool(victim and victim.alive and n.doctor_target == victim.id),
        )
        if victim and victim.alive:
            if n.doctor_target == victim.id:
                self._system(
                    "☀️ Good morning!\n🩺 Someone was attacked last night, but the Doctor saved them!\nNobody was eliminated.",
                    "announce",
                )
            else:
                self._eliminate(victim, "night")
                remaining = len(self.alive_players())
                self._system(
                    f"☀️ Good morning!\n💀 {victim.name} was killed last night.\n{remaining} players remain.",
                    "announce",
                )
        else:
            self._system("☀️ Good morning!\nA quiet night. Everybody survived.", "announce")
        if not self._check_win():
            self._begin_day()

    def _check_win(self) -> bool:
        alive = self.alive_players()
        mafia = [p for p in alive if p.role == Role.MAFIA]
        town = [p for p in alive if p.role != Role.MAFIA]
        winner = None
        if not mafia:
            winner = "town"
        elif len(town) <= len(mafia):
            winner = "mafia"
        if winner is None:
            return False
        self.winner = winner
        self._event("game_end", winner=winner)
        self._set_phase(Phase.ENDED, None)
        text = (
            "🏆 The Mafia has been caught. Town wins!"
            if winner == "town"
            else "🔪 The Mafia has taken over the city. Mafia wins!"
        )
        self._system(text, "announce")
        return True

    # ----------------------------------------------------------------- views
    def _thread_peer(self, m: Message, viewer: str) -> Optional[str]:
        """Return the DM thread partner for viewer, or None if not visible."""
        if m.channel != "dm":
            return None
        if m.author_id is None:  # private system notice
            return m.peer_id if m.to_id == viewer else None
        if m.author_id == viewer:
            return m.to_id
        if m.to_id == viewer:
            return m.author_id
        return None

    @staticmethod
    def _msg_json(m: Message) -> dict:
        return {
            "id": m.id,
            "authorId": m.author_id,
            "text": m.text,
            "ts": int(m.ts * 1000),
            "kind": m.kind,
            "round": m.round,
        }

    def _result(self) -> dict:
        roster = [
            {
                "id": p.id,
                "name": p.name,
                "tone": p.tone,
                "role": p.role.value if p.role else None,
                "isHuman": p.is_human,
                "alive": p.alive,
                "diedRound": p.died_round,
                "diedBy": p.died_by,
            }
            for p in self.players.values()
        ]
        mafia = next((p for p in self.players.values() if p.role == Role.MAFIA), None)
        return {
            "winner": self.winner,
            "mafiaId": mafia.id if mafia else None,
            "rounds": self.round,
            "players": roster,
            "eliminated": [d["id"] for d in self.deaths],
        }

    def view_for(self, pid: str) -> dict:
        me = self.get(pid)
        lobby = self.phase == Phase.LOBBY
        ended = self.phase == Phase.ENDED
        players = []
        for p in self.players.values():
            d = {
                "id": p.id,
                "name": p.name,
                "tone": p.tone,
                "alive": p.alive,
                "isHost": p.is_host,
                "isYou": p.id == pid,
            }
            if lobby:
                d["type"] = "human" if p.is_human else "ai"
                d["status"] = ("ready" if p.connected else "away") if p.is_human else "pending"
                if not p.is_human:
                    d["personality"] = p.personality
            players.append(d)

        group = [self._msg_json(m) for m in self.messages if m.channel == "group"]
        dms: dict[str, list] = {}
        for m in self.messages:
            peer = self._thread_peer(m, pid)
            if peer:
                dms.setdefault(peer, []).append(self._msg_json(m))

        you = {
            "id": me.id,
            "name": me.name,
            "alive": me.alive,
            "isHost": me.is_host,
            "role": me.role.value if me.role else None,
            "ackRole": me.ack_role,
            "readyToVote": me.ready_to_vote,
            "vote": self.votes.get(pid),
            "nightTarget": None,
            "nightActed": pid in self.night.acted if self.phase == Phase.NIGHT else False,
            "notebook": list(self.notebook.get(pid, [])),
        }
        if self.phase == Phase.NIGHT and me.alive:
            if me.role == Role.MAFIA:
                you["nightTarget"] = self.night.mafia_target
            elif me.role == Role.DOCTOR:
                you["nightTarget"] = self.night.doctor_target
            elif me.role == Role.DETECTIVE:
                you["nightTarget"] = self.night.detective_target

        alive_humans = self.alive_humans()
        state = {
            "gameId": self.id,
            "phase": self.phase.value,
            "round": self.round,
            "hostId": self.host_id,
            "deadline": int(self.deadline * 1000) if self.deadline else None,
            "phaseStarted": int(self.phase_started * 1000),
            "serverNow": int(self.clock() * 1000),
            "players": players,
            "you": you,
            "group": group,
            "dms": dms,
            "votes": dict(self.votes) if self.phase == Phase.VOTING else {},
            "voteHistory": self.vote_history,
            "readyCount": sum(1 for p in alive_humans if p.ready_to_vote),
            "humansAlive": len(alive_humans),
            "totalSeats": TOTAL_PLAYERS,
            "result": self._result() if ended else None,
        }
        return state

    def agent_view(self, pid: str) -> AgentView:
        me = self.get(pid)
        assert me.role is not None
        now = self.clock()
        return AgentView(
            me=pid,
            name=me.name,
            role=me.role,
            phase=self.phase,
            round=self.round,
            players=[{"id": p.id, "name": p.name, "alive": p.alive} for p in self.players.values()],
            group=[m for m in self.messages if m.channel == "group"],
            dms=[m for m in self.messages if self._thread_peer(m, pid)],
            votes=dict(self.votes),
            vote_history=list(self.vote_history),
            deaths=list(self.deaths),
            notebook=list(self.notebook.get(pid, [])),
            night_acted=pid in self.night.acted,
            seconds_left=max(0.0, (self.deadline - now)) if self.deadline else 0.0,
        )

    def thread_peer(self, m: Message, viewer: str) -> Optional[str]:
        return self._thread_peer(m, viewer)

    # ------------------------------------------------------------ persistence
    def to_snapshot(self) -> dict:
        """Full JSON-safe state (including hidden info) for server-side persistence.

        Never send this to a client - clients only ever get :meth:`view_for`.
        """
        now = self.clock()
        return {
            "v": 1,
            "id": self.id,
            "phase": self.phase.value,
            "round": self.round,
            "host_id": self.host_id,
            "winner": self.winner,
            "created_at": self.created_at,
            "saved_at": now,
            "elapsed": now - self.phase_started,
            "remaining": (self.deadline - now) if self.deadline is not None else None,
            "msg_seq": self._msg_seq,
            "votes": dict(self.votes),
            "vote_history": list(self.vote_history),
            "deaths": list(self.deaths),
            "notebook": {k: list(v) for k, v in self.notebook.items()},
            "night": {
                "mafia_target": self.night.mafia_target,
                "doctor_target": self.night.doctor_target,
                "detective_target": self.night.detective_target,
                "acted": sorted(self.night.acted),
            },
            "timings": dict(vars(self.timings)),
            "players": [
                {**asdict(p), "role": p.role.value if p.role else None, "connected": False}
                for p in self.players.values()
            ],
            "messages": [asdict(m) for m in self.messages],
            "events": list(self.events),
        }

    @classmethod
    def from_snapshot(
        cls,
        data: dict,
        rng: Optional[random.Random] = None,
        clock: Callable[[], float] = time.time,
        min_remaining: float = 20.0,
    ) -> "Game":
        """Rebuild a game saved by :meth:`to_snapshot`.

        Timed phases get at least ``min_remaining`` seconds so players who were
        offline during a server restart are not penalised.
        """
        g = cls(data["id"], timings=Timings(**data["timings"]), rng=rng, clock=clock)
        now = g.clock()
        g.phase = Phase(data["phase"])
        g.round = data["round"]
        g.host_id = data["host_id"]
        g.winner = data["winner"]
        g.created_at = data["created_at"]
        g._msg_seq = data["msg_seq"]
        g.votes = dict(data["votes"])
        g.vote_history = list(data["vote_history"])
        g.deaths = list(data["deaths"])
        g.notebook = {k: list(v) for k, v in data["notebook"].items()}
        n = data["night"]
        g.night = NightState(n["mafia_target"], n["doctor_target"], n["detective_target"], set(n["acted"]))
        g.phase_started = now - data["elapsed"]
        remaining = data["remaining"]
        g.deadline = None if remaining is None else now + max(remaining, min_remaining)
        for p in data["players"]:
            role = Role(p["role"]) if p["role"] else None
            g.players[p["id"]] = Player(**{**p, "role": role, "connected": False})
        g.messages = [Message(**m) for m in data["messages"]]
        g.events = list(data["events"])
        g._bump()
        return g
