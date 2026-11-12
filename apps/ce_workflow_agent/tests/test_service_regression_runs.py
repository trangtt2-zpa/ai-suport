import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))

from services import service_regression_runs as runsvc  # noqa: E402


class RegressionRunsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patcher = patch.object(runsvc, "DB_PATH", Path(self.tmp.name) / "runs.sqlite3")
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        self.tmp.cleanup()

    def test_latest_returns_newest_run_per_case(self):
        runsvc.record("freeze-balance", "TC-FB-001", "2026-10-04T10:00:00", 12.5, "fail", "❌ a", "qe")
        runsvc.record("freeze-balance", "TC-FB-001", "2026-10-04T11:00:00", 10.0, "pass", "✅ b", "qe")
        runsvc.record("freeze-balance", "TC-FB-002", "2026-10-04T09:00:00", 3.0, "pass", "✅ c", "qe")
        runsvc.record("user-query", "TC-01", "2026-10-04T12:00:00", 1.0, "pass", "x", "qe")
        latest = runsvc.latest("freeze-balance")
        self.assertEqual(set(latest), {"TC-FB-001", "TC-FB-002"})
        self.assertEqual(latest["TC-FB-001"]["status"], "pass")
        self.assertEqual(latest["TC-FB-001"]["summary"], "✅ b")
        self.assertEqual(latest["TC-FB-001"]["started_at"], "2026-10-04T11:00:00")

    def test_latest_empty_without_db(self):
        self.assertEqual(runsvc.latest("freeze-balance"), {})


if __name__ == "__main__":
    unittest.main()
