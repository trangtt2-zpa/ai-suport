"""Lớp service tái sử dụng testlink_api.py cho web app.

Không dùng lại testlink_api.guard()/ok()/err() vì các hàm đó print ra
stdout/stderr và sys.exit(1) — không phù hợp trong 1 process server.
Thay vào đó mọi lỗi TestLink được raise thành TestLinkError để app.py
bắt và hiển thị flash message cho user.
"""

import sys
import json
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "packages" / "ce_clients"))
import testlink_api as tla  # noqa: E402  (load_env() chạy khi import)

DEV_KEY = tla.DEV_KEY
TESTLINK_URL = tla.TESTLINK_URL


class TestLinkError(Exception):
    pass


def _c():
    return tla.client()


def _guard(result):
    if isinstance(result, list) and result and isinstance(result[0], dict):
        code = result[0].get("code")
        if code and str(code) != "0":
            raise TestLinkError(f"[{code}] {result[0].get('message', 'unknown error')}")
    return result


def _as_list(result):
    """Chuẩn hóa kết quả trả về của các API TestLink (suite/plan/case) về list[dict].

    Tùy số lượng phần tử, TestLink trả về: '' (rỗng), dict phẳng của chính
    1 phần tử (đúng 1 phần tử), hoặc dict keyed theo id (nhiều phần tử).
    """
    if isinstance(result, dict):
        if result and all(isinstance(v, dict) for v in result.values()):
            return list(result.values())
        if "id" in result:
            return [result]
        return []
    if isinstance(result, list):
        return [r for r in result if isinstance(r, dict)]
    return []


# ── Tra cứu ───────────────────────────────────────────────────────────────

def list_projects():
    return _guard(_c().tl.getProjects(DEV_KEY))


def get_project_id(project_name):
    proj = _guard(_c().tl.getTestProjectByName({**DEV_KEY, "testprojectname": project_name}))
    if isinstance(proj, dict):
        return proj.get("id")
    if isinstance(proj, list) and proj:
        return proj[0].get("id")
    raise TestLinkError(f"Không tìm thấy project: {project_name}")


# Project TestLink có ~9,000 suite tổng cộng (nhiều squad không liên quan CE),
# nhánh "Zalopay 2025" riêng đã có ~1,500 suite — không có API trả cây suite
# đầy đủ trong 1 lần gọi nên duyệt cả 2 phạm vi trên đều quá chậm cho request
# web. Team hiện chỉ tập trung cho plan [OPF][UO]..., toàn bộ suite liên quan
# nằm trong nhánh con "63 ES Product - Customer Experience" (trong "Zalopay
# 2025") — chỉ duyệt đệ quy từ đây.
CE_ROOT_SUITE_PATH = ("Zalopay 2025", "63 ES Product - Customer Experience")

_SUITE_SUBTREE_CACHE = {}  # (project_id, root_path) -> (timestamp, flat_list_suites)
_SUITE_SUBTREE_TTL = 6 * 3600  # 6 giờ — cây suite gần như không đổi trong ngày


def _find_suite_by_path(project_id, names):
    """Đi xuống theo đường dẫn tên suite, mỗi cấp chỉ fetch con của node đã
    khớp — không quét toàn cây, số API call = độ dài path."""
    c = _c()
    top = _guard(c.tl.getFirstLevelTestSuitesForTestProject({**DEV_KEY, "testprojectid": project_id}))
    candidates = _as_list(top)
    node = None
    for name in names:
        node = next((s for s in candidates if (s.get("name") or "").strip() == name), None)
        if node is None:
            return None
        children = _guard(c.tl.getTestSuitesForTestSuite({**DEV_KEY, "testsuiteid": node.get("id")}))
        candidates = _as_list(children)
    return node


