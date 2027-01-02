"""Messages on Discord about what an owner would otherwise only see in here.

The dashboard sends them itself, as the main bot but without needing it to run:
Discord takes a message from anyone who has the bot's token. So it can also say
that a bot is offline, the main one included.
"""

import logging
import time

import httpx

from web import dashboard_data

log = logging.getLogger("alerts")

DISCORD_API = "https://discord.com/api/v10"
MAX_MESSAGE = 1900

# How long something has to be wrong before it is worth a message. A restart
# takes a bot offline for a moment, and a reload does the same to a plugin.
PATIENCE = {"offline": 180, "failed": 90}


def recipients() -> list[str]:
    return list(dashboard_data.get("alerts").get("people", []))


def set_recipient(user_id: str, wanted: bool) -> None:
    settings = dashboard_data.get("alerts")
    people = [p for p in settings.get("people", []) if p != user_id]
    dashboard_data.put("alerts", {**settings, "people": [*people, user_id] if wanted else people})


def _told() -> set[str]:
    return set(dashboard_data.get("alerts").get("told", []))


def _save_told(told: set[str]) -> None:
    dashboard_data.put("alerts", {**dashboard_data.get("alerts"), "told": sorted(told)})


def plain(text: str, limit: int = 200) -> str:
    """Someone else's text on one line, without anything Discord would format."""
    text = " ".join(str(text).replace("`", "'").split())
    return f"`{text if len(text) <= limit else text[:limit - 1] + '…'}`"


class Watch:
    """Decides what is new. What was already said is remembered across restarts."""

    def __init__(self):
        self._since: dict[str, float] = {}

    def news(self, problems: dict[str, str], unknown: set[str], better: dict[str, str],
             now: float | None = None) -> tuple[list[str], set[str]]:
        """The lines to send, and what to hand to said() once that has worked.

        ``problems`` has a line for everything that is wrong, by a key such as
        ``offline:main``. ``unknown`` has the beginnings of keys that could not be
        looked at, which are left as they were. ``better`` has a line for what is
        worth a message when it is over.
        """
        now = time.monotonic() if now is None else now
        self._since = {key: self._since.get(key, now) for key in problems}
        told = _told()
        new = [key for key in problems
               if key not in told and now - self._since[key] >= PATIENCE.get(key.partition(":")[0], 0)]
        over = {key for key in told
                if key not in problems and not any(key.startswith(start) for start in unknown)}
        lines = [better[key] for key in sorted(over) if key in better] + [problems[key] for key in new]
        return lines, (told - over) | set(new)

    @staticmethod
    def said(told: set[str]) -> None:
        if told != _told():
            _save_told(told)


async def send(token: str, user_id: str, text: str) -> bool | None:
    """Whether it arrived; None if Discord could not be asked and it is worth trying again."""
    try:
        async with httpx.AsyncClient(headers={"Authorization": f"Bot {token}"}, timeout=10.0) as client:
            channel = await client.post(f"{DISCORD_API}/users/@me/channels", json={"recipient_id": user_id})
            if channel.status_code == 200:
                answer = await client.post(
                    f"{DISCORD_API}/channels/{channel.json()['id']}/messages",
                    json={"content": text[:MAX_MESSAGE], "allowed_mentions": {"parse": []}},
                )
            else:
                answer = channel
    except Exception as e:
        log.warning("Could not send an alert: %s", type(e).__name__)
        return None
    if answer.status_code == 200:
        return True
    log.warning("Discord did not take an alert (HTTP %s).", answer.status_code)
    return None if answer.status_code == 429 or answer.status_code >= 500 else False
