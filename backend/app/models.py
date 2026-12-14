"""Core data models for Mafia AI."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class Role(str, Enum):
    MAFIA = "mafia"
    DETECTIVE = "detective"
    DOCTOR = "doctor"
    TOWN = "town"


class Phase(str, Enum):
    LOBBY = "lobby"
    ROLE_REVEAL = "role_reveal"
    DAY = "day"
    VOTING = "voting"
    NIGHT = "night"
    ENDED = "ended"


TOTAL_PLAYERS = 10
ROLE_DECK = [Role.MAFIA, Role.DETECTIVE, Role.DOCTOR] + [Role.TOWN] * 7

KILL_EMOJI = "\U0001F480"  # skull


@dataclass
class Timings:
    """Phase durations in seconds (spec: day 3 min, vote 60 s, night 60 s)."""

    role_reveal: float = 25.0
    day: float = 180.0
    vote: float = 60.0
    night: float = 60.0
    # None = the night always runs its full duration. Set a number (seconds) to let
    # it end early once every night action is in.
    night_min: Optional[float] = None
    # When every human is eliminated the game keeps going so they can spectate,
    # but at a faster pace.
    spectator_day: float = 45.0
    spectator_vote: float = 15.0
    spectator_night: float = 8.0

    @classmethod
    def from_env(cls) -> "Timings":
        t = cls()
        mapping = {
            "MAFIA_ROLE_REVEAL_SECONDS": "role_reveal",
            "MAFIA_DAY_SECONDS": "day",
            "MAFIA_VOTE_SECONDS": "vote",
            "MAFIA_NIGHT_SECONDS": "night",
            "MAFIA_NIGHT_MIN_SECONDS": "night_min",
        }
        for env, attr in mapping.items():
            if os.getenv(env):
                setattr(t, attr, float(os.environ[env]))
        return t


@dataclass
class Player:
    id: str
    name: str
    is_human: bool
    tone: int = 0  # avatar colour slot 0-9
    is_host: bool = False
    role: Optional[Role] = None
    alive: bool = True
    personality: Optional[str] = None  # AI personality key
    token: Optional[str] = None  # private reconnect token (humans only)
    connected: bool = False
    ready_to_vote: bool = False
    ack_role: bool = False
    died_round: Optional[int] = None
    died_by: Optional[str] = None  # "vote" | "night"


@dataclass
class Message:
    id: int
    channel: str  # "group" | "dm"
    author_id: Optional[str]  # None for system messages
    text: str
    ts: float
    kind: str = "chat"  # "chat" | "system" | "announce"
    round: int = 0
    to_id: Optional[str] = None  # DM recipient
    peer_id: Optional[str] = None  # for private system notices: thread partner


@dataclass
class NightState:
    mafia_target: Optional[str] = None
    doctor_target: Optional[str] = None
    detective_target: Optional[str] = None
    acted: set = field(default_factory=set)


class GameError(Exception):
    """Raised for rule violations; message is safe to show to the player."""
