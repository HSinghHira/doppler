"""A backup of every bot each night, of which the last few are kept.

These are ordinary backups, see dopplerbot/backup.py. To make them without anyone
there, the dashboard has to remember their password. It does so where plugins
cannot look, and no answer of the dashboard ever contains it.
"""

import re
import time
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path
from zoneinfo import ZoneInfo

from dopplerbot import backup, instances
from web import dashboard_data

KEEP = 7
AT_HOUR = 3
# After one that failed.
RETRY_SECONDS = 60 * 60

_NAME = re.compile(r"^(\d{8}T\d{6}Z)\.doppler-backup$")
_STAMP = "%Y%m%dT%H%M%SZ"


def _failures() -> dict[str, list]:
    """bot id -> when its last one failed, and why."""
    return dashboard_data.get("failed_backups")


def _set_failure(bot_id: str, failure: list | None) -> None:
    others = {k: v for k, v in _failures().items() if k != bot_id}
    if failure or len(others) != len(_failures()):
        dashboard_data.put("failed_backups", {**others, bot_id: failure} if failure else others)


def _zone(name: str) -> tzinfo:
    try:
        return ZoneInfo(name)
    except (KeyError, ValueError, OSError):  # unknown, or nonsense
        return timezone.utc


def is_on() -> bool:
    return bool(dashboard_data.get("backups").get("password"))


def turn_on(password: str, zone: str) -> None:
    if len(password) < backup.MIN_PASSWORD_LENGTH:
        raise backup.BackupError(f"Use a password of at least {backup.MIN_PASSWORD_LENGTH} characters.")
    dashboard_data.put("failed_backups", {})
    dashboard_data.put("backups", {"password": password, "timezone": zone})


def turn_off() -> None:
    """Forget the password. The backups made so far stay."""
    dashboard_data.put("failed_backups", {})
    dashboard_data.put("backups", {})


def _folder(bot_id: str) -> Path:
    return dashboard_data.ROOT / "backups" / bot_id


def _made_at(path: Path) -> float:
    return datetime.strptime(_NAME.match(path.name)[1], _STAMP).replace(tzinfo=timezone.utc).timestamp()


def files(bot_id: str) -> list[Path]:
    """Newest first."""
    try:
        return sorted((p for p in _folder(bot_id).iterdir() if _NAME.match(p.name)), reverse=True)
    except FileNotFoundError:
        return []


def find(bot_id: str, name: str) -> Path | None:
    return next((p for p in files(bot_id) if p.name == name), None)


def last_night(now: float, zone: str) -> float:
    """The most recent time at which a backup should have been made."""
    local = datetime.fromtimestamp(now, _zone(zone))
    at = local.replace(hour=AT_HOUR, minute=0, second=0, microsecond=0)
    return (at if at <= local else at - timedelta(days=1)).timestamp()


def is_due(bot_id: str, now: float | None = None) -> bool:
    """Also true after a night during which nothing was running."""
    now = time.time() if now is None else now
    settings = dashboard_data.get("backups")
    if not settings.get("password") or not (instances.savedata_dir(bot_id) / "bot.db").exists():
        return False
    if backup.is_pending(bot_id):
        return False
    failed = _failures().get(bot_id)
    if failed and now - failed[0] < RETRY_SECONDS:
        return False
    made = files(bot_id)
    return not made or _made_at(made[0]) < last_night(now, settings.get("timezone", ""))


def make(bot_id: str, bot_name: str, now: float | None = None) -> None:
    """Make one, and delete those that are too many. Takes a while."""
    now = time.time() if now is None else now
    folder = _folder(bot_id)
    staging = folder / "unfinished.tmp"
    try:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        backup.create(bot_id, bot_name, dashboard_data.get("backups").get("password", ""), staging)
        staging.chmod(0o600)
        staging.rename(folder / f"{datetime.fromtimestamp(now, timezone.utc).strftime(_STAMP)}.doppler-backup")
    except backup.BackupBusy:
        staging.unlink(missing_ok=True)
        raise  # not a failure: it is still due once the restore is done
    except Exception as e:
        staging.unlink(missing_ok=True)
        _set_failure(bot_id, [now, str(e) if isinstance(e, backup.BackupError) else f"{type(e).__name__}: {e}"])
        raise
    _set_failure(bot_id, None)
    for old in files(bot_id)[KEEP:]:
        old.unlink(missing_ok=True)


def failure(bot_id: str) -> str | None:
    failed = _failures().get(bot_id)
    return failed[1] if failed else None


def describe(bot_id: str) -> dict:
    return {
        "on": is_on(),
        "error": failure(bot_id),
        "files": [{"name": p.name, "created_at": int(_made_at(p)), "size": p.stat().st_size} for p in files(bot_id)],
    }


def check(bot_id: str, name: str) -> dict:
    """Unpack one of them for restoring, as backup.check() does with an upload."""
    path = find(bot_id, name)
    if path is None:
        raise backup.BackupError("This backup is no longer there.")
    password = dashboard_data.get("backups").get("password", "")
    if not password:
        raise backup.BackupError("Nightly backups are off, so its password is not known here. "
                                 "Download the file and restore it with its password.")
    try:
        with path.open("rb") as f:
            return backup.check(bot_id, f, password)
    except backup.BackupError as e:
        if "password is wrong" not in str(e):
            raise
        raise backup.BackupError("This backup was made with another password. "
                                 "Download the file and restore it with that one.") from e
