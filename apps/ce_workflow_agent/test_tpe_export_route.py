import os
import sys
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
