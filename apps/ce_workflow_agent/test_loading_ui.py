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
        self.assertIn('action="/quality-time-machine/analyze"', qtm)
        self.assertIn("Đang chuẩn bị dữ liệu và phân tích rủi ro", qtm)
        self.assertIn("Bổ sung dữ liệu phân tích", qtm)
        self.assertIn('<details class="qtm-supplemental" open>', qtm)
        self.assertIn('name="mr_reference"', qtm)
        self.assertIn('class="qtm-mr-reference-input"', qtm)
        self.assertIn('name="change_context"', qtm)
        self.assertNotIn("GitLab Merge Request · Change intelligence", qtm)
        self.assertNotIn("Đọc MR và phân tích", qtm)
        self.assertNotIn("Áp dụng context thủ công", qtm)
        self.assertNotIn("group/project!IID", qtm)
        self.assertIn("skip_auto_mr=true", qtm)
        self.assertIn('id="qtm-impact-graph-board"', qtm)
        self.assertIn("drawImpactGraph", qtm)
        self.assertIn("Rủi ro P0/P1 có test đề xuất", qtm)

    def test_regression_and_jira_manual_fetches_are_cancellable(self):
        feature = self.read_template("feature_detail.html")
        design = self.read_template("test_design.html")
        self.assertIn("startRegressionLoading", feature)
        self.assertIn("signal: loadingHandle?.signal", feature)
        self.assertIn("window.CELoading?.start", design)
        self.assertIn("signal: loadingHandle?.signal", design)

    def test_each_feature_exposes_scoped_test_data_factory(self):
        feature = self.read_template("feature_detail.html")
        self.assertIn("Test Data Factory", feature)
        self.assertIn('action="/features/{{ slug }}/test-data"', feature)
        self.assertIn('data-loading-container-id="datatest-section"', feature)
        self.assertIn("Tạo test data pack", feature)
        self.assertIn("Đánh dấu đã xác minh", feature)
        self.assertIn("chưa tạo account/giao dịch/ticket thật", feature)

    def test_data_pages_mark_slow_navigation_links(self):
        for name in ("jira_list.html", "plans_list.html", "plan_detail.html"):
            with self.subTest(template=name):
                self.assertIn("data-loading-link", self.read_template(name))


if __name__ == "__main__":
    unittest.main()
