"""What the dashboard does by itself: nightly backups, alerts and attention counts.

    python -m unittest discover tests
"""

import asyncio
import json
import sqlite3
import sys
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from dopplerbot import backup, instances, staff  # noqa: E402
from test_staff import BOSS, HELPER, DashboardTest, web  # noqa: E402
from web import alerts, dashboard_data, nightly  # noqa: E402

PASSWORD = "correct horse"


def at(text):
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp()


class NightlyTest(DashboardTest):
    def setUp(self):
        super().setUp()
        folder = instances.savedata_dir("main")
        folder.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(folder / "bot.db")) as db:
            db.execute("CREATE TABLE settings (category TEXT, key TEXT, value TEXT, PRIMARY KEY (category, key))")
            db.execute("INSERT INTO settings VALUES ('Plugins', 'tickets', 'true')")
            db.commit()

    def test_when_one_is_due(self):
        now = at("2027-01-02T12:00:00")
        self.assertFalse(nightly.is_due("main", now))  # not turned on
        nightly.turn_on(PASSWORD, "UTC")
        self.assertTrue(nightly.is_due("main", now))
        self.assertFalse(nightly.is_due("123456789012345678", now))  # no data yet
        nightly.make("main", "Bot", now)
        for later, due in (("2027-01-02T23:59:00", False), ("2027-01-03T02:59:00", False),
                           ("2027-01-03T03:00:00", True), ("2027-01-09T01:00:00", True)):
            self.assertEqual(nightly.is_due("main", at(later)), due, later)
        nightly.turn_off()
        self.assertFalse(nightly.is_due("main", at("2027-01-09T01:00:00")))

    def test_the_night_is_the_owners(self):
        # 3 AM in Auckland, in summer, is 2 PM the day before in UTC.
        self.assertEqual(nightly.last_night(at("2027-01-02T12:00:00"), "Pacific/Auckland"), at("2027-01-01T14:00:00"))
        for nonsense in ("", "Nowhere/Town", "../../etc/passwd", "/etc/passwd"):
            self.assertEqual(nightly.last_night(at("2027-01-02T12:00:00"), nonsense), at("2027-01-02T03:00:00"))

    def test_only_the_last_few_are_kept(self):
        nightly.turn_on(PASSWORD, "UTC")
        start = datetime(2027, 1, 1, 3, tzinfo=timezone.utc)
        for day in range(9):
            nightly.make("main", "Bot", (start + timedelta(days=day)).timestamp())
        names = [p.name[:8] for p in nightly.files("main")]
        self.assertEqual(names, [f"202701{day:02}" for day in range(9, 2, -1)])
        self.assertEqual(nightly.files("main")[0].stat().st_mode & 0o077, 0)

    def test_one_that_fails_keeps_the_others_and_waits(self):
        nightly.turn_on(PASSWORD, "UTC")
        nightly.make("main", "Bot", at("2027-01-01T03:00:00"))
        now = at("2027-01-02T03:00:00")

        def create(bot_id, name, password, target, error=OSError("disk full")):
            target.write_text("half of it")
            raise error

        with mock.patch.object(backup, "create", create), self.assertRaises(OSError):
            nightly.make("main", "Bot", now)
        self.assertIn("disk full", (dashboard_data.ROOT / "settings.json").read_text())  # for after a restart
        self.assertEqual(nightly.failure("main"), "OSError: disk full")
        self.assertEqual([p.name for p in nightly._folder("main").iterdir()], ["20270101T030000Z.doppler-backup"])
        self.assertFalse(nightly.is_due("main", now + 60))
        self.assertTrue(nightly.is_due("main", now + 3600))
        nightly.make("main", "Bot", now + 3600)
        self.assertIsNone(nightly.failure("main"))

    def test_one_during_a_restore_is_only_later(self):
        nightly.turn_on(PASSWORD, "UTC")
        with mock.patch.object(backup, "is_pending", return_value=True), self.assertRaises(backup.BackupBusy):
            nightly.make("main", "Bot")
        self.assertIsNone(nightly.failure("main"))
        self.assertTrue(nightly.is_due("main"))

    def test_through_the_dashboard(self):
        boss = self.login(BOSS)
        url = "/bots/main/api/backup/nightly"
        self.assertEqual(boss.post(url, json={"password": "short"}).status_code, 400)
        self.assertFalse(boss.get(url).json()["on"])
        self.assertEqual(boss.post(url, json={"password": PASSWORD, "timezone": "UTC"}).status_code, 200)
        nightly.make("main", "Bot")
        answer = boss.get(url)
        self.assertTrue(answer.json()["on"])
        self.assertNotIn(PASSWORD, answer.text)
        name = answer.json()["files"][0]["name"]

        self.assertEqual(boss.get(f"{url}/{name}").content, nightly.files("main")[0].read_bytes())
        for other in ("settings.json", "..%2Fsettings.json", "20270101T030000Z.doppler-backup"):
            self.assertEqual(boss.get(f"{url}/{other}").status_code, 404, other)

        found = boss.post(f"{url}/{name}/check").json()
        self.assertEqual((found["plugins"], found["missing_plugins"]), (["tickets"], ["tickets"]))
        self.assertEqual(boss.post("/bots/main/api/backup/restore", json={"id": "another"}).status_code, 400)
        self.assertEqual(boss.post("/bots/main/api/backup/restore", json={"id": found["id"]}).status_code, 200)
        backup.forget_requests("main")
        nightly.turn_on("another password", "UTC")
        self.assertIn("another password", boss.post(f"{url}/{name}/check").json()["detail"])
        self.assertEqual(boss.delete(url).status_code, 200)
        self.assertEqual(len(boss.get(url).json()["files"]), 1)
        self.assertIn("off", boss.post(f"{url}/{name}/check").json()["detail"])
        self.assertNotIn(PASSWORD, (dashboard_data.ROOT / "settings.json").read_text())

    def test_plugins_cannot_look_there(self):
        """The bot container gets none of the folder, and it is never committed."""
        compose = (ROOT / "docker-compose.yaml").read_text().split("\n  web:")[0]
        mounted = [line.split(":")[0].strip("- ") for line in compose.splitlines() if line.strip().startswith("- ./")]
        self.assertIn("./savedata", mounted)
        self.assertNotIn("./dashboard-data", mounted)
        self.assertIn("dashboard-data", (ROOT / ".gitignore").read_text().split())
        self.assertIn("dashboard-data", (ROOT / ".dockerignore").read_text().split())


