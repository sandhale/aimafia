"""Game persistence (spec section 8: PostgreSQL).

Set ``DATABASE_URL`` to enable it, e.g.::

    DATABASE_URL=postgresql://user:password@localhost:5432/aimafia

Any SQLAlchemy URL works; ``sqlite:///aimafia.db`` is handy for local runs without a database
server. Without ``DATABASE_URL`` the game runs fully in memory (as before).

What is stored (all server-side - clients never read these tables directly):

* ``games``       one row per game with the full JSON snapshot used to resume after a restart
* ``players``     roster with roles, human/AI flag and elimination info
* ``messages``    structured conversation history (group + private chat) - the AI "memory" source
* ``game_events`` audit log: phase changes, votes, night actions, eliminations, results

Security note: the snapshot contains hidden roles and players' reconnect tokens, so protect the
database like any other credential store.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Optional

log = logging.getLogger("mafia.store")


def normalize_url(url: str) -> str:
    """Accept the usual ``postgres://`` / ``postgresql://`` spellings and pick the psycopg 3 driver."""
    url = url.strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def _dt(epoch: Optional[float]) -> Optional[datetime]:
    return datetime.fromtimestamp(epoch, tz=timezone.utc) if epoch is not None else None


class Store:
    """No-op store: the game lives in memory only."""

    kind = "memory"
    enabled = False

    def __init__(self) -> None:
        self._game_ids: set[str] = set()  # every Game ID ever created (memory only, resets on restart)

    def init(self) -> None:
        pass

    def record_game(self, game_id: str) -> None:
        """Remember a Game ID for the 'games played' counter (idempotent)."""
        self._game_ids.add(game_id)

    def game_count(self) -> int:
        """Number of unique Game IDs ever created."""
        return len(self._game_ids)

    def save(self, snapshot: dict) -> None:
        pass

    def prime(self, snapshot: dict) -> None:
        pass

    def load_recent(self, max_age_seconds: float) -> list[dict]:
        return []

    def exists(self, game_id: str) -> bool:
        return False

    def delete(self, game_id: str) -> None:
        pass

    def summary(self, game_id: str) -> Optional[dict]:
        return None

    def close(self) -> None:
        pass


NullStore = Store


