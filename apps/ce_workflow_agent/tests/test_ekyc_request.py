"""TC-21..TC-30 (Thông tin tài khoản > nhóm Yêu cầu): trang Yêu cầu KYC — phần không cần trình duyệt."""
import os
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import AsyncMock, patch

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("WEB_PASSWORD", "test-password")
os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")
os.environ.setdefault("OUTAPP_TICKET_TEST_USER_ID", "250505000000976")

from fastapi import HTTPException  # noqa: E402

import app as webapp  # noqa: E402


# Route Run giờ ghi lịch sử chạy (_recorded_run) — trỏ sang DB tạm để test không ghi vào
# .data/regression_runs.sqlite3 thật.
import tempfile as _tempfile  # noqa: E402
from services import service_regression_runs as _runsvc  # noqa: E402
_RUNS_TMP = _tempfile.TemporaryDirectory()
_RUNS_PATCH = patch.object(_runsvc, "DB_PATH", Path(_RUNS_TMP.name) / "runs.sqlite3")


def setUpModule():
    _RUNS_PATCH.start()


def tearDownModule():
    _RUNS_PATCH.stop()
    _RUNS_TMP.cleanup()
from automation import browser_ekyc_request as ek  # noqa: E402

EKYC_IDS = [f"TC-{n}" for n in range(21, 31)]


class PureChecksTest(unittest.TestCase):
    def test_parse_ui_date(self):
        self.assertEqual(ek.parse_ui_date("06/10/2026 11:46:53"), date(2026, 10, 6))
        self.assertIsNone(ek.parse_ui_date("2026-10-06"))

    def test_dates_in_range(self):
        ok = ek.check_dates_in_range("dates", ["08/06/2026 10:00", "06/08/2026"], "08/06/2026", "06/08/2026")
        self.assertEqual(ok["status"], "pass")
        bad = ek.check_dates_in_range("dates", ["07/06/2026 10:00"], "08/06/2026", "06/08/2026")
        self.assertEqual(bad["status"], "fail")
        self.assertIn("ngoài khoảng", bad["actual"])
        self.assertEqual(ek.check_dates_in_range("dates", [], "08/06/2026", "06/08/2026")["status"], "fail")

    def test_column_all(self):
        self.assertEqual(ek.check_column_all("v", ["AUTO_APPROVED"] * 3, lambda c: c.startswith("AUTO_APPROVE"), "x")["status"], "pass")
        r = ek.check_column_all("v", ["AUTO_APPROVED", "REJECTED"], lambda c: c.startswith("AUTO_APPROVE"), "x")
        self.assertEqual(r["status"], "fail")
        self.assertIn("REJECTED", r["actual"])
        self.assertEqual(ek.check_column_all("v", [], lambda c: True, "x")["status"], "fail")

    def test_default_ranges(self):
        lo, hi = (ek.parse_ui_date(d) for d in ek.DEFAULT_RANGE)
        self.assertLessEqual((hi - lo).days, 60)
        lo, hi = (ek.parse_ui_date(d) for d in ek.OVER_60_RANGE)
        self.assertGreater((hi - lo).days, 60)


class CasesWiringTest(unittest.TestCase):
    def test_cases_in_yeu_cau_group_and_runnable(self):
        cases = {c["id"]: c for c in webapp._grouped_regression_cases("user-query")}
        for tc in EKYC_IDS:
            self.assertEqual(cases[tc]["group"], "Yêu cầu", tc)
            self.assertEqual(cases[tc]["automated"], "single", tc)
            self.assertIn(tc, webapp.EKYC_TC_RUNNERS)
            keys = [s["key"] for s in cases[tc]["test_steps"]]
            self.assertEqual(len(keys), len(set(keys)), tc)

    def test_override_defaults(self):
        with patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _s, _t, _k, d: d):
            values = {tc: webapp._resolve_override_values("user-query", tc) for tc in EKYC_IDS}
        self.assertEqual(values["TC-21"], {})
        self.assertEqual((values["TC-23"]["date_from"], values["TC-23"]["date_to"]), ek.DEFAULT_RANGE)
        self.assertEqual((values["TC-27"]["date_from"], values["TC-27"]["date_to"]), ek.OVER_60_RANGE)
        self.assertEqual(values["TC-24"]["status"], "AUTO_APPROVE")
        self.assertEqual(values["TC-25"]["kyc_source"], "6 - ")
        self.assertEqual(values["TC-28"]["status"], "POSTPONE_REJECT")

    def test_test_data_shows_override_values(self):
        with patch.object(webapp.tdovsvc, "list_overrides", return_value={("TC-23", "date_from"): "01/07/2026"}):
            cases = {c["id"]: c for c in webapp._grouped_regression_cases("user-query")}
        entry = next(e for e in cases["TC-23"]["test_data"] if e.get("key") == "date_from")
        self.assertEqual(entry["value"], "01/07/2026")


