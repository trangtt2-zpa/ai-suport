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


class QualityTimeMachineAutoMrRouteTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.issue = {
            "key": "PCPOP-100",
            "summary": "Retry payment",
            "description": "Add retry guard.",
            "comments": [{
                "id": "10",
                "created": "2026-07-31T10:00:00+07:00",
                "body": (
                    "IMPACT ANALYSIS\n"
                    "https://gitlab.example/group/project/-/merge_requests/7"
                ),
            }],
            "url": "https://jira.example/browse/PCPOP-100",
        }
        self.context = "\n".join([
            webapp.gitsvc.CONTEXT_MARKER,
            "MR URL: https://gitlab.example/group/project/-/merge_requests/7",
            "Project: group/project",
            "MR IID: !7",
            "Title: Retry guard",
            "State: opened",
            "Branches: feature/retry -> main",
            "Head SHA: abc123",
            "Merge status: mergeable",
            "Changed files reported: 1",
            "Diff files collected: 1",
            "Diffs unavailable: 0",
            "Files truncated by QTM limit: 0",
            "File names omitted by context limit: 0",
            "Diff excerpts omitted by context limit: 0",
        ])
        self.report = {"analysis_meta": {"version": 1}}

    async def test_unified_analyze_form_reads_manual_mr_then_redirects(self):
        request = type("RequestStub", (), {"session": {}})()
        reference = "https://gitlab.example/group/project/-/merge_requests/7"
        with (
            patch.object(
                webapp.gitsvc,
                "fetch_merge_request_context",
                return_value=(self.context, {"iid": 7, "collected_files": 1}),
            ) as fetch_mr,
            patch.object(
                webapp.qtmsvc,
                "save_change_context",
                return_value="context-7",
            ) as save_context,
        ):
            response = await webapp.quality_time_machine_analyze(
                request,
                issue_key="pcpop-100",
                mr_reference=reference,
                change_context="",
                existing_context_id="",
                refresh="",
                user="qe",
            )

        fetch_mr.assert_called_once_with(reference)
        save_context.assert_called_once_with(
            "PCPOP-100",
            self.context,
            "qe",
        )
        self.assertEqual(response.status_code, 303)
        self.assertIn(
            "key=PCPOP-100&context_id=context-7",
            response.headers["location"],
        )

    async def test_unified_analyze_form_rejects_two_supplemental_sources(self):
        request = type("RequestStub", (), {"session": {}})()

        response = await webapp.quality_time_machine_analyze(
            request,
            issue_key="PCPOP-100",
            mr_reference="https://gitlab.example/group/project/-/merge_requests/7",
            change_context="changed files",
            existing_context_id="",
            refresh="",
            user="qe",
        )

        self.assertEqual(response.status_code, 303)
        self.assertEqual(
            request.session["_flashes"][0]["message"],
            "Chỉ nhập một nguồn bổ sung: GitLab MR URL hoặc context thủ công.",
        )

    async def test_auto_reads_mr_from_impact_analysis_when_no_manual_context(self):
        reference = "https://gitlab.example/group/project/-/merge_requests/7"
        with (
            patch.object(webapp.jsvc, "get_issue", return_value=self.issue),
            patch.object(
                webapp.gitsvc,
                "find_issue_merge_requests",
                return_value=([reference], "impact_analysis"),
            ),
            patch.object(webapp.gitsvc, "status", return_value={"configured": True}),
            patch.object(
                webapp.gitsvc,
                "fetch_merge_request_context",
                return_value=(self.context, {"iid": 7, "collected_files": 1}),
            ) as fetch_mr,
            patch.object(webapp.gitsvc, "context_summary", return_value={"iid": 7}),
            patch.object(webapp.qtmsvc, "save_change_context", return_value="context-7"),
            patch.object(
                webapp.qtmsvc,
                "analyze",
                return_value=(self.issue, self.report),
            ) as analyze,
            patch.object(webapp.qtmsvc, "get_feedback", return_value=None),
            patch.object(webapp.qtmsvc, "learning_metrics", return_value={}),
            patch.object(webapp.teamsvc, "status", return_value={}),
            patch.object(
                webapp,
                "render",
                side_effect=lambda _request, _name, **context: context,
            ),
        ):
            result = await webapp.quality_time_machine(
                object(),
                key="PCPOP-100",
                user="qe",
            )

        fetch_mr.assert_called_once_with(reference)
        self.assertEqual(analyze.call_args.kwargs["change_context"], self.context)
        self.assertIs(analyze.call_args.kwargs["issue"], self.issue)
        self.assertTrue(result["gitlab_auto_detected"])
        self.assertEqual(result["gitlab_auto_source"], "impact_analysis")
        self.assertEqual(result["context_id"], "context-7")

    async def test_auto_reads_mr_from_any_comment_as_fallback(self):
        reference = "https://gitlab.example/group/project/-/merge_requests/9"
        with (
            patch.object(webapp.jsvc, "get_issue", return_value=self.issue),
            patch.object(
                webapp.gitsvc,
                "find_issue_merge_requests",
                return_value=([reference], "all_comments"),
            ),
            patch.object(webapp.gitsvc, "status", return_value={"configured": True}),
            patch.object(
                webapp.gitsvc,
                "fetch_merge_request_context",
                return_value=(self.context, {"iid": 9, "collected_files": 1}),
            ) as fetch_mr,
            patch.object(webapp.gitsvc, "context_summary", return_value={"iid": 9}),
            patch.object(webapp.qtmsvc, "save_change_context", return_value="context-9"),
            patch.object(
                webapp.qtmsvc,
                "analyze",
                return_value=(self.issue, self.report),
            ),
            patch.object(webapp.qtmsvc, "get_feedback", return_value=None),
            patch.object(webapp.qtmsvc, "learning_metrics", return_value={}),
            patch.object(webapp.teamsvc, "status", return_value={}),
            patch.object(
                webapp,
                "render",
                side_effect=lambda _request, _name, **context: context,
            ),
        ):
            result = await webapp.quality_time_machine(
                object(),
                key="PCPOP-100",
                user="qe",
            )

        fetch_mr.assert_called_once_with(reference)
        self.assertTrue(result["gitlab_auto_detected"])
        self.assertEqual(result["gitlab_auto_source"], "all_comments")
        self.assertEqual(result["context_id"], "context-9")

    async def test_manual_context_prevents_auto_detection(self):
        with (
            patch.object(webapp.jsvc, "get_issue") as get_issue,
            patch.object(
                webapp.gitsvc,
                "find_issue_merge_requests",
            ) as find_mr,
            patch.object(webapp.gitsvc, "status", return_value={"configured": True}),
            patch.object(webapp.gitsvc, "context_summary", return_value=None),
            patch.object(
                webapp.qtmsvc,
                "get_change_context",
                return_value="manual diff context",
            ),
            patch.object(
                webapp.qtmsvc,
                "analyze",
                return_value=(self.issue, self.report),
            ) as analyze,
            patch.object(webapp.qtmsvc, "get_feedback", return_value=None),
            patch.object(webapp.qtmsvc, "learning_metrics", return_value={}),
            patch.object(webapp.teamsvc, "status", return_value={}),
            patch.object(
                webapp,
                "render",
                side_effect=lambda _request, _name, **context: context,
            ),
        ):
            result = await webapp.quality_time_machine(
                object(),
                key="PCPOP-100",
                context_id="manual-context",
                user="qe",
            )

        get_issue.assert_not_called()
        find_mr.assert_not_called()
        self.assertEqual(
            analyze.call_args.kwargs["change_context"],
            "manual diff context",
        )
        self.assertFalse(result["gitlab_auto_detected"])


if __name__ == "__main__":
    unittest.main()
