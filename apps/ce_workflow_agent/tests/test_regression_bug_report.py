import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("WEB_PASSWORD", "test-password")
os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")

import app as webapp  # noqa: E402
from services import service_regression_bugs as rbsvc  # noqa: E402


class _TempDb:
    def __enter__(self):
        self._dir = tempfile.TemporaryDirectory()
        self._patch = patch.object(rbsvc, "DB_PATH", Path(self._dir.name) / "bugs.sqlite3")
        self._patch.start()
        return self

    def __exit__(self, *exc):
        self._patch.stop()
        self._dir.cleanup()


class ServiceRegressionBugsTest(unittest.TestCase):
    def test_record_and_latest_per_case(self):
        with _TempDb():
            self.assertEqual(rbsvc.bugs_for("money-recovery"), {})
            rbsvc.record("money-recovery", "TC-MR-028", "PCPOP-1", "qe")
            rbsvc.record("money-recovery", "TC-MR-028", "PCPOP-2", "qe")
            rbsvc.record("freeze-balance", "TC-FB-001", "PCPOP-3", "qe")
            self.assertEqual(rbsvc.bugs_for("money-recovery"), {"TC-MR-028": "PCPOP-2"})
            self.assertEqual(rbsvc.latest("money-recovery", "TC-MR-028"), "PCPOP-2")
            self.assertIsNone(rbsvc.latest("money-recovery", "TC-MR-001"))


class _Req:
    session = {}


OPEN = {"status": "Open", "done": False}
DONE = {"status": "Resolved", "done": True}


class IssueStatusesTest(unittest.TestCase):
    def test_done_by_status_category_or_resolution(self):
        raw = {"issues": [
            {"key": "PCPOP-1", "fields": {"status": {"name": "Open", "statusCategory": {"key": "new"}}, "resolution": None}},
            {"key": "PCPOP-2", "fields": {"status": {"name": "Closed", "statusCategory": {"key": "done"}}, "resolution": None}},
            {"key": "PCPOP-3", "fields": {"status": {"name": "Resolved", "statusCategory": {"key": "indeterminate"}}, "resolution": {"name": "Fixed"}}},
        ]}
        with patch.object(webapp.jsvc.jra, "search", return_value=raw) as s:
            got = webapp.jsvc.issue_statuses(["PCPOP-1", "PCPOP-2", "PCPOP-3"])
        self.assertIn("key in (PCPOP-1,PCPOP-2,PCPOP-3)", s.call_args[0][0])
        self.assertEqual(got, {"PCPOP-1": {"status": "Open", "done": False},
                               "PCPOP-2": {"status": "Closed", "done": True},
                               "PCPOP-3": {"status": "Resolved", "done": True}})
        self.assertEqual(webapp.jsvc.issue_statuses([]), {})


