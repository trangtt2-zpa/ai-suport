import unittest
from pathlib import Path


APP_DIR = Path(__file__).resolve().parent.parent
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
        qc_report = self.read_template("qc_report.html")
        self.assertIn('data-loading-container-id="kb-results-workspace"', kb)
        self.assertIn('data-loading-container-id="test-design-results-workspace"', design)
        self.assertIn('data-loading-container-id="qtm-results-workspace"', qtm)
        self.assertIn('data-loading-container-id="qc-report-workspace"', qc_report)
        for template, form_marker, results_marker in (
            (kb, '<form class="toolbar"', '<div class="ai-results-workspace" id="kb-results-workspace"'),
            (design, '<form class="toolbar"', '<div class="ai-results-workspace" id="test-design-results-workspace"'),
            (qtm, 'id="qtm-form"', '<div class="qtm-results-workspace" id="qtm-results-workspace"'),
        ):
            with self.subTest(results_marker=results_marker):
                self.assertLess(template.index(form_marker), template.index(results_marker))
                self.assertLess(template.index("</form>", template.index(form_marker)), template.index(results_marker))
        self.assertIn('action="/quality-time-machine/analyze"', qtm)
        self.assertIn("Đang chuẩn bị dữ liệu và phân tích rủi ro", qtm)
        self.assertIn("Thêm MR hoặc mô tả kỹ thuật", qtm)
        self.assertIn('<details class="qtm-supplemental" {{ \'open\' if context_id else \'\' }}>', qtm)
        self.assertIn("Từ một Jira ticket đến checklist theo rủi ro", qtm)
        self.assertIn("QTM đưa ra giả thuyết để QE kiểm chứng", qtm)
        self.assertIn("<strong><b>1</b> Nhập Jira key</strong>", qtm)
        self.assertIn("mẫu lỗi từng xảy ra", qtm)
        self.assertNotIn("<li><b>1</b><span>", qtm)
        self.assertIn("Việc nên làm tiếp", qtm)
        self.assertIn("Tạo checklist từ kết quả này", qtm)
        self.assertIn("Điểm ưu tiên", qtm)
        self.assertIn('name="mr_reference"', qtm)
        self.assertIn('class="qtm-mr-reference-input"', qtm)
        self.assertIn('name="change_context"', qtm)
        self.assertNotIn("GitLab Merge Request · Change intelligence", qtm)
        self.assertNotIn("Đọc MR và phân tích", qtm)
        self.assertNotIn("Áp dụng context thủ công", qtm)
        self.assertNotIn("group/project!IID", qtm)
        self.assertNotIn("Microsoft Teams", qtm)
        self.assertNotIn("sync-teams", qtm)
        self.assertIn("skip_auto_mr=true", qtm)
        self.assertIn('id="qtm-impact-graph-board"', qtm)
        self.assertIn("drawImpactGraph", qtm)
        self.assertIn("Rủi ro P0/P1 có test đề xuất", qtm)

    def test_jira_detail_loading_does_not_cover_ticket_title(self):
        detail = self.read_template("jira_detail.html")
        title_index = detail.index("<h1>")
        workspace_open_index = detail.index('id="jira-detail-workspace"')
        self.assertLess(title_index, workspace_open_index,
                         "title h1 phải nằm TRƯỚC (ngoài) workspace bị mascot che")
        self.assertIn('data-loading-container-id="jira-detail-workspace"', detail)
        self.assertEqual(
            detail.count('data-loading-container-id="jira-detail-workspace"'), 2,
            "cả 2 nút 'Phân tích rủi ro' và 'Design Checklist cơ bản' đều phải scope loading vào "
            "workspace, không che toàn trang (bao gồm title)",
        )
        # .app-loading dùng position:absolute; inset:0 — nếu #jira-detail-workspace không có
        # position:relative (qua thuộc tính data-loading-container, xem style.css), overlay sẽ
        # thoát ra ngoài che hết trang thay vì chỉ che đúng workspace này (bug thật gặp lúc fix).
        self.assertIn('id="jira-detail-workspace" data-loading-container', detail)

    def test_qtm_guide_does_not_wait_for_end_of_page_event_binding(self):
        base = self.read_template("base.html")
        qtm = self.read_template("quality_time_machine.html")
        guide = self.read_template("_quality_time_machine_guide.html")
        self.assertIn("window.CEDialog", base)
        self.assertIn("typeof dialog.showModal === 'function'", base)
        self.assertIn("onclick=\"window.CEDialog.open('qtm-guide-dialog')\"", qtm)
        self.assertIn("onclick=\"window.CEDialog.close('qtm-guide-dialog')\"", guide)
        self.assertLess(qtm.index('{% include "_quality_time_machine_guide.html" %}'), qtm.index('id="qtm-guide-open"'))
        self.assertNotIn("guideOpenButton.addEventListener", qtm)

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
        self.assertIn('data-loading-container-id="datatest-results-workspace"', feature)
        self.assertIn('id="datatest-results-workspace" data-loading-container', feature)
        self.assertNotIn('id="datatest-section" data-loading-container', feature)
        self.assertIn("Tạo test data pack", feature)
        self.assertIn("Đánh dấu đã xác minh", feature)
        self.assertIn("chưa tạo account/giao dịch/ticket thật", feature)

    def test_data_pages_mark_slow_navigation_links(self):
        for name in ("jira_list.html", "plans_list.html", "plan_detail.html"):
            with self.subTest(template=name):
                self.assertIn("data-loading-link", self.read_template(name))


if __name__ == "__main__":
    unittest.main()