def _fetch_suite_subtree(root_suite):
    """Duyệt đệ quy 1 nhánh suite (kể cả chính root) — mỗi node 1 API call
    vì TestLink không có method trả cây suite đầy đủ trong 1 lần gọi."""
    c = _c()
    flat = []

    def walk(suite):
        flat.append(suite)
        children = _guard(c.tl.getTestSuitesForTestSuite({**DEV_KEY, "testsuiteid": suite.get("id")}))
        for ch in _as_list(children):
            walk(ch)

    walk(root_suite)
    return flat


def ce_suites_flat(project_id, force_refresh=False):
    """Toàn bộ suite trong nhánh CE_ROOT_SUITE_PATH, có cache trong bộ nhớ process."""
    cache_key = (project_id, CE_ROOT_SUITE_PATH)
    now = time.time()
    cached = _SUITE_SUBTREE_CACHE.get(cache_key)
    if not force_refresh and cached and now - cached[0] < _SUITE_SUBTREE_TTL:
        return cached[1]

    root = _find_suite_by_path(project_id, CE_ROOT_SUITE_PATH)
    flat = _fetch_suite_subtree(root) if root else []
    _SUITE_SUBTREE_CACHE[cache_key] = (now, flat)
    return flat


def project_suites_tree(project_id):
    """Suite trong nhánh CE (xem CE_ROOT_SUITE_NAME), sắp theo cây (DFS) kèm
    depth — dùng cho dropdown chọn suite khi thêm/tạo test case (không giới
    hạn ở suite đã có case trong plan hiện tại)."""
    return suites_tree(ce_suites_flat(project_id))


def find_suite_id_by_name(project_id, name):
    """Tìm ID suite theo tên trong nhánh CE."""
    for s in ce_suites_flat(project_id):
        if (s.get("name") or "").strip() == name:
            return s.get("id")
    return None


def list_plans(project=None, project_id=None):
    c = _c()
    if not project_id:
        if not project:
            raise TestLinkError("Thiếu project_id hoặc tên project để tra cứu test plan.")
        proj = _guard(c.tl.getTestProjectByName({**DEV_KEY, "testprojectname": project}))
        if isinstance(proj, dict):
            project_id = proj.get("id")
        elif isinstance(proj, list) and proj:
            project_id = proj[0].get("id")
        else:
            raise TestLinkError(f"Không tìm thấy project: {project}")
    return _guard(c.tl.getProjectTestPlans({**DEV_KEY, "testprojectid": project_id}))


def get_plan(plan_id, project_id=None):
    if not project_id:
        return None
    plans = _as_list(list_plans(project_id=project_id))
    for p in plans:
        if str(p.get("id")) == str(plan_id):
            return p
    return None


def list_builds(plan_id):
    return _guard(_c().tl.getBuildsForTestPlan({**DEV_KEY, "testplanid": plan_id}))


def list_suites(plan_id):
    return _guard(_c().tl.getTestSuitesForTestPlan({**DEV_KEY, "testplanid": plan_id}))


def suites_tree(suites):
    """Sắp xếp danh sách suite (flat, có parent_id) theo thứ tự cây (DFS),
    kèm 'depth' để hiển thị thụt lề lồng nhau trong <select>.

    Suite có parent_id không nằm trong tập hợp (suite cha ngoài phạm vi plan)
    được coi là gốc (depth 0).
    """
    suites = suites or []
    by_parent = {}
    ids = {s.get("id") for s in suites}
    for s in suites:
        parent = s.get("parent_id")
        if parent not in ids:
            parent = None
        by_parent.setdefault(parent, []).append(s)
    for children in by_parent.values():
        children.sort(key=lambda s: (s.get("name") or "").lower())

    rows = []

    def walk(parent, depth):
        for s in by_parent.get(parent, []):
            rows.append({**s, "depth": depth})
            walk(s.get("id"), depth + 1)

    walk(None, 0)
    return rows


