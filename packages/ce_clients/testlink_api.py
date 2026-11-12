#!/usr/bin/env python3
"""TestLink XML-RPC CLI — ZaloPay CE Team"""

import os
import sys
import json
import argparse
import xmlrpc.client
from pathlib import Path


def load_env():
    env_path = Path(__file__).resolve().parent.parent.parent / ".env"
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, value = line.partition("=")
                key = key.strip()
                value = value.strip()
                if key not in os.environ:
                    os.environ[key] = value


load_env()

TESTLINK_URL = os.getenv("TESTLINK_URL", "https://testlink.zalopay.vn")
TESTLINK_API_KEY = os.getenv("TESTLINK_API_KEY", "")
# "api" từng là giá trị mặc định ở đây nhưng KHÔNG phải user TestLink có thật — mọi lệnh tạo/sửa
# test case dùng mặc định này đều lỗi "[10000] Cannot Find User Login provided (api)". Phải cấu
# hình đúng 1 login TestLink thật qua biến này.
TESTLINK_DEFAULT_AUTHOR = os.getenv("TESTLINK_DEFAULT_AUTHOR", "")
API_ENDPOINT = f"{TESTLINK_URL.rstrip('/')}/lib/api/xmlrpc/v1/xmlrpc.php"
DEV_KEY = {"devKey": TESTLINK_API_KEY}


import re as _re
# Bare & not followed by a valid XML entity reference
_FIX_ENTITY = _re.compile(rb'&(?!(amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)')
# Control chars invalid in XML 1.0 (all except \t \n \r)
_FIX_CTRL = _re.compile(rb'[\x00-\x08\x0b\x0c\x0e-\x1f]')


def _call(method, params):
    """Make a TestLink XML-RPC call, sanitising the response before XML parsing."""
    import urllib.request
    body = xmlrpc.client.dumps((params,), method).encode('utf-8')
    req = urllib.request.Request(
        API_ENDPOINT,
        data=body,
        headers={'Content-Type': 'text/xml', 'User-Agent': 'testlink-cli/1.0'},
    )
    with urllib.request.urlopen(req) as resp:
        raw = resp.read()
    clean = _FIX_ENTITY.sub(rb'&amp;', raw)
    clean = _FIX_CTRL.sub(b'', clean)
    result, _ = xmlrpc.client.loads(clean)
    return result[0]


def client():
    """Return a proxy-like namespace where tl.<method>(params) calls _call."""
    class _Method:
        def __init__(self, name): self._name = name
        def __call__(self, params): return _call(self._name, params)
    class _NS:
        def __getattr__(self, name): return _Method(f'tl.{name}')
    class _Proxy:
        tl = _NS()
    return _Proxy()


def ok(data):
    print(json.dumps(data, ensure_ascii=False, indent=2, default=str))


def err(msg):
    print(json.dumps({"error": msg}, ensure_ascii=False), file=sys.stderr)
    sys.exit(1)


def guard(result):
    if isinstance(result, list) and result and isinstance(result[0], dict):
        code = result[0].get("code")
        if code and str(code) != "0":
            err(f"TestLink [{code}]: {result[0].get('message', 'unknown error')}")
    return result


# ── A. Tra cứu ───────────────────────────────────────────────────────────────

def cmd_list_projects(args):
    ok(guard(client().tl.getProjects(DEV_KEY)))


def cmd_list_plans(args):
    c = client()
    if args.project_id:
        ok(guard(c.tl.getProjectTestPlans({**DEV_KEY, "testprojectid": args.project_id})))
    else:
        proj = guard(c.tl.getTestProjectByName({**DEV_KEY, "testprojectname": args.project}))
        if isinstance(proj, dict):
            proj_id = proj.get("id")
        elif isinstance(proj, list) and proj:
            proj_id = proj[0].get("id")
        else:
            err(f"Không tìm thấy project: {args.project}")
        ok(guard(c.tl.getProjectTestPlans({**DEV_KEY, "testprojectid": proj_id})))