class ReportRouteTest(unittest.IsolatedAsyncioTestCase):
    async def _post(self, tc_id="TC-MR-028", slug="money-recovery", statuses=None, **report):
        st = {"side_effect": statuses} if isinstance(statuses, Exception) else {"return_value": statuses or {}}
        with patch.object(webapp.jsvc, "report_bug", **report) as rb, \
             patch.object(webapp.jsvc, "issue_statuses", **st):
            resp = await webapp.regression_report_bug(
                _Req(), slug=slug, tc_id=tc_id, summary="[CXM] S", description="D", user="qe")
        return resp, rb

    async def test_creates_bug_linked_to_story_with_epic_and_no_assignee(self):
        with _TempDb():
            resp, rb = await self._post(return_value=("PCPOP-900", None))
            self.assertEqual(resp.status_code, 200)
            body = json.loads(resp.body)
            self.assertEqual(body["bug_key"], "PCPOP-900")
            self.assertTrue(body["url"].endswith("/browse/PCPOP-900"))
            self.assertIsNone(body["warning"])
            rb.assert_called_once_with(
                "PCPOP-163623", "[CXM] S", "D", priority="P3 (Medium)", assignee=None,
                severity="Medium", environments="Sandbox_QC", epic_link="PCPOP-163332",
                sub_domain="Internal Tool")
            self.assertEqual(rbsvc.latest("money-recovery", "TC-MR-028"), "PCPOP-900")

    async def test_in_app_feature_uses_help_center_sub_domain(self):
        with _TempDb():
            resp, rb = await self._post(tc_id="TC-01", slug="chatbot", return_value=("PCPOP-903", None))
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(rb.call_args.kwargs["sub_domain"], "Help Center")

    async def test_existing_open_bug_blocks_new_bug(self):
        with _TempDb():
            rbsvc.record("money-recovery", "TC-MR-028", "PCPOP-1", "qe")
            resp, rb = await self._post(statuses={"PCPOP-1": OPEN}, return_value=("PCPOP-901", None))
            self.assertEqual(resp.status_code, 409)
            body = json.loads(resp.body)
            self.assertEqual((body["bug_key"], body["status"], body["done"]), ("PCPOP-1", "Open", False))
            rb.assert_not_called()

    async def test_existing_resolved_bug_allows_new_bug(self):
        with _TempDb():
            rbsvc.record("money-recovery", "TC-MR-028", "PCPOP-1", "qe")
            resp, rb = await self._post(statuses={"PCPOP-1": DONE}, return_value=("PCPOP-902", None))
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(rbsvc.latest("money-recovery", "TC-MR-028"), "PCPOP-902")

    async def test_cannot_check_status_refuses_to_avoid_duplicate(self):
        with _TempDb():
            rbsvc.record("money-recovery", "TC-MR-028", "PCPOP-1", "qe")
            resp, rb = await self._post(statuses=webapp.jsvc.JiraError("down"), return_value=("X", None))
            self.assertEqual(resp.status_code, 503)
            self.assertIn("PCPOP-1", json.loads(resp.body)["detail"])
            # Bug không còn trên Jira (bị xoá) cũng coi như chưa kiểm tra được → không tạo.
            resp, _ = await self._post(statuses={}, return_value=("X", None))
            self.assertEqual(resp.status_code, 503)
            rb.assert_not_called()

    async def test_jira_error_saves_nothing(self):
        with _TempDb():
            resp, _ = await self._post(side_effect=webapp.jsvc.JiraError("boom"))
            self.assertEqual(resp.status_code, 502)
            self.assertIn("boom", json.loads(resp.body)["detail"])
            self.assertIsNone(rbsvc.latest("money-recovery", "TC-MR-028"))

    async def test_link_failure_still_saves_and_warns(self):
        with _TempDb():
            resp, _ = await self._post(return_value=("PCPOP-903", "link thất bại"))
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(json.loads(resp.body)["warning"], "link thất bại")
            self.assertEqual(rbsvc.latest("money-recovery", "TC-MR-028"), "PCPOP-903")

    async def test_unknown_feature_or_empty_summary_rejected(self):
        with _TempDb():
            resp, rb = await self._post(slug="nope", return_value=("X", None))
            self.assertEqual(resp.status_code, 404)
            with patch.object(webapp.jsvc, "report_bug") as rb2:
                resp = await webapp.regression_report_bug(
                    _Req(), slug="money-recovery", tc_id="TC-MR-028", summary="  ", description="D", user="qe")
            self.assertEqual(resp.status_code, 400)
            rb.assert_not_called()
            rb2.assert_not_called()


class BugStatusRouteTest(unittest.IsolatedAsyncioTestCase):
    async def test_returns_status_per_case(self):
        with _TempDb():
            rbsvc.record("money-recovery", "TC-MR-028", "PCPOP-1", "qe")
            rbsvc.record("money-recovery", "TC-MR-030", "PCPOP-2", "qe")
            with patch.object(webapp.jsvc, "issue_statuses",
                              return_value={"PCPOP-1": OPEN, "PCPOP-2": DONE}) as st:
                resp = await webapp.regression_bug_status(_Req(), slug="money-recovery", user="qe")
            st.assert_called_once()
            body = json.loads(resp.body)
            self.assertEqual(body["TC-MR-028"]["key"], "PCPOP-1")
            self.assertFalse(body["TC-MR-028"]["done"])
            self.assertTrue(body["TC-MR-030"]["done"])
            self.assertEqual(body["TC-MR-030"]["status"], "Resolved")

    async def test_no_bugs_no_jira_call_and_jira_error_502(self):
        with _TempDb():
            with patch.object(webapp.jsvc, "issue_statuses") as st:
                resp = await webapp.regression_bug_status(_Req(), slug="money-recovery", user="qe")
            self.assertEqual(json.loads(resp.body), {})
            st.assert_not_called()
            rbsvc.record("money-recovery", "TC-MR-028", "PCPOP-1", "qe")
            with patch.object(webapp.jsvc, "issue_statuses", side_effect=webapp.jsvc.JiraError("x")):
                resp = await webapp.regression_bug_status(_Req(), slug="money-recovery", user="qe")
            self.assertEqual(resp.status_code, 502)


class TemplateTest(unittest.TestCase):
    def test_button_only_for_real_automation_and_dialog_present(self):
        t = (APP_DIR / "templates" / "feature_detail.html").read_text(encoding="utf-8")
        i = t.index('id="tc-bug-{{ tc.id }}"')
        self.assertIn("{% if tc.automated == true or tc.automated == \"single\" %}", t[i - 400:i])
        self.assertIn('id="bug-dialog"', t)
        self.assertIn("/regression/' + id + '/report-bug", t)
        # Nút hiện/ẩn theo trạng thái Fail ngay trong setStatusPill.
        fn = t[t.index("function setStatusPill"):]
        self.assertIn("updateBugButton(id", fn[:600])
        # Trạng thái bug lấy từ Jira khi mở trang; chỉ bug đã xong mới cho "Tạo bug mới".
        self.assertIn("/regression/bug-status", t)
        upd = t[t.index("function updateBugButton"):]
        self.assertIn("bugDone", upd[:900])


if __name__ == "__main__":
    unittest.main()