class WatchTest(DashboardTest):
    def setUp(self):
        super().setUp()
        self.watch = alerts.Watch()
        self.now = 1000.0

    def look(self, problems, unknown=(), after=0, arrives=True, who=BOSS):
        self.now += after
        if who not in alerts.recipients():
            alerts.set_recipient(who, True)
        problems = problems if isinstance(problems, dict) else {key: key for key in problems}
        with mock.patch.object(alerts, "send", mock.AsyncMock(
                side_effect=arrives if isinstance(arrives, list) else None, return_value=arrives)) as self.send:
            asyncio.run(self.watch.tell("T", who, problems, self.watch.look(problems, self.now), set(unknown),
                                        {"offline:main": "online again"}, self.now))
        return [line for call in self.send.await_args_list for line in call.args[2].split("\n")]

    def test_it_is_said_once_and_not_too_soon(self):
        offline = ["offline:main"]
        self.assertEqual(self.look(offline), [])
        self.assertEqual(self.look(offline, after=120), [])
        self.assertEqual(self.look([], after=10), [])  # only restarting: nothing to say
        self.assertEqual(self.look(offline, after=60), [])
        self.assertEqual(self.look(offline, after=180), offline)
        self.assertEqual(self.look(offline, after=999), [])
        self.watch = alerts.Watch()  # the dashboard restarts
        self.assertEqual(self.look(offline, after=999), [])
        self.assertEqual(self.look([], after=60), ["online again"])
        self.assertEqual(self.look([], after=60), [])

    def test_what_did_not_arrive_is_said_again(self):
        self.assertEqual(self.look(["update:x:2"], arrives=None), ["update:x:2"])
        nonce = self.send.await_args.args[3]
        # Perhaps it did, so it is the same message again, and the new one is another.
        self.assertEqual(self.look(["update:x:2", "update:y:1"]), ["update:x:2", "update:y:1"])
        self.assertEqual([call.args[3] == nonce for call in self.send.await_args_list], [True, False])
        self.assertEqual(self.look(["update:x:3"]), ["update:x:3"])

    def test_each_person_is_told(self):
        self.assertEqual(self.look(["update:x:2"]), ["update:x:2"])
        self.assertEqual(self.look(["update:x:2"], who=HELPER), ["update:x:2"])  # turned it on later
        self.assertEqual(self.look(["update:x:3"], who=HELPER, arrives=False), ["update:x:3"])
        self.assertEqual(self.look(["update:x:3"], who=HELPER, after=60), [])  # refused: not every minute
        self.assertEqual(self.look(["update:x:3"]), ["update:x:3"])
        self.assertEqual(self.look(["update:x:3"], who=HELPER, after=3600), ["update:x:3"])
        alerts.set_recipient(HELPER, False)
        self.assertEqual(self.look(["update:x:3"], who=HELPER), ["update:x:3"])

    def test_many_are_divided(self):
        many = {f"update:p{n}:1": f"{n} " + "x" * 300 for n in range(10)}
        lines = self.look(many, arrives=[True, None])
        self.assertTrue(all(len(call.args[2]) <= 2000 for call in self.send.await_args_list))
        rest = self.look(many)
        self.assertEqual(self.look(many), [])
        self.assertEqual(list(dict.fromkeys(lines + rest)), list(many.values()))

    def test_what_cannot_be_looked_at_is_not_over(self):
        failed = ["failed:main:music"]
        self.look(failed)
        self.assertEqual(self.look(failed, after=90), failed)
        self.look([], unknown=["failed:main:"], after=60)
        self.look(failed, after=60)
        self.assertEqual(self.look(failed, after=90), [])
        self.look([], after=60)
        self.look(failed, after=60)
        self.assertEqual(self.look(failed, after=90), failed)  # fixed, then broken again

    def test_turning_it_on(self):
        boss = self.login(BOSS)
        for arrived, status, on in ((False, 409, False), (None, 502, False), (True, 200, True)):
            with mock.patch.object(alerts, "send", mock.AsyncMock(return_value=arrived)) as send:
                self.assertEqual(boss.post("/api/alerts", json={"enabled": True}).status_code, status)
            self.assertEqual(send.call_args.args[:2], ("THE-TOKEN", BOSS))
            self.assertEqual(boss.get("/api/alerts").json(), {"on": on})
        boss.post("/api/alerts", json={"enabled": False})
        self.assertEqual(alerts.recipients(), [])

    def test_who_is_told(self):
        alerts.set_recipient(BOSS, True)
        alerts.set_recipient(HELPER, True)  # not an administrator any more
        with mock.patch.object(alerts, "send", mock.AsyncMock(return_value=True)) as send, \
                mock.patch.object(web, "_look_at_bots", mock.AsyncMock(return_value=({"update:x:2": "x"}, set(), {}))):
            asyncio.run(web._tell_owners(alerts.Watch()))
            self.assertEqual([call.args[1] for call in send.await_args_list], [BOSS])
            self.assertEqual(alerts.recipients(), [BOSS])
            self.bot_is_up = False  # which is when it matters
            alerts.save_told(BOSS, set())
            asyncio.run(web._tell_owners(alerts.Watch()))
            self.assertEqual(send.await_count, 2)

    def test_an_update_that_was_just_installed(self):
        entry = {"id": "tickets", "name": "Tickets", "update": {"version": "2.0"}}
        for version, found in (("1.0", ["tickets"]), ("2.0", []), (None, [])):
            with mock.patch.object(web, "_call_broker", mock.AsyncMock(return_value={"plugins": [entry]})), \
                    mock.patch.object(web, "_installed", return_value=version and mock.Mock(version=version)), \
                    mock.patch.dict(web.plugin_updates), mock.patch.object(web, "_updates_known", False):
                asyncio.run(web._find_updates())
                self.assertEqual(list(web.plugin_updates), found, version)

    STATS = {"connected": True, "latency_ms": 40, "plugins_on": ["tickets", "music"],
             "plugins_failed": [{"id": "music", "name": "Mu`sic\n@everyone", "error": "Error: key=SECRET"}]}

    def test_what_is_looked_at(self):
        with mock.patch.dict(web.plugin_updates, {"tickets": {"name": "Tickets", "version": "2.0"}}), \
                mock.patch.object(web, "_updates_known", True):
            with mock.patch.object(web, "_bot_stats", mock.AsyncMock(return_value=self.STATS)):
                problems, unknown, _ = asyncio.run(web._look_at_bots())
            self.assertEqual(problems, {
                "failed:main:music": "⚠️ The plugin `Mu'sic @everyone` does not work on `Bot`. The dashboard says why.",
                "update:tickets:2.0": "⬆️ `Tickets` can be updated to version `2.0`."})
            self.assertEqual(unknown, set())
            problems, unknown, _ = asyncio.run(web._look_at_bots())
            self.assertIn("offline:main", problems)
            self.assertEqual(unknown, {"failed:main:"})
            instances.update("main", enabled=False)
            self.assertEqual(list(asyncio.run(web._look_at_bots())[0]), ["update:tickets:2.0"])

    def test_attention_on_the_home_page(self):
        boss, seen = self.login(BOSS), {}
        with mock.patch.dict(web.plugin_updates, {"tickets": {"name": "Tickets", "version": "2.0"},
                                                  "off": {"name": "Off", "version": "2.0"}}), \
                mock.patch.object(web, "_bot_stats", mock.AsyncMock(return_value=self.STATS)):
            seen["owner"] = boss.get("/api/bots").json()["bots"][0]
            helper = self.staff_member("manager")
            for role in ("manager", "moderator"):
                staff.allow(HELPER, role, ["main"], [])
                seen[role] = helper.get("/api/bots").json()["bots"][0]
        self.assertEqual({role: (bot["failed"], bot["updates"]) for role, bot in seen.items()}, {
            "owner": (["Mu`sic\n@everyone"], ["Tickets"]), "manager": (["Mu`sic\n@everyone"], []), "moderator": ([], [])})

    def test_a_message(self):
        sent = []

        class Discord:
            def __init__(self, **_): pass
            async def __aenter__(self): return self
            async def __aexit__(self, *_): return False
            async def post(self, url, json):
                sent.append((url, json))
                return mock.Mock(status_code=Discord.status, json=lambda: {"id": "9"})

        with mock.patch.object(alerts.httpx, "AsyncClient", Discord):
            for status, arrived in ((200, True), (403, False), (429, None), (500, None)):
                Discord.status = status
                self.assertEqual(asyncio.run(alerts.send("T", BOSS, "x", "N")), arrived)
        self.assertEqual(sent[0][1], {"recipient_id": BOSS})
        self.assertTrue(sent[1][0].endswith("/channels/9/messages"))
        self.assertEqual(sent[1][1]["allowed_mentions"], {"parse": []})
        self.assertEqual((sent[1][1]["nonce"], sent[1][1]["enforce_nonce"]), ("N", True))


if __name__ == "__main__":
    unittest.main()
