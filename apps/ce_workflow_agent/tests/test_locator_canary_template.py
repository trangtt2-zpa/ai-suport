import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent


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

    def test_run_button_disabled_while_running(self):
        template = (APP_DIR / "templates" / "locator_canary.html").read_text(encoding="utf-8")
        self.assertIn("runBtn.disabled = true", template)
        self.assertIn("runBtn.disabled = false", template)

    def test_results_escape_html_before_interpolation(self):
        template = (APP_DIR / "templates" / "locator_canary.html").read_text(encoding="utf-8")
        self.assertIn("function escapeHtml(", template)
        self.assertIn("escapeHtml(r.detail", template)


if __name__ == "__main__":
    unittest.main()
