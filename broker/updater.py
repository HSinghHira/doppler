"""Replaces Doppler's container with one of a newer image, or puts the old one back.

Runs in a container of its own, which updates.py starts from the image that is being
replaced. In order: stop the old container, copy its data, start the new one in its
place, and watch it. Only when that one works is the old one removed. Otherwise the
old one continues, with its data as it was.

It can be interrupted at any point. Docker then starts it again, and it goes back.
"""

import json
import logging
import os
import re
import shutil
import tarfile
import time
from pathlib import Path

import docker

log = logging.getLogger("broker.updater")

LABEL = "doppler.updater"
DATA_DIR = Path(os.getenv("DOPPLER_DATA_DIR", "/data"))
# Only root may look inside: the copy has every secret in it.
UPDATE_DIR = DATA_DIR / "update"
STATE_FILE = UPDATE_DIR / "state.json"
COPY = UPDATE_DIR / "before.tar"
# Where the folders of the compose files are mounted, as 0, 1, ...
COMPOSE_DIR = "/compose"

# In the data folder, but not copied. Nothing there is changed by an update.
NOT_COPIED = ("update", "logs", "web/dashboard-data/backups")

# The dashboard and the broker. Without either, the next update could not be installed.
NEEDED_PORTS = [8000, 8002]
MAIN_BOT_PORT = 8001
START_SECONDS = 300
# How long everything has to keep working before it counts.
STEADY_SECONDS = 15


# ---------------------------------------------------------------------
# What the dashboard shows. The broker and the updater take turns writing it.

