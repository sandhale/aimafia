"""Tiny .env loader (no extra dependency).

Looks for ``backend/.env`` then the project-root ``.env``. Real environment variables always win,
so ``set LLM_API_KEY=...`` in the shell overrides the file. Set ``MAFIA_SKIP_DOTENV=1`` to disable.
"""
from __future__ import annotations

import os
from pathlib import Path

_HERE = Path(__file__).resolve()
CANDIDATES = [_HERE.parents[1] / ".env", _HERE.parents[2] / ".env"]


def parse_line(line: str):
    line = line.strip()
    if not line or line.startswith("#") or "=" not in line:
        return None
    if line.startswith("export "):
        line = line[7:].lstrip()
    key, _, value = line.partition("=")
    key, value = key.strip(), value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    elif " #" in value:  # trailing comment on unquoted values
        value = value.split(" #", 1)[0].rstrip()
    return (key, value) if key else None


def load_env(paths=None) -> list[str]:
    """Load KEY=VALUE pairs into os.environ without overriding existing variables. Returns files read."""
    if os.getenv("MAFIA_SKIP_DOTENV"):
        return []
    loaded = []
    for path in paths or CANDIDATES:
        p = Path(path)
        if not p.is_file():
            continue
        for raw in p.read_text(encoding="utf-8-sig").splitlines():
            kv = parse_line(raw)
            if kv and kv[0] not in os.environ:
                os.environ[kv[0]] = kv[1]
        loaded.append(str(p))
    return loaded
