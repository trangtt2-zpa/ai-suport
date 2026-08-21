import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

APP_DIR = Path(__file__).resolve().parent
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
        with patch.object(webapp.canary, "run_all_checks", return_value=fake_result) as run_all_checks:
            response = await webapp.locator_canary_run(user="qe")
        self.assertEqual(response, fake_result)
        run_all_checks.assert_called_once()

    async def test_page_route_renders_template_with_section(self):
        request = _RequestStub()
        response = await webapp.locator_canary_page(request, user="qe")
        self.assertEqual(response.template.name, "locator_canary.html")
        self.assertEqual(response.context["section"], "locator-canary")


if __name__ == "__main__":
    unittest.main()
