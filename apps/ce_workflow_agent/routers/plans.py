"""Test plan/build TestLink (/plans)."""
from fastapi import APIRouter
import json
import re
import asyncio
from fastapi import Request, Depends, Form
from fastapi.responses import RedirectResponse
from services import service as svc
from services import service_jira as jsvc
from web_core import (
    STATUS_LABEL,
    flash,
    render,
    require_login,
)
router = APIRouter()


PLANS_PAGE_SIZE = 10

@router.get("/plans")
async def plans_list(request: Request, project_id: str, project_name: str = "", q: str = "[OPF][UO]",
                      page: int = 1, user: str = Depends(require_login)):
    page = max(page, 1)
    plans = []
    try:
        plans = svc.list_plans(project_id=project_id)
        if isinstance(plans, dict):
            plans = list(plans.values()) if all(isinstance(v, dict) for v in plans.values()) else [plans]
        plans = [p for p in plans if p.get("active") == "1"]
        if q:
            ql = q.lower()
            plans = [p for p in plans if ql in (p.get("name") or "").lower()]
        plans = sorted(plans, key=lambda p: int(p.get("id", 0) or 0), reverse=True)
    except Exception as e:
        flash(request, f"Lỗi tải plan: {e}", "error")
    total = len(plans)
    total_pages = max((total + PLANS_PAGE_SIZE - 1) // PLANS_PAGE_SIZE, 1)
    page = min(page, total_pages)
    start = (page - 1) * PLANS_PAGE_SIZE
    page_plans = plans[start:start + PLANS_PAGE_SIZE]
    return render(request, "plans_list.html", plans=page_plans, project_id=project_id,
                  project_name=project_name, q=q, page=page, total_pages=total_pages, total=total)

def _lookup_project_id(project_name):
    try:
        return svc.get_project_id(project_name) if project_name else ""
    except svc.TestLinkError:
        return ""

@router.get("/plans/new")
async def plan_new_form(request: Request, project_name: str = "", user: str = Depends(require_login)):
    return render(request, "plan_new.html", project_name=project_name,
                  project_id=_lookup_project_id(project_name))

AUTO_ADD_SUITE_NAME = "63 ES Product - Customer Experience"

@router.post("/plans/new")
async def plan_new_submit(request: Request, project_name: str = Form(...), name: str = Form(...),
                           notes: str = Form(""), user: str = Depends(require_login)):
    try:
        result = svc.create_plan(project_name, name, notes)
        flash(request, f"Đã tạo Test Plan: {name}")

        if "[OPF][UO]" in name:
            plan = result[0] if isinstance(result, list) and result else result
            new_plan_id = plan.get("id") if isinstance(plan, dict) else None
            if new_plan_id:
                try:
                    project_id = svc.get_project_id(project_name)
                    suite_id = svc.find_suite_id_by_name(project_id, AUTO_ADD_SUITE_NAME)
                    if suite_id:
                        added = svc.add_cases_by_suite(new_plan_id, project_id, suite_id)
                        flash(request, f"Đã tự động thêm {len(added)} test case từ suite "
                                        f"\"{AUTO_ADD_SUITE_NAME}\" vào plan [OPF][UO]")
                    else:
                        flash(request, f"Không tìm thấy suite \"{AUTO_ADD_SUITE_NAME}\" để auto-add", "error")
                except Exception as e:
                    flash(request, f"Lỗi auto-add test case cho plan [OPF][UO]: {e}", "error")
    except Exception as e:
        flash(request, f"Lỗi tạo plan: {e}", "error")
    return RedirectResponse(url=f"/plans/new?project_name={project_name}", status_code=302)

def _all_cases(plan_id):
    """Danh sách test case trong plan, mỗi case chỉ xuất hiện 1 lần.

    getTestCasesForTestPlan có thể trả nhiều dòng cho cùng 1 case (mỗi dòng ứng
    với 1 lần chạy trên 1 build/platform khác nhau) — dedupe theo external_id
    để tránh lặp option trong dropdown.
    """
    cases = svc.flatten_cases(svc.list_cases(plan_id))
    seen = set()
    unique = []
    for c in cases:
        eid = c.get("external_id")
        if eid in seen:
            continue
        seen.add(eid)
        unique.append(c)
    return unique

def _active_cases(plan_id):
    return [c for c in _all_cases(plan_id) if c.get("status") != "n"]

_JIRA_KEY_RE = re.compile(r"^[A-Z][A-Z0-9]*-\d+$")

async def _attach_cicd_links(tickets):
    """Gắn link 'is deployed by' mới nhất (nếu có) từ Jira vào mỗi ticket trong audit.

    Chạy song song cho nhiều ticket; bỏ qua (cicd_link = None) nếu ticket không phải
    key Jira hợp lệ hoặc tra Jira lỗi — không để 1 ticket lỗi làm hỏng cả tab audit.
    """
    async def _lookup(t):
        t["cicd_link"] = None
        if not _JIRA_KEY_RE.match(t["ticket"] or ""):
            return
        try:
            t["cicd_link"] = await asyncio.to_thread(jsvc.get_latest_cicd_link, t["ticket"])
        except jsvc.JiraError:
            pass

    await asyncio.gather(*(_lookup(t) for t in tickets))

@router.get("/plans/{plan_id}")
async def plan_detail(request: Request, plan_id: str, project_id: str = "", tab: str = "builds",
                       build_id: str = "", user: str = Depends(require_login)):
    ctx = {"plan_id": plan_id, "plan_name": "", "project_id": project_id, "tab": tab,
           "build_id": build_id, "builds": [],
           "all_suites": [], "cases": [], "report": None, "sync": None, "audit": None}
    try:
        plan = svc.get_plan(plan_id, project_id=project_id)
        if isinstance(plan, dict):
            ctx["plan_name"] = plan.get("name", "")
        if tab == "builds":
            ctx["builds"] = svc.list_builds(plan_id) or []
        elif tab == "cases":
            ctx["all_suites"] = svc.project_suites_tree(project_id)
            ctx["cases"] = _active_cases(plan_id)
        elif tab == "report":
            ctx["builds"] = svc.list_builds(plan_id) or []
            ctx["report"] = svc.get_report(plan_id)
            if build_id:
                ctx["sync"] = svc.sync_report(plan_id, build_id)
            else:
                ctx["sync"] = svc.sync_report(plan_id)
        elif tab == "result":
            ctx["builds"] = svc.list_builds(plan_id) or []
            cases = _all_cases(plan_id)
            cases.sort(key=lambda c: c.get("external_id") or "")
            ctx["cases"] = cases
        elif tab == "audit":
            audit = svc.audit_cicd(plan_id)
            await _attach_cicd_links(audit.get("tickets") or [])
            ctx["audit"] = audit
    except Exception as e:
        flash(request, f"Lỗi tải dữ liệu: {e}", "error")
    return render(request, "plan_detail.html", **ctx)

def _back(plan_id, project_id, tab, **extra):
    q = f"?project_id={project_id}&tab={tab}"
    for k, v in extra.items():
        if v:
            q += f"&{k}={v}"
    return RedirectResponse(url=f"/plans/{plan_id}{q}", status_code=302)

@router.post("/plans/{plan_id}/builds")
async def create_build(request: Request, plan_id: str, project_id: str = Form(""),
                        name: str = Form(...), notes: str = Form(""),
                        user: str = Depends(require_login)):
    try:
        svc.create_build(plan_id, name, notes)
        flash(request, f"Đã tạo build: {name}")
    except Exception as e:
        flash(request, f"Lỗi tạo build: {e}", "error")
    return _back(plan_id, project_id, "builds")

@router.post("/plans/{plan_id}/builds/triplet")
async def create_build_triplet(request: Request, plan_id: str, project_id: str = Form(""),
                                task_id: str = Form(...), notes: str = Form(""),
                                user: str = Depends(require_login)):
    try:
        results = svc.create_build_triplet(plan_id, task_id, notes)
        names = ", ".join(r["name"] for r in results)
        flash(request, f"Đã tạo 3 build cho {task_id}: {names}")
    except Exception as e:
        flash(request, f"Lỗi tạo build triplet: {e}", "error")
    return _back(plan_id, project_id, "builds")

@router.post("/plans/{plan_id}/cases/create")
async def create_case(request: Request, plan_id: str, project_id: str = Form(...),
                       suite_id: str = Form(...), name: str = Form(...),
                       summary: str = Form(""), preconditions: str = Form(""),
                       step_action: list[str] = Form([]), step_expected: list[str] = Form([]),
                       user: str = Depends(require_login)):
    try:
        steps = [
            {"step_number": i + 1, "actions": action, "expected_results": expected, "execution_type": 1}
            for i, (action, expected) in enumerate(zip(step_action, step_expected))
            if action.strip() or expected.strip()
        ]
        svc.create_case_and_add_to_plan(plan_id, suite_id, project_id, name, summary, steps, preconditions)
        flash(request, f"Đã tạo test case: {name} và thêm vào plan hiện tại")
    except Exception as e:
        flash(request, f"Lỗi tạo test case: {e}", "error")
    return _back(plan_id, project_id, "cases")

@router.post("/plans/{plan_id}/report-result")
async def report_result(request: Request, plan_id: str, project_id: str = Form(""),
                         build_id: str = Form(...), external_id: str = Form(""),
                         status: str = Form(...), notes: str = Form(""),
                         user: str = Depends(require_login)):
    try:
        svc.report_result(plan_id, build_id, status, external_id=external_id or None, notes=notes)
        flash(request, f"Đã report {external_id} → {STATUS_LABEL.get(status, status)}")
    except Exception as e:
        flash(request, f"Lỗi report kết quả: {e}", "error")
    return _back(plan_id, project_id, "result", build_id=build_id)

@router.post("/plans/{plan_id}/report-bulk")
async def report_bulk(request: Request, plan_id: str, project_id: str = Form(""),
                       items_json: str = Form(...), user: str = Depends(require_login)):
    try:
        items = json.loads(items_json)
        results = svc.report_bulk(items)
        ok_count = sum(1 for r in results if r["ok"])
        fail_count = len(results) - ok_count
        if fail_count:
            flash(request, f"Đã report {ok_count}/{len(results)} test case, {fail_count} lỗi", "error")
        else:
            flash(request, f"Đã report {ok_count} test case")
    except Exception as e:
        flash(request, f"Lỗi report bulk: {e}", "error")
    return _back(plan_id, project_id, "result")
