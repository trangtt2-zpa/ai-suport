import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("WEB_PASSWORD", "test-password")
os.environ.setdefault("OUTAPP_TICKET_TEST_USER_ID", "250505000000976")
os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")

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


class TpeExportConfigTest(unittest.TestCase):
    def test_tc10_is_pdf_tc11_is_excel(self):
        self.assertEqual(webapp.TPE_EXPORT_TC_CONFIG, {"TC-10": "pdf", "TC-11": "excel"})

    def test_tc10_tc11_have_user_id_and_date_range_fields(self):
        for tc_id in ["TC-10", "TC-11"]:
            fields = webapp.TPE_TC_OVERRIDE_FIELDS[tc_id]
            self.assertEqual({f["key"] for f in fields}, {"user_id", "date_from", "date_to"})

    def test_tc10_tc11_present_in_regression_cases(self):
        cases = {tc["id"] for tc in webapp.REGRESSION_CASES["tpe-transaction"]}
        self.assertIn("TC-10", cases)
        self.assertIn("TC-11", cases)

    def test_tc10_tc11_marked_automated_single(self):
        cases = {tc["id"]: tc for tc in webapp.REGRESSION_CASES["tpe-transaction"]}
        self.assertEqual(cases["TC-10"]["automated"], "single")
        self.assertEqual(cases["TC-11"]["automated"], "single")


class TpeExportScaffoldStepsTest(unittest.TestCase):
    def test_returns_search_export_keys_pending(self):
        # No verify_match step — data comparison was dropped 2026-09-11 (unreliable to automate
        # given translated status text, variable header names, and file/UI row-count mismatch).
        steps = webapp._tpe_export_scaffold_test_steps("PDF")
        keys = [s["key"] for s in steps]
        self.assertEqual(keys, ["search", "export"])
        for step in steps:
            self.assertEqual(step["status"], "pending")
            self.assertNotIn("actual", step)


class TpeExcelExportStepsTest(unittest.TestCase):
    def test_search_and_export_pass_with_results_and_nonempty_file(self):
        result = {"ui_total_rows": 5, "export_file_size": 1234}
        steps = webapp._tpe_excel_export_steps(result)
        self.assertEqual(steps["search"]["status"], "pass")
        self.assertEqual(steps["export"]["status"], "pass")
        self.assertNotIn("verify_match", steps)

    def test_search_fails_when_no_rows(self):
        result = {"ui_total_rows": 0, "export_file_size": 1234}
        steps = webapp._tpe_excel_export_steps(result)
        self.assertEqual(steps["search"]["status"], "fail")

    def test_export_fails_when_file_empty(self):
        result = {"ui_total_rows": 5, "export_file_size": 0}
        steps = webapp._tpe_excel_export_steps(result)
        self.assertEqual(steps["export"]["status"], "fail")


class TpePdfExportStepsTest(unittest.TestCase):
    def test_search_and_export_pass_with_results_and_nonempty_file(self):
        result = {"ui_total_rows": 5, "export_file_size": 999}
        steps = webapp._tpe_pdf_export_steps(result)
        self.assertEqual(steps["search"]["status"], "pass")
        self.assertEqual(steps["export"]["status"], "pass")
        self.assertNotIn("verify_match", steps)

    def test_search_fails_when_no_rows(self):
        result = {"ui_total_rows": 0, "export_file_size": 999}
        steps = webapp._tpe_pdf_export_steps(result)
        self.assertEqual(steps["search"]["status"], "fail")

    def test_export_fails_when_file_empty(self):
        result = {"ui_total_rows": 5, "export_file_size": 0}
        steps = webapp._tpe_pdf_export_steps(result)
        self.assertEqual(steps["export"]["status"], "fail")


class TpeExportRegressionRunDispatchTest(unittest.IsolatedAsyncioTestCase):
    async def test_tc10_dispatches_to_pdf_export(self):
        async def fake_search_and_export_pdf(user_id, date_from=None, date_to=None):
            return {"ui_total_rows": 1, "export_file_size": 10}

        with patch.object(webapp.btpesvc, "search_and_export_pdf", side_effect=fake_search_and_export_pdf) as mock_pdf, \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            result = await webapp.tpe_transaction_regression_run("TC-10", user="qe")
        mock_pdf.assert_called_once()
        # Xuất file tra theo UserID → cùng khoảng Thời gian mặc định 07/2026.
        self.assertEqual(mock_pdf.call_args.kwargs, {"date_from": "01/07/2026", "date_to": "31/07/2026"})
        self.assertIn("steps", result)
        self.assertEqual(set(result["steps"].keys()), {"search", "export"})

    async def test_tc11_dispatches_to_excel_export(self):
        async def fake_search_and_export_excel(user_id, date_from=None, date_to=None):
            return {"ui_total_rows": 1, "export_file_size": 10}

        with patch.object(webapp.btpesvc, "search_and_export_excel", side_effect=fake_search_and_export_excel) as mock_excel, \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            result = await webapp.tpe_transaction_regression_run("TC-11", user="qe")
        mock_excel.assert_called_once()
        self.assertIn("steps", result)

    async def test_tc10_uses_overridden_user_id(self):
        async def fake_search_and_export_pdf(user_id, date_from=None, date_to=None):
            self.assertEqual(user_id, "999999999999999")
            return {"ui_total_rows": 1, "export_file_size": 10}

        def fake_get_current_value(_feature, tc_id, field_key, default):
            if tc_id == "TC-10" and field_key == "user_id":
                return "999999999999999"
            return default

        with patch.object(webapp.btpesvc, "search_and_export_pdf", side_effect=fake_search_and_export_pdf), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=fake_get_current_value):
            await webapp.tpe_transaction_regression_run("TC-10", user="qe")

    async def test_tc01_still_uses_original_fallback_branch(self):
        # Confirm the new TPE_EXPORT_TC_CONFIG branch doesn't shadow the existing TC-01 flow.
        async def fake_search_transactions(user_id, info_type=None, search_value=None, date_from=None, date_to=None, verify_ref_detail=False):
            return {"total_rows": 1, "headers": [], "first_row": []}

        with patch.object(webapp.btpesvc, "search_transactions", side_effect=fake_search_transactions), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            result = await webapp.tpe_transaction_regression_run("TC-01", user="qe")
        self.assertEqual(set(result["steps"].keys()), {"login", "search", "verify_row"})


if __name__ == "__main__":
    unittest.main()
