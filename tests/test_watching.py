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
        nightly._failed.clear()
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
        with mock.patch.object(backup, "create", side_effect=OSError("disk full")), self.assertRaises(OSError):
            nightly.make("main", "Bot", now)
        self.assertEqual(nightly.failure("main"), "OSError: disk full")
        self.assertEqual([p.name for p in nightly._folder("main").iterdir()], ["20270101T030000Z.doppler-backup"])
        self.assertFalse(nightly.is_due("main", now + 60))
        self.assertTrue(nightly.is_due("main", now + 3600))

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

    def look(self, problems, unknown=(), after=0, arrives=True):
        self.now += after
        lines, told = self.watch.news(
            {key: key for key in problems}, set(unknown), {"offline:main": "online again"}, self.now)
        if arrives:
            self.watch.said(told)
        return lines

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
        self.assertEqual(self.look(["update:x:2"], arrives=False), ["update:x:2"])
        self.assertEqual(self.look(["update:x:2"]), ["update:x:2"])
        self.assertEqual(self.look(["update:x:3"]), ["update:x:3"])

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
        with mock.patch.object(alerts, "send", mock.AsyncMock(return_value=None)) as send:
            self.assertFalse(asyncio.run(web._tell_owners(["x"])))
        send.assert_awaited_once()
        self.assertEqual(alerts.recipients(), [BOSS])
        self.bot_is_up = False
        with mock.patch.object(alerts, "send", mock.AsyncMock(return_value=True)):
            self.assertTrue(asyncio.run(web._tell_owners(["x"])))

    STATS = {"connected": True, "latency_ms": 40, "plugins_on": ["tickets", "music"],
             "plugins_failed": [{"id": "music", "name": "Music", "error": "Error: `no`\n@everyone"}]}

    def test_what_is_looked_at(self):
        with mock.patch.dict(web.plugin_updates, {"tickets": {"name": "Tickets", "version": "2.0"}}), \
                mock.patch.object(web, "_updates_known", True):
            with mock.patch.object(web, "_bot_stats", mock.AsyncMock(return_value=self.STATS)):
                problems, unknown, _ = asyncio.run(web._look_at_bots())
            self.assertEqual(problems, {
                "failed:main:music": "⚠️ The plugin `Music` does not work on `Bot`: `Error: 'no' @everyone`",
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
            "owner": (["Music"], ["Tickets"]), "manager": (["Music"], []), "moderator": ([], [])})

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
                self.assertEqual(asyncio.run(alerts.send("T", BOSS, "x" * 5000)), arrived)
        self.assertEqual(sent[0][1], {"recipient_id": BOSS})
        self.assertTrue(sent[1][0].endswith("/channels/9/messages"))
        self.assertEqual(sent[1][1]["allowed_mentions"], {"parse": []})
        self.assertLessEqual(len(sent[1][1]["content"]), 2000)


if __name__ == "__main__":
    unittest.main()
