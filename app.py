"""SillyDev entrypoint wrapper — runs main.py even if PY_FILE is set to app.py."""
from __future__ import annotations

import asyncio

from main import run

if __name__ == "__main__":
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass
