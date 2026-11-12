import unittest
from unittest.mock import patch

from services import service_jira as jsvc


class EpicLinkTest(unittest.TestCase):
    def test_get_issue_exposes_epic_link(self):
        raw = {
            "key": "PCPOP-123",
            "fields": {
                "summary": "S", "description": "D", "status": {"name": "Open"},
                "priority": {"name": "P3 (Medium)"}, "issuetype": {"name": "Story"},
                "assignee": None, "reporter": None,
                "created": "", "updated": "", "comment": {"comments": []},
                "customfield_10101": "PCPOP-100000",
            },
        }
        with patch.object(jsvc.jra, "get_issue", return_value=raw):
            issue = jsvc.get_issue("PCPOP-123")
        self.assertEqual(issue["epic_link"], "PCPOP-100000")

    def test_get_issue_epic_link_empty_when_missing(self):
        raw = {
            "key": "PCPOP-123",
            "fields": {
                "summary": "S", "description": "D", "status": {"name": "Open"},
                "priority": {"name": "P3 (Medium)"}, "issuetype": {"name": "Story"},
                "assignee": None, "reporter": None,
                "created": "", "updated": "", "comment": {"comments": []},
                "customfield_10101": None,
            },
        }
        with patch.object(jsvc.jra, "get_issue", return_value=raw):
            issue = jsvc.get_issue("PCPOP-123")
        self.assertEqual(issue["epic_link"], "")

    def test_search_exposes_epic_link_per_row(self):
        raw = {
            "total": 1,
            "issues": [{
                "key": "PCPOP-999",
                "fields": {
                    "summary": "S", "status": {"name": "Open"},
                    "priority": {"name": "P3 (Medium)"}, "issuetype": {"name": "Story"},
                    "assignee": None,
                    "updated": "", "description": "", "comment": {"comments": []},
                    "customfield_10101": "PCPOP-100000",
                },
            }],
        }
        with patch.object(jsvc.jra, "search", return_value=raw):
            result = jsvc.search("project = PCPOP")
        self.assertEqual(result["issues"][0]["epic_link"], "PCPOP-100000")


if __name__ == "__main__":
    unittest.main()