def cmd_list_builds(args):
    ok(guard(client().tl.getBuildsForTestPlan({
        **DEV_KEY, "testplanid": args.plan_id
    })))


def cmd_list_suites(args):
    ok(guard(client().tl.getTestSuitesForTestPlan({
        **DEV_KEY, "testplanid": args.plan_id
    })))


def cmd_list_cases(args):
    params = {**DEV_KEY, "testplanid": args.plan_id}
    if args.suite_id:
        params["testsuiteid"] = args.suite_id
    if args.build_id:
        params["buildid"] = args.build_id
    ok(guard(client().tl.getTestCasesForTestPlan(params)))


def cmd_get_case(args):
    params = {**DEV_KEY}
    if args.external_id:
        params["testcaseexternalid"] = args.external_id
    else:
        params["testcaseid"] = args.case_id
    ok(guard(client().tl.getTestCase(params)))


# ── B. Tạo / Cập nhật Test Case ──────────────────────────────────────────────

def cmd_create_case(args):
    author = args.author or TESTLINK_DEFAULT_AUTHOR
    if not author:
        err("Thiếu author login TestLink hợp lệ — truyền --author hoặc cấu hình "
            "TESTLINK_DEFAULT_AUTHOR trong .env.")
    steps = json.loads(args.steps) if args.steps else []
    ok(guard(client().tl.createTestCase({
        **DEV_KEY,
        "testsuiteid": args.suite_id,
        "testprojectid": args.project_id,
        "testcasename": args.name,
        "authorlogin": author,
        "summary": args.summary or "",
        "steps": steps,
        "preconditions": args.preconditions or "",
        "importance": int(args.importance or 2),
        "executiontype": int(args.execution_type or 1),
        "order": 0,
        "checkduplicatedname": 1,
        "actiononduplicatedname": "block",
    })))


# ── B2. Tạo case có kiểm tra trùng tên (dùng cho skill ce-ticket-report) ──────

def _as_list(result):
    """Chuẩn hoá kết quả TestLink về list[dict]: '' (rỗng) / dict phẳng 1 phần tử / dict keyed theo id."""
    if isinstance(result, dict):
        if result and all(isinstance(v, dict) for v in result.values()):
            return list(result.values())
        return [result] if "id" in result else []
    if isinstance(result, list):
        return [x for x in result if isinstance(x, dict)]
    return []


def _norm_name(name):
    return " ".join((name or "").split()).casefold()


def find_case_by_name(cases, name):
    """Tìm case cùng tên (bỏ khác biệt hoa/thường và khoảng trắng thừa) trong danh sách case của 1 suite."""
    target = _norm_name(name)
    for tc in cases:
        if _norm_name(tc.get("name") or tc.get("tcase_name")) == target:
            return tc
    return None


