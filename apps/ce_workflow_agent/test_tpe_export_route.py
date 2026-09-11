import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("WEB_PASSWORD", "test-password")
os.environ.setdefault("OUTAPP_TICKET_TEST_USER_ID", "250505000000976")
os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")

import app as webapp  # noqa: E402


class TpeExportConfigTest(unittest.TestCase):
    def test_tc10_is_pdf_tc11_is_excel(self):
        self.assertEqual(webapp.TPE_EXPORT_TC_CONFIG, {"TC-10": "pdf", "TC-11": "excel"})

    def test_tc10_tc11_have_only_user_id_override_field(self):
        for tc_id in ["TC-10", "TC-11"]:
            fields = webapp.TPE_TC_OVERRIDE_FIELDS[tc_id]
            self.assertEqual({f["key"] for f in fields}, {"user_id"})

    def test_tc10_tc11_present_in_regression_cases(self):
        cases = {tc["id"] for tc in webapp.REGRESSION_CASES["tpe-transaction"]}
        self.assertIn("TC-10", cases)
        self.assertIn("TC-11", cases)

    def test_tc10_tc11_marked_automated_single(self):
        cases = {tc["id"]: tc for tc in webapp.REGRESSION_CASES["tpe-transaction"]}
        self.assertEqual(cases["TC-10"]["automated"], "single")
        self.assertEqual(cases["TC-11"]["automated"], "single")


class TpeExportScaffoldStepsTest(unittest.TestCase):
    def test_returns_search_export_verify_match_keys_pending(self):
        steps = webapp._tpe_export_scaffold_test_steps("PDF")
        keys = [s["key"] for s in steps]
        self.assertEqual(keys, ["search", "export", "verify_match"])
        for step in steps:
            self.assertEqual(step["status"], "pending")
            self.assertNotIn("actual", step)


class TpeExcelExportStepsTest(unittest.TestCase):
    def test_matching_data_passes_all_steps(self):
        result = {
            "ui_total_rows": 5, "ui_headers": ["UserID", "Trạng thái"], "ui_first_row": ["u1", "SUCCESS"],
            "file_total_rows": 5, "file_headers": ["UserID", "Trạng thái"], "file_first_row": ["u1", "SUCCESS"],
            "export_file_size": 1234,
        }
        steps = webapp._tpe_excel_export_steps(result)
        self.assertEqual(steps["search"]["status"], "pass")
        self.assertEqual(steps["export"]["status"], "pass")
        self.assertEqual(steps["verify_match"]["status"], "pass")

    def test_mismatched_row_count_fails_verify_match(self):
        result = {
            "ui_total_rows": 5, "ui_headers": ["UserID", "Trạng thái"], "ui_first_row": ["u1", "SUCCESS"],
            "file_total_rows": 3, "file_headers": ["UserID", "Trạng thái"], "file_first_row": ["u1", "SUCCESS"],
            "export_file_size": 1234,
        }
        steps = webapp._tpe_excel_export_steps(result)
        self.assertEqual(steps["verify_match"]["status"], "fail")

    def test_mismatched_userid_fails_verify_match(self):
        result = {
            "ui_total_rows": 5, "ui_headers": ["UserID", "Trạng thái"], "ui_first_row": ["u1", "SUCCESS"],
            "file_total_rows": 5, "file_headers": ["UserID", "Trạng thái"], "file_first_row": ["u2", "SUCCESS"],
            "export_file_size": 1234,
        }
        steps = webapp._tpe_excel_export_steps(result)
        self.assertEqual(steps["verify_match"]["status"], "fail")

    def test_file_row_count_greater_than_ui_page_count_passes_verify_match(self):
        # ui_total_rows is a page-capped DOM count (e.g. 20 rows/page); the unpaginated export
        # file legitimately has more rows for accounts with a large total — this must pass, not
        # false-fail on exact equality.
        result = {
            "ui_total_rows": 20, "ui_headers": ["UserID", "Trạng thái"], "ui_first_row": ["u1", "SUCCESS"],
            "file_total_rows": 47, "file_headers": ["UserID", "Trạng thái"], "file_first_row": ["u1", "SUCCESS"],
            "export_file_size": 1234,
        }
        steps = webapp._tpe_excel_export_steps(result)
        self.assertEqual(steps["verify_match"]["status"], "pass")

    def test_missing_userid_and_status_columns_fails_verify_match(self):
        # If neither UI nor file has a UserID/Trạng thái column, _tpe_find_cell() returns None on
        # both sides — str(None) == str(None) must not be allowed to pass verify_match on
        # row-count alone.
        result = {
            "ui_total_rows": 5, "ui_headers": ["Something Else"], "ui_first_row": ["x"],
            "file_total_rows": 5, "file_headers": ["Something Else"], "file_first_row": ["x"],
            "export_file_size": 1234,
        }
        steps = webapp._tpe_excel_export_steps(result)
        self.assertEqual(steps["verify_match"]["status"], "fail")

    def test_empty_file_fails_export_step(self):
        result = {
            "ui_total_rows": 5, "ui_headers": ["UserID"], "ui_first_row": ["u1"],
            "file_total_rows": 0, "file_headers": [], "file_first_row": [],
            "export_file_size": 0,
        }
        steps = webapp._tpe_excel_export_steps(result)
        self.assertEqual(steps["export"]["status"], "fail")


