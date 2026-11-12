import unittest
from unittest.mock import patch

from services import service_jira as jsvc


class AssigneeUsernameTest(unittest.TestCase):
    def test_username_helper_extracts_name_field(self):
        self.assertEqual(
            jsvc._username({"name": "trangtt2", "displayName": "Trang Trang"}), "trangtt2"
        )

    def test_username_helper_returns_empty_for_none(self):
        self.assertEqual(jsvc._username(None), "")

    def test_username_helper_returns_empty_when_name_missing(self):
        self.assertEqual(jsvc._username({"displayName": "Trang Trang"}), "")

    def test_get_issue_exposes_assignee_username(self):
        raw = {
            "key": "PCPOP-123",
            "fields": {
                "summary": "S", "description": "D", "status": {"name": "Open"},
                "priority": {"name": "P3 (Medium)"}, "issuetype": {"name": "Story"},
                "assignee": {"name": "trangtt2", "displayName": "Trang Trang"},
                "reporter": {"name": "reporter1", "displayName": "Reporter One"},
                "created": "", "updated": "", "comment": {"comments": []},
            },
        }
        with patch.object(jsvc.jra, "get_issue", return_value=raw):
            issue = jsvc.get_issue("PCPOP-123")
        self.assertEqual(issue["assignee"], "Trang Trang")
        self.assertEqual(issue["assignee_username"], "trangtt2")

    def test_get_issue_assignee_username_empty_when_unassigned(self):
        raw = {
            "key": "PCPOP-123",
            "fields": {
                "summary": "S", "description": "D", "status": {"name": "Open"},
                "priority": {"name": "P3 (Medium)"}, "issuetype": {"name": "Story"},
                "assignee": None, "reporter": None,
                "created": "", "updated": "", "comment": {"comments": []},
            },
        }
        with patch.object(jsvc.jra, "get_issue", return_value=raw):
            issue = jsvc.get_issue("PCPOP-123")
        self.assertEqual(issue["assignee"], "Unassigned")
        self.assertEqual(issue["assignee_username"], "")

    def test_search_exposes_assignee_username_per_row(self):
        raw = {
            "total": 1,
            "issues": [{
                "key": "PCPOP-999",
                "fields": {
                    "summary": "S", "status": {"name": "Open"},
                    "priority": {"name": "P3 (Medium)"}, "issuetype": {"name": "Story"},
                    "assignee": {"name": "trangtt2", "displayName": "Trang Trang"},
                    "updated": "", "description": "", "comment": {"comments": []},
                },
            }],
        }
        with patch.object(jsvc.jra, "search", return_value=raw):
            result = jsvc.search("project = PCPOP")
        self.assertEqual(result["issues"][0]["assignee_username"], "trangtt2")


if __name__ == "__main__":
    unittest.main()
