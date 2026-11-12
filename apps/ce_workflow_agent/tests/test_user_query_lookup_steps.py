import os
import sys
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("WEB_PASSWORD", "test-password")
os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")

import app as webapp  # noqa: E402


class UserQueryLookupStepsTest(unittest.TestCase):
    """_user_query_lookup_steps() builds the per-row "steps" breakdown for TC-01/02/04/05/06 of
    User Query — before this existed, every row of these TCs shared "key": "run" and the backend
    route returned 1 flat dict, so the frontend's fallback path stamped the SAME raw JSON text
    into every row (bug report: running TC-01 showed 1 identical actual result across all 5 rows).
    """

    def test_returns_none_for_unrelated_tc(self):
        self.assertIsNone(webapp._user_query_lookup_steps("TC-07", {}))
        self.assertIsNone(webapp._user_query_lookup_steps("TC-03", {"fields": {"UserID": "1"}}))

    def test_tc02_has_only_search_and_verify_userid_keys(self):
        result = {"user_id": "250505000000976", "fields": {"UserID": "250505000000976", "Trạng thái": "Đang hoạt động"}}
        steps = webapp._user_query_lookup_steps("TC-02", result)
        self.assertEqual(set(steps.keys()), {"search", "verify_userid"})
        self.assertEqual(steps["search"]["status"], "pass")
        self.assertIn("UserID: 250505000000976", steps["search"]["actual"])
        self.assertEqual(steps["verify_userid"]["status"], "pass")
        self.assertIn("250505000000976", steps["verify_userid"]["actual"])

    def test_tc02_search_actual_reports_missing_fields_honestly(self):
        result = {"user_id": "250505000000976", "fields": {}}
        steps = webapp._user_query_lookup_steps("TC-02", result)
        self.assertIn("không đọc được field nào", steps["search"]["actual"])

    def test_tc01_adds_login_kyc_modal_and_sections_keys(self):
        result = {
            "user_id": "250505000000976",
            "fields": {"UserID": "250505000000976"},
            "kyc_detail": {"opened": True, "closed": True, "detail": "..."},
            "sections": [
                {"title": "Yêu cầu từ người dùng", "ok": True, "detail": None},
                {"title": "Thông tin liên kết", "ok": True, "detail": None},
            ],
        }
        steps = webapp._user_query_lookup_steps("TC-01", result)
        self.assertEqual(
            set(steps.keys()),
            {"login", "search", "verify_userid", "kyc_modal", "sections"},
        )
        self.assertIn("mở và đóng lại thành công", steps["kyc_modal"]["actual"])
        self.assertIn("2/2 section mở OK", steps["sections"]["actual"])
        self.assertIn("Yêu cầu từ người dùng", steps["sections"]["actual"])

    def test_tc01_reports_no_kyc_tag_and_no_sections_without_inventing_a_failure(self):
        result = {"user_id": "250505000000976", "fields": {"UserID": "250505000000976"},
                   "kyc_detail": None, "sections": None}
        steps = webapp._user_query_lookup_steps("TC-01", result)
        self.assertEqual(steps["kyc_modal"]["status"], "pass")
        self.assertIn("không có tag 'Chi tiết'", steps["kyc_modal"]["actual"])
        self.assertEqual(steps["sections"]["status"], "pass")
        self.assertIn("Không có section Collapse", steps["sections"]["actual"])


if __name__ == "__main__":
    unittest.main()