class TpePdfExportStepsTest(unittest.TestCase):
    def test_matching_data_passes_all_steps(self):
        result = {
            "ui_total_rows": 5, "ui_headers": ["UserID", "Trạng thái"], "ui_first_row": ["u1", "SUCCESS"],
            "file_total_rows": 5, "file_text": "some header\nu1 SUCCESS 2026-01-01\n",
            "export_file_size": 999,
        }
        steps = webapp._tpe_pdf_export_steps(result)
        self.assertEqual(steps["search"]["status"], "pass")
        self.assertEqual(steps["export"]["status"], "pass")
        self.assertEqual(steps["verify_match"]["status"], "pass")

    def test_userid_missing_from_text_fails_verify_match(self):
        result = {
            "ui_total_rows": 5, "ui_headers": ["UserID", "Trạng thái"], "ui_first_row": ["u1", "SUCCESS"],
            "file_total_rows": 5, "file_text": "some header\nu2 SUCCESS 2026-01-01\n",
            "export_file_size": 999,
        }
        steps = webapp._tpe_pdf_export_steps(result)
        self.assertEqual(steps["verify_match"]["status"], "fail")

    def test_no_table_extracted_does_not_crash_and_skips_row_count(self):
        result = {
            "ui_total_rows": 5, "ui_headers": ["UserID", "Trạng thái"], "ui_first_row": ["u1", "SUCCESS"],
            "file_total_rows": None, "file_text": "u1 SUCCESS 2026-01-01\n",
            "export_file_size": 999,
        }
        steps = webapp._tpe_pdf_export_steps(result)
        self.assertIn("không trích được bảng", steps["verify_match"]["actual"])
        self.assertEqual(steps["verify_match"]["status"], "pass")


class TpeExportRegressionRunDispatchTest(unittest.IsolatedAsyncioTestCase):
    async def test_tc10_dispatches_to_pdf_export(self):
        async def fake_search_and_export_pdf(user_id):
            return {
                "ui_total_rows": 1, "ui_headers": ["UserID"], "ui_first_row": ["u1"],
                "file_total_rows": 1, "file_text": "u1\n", "export_file_size": 10,
            }

        with patch.object(webapp.btpesvc, "search_and_export_pdf", side_effect=fake_search_and_export_pdf) as mock_pdf, \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            result = await webapp.tpe_transaction_regression_run("TC-10", user="qe")
        mock_pdf.assert_called_once()
        self.assertIn("steps", result)
        self.assertEqual(set(result["steps"].keys()), {"search", "export", "verify_match"})

    async def test_tc11_dispatches_to_excel_export(self):
        async def fake_search_and_export_excel(user_id):
            return {
                "ui_total_rows": 1, "ui_headers": ["UserID"], "ui_first_row": ["u1"],
                "file_total_rows": 1, "file_headers": ["UserID"], "file_first_row": ["u1"],
                "export_file_size": 10,
            }

        with patch.object(webapp.btpesvc, "search_and_export_excel", side_effect=fake_search_and_export_excel) as mock_excel, \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            result = await webapp.tpe_transaction_regression_run("TC-11", user="qe")
        mock_excel.assert_called_once()
        self.assertIn("steps", result)

    async def test_tc10_uses_overridden_user_id(self):
        async def fake_search_and_export_pdf(user_id):
            self.assertEqual(user_id, "999999999999999")
            return {
                "ui_total_rows": 1, "ui_headers": ["UserID"], "ui_first_row": ["999999999999999"],
                "file_total_rows": 1, "file_text": "999999999999999\n", "export_file_size": 10,
            }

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
