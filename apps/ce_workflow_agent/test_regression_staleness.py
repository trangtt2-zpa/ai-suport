import os
import sys
import unittest
import unittest.mock
from datetime import date, timedelta
from pathlib import Path

from jinja2 import Environment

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


class FeatureDetailStalenessTemplateTest(unittest.TestCase):
    """Renders the actual staleness-badge block out of feature_detail.html through Jinja2,
    rather than just grepping the raw template source — a raw substring check on
    'var(--warn)' can never fail on its own since that CSS var was already used by the
    pre-existing doc-staleness banner before this feature existed. Rendering with real
    `tc.staleness` values and asserting on the *output* actually exercises the new
    {% if tc.staleness.stale %} branching logic."""

    @classmethod
    def setUpClass(cls):
        # Line-based extraction, not a naive `.*?{% endif %}` regex: the inner div has several
        # single-line inline conditionals of its own (muted/warn-color/emoji), each closed by
        # its own `{% endif %}` on the SAME line — a non-greedy regex would stop at the first
        # of those and truncate the block before its own closing `{% endif %}` on the next line.
        # So instead: find the line that is exactly `{% if tc.staleness %}` and take lines up
        # to (and including) the next line that is exactly `{% endif %}`.
        lines = (APP_DIR / "templates" / "feature_detail.html").read_text(encoding="utf-8").splitlines()
        start = next(i for i, line in enumerate(lines) if line.strip() == "{% if tc.staleness %}")
        end = next(i for i in range(start + 1, len(lines)) if lines[i].strip() == "{% endif %}")
        cls.block_source = "\n".join(lines[start:end + 1])

    def _render(self, staleness):
        env = Environment(autoescape=True)
        template = env.from_string(self.block_source)
        return template.render(tc={"id": "TC-01", "staleness": staleness})

    def test_block_source_sanity(self):
        # Quick sanity check that we extracted the right block before rendering it below.
        self.assertIn("{% if tc.staleness %}", self.block_source)
        self.assertIn("tc.staleness.verified", self.block_source)
        self.assertIn("tc.staleness.stale", self.block_source)
        self.assertIn("tc.staleness.days_since", self.block_source)

    def test_renders_warning_badge_when_stale(self):
        output = self._render({"verified": "2026-01-01", "stale": True, "days_since": 232})
        self.assertIn("⚠️", output)
        self.assertIn("color:var(--warn)", output)
        self.assertIn("232 ngày trước", output)

    def test_renders_muted_badge_when_not_stale(self):
        output = self._render({"verified": "2026-08-01", "stale": False, "days_since": 5})
        self.assertIn('class="muted"', output)
        self.assertNotIn("⚠️", output)
        self.assertNotIn("color:var(--warn)", output)

    def test_renders_nothing_when_no_staleness(self):
        output = self._render(None)
        self.assertEqual(output.strip(), "")


if __name__ == "__main__":
    unittest.main()
