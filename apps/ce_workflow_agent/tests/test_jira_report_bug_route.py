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


class JiraReportBugRouteTest(unittest.IsolatedAsyncioTestCase):
    async def test_success_flashes_success_and_redirects(self):
        request = _RequestStub()
        with patch.object(webapp.jsvc, "report_bug", return_value=("PCPOP-999", None)) as report_bug:
            response = await webapp.jira_report_bug(
                request, key="PCPOP-123", summary="Tóm tắt", description="Mô tả",
                priority="P3 (Medium)", assignee="",
                severity="Medium", environments="Sandbox_QC", epic_link="", sub_domain="Internal Tool",
                next="", user="qe",
            )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["location"], "/jira/PCPOP-123")
        report_bug.assert_called_once_with(
            "PCPOP-123", "Tóm tắt", "Mô tả", priority="P3 (Medium)", assignee=None,
            severity="Medium", environments="Sandbox_QC", epic_link=None, sub_domain="Internal Tool",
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
                priority="P3 (Medium)", assignee="",
                severity="Medium", environments="Sandbox_QC", epic_link="", sub_domain="Internal Tool",
                next="", user="qe",
            )
        self.assertEqual(response.status_code, 302)
        flashes = request.session["_flashes"]
        self.assertEqual(flashes[0]["category"], "error")

    async def test_create_failure_flashes_error_and_redirects(self):
        request = _RequestStub()
        with patch.object(webapp.jsvc, "report_bug", side_effect=webapp.jsvc.JiraError("HTTP 400: bad")):
            response = await webapp.jira_report_bug(
                request, key="PCPOP-123", summary="S", description="D",
                priority="P3 (Medium)", assignee="",
                severity="Medium", environments="Sandbox_QC", epic_link="", sub_domain="Internal Tool",
                next="", user="qe",
            )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["location"], "/jira/PCPOP-123")
        flashes = request.session["_flashes"]
        self.assertEqual(flashes[0]["category"], "error")

    async def test_valid_next_redirects_there(self):
        request = _RequestStub()
        with patch.object(webapp.jsvc, "report_bug", return_value=("PCPOP-999", None)):
            response = await webapp.jira_report_bug(
                request, key="PCPOP-123", summary="S", description="D",
                priority="P3 (Medium)", assignee="",
                severity="Medium", environments="Sandbox_QC", epic_link="",
                next="/jira?jql=project%3DPCPOP&page=2", user="qe",
            )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["location"], "/jira?jql=project%3DPCPOP&page=2")

    async def test_invalid_next_falls_back_to_detail_page(self):
        request = _RequestStub()
        with patch.object(webapp.jsvc, "report_bug", return_value=("PCPOP-999", None)):
            response = await webapp.jira_report_bug(
                request, key="PCPOP-123", summary="S", description="D",
                priority="P3 (Medium)", assignee="",
                severity="Medium", environments="Sandbox_QC", epic_link="",
                next="//evil.com/steal", user="qe",
            )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["location"], "/jira/PCPOP-123")

    async def test_next_without_leading_slash_falls_back(self):
        request = _RequestStub()
        with patch.object(webapp.jsvc, "report_bug", return_value=("PCPOP-999", None)):
            response = await webapp.jira_report_bug(
                request, key="PCPOP-123", summary="S", description="D",
                priority="P3 (Medium)", assignee="",
                severity="Medium", environments="Sandbox_QC", epic_link="",
                next="evil.com", user="qe",
            )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["location"], "/jira/PCPOP-123")

    async def test_extra_fields_forwarded_to_report_bug(self):
        request = _RequestStub()
        with patch.object(webapp.jsvc, "report_bug", return_value=("PCPOP-999", None)) as report_bug:
            await webapp.jira_report_bug(
                request, key="PCPOP-123", summary="S", description="D",
                priority="P3 (Medium)", assignee="",
                severity="Critical", environments="Production", epic_link="PCPOP-100000",
                sub_domain="Help Center", next="", user="qe",
            )
        report_bug.assert_called_once_with(
            "PCPOP-123", "S", "D", priority="P3 (Medium)", assignee=None,
            severity="Critical", environments="Production", epic_link="PCPOP-100000",
            sub_domain="Help Center",
        )

    def test_safe_next_accepts_relative_path(self):
        self.assertEqual(webapp._safe_next("/jira?jql=x", "/fallback"), "/jira?jql=x")

    def test_safe_next_rejects_protocol_relative(self):
        self.assertEqual(webapp._safe_next("//evil.com", "/fallback"), "/fallback")

    def test_safe_next_rejects_missing_leading_slash(self):
        self.assertEqual(webapp._safe_next("evil.com", "/fallback"), "/fallback")

    def test_safe_next_empty_uses_fallback(self):
        self.assertEqual(webapp._safe_next("", "/fallback"), "/fallback")


if __name__ == "__main__":
    unittest.main()