def cmd_ensure_case(args):
    """Dùng lại case cùng tên trong suite nếu có; chưa có thì tạo (kèm step). Rồi bảo đảm case thuộc plan.

    --dry: chỉ đọc — báo sẽ dùng lại hay tạo mới và có cần thêm vào plan không, không ghi gì.
    """
    c = client()
    suite_cases = _as_list(guard(c.tl.getTestCasesForTestSuite({
        **DEV_KEY, "testsuiteid": args.suite_id, "deep": False, "details": "simple"})))
    found = find_case_by_name(suite_cases, args.name)
    created = False
    tc_id = str(found.get("id")) if found else None
    if not found and not args.dry:
        author = args.author or TESTLINK_DEFAULT_AUTHOR
        if not author:
            err("Thiếu author login TestLink hợp lệ — truyền --author hoặc cấu hình TESTLINK_DEFAULT_AUTHOR trong .env.")
        res = _as_list(guard(c.tl.createTestCase({
            **DEV_KEY, "testsuiteid": args.suite_id, "testprojectid": args.project_id,
            "testcasename": args.name, "authorlogin": author, "summary": args.summary or "",
            "steps": json.loads(args.steps) if args.steps else [],
            "preconditions": args.preconditions or "", "importance": 2, "executiontype": 1,
            "order": 0, "checkduplicatedname": 1, "actiononduplicatedname": "block"})))
        tc_id = str(res[0].get("id")) if res else None
        if not tc_id:
            err("Tạo test case không trả về id.")
        created = True
    out = {"action": "reuse" if found else ("create" if args.dry else "created"), "testcase_id": tc_id,
           "name": args.name, "external_id": None, "in_plan": None, "added_to_plan": False}
    if tc_id:
        detail = c.tl.getTestCase({**DEV_KEY, "testcaseid": tc_id})
        if isinstance(detail, list):
            detail = detail[0] if detail else {}
        if isinstance(detail, dict):
            out["external_id"] = detail.get("full_tc_external_id") or None
            version = int(detail.get("version", 1))
        else:
            version = 1
        if args.plan_id:
            plan_cases = guard(c.tl.getTestCasesForTestPlan({**DEV_KEY, "testplanid": args.plan_id}))
            plan_ids = {str(k) for k in plan_cases} if isinstance(plan_cases, dict) else set()
            out["in_plan"] = tc_id in plan_ids
            if not out["in_plan"] and not args.dry:
                guard(c.tl.addTestCaseToTestPlan({**DEV_KEY, "testprojectid": args.project_id,
                    "testplanid": args.plan_id, "testcaseid": tc_id, "version": version}))
                out["in_plan"] = True
                out["added_to_plan"] = True
    out["created"] = created
    ok(out)



def cmd_update_case(args):
    params = {**DEV_KEY, "testcaseid": args.case_id}
    if args.name:
        params["testcasename"] = args.name
    if args.summary:
        params["summary"] = args.summary
    if args.steps:
        params["steps"] = json.loads(args.steps)
    if args.preconditions:
        params["preconditions"] = args.preconditions
    ok(guard(client().tl.updateTestCase(params)))


# ── C. Tạo Test Plan ─────────────────────────────────────────────────────────

def cmd_create_plan(args):
    ok(guard(client().tl.createTestPlan({
        **DEV_KEY,
        "testprojectname": args.project,
        "testplanname": args.name,
        "notes": args.notes or "",
        "active": 1,
        "public": 1,
    })))


# ── D. Tạo Build ─────────────────────────────────────────────────────────────

def cmd_create_build(args):
    ok(guard(client().tl.createBuild({
        **DEV_KEY,
        "testplanid": args.plan_id,
        "buildname": args.name,
        "buildnotes": args.notes or "",
        "active": 1,
        "open": 1,
    })))


def cmd_add_cases(args):
    """Thêm một hoặc nhiều test case vào test plan."""
    c = client()
    ids = [x.strip() for x in args.external_ids.split(",") if x.strip()]
    results = []
    for eid in ids:
        # Resolve testcase_id and version from external ID
        tc = c.tl.getTestCase({**DEV_KEY, "testcaseexternalid": eid})
        if isinstance(tc, list):
            tc = tc[0]
        tc_id = tc.get("testcase_id")   # internal ID, NOT "id" which is the version row ID
        version = int(args.version or tc.get("version", 1))
        params = {
            **DEV_KEY,
            "testprojectid": args.project_id,
            "testplanid": args.plan_id,
            "testcaseid": tc_id,
            "version": version,
        }
        r = c.tl.addTestCaseToTestPlan(params)
        results.append({"external_id": eid, "testcase_id": tc_id, "result": r})
    ok(results)


