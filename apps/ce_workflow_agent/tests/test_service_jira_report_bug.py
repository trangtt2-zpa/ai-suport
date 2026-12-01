import unittest
from unittest.mock import patch

from services import service_jira as jsvc


class ReportBugTest(unittest.TestCase):
    def test_report_bug_success_returns_key_no_warning(self):
        with patch.object(jsvc.jra, "create_issue", return_value="PCPOP-999") as create, \
             patch.object(jsvc.jra, "link_issues", return_value=None) as link:
            bug_key, warning = jsvc.report_bug(
                "PCPOP-123", "Tóm tắt lỗi", "Mô tả chi tiết",
                priority="P3 (Medium)", assignee="trangtt2",
                severity="Medium", environments="Sandbox_QC", epic_link="PCPOP-100000",
                sub_domain="Internal Tool",
            )
        self.assertEqual(bug_key, "PCPOP-999")
        self.assertIsNone(warning)
        create.assert_called_once_with(
            "PCPOP", "Tóm tắt lỗi", description="Mô tả chi tiết",
            issue_type="Bug", priority="P3 (Medium)", assignee="trangtt2",
            severity="Medium", environments="Sandbox_QC", epic_link="PCPOP-100000",
            sub_domain="Internal Tool",
        )
        link.assert_called_once_with("PCPOP-999", "PCPOP-123", link_type="Relates")

    def test_report_bug_link_failure_returns_warning_not_raise(self):
        with patch.object(jsvc.jra, "create_issue", return_value="PCPOP-999"), \
             patch.object(jsvc.jra, "link_issues", side_effect=jsvc.jra.JiraError("HTTP 400: boom")):
            bug_key, warning = jsvc.report_bug("PCPOP-123", "S", "D")
        self.assertEqual(bug_key, "PCPOP-999")
        self.assertIn("PCPOP-999", warning)
        self.assertIn("PCPOP-123", warning)
        self.assertIn("boom", warning)

    def test_report_bug_link_network_failure_returns_warning_not_raise(self):
        with patch.object(jsvc.jra, "create_issue", return_value="PCPOP-999"), \
             patch.object(jsvc.jra, "link_issues", side_effect=Exception("connection refused")):
            bug_key, warning = jsvc.report_bug("PCPOP-123", "S", "D")
        self.assertEqual(bug_key, "PCPOP-999")
        self.assertIn("PCPOP-999", warning)
        self.assertIn("PCPOP-123", warning)
        self.assertIn("connection refused", warning)

    def test_report_bug_create_failure_raises_and_skips_link(self):
        with patch.object(jsvc.jra, "create_issue", side_effect=jsvc.jra.JiraError("HTTP 400: bad")) as create, \
             patch.object(jsvc.jra, "link_issues") as link:
            with self.assertRaises(jsvc.JiraError):
                jsvc.report_bug("PCPOP-123", "S", "D")
        create.assert_called_once()
        link.assert_not_called()


if __name__ == "__main__":
    unittest.main()


class CreateIssueSubDomainTest(unittest.TestCase):
    def test_sub_domain_is_sent_as_select_value(self):
        with patch.object(jsvc.jra, "_call", return_value={"key": "PCPOP-1"}) as call:
            jsvc.jra.create_issue("PCPOP", "S", sub_domain="Help Center")
        fields = call.call_args.kwargs["body"]["fields"]
        self.assertEqual(fields[jsvc.jra.SUB_DOMAIN_FIELD], {"value": "Help Center"})

    def test_sub_domain_omitted_when_not_given(self):
        with patch.object(jsvc.jra, "_call", return_value={"key": "PCPOP-1"}) as call:
            jsvc.jra.create_issue("PCPOP", "S")
        self.assertNotIn(jsvc.jra.SUB_DOMAIN_FIELD, call.call_args.kwargs["body"]["fields"])
