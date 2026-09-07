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


class JiraReportBugRouteTest(unittest.IsolatedAsyncioTestCase):
    async def test_success_flashes_success_and_redirects(self):
        request = _RequestStub()
        with patch.object(webapp.jsvc, "report_bug", return_value=("PCPOP-999", None)) as report_bug:
            response = await webapp.jira_report_bug(
                request, key="PCPOP-123", summary="Tóm tắt", description="Mô tả",
                priority="P3 (Medium)", assignee="", user="qe",
            )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["location"], "/jira/PCPOP-123")
        report_bug.assert_called_once_with(
            "PCPOP-123", "Tóm tắt", "Mô tả", priority="P3 (Medium)", assignee=None,
        )
        flashes = request.session["_flashes"]
        self.assertEqual(len(flashes), 1)
        self.assertEqual(flashes[0]["category"], "success")
        self.assertIn("PCPOP-999", flashes[0]["message"])

    async def test_link_warning_flashes_error_category(self):
        request = _RequestStub()
        with patch.object(webapp.jsvc, "report_bug",
                           return_value=("PCPOP-999", "Đã tạo bug PCPOP-999 nhưng link thất bại")):
            response = await webapp.jira_report_bug(
                request, key="PCPOP-123", summary="S", description="D",
                priority="P3 (Medium)", assignee="", user="qe",
            )
        self.assertEqual(response.status_code, 302)
        flashes = request.session["_flashes"]
        self.assertEqual(flashes[0]["category"], "error")

    async def test_create_failure_flashes_error_and_redirects(self):
        request = _RequestStub()
        with patch.object(webapp.jsvc, "report_bug", side_effect=webapp.jsvc.JiraError("HTTP 400: bad")):
            response = await webapp.jira_report_bug(
                request, key="PCPOP-123", summary="S", description="D",
                priority="P3 (Medium)", assignee="", user="qe",
            )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["location"], "/jira/PCPOP-123")
        flashes = request.session["_flashes"]
        self.assertEqual(flashes[0]["category"], "error")


if __name__ == "__main__":
    unittest.main()