def cmd_remove_cases(args):
    """Xóa một hoặc nhiều test case khỏi test plan."""
    c = client()
    ids = [x.strip() for x in args.external_ids.split(",") if x.strip()]
    results = []
    for eid in ids:
        params = {
            **DEV_KEY,
            "testprojectid": args.project_id,
            "testplanid": args.plan_id,
            "testcaseexternalid": eid,
        }
        r = c.tl.removeTestCaseFromTestPlan(params)
        results.append({"external_id": eid, "result": r})
    ok(results)


def cmd_delete_build(args):
    ok(guard(client().tl.deleteBuild({
        **DEV_KEY,
        "buildid": args.build_id,
    })))


def cmd_update_build(args):
    params = {**DEV_KEY, "buildid": args.build_id}
    if args.name:
        params["buildname"] = args.name
    if args.notes is not None:
        params["buildnotes"] = args.notes
    if args.active is not None:
        params["active"] = int(args.active)
    if args.open is not None:
        params["open"] = int(args.open)
    ok(guard(client().tl.updateBuild(params)))


# ── E. Báo cáo kết quả ───────────────────────────────────────────────────────

def cmd_report_result(args):
    params = {
        **DEV_KEY,
        "testplanid": args.plan_id,
        "buildid": args.build_id,
        "status": args.status,
        "notes": args.notes or "",
        "overwrite": 1,
    }
    if args.external_id:
        params["testcaseexternalid"] = args.external_id
    else:
        params["testcaseid"] = args.case_id
    ok(guard(client().tl.reportTCResult(params)))


def cmd_report_bulk(args):
    """Báo cáo nhiều kết quả từ JSON file hoặc stdin."""
    raw = sys.stdin.read() if args.file == "-" else Path(args.file).read_text()
    items = json.loads(raw)
    results = []
    c = client()
    for item in items:
        params = {
            **DEV_KEY,
            "testplanid": item["plan_id"],
            "buildid": item["build_id"],
            "status": item["status"],
            "notes": item.get("notes", ""),
            "overwrite": 1,
        }
        if "external_id" in item:
            params["testcaseexternalid"] = item["external_id"]
        else:
            params["testcaseid"] = item["case_id"]
        r = c.tl.reportTCResult(params)
        results.append({"input": item, "result": r})
    ok(results)


# ── F. Test Report & Summary ──────────────────────────────────────────────────

def cmd_get_report(args):
    ok(guard(client().tl.getTotalsForTestPlan({
        **DEV_KEY, "testplanid": args.plan_id
    })))


def cmd_sync_report(args):
    """Lấy toàn bộ execution results và xuất structured report."""
    c = client()
    params = {**DEV_KEY, "testplanid": args.plan_id}
    if args.build_id:
        params["buildid"] = args.build_id

    cases = guard(c.tl.getTestCasesForTestPlan(params))

    summary = {"pass": 0, "fail": 0, "blocked": 0, "not_run": 0, "total": 0}
    details = []

    if isinstance(cases, dict):
        for tc_id, platforms in cases.items():
            if isinstance(platforms, dict):
                for _, tc in platforms.items():
                    status = tc.get("exec_status", "n")
                    summary["total"] += 1
                    if status == "p":
                        summary["pass"] += 1
                    elif status == "f":
                        summary["fail"] += 1
                    elif status == "b":
                        summary["blocked"] += 1
                    else:
                        summary["not_run"] += 1
                    details.append({
                        "id": tc_id,
                        "external_id": tc.get("external_id", ""),
                        "name": tc.get("tcase_name", ""),
                        "suite": tc.get("tsuite_name", ""),
                        "status": status,
                        "assignee": tc.get("user_id", ""),
                    })

    pass_rate = round(summary["pass"] / summary["total"] * 100, 1) if summary["total"] else 0
    ok({
        "plan_id": args.plan_id,
        "build_id": args.build_id,
        "summary": summary,
        "pass_rate": pass_rate,
        "details": details,
    })


# ── G. CI/CD Audit ───────────────────────────────────────────────────────────

