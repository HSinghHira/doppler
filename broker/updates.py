"""New versions of Doppler itself: whether there is one, and installing it.

There are two kinds of install. Where all of Doppler is one container from a
published image, as from an app store, an owner can install a new version from the
dashboard. The image says so with the ``DOPPLER_UPDATE_*`` variables below. Where it
was built from this repository, the dashboard only says what is new: that install is
updated with ``make update``.

A container cannot replace itself. The download happens here, while everything keeps
running; the rest is the work of a short-lived container, see updater.py.
"""

import asyncio
import json
import logging
import os
import re
import shutil
import socket
import threading
import time
from pathlib import Path

import aiohttp
import docker
import yaml

from broker import updater

log = logging.getLogger("broker.updates")

# The published compose file. Its image is the version to offer, and its
# x-casaos.release_notes say what is new.
FEED = os.getenv("DOPPLER_UPDATE_FEED", "")

GIT_DIR = Path("/project/.git")
COMMITS_SINCE = "https://api.github.com/repos/HSinghHira/doppler/compare/{commit}...releases"

CHECK_EVERY = 60 * 60
RETRY_AFTER = 10 * 60
MAX_CHANGES = 20
TAKEOVER_SECONDS = 60
BUSY = ("downloading", "installing")

# The only form of tag that can be compared, which "latest" is not.
_IMAGE = re.compile(r"^(?P<repo>.+):(?P<version>\d+\.\d+\.\d+)$")

_lock = threading.Lock()
_found: tuple[float, dict | None] | None = None  # good until, and the answer


class UpdateError(Exception):
    """Something the operator can act on; the message is shown to them."""


def parse_image(image: str) -> tuple[str, str] | None:
    match = _IMAGE.match(image or "")
    return (match["repo"], match["version"]) if match else None


def _number(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


# ---------------------------------------------------------------------
# What there is.

async def _get(url: str) -> str:
    async with aiohttp.ClientSession(trust_env=True) as session:
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=20)) as response:
            if response.status != 200:
                raise UpdateError(f"{url} returned HTTP {response.status}.")
            return await response.text()


def read_feed(text: str, repo: str, current: str) -> dict | None:
    """What the published compose file offers to an install of this version."""
    compose = yaml.safe_load(text)
    store = compose.get("x-casaos") or {}
    published = parse_image(compose["services"][store["main"]]["image"])
    # Never another image, whatever the file says.
    if published is None or published[0] != repo or _number(published[1]) <= _number(current):
        return None
    notes = (store.get("release_notes") or {}).get("en_US") or ""
    lines = [line.strip().removeprefix("- ").strip() for line in notes.splitlines()]
    return {"version": published[1], "changes": [line[:500] for line in lines if line][:MAX_CHANGES]}


def source_commit(git: Path) -> str | None:
    """The commit that is checked out, without needing git."""
    try:
        head = (git / "HEAD").read_text(encoding="utf-8").strip()
        if head.startswith("ref: "):
            ref = head.removeprefix("ref: ")
            try:
                head = (git / ref).read_text(encoding="utf-8").strip()
            except FileNotFoundError:
                packed = (git / "packed-refs").read_text(encoding="utf-8").splitlines()
                head = next((line.split()[0] for line in packed if line.endswith(f" {ref}")), "")
    except OSError:
        return None
    return head if re.fullmatch(r"[0-9a-f]{40}", head) else None


def read_commits(text: str) -> dict | None:
    answer = json.loads(text)
    # Someone with commits of their own knows what they are doing.
    if answer.get("status") != "ahead":
        return None
    titles = [c["commit"]["message"].splitlines()[0][:500]
              for c in reversed(answer.get("commits", [])) if len(c.get("parents", [])) < 2]
    return {"version": answer["commits"][-1]["sha"][:7], "changes": titles[:MAX_CHANGES]}


async def _find(own: tuple[str, str] | None, commit: str | None) -> dict | None:
    """The version on offer. Asked for at most once an hour."""
    global _found
    if _found and time.monotonic() < _found[0]:
        return _found[1]
    try:
        if own:
            found = read_feed(await _get(FEED), *own)
        else:
            found = read_commits(await _get(COMMITS_SINCE.format(commit=commit)))
        _found = time.monotonic() + CHECK_EVERY, found
    except Exception as e:
        log.warning("Could not look for a new version of Doppler: %s: %s", type(e).__name__, e)
        _found = time.monotonic() + RETRY_AFTER, _found[1] if _found else None
    return _found[1]


def _self(client):
    return client.containers.get(socket.gethostname())


def _own_image(client) -> tuple[str, str] | None:
    if not FEED:
        return None
    try:
        return parse_image(_self(client).attrs["Config"]["Image"])
    except docker.errors.DockerException as e:
        log.warning("Could not tell which image Doppler runs from: %s", e)
        return None


async def describe(client) -> dict:
    """What the dashboard shows. ``kind`` is None when nothing can be said."""
    own = await asyncio.to_thread(_own_image, client)
    commit = None if FEED else source_commit(GIT_DIR)
    if not own and not commit:
        return {"kind": None, "current": None, "available": None, "last": None}
    return {
        "kind": "image" if own else "source",
        "current": own[1] if own else commit[:7],
        "available": await _find(own, commit),
        "last": updater.read_state() if own else None,
    }


