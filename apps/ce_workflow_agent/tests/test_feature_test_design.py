import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("WEB_PASSWORD", "test-password")
os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")

import app as webapp  # noqa: E402
from routers import features as feature_routes  # noqa: E402
from services import service_docs as docsvc  # noqa: E402


class LoadTestDesignTest(unittest.TestCase):
    def test_path_is_test_design_subfolder_with_same_file_name(self):
        path = docsvc.test_design_path("/x/docs/features/freeze_balance.md")
        self.assertEqual(path, Path("/x/docs/features/test_design/freeze_balance.md"))

    def test_returns_none_when_file_missing(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(docsvc.load_test_design(Path(d) / "chatbot.md"))

    def test_raw_html_in_content_is_escaped(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "test_design").mkdir()
            (Path(d) / "test_design" / "f.md").write_text(
                "| Mã | Bước |\n|---|---|\n| TC-1 | Nhập <script>alert(1)</script> |\n", encoding="utf-8")
            text = docsvc.load_test_design(Path(d) / "f.md")
        self.assertNotIn("<script>", text)
        self.assertIn("&lt;script>", text)

    def test_every_feature_with_automation_has_a_test_design_file(self):
        for slug in ["outapp-ticket", "freeze-balance", "money-recovery", "user-query", "tpe-transaction"]:
            path = docsvc.test_design_path(webapp.MAIN_FEATURES[slug]["doc_path"])
            self.assertTrue(path.exists(), f"missing test design for {slug}: {path}")


class _Req:
    def __init__(self, tab=None):
        self.query_params = {"tab": tab} if tab else {}
        self.session = {}


class FeatureDetailTestDesignTabTest(unittest.IsolatedAsyncioTestCase):
    async def _render_ctx(self, slug, tab=None):
        captured = {}

        def fake_render(request, template, **ctx):
            captured.update(ctx)
            return ctx

        with patch.object(feature_routes, "render", side_effect=fake_render), \
             patch.object(feature_routes, "_check_staleness", return_value=None):
            await webapp.feature_detail(_Req(tab), slug, user="qe")
        return captured

    async def test_old_datatest_link_opens_automation_tab_with_panel_open(self):
        ctx = await self._render_ctx("user-query", tab="datatest")
        self.assertEqual(ctx["initial_tab"], "regression")
        self.assertTrue(ctx["open_test_data"])
        ctx = await self._render_ctx("user-query")
        self.assertFalse(ctx["open_test_data"])

    async def test_testdesign_tab_falls_back_when_feature_has_no_test_design(self):
        ctx = await self._render_ctx("chatbot", tab="testdesign")
        self.assertEqual(ctx["initial_tab"], "regression")

    async def test_testdesign_tab_selectable_and_rendered_as_tables(self):
        ctx = await self._render_ctx("freeze-balance", tab="testdesign")
        self.assertEqual(ctx["initial_tab"], "testdesign")
        self.assertIn("<table>", ctx["test_design_html"])
        self.assertIn("TC-FB-001", ctx["test_design_html"])
        self.assertNotIn("<script>", ctx["test_design_html"])

    async def test_feature_without_design_file_gets_none(self):
        ctx = await self._render_ctx("chatbot")
        self.assertIsNone(ctx["test_design_html"])


class TemplateTest(unittest.TestCase):
    def test_tab_order_and_switchable(self):
        # 4 tab (2026-10-05): Knowledge, Test Process, Test Design, Automation Test — "Update Data"
        # đã gộp vào tab Automation Test thành khối "⚙️ Dữ liệu test" thu gọn.
        t = (APP_DIR / "templates" / "feature_detail.html").read_text(encoding="utf-8")
        order = [t.index(f'data-tab="{k}"') for k in ("knowledge", "test", "testdesign", "regression")]
        self.assertEqual(order, sorted(order))
        self.assertNotIn('data-tab="datatest"', t)

    def test_test_data_panel_lives_inside_automation_tab_collapsed(self):
        t = (APP_DIR / "templates" / "feature_detail.html").read_text(encoding="utf-8")
        reg = t.index('id="regression-section"')
        panel = t.index('<details class="test-data-factory test-data-panel" id="datatest-section"')
        cases = t.index("{% if regression_cases %}", reg)
        self.assertLess(reg, panel)
        self.assertLess(panel, cases)
        self.assertIn("{{ 'open' if open_test_data else '' }}", t[panel:panel + 200])

    def test_test_design_tab_hidden_without_content(self):
        t = (APP_DIR / "templates" / "feature_detail.html").read_text(encoding="utf-8")
        i = t.index('data-tab="testdesign"')
        self.assertIn("{% if test_design_html %}", t[i - 400:i])
        self.assertIn('id="testdesign-section"', t)
        self.assertIn("'testdesign'", t[t.index("function showFeatureTab"):])


if __name__ == "__main__":
    unittest.main()
