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
from routers import test_plan as test_plan_routes  # noqa: E402
from services import service_confluence as csvc  # noqa: E402
from services import service_jira as jsvc  # noqa: E402
from services import service_test_plan as testplansvc  # noqa: E402


class _RequestStub:
    def __init__(self):
        self.session = {}


class TestPlanServiceTest(unittest.TestCase):
    def test_parse_issue_keys_deduplicates_and_normalizes(self):
        self.assertEqual(
            testplansvc.parse_issue_keys("pcpop-12\nPCPOP-12, PCPOP-13"),
            ["PCPOP-12", "PCPOP-13"],
        )

    def test_split_description_supports_jira_and_markdown_headings(self):
        sections = testplansvc.split_description_sections(
            "h2. Context\nCurrent flow\n## Requirement\nNew flow\n**Acceptance Criteria**\n- Must pass"
        )
        self.assertTrue(sections["parsed"])
        self.assertEqual(sections["context"], "Current flow")
        self.assertEqual(sections["requirement"], "New flow")
        self.assertEqual(sections["acceptance_criteria"], "- Must pass")

    def test_normalize_content_keeps_every_ticket_and_forces_todo(self):
        issues = [
            {"key": "PCPOP-1", "summary": "One", "url": "https://jira/browse/PCPOP-1", "description": "R1", "requirement": "R1"},
            {"key": "PCPOP-2", "summary": "Two", "url": "https://jira/browse/PCPOP-2", "description": "R2", "requirement": "R2"},
        ]
        pages = [{"title": "Spec", "url": "https://confluence/spec", "space": "PD"}]
        raw = {
            "project_overview": {"summary": ["Scope"], "references": [{"label": "Spec", "url": "https://confluence/spec"}]},
            "features": [{"feature": "One", "status": "PASS", "docs": issues[0]["url"]}],
            "test_design": [{"feature": "One", "happy_case": [{"test_case": "Works", "status": "PASS"}]}],
        }
        content = testplansvc.normalize_content(raw, issues, pages)
        self.assertEqual(len(content["features"]), 2)
        self.assertTrue(all(item["status"] == "TODO" for item in content["features"]))
        self.assertEqual(content["test_design"][0]["happy_case"][0]["status"], "TODO")

    def test_validate_for_draft_removes_quality_evaluation(self):
        content = {
            "quality_evaluation": "PASS",
            "project_overview": {},
            "features": [{"status": "PASS", "quality_summary": "Done"}],
            "test_design": [{"happy_case": [{"test_case": "A", "status": "PASS"}]}],
        }
        result = testplansvc.validate_for_draft(content)
        self.assertNotIn("quality_evaluation", result)
        self.assertEqual(result["features"][0]["status"], "TODO")
        self.assertEqual(result["test_design"][0]["happy_case"][0]["status"], "TODO")

    def test_create_draft_requires_personal_space(self):
        with self.assertRaisesRegex(testplansvc.TestPlanError, "personal space"):
            testplansvc.create_confluence_draft({}, "Epic", "PD")

    def test_reference_template_renders_generated_sections(self):
        content = {
            "project_overview": {"summary": ["Scope test"], "references": []},
            "features": [{"no": 1, "feature": "Ticket", "status": "TODO"}],
            "test_design": [{
                "feature": "Ticket",
                "requirement_overview": ["Create ticket"],
                "requirement_analysis": ["Input --> Validate --> Save"],
                "happy_case": [{"test_case": "Create valid ticket", "status": "TODO", "note": ""}],
                "unhappy_case": [],
            }],
        }
        rendered = testplansvc.render_storage(content, "Sample Epic")
        self.assertIn("Scope test", rendered)
        self.assertIn("Create valid ticket", rendered)


class ConfluenceTestPlanTest(unittest.TestCase):
    @patch.object(csvc.ca, "search")
    def test_resolve_display_url(self, search):
        search.return_value = {"results": [{"id": "123"}]}
        page_id = csvc.resolve_page_id("https://confluence.zalopay.vn/display/PD/Test+Spec")
        self.assertEqual(page_id, "123")
        self.assertIn('space = "PD"', search.call_args.args[0])

    @patch.object(csvc.ca, "create_page")
    def test_create_page_is_draft_only(self, create_page):
        create_page.return_value = {"id": "99", "title": "Test Plan", "status": "draft"}
        result = csvc.create_draft_page("~qe", "Test Plan", "<p>body</p>")
        self.assertEqual(result["status"], "draft")
        create_page.assert_called_once_with("~qe", "Test Plan", "<p>body</p>", status="draft")