# ---------------------------------------------------------------------
# Installing it.

def _check_replaceable(container) -> None:
    """Refuse what could not be put back, or would lose data."""
    if container.attrs["HostConfig"].get("AutoRemove"):
        raise UpdateError("Doppler's container was started with --rm, so it cannot be updated from here.")
    if str(updater.DATA_DIR) not in {m["Destination"] for m in container.attrs["Mounts"]}:
        raise UpdateError(f"{updater.DATA_DIR} is not a folder of the server, so an update would lose your data.")
    needed, free = updater.size_of_data(), shutil.disk_usage(updater.DATA_DIR).free
    if free < needed + 200 * 1024 * 1024:
        raise UpdateError("There is not enough free disk space for a copy of your data.")


def begin(client, version: str) -> None:
    """Start installing the version that someone was shown. Returns at once."""
    own, offered = _own_image(client), _found[1] if _found else None
    if own is None:
        raise UpdateError("This install cannot be updated from the dashboard.")
    if offered is None or offered["version"] != version:
        raise UpdateError("This version is no longer the newest one. Reload the page and look again.")
    with _lock:
        if (updater.read_state() or {}).get("phase") in BUSY:
            raise UpdateError("An update is already being installed.")
        container = _self(client)
        _check_replaceable(container)
        updater.write_state({"phase": "downloading", "from": own[1], "to": version, "at": int(time.time())})
    threading.Thread(target=_install, args=(client, container, f"{own[0]}:{version}"), daemon=True).start()


def _install(client, container, image: str) -> None:
    try:
        _download(client, image)
        updater.change_state(phase="installing", image=image, container=container.id, downloaded_mb=None)
        _start_updater(client, container)
    except Exception as e:
        log.exception("Could not install %s", image)
        reason = e.explanation if isinstance(e, docker.errors.APIError) and e.explanation else e
        updater.change_state(phase="failed", message=f"The new version could not be downloaded or started: {reason}")


def _download(client, image: str) -> None:
    log.info("Downloading %s ...", image)
    repo, tag = image.rsplit(":", 1)
    layers, told = {}, 0.0
    for event in client.api.pull(repo, tag=tag, stream=True, decode=True):
        if event.get("error"):
            raise UpdateError(event["error"])
        if event.get("status") == "Downloading":
            layers[event.get("id")] = (event.get("progressDetail") or {}).get("current") or 0
            if time.monotonic() - told > 1:
                told = time.monotonic()
                updater.change_state(downloaded_mb=sum(layers.values()) // 1_000_000)
    client.images.get(image)


def _start_updater(client, container) -> None:
    """From the image that runs now: it is known to work, and so is its way back."""
    name = f"{container.name}-updater"
    try:
        client.containers.get(name).remove(force=True)
    except docker.errors.NotFound:
        pass

    def start(mounts):
        client.containers.run(
            container.attrs["Image"],
            name=name,
            entrypoint=["python", "-m", "broker.updater"],
            command=[],
            # Where this code is, which depends on how the image was put together.
            working_dir=str(Path(__file__).resolve().parents[1]),
            detach=True,
            network_mode="none",
            volumes_from=[container.id],
            mounts=mounts,
            # So that one interrupted by a power cut still brings Doppler back. It
            # removes itself when it is done.
            restart_policy={"Name": "unless-stopped"},
            labels={updater.LABEL: "true"},
            healthcheck={"test": ["NONE"]},
        )

    files = updater.compose_files(container.attrs["Config"].get("Labels") or {})
    folders = list(dict.fromkeys(str(path.parent) for path in files))
    mounts = [docker.types.Mount(f"{updater.COMPOSE_DIR}/{i}", folder, type="bind")
              for i, folder in enumerate(folders)]
    try:
        start(mounts)
    except docker.errors.APIError:
        if not mounts:
            raise
        # The file is not on this server's disk as such, for example in Portainer's volume.
        log.info("Cannot reach the compose file; updating without it.")
        start([])

    # From here on it is the updater's turn, unless it never gets to work.
    deadline = time.monotonic() + TAKEOVER_SECONDS
    while not (updater.read_state() or {}).get("begun"):
        if time.monotonic() > deadline:
            updater_container = client.containers.get(name)
            log.error("The updater did not start: %s", updater_container.logs(tail=20).decode(errors="replace"))
            updater_container.remove(force=True)
            raise UpdateError("the container that installs it did not start. Doppler's log says why.")
        time.sleep(1)


def look_after(client) -> None:
    """When the broker starts: finish what the last update left. Blocks for as long as
    the updater is still at work."""
    state = updater.read_state()
    if not state:
        return
    if state["phase"] == "downloading":
        updater.change_state(phase="failed", message="Doppler was restarted while the new version was downloading.")
        return
    name = f"{_self(client).name}-updater"
    while True:
        try:
            client.containers.get(name)
        except docker.errors.NotFound:
            break
        time.sleep(5)
    state = updater.read_state()
    if state["phase"] == "installing":
        updater.change_state(phase="failed", message="The update was interrupted.")
    elif state.get("unused_image"):
        try:
            client.images.remove(state["unused_image"])
        except docker.errors.APIError as e:
            log.info("Kept the image %s: %s", state["unused_image"], e)
        updater.change_state(unused_image=None)
