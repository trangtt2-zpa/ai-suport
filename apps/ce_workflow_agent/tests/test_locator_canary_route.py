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


class LocatorCanaryRouteTest(unittest.IsolatedAsyncioTestCase):
    async def test_run_route_returns_canary_result(self):
        fake_result = {
            "collapsed": False, "message": None,
            "results": [{"name": "tpe", "url": "https://x", "status": "ok",
                         "detail": "", "elapsed_ms": 120}],
        }
        with patch.object(webapp.canary, "run_all_checks", return_value=fake_result) as run_all_checks, \
             patch("services.service_smoke_history.record") as record_history:
            response = await webapp.locator_canary_run(user="qe")
        self.assertEqual(response, fake_result)
        run_all_checks.assert_called_once()
        record_history.assert_called_once_with(fake_result, source="web")

    async def test_run_route_converts_launch_failure_to_http_exception(self):
        # run_all_checks() không có typed error riêng cho lỗi hạ tầng (VD Chromium chưa
        # install/launch fail) — route phải bắt Exception rộng và trả về HTTPException 400
        # thay vì để lộ 1 traceback 500 plaintext cho operator.
        with patch.object(webapp.canary, "run_all_checks",
                           side_effect=RuntimeError("Executable doesn't exist")):
            with self.assertRaises(webapp.HTTPException) as ctx:
                await webapp.locator_canary_run(user="qe")
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertIn("Executable doesn't exist", ctx.exception.detail)

    async def test_page_route_renders_template_with_section(self):
        request = _RequestStub()
        response = await webapp.locator_canary_page(request, user="qe")
        self.assertEqual(response.template.name, "locator_canary.html")
        self.assertEqual(response.context["section"], "locator-canary")


if __name__ == "__main__":
    unittest.main()
