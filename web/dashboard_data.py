"""What only the dashboard may see: its own settings and the nightly backups.

It is kept next to ``.env`` and not in ``savedata/``, because plugins can read and
write everything in there. The bot container is not given this folder at all.
"""

import json
import os
import threading
from pathlib import Path

# Where .env really is, which is not here if that is a link.
ROOT = (Path(__file__).resolve().parent.parent / ".env").resolve().parent / "dashboard-data"

_lock = threading.Lock()


def _load() -> dict:
    try:
        data = json.loads((ROOT / "settings.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def get(section: str) -> dict:
    value = _load().get(section)
    return value if isinstance(value, dict) else {}


def put(section: str, value: dict) -> None:
    with _lock:
        data = {**_load(), section: value}
        ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
        staging = ROOT / "settings.tmp"
        staging.unlink(missing_ok=True)
        # Holds the password of the backups.
        with os.fdopen(os.open(staging, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        staging.replace(ROOT / "settings.json")