def cmd_audit_cicd(args):
    """Kiểm tra coverage theo từng build — dùng để audit CI/CD pipeline."""
    c = client()
    builds = guard(c.tl.getBuildsForTestPlan({**DEV_KEY, "testplanid": args.plan_id}))

    audit = []
    if isinstance(builds, list):
        for build in builds:
            bid = build.get("id")
            cases = c.tl.getTestCasesForTestPlan({
                **DEV_KEY,
                "testplanid": args.plan_id,
                "buildid": bid,
            })
            executed = not_run = total = 0
            failed = blocked = 0
            if isinstance(cases, dict):
                for _, platforms in cases.items():
                    if isinstance(platforms, dict):
                        for _, tc in platforms.items():
                            total += 1
                            s = tc.get("exec_status", "n")
                            if s == "p":
                                executed += 1
                            elif s == "f":
                                executed += 1
                                failed += 1
                            elif s == "b":
                                executed += 1
                                blocked += 1
                            else:
                                not_run += 1
            audit.append({
                "build_id": bid,
                "build_name": build.get("name", ""),
                "active": build.get("active", "0") == "1",
                "release_date": build.get("release_date", ""),
                "total": total,
                "executed": executed,
                "passed": executed - failed - blocked,
                "failed": failed,
                "blocked": blocked,
                "not_run": not_run,
                "coverage_pct": round(executed / total * 100, 1) if total else 0,
            })

    ok({"plan_id": args.plan_id, "builds": audit})


# ── CLI ───────────────────────────────────────────────────────────────────────

