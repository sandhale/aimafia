"""SQLAlchemy table definitions. Imported only when a database is configured.

Deliberately has no ``from __future__ import annotations`` - SQLAlchemy resolves the
``Mapped[...]`` annotations at class creation time.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# JSONB on PostgreSQL (indexable/queryable), plain JSON elsewhere (SQLite for local use and tests).
Json = JSON().with_variant(JSONB(), "postgresql")


class Base(DeclarativeBase):
    pass


class GameRow(Base):
    __tablename__ = "games"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    phase: Mapped[str] = mapped_column(String(16), index=True)
    round: Mapped[int] = mapped_column(Integer, default=0)
    winner: Mapped[Optional[str]] = mapped_column(String(8), nullable=True)
    host_id: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    humans: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    snapshot: Mapped[dict] = mapped_column(Json)


class GameIdRow(Base):
    """Every Game ID ever created. Kept after a game is stopped/deleted so the 'games played' counter never drops."""

    __tablename__ = "game_ids"
    game_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PlayerRow(Base):
    __tablename__ = "players"
    game_id: Mapped[str] = mapped_column(ForeignKey("games.id", ondelete="CASCADE"), primary_key=True)
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(32))
    is_human: Mapped[bool] = mapped_column(Boolean)
    is_host: Mapped[bool] = mapped_column(Boolean, default=False)
    role: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    personality: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    tone: Mapped[int] = mapped_column(Integer, default=0)
    alive: Mapped[bool] = mapped_column(Boolean, default=True)
    died_round: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    died_by: Mapped[Optional[str]] = mapped_column(String(8), nullable=True)


class MessageRow(Base):
    __tablename__ = "messages"
    game_id: Mapped[str] = mapped_column(ForeignKey("games.id", ondelete="CASCADE"), primary_key=True)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    channel: Mapped[str] = mapped_column(String(8))
    kind: Mapped[str] = mapped_column(String(8))
    round: Mapped[int] = mapped_column(Integer, default=0)
    author_id: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    to_id: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    peer_id: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    text: Mapped[str] = mapped_column(Text)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class EventRow(Base):
    __tablename__ = "game_events"
    game_id: Mapped[str] = mapped_column(ForeignKey("games.id", ondelete="CASCADE"), primary_key=True)
    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    round: Mapped[int] = mapped_column(Integer, default=0)
    phase: Mapped[str] = mapped_column(String(16))
    kind: Mapped[str] = mapped_column(String(24), index=True)
    data: Mapped[dict] = mapped_column(Json)


Index("ix_messages_game_round", MessageRow.game_id, MessageRow.round)
