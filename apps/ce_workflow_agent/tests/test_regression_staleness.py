import os
import sys
import unittest
import unittest.mock
from datetime import date, timedelta
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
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

    def test_verified_date_normalized_to_canonical_iso_format(self):
        verified_date = date.today() - timedelta(days=10)
        non_canonical = verified_date.strftime("%Y%m%d")  # vd "20260801", không có gạch ngang
        tc = {"id": "TC-01", "automated": True, "verified": non_canonical}
        result = webapp._regression_case_staleness(tc)
        self.assertEqual(result["verified"], verified_date.isoformat())

    def test_none_when_verified_date_malformed(self):
        """A hand-typed 'verified' date that isn't valid ISO-8601 (wrong month, wrong
        separator, stray whitespace, ...) must degrade to no badge, never raise — this
        function is called straight from the GET /features/{slug} route, so an
        uncaught ValueError here would 500 the entire feature page, not just this badge."""
        for bad_value in ("not-a-date", "2026-13-01", "21/08/2026", "2026-08-19 "):
            tc = {"id": "TC-01", "automated": True, "verified": bad_value}
            self.assertIsNone(webapp._regression_case_staleness(tc), msg=bad_value)


class GroupedRegressionCasesStalenessTest(unittest.TestCase):
    def test_early_return_path_merges_staleness(self):
        """Most slugs (not user-query/outapp-ticket) hit the early `return cases` branch —
        staleness must be merged there too, not only in the grouped/sorted branch below."""
        verified = (date.today() - timedelta(days=5)).isoformat()
        fixture = {
            "definitely-not-a-real-slug": [
                {"id": "TC-01", "automated": True, "verified": verified},
                {"id": "TC-02"},
            ]
        }
        with unittest.mock.patch.dict(webapp.REGRESSION_CASES, fixture, clear=True):
            result = webapp._grouped_regression_cases("definitely-not-a-real-slug")
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["staleness"]["verified"], verified)
        self.assertIsNone(result[1]["staleness"])

    def test_grouped_path_also_merges_staleness(self):
        """outapp-ticket goes through the group-sorting branch — confirm every real case
        returned there also carries a `staleness` key (value may be None), proving the merge
        happens in both code paths, not just the early-return one."""
        for tc in webapp._grouped_regression_cases("outapp-ticket"):
            self.assertIn("staleness", tc)


if __name__ == "__main__":
    unittest.main()
