"""Finding the time zone from the network, and the clock following it."""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pp import tzdetect  # noqa: E402
from pp.clock import ClockApp  # noqa: E402
from pp.tz import Zone, utc_mktime  # noqa: E402
from test_clock import Presto  # noqa: E402

ZONES = os.path.join(ROOT, "src", "zones.txt")
NY = "EST5EDT,M3.2.0,M11.1.0"
LONDON = "GMT0BST,M3.5.0/1,M10.5.0"


def answers(*replies):
    """A fake request() giving each service's reply in turn."""
    it = iter(replies)

    def request(url):
        r = next(it)
        if isinstance(r, Exception):
            raise r
        return r
    return request


class LookupTests(unittest.TestCase):
    def test_every_rule_in_the_table_parses(self):
        with open(ZONES) as f:
            lines = f.read().splitlines()
        self.assertGreater(len(lines), 400)
        for line in lines:
            name, rule = line.split(" ", 1)
            Zone(rule)

    def test_rule_for(self):
        self.assertEqual(tzdetect.rule_for("Europe/London", ZONES), LONDON)
        self.assertEqual(tzdetect.rule_for("America/New_York", ZONES), NY)
        self.assertIsNone(tzdetect.rule_for("Mars/Olympus_Mons", ZONES))
        self.assertIsNone(tzdetect.rule_for("Europe/London", "/nonexistent"))

    def test_each_service_format(self):
        geojs = (200, json.dumps({"timezone": "Asia/Tokyo", "country": "Japan"}).encode())
        ipwho = (200, json.dumps({"timezone": {"id": "Asia/Tokyo"}}).encode())
        text = (200, b"Asia/Tokyo\n")
        self.assertEqual(tzdetect.locate(answers(geojs)), "Asia/Tokyo")
        self.assertEqual(tzdetect.locate(answers(OSError("down"), ipwho)), "Asia/Tokyo")
        self.assertEqual(tzdetect.locate(answers((500, b""), (429, b""), text)), "Asia/Tokyo")

    def test_odd_answers_are_rejected(self):
        with self.assertRaises(OSError):
            tzdetect.locate(answers((200, b'{"timezone": "<script>"}'), (200, b"{}"), (200, b"")))

    def test_detect(self):
        name, rule = tzdetect.detect(ZONES, answers((200, b'{"timezone": "America/New_York"}')))
        self.assertEqual((name, rule), ("America/New_York", NY))

    def test_label(self):
        self.assertEqual(tzdetect.zone_label("America/Argentina/Buenos_Aires"), "Buenos Aires")
        self.assertEqual(tzdetect.zone_label("UTC"), "")


class FollowTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.path = os.path.join(self.dir, "clock_settings.json")
        self.where = [("America/New_York", NY)]
        self.calls = 0

    def locate(self):
        self.calls += 1
        r = self.where[0]
        if isinstance(r, Exception):
            raise r
        return r

    def app(self, tz_auto=True):
        a = ClockApp(Presto(), Zone(LONDON), lambda: utc_mktime(2027, 7, 3, 12, 0, 0), None,
                     settings_file=self.path, can_save=True, zone_name="Europe/London",
                     locate=self.locate, tz_auto=tz_auto)
        a.synced = True
        return a

    def test_follows_a_move_and_remembers_it(self):
        a = self.app()
        self.assertEqual(a.zone_label, "London")
        a.step()
        a.step()
        self.assertEqual(a.zone.rule, NY)
        self.assertEqual(a.zone_label, "New York")
        self.assertEqual(a.zone.local(a.clock())[0][3], 8)       # 12:00 UTC is 8 AM EDT
        a.save_due = 1
        a.step()
        b = self.app()                                           # restart, before any lookup
        self.assertEqual((b.zone_name, b.zone.rule), ("America/New_York", NY))

    def test_checks_daily_not_constantly(self):
        a = self.app()
        for _ in range(20):
            a.step()
        self.assertEqual(self.calls, 1)

    def test_lookup_failure_keeps_the_zone(self):
        self.where[0] = OSError("offline")
        a = self.app()
        a.step()
        a.step()
        self.assertEqual(a.zone.rule, LONDON)
        self.assertEqual(self.calls, 1)

    def test_pinned_zone_never_changes(self):
        with open(self.path, "w") as f:
            json.dump({"tz": "America/New_York", "tz_rule": NY}, f)
        a = self.app(tz_auto=False)
        self.assertEqual(a.zone.rule, LONDON)                    # saved zone ignored
        a.step()
        a.step()
        self.assertEqual((a.zone.rule, self.calls), (LONDON, 0))

    def test_a_bad_saved_rule_is_ignored(self):
        with open(self.path, "w") as f:
            json.dump({"tz": "Nowhere/Land", "tz_rule": "!!"}, f)
        a = self.app()
        self.assertEqual(a.zone.rule, LONDON)


if __name__ == "__main__":
    unittest.main()
