import os
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("WEB_PASSWORD", "test-password")
os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")

import app as webapp  # noqa: E402


class RegressionCaseStalenessTest(unittest.TestCase):
    def test_none_when_not_automated(self):
        tc = {"id": "TC-01", "verified": (date.today() - timedelta(days=10)).isoformat()}
        self.assertIsNone(webapp._regression_case_staleness(tc))

    def test_none_when_automated_but_no_verified_date(self):
        tc = {"id": "TC-01", "automated": True}
        self.assertIsNone(webapp._regression_case_staleness(tc))

    def test_not_stale_when_verified_recently(self):
        verified = (date.today() - timedelta(days=10)).isoformat()
        tc = {"id": "TC-01", "automated": True, "verified": verified}
        result = webapp._regression_case_staleness(tc)
        self.assertEqual(result["verified"], verified)
        self.assertEqual(result["days_since"], 10)
        self.assertFalse(result["stale"])

    def test_stale_when_verified_over_60_days_ago(self):
        verified = (date.today() - timedelta(days=61)).isoformat()
        tc = {"id": "TC-01", "automated": "single", "verified": verified}
        result = webapp._regression_case_staleness(tc)
        self.assertEqual(result["days_since"], 61)
        self.assertTrue(result["stale"])

    def test_not_stale_at_exactly_60_days(self):
        verified = (date.today() - timedelta(days=60)).isoformat()
        tc = {"id": "TC-01", "automated": True, "verified": verified}
        result = webapp._regression_case_staleness(tc)
        self.assertEqual(result["days_since"], 60)
        self.assertFalse(result["stale"])


if __name__ == "__main__":
    unittest.main()
