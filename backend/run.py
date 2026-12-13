"""Start the Mafia AI server with the *same* Python that runs this script.

    python run.py            # http://localhost:8000

Why this exists: a bare `uvicorn` command can belong to a different Python install than the `pip`
you installed packages with, which leaves it without a WebSocket library ("Unsupported upgrade
request"). This script checks the interpreter it is running in and installs what is missing.
"""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys

REQUIRED = {"fastapi": "fastapi", "uvicorn": "uvicorn[standard]", "websockets": "websockets", "httpx": "httpx"}
# Only needed when DATABASE_URL is set (persistence is optional).
DATABASE_REQUIRED = {"sqlalchemy": "sqlalchemy>=2.0", "psycopg": "psycopg[binary]>=3.1"}


def ensure_dependencies() -> None:
    wanted = dict(REQUIRED)
    if os.getenv("DATABASE_URL"):
        wanted.update(DATABASE_REQUIRED)
    missing = [pkg for mod, pkg in wanted.items() if importlib.util.find_spec(mod) is None]
    if not missing:
        return
    print(f"[run.py] Installing missing packages into {sys.executable}: {', '.join(missing)}")
    subprocess.check_call([sys.executable, "-m", "pip", "install", *missing])


if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    from app.config import load_env

    load_env()  # so DATABASE_URL in .env is seen before checking dependencies
    ensure_dependencies()
    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    print(f"[run.py] Python {sys.version.split()[0]} at {sys.executable}")
    print(f"[run.py] Open http://localhost:{port}")
    uvicorn.run("app.main:app", host="0.0.0.0", port=port, ws="auto")