def list_case_ids_for_suite(suite_id):
    """ID các test case thuộc 1 suite (kể cả suite con), dùng để lọc phía client.

    Server TestLink này bỏ qua testsuiteid/buildid khi gọi getTestCasesForTestPlan
    (luôn trả về toàn bộ case của plan) nên phải tự đối chiếu ở đây.
    """
    result = _guard(_c().tl.getTestCasesForTestSuite(
        {**DEV_KEY, "testsuiteid": suite_id, "deep": True, "details": "simple"}))
    return {str(tc.get("id")) for tc in _as_list(result)}


def list_cases(plan_id, suite_id=None, build_id=None):
    params = {**DEV_KEY, "testplanid": plan_id}
    if suite_id:
        params["testsuiteid"] = suite_id
    if build_id:
        params["buildid"] = build_id
    return _guard(_c().tl.getTestCasesForTestPlan(params))


def get_case(case_id=None, external_id=None):
    params = {**DEV_KEY}
    if external_id:
        params["testcaseexternalid"] = external_id
    else:
        params["testcaseid"] = case_id
    return _guard(_c().tl.getTestCase(params))


# ── Tạo / Cập nhật Test Case ─────────────────────────────────────────────

def create_case(suite_id, project_id, name, summary="", steps=None,
                 preconditions="", importance=2, execution_type=1, author=None):
    author = author or tla.TESTLINK_DEFAULT_AUTHOR
    if not author:
        raise TestLinkError(
            "Thiếu author login TestLink hợp lệ — cấu hình TESTLINK_DEFAULT_AUTHOR trong .env "
            "(login TestLink thật, KHÔNG dùng placeholder \"api\")."
        )
    return _guard(_c().tl.createTestCase({
        **DEV_KEY,
        "testsuiteid": suite_id,
        "testprojectid": project_id,
        "testcasename": name,
        "authorlogin": author,
        "summary": summary or "",
        "steps": steps or [],
        "preconditions": preconditions or "",
        "importance": int(importance or 2),
        "executiontype": int(execution_type or 1),
        "order": 0,
        "checkduplicatedname": 1,
        "actiononduplicatedname": "block",
    }))


def update_case(case_id, name=None, summary=None, steps=None, preconditions=None):
    params = {**DEV_KEY, "testcaseid": case_id}
    if name:
        params["testcasename"] = name
    if summary:
        params["summary"] = summary
    if steps:
        params["steps"] = steps
    if preconditions:
        params["preconditions"] = preconditions
    return _guard(_c().tl.updateTestCase(params))


# ── Test Plan ────────────────────────────────────────────────────────────

def create_plan(project, name, notes=""):
    return _guard(_c().tl.createTestPlan({
        **DEV_KEY,
        "testprojectname": project,
        "testplanname": name,
        "notes": notes or "",
        "active": 1,
        "public": 1,
    }))


# ── Build ────────────────────────────────────────────────────────────────

def create_build(plan_id, name, notes=""):
    return _guard(_c().tl.createBuild({
        **DEV_KEY,
        "testplanid": plan_id,
        "buildname": name,
        "buildnotes": notes or "",
        "active": 1,
        "open": 1,
    }))


def create_build_triplet(plan_id, task_id, notes=""):
    """Tạo 3 build QC/STG/PRD cho 1 task Jira — theo quy ước của skill testlink-ce."""
    labels = ["QC F", "STG R", "PRD F"]
    results = []
    for label in labels:
        name = f"{task_id} {label}"
        r = create_build(plan_id, name, notes)
        results.append({"name": name, "result": r})
    return results


def add_case_to_plan(plan_id, project_id, case_id, version=1):
    """Thêm 1 test case (theo id nội bộ) vào plan, dùng version chỉ định."""
    return _guard(_c().tl.addTestCaseToTestPlan({
        **DEV_KEY,
        "testprojectid": project_id,
        "testplanid": plan_id,
        "testcaseid": case_id,
        "version": version,
    }))


