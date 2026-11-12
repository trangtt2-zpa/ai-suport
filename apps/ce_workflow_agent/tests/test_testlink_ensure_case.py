import json
import sys
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import MagicMock, patch

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))
sys.path.insert(0, str(APP_DIR.parent.parent / "packages" / "ce_clients"))

import testlink_api as tla  # noqa: E402


class _TL:
    """Giả lập client TestLink: ghi lại lời gọi ghi (createTestCase / addTestCaseToTestPlan)."""

    def __init__(self, suite_cases, plan_cases, detail=None):
        self.suite_cases, self.plan_cases = suite_cases, plan_cases
        self.detail = detail or {"full_tc_external_id": "TEST-1", "version": 3}
        self.writes = []

    def getTestCasesForTestSuite(self, p):
        return self.suite_cases

    def getTestCasesForTestPlan(self, p):
        return self.plan_cases

    def getTestCase(self, p):
        return [self.detail]

    def createTestCase(self, p):
        self.writes.append(("create", p))
        return [{"message": "ok", "id": "999", "additionalInfo": {}}]

    def addTestCaseToTestPlan(self, p):
        self.writes.append(("add", p))
        return [{"message": "ok"}]


def _run(tl, **over):
    args = Namespace(suite_id="10", project_id="1", plan_id="20", name="Verify abc", summary="", steps=None,
                     preconditions="", author="qe", dry=False)
    for k, v in over.items():
        setattr(args, k, v)
    fake = MagicMock()
    fake.tl = tl
    out = []
    with patch.object(tla, "client", return_value=fake), patch.object(tla, "ok", side_effect=out.append):
        tla.cmd_ensure_case(args)
    return out[0]


class FindCaseByNameTest(unittest.TestCase):
    def test_ignores_case_and_extra_spaces(self):
        cases = [{"id": "1", "name": "Verify  Upload  Image"}]
        self.assertEqual(tla.find_case_by_name(cases, " verify upload image ")["id"], "1")
        self.assertIsNone(tla.find_case_by_name(cases, "Verify other"))

    def test_as_list_handles_testlink_shapes(self):
        self.assertEqual(tla._as_list(""), [])
        self.assertEqual(tla._as_list({"id": "1", "name": "a"}), [{"id": "1", "name": "a"}])
        self.assertEqual(len(tla._as_list({"1": {"id": "1"}, "2": {"id": "2"}})), 2)


class EnsureCaseTest(unittest.TestCase):
    def test_reuses_existing_case_already_in_plan_without_writing(self):
        tl = _TL([{"id": "5", "name": "verify ABC"}], {"5": {}})
        out = _run(tl)
        self.assertEqual((out["action"], out["testcase_id"], out["in_plan"], out["created"]), ("reuse", "5", True, False))
        self.assertEqual(out["external_id"], "TEST-1")
        self.assertEqual(tl.writes, [])

    def test_reuses_existing_case_and_adds_to_plan_when_missing(self):
        tl = _TL([{"id": "5", "name": "Verify abc"}], {})
        out = _run(tl)
        self.assertTrue(out["added_to_plan"])
        self.assertEqual([w[0] for w in tl.writes], ["add"])
        self.assertEqual(tl.writes[0][1]["version"], 3)

    def test_creates_with_steps_then_adds_to_plan_when_name_is_new(self):
        steps = [{"step_number": 1, "actions": "a", "expected_results": "b", "execution_type": 1}]
        tl = _TL([{"id": "5", "name": "Verify khac"}], {})
        out = _run(tl, steps=json.dumps(steps))
        self.assertEqual((out["action"], out["created"], out["added_to_plan"]), ("created", True, True))
        kinds = [w[0] for w in tl.writes]
        self.assertEqual(kinds, ["create", "add"])
        self.assertEqual(tl.writes[0][1]["steps"], steps)
        self.assertEqual(tl.writes[1][1]["testcaseid"], "999")

    def test_dry_run_never_writes(self):
        tl = _TL([], {})
        out = _run(tl, dry=True)
        self.assertEqual((out["action"], out["testcase_id"]), ("create", None))
        self.assertEqual(tl.writes, [])
        tl2 = _TL([{"id": "5", "name": "Verify abc"}], {})
        self.assertEqual(_run(tl2, dry=True)["in_plan"], False)
        self.assertEqual(tl2.writes, [])


if __name__ == "__main__":
    unittest.main()