class SqlStore(Store):
    enabled = True

    def __init__(self, url: str):
        super().__init__()
        from sqlalchemy import create_engine
        from sqlalchemy.pool import StaticPool

        self.url = normalize_url(url)
        kwargs: dict = {"pool_pre_ping": True}
        if self.url.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False}
            if ":memory:" in self.url or self.url.rstrip("/") == "sqlite:":
                kwargs["poolclass"] = StaticPool
        self.engine = create_engine(self.url, **kwargs)
        self.kind = self.engine.dialect.name  # "postgresql" | "sqlite" | ...
        self._marks: dict[str, tuple[int, int]] = {}  # game id -> (last message id, last event seq) saved
        self._m = _models()

    # ------------------------------------------------------------ lifecycle
    def init(self) -> None:
        self._m.Base.metadata.create_all(self.engine)
        self._backfill_game_ids()

    def _backfill_game_ids(self) -> None:
        """Games saved before the counter existed still count once."""
        from sqlalchemy import insert, select
        from sqlalchemy.orm import Session

        m = self._m
        with Session(self.engine) as s, s.begin():
            known = select(m.GameIdRow.game_id)
            missing = select(m.GameRow.id, m.GameRow.created_at).where(m.GameRow.id.not_in(known))
            s.execute(insert(m.GameIdRow).from_select(["game_id", "created_at"], missing))

    def record_game(self, game_id: str) -> None:
        from sqlalchemy.orm import Session

        m = self._m
        with Session(self.engine) as s, s.begin():
            if s.get(m.GameIdRow, game_id) is None:
                s.add(m.GameIdRow(game_id=game_id, created_at=_dt(time.time())))

    def game_count(self) -> int:
        from sqlalchemy import func, select
        from sqlalchemy.orm import Session

        with Session(self.engine) as s:
            return s.scalar(select(func.count()).select_from(self._m.GameIdRow)) or 0

    def close(self) -> None:
        self.engine.dispose()

    # ------------------------------------------------------------ writing
    def prime(self, snapshot: dict) -> None:
        """Tell the store a restored game is already saved up to this point."""
        msgs = snapshot["messages"]
        evs = snapshot["events"]
        self._marks[snapshot["id"]] = (msgs[-1]["id"] if msgs else 0, evs[-1]["seq"] if evs else 0)

    def save(self, snapshot: dict) -> None:
        """Upsert the game, roster and snapshot; append new messages and events (one transaction)."""
        from sqlalchemy.orm import Session

        m = self._m
        gid = snapshot["id"]
        last_msg, last_ev = self._marks.get(gid, (0, 0))
        new_msgs = [x for x in snapshot["messages"] if x["id"] > last_msg]
        new_evs = [x for x in snapshot["events"] if x["seq"] > last_ev]
        now = _dt(time.time())
        with Session(self.engine) as s, s.begin():
            existing = s.get(m.GameRow, gid)
            row = existing or m.GameRow(id=gid, created_at=_dt(snapshot["created_at"]))
            row.phase = snapshot["phase"]
            row.round = snapshot["round"]
            row.winner = snapshot["winner"]
            row.host_id = snapshot["host_id"]
            row.humans = sum(1 for p in snapshot["players"] if p["is_human"])
            row.updated_at = now
            if snapshot["phase"] == "ended" and row.ended_at is None:
                row.ended_at = now
            row.snapshot = snapshot
            if existing is None:
                s.add(row)
                s.flush()
            for p in snapshot["players"]:
                s.merge(
                    m.PlayerRow(
                        game_id=gid,
                        id=p["id"],
                        name=p["name"],
                        is_human=p["is_human"],
                        is_host=p["is_host"],
                        role=p["role"],
                        personality=p["personality"],
                        tone=p["tone"],
                        alive=p["alive"],
                        died_round=p["died_round"],
                        died_by=p["died_by"],
                    )
                )
            s.add_all(
                m.MessageRow(
                    game_id=gid,
                    id=x["id"],
                    channel=x["channel"],
                    kind=x["kind"],
                    round=x["round"],
                    author_id=x["author_id"],
                    to_id=x["to_id"],
                    peer_id=x["peer_id"],
                    text=x["text"],
                    ts=_dt(x["ts"]),
                )
                for x in new_msgs
            )
            s.add_all(
                m.EventRow(
                    game_id=gid,
                    seq=x["seq"],
                    ts=_dt(x["ts"]),
                    round=x["round"],
                    phase=x["phase"],
                    kind=x["kind"],
                    data=x["data"],
                )
                for x in new_evs
            )
        self._marks[gid] = (
            snapshot["messages"][-1]["id"] if snapshot["messages"] else 0,
            snapshot["events"][-1]["seq"] if snapshot["events"] else 0,
        )

    # ------------------------------------------------------------ reading
    def load_recent(self, max_age_seconds: float) -> list[dict]:
        from sqlalchemy import select
        from sqlalchemy.orm import Session

        m = self._m
        cutoff = _dt(time.time() - max_age_seconds)
        with Session(self.engine) as s:
            rows = s.scalars(select(m.GameRow).where(m.GameRow.updated_at >= cutoff)).all()
            return [r.snapshot for r in rows]

    def exists(self, game_id: str) -> bool:
        from sqlalchemy.orm import Session

        with Session(self.engine) as s:
            return s.get(self._m.GameRow, game_id) is not None

    def delete(self, game_id: str) -> None:
        """Forget a game the host stopped, so it is not resumed after a restart."""
        from sqlalchemy import delete
        from sqlalchemy.orm import Session

        m = self._m
        with Session(self.engine) as s, s.begin():
            for table in (m.EventRow, m.MessageRow, m.PlayerRow):  # explicit: SQLite ignores ON DELETE CASCADE
                s.execute(delete(table).where(table.game_id == game_id))
            s.execute(delete(m.GameRow).where(m.GameRow.id == game_id))
        self._marks.pop(game_id, None)

    def summary(self, game_id: str) -> Optional[dict]:
        """Public summary. Roles and human/AI identities are only included once the game has ended."""
        from sqlalchemy import func, select
        from sqlalchemy.orm import Session

        m = self._m
        with Session(self.engine) as s:
            g = s.get(m.GameRow, game_id)
            if g is None:
                return None
            out = {
                "gameId": g.id,
                "phase": g.phase,
                "rounds": g.round,
                "winner": g.winner,
                "createdAt": g.created_at.isoformat() if g.created_at else None,
                "endedAt": g.ended_at.isoformat() if g.ended_at else None,
                "messages": s.scalar(select(func.count()).select_from(m.MessageRow).where(m.MessageRow.game_id == game_id)),
                "events": s.scalar(select(func.count()).select_from(m.EventRow).where(m.EventRow.game_id == game_id)),
            }
            if g.phase == "ended":
                players = s.scalars(select(m.PlayerRow).where(m.PlayerRow.game_id == game_id).order_by(m.PlayerRow.tone)).all()
                out["players"] = [
                    {
                        "id": p.id,
                        "name": p.name,
                        "role": p.role,
                        "isHuman": p.is_human,
                        "alive": p.alive,
                        "diedRound": p.died_round,
                        "diedBy": p.died_by,
                    }
                    for p in players
                ]
            return out


def _models():
    from . import db_models

    return db_models


def make_store(url: Optional[str]) -> Store:
    """Build the store for ``url``; fall back to in-memory (loudly) if it can't be reached."""
    if not url:
        return Store()
    try:
        store = SqlStore(url)
        store.init()
        log.info("Persistence enabled: %s", store.kind)
        return store
    except Exception as exc:
        log.error(
            "Could not use DATABASE_URL (%s: %s) - games will NOT be saved. "
            "Check the URL, that the database is running, and that 'sqlalchemy' and 'psycopg[binary]' are installed.",
            type(exc).__name__,
            str(exc).splitlines()[0] if str(exc) else "",
        )
        return Store()
