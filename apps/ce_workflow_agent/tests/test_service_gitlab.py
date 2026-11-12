import sys
import unittest
from pathlib import Path
from unittest.mock import patch


APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))

from services import service_gitlab as gitlab  # noqa: E402


class GitLabMergeRequestServiceTest(unittest.TestCase):
    def setUp(self):
        self.original_url = gitlab.glapi.GITLAB_URL
        self.original_token = gitlab.glapi.GITLAB_API_TOKEN
        gitlab.glapi.GITLAB_URL = "https://gitlab.example.internal"
        gitlab.glapi.GITLAB_API_TOKEN = "test-token"

    def tearDown(self):
        gitlab.glapi.GITLAB_URL = self.original_url
        gitlab.glapi.GITLAB_API_TOKEN = self.original_token

    def test_parse_merge_request_url_and_shorthand(self):
        url_result = gitlab.parse_merge_request_reference(
            "https://gitlab.example.internal/group/sub/project/-/merge_requests/42"
        )
        short_result = gitlab.parse_merge_request_reference("group/sub/project!42")

        self.assertEqual(url_result, short_result)
        self.assertEqual(url_result[0], "group/sub/project")
        self.assertEqual(url_result[1], 42)

    def test_rejects_merge_request_from_another_host(self):
        with self.assertRaises(gitlab.GitLabMergeRequestError):
            gitlab.parse_merge_request_reference(
                "https://evil.example/group/project/-/merge_requests/42"
            )

    def test_finds_mrs_in_newest_impact_analysis_comment(self):
        issue = {
            "comments": [{
                "id": "1",
                "created": "2026-07-01T09:00:00+07:00",
                "body": (
                    "IMPACT ANALYSIS\n"
                    "Backend: https://gitlab.example.internal/group/api/-/merge_requests/5"
                ),
            }, {
                "id": "2",
                "created": "2026-07-02T09:00:00+07:00",
                "body": "Comment trao đổi không liên quan.",
            }, {
                "id": "3",
                "created": "2026-07-03T09:00:00+07:00",
                "body": (
                    "Impact Analysis\n"
                    "[Backend MR|https://gitlab.example.internal/group/api/-/merge_requests/7]\n"
                    "Frontend: group/web!8"
                ),
            }],
        }

        references = gitlab.find_impact_analysis_merge_requests(issue)

        self.assertEqual(references, [
            "https://gitlab.example.internal/group/api/-/merge_requests/7",
            "https://gitlab.example.internal/group/web/-/merge_requests/8",
        ])

    def test_missing_or_invalid_impact_analysis_mr_returns_empty(self):
        issue = {
            "comments": [{
                "created": "2026-07-03T09:00:00+07:00",
                "body": (
                    "Impact Analysis\n"
                    "https://other.example/group/api/-/merge_requests/7"
                ),
            }, {
                "created": "2026-07-02T09:00:00+07:00",
                "body": "GitLab link ở comment trao đổi khác: group/api!5",
            }],
        }

        self.assertEqual(
            gitlab.find_impact_analysis_merge_requests(issue),
            [],
        )

    def test_falls_back_to_mr_in_any_comment(self):
        issue = {
            "comments": [{
                "created": "2026-07-03T09:00:00+07:00",
                "body": "Trao đổi mới nhất, MR frontend: group/web!9",
            }, {
                "created": "2026-07-02T09:00:00+07:00",
                "body": "Backend MR: group/api!8",
            }],
        }

        references, source = gitlab.find_issue_merge_requests(issue)

        self.assertEqual(source, "all_comments")
        self.assertEqual(references, [
            "https://gitlab.example.internal/group/web/-/merge_requests/9",
        ])

    def test_impact_analysis_has_priority_over_newer_general_comment(self):
        issue = {
            "comments": [{
                "created": "2026-07-04T09:00:00+07:00",
                "body": "New discussion MR: group/web!9",
            }, {
                "created": "2026-07-03T09:00:00+07:00",
                "body": "Impact Analysis\nBackend MR: group/api!8",
            }],
        }

        references, source = gitlab.find_issue_merge_requests(issue)

        self.assertEqual(source, "impact_analysis")
        self.assertEqual(references, [
            "https://gitlab.example.internal/group/api/-/merge_requests/8",
        ])

    @patch.object(gitlab.glapi, "list_merge_request_diffs")
    @patch.object(gitlab.glapi, "get_merge_request")
    def test_fetch_builds_bounded_redacted_context(self, get_mr, list_diffs):
        get_mr.return_value = {
            "title": "Add retry guard",
            "description": "Keep request idempotent.",
            "state": "opened",
            "source_branch": "feature/retry",
            "target_branch": "main",
            "detailed_merge_status": "mergeable",
            "changes_count": "3",
            "diff_refs": {"head_sha": "abc1234567890"},
        }
        list_diffs.return_value = [{
            "old_path": "src/retry.py",
            "new_path": "src/retry.py",
            "diff": "@@ -1 +1 @@\n-API_TOKEN=supersecret\n+retry_once = True",
        }, {
            "old_path": "generated.json",
            "new_path": "generated.json",
            "diff": "",
            "collapsed": True,
        }]

        context, summary = gitlab.fetch_merge_request_context(
            "group/project!7"
        )

        self.assertIn(gitlab.CONTEXT_MARKER, context)
        self.assertIn("[REDACTED potentially sensitive line]", context)
        self.assertNotIn("supersecret", context)
        self.assertIn("code context only; not proof of runtime behavior", context)
        self.assertEqual(summary["iid"], 7)
        self.assertEqual(summary["collected_files"], 2)
        self.assertEqual(summary["unavailable_diffs"], 1)
        self.assertEqual(summary["truncated_files"], 1)
        self.assertEqual(gitlab.context_summary(context)["head_sha"], "abc1234567890")

    def test_requires_api_token(self):
        gitlab.glapi.GITLAB_API_TOKEN = ""
        with self.assertRaisesRegex(
            gitlab.GitLabMergeRequestError,
            "GITLAB_API_TOKEN",
        ):
            gitlab.fetch_merge_request_context("group/project!7")

    @patch.object(gitlab.glapi, "urlopen")
    def test_api_token_is_sent_in_header_not_url(self, urlopen):
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return b'{"iid": 7}'

        urlopen.return_value = Response()

        gitlab.glapi.get_merge_request("group/project", 7)

        request = urlopen.call_args.args[0]
        headers = {key.lower(): value for key, value in request.header_items()}
        self.assertEqual(headers["private-token"], "test-token")
        self.assertNotIn("test-token", request.full_url)


if __name__ == "__main__":
    unittest.main()
