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


def ensure_dependencies() -> None:
    missing = [pkg for mod, pkg in REQUIRED.items() if importlib.util.find_spec(mod) is None]
    if not missing:
        return
    print(f"[run.py] Installing missing packages into {sys.executable}: {', '.join(missing)}")
    subprocess.check_call([sys.executable, "-m", "pip", "install", *missing])


if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    ensure_dependencies()
    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    print(f"[run.py] Python {sys.version.split()[0]} at {sys.executable}")
    print(f"[run.py] Open http://localhost:{port}")
    uvicorn.run("app.main:app", host="0.0.0.0", port=port, ws="auto")
