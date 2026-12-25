"""Non-interactive checks for the Windows build."""
import datetime as dt
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from widget import config
from widget.countdown import Countdown


class CountdownTests(unittest.TestCase):
    def test_last_day_of_a_long_countdown(self):
        target = dt.date(2027, 6, 30)
        start = dt.date(2026, 6, 30)
        day = Countdown(target - dt.timedelta(days=1), target, start)
        self.assertEqual(day.meta_variants()[0], "99% DONE")
        self.assertEqual(Countdown(target, target, start).hero, "TODAY")

    def test_elapsed_days_across_leap_day(self):
        day = Countdown(dt.date(2028, 3, 1), dt.date(2028, 2, 28))
        self.assertEqual((day.days, day.label), (2, "DAYS SINCE"))


class SettingsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        env = patch.dict(os.environ, APPDATA=directory.name)
        env.start()
        self.addCleanup(env.stop)
        self.path = Path(config.config_path())
        self.path.parent.mkdir()

    def load(self, **values):
        self.path.write_text(json.dumps(values), encoding="utf-8")
        return config.Settings()

    def test_invalid_position_and_flags(self):
        for x in ([], "bad", True, 1e30):
            with self.subTest(x=x):
                s = self.load(x=x, y=12, hidden="false", ambient=1, size="large")
                self.assertIsNone(s["x"])
                self.assertIsNone(s["y"])
                self.assertIs(s["hidden"], False)
                self.assertIs(s["ambient"], False)
                self.assertEqual(s["size"], "large")

    def test_migrate_old_layer_without_overriding_explicit_layer(self):
        self.assertEqual(self.load(always_on_top=False)["layer"], "normal")
        s = self.load(always_on_top=False, layer="desktop", x=-120, y=24)
        s.save()
        restored = config.Settings()
        self.assertEqual(restored["layer"], "desktop")
        self.assertEqual((restored["x"], restored["y"]), (-120, 24))

    def test_corrupt_start_is_repaired_once(self):
        s = self.load(start="impossible")
        today = dt.date.today()
        self.assertEqual(s.start_date(), today)
        s.save()
        self.assertEqual(config.Settings()["start"], today.isoformat())