class JiraEpicScopeTest(unittest.TestCase):
    def test_extract_confluence_links_keeps_only_configured_host(self):
        text = (
            "[Spec|https://confluence.zalopay.vn/pages/viewpage.action?pageId=12] "
            "https://jira.zalopay.vn/browse/PCPOP-1 "
            "https://confluence.zalopay.vn/display/PD/Flow."
        )
        self.assertEqual(jsvc.extract_confluence_links(text), [
            "https://confluence.zalopay.vn/pages/viewpage.action?pageId=12",
            "https://confluence.zalopay.vn/display/PD/Flow",
        ])

    @patch.object(jsvc, "_search_epic_children")
    @patch.object(jsvc, "get_issue")
    def test_get_epic_scope_returns_name_and_children(self, get_issue, search):
        get_issue.return_value = {
            "key": "PCPOP-1", "summary": "Epic name", "issue_type": "Epic", "url": "https://jira/PCPOP-1",
            "description": "Requirement: https://confluence.zalopay.vn/pages/viewpage.action?pageId=12",
            "comments": [],
        }
        search.return_value = {
            "total": 2,
            "issues": [
                {
                    "key": "PCPOP-2", "description": "https://confluence.zalopay.vn/pages/viewpage.action?pageId=12",
                    "comments": [{"body": "Tech: https://confluence.zalopay.vn/display/PD/Tech"}],
                },
                {"key": "PCPOP-3", "description": "", "comments": []},
            ],
        }
        result = jsvc.get_epic_scope("pcpop-1", max_results=30)
        self.assertEqual(result["name"], "Epic name")
        self.assertEqual([item["key"] for item in result["tickets"]], ["PCPOP-2", "PCPOP-3"])
        self.assertFalse(result["truncated"])
        self.assertEqual(result["confluence_urls"], [
            "https://confluence.zalopay.vn/pages/viewpage.action?pageId=12",
            "https://confluence.zalopay.vn/display/PD/Tech",
        ])
        self.assertEqual(len(result["confluence_sources"]), 3)
        self.assertIn('"Epic Link" = PCPOP-1', search.call_args.args[0])

    @patch.object(jsvc, "get_issue")
    def test_get_epic_scope_rejects_non_epic(self, get_issue):
        get_issue.return_value = {"key": "PCPOP-1", "summary": "Story", "issue_type": "Story"}
        with self.assertRaisesRegex(jsvc.JiraError, "không phải Epic"):
            jsvc.get_epic_scope("PCPOP-1")


class TestPlanRouteTest(unittest.IsolatedAsyncioTestCase):
    async def test_resolve_epic_route_uses_generate_scope_limit(self):
        expected = {"key": "PCPOP-1", "name": "Epic", "tickets": []}
        with patch.object(webapp.jsvc, "get_epic_scope", return_value=expected) as get_scope:
            response = await webapp.test_plan_resolve_epic("pcpop-1", user="qe")
        self.assertEqual(response, expected)
        get_scope.assert_called_once_with("pcpop-1", testplansvc.MAX_TICKETS)

    async def test_generate_route_returns_preview_context(self):
        request = _RequestStub()
        plan = {
            "issues": [{"key": "PCPOP-2"}],
            "pages": [],
            "warnings": [],
            "content": {"project_overview": {}, "features": [], "test_design": []},
            "content_json": "{}",
        }
        with (
            patch.object(webapp.testplansvc, "generate_test_plan", return_value=plan),
            patch.object(webapp.testplansvc, "content_to_markdown", return_value="# Plan"),
            patch.object(test_plan_routes, "render", side_effect=lambda request, name, **ctx: {"name": name, **ctx}),
        ):
            response = await webapp.test_plan_generate(
                request,
                epic_key="pcpop-1",
                epic_title="Epic",
                ticket_keys="PCPOP-2",
                confluence_urls="https://confluence/spec",
                space_key="~qe",
                user="qe",
            )
        self.assertEqual(response["name"], "test_plan.html")
        self.assertIs(response["plan"], plan)
        self.assertEqual(response["epic_key"], "PCPOP-1")

    def test_template_has_separate_generate_and_draft_actions(self):
        template = (APP_DIR / "templates" / "test_plan.html").read_text(encoding="utf-8")
        base = (APP_DIR / "templates" / "base.html").read_text(encoding="utf-8")
        self.assertIn('action="/test-plan/generate"', template)
        self.assertIn('action="/test-plan/create-draft"', template)
        self.assertIn("/test-plan/resolve-epic", template)
        self.assertIn('id="test-plan-epic-title"', template)
        self.assertIn('id="test-plan-ticket-keys"', template)
        self.assertIn('id="test-plan-confluence-urls"', template)
        self.assertIn("data.confluence_urls", template)
        self.assertIn("Page sẽ chưa được publish", template)
        self.assertIn('href="/test-plan"', base)


if __name__ == "__main__":
    unittest.main()