def main():
    if not TESTLINK_API_KEY:
        err("TESTLINK_API_KEY chưa được set. Thêm vào file .env.")

    p = argparse.ArgumentParser(description="TestLink CLI — ZaloPay CE")
    sub = p.add_subparsers(dest="cmd", required=True)

    # A — Tra cứu
    sub.add_parser("list-projects")

    sp = sub.add_parser("list-plans")
    sp.add_argument("--project", default=None)
    sp.add_argument("--project-id", default=None)

    sp = sub.add_parser("list-builds")
    sp.add_argument("--plan-id", required=True)

    sp = sub.add_parser("list-suites")
    sp.add_argument("--plan-id", required=True)

    sp = sub.add_parser("list-cases")
    sp.add_argument("--plan-id", required=True)
    sp.add_argument("--suite-id", default=None)
    sp.add_argument("--build-id", default=None)

    sp = sub.add_parser("get-case")
    sp.add_argument("--case-id", default=None)
    sp.add_argument("--external-id", default=None)

    # B — Tạo / Cập nhật Test Case
    sp = sub.add_parser("create-case")
    sp.add_argument("--suite-id", required=True)
    sp.add_argument("--project-id", required=True)
    sp.add_argument("--name", required=True)
    sp.add_argument("--summary", default="")
    sp.add_argument("--steps", default=None, help='JSON: [{"step_number":1,"actions":"...","expected_results":"...","execution_type":1}]')
    sp.add_argument("--preconditions", default="")
    sp.add_argument("--importance", default=2)
    sp.add_argument("--execution-type", default=1, help="1=manual 2=automated")
    sp.add_argument("--author", default=None)

    sp = sub.add_parser("ensure-case", help="Dùng lại case cùng tên trong suite, chưa có thì tạo; rồi đảm bảo case thuộc plan")
    sp.add_argument("--suite-id", required=True)
    sp.add_argument("--project-id", required=True)
    sp.add_argument("--plan-id", default=None, help="Nếu có: thêm case vào plan khi chưa thuộc plan")
    sp.add_argument("--name", required=True)
    sp.add_argument("--summary", default="")
    sp.add_argument("--steps", default=None, help='JSON: [{"step_number":1,"actions":"...","expected_results":"...","execution_type":1}]')
    sp.add_argument("--preconditions", default="")
    sp.add_argument("--author", default=None)
    sp.add_argument("--dry", action="store_true", help="Chỉ đọc: báo sẽ dùng lại hay tạo mới, không ghi")

    sp = sub.add_parser("update-case")
    sp.add_argument("--case-id", required=True)
    sp.add_argument("--name", default=None)
    sp.add_argument("--summary", default=None)
    sp.add_argument("--steps", default=None)
    sp.add_argument("--preconditions", default=None)

    # C — Tạo Test Plan
    sp = sub.add_parser("create-plan")
    sp.add_argument("--project", required=True)
    sp.add_argument("--name", required=True)
    sp.add_argument("--notes", default="")

    # A7 — Add / Remove test cases khỏi plan
    sp = sub.add_parser("add-cases")
    sp.add_argument("--plan-id", required=True)
    sp.add_argument("--project-id", required=True)
    sp.add_argument("--external-ids", required=True,
                    help="Danh sách external ID cách nhau bằng dấu phẩy, vd: TEST-1,TEST-2")
    sp.add_argument("--version", default=None, help="Phiên bản test case (mặc định: mới nhất)")

    sp = sub.add_parser("remove-cases")
    sp.add_argument("--plan-id", required=True)
    sp.add_argument("--project-id", required=True)
    sp.add_argument("--external-ids", required=True,
                    help="Danh sách external ID cách nhau bằng dấu phẩy, vd: TEST-1,TEST-2")

    # D — Tạo / Xóa / Cập nhật Build
    sp = sub.add_parser("create-build")
    sp.add_argument("--plan-id", required=True)
    sp.add_argument("--name", required=True)
    sp.add_argument("--notes", default="")

    sp = sub.add_parser("delete-build")
    sp.add_argument("--build-id", required=True)

    sp = sub.add_parser("update-build")
    sp.add_argument("--build-id", required=True)
    sp.add_argument("--name", default=None, help="Tên build mới")
    sp.add_argument("--notes", default=None, help="Ghi chú mới")
    sp.add_argument("--active", default=None, type=int, choices=[0, 1])
    sp.add_argument("--open", default=None, type=int, choices=[0, 1])

    # E — Báo cáo kết quả
    sp = sub.add_parser("report-result")
    sp.add_argument("--plan-id", required=True)
    sp.add_argument("--build-id", required=True)
    sp.add_argument("--status", required=True, choices=["p", "f", "b"],
                    help="p=pass f=fail b=blocked")
    sp.add_argument("--case-id", default=None)
    sp.add_argument("--external-id", default=None)
    sp.add_argument("--notes", default="")

    sp = sub.add_parser("report-bulk")
    sp.add_argument("--file", default="-", help="JSON file hoặc - để đọc stdin")

    # F — Report & Summary
    sp = sub.add_parser("get-report")
    sp.add_argument("--plan-id", required=True)

    sp = sub.add_parser("sync-report")
    sp.add_argument("--plan-id", required=True)
    sp.add_argument("--build-id", default=None)

    # G — CI/CD Audit
    sp = sub.add_parser("audit-cicd")
    sp.add_argument("--plan-id", required=True)

    args = p.parse_args()

    {
        "list-projects": cmd_list_projects,
        "list-plans": cmd_list_plans,
        "list-builds": cmd_list_builds,
        "list-suites": cmd_list_suites,
        "list-cases": cmd_list_cases,
        "get-case": cmd_get_case,
        "create-case": cmd_create_case,
        "ensure-case": cmd_ensure_case,
        "update-case": cmd_update_case,
        "add-cases": cmd_add_cases,
        "remove-cases": cmd_remove_cases,
        "create-plan": cmd_create_plan,
        "create-build": cmd_create_build,
        "delete-build": cmd_delete_build,
        "update-build": cmd_update_build,
        "report-result": cmd_report_result,
        "report-bulk": cmd_report_bulk,
        "get-report": cmd_get_report,
        "sync-report": cmd_sync_report,
        "audit-cicd": cmd_audit_cicd,
    }[args.cmd](args)


if __name__ == "__main__":
    main()
