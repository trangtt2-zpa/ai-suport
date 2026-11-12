import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("WEB_PASSWORD", "test-password")
os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")

import app as webapp  # noqa: E402
from routers import qc_report as qc_report_routes  # noqa: E402
from services import service_qc_report as qcsvc  # noqa: E402


class _RequestStub:
    def __init__(self):
        self.session = {}


class QcReportServiceTest(unittest.TestCase):
    def test_normalize_inputs_supports_sprint_and_explicit_cases(self):
        result = qcsvc.normalize_inputs("pc-1234", "stg", "8b", "134000, TEST-134001,134000")
        self.assertEqual(result["ticket"], "PC-1234")
        self.assertEqual(result["environment"], "STG")
        self.assertRegex(result["sprint"], r"^\d{4}\.08\.B$")
        self.assertEqual(result["test_case_ids"], ["TEST-134000", "TEST-134001"])

    def test_qc_rejects_explicit_test_case_ids(self):
        with self.assertRaisesRegex(qcsvc.QcReportError, "Chỉ STG/PRD"):
            qcsvc.normalize_inputs("PC-1", "QC", test_case_ids="TEST-1")

    @patch.object(qcsvc.jsvc, "get_issue")
    @patch.object(qcsvc, "configuration_status")
    def test_preview_blocks_qc_when_story_is_not_in_test(self, config, get_issue):
        config.return_value = {"ready": True, "missing": []}
        get_issue.return_value = {
            "key": "PC-1", "summary": "Story", "status": "Open", "url": "https://jira/PC-1",
        }
        result = qcsvc.preview("PC-1", "QC")
        self.assertFalse(result["can_execute"])
        self.assertIn("In Test", result["blockers"][0])

    @patch.object(qcsvc.subprocess, "run")
    @patch.object(qcsvc, "_runner", return_value=(["/usr/local/bin/qc-report"], "installed"))
    @patch.object(qcsvc, "configuration_status", return_value={"ready": True, "missing": []})
    def test_execute_uses_argument_list_and_parses_json(self, config, runner, run):
        run.return_value = SimpleNamespace(
            returncode=0,
            stdout='{"ticket":"PC-1","environment":"PRD"}',
            stderr="[testlink] done",
        )
        result = qcsvc.execute("PC-1", "PRD", "2026.08.B", "TEST-12")
        command = run.call_args.args[0]
        self.assertEqual(command[:3], ["/usr/local/bin/qc-report", "--environment=PRD", "PC-1"])
        self.assertIn("--test-case=TEST-12", command)
        self.assertEqual(result["result"]["environment"], "PRD")


class QcReportRouteTest(unittest.IsolatedAsyncioTestCase):
    async def test_preview_route_renders_preflight(self):
        request = _RequestStub()
        preflight = {"ticket": "PC-1", "can_execute": False}
        with (
            patch.object(webapp.qcreportsvc, "preview", return_value=preflight) as preview,
            patch.object(webapp.qcreportsvc, "configuration_status", return_value={"ready": False, "missing": []}),
            patch.object(qc_report_routes, "render", side_effect=lambda request, name, **ctx: {"name": name, **ctx}),
        ):
            response = await webapp.qc_report_preview(
                request, ticket="pc-1", environment="qc", sprint="", test_case_ids="", user="qe",
            )
        self.assertEqual(response["name"], "qc_report.html")
        self.assertIs(response["preview"], preflight)
        preview.assert_called_once_with("pc-1", "qc", "", "")

    async def test_run_route_requires_explicit_confirmation(self):
        request = _RequestStub()
        with (
            patch.object(webapp.qcreportsvc, "execute") as execute,
            patch.object(webapp.qcreportsvc, "configuration_status", return_value={"ready": False, "missing": []}),
            patch.object(qc_report_routes, "render", side_effect=lambda request, name, **ctx: {"name": name, **ctx}),
        ):
            response = await webapp.qc_report_run(
                request, ticket="PC-1", environment="QC", sprint="", test_case_ids="",
                confirm_write="", user="qe",
            )
        execute.assert_not_called()
        self.assertIsNone(response["execution"])
        self.assertEqual(request.session["_flashes"][0]["category"], "error")

    def test_template_exposes_preview_and_confirmed_write_actions(self):
        template = (APP_DIR / "templates" / "qc_report.html").read_text(encoding="utf-8")
        base = (APP_DIR / "templates" / "base.html").read_text(encoding="utf-8")
        self.assertIn('action="/qc-report/preview"', template)
        self.assertIn('action="/qc-report/run"', template)
        self.assertIn('name="confirm_write"', template)
        self.assertIn("đánh kết quả Passed", template)
        self.assertIn('href="/qc-report"', base)


if __name__ == "__main__":
    unittest.main()
