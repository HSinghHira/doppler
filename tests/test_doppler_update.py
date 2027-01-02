"""Updating Doppler itself: what is offered, and that nothing is lost on the way.

    python -m unittest discover tests
"""

import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from broker import updater, updates  # noqa: E402
from test_staff import BOSS, DashboardTest, web  # noqa: E402

REPO = "ghcr.io/me/doppler"
FEED = """
services:
  doppler:
    image: {image}
x-casaos:
  main: doppler
  release_notes:
    en_US: |-
      - First: a colon is fine.

      - Second.
"""


class OfferTest(unittest.TestCase):
    def offer(self, image, current="1.9.0"):
        return updates.read_feed(FEED.format(image=image), REPO, current)

    def test_only_a_newer_version_of_the_same_image(self):
        self.assertEqual(self.offer(f"{REPO}:1.10.0"),
                         {"version": "1.10.0", "changes": ["First: a colon is fine.", "Second."]})
        for image in (f"{REPO}:1.9.0", f"{REPO}:1.8.9", f"{REPO}:latest", "ghcr.io/other/doppler:2.0.0"):
            self.assertIsNone(self.offer(image), image)

    def test_an_image_with_a_registry_port(self):
        self.assertEqual(updates.parse_image("localhost:5000/doppler:1.2.3"), ("localhost:5000/doppler", "1.2.3"))
        for image in ("doppler", "localhost:5000/doppler", f"{REPO}:latest", f"{REPO}@sha256:abc", ""):
            self.assertIsNone(updates.parse_image(image), image)

    def test_the_commit_of_a_source_install(self):
        with tempfile.TemporaryDirectory() as folder:
            git = Path(folder)
            self.assertIsNone(updates.source_commit(git))
            (git / "HEAD").write_text("ref: refs/heads/releases\n")
            (git / "packed-refs").write_text(f"# pack-refs\n{'b' * 40} refs/heads/releases\n")
            self.assertEqual(updates.source_commit(git), "b" * 40)
            (git / "refs/heads").mkdir(parents=True)
            (git / "refs/heads/releases").write_text("a" * 40 + "\n")
            self.assertEqual(updates.source_commit(git), "a" * 40)

    def test_commits_newest_first_without_merges(self):
        def commit(sha, message, parents=1):
            return {"sha": sha * 40, "commit": {"message": message}, "parents": [{}] * parents}
        commits = [commit("a", "Old\n\nbody"), commit("b", "New"), commit("c", "Merge", 2)]
        self.assertEqual(updates.read_commits(json.dumps({"status": "ahead", "commits": commits})),
                         {"version": "ccccccc", "changes": ["New", "Old"]})
        for status in ("identical", "diverged", "behind"):
            self.assertIsNone(updates.read_commits(json.dumps({"status": status, "commits": commits})))

    def test_only_what_was_shown_is_installed(self):
        for found in (None, (0, None), (0, {"version": "1.0.2", "changes": []})):
            with mock.patch.object(updates, "_own_image", return_value=(REPO, "1.0.0")), \
                    mock.patch.object(updates, "_found", found), self.assertRaises(updates.UpdateError):
                updates.begin(mock.Mock(), "1.0.1")


class SuccessorTest(unittest.TestCase):
    IMAGE = {"Env": ["PATH=/bin", "VERSION=1"], "Cmd": ["run"], "Entrypoint": ["/init"], "WorkingDir": "/app",
             "Labels": {"version": "1", "kept": "x"}, "ExposedPorts": {"8000/tcp": {}}, "StopSignal": "SIGTERM"}

    def container(self, **config):
        return {
            "Id": "0123456789ab" + "0" * 52,
            "Config": {**self.IMAGE, "Hostname": "0123456789ab", "Image": "d:1", **config},
            "HostConfig": {"Binds": ["/host:/data"], "NetworkMode": "net", "Memory": 5},
            "Mounts": [{"Type": "bind", "Source": "/host", "Destination": "/data"},
                       {"Type": "volume", "Name": "v" * 64, "Destination": "/cache"}],
            "NetworkSettings": {"Networks": {"net": {"Aliases": ["doppler", "0123456789ab"], "IPAMConfig": None,
                                                     "MacAddress": "02:42", "IPAddress": "172.18.0.2"}}},
        }

    def test_the_images_part_comes_from_the_new_image(self):
        made = updater.successor(self.container(
            Env=["TZ=Europe/Riga", *self.IMAGE["Env"]], Labels={**self.IMAGE["Labels"], "mine": "1"}), self.IMAGE, "d:2")
        self.assertEqual(made["Env"], ["TZ=Europe/Riga"])
        self.assertEqual(made["Labels"], {"mine": "1"})
        self.assertEqual(made["ExposedPorts"], {})
        self.assertEqual(made["Image"], "d:2")
        for key in ("Cmd", "Entrypoint", "WorkingDir", "Hostname", "StopSignal"):
            self.assertNotIn(key, made)

    def test_what_was_asked_for_stays(self):
        made = updater.successor(self.container(Hostname="mine", User="5", Cmd=["other"]), self.IMAGE, "d:2")
        self.assertEqual((made["Hostname"], made["User"], made["Cmd"]), ("mine", "5", ["other"]))
        self.assertEqual(made["HostConfig"], {"Binds": ["/host:/data", f"{'v' * 64}:/cache"], "NetworkMode": "net",
                                              "Memory": 5})
        self.assertEqual(made["NetworkingConfig"], {"EndpointsConfig": {"net": {"Aliases": ["doppler"]}}})


class FilesTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        for name, value in (("DATA_DIR", self.data), ("UPDATE_DIR", self.data / "update"),
                            ("STATE_FILE", self.data / "update/state.json"), ("COPY", self.data / "update/before.tar")):
            patch = mock.patch.object(updater, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def write(self, name, text):
        (self.data / name).parent.mkdir(parents=True, exist_ok=True)
        (self.data / name).write_text(text)

    def test_going_back_leaves_nothing_newer_behind(self):
        self.write("savedata/bot.db", "old")
        self.write("web/.env", "old")
        self.write("web/dashboard-data/settings.json", "old")
        self.write("web/dashboard-data/backups/main/one", "kept")
        self.write("logs/bot.log", "kept")
        os.symlink("/etc/passwd", self.data / "savedata/link")
        updater.write_state({"phase": "installing", "nothing": None})
        self.assertEqual((self.data / "update").stat().st_mode & 0o777, 0o700)
        updater.copy_data()
        self.assertEqual(updater.COPY.stat().st_mode & 0o777, 0o600)
        # 4 files of 3 letters or a link of 11, without what is left out.
        self.assertEqual(updater.size_of_data(), 3 * 3 + len("/etc/passwd"))

        self.write("savedata/bot.db", "new")
        self.write("savedata/bot.db-wal", "new")
        self.write("web/.env", "new")
        self.write("web/dashboard-data/settings.json", "new")
        self.write("extra/file", "new")
        self.write("logs/bot.log", "newer log")
        updater.restore_data()
        for name in ("savedata/bot.db", "web/.env", "web/dashboard-data/settings.json"):
            self.assertEqual((self.data / name).read_text(), "old", name)
        for name in ("savedata/bot.db-wal", "extra"):
            self.assertFalse((self.data / name).exists(), name)
        self.assertEqual((self.data / "web/dashboard-data/backups/main/one").read_text(), "kept")
        self.assertEqual((self.data / "logs/bot.log").read_text(), "newer log")
        self.assertEqual(os.readlink(self.data / "savedata/link"), "/etc/passwd")
        self.assertEqual(updater.read_state(), {"phase": "installing"})

    def test_the_compose_file_names_the_new_version(self):
        root, text = self.data, f"a: 1\n  image: {REPO}:1.0.0  # mine\n  image: '{REPO}:1.0.0'\n  image: {REPO}:1.0.01\n"
        self.write("0/docker-compose.yml", text)
        labels = {"com.docker.compose.project.config_files": "/apps/doppler/docker-compose.yml"}
        self.assertTrue(updater.update_compose_files(labels, f"{REPO}:1.0.0", f"{REPO}:1.0.1", str(root)))
        self.assertEqual((root / "0/docker-compose.yml").read_text(),
                         f"a: 1\n  image: {REPO}:1.0.1  # mine\n  image: '{REPO}:1.0.1'\n  image: {REPO}:1.0.01\n")
        self.assertEqual([p.name for p in (root / "0").iterdir()], ["docker-compose.yml"])
        # Not found in there, not reachable, and not from a compose file at all.
        self.assertFalse(updater.update_compose_files(labels, "other:1", "other:2", str(root)))
        self.assertFalse(updater.update_compose_files(labels, "other:1", "other:2", str(root / "nowhere")))
        self.assertTrue(updater.update_compose_files({}, "other:1", "other:2", str(root)))


class DashboardSideTest(DashboardTest):
    def test_owners_only(self):
        calls = mock.AsyncMock(return_value={"status": "ok", "available": {"version": "1.0.1", "changes": []}})
        with mock.patch.object(web, "_call_broker", calls):
            manager = self.staff_member("manager")
            self.assertEqual(manager.get("/api/update").status_code, 403)
            self.assertEqual(manager.post("/api/update", json={"version": "1.0.1"}).status_code, 403)
            self.assertNotIn('id="update"', manager.get("/").text)
            calls.assert_not_called()
            boss = self.login(BOSS)
            self.assertIn('id="update"', boss.get("/").text)
            self.assertEqual(boss.post("/api/update", json={"version": "1.0.1"}).status_code, 200)
            calls.assert_called_once_with("POST", "/update", {"version": "1.0.1"})

    def test_an_alert_for_a_new_version(self):
        async def broker(method, path, payload=None, timeout=60.0):
            return {"available": {"version": "1.0.1", "changes": []}}
        with mock.patch.object(web, "_call_broker", broker):
            problems, unknown, _ = asyncio.run(web._look_at_bots())
        self.assertIn("1.0.1", problems["doppler:1.0.1"])
        self.assertNotIn("doppler:", unknown)


if __name__ == "__main__":
    unittest.main()