def create_case_and_add_to_plan(plan_id, suite_id, project_id, name, summary="", steps=None,
                                 preconditions="", importance=2, execution_type=1, author=None):
    """Tạo test case mới rồi thêm ngay vào plan hiện tại (version 1, vừa tạo)."""
    result = create_case(suite_id, project_id, name, summary, steps, preconditions,
                          importance, execution_type, author)
    created = _as_list(result)
    case_id = created[0].get("id") if created else None
    if case_id:
        add_case_to_plan(plan_id, project_id, case_id, version=1)
    return result


def add_cases_by_suite(plan_id, project_id, suite_id, version=None):
    """Thêm toàn bộ test case thuộc 1 suite (kể cả suite con) vào plan."""
    c = _c()
    suite_cases = _guard(c.tl.getTestCasesForTestSuite(
        {**DEV_KEY, "testsuiteid": suite_id, "deep": True, "details": "simple"}))
    results = []
    for tc in _as_list(suite_cases):
        tc_id = tc.get("id")
        eid = tc.get("external_id")
        if version:
            v = int(version)
        else:
            detail = c.tl.getTestCase({**DEV_KEY, "testcaseid": tc_id})
            if isinstance(detail, list):
                detail = detail[0] if detail else {}
            v = int(detail.get("version", 1)) if isinstance(detail, dict) else 1
        r = c.tl.addTestCaseToTestPlan({
            **DEV_KEY,
            "testprojectid": project_id,
            "testplanid": plan_id,
            "testcaseid": tc_id,
            "version": v,
        })
        results.append({"external_id": eid, "testcase_id": tc_id, "result": r})
    return results


# ── Báo cáo kết quả ──────────────────────────────────────────────────────

def report_result(plan_id, build_id, status, case_id=None, external_id=None, notes=""):
    params = {
        **DEV_KEY,
        "testplanid": plan_id,
        "buildid": build_id,
        "status": status,
        "notes": notes or "",
        "overwrite": 1,
    }
    if external_id:
        params["testcaseexternalid"] = external_id
    else:
        params["testcaseid"] = case_id
    return _guard(_c().tl.reportTCResult(params))


def report_bulk(items):
    c = _c()
    results = []
    for item in items:
        params = {
            **DEV_KEY,
            "testplanid": item["plan_id"],
            "buildid": item["build_id"],
            "status": item["status"],
            "notes": item.get("notes", ""),
            "overwrite": 1,
        }
        if item.get("external_id"):
            params["testcaseexternalid"] = item["external_id"]
        else:
            params["testcaseid"] = item.get("case_id")
        try:
            r = _guard(c.tl.reportTCResult(params))
            results.append({"input": item, "result": r, "ok": True})
        except TestLinkError as e:
            results.append({"input": item, "result": None, "ok": False, "error": str(e)})
    return results


# ── Report & Summary ─────────────────────────────────────────────────────

def get_report(plan_id):
    return _guard(_c().tl.getTotalsForTestPlan({**DEV_KEY, "testplanid": plan_id}))


def sync_report(plan_id, build_id=None):
    c = _c()
    params = {**DEV_KEY, "testplanid": plan_id}
    if build_id:
        params["buildid"] = build_id

    cases = _guard(c.tl.getTestCasesForTestPlan(params))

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
    return {
        "plan_id": plan_id,
        "build_id": build_id,
        "summary": summary,
        "pass_rate": pass_rate,
        "details": details,
    }


def flatten_cases(cases):
    """Chuyển kết quả getTestCasesForTestPlan thành list phẳng để hiển thị.

    Tùy plan có dùng platform hay không, TestLink trả về value theo tc_id là
    dict lồng (keyed theo platform_id) hoặc list các bản ghi (không platform).
    """
    rows = []
    if isinstance(cases, dict):
        for tc_id, entry in cases.items():
            if isinstance(entry, dict):
                tc_list = list(entry.values())
            elif isinstance(entry, list):
                tc_list = entry
            else:
                tc_list = []
            for tc in tc_list:
                if not isinstance(tc, dict):
                    continue
                rows.append({
                    "id": tc_id,
                    "external_id": tc.get("external_id", ""),
                    "name": tc.get("tcase_name") or tc.get("name", ""),
                    "suite": tc.get("tsuite_name", ""),
                    "status": tc.get("exec_status", "n"),
                    "build_id": tc.get("exec_on_build", ""),
                })
    return rows


