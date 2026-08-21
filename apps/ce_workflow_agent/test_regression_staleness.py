import os
import sys
import unittest
import unittest.mock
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


class FeatureDetailStalenessTemplateTest(unittest.TestCase):
    def test_template_renders_staleness_line_conditionally(self):
        template = (APP_DIR / "templates" / "feature_detail.html").read_text(encoding="utf-8")
        self.assertIn("{% if tc.staleness %}", template)
        self.assertIn("tc.staleness.verified", template)
        self.assertIn("tc.staleness.stale", template)
        self.assertIn("tc.staleness.days_since", template)
        self.assertIn("var(--warn)", template)


if __name__ == "__main__":
    unittest.main()
