import unittest
from pathlib import Path


APP_DIR = Path(__file__).resolve().parent
TEMPLATES = APP_DIR / "templates"


class LoadingUiContractTest(unittest.TestCase):
    def read_template(self, name: str) -> str:
        return (TEMPLATES / name).read_text(encoding="utf-8")

    def test_shared_loading_supports_forms_links_and_manual_fetches(self):
        base = self.read_template("base.html")
        self.assertIn("window.CELoading", base)
        self.assertIn("a[data-loading-link]", base)
        self.assertIn("new AbortController()", base)
        self.assertIn("startChillMusic()", base)
        self.assertIn('id="system-bot-mascot"', base)
        css = (APP_DIR / "static" / "style.css").read_text(encoding="utf-8")
        self.assertIn("system-bot-idle-hop", css)
        self.assertNotIn("system-bot-patrol-horizontal", css)
        self.assertIn("moveSystemBotToLoadingContent", base)
        self.assertIn("restoreSystemBotHome", base)
        self.assertIn("system-bot-in-loading-track", css)

    def test_ai_workspaces_keep_loading_inside_result_container(self):
        kb = self.read_template("kb.html")
        design = self.read_template("test_design.html")
        qtm = self.read_template("quality_time_machine.html")
        self.assertIn('data-loading-container-id="kb-results-workspace"', kb)
        self.assertIn('data-loading-container-id="test-design-results-workspace"', design)
        self.assertIn('data-loading-container-id="qtm-results-workspace"', qtm)

    def test_regression_and_jira_manual_fetches_are_cancellable(self):
        feature = self.read_template("feature_detail.html")
        design = self.read_template("test_design.html")
        self.assertIn("startRegressionLoading", feature)
        self.assertIn("signal: loadingHandle?.signal", feature)
        self.assertIn("window.CELoading?.start", design)
        self.assertIn("signal: loadingHandle?.signal", design)

    def test_regression_ui_distinguishes_real_automation_from_simulation(self):
        feature = self.read_template("feature_detail.html")
        self.assertIn("Automation thật · API/Browser", feature)
        self.assertIn("Automation thật · Browser", feature)
        self.assertIn("Mô phỏng UI · không phải evidence", feature)
        self.assertIn("không được dùng làm bằng chứng release", feature)

    def test_data_pages_mark_slow_navigation_links(self):
        for name in ("jira_list.html", "plans_list.html", "plan_detail.html"):
            with self.subTest(template=name):
                self.assertIn("data-loading-link", self.read_template(name))


if __name__ == "__main__":
    unittest.main()
