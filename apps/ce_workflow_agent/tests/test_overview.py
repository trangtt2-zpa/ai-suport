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
from routers import overview as overview_routes  # noqa: E402
from services import service_overview as ovsvc  # noqa: E402
from services import service_regression_runs as runsvc  # noqa: E402

_DESIGN = """# F

| Mã | Use case | Scenario |
|---|---|---|
| SC-1 | UC | Tạo |

| Mã | Scenario | Tiêu đề | Duyệt |
|---|---|---|---|
| TC-X-001 | SC-1 | a | Đã duyệt |
| TC-X-002 | SC-1 | b — lỗi BUG-X-01 | Chờ dev |
| TC-X-003 | SC-1 | c — BUG-X-01, BUG-X-02 | Đã duyệt |
"""


class ServiceOverviewTest(unittest.TestCase):
    def test_counts_testcases_and_unique_bugs(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "f.md"
            p.write_text(_DESIGN, encoding="utf-8")
            self.assertEqual(ovsvc.testcase_count(p), 3)
            self.assertEqual(ovsvc.bug_ids([p, p]), {"BUG-X-01", "BUG-X-02"})

    def test_missing_file_counts_none(self):
        self.assertIsNone(ovsvc.testcase_count(Path("/nonexistent/x.md")))
        self.assertEqual(ovsvc.bug_ids([Path("/nonexistent/x.md")]), set())

    def test_latest_summary(self):
        latest = {"A": {"status": "pass"}, "B": {"status": "fail"}, "C": {"status": "pass"}}
        self.assertEqual(ovsvc.latest_summary(latest), {"pass": 2, "fail": 1, "total": 3})
        self.assertIsNone(ovsvc.latest_summary({}))


class RunTotalsTest(unittest.TestCase):
    def test_totals(self):
        with tempfile.TemporaryDirectory() as d, \
             patch.object(runsvc, "DB_PATH", Path(d) / "r.sqlite3"):
            self.assertEqual(runsvc.totals(), {"runs": 0, "avg_s": None})
            runsvc.record("s", "TC-1", "2026-10-05T10:00:00", 10.0, "pass", "", "u")
            runsvc.record("s", "TC-1", "2026-10-05T10:01:00", 30.0, "fail", "", "u")
            self.assertEqual(runsvc.totals(), {"runs": 2, "avg_s": 20})


class OverviewPageTest(unittest.TestCase):
    def _ctx(self):
        captured = {}

        def fake_render(request, template, **ctx):
            captured.update(ctx, template=template)
            return ctx

        class Req:
            session = {}
        with patch.object(overview_routes, "render", side_effect=fake_render):
            webapp.overview(Req(), user="qe")
        return captured

    def test_real_numbers_from_repo_files(self):
        ctx = self._ctx()
        self.assertEqual(ctx["template"], "overview.html")
        self.assertEqual(ctx["section"], "overview")
        rows = {r["slug"]: r for r in ctx["rows"]}
        self.assertEqual(list(rows), ["user-query", "tpe-transaction", "outapp-ticket",
                                      "freeze-balance", "money-recovery",
                                      "submit-ticket", "chatbot", "livechat"])
        self.assertEqual(rows["money-recovery"]["designed"], 144)
        self.assertEqual(rows["outapp-ticket"]["title"], "Quản lý chứng từ")
        self.assertEqual(ctx["stats"]["designed"], sum(r["designed"] for r in ctx["rows"]))
        self.assertGreaterEqual(ctx["stats"]["bugs"], 43)
        self.assertEqual(ctx["stats"]["automated"], sum(r["automated"] for r in ctx["rows"]))

    def test_automated_count_matches_feature_page_logic(self):
        # TC-MR "Đã duyệt" có handler + TC cũ chưa bị thay = số case có nút Run trên tab Automation Test.
        approved = {c["id"] for c in webapp._test_design_regression_cases("money-recovery")}
        handled = approved & set(webapp.rrsvc.HANDLERS)
        legacy = [c for c in webapp.REGRESSION_CASES["money-recovery"] if c.get("automated")
                  and not set(webapp.RECOVERY_LEGACY_REPLACED_BY.get(c["id"], [c["id"]])) <= handled]
        self.assertEqual(webapp._automated_case_count("money-recovery"), len(handled) + len(legacy))
        uq = [c for c in webapp.REGRESSION_CASES["user-query"]
              if c.get("automated") and c["id"] not in webapp.USER_QUERY_HIDDEN_TCS]
        self.assertEqual(webapp._automated_case_count("user-query"), len(uq))

    def test_one_broken_number_does_not_break_page(self):
        with patch.object(runsvc, "totals", side_effect=RuntimeError("db")), \
             patch.object(runsvc, "latest", side_effect=RuntimeError("db")):
            ctx = self._ctx()
        self.assertIsNone(ctx["stats"]["runs"])
        self.assertTrue(all(r["last"] is None for r in ctx["rows"]))

    def test_template_has_hero_cards_table_and_journey(self):
        t = (APP_DIR / "templates" / "overview.html").read_text(encoding="utf-8")
        for href in ("/kb", "/features/money-recovery?tab=regression", "/quality-time-machine",
                     "/jira", "/test-design", "/features/money-recovery?tab=testdesign"):
            self.assertIn(f'href="{href}"', t)
        self.assertIn("phát hiện lỗi", t)
        self.assertNotIn("chưa automation", t)  # In-app giờ là các dòng thật trong bảng

    def test_inapp_rows_show_real_automation_and_runs(self):
        # Chatbot TC-01/TC-04 chạy thật trên Zalopay web QC → phải tính là case đã tự động, không
        # còn hiện "chưa automation" cho cả nhóm In-app.
        rows = {r["slug"]: r for r in self._ctx()["rows"]}
        self.assertTrue(rows["chatbot"]["title"].startswith("In-app"))
        self.assertGreaterEqual(rows["chatbot"]["automated"], 2)
        self.assertEqual(rows["chatbot"]["automated"], webapp._automated_case_count("chatbot"))


class NavigationTest(unittest.TestCase):
    def test_login_lands_on_overview_and_brand_links_there(self):
        import inspect
        self.assertIn('next: str = Form("/overview")', inspect.getsource(webapp.login_submit))
        self.assertIn('next: str = "/overview"', inspect.getsource(webapp.login_form))
        base = (APP_DIR / "templates" / "base.html").read_text(encoding="utf-8")
        brand = base[base.index('<div class="sidebar-brand">'):]
        self.assertIn('<a href="/overview"', brand[:300])
        nav = base[base.index('<nav class="sidenav">'):]
        self.assertLess(nav.index('href="/overview"'), nav.index('<div class="sidenav-group">'))


if __name__ == "__main__":
    unittest.main()
