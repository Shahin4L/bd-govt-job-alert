import unittest
from datetime import datetime, date
from scheduler_watchdog import TZ, assess, audit_day

class WatchdogTests(unittest.TestCase):
    def test_missing_and_delayed(self):
        now = datetime(2026,12,10,23,47,tzinfo=TZ)
        rows=[{"event":"schedule","created_at":"2026-12-10T02:30:00Z","conclusion":"success"}]
        self.assertEqual(assess(rows,date(2026,12,10),[(8,13),(14,13)],now),
            ["08:13 success | start +17m","14:13 missing / not observed"])
    def test_push_not_counted(self):
        now=datetime(2026,12,10,23,47,tzinfo=TZ)
        self.assertIn("missing",assess([{"event":"push","created_at":"2026-12-10T14:08:00Z"}],now.date(),[(20,7)],now)[0])
    def test_manual_early_uses_previous_day(self):
        self.assertEqual(audit_day(datetime(2026,12,10,7,tzinfo=TZ)),date(2026,12,9))