# ── CI/CD Audit ──────────────────────────────────────────────────────────

# Hậu tố quy ước đặt tên build của create_build_triplet() — "{task_id} <hậu tố>".
_BUILD_ENV_LABELS = ("QC F", "STG R", "PRD F")

_EXEC_STATUS_RANK = {"n": 0, "p": 1, "f": 2, "b": 3}


def _ticket_key_from_build_name(name):
    """Bóc Jira ticket key khỏi tên build kiểu '{ticket} QC F' / '{ticket} STG R' / '{ticket} PRD F'."""
    name = (name or "").strip()
    for label in _BUILD_ENV_LABELS:
        suffix = f" {label}"
        if name.endswith(suffix):
            return name[: -len(suffix)].strip()
    return name


def audit_cicd(plan_id):
    """Coverage theo build, và gộp theo Jira ticket (không phân biệt môi trường QC/STG/PRD).

    getTestCasesForTestPlan bỏ qua param buildid (server quirk — xem CLAUDE.md), luôn trả về
    toàn bộ case của plan bất kể build nào được truyền vào. Nên phải gọi 1 lần duy nhất rồi tự
    lọc theo field exec_on_build (build_id sau khi flatten_cases) để tách đúng số liệu từng build.
    """
    c = _c()
    builds = _as_list(_guard(c.tl.getBuildsForTestPlan({**DEV_KEY, "testplanid": plan_id})))
    rows = flatten_cases(_guard(c.tl.getTestCasesForTestPlan({**DEV_KEY, "testplanid": plan_id})))
    total_case_count = len({r["id"] for r in rows})

    by_build = {}
    for row in rows:
        by_build.setdefault(str(row.get("build_id") or ""), []).append(row)

    def _tally(statuses):
        statuses = list(statuses)
        failed = sum(1 for s in statuses if s == "f")
        blocked = sum(1 for s in statuses if s == "b")
        passed = sum(1 for s in statuses if s == "p")
        executed = failed + blocked + passed
        return {
            "total": total_case_count,
            "executed": executed,
            "passed": passed,
            "failed": failed,
            "blocked": blocked,
            "not_run": total_case_count - executed,
            "coverage_pct": round(executed / total_case_count * 100, 1) if total_case_count else 0,
        }

    audit = []
    for build in builds:
        bid = str(build.get("id"))
        audit.append({
            "build_id": bid,
            "build_name": build.get("name", ""),
            "active": build.get("active", "0") == "1",
            "release_date": build.get("release_date", ""),
            **_tally(r.get("status") for r in by_build.get(bid, [])),
        })

    ticket_builds = {}
    for b in audit:
        ticket = _ticket_key_from_build_name(b["build_name"])
        ticket_builds.setdefault(ticket, []).append(b)

    tickets = []
    for ticket, builds_for_ticket in ticket_builds.items():
        best_status = {}
        for b in builds_for_ticket:
            for row in by_build.get(b["build_id"], []):
                case_id = row["id"]
                s = row.get("status", "n")
                if _EXEC_STATUS_RANK.get(s, 0) > _EXEC_STATUS_RANK.get(best_status.get(case_id), 0):
                    best_status[case_id] = s
        tickets.append({
            "ticket": ticket,
            "build_names": [b["build_name"] for b in builds_for_ticket],
            **_tally(best_status.values()),
        })

    return {"plan_id": plan_id, "builds": audit, "tickets": tickets}
