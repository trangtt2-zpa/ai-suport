import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent


class LocatorCanaryTemplateTest(unittest.TestCase):
    def test_template_has_run_button_and_results_table(self):
        template = (APP_DIR / "templates" / "locator_canary.html").read_text(encoding="utf-8")
        self.assertIn('{% extends "base.html" %}', template)
        self.assertIn("/tools/locator-canary/run", template)
        self.assertIn('id="locator-canary-results-body"', template)
        self.assertIn('id="locator-canary-collapsed-message"', template)
        self.assertIn("CELoading", template)

    def test_nav_has_locator_canary_link(self):
        base = (APP_DIR / "templates" / "base.html").read_text(encoding="utf-8")
        self.assertIn('href="/tools/locator-canary"', base)
        self.assertIn("locator-canary", base)


if __name__ == "__main__":
    unittest.main()
