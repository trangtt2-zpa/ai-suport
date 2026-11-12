import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch


APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("WEB_PASSWORD", "test-password")
os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")

import app as webapp  # noqa: E402


class _RequestStub:
    def __init__(self):
        self.session = {}


class TCRequestsRouteTest(unittest.IsolatedAsyncioTestCase):
    async def test_create_redirects_to_list(self):
        request = _RequestStub()
        with patch.object(
            webapp.tcreqsvc, "create_request", return_value={"id": 7}
        ) as create_request:
            response = await webapp.tc_requests_save(
                request,
                title="TC mới",
                description="Mô tả chi tiết",
                feature="freeze-balance",
                request_id="",
                status="",
                result_note="",
                user="qe",
            )
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/tc-requests")
        create_request.assert_called_once_with("freeze-balance", "TC mới", "Mô tả chi tiết")

    async def test_update_redirects_to_detail(self):
        request = _RequestStub()
        with patch.object(
            webapp.tcreqsvc, "update_status", return_value={"id": 7}
        ) as update_status:
            response = await webapp.tc_requests_save(
                request,
                title="",
                description="",
                feature="",
                request_id="7",
                status="done",
                result_note="Xong rồi",
                user="qe",
            )
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/tc-requests/7")
        update_status.assert_called_once_with("7", "done", "Xong rồi")

    async def test_save_error_on_create_redirects_to_list_with_flash(self):
        request = _RequestStub()
        with patch.object(
            webapp.tcreqsvc, "create_request", side_effect=webapp.tcreqsvc.TCRequestError("Lỗi")
        ):
            response = await webapp.tc_requests_save(
                request,
                title="",
                description="",
                feature="freeze-balance",
                request_id="",
                status="",
                result_note="",
                user="qe",
            )
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/tc-requests")
        self.assertEqual(request.session["_flashes"][0]["category"], "error")

    async def test_save_error_on_update_redirects_to_detail_with_flash(self):
        request = _RequestStub()
        with patch.object(
            webapp.tcreqsvc, "update_status", side_effect=webapp.tcreqsvc.TCRequestError("Lỗi")
        ):
            response = await webapp.tc_requests_save(
                request,
                title="",
                description="",
                feature="",
                request_id="7",
                status="done",
                result_note="",
                user="qe",
            )
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/tc-requests/7")

    async def test_detail_route_404_redirects_to_list_with_flash(self):
        request = _RequestStub()
        with patch.object(webapp.tcreqsvc, "get_request", return_value=None):
            response = await webapp.tc_request_detail(request, "999", user="qe")
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/tc-requests")
        self.assertEqual(request.session["_flashes"][0]["category"], "error")

    async def test_list_route_renders_successfully(self):
        request = _RequestStub()
        with patch.object(
            webapp.tcreqsvc,
            "list_requests",
            return_value=[{
                "id": 1, "feature": "freeze-balance", "title": "TC mới",
                "status": "new", "updated_display": "2026-08-21 10:00",
            }],
        ):
            response = await webapp.tc_requests_page(request, feature="", status="", user="qe")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"TC m\xe1\xbb\x9bi", response.body)

    async def test_detail_route_renders_successfully(self):
        request = _RequestStub()
        with patch.object(
            webapp.tcreqsvc,
            "get_request",
            return_value={
                "id": 7, "feature": "freeze-balance", "title": "TC mới",
                "description": "Mo ta chi tiet", "status": "new", "result_note": None,
                "created_display": "2026-08-21 10:00", "updated_display": "2026-08-21 10:00",
            },
        ):
            response = await webapp.tc_request_detail(request, "7", user="qe")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Mo ta chi tiet", response.body)

    def test_feature_options_match_service_feature_set(self):
        self.assertEqual(
            {value for value, _label in webapp.TC_REQUEST_FEATURES}, webapp.tcreqsvc.FEATURES
        )

    def test_status_options_match_service_status_set(self):
        self.assertEqual(
            {value for value, _label in webapp.TC_REQUEST_STATUSES}, webapp.tcreqsvc.STATUSES
        )

    def test_template_exposes_save_and_filter_contract(self):
        list_template = (APP_DIR / "templates" / "tc_requests.html").read_text(encoding="utf-8")
        detail_template = (
            APP_DIR / "templates" / "tc_request_detail.html"
        ).read_text(encoding="utf-8")
        base = (APP_DIR / "templates" / "base.html").read_text(encoding="utf-8")
        self.assertIn('action="/tc-requests/save"', list_template)
        self.assertIn('name="title"', list_template)
        self.assertIn('name="description"', list_template)
        self.assertIn('name="feature"', list_template)
        self.assertIn('action="/tc-requests/save"', detail_template)
        self.assertIn('name="status"', detail_template)
        self.assertIn('name="result_note"', detail_template)
        self.assertIn('href="/tc-requests"', base)


if __name__ == "__main__":
    unittest.main()