class CaseSelectTest(unittest.TestCase):
    def test_user_query_uses_case_select_instead_of_group_run_buttons(self):
        t = (APP_DIR / "templates" / "feature_detail.html").read_text(encoding="utf-8")
        self.assertIn("{% set case_select = slug in ('freeze-balance', 'money-recovery', 'user-query', 'outapp-ticket', 'tpe-transaction') %}", t)
        self.assertIn("{% for g in regression_groups if not case_select %}", t)


class RouteTest(unittest.IsolatedAsyncioTestCase):
    async def test_checks_become_steps(self):
        fake = AsyncMock(return_value={"checks": [ek.check("search", True, "API trả 5"), ek.check("dates", False, "ngoài khoảng")]})
        with patch.object(webapp.bekycsvc, "tc23_search_all", fake), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _s, _t, _k, d: d):
            res = await webapp.user_query_regression_run(None, "TC-23", user="qe")
        fake.assert_awaited_once_with(*ek.DEFAULT_RANGE)
        self.assertFalse(res["passed"])
        self.assertEqual(res["steps"], {"search": {"status": "pass", "actual": "API trả 5"},
                                        "dates": {"status": "fail", "actual": "ngoài khoảng"}})

    async def test_browser_error_is_400(self):
        with patch.object(webapp.bekycsvc, "tc21_open_page", AsyncMock(side_effect=ek.BrowserEkycError("mất mạng"))):
            with self.assertRaises(HTTPException) as cm:
                await webapp.user_query_regression_run(None, "TC-21", user="qe")
        self.assertEqual(cm.exception.status_code, 400)
        self.assertIn("mất mạng", cm.exception.detail)


if __name__ == "__main__":
    unittest.main()


class RunHistoryTest(unittest.IsolatedAsyncioTestCase):
    async def test_legacy_runs_are_recorded(self):
        fake = AsyncMock(return_value={"checks": [ek.check("menu", True, "Breadcrumb đúng"), ek.check("tables", False, "thiếu bảng")]})
        with patch.object(webapp.bekycsvc, "tc21_open_page", fake):
            await webapp.user_query_regression_run(None, "TC-21", user="qe")
        run = _runsvc.latest("user-query")["TC-21"]
        self.assertEqual(run["status"], "fail")
        self.assertIn("✅ Breadcrumb đúng", run["summary"])
        self.assertIn("❌ thiếu bảng", run["summary"])
        self.assertEqual(run["user"], "qe")

    async def test_automation_error_recorded_as_fail(self):
        with patch.object(webapp.bekycsvc, "tc22_filter_options", AsyncMock(side_effect=ek.BrowserEkycError("mất mạng"))):
            with self.assertRaises(HTTPException):
                await webapp.user_query_regression_run(None, "TC-22", user="qe")
        run = _runsvc.latest("user-query")["TC-22"]
        self.assertEqual((run["status"], run["summary"]), ("fail", "Lỗi: mất mạng"))

    async def test_tpe_run_recorded_and_shown_as_last_run(self):
        async def fake_search(*a, **k):
            return {"total_rows": 1, "headers": ["Mã giao dịch"], "first_row": ["260730000001405"],
                    "info_type": "TransID", "search_value": "260730000001405"}
        with patch.object(webapp.btpesvc, "search_transactions", side_effect=fake_search), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _s, _t, _k, d: d):
            await webapp.tpe_transaction_regression_run("TC-04", user="qe")
        self.assertIn("TC-04", _runsvc.latest("tpe-transaction"))
        cases = {c["id"]: c for c in webapp._grouped_regression_cases("tpe-transaction")}
        self.assertIn("PASS", cases["TC-04"]["last_run"])

    def test_summary_rules(self):
        self.assertEqual(webapp._legacy_run_summary({"passed": True, "steps": {}}), ("pass", "Chạy xong, không lỗi"))
        st, s = webapp._legacy_run_summary({"steps": {"a": {"status": "pass", "actual": "x"}, "b": {"status": "fail", "actual": "y"}}})
        self.assertEqual((st, s), ("fail", "✅ x\n❌ y"))