def read_state() -> dict | None:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_state(state: dict) -> None:
    UPDATE_DIR.mkdir(mode=0o700, exist_ok=True)
    staging = STATE_FILE.with_suffix(".tmp")
    with staging.open("w", encoding="utf-8") as f:
        json.dump({k: v for k, v in state.items() if v is not None}, f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    staging.replace(STATE_FILE)


def change_state(**changes) -> dict:
    """None removes an entry."""
    state = {**(read_state() or {}), **changes}
    write_state(state)
    return state


# ---------------------------------------------------------------------
# The data.

def _is_copied(relative: str) -> bool:
    return not any(relative == left_out or relative.startswith(f"{left_out}/") for left_out in NOT_COPIED)


def size_of_data() -> int:
    total = 0
    for folder, folders, names in os.walk(DATA_DIR):
        here = Path(folder)
        folders[:] = [f for f in folders if _is_copied((here / f).relative_to(DATA_DIR).as_posix())]
        for name in names:
            try:
                total += (here / name).lstat().st_size
            except OSError:
                pass  # deleted in the meantime
    return total


def copy_data() -> None:
    staging = COPY.with_suffix(".tmp")
    with os.fdopen(os.open(staging, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as out:
        with tarfile.open(fileobj=out, mode="w") as archive:
            archive.add(DATA_DIR, arcname=".", filter=lambda member: member if _is_copied(
                member.name.removeprefix("./")) else None)
        out.flush()
        os.fsync(out.fileno())
    staging.replace(COPY)


def _clear(folder: Path) -> None:
    """Delete what a copy has, so that nothing newer stays next to it: a database
    with the journal of another one is a damaged database."""
    for entry in folder.iterdir():
        relative = entry.relative_to(DATA_DIR).as_posix()
        if not _is_copied(relative):
            continue
        if entry.is_symlink() or not entry.is_dir():
            entry.unlink()
        elif any(left_out.startswith(f"{relative}/") for left_out in NOT_COPIED):
            _clear(entry)
        else:
            shutil.rmtree(entry)


def restore_data() -> None:
    with tarfile.open(COPY) as archive:
        _clear(DATA_DIR)
        # Made above from this very folder, so its owners and links are to be kept.
        archive.extractall(DATA_DIR, numeric_owner=True, filter="fully_trusted")


# ---------------------------------------------------------------------
# The container.

def successor(old: dict, image_config: dict, image: str) -> dict:
    """What to create so that it is the same container with another image.

    ``old`` is what Docker says about the container. That mixes what was asked for
    with what its image contributed, and the latter has to come from the new image.
    """
    config = dict(old["Config"])
    short_id = old["Id"][:12]
    config["Env"] = [e for e in config.get("Env") or [] if e not in (image_config.get("Env") or [])]
    for key in ("Labels", "ExposedPorts", "Volumes"):
        default = image_config.get(key) or {}
        config[key] = {k: v for k, v in (config.get(key) or {}).items() if k not in default or default[k] != v}
    # A command without an entrypoint of its own is an argument to the image's.
    if config.get("Cmd") == image_config.get("Cmd") and config.get("Entrypoint") == image_config.get("Entrypoint"):
        config.pop("Cmd", None)
    for key in ("Entrypoint", "Healthcheck", "WorkingDir", "User", "StopSignal", "Shell", "OnBuild"):
        if config.get(key) == image_config.get(key):
            config.pop(key, None)
    if config.get("Hostname") == short_id:
        del config["Hostname"]  # its own, by which the broker finds itself
    config.pop("MacAddress", None)
    config["Image"] = image

    host = dict(old["HostConfig"])
    # Volumes without a name are only mentioned among the mounts.
    known = {b.split(":")[0] for b in host.get("Binds") or []} | {m.get("Source") for m in host.get("Mounts") or []}
    unnamed = [f"{m['Name']}:{m['Destination']}" for m in old.get("Mounts", [])
               if m.get("Type") == "volume" and m["Name"] not in known]
    if unnamed:
        host["Binds"] = [*(host.get("Binds") or []), *unnamed]
    config["HostConfig"] = host

    networks = {}
    if not re.match(r"host$|none$|container:", host.get("NetworkMode", "")):
        for name, endpoint in old["NetworkSettings"]["Networks"].items():
            networks[name] = {key: endpoint[key] for key in ("IPAMConfig", "Links", "DriverOpts", "GwPriority")
                              if endpoint.get(key)}
            networks[name]["Aliases"] = [a for a in endpoint.get("Aliases") or [] if a != short_id]
    config["NetworkingConfig"] = {"EndpointsConfig": networks}
    return config


_CONNECT = ("import socket, sys\n"
            "for port in sys.argv[1:]: socket.create_connection(('127.0.0.1', int(port)), 3).close()")


def _answers(container, ports: list[int]) -> bool:
    try:
        return container.exec_run(["python", "-c", _CONNECT, *map(str, ports)]).exit_code == 0
    except docker.errors.APIError:
        return False  # not running


def wait_until_it_works(container, ports: list[int]) -> str | None:
    """None, or what is wrong with it."""
    deadline, since = time.monotonic() + START_SECONDS, None
    while time.monotonic() < deadline:
        container.reload()
        state = container.attrs["State"]
        if not state["Running"] or container.attrs.get("RestartCount"):
            return "It stopped right after it was started."
        health = (state.get("Health") or {}).get("Status", "healthy")
        if health == "unhealthy":
            return "Its dashboard did not answer."
        if health == "healthy" and _answers(container, ports):
            since = since or time.monotonic()
            if time.monotonic() - since >= STEADY_SECONDS:
                return None
        else:
            since = None
        time.sleep(3)
    return "A part of it did not answer in time."


def _find(client, container_id: str | None):
    try:
        return client.containers.get(container_id) if container_id else None
    except docker.errors.NotFound:
        return None


def _stop(container) -> None:
    container.stop(timeout=container.attrs["Config"].get("StopTimeout") or 10)


def replace(client, state: dict) -> None:
    old = client.containers.get(state["container"])
    name, stamp = old.name, int(time.time())
    old_image = old.attrs["Config"]["Image"]
    # By its id, as the tag may be another image's by now.
    config = successor(old.attrs, client.images.get(old.attrs["Image"]).attrs["Config"], state["image"])

    ports = list(NEEDED_PORTS)
    if _answers(old, [MAIN_BOT_PORT]):
        ports.append(MAIN_BOT_PORT)

    # While the old one still runs, so that a mistake in it costs nothing.
    aside = f"{name}-old-{stamp}"
    state = change_state(name=name, staged=f"{name}-new-{stamp}", aside=aside, old_image=old_image)
    new = client.containers.get(client.api.create_container_from_config(config, state["staged"])["Id"])

    log.info("Stopping %s", name)
    _stop(old)
    copy_data()
    change_state(data_copied=True)
    old.rename(aside)
    new.rename(name)
    log.info("Starting %s", state["image"])
    new.start()
    wrong = wait_until_it_works(new, ports)
    if wrong:
        raise RuntimeError(wrong)


def go_back(client, state: dict, reason: str) -> None:
    """Undo whatever replace() got to."""
    log.error("Going back to the old version: %s", reason)
    old = client.containers.get(state["container"])
    name = state.get("name") or old.name
    for candidate in (state.get("staged"), name):
        new = _find(client, candidate)
        if new is not None and new.id != old.id:
            # The reason is most likely in there.
            (UPDATE_DIR / "failed.log").write_bytes(new.logs(tail=500))
            (UPDATE_DIR / "failed.log").chmod(0o600)
            if new.attrs["State"]["Running"]:
                _stop(new)
            new.remove(force=True)
    if state.get("data_copied"):
        # Something newer may have changed it in a way the old version cannot read.
        # Done again from the start if it is interrupted.
        old.reload()
        if old.attrs["State"]["Running"]:
            _stop(old)
        restore_data()
        state = change_state(data_copied=None)
    if old.name != name:
        old.rename(name)
    old.start()
    # The broker of the old version removes the image that did not work.
    change_state(phase="failed", message=f"{reason} Doppler went back to version {state['from']}.",
                 unused_image=state["image"])


def finish(client, state: dict) -> None:
    """The new one works. None of this may fail the update."""
    old = _find(client, state["container"])
    if old is not None:
        rewritten = update_compose_files(old.attrs["Config"].get("Labels") or {}, state["old_image"], state["image"])
        try:
            old.remove()
        except docker.errors.APIError as e:
            log.warning("Could not remove the old container: %s", e)
        # This container still uses it, so the broker removes it later.
        change_state(unused_image=state["old_image"], compose_kept_old=not rewritten or None)


# ---------------------------------------------------------------------
# The compose file. Whoever started the container from one, such as ZimaOS, reads it
# again for the next change, and would go back to the version in there.

def compose_files(labels: dict) -> list[Path]:
    files = [Path(f) for f in labels.get("com.docker.compose.project.config_files", "").split(",") if f]
    return [f for f in files if f.is_absolute()]


def rewrite_image(text: str, old: str, new: str) -> str:
    return re.sub(rf"^(\s*image:\s*)([\"']?){re.escape(old)}\2(?=\s*(?:#.*)?$)",
                  lambda m: f"{m[1]}{m[2]}{new}{m[2]}", text, flags=re.MULTILINE)


def update_compose_files(labels: dict, old: str, new: str, root: str = COMPOSE_DIR) -> bool:
    """Whether the next start from them is the new version as well."""
    files = compose_files(labels)
    folders = list(dict.fromkeys(f.parent for f in files))
    rewritten = not files
    for file in files:
        path = Path(root) / str(folders.index(file.parent)) / file.name
        try:
            if path.is_symlink():
                continue  # leads somewhere that is not mounted here
            before = path.read_bytes().decode("utf-8")
            after = rewrite_image(before, old, new)
            if after == before:
                continue
            staging = path.with_name(f".{path.name}.doppler")
            staging.write_bytes(after.encode("utf-8"))
            shutil.copystat(path, staging)
            os.chown(staging, path.stat().st_uid, path.stat().st_gid)
            staging.replace(path)
            rewritten = True
        except (OSError, UnicodeDecodeError) as e:
            log.warning("Could not update %s: %s", file, e)
    return rewritten


# ---------------------------------------------------------------------

def main(client) -> None:
    state = read_state()
    if state["phase"] == "installing":
        if state.get("begun"):
            go_back(client, state, "The update was interrupted.")
        else:
            state = change_state(begun=True)
            try:
                replace(client, state)
                change_state(phase="done", data_copied=None)
            except Exception as e:
                log.exception("The update failed")
                go_back(client, read_state(), f"The new version did not work: {e}")
    if read_state()["phase"] == "done":
        finish(client, read_state())


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="[%(asctime)s] [%(levelname)s]: %(message)s")
    docker_client = docker.from_env(timeout=120)
    # If this raises, Docker starts it again and it continues from the state.
    main(docker_client)
    docker_client.containers.get(os.environ["HOSTNAME"]).remove(force=True)
