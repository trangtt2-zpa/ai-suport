"""Quản lý chứng từ (①②③): bước cuối luôn ghi lịch sử chạy, bước giữa chỉ ghi khi FAIL."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("WEB_PASSWORD", "test-password")
os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")

from fastapi import HTTPException  # noqa: E402

import app as webapp  # noqa: E402
from routers import features_outapp as outapp_routes  # noqa: E402
from services import service_regression_runs as runsvc  # noqa: E402

OK = {"steps": {"create": {"status": "pass", "actual": "Tạo ticket 123"}}}
BAD = {"steps": {"create": {"status": "fail", "actual": "Không có hash link"}}}


class OutappRunHistoryTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self._p = patch.object(runsvc, "DB_PATH", Path(self._dir.name) / "runs.sqlite3")
        self._p.start()

    def tearDown(self):
        self._p.stop()
        self._dir.cleanup()

    def latest(self):
        return runsvc.latest("outapp-ticket").get("TC-01")

    async def test_middle_step_pass_not_recorded(self):
        with patch.object(outapp_routes, "_outapp_regression_create_impl", AsyncMock(return_value=OK)):
            await webapp.outapp_regression_create("TC-01", mode="browser", user="qe")
        self.assertIsNone(self.latest())

    async def test_middle_step_fail_recorded_with_step_name(self):
        with patch.object(outapp_routes, "_outapp_regression_create_impl", AsyncMock(return_value=BAD)):
            await webapp.outapp_regression_create("TC-01", mode="browser", user="qe")
        run = self.latest()
        self.assertEqual(run["status"], "fail")
        self.assertTrue(run["summary"].startswith("① Tạo ticket: ❌ Không có hash link"))

    async def test_middle_step_error_recorded(self):
        err = AsyncMock(side_effect=HTTPException(status_code=400, detail="Timeout upload"))
        with patch.object(outapp_routes, "_outapp_regression_submit_documents_impl", err):
            with self.assertRaises(HTTPException):
                await webapp.outapp_regression_submit_documents("TC-01", ticket_id="1", mode="browser", user="qe")
        self.assertEqual(self.latest()["summary"], "Lỗi: ② Submit chứng từ: Timeout upload")

    async def test_final_step_always_recorded(self):
        done = {"passed": True, "steps": {"verify": {"status": "pass", "actual": "Đúng loại"},
                                          "final": {"status": "pass", "actual": "Hoàn thành"}}}
        with patch.object(outapp_routes, "_outapp_regression_check_and_approve_impl", AsyncMock(return_value=done)):
            await webapp.outapp_regression_check_and_approve("TC-01", ticket_id="1", mode="browser", user="qe")
        run = self.latest()
        self.assertEqual(run["status"], "pass")
        self.assertEqual(run["summary"], "③ Duyệt: ✅ Đúng loại\n✅ Hoàn thành")

    async def test_api_mode_detail_used_when_no_steps(self):
        api = {"passed": False, "status": "Từ chối", "detail": "Trạng thái cuối: Từ chối"}
        with patch.object(outapp_routes, "_outapp_regression_check_and_approve_impl", AsyncMock(return_value=api)):
            await webapp.outapp_regression_check_and_approve("TC-01", ticket_id="1", mode="api", user="qe")
        self.assertEqual(self.latest()["summary"], "③ Duyệt: ❌ Trạng thái cuối: Từ chối")


if __name__ == "__main__":
    unittest.main()
