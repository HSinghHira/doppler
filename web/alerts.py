"""Messages on Discord about what an owner would otherwise only see in here.

The dashboard sends them itself, as the main bot but without needing it to run:
Discord takes a message from anyone who has the bot's token. So it can also say
that a bot is offline, the main one included.
"""

import logging
import secrets
import time

import httpx

from web import dashboard_data

log = logging.getLogger("alerts")

DISCORD_API = "https://discord.com/api/v10"
MAX_MESSAGE = 1900

# How long something has to be wrong before it is worth a message. A restart
# takes a bot offline for a moment, and a reload does the same to a plugin.
PATIENCE = {"offline": 180, "failed": 90}
# Until the next attempt to write to someone who does not accept messages.
REFUSED_SECONDS = 60 * 60


def recipients() -> list[str]:
    return list(dashboard_data.get("alerts").get("people", []))


def set_recipient(user_id: str, wanted: bool) -> None:
    people = [p for p in recipients() if p != user_id]
    told = {p: keys for p, keys in _all_told().items() if p in people or wanted}
    dashboard_data.put("alerts", {"people": [*people, user_id] if wanted else people, "told": told})


def _all_told() -> dict[str, list[str]]:
    """user id -> the keys of what that person was told and is not over yet."""
    told = dashboard_data.get("alerts").get("told")
    return told if isinstance(told, dict) else {}


def told(user_id: str) -> set[str]:
    return set(_all_told().get(user_id, []))


def save_told(user_id: str, keys: set[str]) -> None:
    # Whoever turned alerts off in the meantime is told everything if they come back.
    if user_id in recipients() and keys != told(user_id):
        dashboard_data.put("alerts", {"people": recipients(), "told": {**_all_told(), user_id: sorted(keys)}})


def plain(text: str, limit: int = 200) -> str:
    """Someone else's text on one line, without anything Discord would format."""
    text = " ".join(str(text).replace("`", "'").split())
    return f"`{text if len(text) <= limit else text[:limit - 1] + '…'}`"


class Watch:
    """Tells each person what is new to them, remembered across restarts."""

    def __init__(self):
        self._since: dict[str, float] = {}
        # By person, the message that may or may not have arrived, and its nonce. It is
        # sent once more as it was, so that Discord sees that it has it already.
        self._unsure: dict[str, tuple[list[tuple[str, str]], str]] = {}
        # Whom Discord did not let the bot write to -> when to try again.
        self._refused: dict[str, float] = {}

    def look(self, problems: dict[str, str], now: float | None = None) -> set[str]:
        """Which of these have lasted long enough to be worth a message."""
        now = time.monotonic() if now is None else now
        self._since = {key: self._since.get(key, now) for key in problems}
        return {key for key, since in self._since.items()
                if now - since >= PATIENCE.get(key.partition(":")[0], 0)}

    async def tell(self, token: str, user_id: str, problems: dict[str, str], ripe: set[str],
                   unknown: set[str], better: dict[str, str], now: float | None = None) -> None:
        """Send one person what they have not been told.

        ``problems`` has a line for everything that is wrong, by a key such as
        ``offline:main``, and ``ripe`` is the answer of look(). ``unknown`` has the
        beginnings of keys that could not be looked at, which are left as they were.
        ``better`` has a line for what is worth a message when it is over.
        """
        now = time.monotonic() if now is None else now
        if now < self._refused.get(user_id, now):
            return
        known = told(user_id)
        over = {key for key in known
                if key not in problems and not any(key.startswith(start) for start in unknown)}
        known -= {key for key in over if key not in better}
        again, nonce = self._unsure.pop(user_id, ([], ""))
        news = [(key, better[key]) for key in sorted(over) if key in better]
        news += [(key, line) for key, line in problems.items() if key in ripe and key not in known]

        news = [one for one in news if one[0] not in {key for key, _ in again}]

        for part in [again] * bool(again) + _messages(news):
            nonce = nonce or secrets.token_hex(12)
            arrived = await send(token, user_id, "\n".join(line for _, line in part), nonce)
            if arrived is None:
                self._unsure[user_id] = part, nonce
                break
            nonce = ""
            if not arrived:
                self._refused[user_id] = now + REFUSED_SECONDS
                break
            # After each, so that only what arrived counts as told.
            known ^= {key for key, _ in part}
            save_told(user_id, known)
        save_told(user_id, known)


def _messages(news: list[tuple[str, str]]) -> list[list[tuple[str, str]]]:
    """Divided into what fits in one message each."""
    parts, size = [], MAX_MESSAGE
    for key, line in news:
        line = line[:MAX_MESSAGE - 1]
        if size + len(line) + 1 > MAX_MESSAGE:
            parts.append([])
            size = 0
        parts[-1].append((key, line))
        size += len(line) + 1
    return parts


async def send(token: str, user_id: str, text: str, nonce: str | None = None) -> bool | None:
    """Whether it arrived; None if that is not known and it is worth trying again.

    With the same ``nonce`` on the next attempt, Discord does not post it twice.
    """
    message = {"content": text, "allowed_mentions": {"parse": []}}
    if nonce:
        message |= {"nonce": nonce, "enforce_nonce": True}
    try:
        async with httpx.AsyncClient(headers={"Authorization": f"Bot {token}"}, timeout=10.0) as client:
            channel = await client.post(f"{DISCORD_API}/users/@me/channels", json={"recipient_id": user_id})
            if channel.status_code == 200:
                answer = await client.post(
                    f"{DISCORD_API}/channels/{channel.json()['id']}/messages", json=message)
            else:
                answer = channel
    except Exception as e:
        log.warning("Could not send an alert: %s", type(e).__name__)
        return None
    if answer.status_code == 200:
        return True
    log.warning("Discord did not take an alert (HTTP %s).", answer.status_code)
    return None if answer.status_code == 429 or answer.status_code >= 500 else False
