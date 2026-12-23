import json
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from news_mvp.live import daily_cap_reached
from news_mvp.controller import load_config
from news_mvp.store import database


class DailyCapTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = self.enterContext(database(Path(self.tmp.name)))

    def _add(self, n, hours_ago, fixture=False):
        for i in range(n):
            created = (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat()
            self.store.db.execute(
                "INSERT INTO jobs (id,story_key,source_url,packet,status,attempts,next_attempt,created_at) "
                "VALUES (?,?,?,?,'rendered',0,0,?)",
                (f"j{hours_ago}-{i}-{fixture}", f"k{hours_ago}-{i}-{fixture}", f"https://x/{hours_ago}/{i}/{fixture}",
                 json.dumps({"fixture": fixture}), created))
        self.store.db.commit()

    def test_no_cap_configured(self):
        self._add(40, 1)
        self.assertFalse(daily_cap_reached(self.store, {}))

    def test_under_cap(self):
        self._add(4, 2)
        self.assertFalse(daily_cap_reached(self.store, {"max_new_per_day": 5}))

    def test_cap_reached(self):
        self._add(5, 2)
        self.assertTrue(daily_cap_reached(self.store, {"max_new_per_day": 5}))

    def test_old_jobs_and_fixtures_do_not_count(self):
        self._add(10, 30)
        self._add(10, 1, fixture=True)
        self.assertFalse(daily_cap_reached(self.store, {"max_new_per_day": 5}))

    def test_live_config_sets_cap_of_five(self):
        # Local deployment config is ignored by git and is not test evidence.
        path = Path(self.tmp.name) / 'config.json'
        path.write_text(json.dumps({'enabled': False, 'backend': 'fixture',
                                    'state_dir': 'state', 'output_dir': 'private',
                                    'max_new_per_day': 5}))
        cfg = load_config(path)
        self.assertEqual(cfg["max_new_per_day"], 5)
        self._add(5, 1)
        self.assertTrue(daily_cap_reached(self.store, cfg))


if __name__ == "__main__":
    unittest.main()
