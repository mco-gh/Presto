"""The clock's daylight-saving rules agree with the real time-zone database."""
import datetime
import os
import sys
import unittest
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))

from pp.tz import Zone  # noqa: E402
import presto_config  # noqa: E402

ZONES = [
    "Europe/London", "America/New_York", "America/Los_Angeles", "America/Chicago",
    "America/Denver", "America/Phoenix", "Europe/Paris", "Europe/Dublin", "Australia/Sydney",
    "Australia/Adelaide", "Pacific/Auckland", "America/Sao_Paulo", "Asia/Kolkata",
    "Asia/Tokyo", "America/St_Johns", "Asia/Kathmandu", "Pacific/Chatham",
    "America/Santiago", "Africa/Casablanca", "UTC",
]


class ZoneTests(unittest.TestCase):
    def check(self, name, years=(2026, 2027, 2028)):
        rule = presto_config.posix_rule(name)
        zone = Zone(rule)
        tz = ZoneInfo(name)
        for year in years:
            start = int(datetime.datetime(year, 1, 1, tzinfo=datetime.timezone.utc).timestamp())
            # every 15 minutes of the year (Chatham changes at :45)
            for t in range(start, start + 366 * 86400, 900):
                want = int(datetime.datetime.fromtimestamp(t, tz).utcoffset().total_seconds())
                got = zone.offset(t)[0]
                if got != want:
                    self.fail("%s (%s) at %s UTC: got %+d, want %+d" % (
                        name, rule, datetime.datetime.fromtimestamp(t, datetime.timezone.utc), got, want))

    def test_zones(self):
        for name in ZONES:
            rule = presto_config.posix_rule(name)
            if name == "Africa/Casablanca":
                # Morocco's Ramadan switches aren't expressible as a POSIX rule
                continue
            with self.subTest(zone=name, rule=rule):
                self.check(name)

    def test_london_changes_at_one_am_utc(self):
        z = Zone("GMT0BST,M3.5.0/1,M10.5.0")
        mar = int(datetime.datetime(2027, 3, 28, 0, 59, 59, tzinfo=datetime.timezone.utc).timestamp())
        self.assertEqual(z.offset(mar)[:2], (0, "GMT"))
        self.assertEqual(z.offset(mar + 1)[:2], (3600, "BST"))
        oct_ = int(datetime.datetime(2027, 10, 31, 0, 59, 59, tzinfo=datetime.timezone.utc).timestamp())
        self.assertEqual(z.offset(oct_)[:2], (3600, "BST"))
        self.assertEqual(z.offset(oct_ + 1)[:2], (0, "GMT"))

    def test_local_time(self):
        z = Zone("GMT0BST,M3.5.0/1,M10.5.0")
        t = int(datetime.datetime(2026, 7, 4, 23, 30, tzinfo=datetime.timezone.utc).timestamp())
        local, name = z.local(t)
        self.assertEqual((local[:5], local[6], name), ((2026, 7, 5, 0, 30), 6, "BST"))   # Sunday

    def test_quoted_names_and_odd_offsets(self):
        z = Zone("<+0545>-5:45")
        self.assertEqual(z.offset(0), (5 * 3600 + 45 * 60, "+0545", False))
        self.assertEqual(Zone("UTC0").offset(123), (0, "UTC", False))


if __name__ == "__main__":
    unittest.main()
