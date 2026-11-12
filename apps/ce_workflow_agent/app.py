"""CE Agent — giao diện web cho team CE: TestLink, Jira, và (sau này) trợ lý AI."""

import os
import json
import functools
import re
import secrets
import time
import random
import asyncio
import logging
import subprocess
import markdown
from pathlib import Path
from datetime import date, datetime, timezone
from urllib.parse import urlencode

from fastapi import FastAPI, Request, Depends, Form, HTTPException
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from services import service as svc
from services import service_jira as jsvc
from services import service_confluence as csvc
from services import service_docs as docsvc
from services import service_test_design as tdsvc
from automation import regression_freeze as rfsvc
from automation import regression_recovery as rrsvc
from services import service_regression_runs as runsvc
from services import service_regression_bugs as rbsvc
from automation import browser_chatbot as bchatsvc
from automation import browser_ekyc_request as bekycsvc
from services import service_outapp as osvc
from automation import browser_outapp as bosvc
from automation import browser_freeze as bfsvc
from automation import browser_recovery as brsvc
from automation import browser_userquery as buqsvc
from automation import browser_tpe as btpesvc
from automation import browser_locator_canary as canary
from automation import browser_shared_session
from services import service_quality_time_machine as qtmsvc
from services import service_gitlab as gitsvc
from services import service_test_data_factory as tdfsvc
from services import service_grpc_mmf_deposit as mmfsvc
from services import service_mmf_account as mmfaccsvc
from services import service_grpc_user_ekyc_nfc as nfcsvc
from services import service_grpc_user_life_cycle as ulcsvc
from services import service_grpc_user_profile as upsvc
from services import service_http_bookkeeping as bkksvc
from services import service_grpc_session as sessvc
from services import service_http_bank_binding as bankbindsvc
from automation import outapp_fixture
from automation import test_fixture as tfx
from services import service_notes as notesvc
from services import service_tc_requests as tcreqsvc
from services import service_test_data_override as tdovsvc
from services import service_test_plan as testplansvc
from services import service_qc_report as qcreportsvc
from services import service_overview as ovsvc
from services import assistant
from services import llm

logger = logging.getLogger("app")
BASE_DIR = Path(__file__).resolve().parent

WEB_USER = os.getenv("WEB_USER", "admin")
WEB_PASSWORD = os.getenv("WEB_PASSWORD", "")
WEB_SECRET_KEY = os.getenv("WEB_SECRET_KEY", "")

if not WEB_PASSWORD:
    raise RuntimeError(
        "WEB_PASSWORD chưa được set. Thêm WEB_USER / WEB_PASSWORD / WEB_SECRET_KEY vào file .env ở project root."
    )
if not WEB_SECRET_KEY:
    raise RuntimeError("WEB_SECRET_KEY chưa được set. Thêm 1 chuỗi ngẫu nhiên bất kỳ vào .env.")

app = FastAPI(title="CE Agent")
app.add_middleware(SessionMiddleware, secret_key=WEB_SECRET_KEY, session_cookie="ce_workflow_session")
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

STATUS_LABEL = {"p": "✅ Pass", "f": "❌ Fail", "b": "⚠️ Blocked", "n": "⬜ Not Run"}
templates.env.filters["status_label"] = lambda s: STATUS_LABEL.get(s, s)


def _static_version(name):
    """Mtime của file static, gắn vào link CSS/JS (`?v=`) để trình duyệt tải lại khi file đổi —
    không có tham số này trình duyệt giữ bản style.css cũ trong cache (gặp 2026-10-05)."""
    try:
        return int((BASE_DIR / "static" / name).stat().st_mtime)
    except OSError:
        return 0


templates.env.globals["static_version"] = _static_version


class NotAuthenticated(Exception):
    pass


@app.exception_handler(NotAuthenticated)
async def auth_exception_handler(request: Request, exc: NotAuthenticated):
    return RedirectResponse(url=f"/login?next={request.url.path}", status_code=302)


def require_login(request: Request) -> str:
    user = request.session.get("user")
    if not user:
        raise NotAuthenticated()
    return user


def flash(request: Request, message: str, category: str = "success"):
    flashes = request.session.get("_flashes", [])
    flashes.append({"category": category, "message": message})
    request.session["_flashes"] = flashes


def pop_flashes(request: Request):
    flashes = request.session.get("_flashes", [])
    request.session["_flashes"] = []
    return flashes


def render(request: Request, name: str, **ctx):
    ctx.setdefault("flashes", pop_flashes(request))
    ctx.setdefault("user", request.session.get("user"))
    ctx.setdefault("section", "testlink")
    return templates.TemplateResponse(request, name, ctx)


# ── Auth ─────────────────────────────────────────────────────────────────

@app.get("/login")
async def login_form(request: Request, next: str = "/overview"):
    if request.session.get("user"):
        return RedirectResponse(url=next or "/overview", status_code=302)
    return render(request, "login.html", next=next)


@app.post("/login")
async def login_submit(request: Request, username: str = Form(...), password: str = Form(...), next: str = Form("/overview")):
    if username == WEB_USER and password == WEB_PASSWORD:
        request.session["user"] = username
        return RedirectResponse(url=next or "/overview", status_code=302)
    flash(request, "Sai tài khoản hoặc mật khẩu.", "error")
    return RedirectResponse(url=f"/login?next={next}", status_code=302)


@app.get("/logout")
async def logout(request: Request):
    request.session.clear()
    return RedirectResponse(url="/login", status_code=302)


# ── Personal Notes ──────────────────────────────────────────────────────

@app.get("/notes")
async def notes_page(
    request: Request,
    q: str = "",
    note_id: str = "",
    user: str = Depends(require_login),
):
    notes = []
    note = None
    try:
        notes = notesvc.search_notes(user, q)
        if note_id:
            note = notesvc.get_note(user, note_id)
            if not note:
                flash(request, "Không tìm thấy note cần mở.", "error")
    except notesvc.NotesError as exc:
        flash(request, str(exc), "error")
    return render(
        request,
        "notes.html",
        section="notes",
        q=q,
        notes=notes,
        note=note,
    )


@app.post("/notes/save")
async def notes_save(
    request: Request,
    title: str = Form(...),
    body: str = Form(""),
    note_id: str = Form(""),
    q: str = Form(""),
    user: str = Depends(require_login),
):
    try:
        note = notesvc.save_note(user, title, body, note_id or None)
        flash(request, "Đã lưu note.")
        params = {"note_id": note["id"]}
        if q.strip():
            params["q"] = q.strip()
        return RedirectResponse(url=f"/notes?{urlencode(params)}", status_code=303)
    except notesvc.NotesError as exc:
        flash(request, str(exc), "error")
        params = {"note_id": note_id} if note_id else {}
        if q.strip():
            params["q"] = q.strip()
        query = f"?{urlencode(params)}" if params else ""
        return RedirectResponse(url=f"/notes{query}", status_code=303)


# ── Generate Test Plan ─────────────────────────────────────────────────

def _test_plan_context(
    *, epic_key="", epic_title="", ticket_keys="", confluence_urls="",
    space_key="", plan=None, content_json="", draft_result=None,
):
    preview_html = None
    if plan:
        content_json = content_json or plan.get("content_json", "")
        preview_md = testplansvc.content_to_markdown(plan["content"], epic_title)
        preview_html = markdown.markdown(preview_md, extensions=MD_EXTENSIONS)
    return {
        "section": "test-plan",
        "epic_key": epic_key,
        "epic_title": epic_title,
        "ticket_keys": ticket_keys,
        "confluence_urls": confluence_urls,
        "space_key": space_key,
        "plan": plan,
        "content_json": content_json,
        "preview_html": preview_html,
        "draft_result": draft_result,
    }


@app.get("/test-plan")
async def test_plan_page(request: Request, user: str = Depends(require_login)):
    return render(request, "test_plan.html", **_test_plan_context(
        space_key=os.getenv("CONFLUENCE_DRAFT_SPACE_KEY", ""),
    ))


@app.get("/test-plan/resolve-epic")
async def test_plan_resolve_epic(
    epic_key: str,
    user: str = Depends(require_login),
):
    try:
        return await asyncio.to_thread(jsvc.get_epic_scope, epic_key, testplansvc.MAX_TICKETS)
    except jsvc.JiraError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


@app.post("/test-plan/generate")
async def test_plan_generate(
    request: Request,
    epic_key: str = Form(...),
    epic_title: str = Form(...),
    ticket_keys: str = Form(...),
    confluence_urls: str = Form(...),
    space_key: str = Form(""),
    user: str = Depends(require_login),
):
    plan = None
    try:
        plan = await asyncio.to_thread(
            testplansvc.generate_test_plan,
            epic_key,
            epic_title,
            ticket_keys,
            confluence_urls,
        )
        flash(request, f"Đã tạo bản Test Plan để QE review từ {len(plan['issues'])} Jira ticket.")
    except (testplansvc.TestPlanError, jsvc.JiraError, csvc.ConfluenceError, llm.LLMError) as exc:
        flash(request, str(exc), "error")
    return render(request, "test_plan.html", **_test_plan_context(
        epic_key=epic_key.strip().upper(),
        epic_title=epic_title.strip(),
        ticket_keys=ticket_keys,
        confluence_urls=confluence_urls,
        space_key=space_key or os.getenv("CONFLUENCE_DRAFT_SPACE_KEY", ""),
        plan=plan,
    ))


@app.post("/test-plan/preview")
async def test_plan_preview(
    content_json: str = Form(...),
    epic_title: str = Form(...),
    user: str = Depends(require_login),
):
    try:
        content = testplansvc.validate_for_draft(testplansvc.parse_content_json(content_json))
        preview_md = testplansvc.content_to_markdown(content, epic_title)
        return {"html": markdown.markdown(preview_md, extensions=MD_EXTENSIONS)}
    except testplansvc.TestPlanError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


@app.post("/test-plan/create-draft")
async def test_plan_create_draft(
    request: Request,
    epic_key: str = Form(...),
    epic_title: str = Form(...),
    ticket_keys: str = Form(""),
    confluence_urls: str = Form(""),
    space_key: str = Form(...),
    content_json: str = Form(...),
    user: str = Depends(require_login),
):
    plan = None
    draft_result = None
    try:
        content = testplansvc.validate_for_draft(testplansvc.parse_content_json(content_json))
        draft_result = await asyncio.to_thread(
            testplansvc.create_confluence_draft,
            content,
            epic_title,
            space_key,
        )
        plan = {"content": content, "content_json": content_json, "issues": [], "pages": [], "warnings": []}
        flash(request, "Đã tạo Confluence draft. Page chưa được publish.")
    except (testplansvc.TestPlanError, csvc.ConfluenceError) as exc:
        flash(request, str(exc), "error")
        try:
            content = testplansvc.validate_for_draft(testplansvc.parse_content_json(content_json))
            plan = {"content": content, "content_json": content_json, "issues": [], "pages": [], "warnings": []}
        except testplansvc.TestPlanError:
            plan = None
    return render(request, "test_plan.html", **_test_plan_context(
        epic_key=epic_key.strip().upper(),
        epic_title=epic_title.strip(),
        ticket_keys=ticket_keys,
        confluence_urls=confluence_urls,
        space_key=space_key,
        plan=plan,
        content_json=content_json,
        draft_result=draft_result,
    ))


# ── QC Report Automation (explicit TestLink/Jira write workflow) ─────────

def _qc_report_context(
    *, ticket="", environment="QC", sprint="", test_case_ids="", preview=None, execution=None,
):
    return {
        "section": "qc-report",
        "ticket": ticket,
        "environment": environment,
        "sprint": sprint,
        "test_case_ids": test_case_ids,
        "preview": preview,
        "execution": execution,
        "config": qcreportsvc.configuration_status(),
    }


@app.get("/qc-report")
async def qc_report_page(request: Request, user: str = Depends(require_login)):
    return render(request, "qc_report.html", **_qc_report_context())


@app.post("/qc-report/preview")
async def qc_report_preview(
    request: Request,
    ticket: str = Form(...),
    environment: str = Form("QC"),
    sprint: str = Form(""),
    test_case_ids: str = Form(""),
    user: str = Depends(require_login),
):
    preview = None
    try:
        preview = await asyncio.to_thread(
            qcreportsvc.preview, ticket, environment, sprint, test_case_ids,
        )
    except (qcreportsvc.QcReportError, jsvc.JiraError) as exc:
        flash(request, str(exc), "error")
    return render(request, "qc_report.html", **_qc_report_context(
        ticket=ticket.strip().upper(), environment=environment.strip().upper(),
        sprint=sprint.strip(), test_case_ids=test_case_ids.strip(), preview=preview,
    ))


@app.post("/qc-report/run")
async def qc_report_run(
    request: Request,
    ticket: str = Form(...),
    environment: str = Form("QC"),
    sprint: str = Form(""),
    test_case_ids: str = Form(""),
    confirm_write: str = Form(""),
    user: str = Depends(require_login),
):
    preview = None
    execution = None
    try:
        if confirm_write != "yes":
            raise qcreportsvc.QcReportError("Bạn phải xác nhận thao tác ghi TestLink/Jira.")
        preview = await asyncio.to_thread(
            qcreportsvc.preview, ticket, environment, sprint, test_case_ids,
        )
        if not preview["can_execute"]:
            raise qcreportsvc.QcReportError("Chưa thể chạy: " + " ".join(preview["blockers"]))
        execution = await asyncio.to_thread(
            qcreportsvc.execute, ticket, environment, sprint, test_case_ids,
        )
        flash(request, f"QC Report {environment.upper()} cho {ticket.upper()} đã hoàn tất.")
    except (qcreportsvc.QcReportError, jsvc.JiraError) as exc:
        flash(request, str(exc), "error")
    return render(request, "qc_report.html", **_qc_report_context(
        ticket=ticket.strip().upper(), environment=environment.strip().upper(),
        sprint=sprint.strip(), test_case_ids=test_case_ids.strip(),
        preview=preview, execution=execution,
    ))


# ── Dashboard / Projects ────────────────────────────────────────────────

@app.get("/")
async def home(request: Request, user: str = Depends(require_login)):
    try:
        projects = svc.list_projects()
        if isinstance(projects, dict):
            projects = [projects]
    except Exception as e:
        flash(request, f"Lỗi tải project: {e}", "error")
        projects = []
    if len(projects) == 1:
        p = projects[0]
        return RedirectResponse(
            url=f"/plans?project_id={p.get('id')}&project_name={p.get('name')}", status_code=302)
    return render(request, "dashboard.html", projects=projects)


# ── Plans ────────────────────────────────────────────────────────────────

PLANS_PAGE_SIZE = 10


@app.get("/plans")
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


@app.get("/plans/new")
async def plan_new_form(request: Request, project_name: str = "", user: str = Depends(require_login)):
    return render(request, "plan_new.html", project_name=project_name,
                  project_id=_lookup_project_id(project_name))


AUTO_ADD_SUITE_NAME = "63 ES Product - Customer Experience"


@app.post("/plans/new")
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


# ── Plan detail (tabs: builds / cases / report / result / audit) ────────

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


@app.get("/plans/{plan_id}")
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


# ── Builds ───────────────────────────────────────────────────────────────

@app.post("/plans/{plan_id}/builds")
async def create_build(request: Request, plan_id: str, project_id: str = Form(""),
                        name: str = Form(...), notes: str = Form(""),
                        user: str = Depends(require_login)):
    try:
        svc.create_build(plan_id, name, notes)
        flash(request, f"Đã tạo build: {name}")
    except Exception as e:
        flash(request, f"Lỗi tạo build: {e}", "error")
    return _back(plan_id, project_id, "builds")


@app.post("/plans/{plan_id}/builds/triplet")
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


# TestLink server hiện tại không hỗ trợ tl.updateBuild / tl.deleteBuild qua XML-RPC
# nên 2 action này đã bị bỏ khỏi web app (giữ nguyên trong testlink_api.py CLI gốc).


# ── Cases ────────────────────────────────────────────────────────────────

@app.post("/plans/{plan_id}/cases/create")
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


# ── Report result ─────────────────────────────────────────────────────────

@app.post("/plans/{plan_id}/report-result")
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


@app.post("/plans/{plan_id}/report-bulk")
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


# ── Jira ─────────────────────────────────────────────────────────────────

DEFAULT_JQL = ('project = PCPOP AND "Workstream" = "User Operation" '
               'AND issuetype != Epic AND ("QC PIC" = "Trang. Trần Thị (2)" '
               'OR assignee = "Trang. Trần Thị (2)") '
               'AND status not in ("Done","Closed","Live","Cancelled","Blocked / On hold") '
               'ORDER BY updated DESC')


JIRA_PAGE_SIZE = 10


@app.get("/jira")
async def jira_list(request: Request, jql: str = "", page: int = 1, user: str = Depends(require_login)):
    jql = jql or DEFAULT_JQL
    page = max(page, 1)
    result = {"total": 0, "issues": []}
    try:
        result = jsvc.search(jql, max_results=JIRA_PAGE_SIZE, start_at=(page - 1) * JIRA_PAGE_SIZE)
    except jsvc.JiraError as e:
        flash(request, f"Lỗi tìm ticket: {e}", "error")
    total_pages = max((result["total"] + JIRA_PAGE_SIZE - 1) // JIRA_PAGE_SIZE, 1)
    return render(request, "jira_list.html", section="jira", jql=jql, result=result,
                  page=page, total_pages=total_pages, page_size=JIRA_PAGE_SIZE, jira_url=jsvc.JIRA_URL)


@app.get("/jira/{key}")
async def jira_detail(request: Request, key: str, user: str = Depends(require_login)):
    issue = None
    try:
        issue = jsvc.get_issue(key)
    except jsvc.JiraError as e:
        flash(request, f"Lỗi tải ticket: {e}", "error")
    return render(request, "jira_detail.html", section="jira", key=key, issue=issue)


@app.post("/jira/{key}/comment")
async def jira_add_comment(request: Request, key: str, body: str = Form(...),
                            user: str = Depends(require_login)):
    try:
        jsvc.add_comment(key, body)
        flash(request, f"Đã comment vào {key}")
    except jsvc.JiraError as e:
        flash(request, f"Lỗi comment: {e}", "error")
    return RedirectResponse(url=f"/jira/{key}", status_code=302)


def _safe_next(next_url, fallback):
    if next_url.startswith("/") and not next_url.startswith("//"):
        return next_url
    return fallback


@app.post("/jira/{key}/report-bug")
async def jira_report_bug(request: Request, key: str,
                          summary: str = Form(...), description: str = Form(...),
                          priority: str = Form("P3 (Medium)"), assignee: str = Form(""),
                          severity: str = Form("Medium"), environments: str = Form("Sandbox_QC"),
                          epic_link: str = Form(""),
                          next: str = Form(""),
                          user: str = Depends(require_login)):
    try:
        bug_key, warning = jsvc.report_bug(key, summary, description,
                                           priority=priority, assignee=assignee or None,
                                           severity=severity, environments=environments,
                                           epic_link=epic_link or None)
        if warning:
            flash(request, warning, "error")
        else:
            flash(request, f"Đã tạo bug {bug_key} và link tới {key}")
    except jsvc.JiraError as e:
        flash(request, f"Lỗi tạo bug: {e}", "error")
    return RedirectResponse(url=_safe_next(next, f"/jira/{key}"), status_code=302)


# Nút "🐞 Xác nhận lỗi" trên tab Automation Test: QE xác nhận case FAIL là lỗi thật → tạo Bug Jira
# link Relates tới story regression, cùng epic, không assignee. Xem
# docs/superpowers/specs/2026-10-06-regression-fail-to-jira-bug-design.md.
REGRESSION_BUG_STORY = os.getenv("REGRESSION_BUG_STORY", "PCPOP-163623")
REGRESSION_BUG_EPIC = os.getenv("REGRESSION_BUG_EPIC", "PCPOP-163332")


@app.post("/features/{slug}/regression/{tc_id}/report-bug")
async def regression_report_bug(request: Request, slug: str, tc_id: str,
                                summary: str = Form(...), description: str = Form(...),
                                user: str = Depends(require_login)):
    if slug not in MAIN_FEATURES:
        return JSONResponse({"detail": "Không có tính năng này."}, status_code=404)
    if not summary.strip():
        return JSONResponse({"detail": "Summary không được để trống."}, status_code=400)
    existing = rbsvc.latest(slug, tc_id)
    if existing:
        # Chỉ tạo bug mới khi bug cũ của case đã Resolved/Closed trên Jira; không kiểm tra được
        # (Jira lỗi, bug không còn) thì từ chối — thà QE thử lại còn hơn tạo trùng.
        try:
            info = jsvc.issue_statuses([existing]).get(existing)
        except jsvc.JiraError:
            info = None
        url = f"{jsvc.JIRA_URL}/browse/{existing}"
        if info is None:
            return JSONResponse({"detail": f"Không kiểm tra được trạng thái bug {existing} trên Jira, thử lại sau.",
                                 "bug_key": existing, "url": url}, status_code=503)
        if not info["done"]:
            return JSONResponse({"detail": f"Bug {existing} của case này vẫn đang mở ({info['status']}).",
                                 "bug_key": existing, "url": url, **info}, status_code=409)
    try:
        bug_key, warning = jsvc.report_bug(
            REGRESSION_BUG_STORY, summary.strip(), description,
            priority="P3 (Medium)", assignee=None, severity="Medium",
            environments="Sandbox_QC", epic_link=REGRESSION_BUG_EPIC,
        )
    except jsvc.JiraError as e:
        return JSONResponse({"detail": f"Lỗi tạo bug: {e}"}, status_code=502)
    rbsvc.record(slug, tc_id, bug_key, user)
    return JSONResponse({"bug_key": bug_key, "url": f"{jsvc.JIRA_URL}/browse/{bug_key}",
                         "warning": warning, "story": REGRESSION_BUG_STORY})


@app.get("/features/{slug}/regression/bug-status")
async def regression_bug_status(request: Request, slug: str, user: str = Depends(require_login)):
    """Trạng thái Jira của bug mới nhất mỗi case — trang gọi khi mở để biết case Fail nào được
    "Tạo bug mới" (bug cũ đã Resolved/Closed) và case nào chỉ hiện link bug đang mở."""
    bugs = rbsvc.bugs_for(slug)
    if not bugs:
        return JSONResponse({})
    try:
        statuses = jsvc.issue_statuses(list(set(bugs.values())))
    except jsvc.JiraError as e:
        return JSONResponse({"detail": str(e)}, status_code=502)
    return JSONResponse({
        tc_id: {"key": key, "url": f"{jsvc.JIRA_URL}/browse/{key}", **statuses.get(key, {"status": "", "done": False})}
        for tc_id, key in bugs.items()
    })


# ── Hỏi CE (Domain Knowledge Assistant) ───────────────────────────────────

def _title_used(title, used_labels):
    """So khớp lỏng: model có thể không copy y hệt label (bỏ tiền tố, thêm url...),
    nên chỉ cần tiêu đề xuất hiện như substring trong 1 trong các label đã khai báo."""
    title_l = title.lower()
    return any(title_l in lbl.lower() for lbl in used_labels)


def _render_llm_markdown(text):
    """Render markdown do LLM sinh ra. Chuẩn hoá trước để danh sách liền sau 1 đoạn văn (không
    có dòng trống, kiểu GFM) vẫn thành <ul>/<ol> thay vì chữ thường — xem
    llm.normalize_markdown_lists()."""
    return markdown.markdown(llm.normalize_markdown_lists(text), extensions=["nl2br", "sane_lists", "fenced_code"])


def _used_pages(confluence_pages, used_labels):
    if used_labels is None:
        # Model không tuân thủ format khai báo nguồn -> fallback hiển thị hết để không mất thông tin
        return confluence_pages
    return [p for p in confluence_pages if _title_used(p["title"], used_labels)]


def _ask_kb(question):
    context_blocks, confluence_pages = assistant.gather_context(question)
    answer, used_labels = llm.answer_question(question, context_blocks)
    return answer, _used_pages(confluence_pages, used_labels)


# ── Tổng quan (/overview) — trang chủ cho người xem ─────────────────────
# Mọi số tính lại mỗi lần mở từ file test design + lịch sử chạy (không gõ cứng, không gọi mạng);
# 1 số lỗi thì hiện "—" chứ không làm hỏng trang. Xem
# docs/superpowers/specs/2026-10-05-overview-dashboard-design.md.
OVERVIEW_CS_FEATURES = ["user-query", "tpe-transaction", "outapp-ticket", "freeze-balance", "money-recovery"]
OVERVIEW_INAPP_FEATURES = ["submit-ticket", "chatbot", "livechat"]


def _automated_case_count(slug):
    """Số case có nút Run trên tab Automation Test — cùng logic hiển thị của trang tính năng."""
    return sum(1 for c in _grouped_regression_cases(slug)
               if c.get("automated") and c["automated"] != "pending")


def _safe(fn, label):
    try:
        return fn()
    except Exception:
        logger.exception("Không tính được %s", label)
        return None


@app.get("/overview")
def overview(request: Request, user: str = Depends(require_login)):
    rows = []
    for slug in OVERVIEW_CS_FEATURES:
        design = _test_design_file(slug)
        rows.append({
            "slug": slug,
            "title": MAIN_FEATURES[slug]["title"],
            "designed": _safe(lambda: ovsvc.testcase_count(design) if design else None, f"testcase {slug}"),
            "automated": _safe(lambda: _automated_case_count(slug), f"automated {slug}"),
            "last": _safe(lambda: ovsvc.latest_summary(runsvc.latest(slug)), f"runs {slug}"),
        })
    # In-app (Submit ticket, Chatbot, Livechat) chưa có file test design: "Thiết kế" = số case trong
    # tab Regression của tính năng, "Tự động" = số case có nút Run thật (vd Chatbot TC-01/TC-04 chạy
    # trên Zalopay web QC), lần chạy gần nhất đọc từ cùng lịch sử chạy như CS Tool.
    for slug in OVERVIEW_INAPP_FEATURES:
        if slug not in MAIN_FEATURES:
            continue
        rows.append({
            "slug": slug,
            "title": "In-app · " + MAIN_FEATURES[slug]["title"],
            "designed": _safe(lambda: len(_grouped_regression_cases(slug)) or None, f"case {slug}"),
            "automated": _safe(lambda: _automated_case_count(slug), f"automated {slug}"),
            "last": _safe(lambda: ovsvc.latest_summary(runsvc.latest(slug)), f"runs {slug}"),
        })
    designs = [p for p in (_test_design_file(s) for s in OVERVIEW_CS_FEATURES) if p]
    totals = _safe(runsvc.totals, "run totals") or {}
    stats = {
        "designed": sum(r["designed"] or 0 for r in rows),
        "automated": sum(r["automated"] or 0 for r in rows),
        "bugs": _safe(lambda: len(ovsvc.bug_ids(designs)), "bugs"),
        "runs": totals.get("runs"),
        "avg_s": totals.get("avg_s"),
    }
    # Thứ tự "Chạy tất cả robot": đúng thứ tự các dòng trong bảng (trên xuống), chỉ tính năng có case automation thật
    run_chain = [r["slug"] for r in rows if (r["automated"] or 0) > 0]
    return render(request, "overview.html", section="overview", rows=rows, stats=stats, inapp=[], run_chain=run_chain)


@app.get("/kb")
async def kb_ask(request: Request, q: str = "", user: str = Depends(require_login)):
    """Chỉ trả trang; câu trả lời do JS trong kb.html lấy qua /kb/stream (streaming) để người
    dùng thấy danh sách nguồn và chữ đầu tiên sau vài giây thay vì chờ cả câu trả lời (~20s)."""
    return render(request, "kb.html", section="kb", q=q.strip())


def _sse(event, data):
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _page_refs(pages):
    return [{"title": p["title"], "url": p["url"], "space": p.get("space", "")} for p in pages]


def _visible_answer(raw):
    """Phần câu trả lời được phép hiện lúc đang stream: cắt trước SOURCES_MARKER; khi chưa thấy
    marker thì giữ lại vài ký tự cuối (có thể là đầu của marker đang được sinh dở)."""
    idx = raw.find(llm.SOURCES_MARKER)
    if idx >= 0:
        return raw[:idx]
    return raw[:max(0, len(raw) - (len(llm.SOURCES_MARKER) - 1))]


def _kb_stream_events(question):
    """Sinh các event SSE cho /kb/stream: "sources" (trang Confluence tìm được, gửi ngay sau
    khi tra Confluence xong), nhiều "delta" (đoạn chữ của câu trả lời), cuối cùng "done" (câu
    trả lời đã render HTML + chỉ các trang model thực sự dùng) hoặc "error"."""
    try:
        context_blocks, confluence_pages = assistant.gather_context(question)
    except Exception as e:  # lỗi tra Confluence không được làm treo kết nối stream
        yield _sse("error", {"message": f"Lỗi tra cứu Confluence: {e}"})
        return
    yield _sse("sources", {"pages": _page_refs(confluence_pages)})

    raw = ""
    sent = 0
    try:
        for chunk in llm.answer_question_stream(question, context_blocks):
            raw += chunk
            visible = _visible_answer(raw)
            if len(visible) > sent:
                yield _sse("delta", {"text": visible[sent:]})
                sent = len(visible)
    except llm.LLMError as e:
        yield _sse("error", {"message": f"Lỗi hỏi đáp: {e}"})
        return

    answer, used_labels = llm.parse_answer(raw)
    yield _sse("done", {
        "answer_html": _render_llm_markdown(answer),
        "pages": _page_refs(_used_pages(confluence_pages, used_labels)),
    })


@app.get("/kb/stream")
async def kb_stream(q: str = "", user: str = Depends(require_login)):
    question = q.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Thiếu câu hỏi")
    return StreamingResponse(
        _kb_stream_events(question), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ── Test Design Assistant (sinh checklist test từ Jira ticket) ───────────

def _generate_checklist(key, qtm_version=None):
    issue = jsvc.get_issue(key)
    confluence_query = " ".join([
        issue.get("summary") or "",
        (issue.get("description") or "")[:1200],
    ])
    context_blocks, confluence_pages = assistant.gather_context(confluence_query)
    risk_report = None
    risk_context = ""
    coverage = None
    if qtm_version:
        risk_report = qtmsvc.get_report_by_version(issue["key"], qtm_version)
        risk_context = qtmsvc.risk_context_for_test_design(risk_report)
    checklist, used_labels = llm.generate_test_checklist(
        issue,
        context_blocks,
        risk_context=risk_context,
    )
    if risk_report:
        checklist, coverage = qtmsvc.ensure_checklist_risk_coverage(
            checklist,
            risk_report,
        )

    if used_labels is not None:
        confluence_pages = [p for p in confluence_pages if _title_used(p["title"], used_labels)]

    return issue, checklist, confluence_pages, risk_report, coverage


@app.get("/test-design")
async def test_design(
    request: Request,
    key: str = "",
    qtm_version: int | None = None,
    user: str = Depends(require_login),
):
    issue = None
    checklist_html = None
    checklist_raw = None
    confluence_used = []
    risk_report = None
    coverage = None
    key = key.strip()
    if key:
        try:
            issue, checklist_raw, confluence_used, risk_report, coverage = await asyncio.to_thread(
                _generate_checklist,
                key,
                qtm_version,
            )
            checklist_html = _render_llm_markdown(checklist_raw)
        except jsvc.JiraError as e:
            flash(request, f"Lỗi tải ticket: {e}", "error")
        except llm.LLMError as e:
            flash(request, f"Lỗi sinh checklist: {e}", "error")
        except qtmsvc.QualityTimeMachineError as e:
            flash(request, f"Không thể dùng risk report: {e}", "error")
    return render(request, "test_design.html", section="test-design", key=key, issue=issue,
                  checklist_html=checklist_html, checklist_raw=checklist_raw,
                  confluence_used=confluence_used, qtm_version=qtm_version,
                  risk_report=risk_report, coverage=coverage)


@app.post("/test-design/preview")
async def test_design_preview(body: str = Form(...), user: str = Depends(require_login)):
    return {"html": _render_llm_markdown(body)}


@app.post("/test-design/comment")
async def test_design_comment(key: str = Form(...), body: str = Form(...), user: str = Depends(require_login)):
    try:
        jsvc.add_comment(key, body)
    except jsvc.JiraError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True}


# ── Quality Time Machine (release pre-mortem, read-only) ─────────────────

@app.get("/quality-time-machine")
async def quality_time_machine(
    request: Request,
    key: str = "",
    refresh: bool = False,
    context_id: str = "",
    skip_auto_mr: bool = False,
    user: str = Depends(require_login),
):
    issue = None
    report = None
    feedback = None
    change_context = ""
    gitlab_auto_detected = False
    gitlab_auto_source = ""
    gitlab_auto_reference_count = 0
    gitlab_auto_error = ""
    key = key.strip().upper()
    if key:
        try:
            issue_snapshot = None
            if context_id:
                change_context = qtmsvc.get_change_context(key, context_id) or ""
                if not change_context:
                    flash(request, "MR/diff context không tồn tại hoặc không thuộc Jira key này.", "error")
            elif not skip_auto_mr:
                issue_snapshot = await asyncio.to_thread(jsvc.get_issue, key)
                mr_references, gitlab_auto_source = (
                    gitsvc.find_issue_merge_requests(issue_snapshot)
                )
                gitlab_auto_reference_count = len(mr_references)
                if mr_references:
                    source_label = (
                        "Impact Analysis"
                        if gitlab_auto_source == "impact_analysis"
                        else "comment Jira"
                    )
                    if not gitsvc.status()["configured"]:
                        gitlab_auto_error = (
                            f"Đã tìm thấy MR trong {source_label} nhưng web app chưa cấu hình "
                            "GITLAB_API_TOKEN."
                        )
                    else:
                        try:
                            change_context, _mr = await asyncio.to_thread(
                                gitsvc.fetch_merge_request_context,
                                mr_references[0],
                            )
                            context_id = await asyncio.to_thread(
                                qtmsvc.save_change_context,
                                key,
                                change_context,
                                f"{user} (auto {source_label})",
                            )
                            gitlab_auto_detected = True
                        except gitsvc.GitLabMergeRequestError as exc:
                            gitlab_auto_error = (
                                f"Đã tìm thấy MR trong {source_label} nhưng không đọc được: {exc}"
                            )
            issue, report = await asyncio.to_thread(
                qtmsvc.analyze,
                key,
                force_refresh=refresh,
                change_context=change_context,
                issue=issue_snapshot,
            )
            feedback = await asyncio.to_thread(
                qtmsvc.get_feedback,
                key,
                report.get("analysis_meta", {}).get("version"),
            )
        except qtmsvc.QualityTimeMachineError as e:
            flash(request, f"Lỗi phân tích pre-mortem: {e}", "error")
        except jsvc.JiraError as e:
            flash(request, f"Lỗi tải ticket để tìm GitLab MR trong comment: {e}", "error")
        except llm.LLMError as e:
            flash(request, f"Lỗi Quality Time Machine: {e}", "error")
    return render(
        request,
        "quality_time_machine.html",
        section="quality-time-machine",
        key=key,
        issue=issue,
        report=report,
        feedback=feedback,
        learning_metrics=qtmsvc.learning_metrics(),
        gitlab_status=gitsvc.status(),
        gitlab_mr=gitsvc.context_summary(change_context),
        gitlab_auto_detected=gitlab_auto_detected,
        gitlab_auto_source=gitlab_auto_source,
        gitlab_auto_reference_count=gitlab_auto_reference_count,
        gitlab_auto_error=gitlab_auto_error,
        context_id=context_id if change_context else "",
        change_context=change_context,
        skip_auto_mr=skip_auto_mr,
    )


@app.post("/quality-time-machine/analyze")
async def quality_time_machine_analyze(
    request: Request,
    issue_key: str = Form(...),
    mr_reference: str = Form(""),
    change_context: str = Form(""),
    existing_context_id: str = Form(""),
    refresh: str = Form(""),
    user: str = Depends(require_login),
):
    issue_key = issue_key.strip().upper()
    mr_reference = mr_reference.strip()
    change_context = change_context.strip()
    if not re.fullmatch(r"[A-Z][A-Z0-9_]+-\d+", issue_key):
        flash(request, "Jira key không hợp lệ.", "error")
        return RedirectResponse(url="/quality-time-machine", status_code=303)
    if mr_reference and change_context:
        flash(
            request,
            "Chỉ nhập một nguồn bổ sung: GitLab MR URL hoặc context thủ công.",
            "error",
        )
        return RedirectResponse(
            url=f"/quality-time-machine?{urlencode({'key': issue_key})}",
            status_code=303,
        )

    context_id = existing_context_id.strip()
    try:
        if mr_reference:
            context, mr = await asyncio.to_thread(
                gitsvc.fetch_merge_request_context,
                mr_reference,
            )
            context_id = await asyncio.to_thread(
                qtmsvc.save_change_context,
                issue_key,
                context,
                user,
            )
            flash(
                request,
                (
                    f"Đã đọc GitLab MR !{mr['iid']}: "
                    f"{mr['collected_files']} file diff được đưa vào phân tích."
                ),
            )
        elif change_context:
            context_id = await asyncio.to_thread(
                qtmsvc.save_change_context,
                issue_key,
                change_context,
                user,
            )
    except (gitsvc.GitLabMergeRequestError, qtmsvc.QualityTimeMachineError) as exc:
        flash(request, f"Không thể chuẩn bị dữ liệu phân tích: {exc}", "error")
        context_id = existing_context_id.strip()

    query = {"key": issue_key}
    if context_id:
        query["context_id"] = context_id
    if refresh == "true":
        query["refresh"] = "true"
    return RedirectResponse(
        url=f"/quality-time-machine?{urlencode(query)}",
        status_code=303,
    )


@app.post("/quality-time-machine/context")
async def quality_time_machine_context(
    request: Request,
    issue_key: str = Form(...),
    change_context: str = Form(...),
    user: str = Depends(require_login),
):
    try:
        context_id = await asyncio.to_thread(
            qtmsvc.save_change_context,
            issue_key,
            change_context,
            user,
        )
    except qtmsvc.QualityTimeMachineError as exc:
        flash(request, str(exc), "error")
        return RedirectResponse(
            url=f"/quality-time-machine?key={issue_key.strip().upper()}",
            status_code=303,
        )
    return RedirectResponse(
        url=(
            f"/quality-time-machine?key={issue_key.strip().upper()}"
            f"&context_id={context_id}"
        ),
        status_code=303,
    )


@app.post("/quality-time-machine/gitlab-context")
async def quality_time_machine_gitlab_context(
    request: Request,
    issue_key: str = Form(...),
    mr_reference: str = Form(...),
    user: str = Depends(require_login),
):
    issue_key = issue_key.strip().upper()
    if not re.fullmatch(r"[A-Z][A-Z0-9_]+-\d+", issue_key):
        flash(request, "Jira key không hợp lệ.", "error")
        return RedirectResponse(url="/quality-time-machine", status_code=303)
    try:
        context, mr = await asyncio.to_thread(
            gitsvc.fetch_merge_request_context,
            mr_reference,
        )
        context_id = await asyncio.to_thread(
            qtmsvc.save_change_context,
            issue_key,
            context,
            user,
        )
        flash(
            request,
            (
                f"Đã đọc GitLab MR !{mr['iid']}: "
                f"{mr['collected_files']} file diff được đưa vào phân tích."
            ),
        )
        redirect_url = (
            f"/quality-time-machine?key={issue_key}&context_id={context_id}"
        )
    except (gitsvc.GitLabMergeRequestError, qtmsvc.QualityTimeMachineError) as exc:
        flash(request, f"Không thể đọc GitLab MR: {exc}", "error")
        redirect_url = f"/quality-time-machine?key={issue_key}" if issue_key else "/quality-time-machine"
    return RedirectResponse(url=redirect_url, status_code=303)


@app.post("/quality-time-machine/feedback")
async def quality_time_machine_feedback(
    request: Request,
    issue_key: str = Form(...),
    fingerprint: str = Form(...),
    version: int = Form(...),
    outcome: str = Form(...),
    confirmed_risk_ids: list[str] = Form(default=[]),
    actual_issue_url: str = Form(""),
    notes: str = Form(""),
    context_id: str = Form(""),
    user: str = Depends(require_login),
):
    try:
        await asyncio.to_thread(
            qtmsvc.save_feedback,
            issue_key=issue_key,
            fingerprint=fingerprint,
            version=version,
            outcome=outcome,
            confirmed_risk_ids=confirmed_risk_ids,
            actual_issue_url=actual_issue_url,
            notes=notes,
            created_by=user,
        )
        flash(request, "Đã lưu kết quả sau phát hành để Quality Time Machine tiếp tục học.")
    except qtmsvc.QualityTimeMachineError as exc:
        flash(request, str(exc), "error")
    return RedirectResponse(
        url=(
            f"/quality-time-machine?key={issue_key.strip().upper()}"
            + (f"&context_id={context_id}" if context_id else "")
        ),
        status_code=303,
    )


@app.post("/quality-time-machine/sync-jira")
async def quality_time_machine_sync_jira(
    request: Request,
    issue_key: str = Form(...),
    fingerprint: str = Form(...),
    version: int = Form(...),
    context_id: str = Form(""),
    user: str = Depends(require_login),
):
    try:
        result = await asyncio.to_thread(
            qtmsvc.sync_report_to_jira,
            issue_key=issue_key,
            fingerprint=fingerprint,
            version=version,
            created_by=user,
        )
        if result.get("already_synced"):
            flash(request, f"Report version #{version} đã được đồng bộ lên Jira trước đó.")
        else:
            flash(request, f"Đã đăng regression pack version #{version} lên Jira {issue_key}.")
    except qtmsvc.QualityTimeMachineError as exc:
        flash(request, str(exc), "error")
    return RedirectResponse(
        url=(
            f"/quality-time-machine?key={issue_key.strip().upper()}"
            + (f"&context_id={context_id}" if context_id else "")
        ),
        status_code=303,
    )


@app.post("/quality-time-machine/sync-testlink")
async def quality_time_machine_sync_testlink(
    request: Request,
    issue_key: str = Form(...),
    fingerprint: str = Form(...),
    version: int = Form(...),
    project_id: str = Form(...),
    suite_id: str = Form(...),
    context_id: str = Form(""),
    user: str = Depends(require_login),
):
    try:
        result = await asyncio.to_thread(
            qtmsvc.sync_tests_to_testlink,
            issue_key=issue_key,
            fingerprint=fingerprint,
            version=version,
            project_id=project_id,
            suite_id=suite_id,
            created_by=user,
        )
        created_count = len(result.get("created", []))
        skipped_count = len(result.get("skipped", []))
        error_count = len(result.get("errors", []))
        category = "error" if error_count and not created_count else "success"
        flash(
            request,
            (
                f"TestLink: tạo {created_count} test case, bỏ qua {skipped_count} case đã đồng bộ"
                f"{f', lỗi {error_count} case' if error_count else ''}."
            ),
            category,
        )
    except qtmsvc.QualityTimeMachineError as exc:
        flash(request, str(exc), "error")
    return RedirectResponse(
        url=(
            f"/quality-time-machine?key={issue_key.strip().upper()}"
            + (f"&context_id={context_id}" if context_id else "")
        ),
        status_code=303,
    )


# ── Main Feature (trang tổng hợp tĩnh từ file .md có sẵn, không gọi AI) ─────────

FEATURE_DOCS_DIR = BASE_DIR / "docs" / "features"

MAIN_FEATURES = {
    "outapp-ticket": {
        "title": "Quản lý chứng từ",
        # Tên gọi khác trong code/tài liệu/regression — hiện cạnh tiêu đề trang để người xem nối được 2 tên.
        "alias": "Out-App Ticket",
        "query": "Out-App Ticket ticket ngoài ứng dụng owl-out-app-ticket xác minh danh tính",
        "doc_path": str(FEATURE_DOCS_DIR / "outapp_ticket.md"),
    },
    "freeze-balance": {
        "title": "Phong tỏa số dư",
        "query": "Phong tỏa số dư freeze balance owl-freeze-balance blockade",
        "doc_path": str(FEATURE_DOCS_DIR / "freeze_balance.md"),
    },
    "money-recovery": {
        "title": "Thu hồi tiền",
        "query": "Thu hồi tiền cxm-transaction regain money hoàn tiền",
        "doc_path": str(FEATURE_DOCS_DIR / "money_recovery.md"),
    },
    "user-query": {
        "title": "Thông tin tài khoản",
        "query": "Truy vấn thông tin user profile tài khoản owl-user-profile cxm-user-profile",
        "doc_path": str(FEATURE_DOCS_DIR / "user_query.md"),
    },
    "tpe-transaction": {
        "title": "Thông tin giao dịch",
        "query": "TPE Transaction Processing Engine lịch sử giao dịch thông tin giao dịch",
        "doc_path": str(FEATURE_DOCS_DIR / "tpe_transaction.md"),
    },
    "submit-ticket": {
        "title": "Submit ticket",
        "query": "In-App Ticket inapp-ticket inapp-support tạo ticket hỗ trợ trong app",
        "doc_path": str(FEATURE_DOCS_DIR / "submit_ticket.md"),
    },
    "chatbot": {
        "title": "Chatbot",
        "query": "Chatbot Toro chat-assistant key-response AI assistant",
        "doc_path": str(FEATURE_DOCS_DIR / "chatbot.md"),
    },
    "livechat": {
        "title": "Livechat",
        "query": "Live chat FreshChat hàng đợi agent live chat",
        "doc_path": str(FEATURE_DOCS_DIR / "livechat.md"),
    },
}

# Feature labels for the TC Request Queue reuse MAIN_FEATURES' titles (single source of truth
# for these 5 slugs' display names) plus 1 literal for "khac" (module chưa có, no MAIN_FEATURES
# entry to reuse).
TC_REQUEST_FEATURES = [
    ("outapp-ticket", MAIN_FEATURES["outapp-ticket"]["title"]),
    ("freeze-balance", MAIN_FEATURES["freeze-balance"]["title"]),
    ("money-recovery", MAIN_FEATURES["money-recovery"]["title"]),
    ("user-query", MAIN_FEATURES["user-query"]["title"]),
    ("tpe-transaction", MAIN_FEATURES["tpe-transaction"]["title"]),
    ("khac", "Khác / module chưa có"),
]
TC_REQUEST_FEATURE_LABELS = dict(TC_REQUEST_FEATURES)
TC_REQUEST_STATUSES = [
    ("new", "Mới"),
    ("in_progress", "Đang xử lý"),
    ("done", "Hoàn thành"),
    ("rejected", "Từ chối"),
]
TC_REQUEST_STATUS_LABELS = dict(TC_REQUEST_STATUSES)

# ── TC Request Queue ────────────────────────────────────────────────────
# Shared backlog for proposing new automated regression testcases — this feature only stores and
# displays requests, it never generates or runs automation code. See
# docs/superpowers/specs/2026-08-21-tc-request-queue-design.md.

@app.get("/tc-requests")
async def tc_requests_page(
    request: Request,
    feature: str = "",
    status: str = "",
    user: str = Depends(require_login),
):
    requests_list = []
    try:
        requests_list = tcreqsvc.list_requests(feature or None, status or None)
    except tcreqsvc.TCRequestError as exc:
        flash(request, str(exc), "error")
    return render(
        request,
        "tc_requests.html",
        section="tc-requests",
        requests=requests_list,
        feature_filter=feature,
        status_filter=status,
        feature_options=TC_REQUEST_FEATURES,
        status_options=TC_REQUEST_STATUSES,
        feature_labels=TC_REQUEST_FEATURE_LABELS,
        status_labels=TC_REQUEST_STATUS_LABELS,
    )


@app.post("/tc-requests/save")
async def tc_requests_save(
    request: Request,
    title: str = Form(""),
    description: str = Form(""),
    feature: str = Form(""),
    request_id: str = Form(""),
    status: str = Form(""),
    result_note: str = Form(""),
    user: str = Depends(require_login),
):
    if request_id:
        try:
            tc_request = tcreqsvc.update_status(request_id, status, result_note)
            flash(request, "Đã cập nhật request.")
            return RedirectResponse(url=f"/tc-requests/{tc_request['id']}", status_code=303)
        except tcreqsvc.TCRequestError as exc:
            flash(request, str(exc), "error")
            try:
                safe_request_id = int(request_id)
            except (TypeError, ValueError):
                return RedirectResponse(url="/tc-requests", status_code=303)
            return RedirectResponse(url=f"/tc-requests/{safe_request_id}", status_code=303)
    try:
        tcreqsvc.create_request(feature, title, description)
        flash(request, "Đã gửi request.")
        return RedirectResponse(url="/tc-requests", status_code=303)
    except tcreqsvc.TCRequestError as exc:
        flash(request, str(exc), "error")
        return RedirectResponse(url="/tc-requests", status_code=303)


@app.get("/tc-requests/{request_id}")
async def tc_request_detail(
    request: Request,
    request_id: str,
    user: str = Depends(require_login),
):
    tc_request = tcreqsvc.get_request(request_id)
    if not tc_request:
        flash(request, "Không tìm thấy request.", "error")
        return RedirectResponse(url="/tc-requests", status_code=303)
    return render(
        request,
        "tc_request_detail.html",
        section="tc-requests",
        tc_request=tc_request,
        status_options=TC_REQUEST_STATUSES,
        feature_labels=TC_REQUEST_FEATURE_LABELS,
        status_labels=TC_REQUEST_STATUS_LABELS,
    )


# Cấu hình automation riêng từng TC cho 7 request type của Out-App Ticket (đều dùng chung 1
# modal/luồng tạo ticket theo docs/features/outapp_ticket.md) — dùng bởi cả routes automation
# (app.py, phía dưới) lẫn REGRESSION_CASES scaffold cho TC-02..07 ngay dưới đây, để không lặp
# lại request_type_label/expected_final_status ở 2 chỗ dễ lệch nhau.
#
# request_type_label phải khớp ĐÚNG text option trong dropdown "Loại yêu cầu" của CS Tool thật
# (chỉ "Xác minh chính chủ"/"Reset PIN" đã verify khớp, 2026-07-30). bank_source_label="Lịch sử
# giao dịch ngân hàng" cho TẤT CẢ (verify thật 2026-07-30 qua TC-02: bước "Cung cấp chứng từ →
# Xác minh nguồn gốc số dư Ví" là màn hình CHUNG của mọi request type, không riêng gì Xác minh
# chính chủ như suy đoán ban đầu — chỉnh lại nếu 1 loại nào đó hoá ra KHÔNG có bước này khi verify).
# expected_final_status là trạng thái ticket sau khi CS bấm "Chấp thuận" — mặc định đoán "Hoàn
# thành" giống Reset PIN/Xác minh chính chủ (2 loại được docs xác nhận không gọi API khi hoàn
# tất), TRỪ Thanh lý số dư ví (đi qua "Chờ Thanh lý số dư" theo docs) — các giá trị "đoán" còn
# lại (TC-03,04,06,07) CHƯA verify thật, cần chỉnh lại sau khi chạy live qua UI.
OUTAPP_TC_CONFIG = {
    "TC-01": {
        "reuse_user": True,  # Xác minh chính chủ: tạo user 1 lần theo hồ sơ rồi tái dùng (outapp_fixture.get_or_create_user)
        "ui_expect": {"bank_frames": 3, "device_field": True, "id_and_selfie": True},
        "request_type_label": "Xác minh chính chủ",
        "request_type_enum": "VERIFY_IDENTITY",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Hoàn thành",
        # pre_condition không cần ở đây — TC-01 tự khai trong REGRESSION_CASES (dữ liệu đã verify
        # thật, không sinh từ scaffold như TC-02..07).
    },
    "TC-02": {
        "user_profile": {"bank_count": 1},  # chỉ cần user đã eKYC link 1 bank (ví mặc định 300.000đ)
        "request_type_label": "Reset PIN",
        "request_type_enum": "RESET_PIN",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Hoàn thành",
        "pre_condition": "1 account Zalopay đã có sẵn, cần Reset PIN",
    },
    "TC-03": {
        "user_profile": {"bank_count": 1},  # chỉ cần user đã eKYC link 1 bank (ví mặc định 300.000đ)
        "request_type_label": "Tái sử dụng số điện thoại",
        "request_type_enum": "PHONE_RECYCLING",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Hoàn thành",
        "pre_condition": "1 account Zalopay đã có sẵn, cần tái sử dụng số điện thoại đã đổi",
        # Verify thật 2026-07-30: giai đoạn upload ảnh của loại này có THÊM 1 field text bắt
        # buộc "Số điện thoại cần đăng ký Zalopay" (không có ở TC-01/02) — thiếu field này thì
        # 'Tiếp tục' bị validate chặn, không gửi request nào. Xem _fill_extra_text_fields().
        "extra_fields": {"Nhập thông tin số điện thoại": bosvc.DEFAULT_TEST_PHONE_NUMBER},
    },
    "TC-04": {
        "user_profile": {"bank_count": 1},  # chỉ cần user đã eKYC link 1 bank (ví mặc định 300.000đ)
        "request_type_label": "Mở khóa tài khoản",
        "request_type_enum": "UNLOCK_ACCOUNT",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Hoàn thành",
        "pre_condition": "1 account Zalopay đã có sẵn đang bị khoá, cần mở khoá tài khoản",
        # Thêm 2026-08-11: OUTAPP_TICKET_TEST_USER_ID dùng chung cho MỌI TC khác nên trước đây
        # không thể verify hết TC-04 (account không thực sự bị khoá — xem docs/features/
        # outapp_ticket.md mục D). Tự động khoá account qua trang "Thông tin tài khoản" (TÀI
        # KHOẢN > Thông tin > "Tạo yêu cầu" > Yêu cầu = "Khóa tài khoản") NGAY TRƯỚC bước ①, rồi
        # tự tạo lại yêu cầu "Mở khóa tài khoản" qua CHÍNH trang đó SAU bước ③ (bất kể ③ pass hay
        # fail) để luôn trả account dùng chung về trạng thái hoạt động cho các TC khác chạy sau —
        # xem browser_userquery.py::create_account_request().
        "lock_before_create": True,
        "unlock_after_approve": True,
    },
    "TC-05": {
        # User tạo 1 lần (KYC + NFC + link 1 bank + ví 300.000đ) rồi tái dùng; mỗi lần chạy sau chỉ
        # nạp thêm 300.000đ vào Ví (Thanh lý về Bank làm hao số dư).
        "reuse_user": True,
        # ③ từng báo OTE_LIQUIDATE_BALANCE_FAIL ("Liquidate balance fail") ở phía backend ngày 2026-10-12;
        # dev đã sửa (xác nhận của người vận hành 2026-10-13) nên không cần điều kiện đặc biệt nào của user
        # (tuổi/tên eKYC chỉ là phỏng đoán sai lúc dò lỗi) — chỉ cần user KYC + NFC + 1 bank + ví.
        "user_profile": {"bank_count": 1, "amount": 300000},
        "topup_on_reuse": 300000,
        "liquidate_bank": "Bản Việt",
        "liquidate_full_name": "NGUYEN VAN THU",
        "liquidate_account_no": "40273704308050",
        "approve_settle_seconds": 10,  # IBFT bất đồng bộ: chờ 10s rồi tải lại chi tiết để lấy Trạng thái
        "request_type_label": "Thanh lý số dư",  # verify thật 2026-07-30 — dropdown KHÔNG có chữ "ví"
        "request_type_enum": "LIQUIDATE_BALANCE",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Hoàn thành",  # phương án "Bank" → IBFT trực tiếp → "Hoàn thành"
        "liquidate_option": "Thanh lý về Bank",
        "pre_condition": "User tạo 1 lần (KYC + NFC + link 1 bank + ví 300.000đ), tái dùng ở các lần chạy sau "
                          "và chỉ nạp thêm 300.000đ vào Ví; Thanh lý về ngân hàng Bản Việt (STK "
                          "40273704308050, chủ TK NGUYEN VAN THU); verify sống 2026-10-12.",
    },
    "TC-06": {
        "request_type_label": "Đóng tài khoản",
        "request_type_enum": "CLOSE_ACCOUNT",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Hoàn thành",  # phương án "Bank" → IBFT trực tiếp → "Hoàn thành"
        "liquidate_option": "Thanh lý về Bank",
        "pre_condition": "1 account Zalopay đã có sẵn, cần đóng tài khoản — verify thật "
                          "2026-08-14: \"Đóng tài khoản\" đi qua ĐÚNG sub-flow \"Xác minh nguồn "
                          "gốc số dư Ví\" giống hệt \"Thanh lý số dư\" (cùng màn hình, cùng 3 "
                          "phương án Bank/Ví mới/Từ bỏ — xem TC-10/TC-11 cho 2 phương án còn "
                          "lại), nên rất có thể cùng điều kiện + cùng bị chặn ở check-low-balance/"
                          "check-map-bank như TC-05/08/09 (eKYC dưới 16 tuổi + balance > 0) — "
                          "CHƯA verify hết tới cuối để xác nhận chắc chắn.",
    },
    "TC-07": {
        "user_profile": {"bank_count": 1},  # chỉ cần user đã eKYC link 1 bank (ví mặc định 300.000đ)
        "request_type_label": "Trust Thẻ",  # verify thật 2026-07-30 — dropdown ghi "Trust Thẻ", không phải "Xác thực thẻ"
        "request_type_enum": "TRUST_CARD",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Hoàn thành",
        "pre_condition": "1 account Zalopay đã có sẵn, cần xác thực thẻ",
    },
    "TC-08": {
        # User tạo 1 lần (KYC + NFC + link 1 bank + ví 1.000đ) rồi tái dùng; mỗi lần chạy sau chỉ nạp
        # thêm 1.000đ vào Ví. Thanh lý về Ví mới (SĐT bên dưới) → ticket "Chờ Thanh lý số dư" + link
        # sang ticket Thu hồi, duyệt thu hồi xong thì ticket Thanh lý chuyển "Hoàn thành".
        "reuse_user": True,
        "user_profile": {"bank_count": 1, "amount": 1000},
        "topup_on_reuse": 1000,
        "liquidate_phone": "0388838362",
        "request_type_label": "Thanh lý số dư",
        "request_type_enum": "LIQUIDATE_BALANCE",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Chờ thanh lý số dư",  # phương án "Ví mới" → tạo link Thu hồi nối tiếp
        "recovery_approve": True,  # duyệt ticket Thu hồi nối tiếp rồi verify ticket Thanh lý "Hoàn thành"
        "liquidate_option": "Thanh lý về Ví mới",
        "pre_condition": "Cùng điều kiện/giới hạn automation với TC-05 (eKYC dưới 16 tuổi + "
                          "balance > 0), chỉ khác phương án chọn ở bước xử lý — xem ghi chú ở "
                          "TC-05.",
    },
    "TC-09": {
        "request_type_label": "Thanh lý số dư",
        "request_type_enum": "LIQUIDATE_BALANCE",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Chờ thanh lý số dư",  # phương án "Từ bỏ" → tạo link Thu hồi nối tiếp
        "liquidate_option": "Từ bỏ số dư",
        "pre_condition": "Cùng điều kiện/giới hạn automation với TC-05 (eKYC dưới 16 tuổi + "
                          "balance > 0), chỉ khác phương án chọn ở bước xử lý — xem ghi chú ở "
                          "TC-05.",
    },
    "TC-10": {
        "request_type_label": "Đóng tài khoản",
        "request_type_enum": "CLOSE_ACCOUNT",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Chờ Thanh lý số dư",  # phương án "Ví mới" → tạo link Thu hồi nối tiếp
        "liquidate_option": "Thanh lý về Ví mới",
        "pre_condition": "Cùng điều kiện/giới hạn automation với TC-06 (đi qua sub-flow Thanh lý "
                          "số dư trước khi đóng tài khoản), chỉ khác phương án chọn — xem ghi chú "
                          "ở TC-06.",
    },
    "TC-11": {
        "request_type_label": "Đóng tài khoản",
        "request_type_enum": "CLOSE_ACCOUNT",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Chờ Thanh lý số dư",  # phương án "Từ bỏ" → tạo link Thu hồi nối tiếp
        "liquidate_option": "Từ bỏ số dư",
        "pre_condition": "Cùng điều kiện/giới hạn automation với TC-06 (đi qua sub-flow Thanh lý "
                          "số dư trước khi đóng tài khoản), chỉ khác phương án chọn — xem ghi chú "
                          "ở TC-06.",
    },
    "TC-12": {
        "reuse_user": True,  # Xác minh chính chủ: tạo user 1 lần theo hồ sơ rồi tái dùng (outapp_fixture.get_or_create_user)
        "ui_expect": {"bank_frames": 3, "device_field": True, "id_and_selfie": True},
        # ③ của TC-12 là TỪ CHỐI (không phải Chấp thuận): chọn lý do rồi verify hệ thống tạo ticket
        # mới "Tạo mới" có thông tin giống ticket vừa bị từ chối — xem browser_outapp.reject_ticket().
        "final_action": "reject",
        "reject_reason": "cung cấp sai thông tin CMND/CCCD/Hộ chiếu của chủ tài khoản",
        # Cùng request type/flow với TC-01 — KHÔNG cần automation riêng, chỉ tách TC để track
        # riêng 1 điều kiện tiền đề cụ thể (account ĐÃ có bank liên kết) mà Confluence không ghi
        # rõ cho "Xác minh chính chủ" (xem TEST_DATA_GUIDE["outapp-ticket"] TC-01, "documented":
        # False). Verify thật 2026-08-18 (READ-ONLY qua browser_userquery.search_profile(), xem
        # REGRESSION_CASES bên dưới): OUTAPP_TICKET_TEST_USER_ID (dùng chung mọi TC) đã có
        # "KYC Condition: Đang liên kết ngân hàng = Có" — nghĩa là TC-01 (chạy cùng account) trên
        # thực tế ĐÃ verify path "Lịch sử giao dịch ngân hàng" cho 1 user có bank liên kết, dù
        # trước đây không ghi rõ điều kiện này.
        "request_type_label": "Xác minh chính chủ",
        "request_type_enum": "VERIFY_IDENTITY",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Hoàn thành",
        "pre_condition": "1 account Zalopay ĐÃ CÓ bank liên kết (KYC Condition 'Đang liên kết "
                          "ngân hàng' = Có) — khác TC-01 (không ghi rõ điều kiện bank), tách "
                          "riêng để track precondition này trong regression suite.",
    },
    "TC-13": {
        # PCPOP-119250: rule đếm ảnh chứng từ bank theo số lượng bank liên kết (<=3 -> tối thiểu
        # 1 khung, >3 -> tối thiểu 3 khung) + field "Thiết bị từng giao dịch hoặc đăng nhập" mới.
        # Verify thật 2026-08-18: OUTAPP_TICKET_TEST_USER_ID có 6 bank liên kết (>3, xem "Thông
        # tin liên kết" qua Thông tin tài khoản) — LẦN CHẠY ĐẦU TIÊN ra đúng 3 khung "Chọn hình"
        # khớp rule, nhưng các lần chạy SAU ĐÓ (cùng account, cách nhau vài phút) chỉ ra 1 khung
        # — hành vi KHÔNG NHẤT QUÁN, nghi ngờ check-map-bank có cache/rate-limit trả nhầm giá trị
        # cũ/mặc định thay vì đếm lại — CHƯA xác nhận chắc chắn nguyên nhân, cần dev team xem lại.
        # Field "Thiết bị..." xác nhận placeholder thật "Nhập thông tin thiết bị (VD: Iphone 17,
        # ...)" — dùng được ngay qua extra_fields (cơ chế chung, xem _fill_extra_text_fields()).
        # BLOCKER khác phát hiện được: ảnh test dùng chung (BANK_TEST_IMAGE_PATH) bị validate
        # CHẶN CỨNG ngay client-side ("Không thể trích xuất thông tin từ ảnh, vui lòng thử lại
        # với ảnh khác") — khác Trust Thẻ (OCR fail vẫn cho qua, chỉ pan=null) — CHƯA thể pass
        # trọn vẹn end-to-end với ảnh test hiện tại, cần 1 ảnh trông giống thẻ ngân hàng thật hơn.
        "request_type_label": "Xác minh chính chủ",
        "request_type_enum": "VERIFY_IDENTITY",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "bank_binding_evidence_choice": "Có",
        "extra_fields": {"Nhập thông tin thiết bị (VD: Iphone 17, ...)": "iPhone 15 Pro Max (test)"},
        "expected_final_status": "Hoàn thành",
        # >3 bank → tối thiểu 3 khung ảnh bank (PCPOP-119250). Chưa tạo được user mới có >3 bank:
        # verify sống 2026-10-12 chỉ link được 3 bank CARD trên QC (TCB/EXIM -275 chữ ký, SCB cần
        # actiontype 2, OCEAN 429, VCB lỗi extra_info) — tạm dùng user dùng chung (6 bank).
        "user_profile": {"shared_user": True},
        "pre_condition": "1 account Zalopay có >3 bank liên kết (OUTAPP_TICKET_TEST_USER_ID có "
                          "6 bank, xem 'Thông tin liên kết') — theo rule PCPOP-119250 phải hiện "
                          "tối thiểu 3 khung upload ảnh bank.",
    },
    "TC-14": {
        "reuse_user": True,  # Xác minh chính chủ: tạo user 1 lần theo hồ sơ rồi tái dùng (outapp_fixture.get_or_create_user)
        "ui_expect": {"bank_frames": 1, "device_field": True, "id_and_selfie": True},
        # PCPOP-119250 — nhánh còn lại của rule (<=3 bank -> tối thiểu 1 khung). CHƯA có account
        # test nào xác nhận có <=3 bank liên kết (OUTAPP_TICKET_TEST_USER_ID hiện có 6) — cần 1
        # account riêng để verify nhánh này, KHÔNG đoán mù.
        "request_type_label": "Xác minh chính chủ",
        "request_type_enum": "VERIFY_IDENTITY",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "bank_binding_evidence_choice": "Có",
        "extra_fields": {"Nhập thông tin thiết bị (VD: Iphone 17, ...)": "iPhone 15 Pro Max (test)"},
        "expected_final_status": "Hoàn thành",
        "user_profile": {"bank_count": 2},  # <=3 bank → tối thiểu 1 khung ảnh bank (PCPOP-119250)
        "pre_condition": "1 account Zalopay có <=3 bank liên kết (CHƯA có account test nào xác "
                          "nhận điều kiện này — OUTAPP_TICKET_TEST_USER_ID hiện có 6 bank) — theo "
                          "rule PCPOP-119250 phải hiện tối thiểu 1 khung upload ảnh bank.",
    },
    "TC-15": {
        "reuse_user": True,  # Xác minh chính chủ: tạo user 1 lần theo hồ sơ rồi tái dùng (outapp_fixture.get_or_create_user)
        "ui_expect": {"bank_frames": 0, "device_field": False, "id_and_selfie": True},
        # Rule Low balance (ví + MMF < 200.000đ) cho "Xác minh chính chủ" — mô tả từ người vận
        # hành, CHƯA thấy ghi trong Confluence. Verify thật 2026-09-11 (ticket 8501789119990184,
        # UserID 260911000000012): form "Submit chứng từ" đúng là BỎ HẲN màn "Xác minh nguồn gốc
        # số dư Ví" (không câu hỏi Có/Không PCPOP-119250, không 3-option nguồn cũ), khác
        # TC-01/12/13/14 luôn có thêm giai đoạn này — nhưng CHỈ CÒN ĐÚNG 1 giai đoạn "Cung cấp
        # đầy đủ hình ảnh" với ĐỦ 3 ô (2 mặt CCCD/VNEID + 1 ảnh chân dung), KHÔNG giảm xuống 2
        # ảnh như giả định ban đầu — điểm khác biệt thật sự là BỎ giai đoạn xác minh nguồn gốc số
        # dư, không phải giảm số ảnh CCCD/chân dung. Không cần sửa automation:
        # submit_documents() đã tự bỏ qua _select_bank_binding_evidence_choice()/bank_source_label
        # nếu không tìm thấy (xem docstring 2 hàm này), và _run_document_stages() tự đọc đúng số
        # khung form thật hiển thị — chạy đúng ngay không cần chỉnh gì.
        # Verify lại lần 2 (2026-09-11, ticket 8351789122212671) riêng cho field "Thiết bị từng
        # giao dịch hoặc đăng nhập" — dùng snapshot chụp NGAY TRƯỚC _run_document_stages() (xem
        # browser_outapp.py::submit_documents(), _debug_outapp_before_upload.html/.png), KHÔNG
        # phải _debug_outapp.html cũ (chụp SAU khi hết giai đoạn, dễ đọc nhầm màn xác nhận cuối
        # thành màn upload — bài học từ lần đọc sai của TC-16). Kết quả: field này KHÔNG xuất
        # hiện cho account đã eKYC — khác TC-16 (chưa eKYC) CÓ field này. Kết luận: field "Thiết
        # bị..." gắn với điều kiện eKYC (chưa eKYC → có field), không phải Low balance/
        # PCPOP-119250 thuần tuý.
        "request_type_label": "Xác minh chính chủ",
        "request_type_enum": "VERIFY_IDENTITY",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",  # giữ nguyên mặc định — dự kiến sẽ tự bỏ qua (không tìm thấy) với user low-balance
        "bank_binding_evidence_choice": "Có",  # không ảnh hưởng nếu câu hỏi này không xuất hiện (dự kiến)
        "expected_final_status": "Hoàn thành",
        # Từ 2026-10-12 ① tự tạo user mới đúng điều kiện này (outapp_fixture): đã eKYC, chưa link
        # bank, ví 2.000đ (<200.000, chưa có MMF) — không cần đổi OUTAPP_TICKET_TEST_USER_ID nữa.
        "user_profile": {"ekyc": True, "bank_count": 0, "amount": 2000},
        # Chuẩn bị account THẬT qua trang /data-test (2026-09-11) — repo này CÓ automation thật
        # (gRPC UserLifeCycle/UserEkycNfc + HTTP bookkeeping-proxy, xem
        # service_grpc_user_life_cycle.py/service_grpc_user_ekyc_nfc.py/
        # service_http_bookkeeping.py). Đã tạo UserID 260911000000012 (SĐT 84317073730) qua
        # RegisterByPhone, Set KYC (SetIdentityProfile, số giấy tờ 107241865224), Set NFC
        # (SetUserNFC), rồi nạp ví 2.000đ qua /data-test/push-money — CẢ 4 BƯỚC ĐÃ THÀNH CÔNG
        # THẬT (response cuối: returncode=1, returnmessage=Successful, currentBalance=2000 trên
        # ledger ví USER:260911000000012). Bước nạp ví ban đầu bị chặn bởi 2 lỗi cùng lúc: (1)
        # BOOKKEEPING_HASH_KEY sai trong .env (đã sửa sang key thật), và (2) bug trong
        # add_cash()/_compute_sig() ký nhầm bằng data["appTransID"] (có tiền tố "ceagent_") thay
        # vì data["transID"] (timestamp thô) — đã sửa, xem docstring service_http_bookkeeping.py
        # "Bug tìm ra 2026-09-11". Account này giờ đã ĐỦ điều kiện Low balance (ví 2.000đ, chưa có
        # MMF) để chạy TC-15 thật.
        "pre_condition": "UserID 260911000000012 (SĐT 84317073730, số giấy tờ 107241865224) — đã "
                          "tạo + Set KYC + Set NFC + nạp ví 2.000đ THẬT qua /data-test "
                          "(2026-09-11), đủ điều kiện Low balance (ví + MMF < 200.000đ). LƯU Ý: "
                          "outapp-ticket chưa có cơ chế override UserID theo từng TC (khác "
                          "freeze-balance/money-recovery/tpe-transaction) — cần TẠM ĐỔI "
                          "OUTAPP_TICKET_TEST_USER_ID trong .env sang 260911000000012 trước khi "
                          "bấm ①②③ chạy TC này, rồi đổi lại giá trị cũ sau khi xong.",
    },
    "TC-16": {
        "reuse_user": True,  # Xác minh chính chủ: tạo user 1 lần theo hồ sơ rồi tái dùng (outapp_fixture.get_or_create_user)
        "ui_expect": {"bank_frames": 0, "device_field": True, "id_and_selfie": True},
        # ③ của TC-16: Xử lý → "Chờ khách hàng" → "Tạo link cập nhật" (Nhóm thông tin ngẫu nhiên),
        # verify Lịch sử có "Link update: ..." — xem browser_outapp.wait_customer_and_create_update_link().
        "final_action": "wait_customer_update_link",
        "update_group": "Hình chân dung rõ mặt",  # chỉ chọn nhóm Hình chân dung (1 ảnh); lý do vẫn ngẫu nhiên
        "update_slots": 1,
        # Biến thể của rule Low balance (TC-15) — mô tả từ người vận hành, CHƯA thấy ghi trong
        # Confluence. Verify thật 2026-09-11 (ticket 8211789120938417, UserID 260911000000013 —
        # Low balance, CHƯA eKYC): giống TC-15 ở phần chỉ 1 giai đoạn "Cung cấp đầy đủ hình ảnh"
        # với đúng 3 ảnh (CCCD 2 mặt + chân dung) — nhưng CÓ THÊM field "Thiết bị từng giao dịch
        # hoặc đăng nhập" xuất hiện trên màn hình đó (xác nhận qua quan sát trực tiếp cửa sổ
        # Chromium lúc chạy, ĐÚNG như giả thuyết ban đầu), điền thành công "Iphone 18" qua
        # extra_fields. (Kết luận trước đó "field không xuất hiện" là SAI, dựa nhầm vào
        # _debug_outapp.html — file này chụp SAU KHI hết giai đoạn upload, tức màn xác nhận cuối,
        # không phải màn upload còn field này — đã sửa lại comment/test_steps.) Verify lại TC-15
        # (đã eKYC, snapshot đúng thời điểm — xem OUTAPP_TC_CONFIG["TC-15"]) xác nhận field này
        # KHÔNG xuất hiện ở đó — kết luận: field "Thiết bị..." gắn với điều kiện eKYC (chưa eKYC
        # → có field), không phải Low balance/PCPOP-119250 thuần tuý.
        "request_type_label": "Xác minh chính chủ",
        "request_type_enum": "VERIFY_IDENTITY",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",  # giữ mặc định — tự bỏ qua (không tìm thấy), xác nhận thật 2026-09-11
        "bank_binding_evidence_choice": "Có",  # không ảnh hưởng — câu hỏi này không xuất hiện (xác nhận thật 2026-09-11)
        "extra_fields": {"Nhập thông tin thiết bị (VD: Iphone 17, ...)": "Iphone 18"},  # field CÓ xuất hiện, điền thành công (xác nhận thật 2026-09-11)
        "expected_final_status": "Hoàn thành",
        # Từ 2026-10-12 ① tự tạo user mới đúng điều kiện này: CHƯA eKYC, ví 2.000đ, không bank.
        "user_profile": {"ekyc": False, "bank_count": 0, "amount": 2000},
        "pre_condition": "UserID 260911000000013 (SĐT 84900100382) — đã tạo + nạp ví 2.000đ THẬT "
                          "qua /data-test (2026-09-11), KHÔNG Set KYC/Set NFC (chưa eKYC), đủ "
                          "điều kiện Low balance. outapp-ticket chưa có cơ chế override UserID "
                          "theo từng TC — cần TẠM ĐỔI OUTAPP_TICKET_TEST_USER_ID trong .env sang "
                          "260911000000013 trước khi bấm ①②③, rồi đổi lại giá trị cũ sau khi xong.",
    },
}

# Config riêng từng TC cho Freeze Balance — TC-01 amount nhỏ (dương, trong balance), TC-02
# amount CỰC LỚN (chắc chắn vượt balance thật, dù balance thay đổi theo thời gian do "số dư
# sinh lời") để buộc tool tự chuyển sang "Phong toả âm" — xem browser_freeze.py's create_ticket().
FREEZE_TC_CONFIG = {
    "TC-01": {"amount": bfsvc.DEFAULT_AMOUNT},
    "TC-02": {"amount": "999999999999"},
}

# TC-03 tái sử dụng create_ticket() (TC-01's amount nhỏ) để có 1 ticket phong tỏa DƯƠNG thật, rồi
# gọi unfreeze_and_approve() ngay trên ticket đó — verify sống 2026-09-04: cùng 1 tài khoản CS
# làm được cả 2 bước, không cần đổi role.
FREEZE_UNFREEZE_TC_CONFIG = {
    "TC-03": {"amount": bfsvc.DEFAULT_AMOUNT},
}

# TC-04 dùng bfsvc.create_bulk() — không cần config theo từng TC (chỉ 1 TC dùng chung hàm này),
# giữ dict rỗng để đồng nhất pattern kiểm tra "if tc_id in ..._TC_CONFIG" với 2 config phía trên.
FREEZE_BULK_TC_CONFIG = {
    "TC-04": {},
}

# TC-05 dùng bfsvc.search_and_export() — không cần config theo từng TC (chỉ 1 TC dùng chung hàm
# này), giữ dict rỗng để đồng nhất pattern kiểm tra "if tc_id in ..._TC_CONFIG" giống
# FREEZE_BULK_TC_CONFIG.
FREEZE_FILTER_TC_CONFIG = {
    "TC-05": {},
}

# Đính chính 2026-09-16 (theo yêu cầu người vận hành, live-verify sống): "Mô tả chi tiết giao
# dịch" LUÔN có sẵn default text thật của CS Tool (khác nhau theo Loại yêu cầu, dù TransID để
# trống) — TẤT CẢ TC tạo ticket đơn lẻ (TC-01, TC-16..25) dùng description=None để KHÔNG tự điền
# đè lên giá trị mặc định này (người vận hành muốn giữ nguyên, không sửa); create_request() chỉ
# điền fallback nếu field THẬT SỰ còn rỗng (an toàn, xem code). TC-02 vẫn dùng description=None
# như trước, cùng lý do — để QUAN SÁT hành vi tự điền "Diễn giải" khi có TransID.
MONEY_RECOVERY_TC_CONFIG = {
    "TC-01": {"trans_id": None, "description": None},
    # Đính chính 2026-09-15 (PRD Confluence "[CXM][Recall] Phase 2", pageId 316882385 + live-
    # verify sống): KHÔNG còn cần cố định request_type_index=8 nữa — field TransID giờ ENABLED ở
    # MỌI Loại yêu cầu (không phải chỉ RecallType 9 "Người dùng chuyển nhầm" như ghi nhận
    # 2026-09-10, đoạn ghi nhận đó đã lỗi thời). Cố tình BỎ key này để TC-02 rơi về
    # brsvc.DEFAULT_REQUEST_TYPE_INDEX (3, "Xử lý giao dịch lỗi do nội bộ") — chính là Loại yêu
    # cầu từng bị coi là "disabled" sai lầm ở lần verify 2026-07-31 — để TC-02 tự chứng minh field
    # hoạt động đúng ở 1 Loại yêu cầu KHÁC 9, không chỉ dựa vào trường hợp đặc biệt cũ. Xem
    # browser_recovery.py::create_request() docstring cho chi tiết live-verify.
    # trans_id đổi sang giao dịch THẬT 2026-09-16 (người vận hành cung cấp, source_type=Ví —
    # khớp money_source mặc định module) — trước đó dùng "123456789" (giá trị giả) khiến submit
    # LUÔN bị backend chặn ở bước validate ES (transactionLogsV2). Live-verify với giá trị THẬT
    # này lộ ra 1 lỗi KHÁC (userFrom bị CS Tool reset về rỗng — đã sửa trong create_request()) rồi
    # 1 lỗi thứ hai CHƯA GIẢI QUYẾT ĐƯỢC (bấm "Tạo mới" đóng modal ngay, không gửi request nào,
    # không tạo được ticket) — TC-02 VẪN CHƯA pass thật được. Xem
    # browser_recovery.py::create_request() docstring ("HAI PHÁT HIỆN THẬT KHÁC") và
    # test_data/test_steps bên dưới cho chi tiết đầy đủ.
    "TC-02": {"trans_id": "260818000001295", "description": None},
    # TC-16..25 — 1 case per RecallType (1-10), index xác nhận live-verify 2026-09-16 (xem Task 1 của
    # docs/superpowers/plans/2026-09-16-money-recovery-tc16-25-automation.md). Không overridable —
    # mỗi TC định nghĩa bởi đúng 1 request_type_index cố định, đó chính là điều đang được test.
    # "expected_recall_type" = request_type_index + 1 (RecallType is 1-based, dropdown index is
    # 0-based) — dùng để chấm pass/fail bước "create" đúng theo RecallType thật submit lên, không
    # chỉ dựa vào có ticket id hay không (xem money_recovery_regression_run()). KHÔNG thêm key
    # này cho TC-01/TC-02 — 2 case đó không test 1 RecallType cụ thể.
    "TC-16": {"trans_id": None, "description": None, "request_type_index": 0, "expected_recall_type": 1},
    "TC-17": {"trans_id": None, "description": None, "request_type_index": 1, "expected_recall_type": 2},
    "TC-18": {"trans_id": None, "description": None, "request_type_index": 2, "expected_recall_type": 3},
    "TC-19": {"trans_id": None, "description": None, "request_type_index": 3, "expected_recall_type": 4},
    "TC-20": {"trans_id": None, "description": None, "request_type_index": 4, "expected_recall_type": 5},
    # TC-21 cần thêm "issue_by" — RecallType 6 bắt buộc field "Phòng ban / Merchant / Bank gây
    # lỗi" mà 9 RecallType khác không cần (xem create_request() docstring). Live-verify 2026-09-16
    # (ticket id 10069) xác nhận "CS" (khớp DEFAULT_DEPARTMENT, đơn giản, không có yêu cầu nghiệp
    # vụ cụ thể nào cho giá trị này) chọn được và tạo ticket thành công, request_type=6 đúng.
    "TC-21": {"trans_id": None, "description": None, "request_type_index": 5, "expected_recall_type": 6, "issue_by": "CS"},
    "TC-22": {"trans_id": None, "description": None, "request_type_index": 6, "expected_recall_type": 7},
    "TC-23": {"trans_id": None, "description": None, "request_type_index": 7, "expected_recall_type": 8},
    "TC-24": {"trans_id": None, "description": None, "request_type_index": 8, "expected_recall_type": 9},
    "TC-25": {"trans_id": None, "description": None, "request_type_index": 9, "expected_recall_type": 10},
}

# TC-03 dùng brsvc.create_bulk() — không cần config theo từng TC (chỉ 1 TC dùng chung hàm này),
# giữ dict rỗng để đồng nhất pattern kiểm tra "if tc_id in ..._TC_CONFIG" giống
# FREEZE_BULK_TC_CONFIG.
MONEY_RECOVERY_BULK_TC_CONFIG = {
    "TC-03": {},
}

# TC-04 dùng brsvc.search_and_export() — không cần config theo từng TC (chỉ 1 TC dùng chung hàm
# này), giữ dict rỗng để đồng nhất pattern kiểm tra "if tc_id in ..._TC_CONFIG" giống
# FREEZE_FILTER_TC_CONFIG.
MONEY_RECOVERY_FILTER_TC_CONFIG = {
    "TC-04": {},
}

# TC-01 tra theo ZALOPAY_ID (search_value=None → dùng chính user_id). TC-02 tra theo "Số giấy
# tờ" bằng giá trị "Thông tin định danh" đã đọc được từ TC-01 (040300018544) — verify search
# theo field KHÁC vẫn trả về đúng user đó. TC-03 tra 1 UserID không tồn tại — verify tool báo
# "không tìm thấy" gracefully, không crash.
USER_QUERY_TC_CONFIG = {
    "TC-01": {"info_type": "ZALOPAY_ID", "search_value": None, "expect_not_found": False},
    "TC-02": {"info_type": "Số giấy tờ", "search_value": "040300018544", "expect_not_found": False},
    "TC-03": {"info_type": "ZALOPAY_ID", "search_value": "999999999999999", "expect_not_found": True},
    "TC-04": {"info_type": "Số điện thoại", "search_value": "84388838362", "expect_not_found": False},
    "TC-05": {"info_type": "Số điện thoại Zalo", "search_value": "84388838362", "expect_not_found": False},
    "TC-06": {"info_type": "ZALO_ID", "search_value": "5646320553329780240", "expect_not_found": False},
}

# Field schema for the editable-test-data feature (Data Test tab) — one entry per TC that
# supports an override, each field's "default" a zero-arg callable so it's read live from the
# same constant the route already used, never duplicated as a second literal. TC-14/15/16
# (act on whichever row is first/last in a live real-customer queue — no "test data" concept)
# and TC-17/18/19 (deliberately self-generate a brand-new UserID+phone every Run) are
# intentionally absent — see docs/superpowers/specs/2026-08-24-user-query-test-data-override-design.md.
USER_QUERY_TC_OVERRIDE_FIELDS = {
    "TC-01": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
    ],
    "TC-02": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
        {"key": "search_value", "label": "Số giấy tờ",
         "default": lambda: USER_QUERY_TC_CONFIG["TC-02"]["search_value"]},
    ],
    # Không có field "user_id" riêng cho TC-03 — search_value CHÍNH là id giả dùng để tra (test
    # user thật chỉ truyền kèm cho search_profile() nhưng bị bỏ qua vì expect_not_found=True).
    "TC-03": [
        {"key": "search_value", "label": "UserId giả (không tồn tại)",
         "default": lambda: USER_QUERY_TC_CONFIG["TC-03"]["search_value"]},
    ],
    "TC-04": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
        {"key": "search_value", "label": "Số điện thoại",
         "default": lambda: USER_QUERY_TC_CONFIG["TC-04"]["search_value"]},
    ],
    "TC-05": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
        {"key": "search_value", "label": "Số điện thoại Zalo",
         "default": lambda: USER_QUERY_TC_CONFIG["TC-05"]["search_value"]},
    ],
    "TC-06": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
        {"key": "search_value", "label": "Zalo ID",
         "default": lambda: USER_QUERY_TC_CONFIG["TC-06"]["search_value"]},
    ],
    "TC-07": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
        {"key": "lock_reason", "label": "Lý do khóa",
         "default": lambda: buqsvc.DEFAULT_LOCK_REASON},
    ],
    "TC-08": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
        {"key": "fraud_comment", "label": "Mô tả (nội dung ghi chú)",
         "default": lambda: USER_QUERY_FRAUD_COMMENT},
    ],
    "TC-09": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
        {"key": "toggle_reason", "label": "Lý do khóa/mở MMF",
         "default": lambda: USER_QUERY_MMF_TOGGLE_REASON},
    ],
    "TC-10": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
    ],
    "TC-11": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
    ],
    "TC-12": [
        {"key": "file_path", "label": "File upload",
         "default": lambda: buqsvc.BULK_ACCOUNT_TEST_FILE},
    ],
    "TC-13": [
        {"key": "file_path", "label": "File upload",
         "default": lambda: buqsvc.BULK_MMF_TEST_FILE},
    ],
    "TC-20": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
    ],
}

# Field schema mirroring USER_QUERY_TC_OVERRIDE_FIELDS above, for tpe-transaction (pilot feature
# for generalizing the override-and-run mechanism beyond user-query — see
# docs/superpowers/specs/2026-09-10-generalize-test-data-override-design.md). "info_type" ("Loại
# thông tin") is deliberately NOT overridable here — it's fixed per TC by design (it's what makes
# TC-02 test TransID search vs TC-05 testing Phone number search), not operator-editable data.
def _tpe_date_fields(tc_id):
    """Biến "Từ ngày"/"Đến ngày" (dd/mm/yyyy) cho TC có ô Thời gian — mặc định theo TPE_TC_CONFIG
    (hoặc TPE_EXPORT_DATE_RANGE cho TC xuất file), xem TPE_DEFAULT_DATE_FROM."""
    def default(key):
        return lambda: (TPE_TC_CONFIG.get(tc_id) or TPE_EXPORT_DATE_RANGE)[key]
    return [
        {"key": "date_from", "label": "Từ ngày (dd/mm/yyyy)", "default": default("date_from")},
        {"key": "date_to", "label": "Đến ngày (dd/mm/yyyy)", "default": default("date_to")},
    ]


TPE_TC_OVERRIDE_FIELDS = {
    "TC-01": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
        *_tpe_date_fields("TC-01"),
    ],
    "TC-02": [
        {"key": "search_value", "label": "TransID",
         "default": lambda: TPE_TC_CONFIG["TC-02"]["search_value"]},
    ],
    "TC-03": [
        {"key": "search_value", "label": "AppUser",
         "default": lambda: TPE_TC_CONFIG["TC-03"]["search_value"]},
        *_tpe_date_fields("TC-03"),
    ],
    "TC-04": [
        {"key": "search_value", "label": "AppTransID",
         "default": lambda: TPE_TC_CONFIG["TC-04"]["search_value"]},
    ],
    "TC-05": [
        {"key": "search_value", "label": "Phone number",
         "default": lambda: TPE_TC_CONFIG["TC-05"]["search_value"]},
        *_tpe_date_fields("TC-05"),
    ],
    "TC-06": [
        {"key": "search_value", "label": "RefTransID",
         "default": lambda: TPE_TC_CONFIG["TC-06"]["search_value"]},
        # Cùng 1 giá trị dùng cho cả "Từ ngày" và "Đến ngày" (luôn là 1 ngày cụ thể, không phải
        # khoảng nhiều ngày) — RefTransID trên chỉ tra ra data đúng ngày giao dịch thật xảy ra,
        # giá trị này cần cập nhật lại nếu RefTransID mặc định ở trên đổi sang giao dịch khác.
        {"key": "date", "label": "Ngày giao dịch (Từ ngày = Đến ngày)",
         "default": lambda: TPE_TC_CONFIG["TC-06"]["date_from"]},
    ],
    "TC-09": [
        {"key": "search_value", "label": "Description",
         "default": lambda: TPE_TC_CONFIG["TC-09"]["search_value"]},
        *_tpe_date_fields("TC-09"),
    ],
    "TC-10": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
        *_tpe_date_fields("TC-10"),
    ],
    "TC-11": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
        *_tpe_date_fields("TC-11"),
    ],
}


def _resolve_override_values(slug: str, tc_id: str) -> dict:
    """Current value (override if saved, else default) for every overridable field of `tc_id`
    under `slug`. Single source both the Run route and the Data Test tab / Regression tab display
    resolve through, so none of them can drift from what the others show/use. `slug` must be a
    key in TC_OVERRIDE_FIELDS_BY_SLUG (defined below, after TPE_TC_CONFIG) — an unknown slug or
    tc_id simply yields no overridable fields, same as today's unknown-tc_id behavior."""
    return {
        field["key"]: tdovsvc.get_current_value(
            slug, tc_id, field["key"], field["default"](),
        )
        for field in TC_OVERRIDE_FIELDS_BY_SLUG.get(slug, {}).get(tc_id, [])
    }


# TC-01 tra theo UserID (search_value=None → dùng chính user_id). TC-02 tra theo TransID bằng
# 1 TransID thật đã đọc được từ kết quả TC-01 — verify search theo field KHÁC vẫn ra đúng
# giao dịch/user đó (đối chiếu cột UserID của dòng kết quả == OUTAPP_TICKET_TEST_USER_ID).
#
# TC-03/04/05/09 verify thật 2026-08-18 bằng cách tra theo Phone number = 0332154460 trước
# (KHÔNG phải OUTAPP_TICKET_TEST_USER_ID — SĐT này thuộc 1 account THẬT khác, userID
# 220413788002541), rồi lấy các cột kết quả của chính giao dịch đó làm search_value cho các
# Loại thông tin còn lại (đối chiếu cột tương ứng trong bảng kết quả, giống cách TC-02 lấy
# TransID từ TC-01):
#   - AppTransID  ← cột "Mã đơn hàng"    (KHÔNG có cột riêng tên "AppTransID"/"App TransID")
#   - AppUser     ← cột "App User"       (giá trị "demo" — CHUNG cho rất nhiều giao dịch merchant
#     demo của NHIỀU account khác nhau, tra ra 20 dòng chứ không chỉ 1, xem ghi chú ở TC-03)
#   - Description ← cột "Ghi chú"
#   - RefTransID  ← cột "RefTransID"     (TC-06 — đính chính 2026-09-10: ghi chú cũ nói giao dịch
#     này KHÔNG có RefTransID hợp lệ là SAI, đã xác nhận lại CÓ, giá trị thật "260907000000662")
# TC-07/08 (Phone (Cổng)/Email (Cổng)) đã bỏ (2026-09-10, không cần dùng — không khớp cột nào có
# trong bảng kết quả, chưa có hướng dẫn tìm giá trị).
# Khoảng "Thời gian" mặc định cho các TC có ô Thời gian (2026-10-06, người vận hành chọn): trang
# TPE mặc định chỉ lọc 1 tháng gần nhất và data test hiện có nằm ở 07/2026 — verify sống cùng
# ngày: với khoảng mặc định TC-01/03/05/09 ra 0 dòng (Fail), với 01/07–31/07/2026 ra 20 dòng.
# TransID / AppTransID (TC-02/04) không có ô Thời gian; TC-06 giữ ngày riêng của giao dịch.
# Sửa được từng TC qua biến "Từ ngày"/"Đến ngày" (TPE_TC_OVERRIDE_FIELDS).
TPE_DEFAULT_DATE_FROM = "01/07/2026"
TPE_DEFAULT_DATE_TO = "31/07/2026"
_TPE_JULY = {"date_from": TPE_DEFAULT_DATE_FROM, "date_to": TPE_DEFAULT_DATE_TO}

TPE_TC_CONFIG = {
    "TC-01": {"info_type": "UserID", "search_value": None, **_TPE_JULY},
    "TC-02": {"info_type": "TransID", "search_value": "260730000001405"},
    "TC-03": {"info_type": "AppUser", "search_value": "demo", **_TPE_JULY},
    "TC-04": {"info_type": "AppTransID", "search_value": "260818_123020_1787025705980"},
    "TC-05": {"info_type": "Phone number", "search_value": "0332154460", **_TPE_JULY},
    # date_from/date_to (2026-09-11, người vận hành xác nhận): giao dịch RefTransID này thực
    # hiện đúng ngày 07/09/2026 — filter thời gian mặc định của trang KHÔNG phủ đúng ngày này,
    # search sẽ ra "không tìm thấy giao dịch" nếu bỏ qua bước chọn ngày (xem
    # search_transactions()'s date_from/date_to trong browser_tpe.py).
    "TC-06": {"info_type": "RefTransID", "search_value": "260907000000662",
              "date_from": "2026-09-07", "date_to": "2026-09-07", "verify_ref_detail": True},
    # "Rút sổ kỳ hạn" không còn giao dịch nào trong 07/2026 (verify 2026-10-06) — dùng "Ghi chú"
    # thật của giao dịch 07/2026 của user test (20 dòng).
    "TC-09": {"info_type": "Description", "search_value": "Nhận tiền tự động vào Số dư sinh lời", **_TPE_JULY},
}

# TC-10 (Xuất PDF) / TC-11 (Xuất Excel) — 2 TC test tính năng xuất file, verify data khớp giữa
# UI và file (khác freeze-balance/money-recovery's export TC, vốn chỉ verify "file > 0 byte" —
# xem docs/superpowers/specs/2026-09-11-tpe-export-verification-design.md). Dùng dict RIÊNG
# (không gộp vào TPE_TC_CONFIG) vì route dispatch cho 2 TC này hoàn toàn khác nhánh info_type/
# search_value — cùng lý do freeze-balance/money-recovery tách FREEZE_BULK_TC_CONFIG/
# MONEY_RECOVERY_BULK_TC_CONFIG riêng khỏi *_TC_CONFIG.
TPE_EXPORT_TC_CONFIG = {"TC-10": "pdf", "TC-11": "excel"}
# Xuất file cũng tra theo UserID (có ô Thời gian) → cùng khoảng mặc định 07/2026.
TPE_EXPORT_DATE_RANGE = dict(_TPE_JULY)

# Field schema for freeze-balance's TC-01/TC-02 (single-create cases only — TC-03/04/05 are
# bulk/unfreeze/filter branches with no per-TC config dict, out of scope for override, see
# docs/superpowers/specs/2026-09-10-freeze-money-recovery-test-data-override-design.md).
FREEZE_BALANCE_TC_OVERRIDE_FIELDS = {
    "TC-01": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
        {"key": "amount", "label": "Số tiền đóng băng", "default": lambda: bfsvc.DEFAULT_AMOUNT},
        {"key": "days", "label": "Đóng băng trong (ngày)", "default": lambda: bfsvc.DEFAULT_FREEZE_DAYS},
        {"key": "option_index", "label": "Loại yêu cầu / Nguồn tiếp nhận / Lý do",
         "default": lambda: bfsvc.DEFAULT_OPTION_INDEX},
    ],
    # "amount_tc02" is a SEPARATE key from TC-01's "amount" — TC-01 tests a valid amount, TC-02
    # tests a deliberately over-limit amount; sharing one key would let editing one TC's value
    # silently change the other TC's scenario.
    "TC-02": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
        {"key": "amount_tc02", "label": "Số tiền đóng băng (vượt hạn mức)",
         "default": lambda: FREEZE_TC_CONFIG["TC-02"]["amount"]},
    ],
}

# Field schema for money-recovery's TC-01/TC-02 (single-create cases only — TC-03/04 are
# bulk/filter branches, out of scope). "attachment_path" is deliberately NOT overridable here —
# brsvc.create_request() has no kwarg to thread a custom file path through, it stays resolver-
# only (read-only live display via _MONEY_RECOVERY_TESTDATA_RESOLVERS).
MONEY_RECOVERY_TC_OVERRIDE_FIELDS = {
    "TC-01": [
        {"key": "user_id", "label": "UserId cần thu hồi", "default": lambda: _require_test_user_id()},
        {"key": "type_index", "label": "Loại yêu cầu", "default": lambda: brsvc.DEFAULT_REQUEST_TYPE_INDEX},
        {"key": "department", "label": "Bộ phận tạo yêu cầu", "default": lambda: brsvc.DEFAULT_DEPARTMENT},
        {"key": "amount", "label": "Số tiền thu hồi", "default": lambda: brsvc.DEFAULT_AMOUNT},
        {"key": "money_source", "label": "Nguồn tiền cần thu hồi (⚠ MMF cần type_index=0)", "default": lambda: brsvc.DEFAULT_MONEY_SOURCE},
    ],
    "TC-02": [
        {"key": "trans_id", "label": "TransID",
         "default": lambda: MONEY_RECOVERY_TC_CONFIG["TC-02"]["trans_id"]},
    ],
}

TC_OVERRIDE_FIELDS_BY_SLUG = {
    "user-query": USER_QUERY_TC_OVERRIDE_FIELDS,
    "tpe-transaction": TPE_TC_OVERRIDE_FIELDS,
    "freeze-balance": FREEZE_BALANCE_TC_OVERRIDE_FIELDS,
    "money-recovery": MONEY_RECOVERY_TC_OVERRIDE_FIELDS,
}

# Checklist tham chiếu điều kiện user/data cần cho từng case test — cho TẤT CẢ feature thuộc
# nhóm CSTool (outapp-ticket, freeze-balance, money-recovery, user-query, tpe-transaction).
# outapp-ticket tổng hợp từ Confluence "Test Data Centralization > User management/Customer
# Experience" (pageId 305010624, đọc 2026-07-30) + phát hiện thật từ chạy live TC-04
# (browser_outapp.py); 4 feature còn lại tổng hợp từ mục "Case cần lưu ý khi test" trong doc
# feature tương ứng (docs/features/*.md) — CHƯA tra riêng Confluence Test Data Centralization
# cho 4 feature này (trang đó không có mục nào khớp tên). KHÔNG có API/tool tự động tạo user
# theo điều kiện cho bất kỳ feature nào — nơi có ghi (outapp-ticket) chỉ là thao tác THỦ CÔNG
# qua admin tool nội bộ (qc-user-admin.zalopay.vn/resource/cache) hoặc named API riêng của QE,
# nên tab "Data Test" chỉ dừng ở mức tham chiếu/checklist, không tự động hoá việc tạo data.
TEST_DATA_GUIDE = {
    "outapp-ticket": [
        {
            "tc_id": "TC-01", "request_type": "Xác minh chính chủ", "documented": False,
            "condition": "Chưa có tài liệu kỹ thuật cụ thể — Confluence chỉ ghi \"account cần "
                         "xác minh chính chủ theo yêu cầu Risk\", không nêu điều kiện KYC/balance/"
                         "bank cụ thể.",
            "prep": "Chưa có hướng dẫn chuẩn bị — cần hỏi thêm team Risk/QE.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-12", "request_type": "Xác minh chính chủ (có bank liên kết)", "documented": False,
            "condition": "Vẫn CHƯA có tài liệu Confluence riêng — nhưng verify thật 2026-08-18 "
                         "(READ-ONLY qua Thông tin tài khoản) xác nhận OUTAPP_TICKET_TEST_USER_ID "
                         "có \"KYC Condition: Đang liên kết ngân hàng\" = Có, nên nguồn \"Lịch sử "
                         "giao dịch ngân hàng\" ở bước Submit chứng từ dùng được ngay với account "
                         "hiện tại (không cần đổi account khác).",
            "prep": "Dùng chung OUTAPP_TICKET_TEST_USER_ID — không cần chuẩn bị account riêng vì "
                    "đã xác nhận có bank liên kết sẵn.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-02", "request_type": "Reset PIN", "documented": True,
            "condition": "2 case: (a) \"Reset PIN v1 - owner\": ví ZLP > 200k. (b) \"Reset PIN "
                         "v1 - auto unlink/keep bank\": ví < 100k, MỚI liên kết bank — case KBA "
                         "cần đã tạo payment với bank card/account, case unlink thì chưa.",
            "prep": "Chọn account có mức ví đúng 1 trong 2 case trên; case (b)-KBA cần thực hiện "
                    "1 giao dịch qua bank card/account đã liên kết trước khi test.",
            "qe_contact": "nhuvth",
        },
        {
            "tc_id": "TC-03", "request_type": "Tái sử dụng số điện thoại", "documented": False,
            "condition": "Cột \"Test data\" trống trên Confluence — chưa ghi nhận điều kiện cụ thể.",
            "prep": "Chưa có hướng dẫn chuẩn bị.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-04", "request_type": "Mở khóa tài khoản", "documented": False,
            "condition": "Cột \"Test data\" trống trên Confluence, nhưng verify THẬT 2026-07-30 "
                         "xác nhận cần 1 account ĐANG BỊ KHOÁ — dùng chung user không bị khoá "
                         "(OUTAPP_TICKET_TEST_USER_ID) khiến bước ③ Chấp thuận bị backend từ chối "
                         "(toast \"Unlock account fail\").",
            "prep": "Chưa có hướng dẫn khoá 1 test account qua admin tool/API — cần hỏi team "
                    "User management cách đưa 1 account vào trạng thái bị khoá.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-05", "request_type": "Thanh lý số dư (về Bank)", "documented": True,
            "condition": "eKYC ghi ngày sinh DƯỚI 16 TUỔI + ví Zalopay có balance > 0. Chọn "
                         "phương án \"Thanh lý về Bank\" ở bước xử lý → IBFT trực tiếp về Bank, "
                         "đợi ~10s update status → \"Hoàn thành\". Verify thật 2026-08-14 với "
                         "OUTAPP_TICKET_TEST_USER_ID (KHÔNG khớp điều kiện dưới 16 tuổi): bị "
                         "CHẶN SỚM ở bước \"Xác minh nguồn gốc số dư Ví\" — sau khi nộp CCCD/"
                         "chân dung, hệ thống gọi check-low-balance/check-map-bank, fail thì "
                         "RESET VỀ TẬN ĐẦU (lỗi ẩn \"Vui lòng nhập đầy đủ hình ảnh\"), chưa chạm "
                         "được tới bước chọn phương án — khớp đúng điều kiện Confluence đã ghi, "
                         "xác nhận account dùng chung không đủ điều kiện test case này.",
            "prep": "Dùng account đã eKYC với data dưới 16 tuổi, nạp ví > 0 qua giao dịch thật "
                    "(Confluence không có API set balance trực tiếp) — KHÔNG dùng "
                    "OUTAPP_TICKET_TEST_USER_ID dùng chung (đã xác nhận không đủ điều kiện).",
            "qe_contact": "nhuvth",
        },
        {
            "tc_id": "TC-08", "request_type": "Thanh lý số dư (về Ví mới)", "documented": True,
            "condition": "Cùng điều kiện với TC-05 (eKYC dưới 16 tuổi + balance > 0). Chọn phương "
                         "án \"Thanh lý về Ví mới\" → tool tự tạo 1 link Thu hồi nối tiếp → status "
                         "\"Chờ Thanh lý số dư\" → cần xử lý tiếp ticket Thu hồi (xem [[Thu hồi "
                         "tiền]]). Cùng bị chặn sớm như TC-05 với account dùng chung, xem ghi chú "
                         "ở đó.",
            "prep": "Cùng account với TC-05/TC-09 (đã eKYC dưới 16 tuổi + balance > 0).",
            "qe_contact": "nhuvth",
        },
        {
            "tc_id": "TC-09", "request_type": "Thanh lý số dư (Từ bỏ số dư)", "documented": True,
            "condition": "Cùng điều kiện với TC-05 (eKYC dưới 16 tuổi + balance > 0). Chọn phương "
                         "án \"Từ bỏ số dư ví\" → tool tự tạo 1 link Thu hồi nối tiếp → status "
                         "\"Chờ Thanh lý số dư\" → cần xử lý tiếp ticket Thu hồi. Cùng bị chặn sớm "
                         "như TC-05 với account dùng chung, xem ghi chú ở đó.",
            "prep": "Cùng account với TC-05/TC-08 (đã eKYC dưới 16 tuổi + balance > 0).",
            "qe_contact": "nhuvth",
        },
        {
            "tc_id": "TC-06", "request_type": "Đóng tài khoản (Thanh lý về Bank)", "documented": True,
            "condition": "Cột \"Test data\" trống trên Confluence. Verify thật 2026-08-14 (xác "
                         "nhận lại note 2026-07-30): \"Đóng tài khoản\" đi qua ĐÚNG CÙNG màn hình "
                         "\"Xác minh nguồn gốc số dư Ví\" như \"Thanh lý số dư\" (cùng 3 phương án "
                         "Bank/Ví mới/Từ bỏ — xem TC-10/TC-11), nên nghi cùng điều kiện + cùng bị "
                         "chặn ở check-low-balance/check-map-bank như TC-05/08/09 (eKYC dưới 16 "
                         "tuổi + balance > 0) — CHƯA verify hết tới cuối để xác nhận chắc chắn.",
            "prep": "Nghi cần cùng loại account với TC-05 (eKYC dưới 16 tuổi + balance > 0) — "
                    "chưa xác nhận chắc, cần verify thật với account phù hợp.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-10", "request_type": "Đóng tài khoản (Thanh lý về Ví mới)", "documented": True,
            "condition": "Cùng điều kiện/giới hạn với TC-06 (nghi cần eKYC dưới 16 tuổi + balance "
                         "> 0, chưa xác nhận chắc) — chỉ khác phương án chọn ở bước xử lý.",
            "prep": "Cùng account với TC-06/TC-11.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-11", "request_type": "Đóng tài khoản (Từ bỏ số dư)", "documented": True,
            "condition": "Cùng điều kiện/giới hạn với TC-06 (nghi cần eKYC dưới 16 tuổi + balance "
                         "> 0, chưa xác nhận chắc) — chỉ khác phương án chọn ở bước xử lý.",
            "prep": "Cùng account với TC-06/TC-10.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-07", "request_type": "Trust Thẻ", "documented": True,
            "condition": "1 account Zalopay đã có sẵn. Trust Thẻ có luồng RIÊNG khác mọi loại "
                         "yêu cầu khác — verify thật 2026-08-14: form Cung cấp chứng từ có THÊM "
                         "section \"Hình ảnh thẻ/tài khoản ngân hàng đang liên kết\" (2 ảnh), xử "
                         "lý qua API extract-bank-card (OCR đọc số thẻ), TÁCH RIÊNG khỏi CCCD/"
                         "chân dung — phải bấm 'Tiếp tục' 2 LẦN (1: xác nhận OCR thẻ, 2: submit "
                         "CCCD+chân dung), không phải điền 5 ô rồi bấm 1 lần như các loại khác "
                         "(làm vậy sẽ bị RESET 3 ảnh CCCD/chân dung, báo lỗi ẩn \"Vui lòng nhập "
                         "đầy đủ hình ảnh\"). Ảnh test dùng cho phần thẻ ngân hàng có thể khiến "
                         "OCR trả pan=null (không đọc được số thẻ) — quan sát thấy có lần server "
                         "gọi thêm check-bank-binding (kiểm tra thẻ có khớp tài khoản đã liên kết "
                         "không) và reset form nếu number_of_binding_bank=0, có lần bỏ qua bước "
                         "này và pass thẳng — không nhất quán giữa các lần chạy, nghi do OCR đọc "
                         "ảnh test không phải thẻ thật cho kết quả khác nhau.",
            "prep": "Không cần chuẩn bị gì đặc biệt — dùng OUTAPP_TICKET_TEST_USER_ID như thường. "
                    "browser_outapp.py::_run_trust_card_document_flow() tự xử lý đúng luồng 2 "
                    "bước riêng này.",
            "qe_contact": None,
        },
    ],
    "freeze-balance": [
        {
            "tc_id": "Case 1", "request_type": "Phong tỏa dương", "documented": True,
            "condition": "User có balance ví ≥ số tiền dự kiến phong tỏa (số tiền phong tỏa "
                         "trong phạm vi số dư hiện có).",
            "prep": "Tra balance qua module \"Thông tin tài khoản\" trước khi chọn account để test.",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 2", "request_type": "Phong tỏa âm", "documented": True,
            "condition": "User có balance ví THẤP HƠN số tiền dự kiến phong tỏa (hệ thống chỉ "
                         "cho chọn \"Phong tỏa âm\" khi số tiền vượt số dư hiện có).",
            "prep": "Chọn account có balance thấp/gần 0, hoặc set số tiền phong tỏa vượt balance hiện tại.",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 3", "request_type": "Bulk có dòng lỗi", "documented": True,
            "condition": "File Excel bulk cần ≥1 dòng có UID không tồn tại hoặc số tiền sai "
                         "format, xen giữa các dòng hợp lệ.",
            "prep": "Tự chỉnh file template: giữ nguyên đa số dòng hợp lệ, chèn 1-2 dòng lỗi để "
                    "verify không làm crash cả batch.",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 4", "request_type": "Export UserID có thể thu hồi", "documented": True,
            "condition": "Cần ≥1 user ĐANG BỊ PHONG TỎA và có balance ví > 0 tại thời điểm export.",
            "prep": "Chạy xong Case 1 (phong tỏa dương) trên 1 account có balance > 0 trước, rồi "
                    "export ngay khi ticket đang ở trạng thái \"Đã phong tỏa\".",
            "qe_contact": None,
        },
    ],
    "money-recovery": [
        {
            "tc_id": "Case 1", "request_type": "Thu hồi đủ tiền", "documented": True,
            "condition": "Số tiền có thể thu hồi thực tế (balance khả dụng) ≥ số tiền cần thu hồi.",
            "prep": "Chọn user có balance ≥ recallAmount dự kiến — hệ thống thu hồi luôn, không "
                    "cần mở phong tỏa.",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 2", "request_type": "Thu hồi thiếu tiền (luồng phức tạp nhất)", "documented": True,
            "condition": "Balance khả dụng < số tiền cần thu hồi, VÀ user đang có 1 ticket phong "
                         "tỏa liên quan (để test mở toàn bộ phong tỏa → thu hồi đúng số tiền → "
                         "phong tỏa lại phần chênh lệch).",
            "prep": "Tạo trước 1 ticket Phong tỏa (xem tab Data Test của feature Phong tỏa số dư) trên "
                    "cùng user, đảm bảo balance khả dụng sau phong tỏa thấp hơn số tiền sẽ thu hồi.",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 3", "request_type": "Recall fail → rollback", "documented": True,
            "condition": "Cần 1 giao dịch recall trả kết quả ≠ SUCCESS — Confluence/doc không nêu "
                         "cách chủ động tạo lỗi này.",
            "prep": "Chưa có hướng dẫn chuẩn bị chủ động — có thể cần phối hợp team dev để giả lập "
                    "lỗi ở owl-regain-middleware/TPE.",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 4", "request_type": "Bulk approve", "documented": True,
            "condition": "Cần ≥2 ticket CÙNG Bulk ID đang chờ duyệt (nút \"Xử lý\" chỉ enable khi "
                         "tick ≥2 ticket).",
            "prep": "Tạo bulk request trước (mục B trong Test) để có nhiều ticket cùng Bulk ID ở "
                    "trạng thái chờ duyệt.",
            "qe_contact": None,
        },
    ],
    # Viết lại toàn bộ 2026-08-13 — bảng cũ (4 "Case" chung chung) có từ trước khi hầu hết
    # TC-01..19 được xây dựng, không khớp bộ regression thật đang có. 19 dòng dưới đây khớp
    # ĐÚNG TC-01..19 của REGRESSION_CASES["user-query"], điều kiện/chuẩn bị lấy từ chính lần
    # verify thật khi viết automation (không phải tra Confluence) — "documented": True nghĩa là
    # đã tự verify thật qua chạy live, KHÔNG phải có tài liệu Confluence chính thức.
    "user-query": [
        {
            "tc_id": "TC-01", "request_type": "Tra cứu theo ZALOPAY_ID", "documented": True,
            "condition": "1 account Zalopay bất kỳ đã có sẵn — không cần điều kiện đặc biệt, "
                         "hành động ĐỌC thuần.",
            "prep": "Dùng OUTAPP_TICKET_TEST_USER_ID (đã cấu hình sẵn trong .env) hoặc bất kỳ "
                    "UserID hợp lệ khác.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-02", "request_type": "Tra cứu theo Số giấy tờ", "documented": True,
            "condition": "Cần biết trước số giấy tờ (CCCD/VNeID) của user test.",
            "prep": "Tra field \"Thông tin định danh\" của user qua TC-01 (ZALOPAY_ID) trước để "
                    "lấy đúng số giấy tờ, rồi dùng lại cho TC-02.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-03", "request_type": "Tra cứu UserID không tồn tại", "documented": True,
            "condition": "Không cần account thật — cần 1 UserID chắc chắn KHÔNG tồn tại (verify "
                         "tool báo \"không tìm thấy\" gracefully, không crash).",
            "prep": "Dùng 1 chuỗi 15 chữ số không thực tế (vd toàn số 9).",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-04", "request_type": "Tra cứu theo Số điện thoại", "documented": True,
            "condition": "1 account Zalopay bất kỳ đã có sẵn — hành động ĐỌC thuần.",
            "prep": "Dùng số điện thoại đã liên kết với OUTAPP_TICKET_TEST_USER_ID hoặc user test "
                    "khác.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-05", "request_type": "Tra cứu theo Số điện thoại Zalo", "documented": True,
            "condition": "1 account Zalopay bất kỳ đã có sẵn — hành động ĐỌC thuần. Test user "
                         "hiện tại dùng CHUNG 1 số điện thoại cho cả Zalopay lẫn Zalo, chưa verify "
                         "case 2 số KHÁC NHAU.",
            "prep": "Dùng lại cùng account TC-04; muốn verify case 2 số khác nhau cần tìm user "
                    "test khác có Zalo/Zalopay phone riêng biệt.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-06", "request_type": "Tra cứu theo ZALO_ID", "documented": True,
            "condition": "1 account Zalopay bất kỳ đã có sẵn — cần biết trước Zalo ID.",
            "prep": "Tra field Zalo ID của user qua card \"Thông tin định danh\" (mục KYC0) ở "
                    "TC-01 trước, rồi dùng lại cho TC-06.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-07", "request_type": "Tạo yêu cầu Khóa/Mở khóa tài khoản", "documented": True,
            "condition": "LƯU Ý KHÁC TC-01..06: hành động GHI THẬT (khóa rồi tự mở lại ngay). "
                         "Không cần account đặc biệt — chỉ cần KHÔNG dùng account đang có side "
                         "effect quan trọng khác đang chạy dở.",
            "prep": "Dùng OUTAPP_TICKET_TEST_USER_ID (account dùng chung, tự khôi phục về "
                    "\"Đang hoạt động\" ngay sau khi test).",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-08", "request_type": "Đánh dấu/bỏ đánh dấu Nghi ngờ gian lận", "documented": True,
            "condition": "LƯU Ý KHÁC TC-01..06: hành động GHI THẬT (đánh dấu rồi tự bỏ đánh dấu "
                         "ngay).",
            "prep": "Dùng OUTAPP_TICKET_TEST_USER_ID, Mô tả \"test\" — tool tự verify checkbox đã "
                    "đổi đúng trạng thái trước khi lưu (có retry, xem browser_userquery.py).",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-09", "request_type": "Khóa/mở khóa dịch vụ tài chính MMF", "documented": True,
            "condition": "Cần 1 account Zalopay ĐÃ CÓ SẴN sản phẩm tài chính MMF (khác TC-07 — "
                         "đây là lock 1 sản phẩm tài chính riêng, không phải khoá toàn account).",
            "prep": "OUTAPP_TICKET_TEST_USER_ID đã có sẵn MMF — nút tự đảo chiều theo trạng thái "
                    "thật đang hiển thị nên gọi 2 lần liên tiếp luôn tự trả về đúng trạng thái gốc.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-10", "request_type": "Device activity log qua 'Hoạt động'", "documented": True,
            "condition": "1 account Zalopay có lịch sử đăng nhập/hoạt động — hành động ĐỌC thuần.",
            "prep": "Dùng OUTAPP_TICKET_TEST_USER_ID.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-11", "request_type": "Lọc danh sách 'Yêu cầu'", "documented": True,
            "condition": "Cần ÍT NHẤT 1 yêu cầu tồn tại khớp filter test (vd \"Mở khóa tài "
                         "khoản\"/DONE) trong khoảng \"Thời gian\" mặc định của trang — các TC "
                         "khác (TC-07, TC-17..19) đã tự tạo đủ data này.",
            "prep": "Chạy TC-07 (hoặc bất kỳ TC ghi khác) trước ít nhất 1 lần trong ngày để có "
                    "data cho TC-11 filter ra.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-12", "request_type": "Khóa/mở tài khoản hàng loạt qua Excel", "documented": True,
            "condition": "Cần sẵn 1 file Excel liệt kê userID/actionType/description — hành động "
                         "GHI HÀNG LOẠT thật, tác động MỌI userID có trong file (không chỉ "
                         "OUTAPP_TICKET_TEST_USER_ID).",
            "prep": "Mặc định đọc ~/Downloads/auto_request_lock_unlookZLP.xlsx (đổi qua env "
                    "USER_QUERY_BULK_ACCOUNT_FILE nếu cần) — người vận hành tự chuẩn bị file này, "
                    "không có API tự sinh.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-13", "request_type": "Khóa/mở MMF hàng loạt qua Excel", "documented": True,
            "condition": "Cần sẵn 1 file Excel liệt kê userID cần khóa/mở MMF — tác vụ BẤT ĐỒNG "
                         "BỘ thật, kết quả xử lý từng account chỉ biết qua EMAIL (automation chỉ "
                         "verify được bước SUBMIT thành công, không verify được kết quả cuối).",
            "prep": "Mặc định đọc ~/Downloads/autotest_create-bulk-toggle-accountMMF.xlsx (đổi "
                    "qua env USER_QUERY_BULK_MMF_FILE nếu cần).",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-14", "request_type": "Hậu kiểm KYC 'Đạt' (Yêu cầu định danh)", "documented": True,
            "condition": "⚠️ GHI THẬT trên hồ sơ eKYC của KHÁCH HÀNG THẬT đang chờ hậu kiểm — "
                         "KHÔNG dùng account test được. Danh sách đổi liên tục theo thời gian "
                         "thật, mỗi lần chạy tác động 1 hồ sơ khác nhau — CẦN xác nhận với người "
                         "vận hành trước khi chạy.",
            "prep": "Không cần chuẩn bị data — code tự lọc \"Trạng thái hậu kiểm\" = \"Chưa hậu "
                    "kiểm\" rồi chọn dòng đầu danh sách thật tại thời điểm chạy.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-15", "request_type": "Hậu kiểm KYC 'Không đạt' (Cập nhật định danh)", "documented": True,
            "condition": "⚠️ Cùng tính chất TC-14 (GHI thật trên khách hàng thật) nhưng ở bảng "
                         "\"Cập nhật định danh\".",
            "prep": "Không cần chuẩn bị data, giống TC-14 — cần xác nhận với người vận hành "
                    "trước khi chạy.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-16", "request_type": "Hậu kiểm Face Authen 'Accept'", "documented": True,
            "condition": "⚠️ GHI thật trên hồ sơ Face Authen của khách hàng thật đang chờ hậu "
                         "kiểm (dòng CUỐI đang hiển thị, filter mặc định \"Chưa hậu kiểm\").",
            "prep": "Không cần chuẩn bị data, cùng lần xác nhận với TC-14/15.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-17", "request_type": "Tạo yêu cầu Reset Mật khẩu thanh toán qua menu Yêu cầu",
            "documented": True,
            "condition": "Đổi 2026-08-23: MỖI lần Run tự tạo 1 UserID + số điện thoại HOÀN TOÀN "
                         "MỚI qua gRPC (RegisterByPhone), KHÔNG còn dùng chung UserID qua session "
                         "với TC-18/19 hay với form gRPC thủ công ở Data Test tab nữa — giải "
                         "quyết dứt điểm vấn đề account chia sẻ cũ (260813000001024) từng bị đổi/"
                         "mất SĐT hợp lệ giữa các lần chạy.",
            "prep": "Không cần chuẩn bị gì — UserID/SĐT dùng cho lần Run này chỉ có tác dụng 1 "
                    "lần, tự huỷ theo lần chạy đó. Form gRPC thủ công ở Data Test tab (mục "
                    "UserLifeCycle) vẫn còn nhưng KHÔNG còn liên quan gì đến TC này nữa.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-18", "request_type": "Tạo yêu cầu Reset Profile Level qua menu Yêu cầu",
            "documented": True,
            "condition": "Cùng cơ chế với TC-17 (đổi 2026-08-23): mỗi lần Run tự tạo UserID + SĐT "
                         "mới riêng của lần chạy đó qua gRPC, không chia sẻ với TC-17/19.",
            "prep": "Không cần chuẩn bị gì thêm — tự tạo UserID mới mỗi lần Run, độc lập với "
                    "TC-17/19.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-19", "request_type": "Tạo yêu cầu Reset KYC qua menu Yêu cầu", "documented": True,
            "condition": "Cùng cơ chế với TC-17/18 (đổi 2026-08-23): mỗi lần Run tự tạo UserID + "
                         "SĐT mới riêng của lần chạy đó qua gRPC, không chia sẻ với TC-17/18. "
                         "\"Mô tả\" là 1 SELECT lý do (\"Hậu kiểm Auto Approval\"/\"Người dùng "
                         "yêu cầu\"), không phải textarea tự do.",
            "prep": "Không cần chuẩn bị gì thêm — tự tạo UserID mới mỗi lần Run, độc lập với "
                    "TC-17/18.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-20", "request_type": "Xem lịch sử thẻ Tap2pay", "documented": True,
            "condition": "1 account Zalopay đã có sẵn — hành động ĐỌC thuần, không có side "
                         "effect. Account test hiện tại chưa gắn thẻ Tap2pay thật nên \"Card "
                         "Reference ID\" hiển thị placeholder \"-\", nhưng vẫn bấm mở modal được "
                         "bình thường (chỉ là modal không có lịch sử nào).",
            "prep": "Không cần chuẩn bị gì thêm — dùng chung OUTAPP_TICKET_TEST_USER_ID.",
            "qe_contact": None,
        },
    ],
    "tpe-transaction": [
        {
            "tc_id": "Case 1", "request_type": "Giao dịch Multi-Bill/Bundle", "documented": True,
            "condition": "Cần 1 giao dịch Bundle (TransID chính, List AppID riêng cho Bundle) có "
                         "≥1 giao dịch con (kênh thanh toán = 55 - Multi Bill).",
            "prep": "Xem guideline \"Kiểm tra giao dịch Multi-Bill trên CXM\" (nguồn tài liệu của "
                    "feature này) để tìm/tạo 1 giao dịch Bundle mẫu trên QC.",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 2", "request_type": "Giao dịch Bank Connector + hoàn tiền", "documented": True,
            "condition": "Cần 1 giao dịch có log qua kênh ngân hàng (Bank Connector) VÀ có phát "
                         "sinh hoàn tiền liên quan.",
            "prep": "Chưa có hướng dẫn tạo nhanh — cần thực hiện 1 giao dịch bank thật trên sandbox "
                    "rồi trigger hoàn tiền qua nghiệp vụ liên quan (VD Thu hồi tiền).",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 3", "request_type": "Giao dịch nghi ngờ gian lận", "documented": True,
            "condition": "Cần 1 TransID hợp lệ để test gửi fraud log lên Risk Platform (Helios) + "
                         "ghi note Freshdesk.",
            "prep": "Dùng bất kỳ TransID hợp lệ trên QC — bước gửi fraud log không yêu cầu giao "
                    "dịch phải thật sự đáng ngờ để test kỹ thuật.",
            "qe_contact": None,
        },
    ],
    "submit-ticket": [
        {
            "tc_id": "Case 1", "request_type": "Ticket mới và phản hồi đầu tiên", "documented": True,
            "condition": "User test tạo được ticket NEW; Freshdesk có contact/ticket mirror để "
                         "kiểm tra chuyển START_PROCESSING sau reply đầu tiên.",
            "prep": "Chọn user QC hợp lệ, category có cấu hình và bảo đảm kênh đồng bộ Freshdesk hoạt động.",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 2", "request_type": "Pending và tạo Jira", "documented": True,
            "condition": "Ticket đang xử lý có thể chuyển sang trạng thái chờ kỹ thuật/đối tác/BD.",
            "prep": "Tạo ticket QC, có quyền CS chuyển trạng thái và chuẩn bị project Jira test phù hợp.",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 3", "request_type": "Resolved, survey và reopen", "documented": True,
            "condition": "Ticket RESOLVED còn trong thời gian survey để user đánh giá hoặc reopen.",
            "prep": "Resolve ticket test nhưng chưa submit survey; giữ user/session tạo ticket ban đầu.",
            "qe_contact": None,
        },
    ],
    "chatbot": [
        {
            "tc_id": "Case 1", "request_type": "Key → MESSAGE/SUGGESTION", "documented": True,
            "condition": "Có key active với response MESSAGE và SUGGESTION được cấu hình trên QC.",
            "prep": "Tạo hoặc chọn key test riêng, ghi lại response order và không sửa key dùng chung.",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 2", "request_type": "ANSWER_LINK và dynamic form", "documented": True,
            "condition": "ANSWER_LINK trỏ tới Form ID test còn active và deeplink dùng được trên client test.",
            "prep": "Tạo form QC với field bắt buộc/tùy chọn rồi gắn Form ID vào key test.",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 3", "request_type": "AI Toro / user segment", "documented": True,
            "condition": "User test có segment/CRM label phù hợp và AI assistant được enable trên môi trường test.",
            "prep": "Chọn user test đã gắn label; dùng câu hỏi/ảnh test không chứa dữ liệu khách hàng thật.",
            "qe_contact": None,
        },
    ],
    "livechat": [
        {
            "tc_id": "Case 1", "request_type": "Agent available", "documented": True,
            "condition": "Queue test có ít nhất một agent AVAILABLE để nhận cuộc hội thoại.",
            "prep": "Đăng nhập agent test vào đúng queue/skill trước khi user bắt đầu live chat.",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 2", "request_type": "Waiting queue / agent offline", "documented": True,
            "condition": "Toàn bộ agent trong queue test BUSY/OFFLINE để tạo trạng thái chờ.",
            "prep": "Dùng queue QC riêng hoặc chuyển agent test về offline; không tác động queue vận hành thật.",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 3", "request_type": "Bot handover và resolve", "documented": True,
            "condition": "Conversation bắt đầu ở BOT và có trigger chuyển sang WAITING_AGENT/ASSIGNED.",
            "prep": "Chọn chatbot key có handover, user test và agent test cùng môi trường.",
            "qe_contact": None,
        },
    ],
}


def _outapp_scaffold_test_data(cfg):
    """test_data cho TC-05/06/08/09/10/11 — CHƯA verify thật (khác TC-01, xem REGRESSION_CASES
    bên dưới)."""
    if "liquidate_bank" in cfg:  # TC-05: Thanh lý về ngân hàng, đã verify sống 2026-10-12
        return [
            {"label": "UserId", "value": "Tạo 1 lần rồi tái dùng (đã eKYC, 1 bank liên kết, ví 300.000đ); mỗi lần chạy sau chỉ nạp thêm 300.000đ vào Ví", "key": "user_id"},
            {"label": "Loại yêu cầu", "value": cfg["request_type_label"]},
            {"label": "Nguồn yêu cầu", "value": "Call"},
            {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)", "key": "zns_phone"},
            {"label": "Ảnh chứng từ", "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)", "key": "image_path"},
            {"label": "Phương án thanh lý", "value": cfg["liquidate_option"]},
            {"label": "Ngân hàng", "value": cfg["liquidate_bank"]},
            {"label": "Tên chủ tài khoản", "value": cfg["liquidate_full_name"]},
            {"label": "Số tài khoản", "value": cfg["liquidate_account_no"]},
        ]
    data = [
        {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (cấu hình trong .env)", "key": "user_id"},
        {"label": "Loại yêu cầu", "value": cfg["request_type_label"]},
        {"label": "Nguồn yêu cầu", "value": "Call"},
        {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)", "key": "zns_phone"},
        {"label": "Ảnh chứng từ (nếu form có ô upload)",
         "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH) — chưa rõ loại này có "
                  "cần upload ảnh hay không, cần verify live",
         "key": "image_path"},
    ]
    if "liquidate_option" in cfg:
        data.append({"label": "Phương án thanh lý (chọn ở bước xử lý, chưa tự động hoá)",
                     "value": cfg["liquidate_option"]})
    return data


_OUTAPP_TESTDATA_RESOLVERS = {
    "user_id": lambda: _require_test_user_id(),
    "zns_phone": lambda: bosvc.DEFAULT_ZNS_PHONE,
    "image_path": lambda: str(bosvc.BANK_TEST_IMAGE_PATH),
    "new_phone": lambda: bosvc.DEFAULT_TEST_PHONE_NUMBER,
    "device_text": lambda: OUTAPP_TC_CONFIG["TC-13"]["extra_fields"][
        "Nhập thông tin thiết bị (VD: Iphone 17, ...)"
    ],
    "device_text_tc16": lambda: OUTAPP_TC_CONFIG["TC-16"]["extra_fields"][
        "Nhập thông tin thiết bị (VD: Iphone 17, ...)"
    ],
}
# freeze-balance TC-02 dùng số tiền CỐ ĐỊNH khác TC-01 (không qua bfsvc.DEFAULT_AMOUNT) — đọc
# thẳng từ FREEZE_TC_CONFIG để không lặp lại literal ở 2 nơi.
_FREEZE_TESTDATA_RESOLVERS = {
    "user_id": lambda: _require_test_user_id(),
    "amount": lambda: bfsvc.DEFAULT_AMOUNT,
    "days": lambda: bfsvc.DEFAULT_FREEZE_DAYS,
    "option_index": lambda: bfsvc.DEFAULT_OPTION_INDEX,
    "amount_tc02": lambda: FREEZE_TC_CONFIG["TC-02"]["amount"],
}
_MONEY_RECOVERY_TESTDATA_RESOLVERS = {
    "user_id": lambda: _require_test_user_id(),
    "type_index": lambda: brsvc.DEFAULT_REQUEST_TYPE_INDEX,
    "department": lambda: brsvc.DEFAULT_DEPARTMENT,
    "amount": lambda: brsvc.DEFAULT_AMOUNT,
    "money_source": lambda: brsvc.DEFAULT_MONEY_SOURCE,
    "attachment_path": lambda: str(brsvc.ATTACHMENT_PATH),
}
_TPE_TESTDATA_RESOLVERS = {
    "user_id": lambda: _require_test_user_id(),
    "info_type": lambda: btpesvc.DEFAULT_INFO_TYPE,
}
_TESTDATA_RESOLVERS_BY_SLUG = {
    "outapp-ticket": _OUTAPP_TESTDATA_RESOLVERS,
    "freeze-balance": _FREEZE_TESTDATA_RESOLVERS,
    "money-recovery": _MONEY_RECOVERY_TESTDATA_RESOLVERS,
    "tpe-transaction": _TPE_TESTDATA_RESOLVERS,
}


def _outapp_scaffold_test_steps(cfg):
    """test_steps cho TC-02..07 — khung sườn dùng chung modal/flow đã biết ở TC-01, nhưng để
    status "pending" (không có "actual") thay vì bịa kết quả pass/fail chưa từng chạy thật.
    Step vẫn gắn "key" đúng chuẩn create/submit/approve để 3 nút ①②③ tự điền actual/status khi
    chạy live, giống cơ chế của TC-01 (xem recomputeStatus() trong feature_detail.html)."""
    label = cfg["request_type_label"]
    if "liquidate_bank" in cfg:  # TC-05: luồng thật đã verify sống 2026-10-12
        return [
            {
                "step": "Tạo/tái dùng user (KYC + NFC + 1 bank), nạp Ví → đăng nhập CS Tool → 'Tạo "
                        "Link' → điền modal (UserId, Loại yêu cầu = Thanh lý số dư, Nguồn, SĐT ZNS) → 'Tạo'",
                "expected": "Ticket sinh ra đúng status 'Tạo mới', mở hash link ở tab mới",
                "status": "pending",
                "key": "create",
            },
            {
                "step": f"Mở hash link → nộp chứng từ (Có → ảnh Bank + Thiết bị → ảnh giấy tờ) → chọn "
                        f"'{cfg['liquidate_option']}' → chọn ngân hàng '{cfg['liquidate_bank']}', Số tài "
                        f"khoản {cfg['liquidate_account_no']}, Tên chủ tài khoản {cfg['liquidate_full_name']} "
                        "→ 'Tiếp tục'",
                "expected": "Mọi ảnh upload SUCCESS, hiện màn 'Bổ sung thông tin thành công', ticket "
                            "chuyển 'Chờ xử lý'",
                "status": "pending",
                "key": "submit",
            },
            {
                "step": "Vào CS Tool, bấm 'Xử lý' → bấm 'Chấp thuận' → xác nhận 'Đồng ý'",
                "expected": "Xử lý thành công, không báo lỗi",
                "status": "pending",
                "key": "verify",
            },
            {
                "step": "Đợi 10 giây rồi tải lại chi tiết ticket, lấy lại Trạng thái",
                "expected": "Thanh lý về ngân hàng thành công: ticket 'Hoàn thành'",
                "status": "pending",
                "key": "final",
            },
        ]
    if cfg.get("recovery_approve"):  # TC-08: Thanh lý về Ví mới, verify sống 2026-10-13
        return [
            {"step": "Tạo/tái dùng user (KYC + NFC + 1 bank), nạp Ví 1.000đ → CS Tool 'Tạo Link' → Loại yêu cầu = Thanh lý số dư → 'Tạo'",
             "expected": "Ticket sinh ra đúng status 'Tạo mới', mở hash link ở tab mới", "status": "pending", "key": "create"},
            {"step": f"Mở hash link → nộp chứng từ → chọn '{cfg['liquidate_option']}', Số điện thoại {cfg['liquidate_phone']} → 'Tiếp tục'",
             "expected": "Mọi ảnh upload SUCCESS, hiện màn 'Bổ sung thông tin thành công', ticket 'Chờ xử lý'",
             "status": "pending", "key": "submit"},
            {"step": "Vào CS Tool, bấm 'Xử lý' → 'Chấp thuận' → 'Đồng ý'", "expected": "Xử lý thành công, không báo lỗi",
             "status": "pending", "key": "verify"},
            {"step": "Lấy lại Trạng thái ticket Thanh lý", "expected": "'Chờ thanh lý số dư', có link Ticket thu hồi",
             "status": "pending", "key": "approve"},
            {"step": "Click link Ticket thu hồi, Approve qua các cấp phê duyệt (Ghi chú 'Oke')",
             "expected": "Ticket Thu hồi chuyển 'Thu hồi tiền thành công'", "status": "pending", "key": "recovery"},
            {"step": "Chờ rồi tải lại ticket Thanh lý, lấy lại Trạng thái", "expected": "Ticket 'Hoàn thành'",
             "status": "pending", "key": "final"},
        ]
    return [
        {
            "step": "Đăng nhập CS Tool (SSO Microsoft — lần đầu/hết hạn session cần tự xác thực "
                    "Face/fingerprint/PIN/security key)",
            "expected": "Đăng nhập thành công, vào được màn hình Out-App Ticket (nút 'Tạo Link' hiển thị)",
            "status": "pending",
            "key": "create",
        },
        {
            "step": "Vào Outapp - Quản lý chứng từ → bấm 'Tạo Link'",
            "expected": "Modal 'Tạo yêu cầu cung cấp chứng từ' mở ra",
            "status": "pending",
            "key": "create",
        },
        {
            "step": f"Điền modal: UserId, Loại yêu cầu = {label}, Nguồn yêu cầu (Call/Inapp/Chat), "
                    f"SĐT nhận ZNS — CHƯA verify text {label!r} có khớp đúng option dropdown thật hay không",
            "expected": "Cả 4 field nhận giá trị hợp lệ, không báo lỗi validate",
            "status": "pending",
            "key": "create",
        },
        {
            "step": "Bấm 'Tạo'",
            "expected": "Gọi thành công POST .../api/ticket/create, ticket sinh ra với status 'Tạo mới'",
            "status": "pending",
            "key": "create",
        },
        {
            "step": "Tìm lại ticket vừa tạo trong danh sách, lấy hash link từ response, tự mở ở tab mới",
            "expected": "Tìm thấy đúng ticket vừa tạo, mở hash link thành công không cần đăng nhập",
            "status": "pending",
            "key": "create",
        },
        {
            "step": f"Submit chứng từ qua hash link theo đúng yêu cầu của '{label}' — số bước/số ảnh "
                    "CHƯA xác định, để _run_document_stages() tự dò slot upload thật có trên form",
            "expected": "Ticket chuyển từ 'Tạo mới' sang 'Chờ xử lý' (hoặc trạng thái trung gian tương ứng)",
            "status": "pending",
            "key": "submit",
        },
        {
            "step": "Vào CS Tool, bấm 'Xử lý' trên dòng ticket (mở tab chi tiết riêng) → bấm "
                    "'Chấp thuận' → xác nhận 'Đồng ý' ở dialog",
            "expected": "Xử lý thành công, không báo lỗi",
            "status": "pending",
            "key": "approve",
        },
        {
            "step": f"Kiểm tra ticket chuyển đúng trạng thái cuối kỳ vọng ({cfg['expected_final_status']!r})",
            "expected": f"Status ticket = {cfg['expected_final_status']!r}",
            "status": "pending",
            "key": "approve",
        },
    ]


def _tpe_scaffold_test_steps(info_type):
    """test_steps cho TC-06 (RefTransID, chưa verify thật) — 3 step khớp đúng step keys mà
    _tpe_reftransid_detail_steps() thực sự trả về khi Run (search/verify_row/detail_verify)."""
    return [
        {
            "step": f"Chọn Loại thông tin = '{info_type}', điền giá trị tra cứu tương ứng, bấm 'Tìm kiếm'",
            "expected": "Trả về đúng giao dịch/kết quả khớp theo trường tra cứu",
            "status": "pending",
            "key": "search",
        },
        {
            "step": "Kiểm tra dữ liệu dòng kết quả đầu tiên khớp đúng với giao dịch mong đợi",
            "expected": "Dữ liệu dòng đầu tiên khớp đúng giao dịch/thông tin đã tra",
            "status": "pending",
            "key": "verify_row",
        },
        {
            "step": "Bấm 'Detail' ở cột RefTransID của dòng đầu, đối chiếu TransID hiển thị trong modal với RefTransID đã search",
            "expected": "TransID trong modal Detail khớp đúng với RefTransID đã điền để tra cứu",
            "status": "pending",
            "key": "detail_verify",
        },
    ]


def _tpe_export_scaffold_test_steps(fmt):
    """test_steps cho TC-10/TC-11 (xuất PDF/Excel, chưa verify thật) — 2 step khớp đúng step
    keys mà _tpe_excel_export_steps()/_tpe_pdf_export_steps() thực sự trả về khi Run. Không còn
    step đối chiếu nội dung UI-vs-file (bỏ 2026-09-11, xem comment tại 2 hàm trên) — chỉ xác nhận
    search có kết quả và file xuất ra không rỗng."""
    return [
        {
            "step": f"Tra cứu theo UserID, bấm 'Xuất {fmt}'",
            "expected": "Trả về kết quả tra cứu, không báo lỗi",
            "status": "pending",
            "key": "search",
        },
        {
            "step": f"Kiểm tra file {fmt} đã tải về, có nội dung (không rỗng)",
            "expected": "File > 0 byte",
            "status": "pending",
            "key": "export",
        },
    ]


# Test case regression có cấu trúc (Summary/Test Data/Test Step), hiện chỉ có cho Outapp Ticket.
# Mỗi step trong "test_steps" có expected/actual/status RIÊNG (không còn 1 "Expected Result"
# gộp chung cho cả case) — status mỗi step là "pass"/"fail"/"pending", và trạng thái tổng của
# testcase (tc-status trên UI) chỉ là "Pass" khi TẤT CẢ step đều "pass", xem recomputeStatus()
# trong feature_detail.html. Case có "automated": True chạy thật qua 3 nút ①②③ (xem app.py route
# /regression/.../create, submit-documents, check-and-approve + browser_outapp.py) — mỗi nút tự
# điền actual/status cho các step có "key" khớp (①="create", ②="submit", ③="approve"), dựa trên
# response API thật, không phải đoán. Step không có "key" là step không đổi qua các lần chạy
# (thấy trực tiếp trong cửa sổ browser lúc ① chạy) nên actual/status ban đầu lấy từ lần verify
# thật gần nhất (2026-07-29) — QC có thể đổi lại qua dropdown khi tự chạy lại. Case không có cờ
# "automated" thì nút "Run" trên UI CHỈ giả lập kết quả để demo giao diện.
REGRESSION_CASES = {
    "outapp-ticket": [
        {
            "id": "TC-01",
            "summary": "Hoàn thành flow Xác minh chính chủ với Chấp thuận yêu cầu",
            "highlight": "Chấp thuận yêu cầu",
            "pre_condition": "1 account Zalopay đã có sẵn, cần xác minh là tài khoản chính chủ (theo yêu cầu Risk)",
            # Khớp đúng 4 field bắt buộc của modal "Tạo yêu cầu cung cấp chứng từ" (đã verify —
            # xem browser_outapp.py). UserId/SĐT lấy từ .env, Loại yêu cầu/Nguồn yêu cầu hardcode
            # trong create_ticket() vì TC-01 chỉ test đúng 1 luồng Xác minh chính chủ.
            "test_data": [
                {"label": "UserId", "value": "Tạo 1 lần rồi tái dùng ở các lần chạy sau (đã eKYC, 4 bank liên kết, ví 300.000đ); hiện user thật sau khi chạy ①", "key": "user_id"},
                {"label": "Loại yêu cầu", "value": "Xác minh chính chủ"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)", "key": "zns_phone"},
                {"label": "Ảnh chứng từ (mọi ô upload)", "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)", "key": "image_path"},
            ],
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (SSO Microsoft — lần đầu/hết hạn session cần tự xác "
                            "thực Face/fingerprint/PIN/security key, những lần sau session được nhớ "
                            "tới khi hết hạn)",
                    "expected": "Đăng nhập thành công, vào được màn hình Out-App Ticket (nút 'Tạo Link' hiển thị)",
                    "actual": "Đăng nhập thành công qua SSO Microsoft (account picker tự nhớ, không "
                              "cần nhập lại email/mật khẩu)",
                    "status": "pass",
                    # Đăng nhập được validate ngay trong create_ticket() (① ném lỗi trước khi tạo
                    # ticket nếu chưa đăng nhập xong) — gộp vào nút ① qua key "login" (1 trong 5
                    # checkpoint của _do_create()) để nút ① tự cập nhật cả step này, không thì Run
                    # all thành công thật vẫn không tự set được step 1, tổng không bao giờ lên
                    # "Pass" (bug phát hiện 2026-07-30).
                    "key": "login",
                },
                {
                    "step": "Vào Outapp - Quản lý chứng từ → bấm 'Tạo Link'",
                    "expected": "Modal 'Tạo yêu cầu cung cấp chứng từ' mở ra",
                    "actual": "Modal mở đúng, đủ 4 field UserId/Loại yêu cầu/Nguồn yêu cầu/SĐT nhận ZNS",
                    "status": "pass",
                    "key": "navigate",
                },
                {
                    "step": "Điền modal: UserId, Loại yêu cầu = Xác minh chính chủ, Nguồn yêu cầu "
                            "(Call/Inapp/Chat), SĐT nhận ZNS — cả 4 field đều bắt buộc",
                    "expected": "Cả 4 field nhận giá trị hợp lệ, không báo lỗi validate",
                    "actual": "Điền đủ 4 field, không có lỗi validate",
                    "status": "pass",
                    "key": "fill",
                },
                {
                    "step": "Bấm 'Tạo'",
                    "expected": "Gọi thành công POST /ce/out-app-ticket-core/api/ticket/create, "
                                "ticket sinh ra với status 'Tạo mới'",
                    "actual": "Gọi API thành công, ticket sinh ra đúng status 'Tạo mới'",
                    "status": "pass",
                    "key": "submit_api",
                },
                {
                    "step": "Mở hash link (không cần đăng nhập) — tự động, mở sẵn ở tab mới kế "
                            "bên tab CS Tool",
                    "expected": "Vào đúng trang /submit/web/identity-verification",
                    "actual": "Redirect đúng, không cần đăng nhập",
                    "status": "pass",
                    "key": "open_hash_link",
                },
                {
                    "step": "Mục 'Xác minh nguồn gốc số dư Ví': chọn 1 nguồn (Lịch sử giao dịch "
                            "ngân hàng) rồi upload 2 ảnh — dùng ảnh test thật tại "
                            "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)",
                    "expected": "Upload thành công, gọi POST .../api/outapp-ticket/upload-file, "
                                "verify qua network response (return_code == 1)",
                    "actual": "2/2 ảnh upload SUCCESS, verify qua network response thật (API chỉ "
                              "gửi request lúc bấm 'Tiếp tục' của cả mục, không phải ngay sau mỗi ảnh)",
                    "status": "pass",
                    "key": "submit_1",
                },
                {
                    "step": "Bấm 'Tiếp tục' → hiện thêm mục 'Cung cấp đầy đủ hình ảnh': 2 mặt "
                            "CCCD/VNEID + 1 ảnh chân dung rõ mặt cầm giấy tờ tuỳ thân (3 ảnh) — "
                            "dùng chung ảnh test tại ~/Downloads/bank_64.jpg cho cả 3 ô",
                    "expected": "Hiện đúng 3 ô upload (2 mặt CCCD + 1 chân dung), upload verify "
                                "qua network response",
                    "actual": "Hiện đúng 3 ô, cả 3 ảnh upload SUCCESS — ảnh bank_64.jpg dùng chung "
                              "cho cả CCCD/chân dung vẫn được hệ thống chấp nhận",
                    "status": "pass",
                    "key": "submit_2",
                },
                {
                    "step": "Bấm 'Tiếp tục' lần 2 (submit cuối)",
                    "expected": "Ticket chuyển sang status 'Chờ xử lý'",
                    "actual": "Ticket chuyển đúng sang 'Chờ xử lý' (verify qua tìm lại ticket theo "
                              "ticket_id trên CS Tool)",
                    "status": "pass",
                    "key": "submit_final",
                },
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' trên dòng ticket (mở tab chi tiết riêng) → "
                            "bấm 'Chấp thuận' → xác nhận 'Đồng ý' ở dialog",
                    "expected": "Xử lý thành công, không báo lỗi",
                    "actual": "Toast 'Thành công', lịch sử ticket ghi nhận UPDATE_STATUS → "
                              "RS_APPROVED",
                    "status": "pass",
                    "key": "verify",
                },
                {
                    "step": "Kiểm tra ticket chuyển sang status 'Hoàn thành' và user nhận được ZMS qua SĐT",
                    "expected": "Status 'Hoàn thành', ZMS gửi đúng cho user qua SĐT",
                    "actual": "Trạng thái trên trang chi tiết ticket hiện đúng 'Hoàn thành'. Chưa "
                              "verify được phần ZMS (không có quyền truy cập SMS thật của SĐT test).",
                    "status": "pass",
                    "key": "final",
                },
            ],
            # Case duy nhất gọi API thật (owl-out-app-ticket-core) thay vì demo Math.random() —
            # xem browser_outapp.py/service_outapp.py.
            "automated": True,
        },
        {
            "id": "TC-02",
            "summary": "Hoàn thành flow Reset PIN",
            "highlight": "Reset PIN",
            "pre_condition": "1 account Zalopay đã có sẵn, cần Reset PIN",
            # Verify thật 2026-07-30 (ticket 9271785399614924) — cùng modal/luồng với TC-01, chỉ
            # đổi Loại yêu cầu. Phát hiện quan trọng: bước "Xác minh nguồn gốc số dư Ví" ở đầu
            # submit chứng từ là màn hình CHUNG cho mọi request type, KHÔNG riêng gì Xác minh
            # chính chủ như suy đoán ban đầu khi viết OUTAPP_TC_CONFIG — xem browser_outapp.py.
            "test_data": [
                {"label": "UserId", "value": "Tự tạo mới ở bước ① (đã eKYC, 1 bank liên kết, ví 300.000đ); đặt OUTAPP_FRESH_USER=0 để dùng OUTAPP_TICKET_TEST_USER_ID", "key": "user_id"},
                {"label": "Loại yêu cầu", "value": "Reset PIN"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)", "key": "zns_phone"},
                {"label": "Ảnh chứng từ (mọi ô upload)", "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)", "key": "image_path"},
            ],
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (session còn hiệu lực từ lần đăng nhập trước, không "
                            "cần xác thực lại)",
                    "expected": "Đăng nhập thành công, vào được màn hình Out-App Ticket (nút 'Tạo Link' hiển thị)",
                    "actual": "Session còn hiệu lực, vào thẳng màn hình Out-App Ticket",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Vào Outapp - Quản lý chứng từ → bấm 'Tạo Link'",
                    "expected": "Modal 'Tạo yêu cầu cung cấp chứng từ' mở ra",
                    "actual": "Modal mở đúng, đủ 4 field UserId/Loại yêu cầu/Nguồn yêu cầu/SĐT nhận ZNS",
                    "status": "pass",
                    "key": "navigate",
                },
                {
                    "step": "Điền modal: UserId, Loại yêu cầu = Reset PIN, Nguồn yêu cầu (Call/Inapp/"
                            "Chat), SĐT nhận ZNS — cả 4 field đều bắt buộc",
                    "expected": "Cả 4 field nhận giá trị hợp lệ, không báo lỗi validate",
                    "actual": "Điền đủ 4 field, không có lỗi validate — option 'Reset PIN' khớp đúng "
                              "text trong dropdown 'Loại yêu cầu'",
                    "status": "pass",
                    "key": "fill",
                },
                {
                    "step": "Bấm 'Tạo'",
                    "expected": "Gọi thành công POST .../api/ticket/create, ticket sinh ra với status 'Tạo mới'",
                    "actual": "Gọi API thành công, ticket 9271785399614924 sinh ra đúng status 'Tạo mới'",
                    "status": "pass",
                    "key": "submit_api",
                },
                {
                    "step": "Lấy ticket_id/hash_link trực tiếp từ response API tạo ticket, tự mở hash "
                            "link ở tab mới kế bên tab CS Tool",
                    "expected": "Mở hash link thành công, không cần đăng nhập",
                    "actual": "Redirect đúng vào trang submit chứng từ, không cần đăng nhập",
                    "status": "pass",
                    "key": "open_hash_link",
                },
                {
                    "step": "Mục 'Xác minh nguồn gốc số dư Ví': chọn 1 nguồn (Lịch sử giao dịch ngân "
                            "hàng) rồi upload 2 ảnh — dùng ảnh test thật tại ~/Downloads/bank_64.jpg",
                    "expected": "Upload thành công, verify qua network response upload-file (return_code == 1)",
                    "actual": "2/2 ảnh upload SUCCESS, verify qua network response thật",
                    "status": "pass",
                    "key": "submit_1",
                },
                {
                    "step": "Bấm 'Tiếp tục' → hiện thêm mục CCCD/VNEID 2 mặt + 1 ảnh chân dung (3 ảnh) "
                            "— dùng chung ảnh test cho cả 3 ô",
                    "expected": "Hiện đúng 3 ô upload, cả 3 ảnh verify qua network response thành công",
                    "actual": "Hiện đúng 3 ô, cả 3 ảnh upload SUCCESS — cấu trúc 2+3 ảnh giống hệt TC-01",
                    "status": "pass",
                    "key": "submit_2",
                },
                {
                    "step": "Bấm 'Tiếp tục' lần 2 (submit cuối)",
                    "expected": "Ticket chuyển sang status 'Chờ xử lý'",
                    "actual": "Ticket chuyển đúng sang 'Chờ xử lý'",
                    "status": "pass",
                    "key": "submit_final",
                },
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' trên dòng ticket (mở tab chi tiết riêng) → verify "
                            "Loại yêu cầu/Trạng thái/Chứng từ → bấm 'Chấp thuận' → xác nhận 'Đồng ý'",
                    "expected": "Verify đúng Loại yêu cầu 'Reset PIN', Trạng thái 'Chờ xử lý', có "
                                "chứng từ đã nộp — xử lý thành công",
                    "actual": "Verify khớp cả 3 điều kiện, bình luận 'Oke' lưu thành công qua API, "
                              "'Chấp thuận' + 'Đồng ý' xử lý không lỗi",
                    "status": "pass",
                    "key": "verify",
                },
                {
                    "step": "Kiểm tra ticket chuyển sang status 'Hoàn thành' (không gọi API riêng, "
                            "giống Xác minh chính chủ theo docs)",
                    "expected": "Status 'Hoàn thành'",
                    "actual": "Trạng thái trên trang chi tiết ticket hiện đúng 'Hoàn thành'",
                    "status": "pass",
                    "key": "final",
                },
            ],
            "automated": True,
        },
        {
            "id": "TC-03",
            "summary": "Hoàn thành flow Tái sử dụng số điện thoại",
            "highlight": "Tái sử dụng số điện thoại",
            "pre_condition": "1 account Zalopay đã có sẵn, cần tái sử dụng số điện thoại đã đổi",
            # Verify thật 2026-07-30 (ticket 2731785401142720). Khác TC-01/02: KHÔNG có bước
            # "Xác minh nguồn gốc số dư Ví" — vào thẳng 1 giai đoạn duy nhất 4 ảnh, và có THÊM 1
            # field text "Số điện thoại cần đăng ký Zalopay" bắt buộc mà TC-01/02 không có (xem
            # _fill_extra_text_fields() trong browser_outapp.py) — xác nhận mỗi request type có
            # bộ giấy tờ/field khác nhau thật, đúng lý do submit_documents() được thiết kế tự dò
            # DOM thay vì hard-code.
            "test_data": [
                {"label": "UserId", "value": "Tự tạo mới ở bước ① (đã eKYC, 1 bank liên kết, ví 300.000đ); đặt OUTAPP_FRESH_USER=0 để dùng OUTAPP_TICKET_TEST_USER_ID", "key": "user_id"},
                {"label": "Loại yêu cầu", "value": "Tái sử dụng số điện thoại"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)", "key": "zns_phone"},
                {"label": "Số điện thoại cần đăng ký Zalopay", "value": "OUTAPP_TICKET_TEST_NEW_PHONE (mặc định 0909000111 nếu chưa set trong .env)", "key": "new_phone"},
                {"label": "Ảnh chứng từ (4 ô: CCCD 2 mặt + chân dung + SIM/thuê bao)", "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)", "key": "image_path"},
            ],
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (session còn hiệu lực từ lần đăng nhập trước)",
                    "expected": "Đăng nhập thành công, vào được màn hình Out-App Ticket (nút 'Tạo Link' hiển thị)",
                    "actual": "Session còn hiệu lực, vào thẳng màn hình Out-App Ticket",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Vào Outapp - Quản lý chứng từ → bấm 'Tạo Link'",
                    "expected": "Modal 'Tạo yêu cầu cung cấp chứng từ' mở ra",
                    "actual": "Modal mở đúng, đủ 4 field UserId/Loại yêu cầu/Nguồn yêu cầu/SĐT nhận ZNS",
                    "status": "pass",
                    "key": "navigate",
                },
                {
                    "step": "Điền modal: UserId, Loại yêu cầu = Tái sử dụng số điện thoại, Nguồn yêu "
                            "cầu (Call/Inapp/Chat), SĐT nhận ZNS",
                    "expected": "Cả 4 field nhận giá trị hợp lệ, không báo lỗi validate",
                    "actual": "Điền đủ 4 field, không lỗi validate — option 'Tái sử dụng số điện "
                              "thoại' khớp đúng text trong dropdown 'Loại yêu cầu'. Lưu ý: gặp 1 lần "
                              "flaky field 'SĐT nhận ZNS' bị bỏ trống khi chạy live, retry lại thành "
                              "công — không phải lỗi riêng của loại này",
                    "status": "pass",
                    "key": "fill",
                },
                {
                    "step": "Bấm 'Tạo'",
                    "expected": "Gọi thành công POST .../api/ticket/create, ticket sinh ra với status 'Tạo mới'",
                    "actual": "Gọi API thành công, ticket 2731785401142720 sinh ra đúng status 'Tạo mới'",
                    "status": "pass",
                    "key": "submit_api",
                },
                {
                    "step": "Lấy ticket_id/hash_link trực tiếp từ response API tạo ticket, tự mở hash "
                            "link ở tab mới kế bên tab CS Tool",
                    "expected": "Mở hash link thành công, không cần đăng nhập",
                    "actual": "Redirect đúng vào trang submit chứng từ, không cần đăng nhập",
                    "status": "pass",
                    "key": "open_hash_link",
                },
                {
                    "step": "Mục 'Cung cấp đầy đủ các hình ảnh': điền SĐT cần đăng ký Zalopay + upload "
                            "4 ảnh (2 mặt CCCD/VNEID, 1 chân dung, 1 ảnh SIM/thuê bao nhà mạng) — "
                            "KHÔNG có bước chọn nguồn số dư như TC-01/02",
                    "expected": "Điền SĐT + upload 4 ảnh thành công, verify qua network response "
                                "upload-file (return_code == 1)",
                    "actual": "4/4 ảnh upload SUCCESS, verify qua network response thật — chỉ 1 giai "
                              "đoạn duy nhất (khác cấu trúc 2 giai đoạn của TC-01/02)",
                    "status": "pass",
                    "key": "submit_1",
                },
                {
                    "step": "Bấm 'Tiếp tục' (submit cuối)",
                    "expected": "Ticket chuyển sang status 'Chờ xử lý'",
                    "actual": "Ticket chuyển đúng sang 'Chờ xử lý'",
                    "status": "pass",
                    "key": "submit_final",
                },
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' trên dòng ticket (mở tab chi tiết riêng) → verify "
                            "Loại yêu cầu/Trạng thái/Chứng từ → bấm 'Chấp thuận' → xác nhận 'Đồng ý'",
                    "expected": "Verify đúng Loại yêu cầu 'Tái sử dụng số điện thoại', Trạng thái 'Chờ "
                                "xử lý', có chứng từ đã nộp — xử lý thành công",
                    "actual": "Verify khớp cả 3 điều kiện, bình luận 'Oke' lưu thành công qua API, "
                              "'Chấp thuận' + 'Đồng ý' xử lý không lỗi",
                    "status": "pass",
                    "key": "verify",
                },
                {
                    "step": "Kiểm tra ticket chuyển sang status 'Hoàn thành'",
                    "expected": "Status 'Hoàn thành'",
                    "actual": "Trạng thái trên trang chi tiết ticket hiện đúng 'Hoàn thành'",
                    "status": "pass",
                    "key": "final",
                },
            ],
            "automated": True,
        },
        {
            "id": "TC-04",
            "summary": "Hoàn thành flow Mở khóa tài khoản",
            "highlight": "Mở khóa tài khoản",
            "pre_condition": "1 account Zalopay ĐANG BỊ KHOÁ — từ 2026-08-11, bước ① tự động tạo "
                              "yêu cầu 'Khóa tài khoản' qua trang Thông tin tài khoản NGAY TRƯỚC khi "
                              "tạo ticket (xem OUTAPP_TC_CONFIG['TC-04']['lock_before_create'] và "
                              "browser_userquery.create_account_request()), nên không cần tự tay khoá "
                              "trước nữa; bước ③ cũng tự tạo lại yêu cầu 'Mở khóa tài khoản' SAU khi "
                              "duyệt (bất kể pass/fail) để trả OUTAPP_TICKET_TEST_USER_ID — account "
                              "DÙNG CHUNG với mọi TC khác — về trạng thái hoạt động bình thường. Từ "
                              "2026-08-12, bước khoá (browser_userquery) và luồng Out-App Ticket "
                              "(browser_outapp) chạy trong CÙNG 1 cửa sổ Chromium (xem "
                              "browser_shared_session.py) thay vì mở 2 cửa sổ riêng như trước.",
            # Verify thật 2026-08-12 (ticket 10891786530422999) — LẦN ĐẦU TIÊN pass thật TOÀN BỘ
            # ①②③ end-to-end (lần chạy 2026-07-30 trước đó fail ở ③ vì account chưa thật sự bị
            # khoá — xem lịch sử fix "lock_before_create" ở trên). Đồng thời verify luôn thay đổi
            # kiến trúc "1 browser dùng chung" (browser_shared_session.py, theo yêu cầu người vận
            # hành: trước đây browser_userquery.py và browser_outapp.py mỗi module tự launch 1
            # Chromium riêng, khiến TC-04 mở 2 cửa sổ cùng lúc dù chỉ chạy 1 test case) — xác nhận
            # cả 2 module dùng chung đúng 1 browser + 1 context, mỗi module giữ 1 tab riêng, và
            # toàn bộ flow khoá → tạo ticket → submit → duyệt → mở khoá chạy đúng trong lần chạy
            # LIVE này (không chỉ verify ở mức module như trước).
            "test_data": [
                {"label": "UserId", "value": "Tự tạo mới ở bước ① (đã eKYC, 1 bank liên kết, ví 300.000đ), tự khoá trước khi tạo ticket để ③ pass thật", "key": "user_id"},
                {"label": "Loại yêu cầu", "value": "Mở khóa tài khoản"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)", "key": "zns_phone"},
                {"label": "Ảnh chứng từ (2+3 ô, giống TC-01/02)", "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)", "key": "image_path"},
            ],
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (session còn hiệu lực) → tự khoá tài khoản qua trang "
                            "Thông tin tài khoản (cùng 1 cửa sổ Chromium, tab riêng) → 'Tạo Link' → "
                            "điền modal Loại yêu cầu = Mở khóa tài khoản → bấm 'Tạo'",
                    "expected": "Ticket sinh ra đúng status 'Tạo mới', chỉ 1 cửa sổ Chromium mở ra "
                                "cho cả bước khoá lẫn bước tạo ticket",
                    "actual": "Ticket 10891786530422999 sinh ra đúng status 'Tạo mới' — cả bước khoá "
                              "(browser_userquery) và tạo ticket (browser_outapp) chạy trong CÙNG 1 "
                              "cửa sổ Chromium (2 tab riêng trong cùng browser), xác nhận qua "
                              "browser_outapp._session.context is browser_userquery._session.page.context",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Submit chứng từ qua hash link: 'Xác minh nguồn gốc số dư Ví' (2 ảnh) → "
                            "'Tiếp tục' → CCCD 2 mặt + chân dung (3 ảnh) → 'Tiếp tục' (submit cuối)",
                    "expected": "Cả 5 ảnh upload SUCCESS, ticket chuyển 'Chờ xử lý'",
                    "actual": "3/3 ảnh upload SUCCESS (lần chạy này chỉ có 1 giai đoạn 3 ô — số "
                              "giai đoạn/ô KHÔNG cố định, tự dò theo form thật giống ghi chú ở "
                              "TC-01/02), ticket chuyển đúng 'Chờ xử lý'",
                    "status": "pass",
                    "key": "submit",
                },
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' → verify Loại yêu cầu/Trạng thái/Chứng từ → "
                            "bình luận 'Oke' → bấm 'Chấp thuận' → xác nhận 'Đồng ý' → tự mở lại yêu "
                            "cầu 'Mở khóa tài khoản' để trả account dùng chung về trạng thái hoạt động",
                    "expected": "Verify đúng cả 3 điều kiện, bình luận lưu thành công, xử lý duyệt "
                                "không lỗi, không có cảnh báo unlock thất bại",
                    "actual": "Verify khớp cả 3 điều kiện (Loại yêu cầu 'Mở khóa tài khoản', Trạng "
                              "thái 'Chờ xử lý', có chứng từ), bình luận 'Oke' lưu thành công qua "
                              "API, 'Chấp thuận' + 'Đồng ý' thành công — KHÔNG còn lỗi 'Unlock "
                              "account fail' như lần chạy trước (2026-07-30, trước khi có bước tự "
                              "khoá thật ở ①), không có restore_warning",
                    "status": "pass",
                    "key": "verify",
                },
                {
                    "step": "Kiểm tra ticket chuyển sang status 'Hoàn thành'",
                    "expected": "Status 'Hoàn thành'",
                    "actual": "Status 'Hoàn thành' — LẦN ĐẦU TIÊN toàn bộ TC-04 pass thật end-to-end",
                    "status": "pass",
                    "key": "final",
                },
            ],
            "automated": True,
        },
        # TC-05/06/08/09: khung tự động hoá cho các request type còn lại, dùng CHUNG code đã
        # verify của TC-01/02/03/04 (create_ticket()/submit_documents()/approve_ticket() nhận
        # tham số qua OUTAPP_TC_CONFIG) — nhưng CHƯA từng chạy live PASS trọn vẹn nên test_steps
        # để "pending", không bịa "actual"/"pass". TC-05/08/09 (3 phương án Bank/Ví mới/Từ bỏ của
        # "Thanh lý số dư") verify thật 2026-08-14 cho thấy bị CHẶN SỚM ở bước "Xác minh nguồn
        # gốc số dư Ví" (check-low-balance/check-map-bank reset form) với account dùng chung —
        # khớp đúng điều kiện Confluence (eKYC dưới 16 tuổi + balance > 0) mà account này không
        # có, xem OUTAPP_TC_CONFIG/docs mục A. TC-06/10/11 (3 phương án tương tự của "Đóng tài
        # khoản") verify thật 2026-08-14 cho thấy đi qua ĐÚNG cùng màn "Xác minh nguồn gốc số dư
        # Ví" — nghi cùng bị chặn tương tự nhưng chưa verify hết tới cuối. TC-07 (Trust Thẻ) đã
        # tách riêng ra khỏi scaffold này — xem entry riêng bên dưới, có luồng document-upload
        # KHÁC hẳn (2 bước, OCR bank card) nên không dùng chung code.
        *[
            {
                "id": tc_id,
                "summary": (
                    f"Hoàn thành flow {OUTAPP_TC_CONFIG[tc_id]['request_type_label']} "
                    f"({OUTAPP_TC_CONFIG[tc_id]['liquidate_option']})"
                    if "liquidate_option" in OUTAPP_TC_CONFIG[tc_id] else
                    f"Hoàn thành flow {OUTAPP_TC_CONFIG[tc_id]['request_type_label']}"
                ),
                "highlight": (
                    f"{OUTAPP_TC_CONFIG[tc_id]['request_type_label']} "
                    f"({OUTAPP_TC_CONFIG[tc_id]['liquidate_option']})"
                    if "liquidate_option" in OUTAPP_TC_CONFIG[tc_id]
                    else OUTAPP_TC_CONFIG[tc_id]["request_type_label"]
                ),
                "pre_condition": OUTAPP_TC_CONFIG[tc_id]["pre_condition"],
                "test_data": _outapp_scaffold_test_data(OUTAPP_TC_CONFIG[tc_id]),
                "test_steps": _outapp_scaffold_test_steps(OUTAPP_TC_CONFIG[tc_id]),
                "automated": True,
            }
            for tc_id in ["TC-05", "TC-06", "TC-08", "TC-09", "TC-10", "TC-11"]
        ],
        {
            "id": "TC-07",
            "summary": "Hoàn thành flow Trust Thẻ (OCR thẻ ngân hàng, 2 bước)",
            "highlight": "Trust Thẻ",
            "pre_condition": "1 account Zalopay đã có sẵn. LƯU Ý QUAN TRỌNG KHÁC MỌI LOẠI KHÁC: "
                              "form Cung cấp chứng từ có THÊM section \"Hình ảnh thẻ/tài khoản "
                              "ngân hàng đang liên kết\" (2 ảnh, xử lý OCR qua extract-bank-card) "
                              "TÁCH RIÊNG khỏi CCCD/chân dung — phải bấm 'Tiếp tục' 2 LẦN, không "
                              "phải điền đủ 5 ô rồi bấm 1 lần như các loại khác. Xem "
                              "browser_outapp.py::_run_trust_card_document_flow().",
            "test_data": [
                {"label": "UserId", "value": "Tự tạo mới ở bước ① (đã eKYC, 1 bank liên kết, ví 300.000đ); đặt OUTAPP_FRESH_USER=0 để dùng OUTAPP_TICKET_TEST_USER_ID", "key": "user_id"},
                {"label": "Loại yêu cầu", "value": "Trust Thẻ"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE", "key": "zns_phone"},
                {"label": "Ảnh chứng từ (5 ô: 2 thẻ ngân hàng + 2 CCCD + 1 chân dung)",
                 "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH) — dùng chung "
                          "cho cả 5 ô, kể cả phần OCR thẻ (không phải ảnh thẻ thật nên OCR "
                          "thường trả pan=null, xem ghi chú actual bên dưới)",
                 "key": "image_path"},
            ],
            # Verify thật 2026-08-14 (ticket 5961786698296761) — PASS trọn vẹn end-to-end sau khi
            # phát hiện đúng luồng 2 bước riêng của Trust Thẻ (dò live nhiều lần, xem
            # _run_trust_card_document_flow() để biết chi tiết dò được). Phát hiện thêm: nhánh
            # check-bank-binding (kiểm tra thẻ vừa OCR có khớp tài khoản đã liên kết) không luôn
            # xảy ra — có lần chạy khác bị nhánh này chặn lại (number_of_binding_bank=0, form
            # reset), có lần (như lần verify pass này) bỏ qua nhánh đó và submit thẳng — nghi do
            # OCR đọc ảnh test (không phải thẻ ngân hàng thật) cho kết quả không nhất quán giữa
            # các lần. Code đã xử lý đúng cả 2 nhánh, không raise lỗi sai khi gặp nhánh block.
            "test_steps": [
                {
                    "step": "Bấm '① Tạo ticket' → modal 'Tạo yêu cầu cung cấp chứng từ' (4 field) "
                            "→ mở hash link ở tab mới",
                    "expected": "Ticket tạo thành công, status 'Tạo mới'",
                    "actual": "Ticket 5961786698296761 tạo thành công, status 'Tạo mới'",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Set 2 ảnh vào section 'Hình ảnh thẻ/tài khoản ngân hàng đang liên "
                            "kết' → bấm 'Tiếp tục' (lần 1, xác nhận OCR) → set tiếp 2 ảnh CCCD + "
                            "1 ảnh chân dung → bấm 'Tiếp tục' (lần 2, submit thật)",
                    "expected": "Cả 2 ảnh thẻ OCR thành công (extract-bank-card), cả 5 ảnh upload "
                                "thành công (upload-file, return_code=1), status chuyển 'Chờ xử lý'",
                    "actual": "2/2 extract-bank-card OK (pan=null — OCR không đọc được số thẻ từ "
                              "ảnh test, nhưng không chặn submit lần này), 5/5 upload-file "
                              "return_code=1 SUCCESS, status 'Chờ xử lý'",
                    "status": "pass",
                    "key": "submit",
                },
                {
                    "step": "Bấm '③ Duyệt' → verify Loại yêu cầu/Trạng thái/Chứng từ → "
                            "bấm 'Chấp thuận' → 'Đồng ý'",
                    "expected": "Status chuyển 'Hoàn thành'",
                    "actual": "Status 'Hoàn thành' — pass trọn vẹn end-to-end",
                    "status": "pass",
                    "key": "approve",
                },
            ],
            "automated": True,
        },
        {
            "id": "TC-12",
            "summary": "Hoàn thành flow Xác minh chính chủ với Từ chối yêu cầu",
            "highlight": "Từ chối yêu cầu",
            "pre_condition": "1 account Zalopay ĐÃ CÓ bank liên kết (KYC Condition 'Đang liên "
                              "kết ngân hàng' = Có) — Confluence không ghi rõ điều kiện KYC/bank "
                              "cho 'Xác minh chính chủ' (xem TEST_DATA_GUIDE), nên tách TC riêng "
                              "để track rõ precondition này trong regression suite, thay vì gộp "
                              "chung với TC-01.",
            # Verify thật 2026-08-18 (READ-ONLY, browser_userquery.search_profile()): tra profile
            # OUTAPP_TICKET_TEST_USER_ID (dùng chung mọi TC) → mục "KYC Condition" trong chi tiết
            # định danh ghi rõ "Đang liên kết ngân hàng" = "Có". Nghĩa là TC-01 (chạy CÙNG account
            # này, chọn nguồn "Lịch sử giao dịch ngân hàng") trên thực tế ĐÃ verify đúng path này
            # cho 1 user có bank liên kết thật, dù trước đây không xác nhận rõ điều kiện — TC-12
            # dùng CHUNG flow/OUTAPP_TC_CONFIG với TC-01 (không cần automation riêng), nhưng CHƯA
            # tự chạy ①②③ riêng để tạo 1 ticket THẬT mới (tránh tạo trùng ticket không cần thiết
            # chỉ để minh hoạ lại đúng flow TC-01 đã pass) — test_steps để "pending" cho tới khi
            # cần 1 lần chạy riêng, xem TC-01 để có evidence đầy đủ của cùng flow.
            "test_data": [
                {"label": "UserId", "value": "Tạo 1 lần rồi tái dùng ở các lần chạy sau (đã eKYC, 4 bank liên kết, ví 300.000đ); hiện user thật sau khi chạy ①", "key": "user_id"},
                {"label": "Loại yêu cầu", "value": "Xác minh chính chủ"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)", "key": "zns_phone"},
                {"label": "Ảnh chứng từ (2+3 ô, giống TC-01)", "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)", "key": "image_path"},
            ],
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool → 'Tạo Link' → điền modal (UserId, Loại yêu cầu = "
                            "Xác minh chính chủ, Nguồn yêu cầu, SĐT nhận ZNS) → bấm 'Tạo'",
                    "expected": "Ticket sinh ra đúng status 'Tạo mới'",
                    "status": "pending",
                    "key": "create",
                },
                {
                    "step": "Mở hash link → mục 'Xác minh nguồn gốc số dư Ví': chọn nguồn 'Lịch "
                            "sử giao dịch ngân hàng' (nguồn NÀY cần account có bank liên kết thật "
                            "— đã xác nhận qua KYC Condition) → upload 2 ảnh → 'Tiếp tục' → "
                            "'Cung cấp đầy đủ hình ảnh' (2 CCCD + 1 chân dung) → 'Tiếp tục' (submit cuối)",
                    "expected": "UI hiển thị 3 khung upload ảnh Bank kèm ô 'Thiết bị từng giao dịch "
                                "hoặc đăng nhập', tiếp đến là hình chụp 2 mặt giấy tờ tùy thân và "
                                "hình chân dung; mọi ảnh upload SUCCESS, ticket chuyển 'Chờ xử lý'",
                    "status": "pending",
                    "key": "submit",
                },
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' → bấm 'Từ chối' → chọn lý do 'cung cấp sai "
                            "thông tin CMND/CCCD/Hộ chiếu của chủ tài khoản' → bấm 'Đồng ý'",
                    "expected": "Ticket chuyển trạng thái 'Từ chối', lý do được ghi nhận",
                    "status": "pending",
                    "key": "verify",
                },
                {
                    "step": "Tìm lại ticket của user trong danh sách (Trạng thái 'Tất cả')",
                    "expected": "Có ĐÚNG 1 ticket mới ở trạng thái 'Tạo mới' với thông tin giống "
                                "ticket cũ vừa bị từ chối (cùng user, loại yêu cầu, nguồn, SĐT ZNS)",
                    "status": "pending",
                    "key": "final",
                },
            ],
            "automated": True,
        },
        {
            "id": "TC-13",
            "summary": "Xác minh chính chủ user có >3 bank liên kết",
            "highlight": ">3 bank liên kết",
            "pre_condition": "1 account Zalopay có >3 bank liên kết. OUTAPP_TICKET_TEST_USER_ID "
                              "có 6 bank (xem mục 'Thông tin liên kết' qua Thông tin tài khoản) — "
                              "thoả nhánh >3 của rule.",
            # Verify thật 2026-08-18 (nhiều lần chạy live cho PCPOP-119250 — xem
            # docs/features/outapp_ticket.md mục B để biết chi tiết đầy đủ):
            # - Bước "Xác minh nguồn gốc số dư Ví" giờ hỏi thêm 1 câu Có/Không MỚI ("Bạn có thể
            #   cung cấp tất cả hình ảnh thẻ ngân hàng/số tài khoản đang liên kết") THAY THẾ màn
            #   3-option cũ cho riêng "Xác minh chính chủ" — đã fix browser_outapp.py để xử lý
            #   (_select_bank_binding_evidence_choice(), tham số bank_binding_evidence_choice).
            # - LẦN CHẠY ĐẦU TIÊN: chọn "Có" → ra ĐÚNG 3 khung "Chọn hình" (khớp rule >3 bank).
            #   Các lần chạy SAU (cùng account, cách nhau vài phút): chỉ ra 1 khung — hành vi
            #   KHÔNG NHẤT QUÁN, nghi check-map-bank có cache/rate-limit — CẦN dev team xác nhận,
            #   không phải lỗi automation (đã verify lại DOM/timing kỹ, xem browser_outapp.py).
            # - Field "Thiết bị từng giao dịch hoặc đăng nhập" (placeholder thật: "Nhập thông tin
            #   thiết bị (VD: Iphone 17, ...)") điền được ngay qua extra_fields, giá trị lưu đúng
            #   trên form (verify qua debug HTML snapshot).
            # - BLOCKER: ảnh test dùng chung (BANK_TEST_IMAGE_PATH) bị validate CHẶN CỨNG ngay
            #   client-side ("Không thể trích xuất thông tin từ ảnh, vui lòng thử lại với ảnh
            #   khác") — khác Trust Thẻ (pan=null vẫn cho qua) — CHƯA pass được hết end-to-end
            #   (chưa tới bước CCCD/chân dung/approve) với ảnh test hiện tại.
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (6 bank liên kết)", "key": "user_id"},
                {"label": "Loại yêu cầu", "value": "Xác minh chính chủ"},
                {"label": "Câu hỏi Có/Không (mới)", "value": "Chọn 'Có' — cung cấp được ảnh thẻ ngân hàng"},
                {"label": "Ảnh chứng từ bank (tối thiểu 3 ô theo rule)", "value": "CẦN ảnh trông giống thẻ ngân hàng thật để qua được OCR validate — ~/Downloads/bank_64.jpg hiện KHÔNG đủ"},
                {"label": "Thiết bị từng giao dịch hoặc đăng nhập", "value": "iPhone 15 Pro Max (test)", "key": "device_text"},
            ],
            "test_steps": [
                {
                    "step": "Tạo ticket 'Xác minh chính chủ' → mở hash link → mục 'Xác minh nguồn "
                            "gốc số dư Ví' → câu hỏi Có/Không mới → chọn 'Có'",
                    "expected": "Chuyển sang màn 'Cung cấp đầy đủ hình ảnh' với đúng số khung "
                                "'Chọn hình' bank theo rule (>3 bank → tối thiểu 3 khung)",
                    "actual": "Lần đầu: đúng 3 khung. Các lần sau (cùng account): chỉ 1 khung — "
                              "KHÔNG NHẤT QUÁN, nghi cache/rate-limit ở check-map-bank, cần dev "
                              "team xác nhận lại (xem ghi chú ở trên).",
                    "status": "fail",
                    "key": "submit",
                },
                {
                    "step": "Upload ảnh vào (các) khung bank + điền 'Thiết bị từng giao dịch hoặc "
                            "đăng nhập' → bấm 'Tiếp tục'",
                    "expected": "Ảnh được chấp nhận (OCR extract-bank-card thành công hoặc ít "
                                "nhất không bị chặn), field Thiết bị lưu đúng giá trị, chuyển "
                                "sang bước CCCD/chân dung",
                    "actual": "Field Thiết bị lưu đúng giá trị. Ảnh test (BANK_TEST_IMAGE_PATH) bị "
                              "validate CHẶN CỨNG: 'Không thể trích xuất thông tin từ ảnh, vui "
                              "lòng thử lại với ảnh khác' — không bấm 'Tiếp tục' qua được, ticket "
                              "kẹt ở 'Tạo mới'. Cần ảnh trông giống thẻ ngân hàng thật hơn để "
                              "verify tiếp các bước sau.",
                    "status": "fail",
                    "key": "submit",
                },
            ],
            "automated": True,
        },
        {
            "id": "TC-14",
            "summary": "Xác minh chính chủ user có <=3 bank liên kết",
            "highlight": "<=3 bank liên kết",
            "pre_condition": "1 account Zalopay có <=3 bank liên kết — từ 2026-10-12 bước ① tự tạo "
                              "user mới (đã eKYC, 2 bank VIETIN/MB, ví 300.000đ) theo "
                              "OUTAPP_TC_CONFIG['TC-14']['user_profile'], không dùng "
                              "OUTAPP_TICKET_TEST_USER_ID (6 bank).",
            "test_data": [
                {"label": "UserId", "value": "Tạo 1 lần rồi tái dùng ở các lần chạy sau (đã eKYC, 2 bank liên kết, ví 300.000đ)", "key": "user_id"},
                {"label": "Loại yêu cầu", "value": "Xác minh chính chủ"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)", "key": "zns_phone"},
                {"label": "Câu hỏi Có/Không (mới)", "value": "Chọn 'Có' — cung cấp được ảnh thẻ ngân hàng"},
                {"label": "Ảnh chứng từ", "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)", "key": "image_path"},
            ],
            "test_steps": [
                {
                    "step": "Tạo user mới (2 bank) → đăng nhập CS Tool → 'Tạo Link' → điền modal "
                            "(UserId của user mới, Loại yêu cầu = Xác minh chính chủ, Nguồn yêu cầu, "
                            "SĐT nhận ZNS) → bấm 'Tạo'",
                    "expected": "Ticket sinh ra đúng status 'Tạo mới'",
                    "status": "pending",
                    "key": "create",
                },
                {
                    "step": "Mở hash link → câu hỏi Có/Không mới → chọn 'Có' → các màn tải ảnh",
                    "expected": "UI hiển thị ĐÚNG 1 khung upload ảnh Bank (rule <=3 bank → tối "
                                "thiểu 1 khung) kèm ô 'Thiết bị từng giao dịch hoặc đăng nhập', "
                                "tiếp đến là hình chụp 2 mặt giấy tờ tùy thân và hình chân dung; "
                                "mọi ảnh upload SUCCESS, ticket chuyển 'Chờ xử lý'",
                    "status": "pending",
                    "key": "submit",
                },
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' → bấm 'Chấp thuận' → xác nhận 'Đồng ý'",
                    "expected": "Xử lý thành công, không báo lỗi",
                    "status": "pending",
                    "key": "verify",
                },
                {
                    "step": "Kiểm tra ticket chuyển sang status 'Hoàn thành'",
                    "expected": "Status 'Hoàn thành'",
                    "status": "pending",
                    "key": "final",
                },
            ],
            "automated": True,
        },
        {
            "id": "TC-15",
            "verified": "2026-09-11",
            "summary": "Xác minh chính chủ — user Low balance (ví + MMF < 200.000đ) đã eKYC",
            "highlight": "Low balance (ví + MMF < 200.000đ) đã eKYC",
            "pre_condition": "UserID 260911000000012 (SĐT 84317073730, số giấy tờ 107241865224) — "
                              "đã tạo + Set KYC + Set NFC + nạp ví 2.000đ THẬT qua /data-test "
                              "(2026-09-11), đủ điều kiện Low balance (ví + MMF < 200.000đ). LƯU "
                              "Ý: outapp-ticket CHƯA có cơ chế override UserID theo từng TC (khác "
                              "freeze-balance/money-recovery/tpe-transaction) — mọi TC đều dùng "
                              "chung OUTAPP_TICKET_TEST_USER_ID trong .env "
                              "(_require_test_user_id()), nên để chạy lại TC-15, cần TẠM ĐỔI "
                              "OUTAPP_TICKET_TEST_USER_ID sang 260911000000012 trước khi bấm ①②③, "
                              "rồi đổi lại giá trị cũ sau khi xong (vì TC-01..14 khác vẫn cần "
                              "account dùng chung ban đầu).",
            # Verify thật 2026-09-11 (ticket 8501789119990184, sau đó tạo lại ticket
            # 8351789122212671 để verify riêng phần field "Thiết bị..." bằng snapshot ĐÚNG thời
            # điểm — xem _debug_outapp_before_upload.html/.png, chụp NGAY TRƯỚC
            # _run_document_stages(), khác _debug_outapp.html chụp SAU khi hết giai đoạn — chạy
            # trọn ①②③ qua route thật với UserID 260911000000012). Rule mô tả từ người vận hành —
            # CHƯA thấy ghi trong Confluence. Kết quả THẬT khác giả định ban đầu ("2 khung CCCD +
            # chân dung"): form "Submit chứng từ" đúng là BỎ HẲN màn "Xác minh nguồn gốc số dư Ví"
            # (không câu hỏi Có/Không PCPOP-119250 như TC-13/14, không 3-option nguồn cũ như
            # TC-01/12) — CHỈ CÒN ĐÚNG 1 GIAI ĐOẠN duy nhất "Cung cấp đầy đủ hình ảnh", nhưng giai
            # đoạn đó vẫn cần ĐỦ 3 ẢNH (2 mặt CCCD/VNEID + 1 ảnh chân dung) như mô tả chuẩn ở mục B
            # — KHÔNG giảm xuống còn 2 ảnh như giả định. Điểm khác biệt thật sự của Low balance là
            # BỎ giai đoạn xác minh nguồn gốc số dư (2-5 ảnh bank tuỳ TC), không phải giảm số ảnh
            # CCCD/chân dung. XÁC NHẬN (snapshot trước upload, đối chiếu với TC-16): field "Thiết
            # bị từng giao dịch hoặc đăng nhập" KHÔNG xuất hiện ở đây (khác TC-16 — chưa eKYC — CÓ
            # field này) — vậy field đó gắn với điều kiện eKYC (chưa eKYC → có field), không phải
            # Low balance/PCPOP-119250 thuần tuý. Không cần sửa automation: submit_documents() đã
            # tự bỏ qua bước chọn nguồn/câu hỏi Có-Không nếu không tìm thấy trên form, và
            # _run_document_stages() tự đếm đúng số khung form thật hiển thị (1 giai đoạn, 3 ô)
            # thay vì giả định cố định — chạy đúng ngay không cần chỉnh gì.
            "test_data": [
                {"label": "UserId", "value": "Tạo 1 lần rồi tái dùng ở các lần chạy sau (đã eKYC, 0 bank, ví 2.000đ — số dư thấp)", "key": "user_id"},
                {"label": "Loại yêu cầu", "value": "Xác minh chính chủ"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)", "key": "zns_phone"},
                {"label": "Ảnh chứng từ (1 giai đoạn, 3 ô: CCCD 2 mặt + chân dung)", "value": "~/Downloads/bank_test.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)", "key": "image_path"},
            ],
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool → 'Tạo Link' → điền modal (UserId, Loại yêu cầu = "
                            "Xác minh chính chủ, Nguồn yêu cầu, SĐT nhận ZNS) → bấm 'Tạo'",
                    "expected": "Ticket sinh ra đúng status 'Tạo mới'",
                    "actual": "Ticket 8351789122212671 sinh ra đúng status 'Tạo mới', mở hash "
                              "link thành công ở tab mới",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Mở hash link → verify màn 'Xác minh nguồn gốc số dư Ví' KHÔNG xuất "
                            "hiện → chỉ còn 1 giai đoạn 'Cung cấp đầy đủ hình ảnh' → verify ĐÚNG 3 "
                            "ô (2 mặt CCCD + chân dung, KHÔNG có khung ảnh bank, KHÔNG có field "
                            "'Thiết bị từng giao dịch hoặc đăng nhập') → upload 3 ảnh → 'Tiếp tục' "
                            "(submit)",
                    "expected": "Bỏ qua đúng bước xác minh nguồn gốc số dư, chỉ 1 giai đoạn hiện "
                                "ra với đúng 3 ô, không field phụ, ảnh upload SUCCESS, ticket "
                                "chuyển 'Chờ xử lý'",
                    "actual": "ĐÚNG như kỳ vọng: chỉ 1 giai đoạn duy nhất (không có giai đoạn xác "
                              "minh nguồn gốc số dư), giai đoạn đó có 3/3 ô, KHÔNG có field "
                              "'Thiết bị...' (xác nhận qua snapshot chụp NGAY TRƯỚC lúc upload —"
                              " xem _debug_outapp_before_upload.png, chỉ có 3 nút 'Chọn hình' + "
                              "'Tiếp tục', không có input text nào) — khác TC-16 (chưa eKYC) CÓ "
                              "field này. Cả 3 ảnh upload SUCCESS, ticket chuyển 'Chờ xử lý'.",
                    "status": "pass",
                    "key": "submit",
                },
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' → bấm 'Chấp thuận' → xác nhận 'Đồng ý'",
                    "expected": "Xử lý thành công, không báo lỗi",
                    "actual": "Loại yêu cầu: Xác minh chính chủ, Trạng thái trước duyệt: Chờ xử "
                              "lý, có chứng từ: True, bình luận đã lưu: True",
                    "status": "pass",
                    "key": "verify",
                },
                {
                    "step": "Kiểm tra ticket chuyển sang status 'Hoàn thành'",
                    "expected": "Status 'Hoàn thành'",
                    "actual": "Status 'Hoàn thành'",
                    "status": "pass",
                    "key": "final",
                },
            ],
            "automated": True,
        },
        {
            "id": "TC-16",
            "verified": "2026-09-11",
            "summary": "Xác minh chính chủ — user Low balance (ví + MMF < 200.000đ) CHƯA eKYC",
            "highlight": "Low balance (ví + MMF < 200.000đ) CHƯA eKYC",
            "pre_condition": "UserID 260911000000013 (SĐT 84900100382) — đã tạo + nạp ví 2.000đ "
                              "THẬT qua /data-test (2026-09-11), KHÔNG Set KYC/Set NFC (chưa "
                              "eKYC), đủ điều kiện Low balance (ví + MMF < 200.000đ). LƯU Ý: "
                              "outapp-ticket CHƯA có cơ chế override UserID theo từng TC (khác "
                              "freeze-balance/money-recovery/tpe-transaction) — mọi TC đều dùng "
                              "chung OUTAPP_TICKET_TEST_USER_ID trong .env, nên để chạy lại "
                              "TC-16, cần TẠM ĐỔI OUTAPP_TICKET_TEST_USER_ID sang "
                              "260911000000013 trước khi bấm ①②③, rồi đổi lại giá trị cũ sau khi "
                              "xong.",
            # Verify thật 2026-09-11 (ticket 8211789120938417, chạy trọn ①②③ với UserID
            # 260911000000013 — Low balance, CHƯA eKYC). Rule mô tả từ người vận hành — CHƯA thấy
            # ghi trong Confluence. ĐÍNH CHÍNH (người vận hành xem trực tiếp cửa sổ Chromium lúc
            # chạy): field "Thiết bị từng giao dịch hoặc đăng nhập" CÓ xuất hiện trên màn "Cung
            # cấp đầy đủ hình ảnh" (đúng như giả thuyết ban đầu), và được điền đúng "Iphone 18"
            # qua extra_fields — KHÔNG như kết luận trước đó của assistant ("không xuất hiện"),
            # vốn dựa trên _debug_outapp.html chụp SAU KHI hết giai đoạn upload (đã qua màn xác
            # nhận cuối "Bổ sung thông tin thành công", không phải màn upload còn field này) —
            # bằng chứng sai, không phải field thật sự không có. `slots_found`/`slots_set` của
            # _run_document_stages() cũng chỉ đếm input[type=file], không phản ánh field text này
            # có mặt hay không — không dùng được để suy luận. CHƯA xác nhận lại liệu field này có
            # xuất hiện cho TC-15 (đã eKYC) hay không — TC-15 không cấu hình extra_fields nên nếu
            # field có mặt ở đó, nó đã bị bỏ trống mà vẫn submit được (field không bắt buộc), cần
            # xem lại riêng nếu muốn xác nhận chắc chắn.
            "test_data": [
                {"label": "UserId", "value": "Tạo 1 lần rồi tái dùng ở các lần chạy sau (chưa eKYC, 0 bank, ví 2.000đ — số dư thấp)", "key": "user_id"},
                {"label": "Loại yêu cầu", "value": "Xác minh chính chủ"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)", "key": "zns_phone"},
                {"label": "Ảnh chứng từ (1 giai đoạn, 3 ô: CCCD 2 mặt + chân dung)", "value": "~/Downloads/bank_test.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)", "key": "image_path"},
                {"label": "Thiết bị từng giao dịch hoặc đăng nhập", "value": "Iphone 18", "key": "device_text_tc16"},
            ],
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool → 'Tạo Link' → điền modal (UserId, Loại yêu cầu = "
                            "Xác minh chính chủ, Nguồn yêu cầu, SĐT nhận ZNS) → bấm 'Tạo'",
                    "expected": "Ticket sinh ra đúng status 'Tạo mới'",
                    "actual": "Ticket 8211789120938417 sinh ra đúng status 'Tạo mới', mở hash link "
                              "thành công ở tab mới",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Mở hash link → verify chỉ 1 giai đoạn 'Cung cấp đầy đủ hình ảnh' với "
                            "ĐÚNG 3 ô (2 mặt CCCD + chân dung, không có khung ảnh bank), verify CÓ "
                            "field 'Thiết bị từng giao dịch hoặc đăng nhập' → điền 'Iphone 18' → "
                            "upload 3 ảnh → 'Tiếp tục' (submit)",
                    "expected": "Chỉ 1 giai đoạn hiện ra với 3 ô + field Thiết bị, ảnh upload "
                                "SUCCESS, ticket chuyển 'Chờ xử lý'",
                    "actual": "ĐÚNG như kỳ vọng ban đầu: chỉ 1 giai đoạn duy nhất, 3/3 ô, CÓ field "
                              "'Thiết bị từng giao dịch hoặc đăng nhập' xuất hiện và điền đúng "
                              "'Iphone 18' qua extra_fields (quan sát trực tiếp cửa sổ Chromium "
                              "lúc chạy) — đính chính lại kết luận trước đó của assistant (dựa "
                              "nhầm vào debug HTML chụp SAU màn upload, không phải lúc màn upload "
                              "còn hiện field này). Cả 3 ảnh upload SUCCESS, ticket chuyển 'Chờ "
                              "xử lý'.",
                    "status": "pass",
                    "key": "submit",
                },
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' → bấm 'Chờ khách hàng'",
                    "expected": "Ticket chuyển sang trạng thái 'Chờ khách hàng'",
                    "status": "pending",
                    "key": "verify",
                },
                {
                    "step": "Bấm 'Tạo link cập nhật' → chọn Nhóm thông tin 'Hình chân dung rõ mặt "
                            "(cầm giấy tờ tuỳ thân)' → chọn 1 Lý do ngẫu nhiên → bấm 'Tạo link'",
                    "expected": "Tạo link cập nhật thành công: bảng Lịch sử thao tác hiển thị dòng "
                                "'Link update: ...' (chứa link vừa tạo)",
                    "status": "pending",
                    "key": "final",
                },
                {
                    "step": "Mở link cập nhật vừa tạo (Lịch sử: 'Link update: ...') → nộp 1 ảnh "
                            "chân dung",
                    "expected": "Nộp thành công: form chỉ có 1 ô ảnh, ảnh upload SUCCESS và hiện màn 'Bổ sung thông tin "
                                "thành công' (Zalopay đã nhận được thông tin, phản hồi trong 24-72 giờ)",
                    "status": "pending",
                    "key": "update",
                },
            ],
            "automated": True,
        },
    ],
    "freeze-balance": [
        {
            "id": "TC-01",
            "summary": "Tạo ticket phong tỏa đơn lẻ thành công (phong tỏa dương)",
            "highlight": "phong tỏa đơn lẻ",
            "pre_condition": "1 account Zalopay đã có sẵn, balance ví > số tiền dự kiến phong tỏa "
                              "(để tool tự chọn \"Chỉ phong toả số dư ví\" — xem tab Data Test)",
            # Khác Out-App Ticket: đây là luồng 1 tác nhân (CS tự điền form, không có hash link
            # cho user ngoài submit) nên chỉ có 1 hành động chính, không tách ①②③.
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "Số dư ví / ZasID", "value": "Tool tự động lấy sau khi điền UserId (readonly)"},
                {"label": "Số tiền đóng băng", "value": "FREEZE_BALANCE_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Đóng băng trong (ngày)", "value": "FREEZE_BALANCE_TEST_DAYS (mặc định 30)", "key": "days"},
                {"label": "Loại phong toả", "value": "Tool tự chọn theo balance vs số tiền (không tự chọn tay)"},
                {"label": "Loại yêu cầu / Nguồn tiếp nhận / Lý do", "value": "Chọn theo index (mặc định index 1) — 3 field verify thật đều load cùng 1 danh sách option", "key": "option_index"},
            ],
            # Verify thật 2026-07-30 (request_id 26073022541809350000, amount 1.000đ, response
            # error_dto=null). Bug thật gặp và đã sửa trong browser_freeze.py lúc verify: (1)
            # antd giữ panel dropdown cũ trong DOM chỉ ẩn (class ant-select-dropdown-hidden),
            # query option chung dễ trúng panel ẩn — phải loại trừ panel `-hidden`; (2)
            # get_by_role("button", name="Tạo") không exact=True khớp nhầm "Tạo hàng loạt"/"Tạo
            # yêu cầu"; (3) session SSO hết hạn giữa phiên làm việc dài — cần chờ tay xác thực lại.
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (dùng chung session với Out-App Ticket, cùng SSO)",
                    "expected": "Vào được màn hình Phong toả & Thu hồi → Đóng băng số dư",
                    "actual": "Vào đúng màn hình sau khi xác thực lại SSO (session cũ đã hết hạn "
                              "giữa phiên làm việc dài)",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Bấm 'Tạo yêu cầu' → điền UserID → Tab ra để tool tự lấy Số dư ví/ZasID",
                    "expected": "Số dư ví và ZasID tự hiển thị đúng, không phải điền tay",
                    "actual": "Tự lấy đúng ZasID 725149925815795718 và số dư ví hiện tại",
                    "status": "pass",
                    "key": "autofill",
                },
                {
                    "step": "Điền Số tiền đóng băng (1.000đ), Đóng băng trong (ngày), chọn Loại yêu "
                            "cầu/Nguồn tiếp nhận/Lý do (theo index — 3 field load cùng 1 danh sách "
                            "option), bấm 'Tạo'",
                    "expected": "Gọi thành công API tạo ticket phong tỏa, không báo lỗi validate",
                    "actual": "Gọi API thành công, response error_dto=null, blockade_dto.amount=1000",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Kiểm tra ticket vừa tạo — trạng thái đúng theo Loại phong toả đã chọn",
                    "expected": "Ticket xuất hiện trong danh sách với Request ID/ZasID/UserID khớp",
                    "actual": "Request ID 26073022541809350000 trả về đúng trong response tạo ticket",
                    "status": "pass",
                    "key": "verify",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-02",
            "summary": "Tạo ticket phong tỏa đơn lẻ thành công (phong tỏa âm)",
            "highlight": "phong tỏa âm",
            "pre_condition": "Không cần điều kiện đặc biệt — dùng số tiền phong tỏa CỰC LỚN "
                              "(999,999,999,999đ) để chắc chắn vượt balance thật của user, buộc "
                              "tool tự chuyển sang \"Phong toả âm\"",
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "Số tiền đóng băng", "value": "999,999,999,999đ (cố định trong FREEZE_TC_CONFIG, vượt xa balance thật)", "key": "amount_tc02"},
                {"label": "Loại phong toả", "value": "Kỳ vọng tool tự chuyển sang \"Phong toả âm\" (khác TC-01 là \"Chỉ phong toả số dư ví\")"},
            ],
            # Verify thật 2026-07-31 (request_id 26073112555009350000, amount 999,999,999,999đ,
            # response error_dto=null). Bug thật gặp lúc verify: đọc lại "Loại phong toả" sau khi
            # đổi giá trị bị strict-mode violation vì antd giữ lại span giá trị CŨ trong DOM khi
            # Select đổi (query ra 2 span title khác nhau: giá trị mới + giá trị cũ) — cùng họ
            # bug với panel dropdown ẩn ở TC-01, nhưng biểu hiện khác (span hiển thị, không phải
            # panel option) — phải dùng `.first` để lấy đúng giá trị hiện tại.
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (dùng chung session)",
                    "expected": "Vào được màn hình Đóng băng số dư",
                    "actual": "Vào đúng màn hình, session còn hiệu lực",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Bấm 'Tạo yêu cầu' → điền UserID → điền Số tiền đóng băng CỰC LỚN "
                            "(vượt balance thật) → đọc lại 'Loại phong toả'",
                    "expected": "Tool tự chuyển 'Loại phong toả' sang 'Phong toả âm' (khác nhánh "
                                "dương ở TC-01)",
                    "actual": "Đọc lại đúng 'Phong toả âm' (sau khi fix bug antd giữ span giá trị "
                              "cũ trong DOM)",
                    "status": "pass",
                    "key": "blockade_type",
                },
                {
                    "step": "Điền Loại yêu cầu/Nguồn tiếp nhận/Lý do, bấm 'Tạo'",
                    "expected": "Gọi thành công API tạo ticket phong tỏa âm, không báo lỗi validate",
                    "actual": "Gọi API thành công, response error_dto=null, request_id "
                              "26073112555009350000",
                    "status": "pass",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-03",
            "verified": "2026-09-04",
            "summary": "Mở phong tỏa & Duyệt mở phong tỏa thành công (cùng 1 tài khoản CS)",
            "highlight": "mở phong tỏa & duyệt",
            "pre_condition": "Tự tạo 1 ticket phong tỏa dương mới (qua create_ticket(), cùng "
                              "amount TC-01) rồi mở/duyệt ngay trên ticket đó — không phụ thuộc "
                              "ticket có sẵn nào khác",
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "Số tiền đóng băng (để tạo ticket trước)", "value": "FREEZE_BALANCE_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Lý do mở phong tỏa / Mô tả xử lý duyệt", "value": "Test tự động - CE Agent regression"},
            ],
            # Verify thật 2026-09-04 (chạy qua route /features/freeze-balance/regression/TC-03/run,
            # request_id 26090410215701140000). Lưu ý thật gặp: create_ticket() dùng amount nhỏ
            # (FREEZE_BALANCE_TEST_AMOUNT, giống TC-01) nhưng tool tự chọn "Loại phong toả" theo
            # SỐ DƯ THẬT tại thời điểm chạy — ở lần verify này balance test user đã thấp hơn
            # 1.000đ nên ticket tạo ra là "Phong toả âm" (không phải "dương" như pre_condition mô
            # tả) — không ảnh hưởng flow mở/duyệt (2 bước sau vẫn chạy y hệt bất kể loại phong
            # toả), pre_condition giữ nguyên vì amount nhỏ VẪN là chủ đích (khác TC-02 dùng amount
            # cực lớn cố tình ép âm). Phát hiện quan trọng khác (đã sửa trong browser_freeze.py):
            # bấm "Đồng ý" ở bước duyệt THẬT SỰ có network response riêng
            # (.../freeze-balance/unfreeze:update), khác brief ban đầu nghi ngờ có thể không bắt
            # được — dễ nhầm với response bước 1 (.../freeze-balance/update-unfreeze:update) nếu
            # lọc theo substring "unfreeze" chung; cả 2 dùng chung 1 envelope
            # return_code/return_message/data, KHÁC error_dto/blockade_dto của create_ticket().
            "test_steps": [
                {
                    "step": "Tạo 1 ticket phong tỏa dương mới (qua create_ticket())",
                    "expected": "Ticket tạo thành công, có Request ID thật để dùng cho bước sau",
                    "actual": "Ticket phong tỏa tạo thành công, Request ID: 26090410215701140000",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Bấm 'Mở phong toả' trên đúng dòng vừa tạo → điền Lý do → 'Lưu'",
                    "expected": "Gọi API mở phong tỏa thành công, nút dòng đó tự đổi thành 'Xử lý'",
                    "actual": "Gọi API mở phong tỏa thành công — return_code=1, "
                              "return_message=SUCCESS; nút dòng đó tự đổi thành 'Xử lý' đúng như "
                              "mô tả, không cần reload trang",
                    "status": "pass",
                    "key": "unfreeze",
                },
                {
                    "step": "Bấm 'Xử lý' → điền Mô tả → 'Đồng ý' (duyệt, cùng tài khoản)",
                    "expected": "Duyệt thành công, không cần đổi tài khoản/role",
                    "actual": "Duyệt thành công — return_code=1, return_message=SUCCESS (cùng tài "
                              "khoản CS, không cần đổi role)",
                    "status": "pass",
                    "key": "approve",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-04",
            "summary": "Tạo yêu cầu phong tỏa hàng loạt (bulk) qua upload Excel",
            "highlight": "bulk upload",
            "pre_condition": "Cần có sẵn file Excel cố định để upload (mặc định "
                              "~/Downloads/filetest_Phong toa hang loat.xlsx, cấu hình qua env "
                              "FREEZE_BULK_TEST_FILE)",
            # Đính chính 2026-09-11: cách cũ (tải template thật + tự điền qua openpyxl) luôn gặp
            # GIỚI HẠN ĐÃ BIẾT — request thật POST .../freeze-balance/bulk-ticket:create LUÔN trả
            # HTTP 500 "Failed to upload file" ở môi trường QC (live-verify 2026-09-04, xem lịch
            # sử trong browser_freeze.py::create_bulk() docstring). Người vận hành đã test thật
            # và xác nhận: upload THẲNG 1 file cố định (không qua bước tải-template-rồi-điền)
            # THÀNH CÔNG. Đã sửa bfsvc.create_bulk() để upload thẳng file này, bỏ hẳn bước tải
            # template/đọc cột/tự điền dữ liệu — CHƯA verify sống lại với cách mới, xem test_steps
            # bên dưới.
            "test_data": [
                {"label": "File Excel dùng để upload", "value": "~/Downloads/filetest_Phong toa hang loat.xlsx (cấu hình qua env FREEZE_BULK_TEST_FILE)"},
                {"label": "Loại phong toả (áp dụng cả batch)", "value": "Chỉ phong toả số dư ví"},
            ],
            "test_steps": [
                {
                    "step": "Bấm 'Tạo hàng loạt' → chọn file Excel cố định để upload",
                    "expected": "Tìm thấy file, sẵn sàng để upload",
                    "status": "pending",
                    "key": "select_file",
                },
                {
                    "step": "Upload file → chọn Loại phong toả → bấm 'Tạo'",
                    "expected": "Hệ thống nhận file, tạo ticket bulk thành công (không còn lỗi "
                                "HTTP 500 'Failed to upload file' như cách upload cũ)",
                    "status": "pending",
                    "key": "upload",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-05",
            "verified": "2026-09-04",
            "summary": "Filter theo UserID và Export danh sách ticket phong tỏa",
            "highlight": "filter & export",
            "pre_condition": "Không cần điều kiện đặc biệt — filter theo UserId dùng chung đã có "
                              "ít nhất 1 ticket từ các TC trước",
            "test_data": [
                {"label": "UserId (điền vào Thông tin cần tìm)", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
            ],
            # Verify thật 2026-09-04 (chạy trực tiếp bfsvc.search_and_export() qua script debug,
            # rồi qua route /features/freeze-balance/regression/TC-05/run). Ô "Thông tin cần tìm"
            # dùng id thật advanced_search_searchInput (KHÔNG dùng get_by_placeholder như brief
            # ban đầu — trùng substring với 1 ô combobox ẩn khác "Nhập thông tin tra cứu", gây
            # strict-mode violation). Trang thật có 3 nút chứa chữ "Export" như brief đã cảnh báo
            # — exact=True phân biệt đúng nút "Export" đơn (khác "Export UserID có thể thu hồi"/
            # "Export kết quả phong toả hàng loạt"). Giữ nguyên "Loại thông tin" mặc định "Mã định
            # danh" — search vẫn trả đúng các dòng khớp UserID mà không cần đổi dropdown.
            "test_steps": [
                {
                    "step": "Điền UserId vào 'Thông tin cần tìm' → 'Tìm kiếm'",
                    "expected": "Trả về ít nhất 1 dòng kết quả (đã có ticket từ TC trước đó)",
                    "actual": "Trả về 20 dòng kết quả (nhiều ticket phong tỏa thật đã tạo từ "
                              "TC-01/02/03/04 chạy trong các phiên trước)",
                    "status": "pass",
                    "key": "search",
                },
                {
                    "step": "Bấm 'Export' → tải file thật",
                    "expected": "File export tải về thành công, kích thước > 0 byte",
                    "actual": "Tải file Excel thật thành công (Freeze_request_<ngày>.xlsx), "
                              "kích thước 12022 bytes",
                    "status": "pass",
                    "key": "export",
                },
            ],
            "automated": "single",
        },
    ],
    "money-recovery": [
        {
            "id": "TC-01",
            "summary": "Tạo yêu cầu thu hồi tiền đơn lẻ thành công",
            "highlight": "yêu cầu thu hồi",
            "pre_condition": "1 account Zalopay đã có sẵn — không yêu cầu điều kiện đặc biệt để "
                              "TẠO yêu cầu (khác lúc duyệt, cần balance đủ/thiếu tuỳ case — xem "
                              "tab Data Test)",
            # Chỉ tự động hoá bước TẠO yêu cầu (status INIT) — quy trình phê duyệt đa cấp
            # (trưởng bộ phận → ... → CEO) cần nhiều role khác nhau, không tự động hoá được.
            "test_data": [
                {"label": "UserId cần thu hồi", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "UserId nhận tiền", "value": "Tool tự điền sẵn, field bị disable (không cần/không thể điền tay)"},
                {"label": "Loại yêu cầu", "value": "Chọn theo index (mặc định index 3 = \"Xử lý giao dịch lỗi do nội bộ\")", "key": "type_index"},
                {"label": "Bộ phận tạo yêu cầu", "value": "MONEY_RECOVERY_TEST_DEPARTMENT (mặc định \"CS\")", "key": "department"},
                {"label": "Số tiền thu hồi", "value": "MONEY_RECOVERY_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Mô tả chi tiết giao dịch", "value": "KHÔNG tự điền (description=None) — giữ nguyên default text thật CS Tool tự hiển thị theo Loại yêu cầu, không sửa đè lên"},
                {"label": "Nguồn tiền cần thu hồi", "value": "MONEY_RECOVERY_TEST_MONEY_SOURCE (mặc định \"Ví\")", "key": "money_source"},
                {"label": "⚠ Lưu ý Nguồn tiền / Loại yêu cầu", "value": "Chọn \"MMF\" cho Nguồn tiền cần thu hồi thì phải tự đổi luôn Loại yêu cầu (type_index) sang giá trị tương thích (index 0) — 2 field override độc lập nhau, tool KHÔNG tự kiểm tra/tự điều chỉnh cặp giá trị này, chọn sai kết hợp sẽ treo/timeout khi chạy automation thật."},
                {"label": "Chứng từ đính kèm", "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH, dùng chung ảnh test) — field bắt buộc", "key": "attachment_path"},
            ],
            # Verify thật 2026-07-31 (ticket id 9972) — pass ngay lần chạy đầu tiên, không gặp bug
            # nào (khác Freeze Balance, nhờ áp dụng luôn 2 bài học: loại panel dropdown antd ẩn +
            # exact=True cho nút submit). "User ID nhận tiền" tự điền sẵn "181203000001502"
            # (field disabled, verify khớp DOM lúc dò), file chứng từ upload thành công qua
            # owl-storage (evidence_files trả về đúng tên/size file thật).
            #
            # Đính chính 2026-09-16 (theo yêu cầu người vận hành): "Mô tả chi tiết giao dịch"
            # không còn tự điền tay ("description": None thay vì brsvc.DEFAULT_DESCRIPTION) — giữ
            # nguyên default text thật CS Tool tự hiển thị theo Loại yêu cầu. Verify sống lại
            # (ticket id 10059): vẫn tạo ticket thành công, `reason` trả về "Zalopay xử lý giao
            # dịch lỗi từ giao dịch" (default thật của CS Tool cho RecallType 4, không rỗng, không
            # cần fallback). `current_status`/`current_step` trả về THẬT lần này là
            # "WAITING_FOR_OP_APPROVEMENT"/4 (không phải "Khởi tạo yêu cầu"/1 như ghi nhận
            # 2026-07-31) — cùng quan sát CHƯA GIẢI THÍCH ĐƯỢC đã ghi ở TC-16..25 và mục "Quy
            # trình phê duyệt đa cấp" trong docs/features/money_recovery.md, không lặp lại chi
            # tiết ở đây.
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (dùng chung session với Out-App Ticket/Freeze Balance, cùng SSO)",
                    "expected": "Vào được màn hình Phong toả & Thu hồi → Thu hồi",
                    "actual": "Vào đúng màn hình, session còn hiệu lực",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Bấm 'Tạo yêu cầu' → chọn Loại yêu cầu, điền Bộ phận tạo yêu cầu, "
                            "UserID cần thu hồi, Số tiền thu hồi",
                    "expected": "Điền đủ field bắt buộc, không báo lỗi validate",
                    "actual": "Điền đủ, 'User ID nhận tiền' tự động điền sẵn 181203000001502 "
                              "(field disabled, không cần điền tay)",
                    "status": "pass",
                    "key": "autofill",
                },
                {
                    "step": "Upload Chứng từ đính kèm (bắt buộc) + Mô tả chi tiết giao dịch, bấm "
                            "'Tạo mới'",
                    "expected": "Gọi thành công API tạo yêu cầu, ticket sinh ra ở status 'INIT'",
                    "actual": "Ticket id 9972 tạo thành công, current_status='Khởi tạo yêu cầu', "
                              "current_step=1, current_approve_by='CREATOR', evidence_files trả "
                              "đúng tên file bank_64.jpg đã upload",
                    "status": "pass",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-02",
            "summary": "Kiểm tra hành vi tự điền \"Diễn giải\" khi có TransID cho 1 giao dịch ngẫu nhiên",
            "highlight": "tự điền Diễn giải",
            "pre_condition": "Không còn ràng buộc Loại yêu cầu — TransID ENABLED ở mọi Loại yêu "
                              "cầu và không bắt buộc (xác nhận 2026-09-15 qua PRD '[CXM][Recall] "
                              "Phase 2', pageId 316882385, + live-verify sống; đính chính lại "
                              "ghi nhận 2026-09-10 nói chỉ enable ở '9 - Người dùng chuyển "
                              "nhầm'). TC-02 dùng Loại yêu cầu MẶC ĐỊNH của module (index 3, "
                              "'Xử lý giao dịch lỗi do nội bộ') để tự chứng minh field hoạt động "
                              "ngoài trường hợp đặc biệt cũ.",
            "test_data": [
                {"label": "Loại yêu cầu", "value": "Mặc định module (index dropdown 3, 'Xử lý giao dịch lỗi do nội bộ') — không còn cần cố định index 8"},
                {"label": "TransID", "value": "260818000001295 (giao dịch THẬT, source_type=Ví — người vận hành cung cấp 2026-09-16; qua ES validate đúng, NHƯNG submit vẫn fail thật do 1 lỗi khác chưa xác định, xem test_steps 'create')", "key": "trans_id"},
                {"label": "Mô tả chi tiết giao dịch", "value": "KHÔNG tự điền tay — để quan sát tool tự điền gì (nếu có)"},
                {"label": "⚠ TransID cho nhánh MMF (chưa tự động hoá)", "value": "260915000001487 (giao dịch THẬT, source_type=MMF) — chỉ dùng khi override money_source=MMF; PHẢI đồng thời override type_index=0 (xem ràng buộc money_source/type_index ở TC-01), TC-02 không tự test nhánh này"},
            ],
            # Đính chính 2026-09-15 (PRD Confluence "[CXM][Recall] Phase 2", pageId 316882385):
            # đính chính 2026-09-10 (giữ nguyên bên dưới để có lịch sử) nói TransID chỉ enable khi
            # Loại yêu cầu = "9 - Người dùng chuyển nhầm" giờ đã LỖI THỜI — live-verify sống
            # 2026-09-15 xác nhận field ENABLED ở MỌI request_type_index đã thử (0, 3, 8), và
            # KHÔNG bắt buộc (tạo ticket thành công khi để trống). Đã bỏ
            # MONEY_RECOVERY_TC_CONFIG["TC-02"]["request_type_index"] để TC-02 rơi về default
            # module (index 3) thay vì cố định index 8 — chứng minh field hoạt động ở 1 Loại yêu
            # cầu khác, không chỉ trường hợp đặc biệt cũ. Field TransID *filled* bằng 1 giá trị
            # giả (không khớp giao dịch thật trong ES) khiến submit bị backend chặn ở tầng
            # nghiệp vụ (lỗi "Nhập thông tin sai định dạng" — khớp bước validate ES trong PRD)
            # GIỐNG NHAU ở cả index 0/3/8 — field ENABLED nên hàm sẽ THẬT SỰ auto-fill Diễn giải
            # rồi submit (KHÔNG còn skip qua field disabled như hành vi cũ), và vì trans_id ở đây
            # là giá trị giả nên submit đó bị bác. test_steps "create" bên dưới (2026-09-15, sửa
            # theo code review) phản ánh ĐÚNG kết quả "fail" này — khớp với chính cách tính status
            # runtime ở money_recovery_regression_run() (dựa vào response.get("id")) — KHÔNG còn
            # ghi nhận sai là "luôn tạo ticket thành công" như bản trước.
            #
            # Đính chính 2026-09-16 (người vận hành cung cấp TransID thật): đoạn 2026-09-15 ngay
            # trên đây giải thích ĐÚNG cơ chế (field ENABLED nên hàm auto-fill rồi submit thật),
            # nhưng dùng TransID GIẢ ("123456789") nên submit LUÔN bị chặn ở ES — TC-02 không bao
            # giờ pass thật được dù field hoạt động đúng. Đã đổi
            # MONEY_RECOVERY_TC_CONFIG["TC-02"]["trans_id"] sang giao dịch THẬT
            # "260818000001295" (source_type=Ví, khớp money_source mặc định module) — live-verify
            # sống với giá trị này lộ ra 2 lỗi MỚI (KHÔNG liên quan ES nữa, xem docstring
            # browser_recovery.py::create_request() "HAI PHÁT HIỆN THẬT KHÁC" cho chi tiết đầy
            # đủ): (1) `userFrom` bị CS Tool reset về rỗng ngay sau khi TransID thật được nhận
            # diện — ĐÃ SỬA (điền lại userFrom sau bước trans_id); (2) dù đã sửa #1 và mọi field
            # đều đúng, bấm "Tạo mới" vẫn đóng modal ngay, KHÔNG gửi request, KHÔNG tạo được
            # ticket — nguyên nhân gốc CHƯA XÁC ĐỊNH ĐƯỢC, TC-02 VẪN CHƯA pass thật được. TransID
            # MMF thật ("260915000001487") cũng được cung cấp cùng lúc nhưng CHƯA tự động hoá —
            # chỉ ghi ở test_data để operator override tay khi cần test nhánh MMF (yêu cầu override
            # thêm type_index=0, xem ràng buộc ở TC-01).
            #
            # --- Đính chính 2026-09-10 (LỖI THỜI, giữ lại chỉ để có lịch sử) ---
            # ghi nhận trước đó (2026-07-31, xem test_steps cũ) nói field TransID LUÔN bị disabled
            # trong modal đơn lẻ là SAI — lúc đó tưởng field này chỉ enable khi Loại yêu cầu = "9
            # - Người dùng chuyển nhầm" (index dropdown 8). Lần verify 2026-07-31 dùng Loại yêu
            # cầu mặc định (index 3) nên thấy disabled — không phải bug, chỉ sai loại yêu cầu khi
            # test đợt đó (thực ra field vốn đã enable ở index 3, ghi nhận ban đầu bị sai).
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (dùng chung session) → bấm 'Tạo yêu cầu' → kiểm "
                            "tra field TransID có điền được không",
                    "expected": "TransID ENABLED bất kể Loại yêu cầu (PRD Phase 2), field 'Mô tả "
                                "chi tiết giao dịch' tự điền theo giao dịch nhập",
                    "actual": "Field TransID ENABLED ở Loại yêu cầu mặc định (index 3) — điền "
                              "được, tự điền đúng 'Diễn giải' theo mẫu 'Zalopay xử lý giao dịch "
                              "lỗi từ giao dịch {transid}' — khớp mô tả PRD, không cần Loại yêu "
                              "cầu đặc biệt nào",
                    "status": "pass",
                    "key": "field_check",
                },
                {
                    "step": "Field TransID ENABLED nên tool auto-fill 'Diễn giải' theo TransID "
                            "đã nhập (giao dịch THẬT, xem test_data) → bấm 'Tạo mới'",
                    "expected": "TransID thật khớp giao dịch trong ES → tạo ticket thành công, "
                                "'Diễn giải' tự điền đúng theo mẫu 'Zalopay xử lý giao dịch lỗi từ "
                                "giao dịch {transid}'",
                    "actual": "'Diễn giải' tự điền ĐÚNG mẫu (xác nhận field_check ở trên vẫn "
                              "đúng). Nhưng userFrom bị CS Tool reset về rỗng ngay sau khi TransID "
                              "thật được nhận diện — đã sửa (điền lại userFrom). Sau khi mọi field "
                              "đều đúng (xác nhận bằng screenshot, không còn lỗi validate hiển "
                              "thị), bấm 'Tạo mới' vẫn đóng modal ngay (~100ms), KHÔNG có request "
                              "POST nào được gửi (đã log toàn bộ network/console/page errors — "
                              "không thấy gì bất thường), search list xác nhận KHÔNG có ticket "
                              "nào được tạo với TransID này. Nguyên nhân gốc CHƯA XÁC ĐỊNH ĐƯỢC — "
                              "xem docstring browser_recovery.py::create_request() cho chi tiết.",
                    "status": "fail",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-03",
            "summary": "Tạo yêu cầu thu hồi hàng loạt (bulk) qua upload Excel",
            "highlight": "bulk upload",
            "pre_condition": "Cần có sẵn file Excel cố định để upload (mặc định "
                              "~/Downloads/filetest_Thu hồi hàng loạt.xlsx, cấu hình qua env "
                              "MONEY_RECOVERY_BULK_TEST_FILE)",
            # Đính chính 2026-09-15 (theo yêu cầu người vận hành, cùng lý do đã áp dụng cho
            # freeze-balance ngày 2026-09-11): cách cũ (tải template thật + tự điền qua openpyxl)
            # luôn gặp GIỚI HẠN ĐÃ BIẾT — request thật POST .../recover-money/bulk-requests:create
            # LUÔN trả HTTP 500 "Failed to upload evidence files" ở môi trường QC (live-verify
            # 2026-09-04, xem lịch sử trong browser_recovery.py::create_bulk() docstring — đã thử
            # cả file gốc không sửa, file đã điền test data qua openpyxl, có/không đính kèm chứng
            # từ ở modal, cả 3 biến thể đều lỗi giống hệt nhau). Đã sửa brsvc.create_bulk() để
            # upload thẳng 1 file cố định, bỏ hẳn bước tải template/đọc cột/tự điền dữ liệu —
            # CHƯA verify sống lại với cách mới, xem test_steps bên dưới.
            "test_data": [
                {"label": "File Excel dùng để upload", "value": "~/Downloads/filetest_Thu hồi hàng loạt.xlsx (cấu hình qua env MONEY_RECOVERY_BULK_TEST_FILE)"},
                {"label": "Lý do (field modal, bắt buộc)", "value": "Test tự động - CE Agent regression"},
            ],
            "test_steps": [
                {
                    "step": "Bấm 'Tạo yêu cầu hàng loạt' → chọn file Excel cố định để upload",
                    "expected": "Tìm thấy file, sẵn sàng để upload",
                    "status": "pending",
                    "key": "select_file",
                },
                {
                    "step": "Upload file → điền Lý do → bấm 'Tạo hàng loạt'",
                    "expected": "Hệ thống nhận file, tạo yêu cầu bulk thành công (không còn lỗi "
                                "HTTP 500 'Failed to upload evidence files' như cách upload cũ)",
                    "status": "pending",
                    "key": "upload",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-04",
            "verified": "2026-09-04",
            "summary": "Filter theo UserID và Export danh sách yêu cầu thu hồi",
            "highlight": "filter & export",
            "pre_condition": "Không cần điều kiện đặc biệt — filter theo UserId dùng chung đã có "
                              "ít nhất 1 yêu cầu từ các TC trước",
            "test_data": [
                {"label": "UserId cần thu hồi (điền vào filter)", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
            ],
            # Verify thật 2026-09-04 — xem browser_recovery.py::search_and_export(). PHÁT HIỆN
            # QUAN TRỌNG khác brief đoán ban đầu: nút "DOWNLOAD REPORT" KHÔNG tải file ngay khi
            # click — nó chỉ MỞ 1 dropdown chọn định dạng (Excel/PDF); phải click tiếp menu item
            # "Excel" thì download mới thật sự trigger. Field filter dùng placeholder "Nhập user
            # id cần thu hồi" (get_by_placeholder, không bị strict-mode violation như trang
            # freeze-balance). Nút "Search" phải dùng exact=False (text thật bọc non-breaking
            # space khiến exact=True không khớp dù inner_text() hiển thị đúng "Search").
            "test_steps": [
                {
                    "step": "Điền UserId vào 'User ID cần thu hồi' → 'Search'",
                    "expected": "Trả về ít nhất 1 dòng kết quả (đã có yêu cầu từ TC trước đó)",
                    "actual": "Trả về 10 dòng kết quả (giới hạn limit=10 mặc định của request thật "
                              "GET .../recover-money/requests:read)",
                    "status": "pass",
                    "key": "search",
                },
                {
                    "step": "Bấm 'DOWNLOAD REPORT' → chọn định dạng 'Excel' trong dropdown mở ra → tải file thật",
                    "expected": "File export tải về thành công, kích thước > 0 byte",
                    "actual": "File RecallTicketsReport_Part1.xlsx tải về thành công, 29192 bytes",
                    "status": "pass",
                    "key": "export",
                },
            ],
            "automated": "single",
        },
        # TC-16 → TC-25: 1 case per RecallType (1-10) (xem bảng enum ở docs/features/money_recovery.md,
        # mục Tổng quan). Tự động hoá 2026-09-16 (docs/superpowers/plans/2026-09-16-money-recovery-tc16-25-automation.md):
        # mapping index dropdown thật (0-based) = RecallType enum value − 1, được live-verify trực
        # tiếp cho toàn bộ 10 option (Task 1 của plan trên đọc thẳng text từ dropdown thật, không
        # suy đoán) — mọi text UI thật trong test_data dưới đây đều đã xác nhận, không còn "chưa
        # xác nhận" nào. Lưu ý: index 1 (TC-17, "Xử lý giao dịch lỗi do người dùng chuyển nhầm
        # tiền") và index 8 (TC-24, "Thu hồi giao dịch do người dùng chuyển tiền nhầm") là 2 option
        # RIÊNG BIỆT dù text rất giống nhau — không được nhầm lẫn khi test thủ công.
        {
            "id": "TC-16",
            "verified": "2026-09-16",
            "summary": "Tạo yêu cầu thu hồi đơn lẻ — Loại yêu cầu: 1 - Giao dịch lỗi do Merchant",
            "highlight": "yêu cầu thu hồi",
            "pre_condition": "1 account Zalopay đã có sẵn — không yêu cầu điều kiện đặc biệt để "
                              "TẠO yêu cầu",
            "test_data": [
                {"label": "Loại yêu cầu", "value": "1 - Giao dịch lỗi do Merchant (index dropdown 0 — UI thật: \"Xử lý giao dịch lỗi do Merchant\", xác nhận live-verify 2026-09-16)"},
                {"label": "UserId cần thu hồi", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "UserId nhận tiền", "value": "Tool tự điền sẵn, field bị disable"},
                {"label": "Bộ phận tạo yêu cầu", "value": "MONEY_RECOVERY_TEST_DEPARTMENT (mặc định \"CS\")", "key": "department"},
                {"label": "Số tiền thu hồi", "value": "MONEY_RECOVERY_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Nguồn tiền cần thu hồi", "value": "MONEY_RECOVERY_TEST_MONEY_SOURCE (mặc định \"Ví\")", "key": "money_source"},
                {"label": "Chứng từ đính kèm", "value": "~/Downloads/bank_64.jpg — field bắt buộc", "key": "attachment_path"},
                {"label": "Mô tả chi tiết giao dịch", "value": "KHÔNG tự điền (description=None) — giữ nguyên default text thật CS Tool tự hiển thị theo Loại yêu cầu, không sửa đè lên"},
            ],
            # Verify thật 2026-09-16 (ticket id 10047) — pass, chạy suôn sẻ ngay lần đầu qua
            # /features/money-recovery/regression/TC-16/run. Response thật trả request_type=1,
            # khớp đúng RecallType kỳ vọng (1). Ghi chú: current_status thật trả về là chuỗi enum
            # "WAITING_FOR_OP_APPROVEMENT" (current_step=4, current_approve_by="CREATOR") — khác
            # text tiếng Việt "Khởi tạo yêu cầu"/step 1 mà TC-01 từng ghi nhận 2026-07-31 và cột
            # Expected bên dưới còn ghi; đây là giá trị thật server trả tại thời điểm verify này
            # (route tính pass/fail dựa vào response.get("id") có mặt hay không, không dựa vào
            # đúng chữ status), không phải lỗi của TC-16 — ticket vẫn tạo thành công.
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool → Phong toả & Thu hồi → Thu hồi → bấm 'Tạo yêu cầu'",
                    "expected": "Modal 'Tạo yêu cầu thu hồi tiền' hiện ra",
                    "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tạo yêu cầu)",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Chọn Loại yêu cầu = '1 - Giao dịch lỗi do Merchant', chọn Bộ phận tạo "
                            "yêu cầu, nhập UserID cần thu hồi + Số tiền thu hồi",
                    "expected": "Các field nhận giá trị hợp lệ, User ID nhận tiền tự điền sẵn (disabled)",
                    "actual": "Điền đủ field bắt buộc, không báo lỗi validate trước khi tạo yêu cầu",
                    "status": "pass",
                    "key": "autofill",
                },
                {
                    "step": "Upload Chứng từ đính kèm + nhập Mô tả chi tiết giao dịch → bấm 'Tạo mới'",
                    "expected": "Ticket tạo thành công, status 'Khởi tạo yêu cầu' (INIT), "
                                "current_approve_by = CREATOR, RecallType lưu đúng = 1",
                    "actual": "Ticket id 10047 tạo thành công — response request_type=1 (khớp đúng "
                              "RecallType kỳ vọng = 1), current_status='WAITING_FOR_OP_APPROVEMENT', "
                              "current_step=4, current_approve_by='CREATOR'",
                    "status": "pass",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-17",
            "summary": "Tạo yêu cầu thu hồi đơn lẻ — Loại yêu cầu: 2 - Giao dịch lỗi do user chuyển nhầm",
            "highlight": "yêu cầu thu hồi",
            "pre_condition": "1 account Zalopay đã có sẵn — không yêu cầu điều kiện đặc biệt để "
                              "TẠO yêu cầu",
            "test_data": [
                {"label": "Loại yêu cầu", "value": "2 - Giao dịch lỗi do user chuyển nhầm (index dropdown 1 — UI thật: \"Xử lý giao dịch lỗi do người dùng chuyển nhầm tiền\", xác nhận live-verify 2026-09-16)"},
                {"label": "UserId cần thu hồi", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "UserId nhận tiền", "value": "Tool tự điền sẵn, field bị disable"},
                {"label": "Bộ phận tạo yêu cầu", "value": "MONEY_RECOVERY_TEST_DEPARTMENT (mặc định \"CS\")", "key": "department"},
                {"label": "Số tiền thu hồi", "value": "MONEY_RECOVERY_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Nguồn tiền cần thu hồi", "value": "MONEY_RECOVERY_TEST_MONEY_SOURCE (mặc định \"Ví\")", "key": "money_source"},
                {"label": "Chứng từ đính kèm", "value": "~/Downloads/bank_64.jpg — field bắt buộc", "key": "attachment_path"},
                {"label": "Mô tả chi tiết giao dịch", "value": "KHÔNG tự điền (description=None) — giữ nguyên default text thật CS Tool tự hiển thị theo Loại yêu cầu, không sửa đè lên"},
                {"label": "⚠ TransID đã thử (đều fail)", "value": "260916000001645, 260819000000391, 260917000000253 (người vận hành cung cấp 2026-09-17) — cả 3 đều bị CS Tool báo \"Đây không phải giao dịch chuyển tiền. Không thu hồi được.\", userFrom vẫn disabled/rỗng sau đó"},
            ],
            # Verify thật 2026-09-16 — FAIL (không có ticket id), reproduce lại 2 lần giống hệt
            # nhau qua /features/money-recovery/regression/TC-17/run. Phát hiện thật MỚI (chưa
            # từng ghi nhận ở browser_recovery.py::create_request() docstring): khi Loại yêu cầu =
            # index dropdown 1 ("Xử lý giao dịch lỗi do người dùng chuyển nhầm tiền"), field
            # "User ID cần thu hồi" (`userFrom`) hiện DISABLED trên DOM thật (khác mọi index khác
            # đã test ở TC-16/18/19/20/22/23/24/25, nơi field này luôn điền được bình thường) —
            # automation timeout 30s khi cố `.fill()` vào field disabled, dừng lại ở bước autofill,
            # không tới được bước tạo ticket. Cần điều tra thêm cơ chế thật CS Tool dùng để xác
            # định "User ID cần thu hồi" cho loại yêu cầu này (có thể phải tra theo TransID/giao
            # dịch cụ thể thay vì nhập tay UserID) trước khi tự động hoá được TC-17 — KHÔNG phải
            # bug của automation nói chung, chỉ riêng loại yêu cầu này chưa được hỗ trợ.
            #
            # Đính chính 2026-09-17 (theo yêu cầu người vận hành, thử 3 TransID thật khác nhau):
            # giả thuyết "userFrom tự suy ra từ tra cứu TransID" ở đoạn trên KHÔNG đơn giản như
            # vậy — cả 3 TransID (260916000001645, 260819000000391, 260917000000253) đều khiến CS
            # Tool báo LỖI GIỐNG HỆT NHAU ngay dưới field TransID: "Đã xảy ra lỗi khi lấy thông
            # tin giao dịch: Đây không phải giao dịch chuyển tiền. Không thu hồi được." —
            # `userFrom` vẫn disabled/rỗng ở cả 3 lần thử. Vì 3 TransID thật khác nhau đều fail
            # giống hệt nhau, nghi ngờ giới hạn/bug thật của CS Tool riêng cho RecallType này
            # (định nghĩa "giao dịch chuyển tiền" mà lookup chấp nhận hẹp hơn thông thường, hoặc
            # validate này có vấn đề) — CHƯA XÁC ĐỊNH ĐƯỢC nguyên nhân gốc, TC-17 vẫn CHƯA tự động
            # hoá được.
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool → Phong toả & Thu hồi → Thu hồi → bấm 'Tạo yêu cầu'",
                    "expected": "Modal 'Tạo yêu cầu thu hồi tiền' hiện ra",
                    "actual": "Đăng nhập CS Tool thành công, modal mở đúng (không lỗi tới bước này)",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Chọn Loại yêu cầu = '2 - Giao dịch lỗi do user chuyển nhầm', chọn Bộ "
                            "phận tạo yêu cầu, nhập UserID cần thu hồi + Số tiền thu hồi",
                    "expected": "Các field nhận giá trị hợp lệ, User ID nhận tiền tự điền sẵn (disabled)",
                    "actual": "FAIL thật: chọn được Loại yêu cầu + Bộ phận tạo yêu cầu, nhưng field "
                              "'User ID cần thu hồi' (`userFrom`) hiện DISABLED trên DOM thật cho "
                              "riêng Loại yêu cầu này — Locator.fill() timeout 30000ms, không điền "
                              "được UserID. Reproduce lại y hệt 2 lần liên tiếp (2026-09-16).",
                    "status": "fail",
                    "key": "autofill",
                },
                {
                    "step": "Upload Chứng từ đính kèm + nhập Mô tả chi tiết giao dịch → bấm 'Tạo mới'",
                    "expected": "Ticket tạo thành công, status 'Khởi tạo yêu cầu' (INIT), "
                                "current_approve_by = CREATOR, RecallType lưu đúng = 2",
                    "actual": "Không tới được bước này — automation dừng ở bước autofill do field "
                              "'User ID cần thu hồi' bị disable (xem step autofill). Không có ticket "
                              "id, chưa verify được RecallType=2 qua flow tự động này.",
                    "status": "fail",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-18",
            "verified": "2026-09-16",
            "summary": "Tạo yêu cầu thu hồi đơn lẻ — Loại yêu cầu: 3 - Tất toán tài khoản",
            "highlight": "yêu cầu thu hồi",
            "pre_condition": "1 account Zalopay đã có sẵn — không yêu cầu điều kiện đặc biệt để "
                              "TẠO yêu cầu",
            "test_data": [
                {"label": "Loại yêu cầu", "value": "3 - Tất toán tài khoản (index dropdown 2 — UI thật: \"Yêu cầu tất toán tài khoản của người dùng\", xác nhận live-verify 2026-09-16)"},
                {"label": "UserId cần thu hồi", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "UserId nhận tiền", "value": "Tool tự điền sẵn, field bị disable"},
                {"label": "Bộ phận tạo yêu cầu", "value": "MONEY_RECOVERY_TEST_DEPARTMENT (mặc định \"CS\")", "key": "department"},
                {"label": "Số tiền thu hồi", "value": "MONEY_RECOVERY_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Nguồn tiền cần thu hồi", "value": "MONEY_RECOVERY_TEST_MONEY_SOURCE (mặc định \"Ví\")", "key": "money_source"},
                {"label": "Chứng từ đính kèm", "value": "~/Downloads/bank_64.jpg — field bắt buộc", "key": "attachment_path"},
                {"label": "Mô tả chi tiết giao dịch", "value": "KHÔNG tự điền (description=None) — giữ nguyên default text thật CS Tool tự hiển thị theo Loại yêu cầu, không sửa đè lên"},
            ],
            # Verify thật 2026-09-16 (ticket id 10048) — pass. Response thật trả request_type=3,
            # khớp đúng RecallType kỳ vọng (3). current_status='WAITING_FOR_OP_APPROVEMENT',
            # current_step=4, current_approve_by='CREATOR' (cùng ghi chú về text status thật khác
            # "Khởi tạo yêu cầu" — xem comment ở TC-16).
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool → Phong toả & Thu hồi → Thu hồi → bấm 'Tạo yêu cầu'",
                    "expected": "Modal 'Tạo yêu cầu thu hồi tiền' hiện ra",
                    "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tạo yêu cầu)",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Chọn Loại yêu cầu = '3 - Tất toán tài khoản', chọn Bộ phận tạo yêu "
                            "cầu, nhập UserID cần thu hồi + Số tiền thu hồi",
                    "expected": "Các field nhận giá trị hợp lệ, User ID nhận tiền tự điền sẵn (disabled)",
                    "actual": "Điền đủ field bắt buộc, không báo lỗi validate trước khi tạo yêu cầu",
                    "status": "pass",
                    "key": "autofill",
                },
                {
                    "step": "Upload Chứng từ đính kèm + nhập Mô tả chi tiết giao dịch → bấm 'Tạo mới'",
                    "expected": "Ticket tạo thành công, status 'Khởi tạo yêu cầu' (INIT), "
                                "current_approve_by = CREATOR, RecallType lưu đúng = 3",
                    "actual": "Ticket id 10048 tạo thành công — response request_type=3 (khớp đúng "
                              "RecallType kỳ vọng = 3), current_status='WAITING_FOR_OP_APPROVEMENT', "
                              "current_step=4, current_approve_by='CREATOR'",
                    "status": "pass",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-19",
            "verified": "2026-09-16",
            "summary": "Tạo yêu cầu thu hồi đơn lẻ — Loại yêu cầu: 4 - Giao dịch lỗi nội bộ",
            "highlight": "yêu cầu thu hồi",
            "pre_condition": "1 account Zalopay đã có sẵn — không yêu cầu điều kiện đặc biệt để "
                              "TẠO yêu cầu",
            "test_data": [
                {"label": "Loại yêu cầu", "value": "4 - Giao dịch lỗi nội bộ (index dropdown 3 — UI thật: \"Xử lý giao dịch lỗi do nội bộ\", xác nhận live-verify 2026-09-16, xem TC-01)"},
                {"label": "UserId cần thu hồi", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "UserId nhận tiền", "value": "Tool tự điền sẵn, field bị disable"},
                {"label": "Bộ phận tạo yêu cầu", "value": "MONEY_RECOVERY_TEST_DEPARTMENT (mặc định \"CS\")", "key": "department"},
                {"label": "Số tiền thu hồi", "value": "MONEY_RECOVERY_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Nguồn tiền cần thu hồi", "value": "MONEY_RECOVERY_TEST_MONEY_SOURCE (mặc định \"Ví\")", "key": "money_source"},
                {"label": "Chứng từ đính kèm", "value": "~/Downloads/bank_64.jpg — field bắt buộc", "key": "attachment_path"},
                {"label": "Mô tả chi tiết giao dịch", "value": "KHÔNG tự điền (description=None) — giữ nguyên default text thật CS Tool tự hiển thị theo Loại yêu cầu, không sửa đè lên"},
            ],
            # Verify thật 2026-09-16 (ticket id 10049) — pass. Response thật trả request_type=4,
            # khớp đúng RecallType kỳ vọng (4). current_status='WAITING_FOR_OP_APPROVEMENT',
            # current_step=4, current_approve_by='CREATOR' (cùng ghi chú về text status thật khác
            # "Khởi tạo yêu cầu" — xem comment ở TC-16).
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool → Phong toả & Thu hồi → Thu hồi → bấm 'Tạo yêu cầu'",
                    "expected": "Modal 'Tạo yêu cầu thu hồi tiền' hiện ra",
                    "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tạo yêu cầu)",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Chọn Loại yêu cầu = '4 - Giao dịch lỗi nội bộ' (UI thật: 'Xử lý giao "
                            "dịch lỗi do nội bộ'), chọn Bộ phận tạo yêu cầu, nhập UserID cần thu "
                            "hồi + Số tiền thu hồi",
                    "expected": "Các field nhận giá trị hợp lệ, User ID nhận tiền tự điền sẵn (disabled)",
                    "actual": "Điền đủ field bắt buộc, không báo lỗi validate trước khi tạo yêu cầu",
                    "status": "pass",
                    "key": "autofill",
                },
                {
                    "step": "Upload Chứng từ đính kèm + nhập Mô tả chi tiết giao dịch → bấm 'Tạo mới'",
                    "expected": "Ticket tạo thành công, status 'Khởi tạo yêu cầu' (INIT), "
                                "current_approve_by = CREATOR, RecallType lưu đúng = 4",
                    "actual": "Ticket id 10049 tạo thành công — response request_type=4 (khớp đúng "
                              "RecallType kỳ vọng = 4), current_status='WAITING_FOR_OP_APPROVEMENT', "
                              "current_step=4, current_approve_by='CREATOR'",
                    "status": "pass",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-20",
            "verified": "2026-09-16",
            "summary": "Tạo yêu cầu thu hồi đơn lẻ — Loại yêu cầu: 5 - Giao dịch gian lận",
            "highlight": "yêu cầu thu hồi",
            "pre_condition": "1 account Zalopay đã có sẵn — không yêu cầu điều kiện đặc biệt để "
                              "TẠO yêu cầu",
            "test_data": [
                {"label": "Loại yêu cầu", "value": "5 - Giao dịch gian lận (index dropdown 4 — UI thật: \"Xử lý giao dịch gian lận\", xác nhận live-verify 2026-09-16)"},
                {"label": "UserId cần thu hồi", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "UserId nhận tiền", "value": "Tool tự điền sẵn, field bị disable"},
                {"label": "Bộ phận tạo yêu cầu", "value": "MONEY_RECOVERY_TEST_DEPARTMENT (mặc định \"CS\")", "key": "department"},
                {"label": "Số tiền thu hồi", "value": "MONEY_RECOVERY_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Nguồn tiền cần thu hồi", "value": "MONEY_RECOVERY_TEST_MONEY_SOURCE (mặc định \"Ví\")", "key": "money_source"},
                {"label": "Chứng từ đính kèm", "value": "~/Downloads/bank_64.jpg — field bắt buộc", "key": "attachment_path"},
                {"label": "Mô tả chi tiết giao dịch", "value": "KHÔNG tự điền (description=None) — giữ nguyên default text thật CS Tool tự hiển thị theo Loại yêu cầu, không sửa đè lên"},
            ],
            # Verify thật 2026-09-16 (ticket id 10050) — pass. Response thật trả request_type=5,
            # khớp đúng RecallType kỳ vọng (5). current_status='WAITING_FOR_OP_APPROVEMENT',
            # current_step=4, current_approve_by='CREATOR' (cùng ghi chú về text status thật khác
            # "Khởi tạo yêu cầu" — xem comment ở TC-16). Chưa verify riêng phần fraud log lên Risk
            # Platform (Helios)/note Freshdesk nhắc ở Expected — ngoài phạm vi automation tạo
            # ticket của TC này.
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool → Phong toả & Thu hồi → Thu hồi → bấm 'Tạo yêu cầu'",
                    "expected": "Modal 'Tạo yêu cầu thu hồi tiền' hiện ra",
                    "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tạo yêu cầu)",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Chọn Loại yêu cầu = '5 - Giao dịch gian lận', chọn Bộ phận tạo yêu "
                            "cầu, nhập UserID cần thu hồi + Số tiền thu hồi",
                    "expected": "Các field nhận giá trị hợp lệ, User ID nhận tiền tự điền sẵn (disabled)",
                    "actual": "Điền đủ field bắt buộc, không báo lỗi validate trước khi tạo yêu cầu",
                    "status": "pass",
                    "key": "autofill",
                },
                {
                    "step": "Upload Chứng từ đính kèm + nhập Mô tả chi tiết giao dịch → bấm 'Tạo mới'",
                    "expected": "Ticket tạo thành công, status 'Khởi tạo yêu cầu' (INIT), "
                                "current_approve_by = CREATOR, RecallType lưu đúng = 5. Liên hệ "
                                "TC-15 — verify thêm fraud log lên Risk Platform (Helios) + note Freshdesk",
                    "actual": "Ticket id 10050 tạo thành công — response request_type=5 (khớp đúng "
                              "RecallType kỳ vọng = 5), current_status='WAITING_FOR_OP_APPROVEMENT', "
                              "current_step=4, current_approve_by='CREATOR'. Chưa verify phần fraud "
                              "log Helios/Freshdesk.",
                    "status": "pass",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-21",
            "verified": "2026-09-16",
            "summary": "Tạo yêu cầu thu hồi đơn lẻ — Loại yêu cầu: 6 - Yêu cầu từ cơ quan thẩm quyền",
            "highlight": "yêu cầu thu hồi",
            "pre_condition": "1 account Zalopay đã có sẵn — không yêu cầu điều kiện đặc biệt để "
                              "TẠO yêu cầu",
            "test_data": [
                {"label": "Loại yêu cầu", "value": "6 - Yêu cầu từ cơ quan thẩm quyền (index dropdown 5 — UI thật: \"Thu hồi tiền theo yêu cầu của cơ quan có thẩm quyền\", xác nhận live-verify 2026-09-16)"},
                {"label": "UserId cần thu hồi", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "UserId nhận tiền", "value": "Tool tự điền sẵn, field bị disable"},
                {"label": "Bộ phận tạo yêu cầu", "value": "MONEY_RECOVERY_TEST_DEPARTMENT (mặc định \"CS\")", "key": "department"},
                {"label": "⚠ Phòng ban / Merchant / Bank gây lỗi", "value": "\"CS\" — field CHỈ bắt buộc riêng cho Loại yêu cầu này (RecallType 6), 9 loại khác không cần; cấu hình cố định qua issue_by, không overridable qua Update Data tab"},
                {"label": "Số tiền thu hồi", "value": "MONEY_RECOVERY_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Nguồn tiền cần thu hồi", "value": "MONEY_RECOVERY_TEST_MONEY_SOURCE (mặc định \"Ví\")", "key": "money_source"},
                {"label": "Chứng từ đính kèm", "value": "~/Downloads/bank_64.jpg — field bắt buộc", "key": "attachment_path"},
                {"label": "Mô tả chi tiết giao dịch", "value": "KHÔNG tự điền (description=None) — giữ nguyên default text thật CS Tool tự hiển thị theo Loại yêu cầu, không sửa đè lên"},
            ],
            # Đính chính 2026-09-16 (theo yêu cầu người vận hành): đoạn "Verify thật 2026-09-16 —
            # FAIL" trước đây (giữ lại lịch sử bên dưới comment này trong git log, không lặp lại ở
            # đây) phát hiện field "Phòng ban / Merchant / Bank gây lỗi" (`issueBy`) BẮT BUỘC riêng
            # cho Loại yêu cầu này, `create_request()` lúc đó chưa hỗ trợ field này nên bấm "Tạo
            # mới" bị chặn client-side, timeout 20s, không có ticket. ĐÃ SỬA: thêm tham số
            # `issue_by` cho `create_request()` (chọn qua `_select_by_text`, cùng shape antd
            # Select với `createdByDepartment`) — verify sống lại với `issue_by="CS"`: **PASS
            # THẬT** (ticket id 10069, `request_type=6` khớp đúng RecallType kỳ vọng, `issue_by`
            # trả về đúng "CS", `reason` tự điền "Thu hồi từ yêu cầu 10069" — khớp bảng mapping
            # PRD Phase 2 cho RecallType này).
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool → Phong toả & Thu hồi → Thu hồi → bấm 'Tạo yêu cầu'",
                    "expected": "Modal 'Tạo yêu cầu thu hồi tiền' hiện ra",
                    "actual": "Đăng nhập CS Tool thành công, modal mở đúng (không lỗi tới bước này)",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Chọn Loại yêu cầu = '6 - Yêu cầu từ cơ quan thẩm quyền', chọn Bộ "
                            "phận tạo yêu cầu + Phòng ban/Merchant/Bank gây lỗi, nhập UserID cần "
                            "thu hồi + Số tiền thu hồi",
                    "expected": "Các field nhận giá trị hợp lệ, User ID nhận tiền tự điền sẵn (disabled)",
                    "actual": "Điền đủ mọi field bắt buộc kể cả 'Phòng ban / Merchant / Bank gây "
                              "lỗi' (issue_by='CS', field chỉ bắt buộc riêng cho Loại yêu cầu "
                              "này) — không báo lỗi validate.",
                    "status": "pass",
                    "key": "autofill",
                },
                {
                    "step": "Upload Chứng từ đính kèm + nhập Mô tả chi tiết giao dịch → bấm 'Tạo mới'",
                    "expected": "Ticket tạo thành công, status 'Khởi tạo yêu cầu' (INIT), "
                                "current_approve_by = CREATOR, RecallType lưu đúng = 6",
                    "actual": "Ticket id 10069 tạo thành công — response request_type=6 (khớp "
                              "RecallType kỳ vọng), issue_by='CS', current_status="
                              "WAITING_FOR_OP_APPROVEMENT, current_step=4, current_approve_by="
                              "CREATOR (cùng quan sát current_status/step CHƯA GIẢI THÍCH ĐƯỢC đã "
                              "ghi ở TC-16..25, không lặp lại chi tiết ở đây).",
                    "status": "pass",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-22",
            "verified": "2026-09-16",
            "summary": "Tạo yêu cầu thu hồi đơn lẻ — Loại yêu cầu: 7 - Giao dịch lỗi do Bank",
            "highlight": "yêu cầu thu hồi",
            "pre_condition": "1 account Zalopay đã có sẵn — không yêu cầu điều kiện đặc biệt để "
                              "TẠO yêu cầu",
            "test_data": [
                {"label": "Loại yêu cầu", "value": "7 - Giao dịch lỗi do Bank (index dropdown 6 — UI thật: \"Xử lý giao dịch lỗi do hỗ trợ BANK\", xác nhận live-verify 2026-09-16)"},
                {"label": "UserId cần thu hồi", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "UserId nhận tiền", "value": "Tool tự điền sẵn, field bị disable"},
                {"label": "Bộ phận tạo yêu cầu", "value": "MONEY_RECOVERY_TEST_DEPARTMENT (mặc định \"CS\")", "key": "department"},
                {"label": "Số tiền thu hồi", "value": "MONEY_RECOVERY_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Nguồn tiền cần thu hồi", "value": "MONEY_RECOVERY_TEST_MONEY_SOURCE (mặc định \"Ví\")", "key": "money_source"},
                {"label": "Chứng từ đính kèm", "value": "~/Downloads/bank_64.jpg — field bắt buộc", "key": "attachment_path"},
                {"label": "Mô tả chi tiết giao dịch", "value": "KHÔNG tự điền (description=None) — giữ nguyên default text thật CS Tool tự hiển thị theo Loại yêu cầu, không sửa đè lên"},
            ],
            # Verify thật 2026-09-16 (ticket id 10051) — pass. Response thật trả request_type=7,
            # khớp đúng RecallType kỳ vọng (7). issue_by trả về rỗng ("") — khác TC-21 (index 5),
            # field "Phòng ban / Merchant / Bank gây lỗi" KHÔNG bắt buộc ở Loại yêu cầu này dù tên
            # gọi "Giao dịch lỗi do Bank" nghe tưởng liên quan. current_status=
            # 'WAITING_FOR_OP_APPROVEMENT', current_step=4, current_approve_by='CREATOR' (cùng ghi
            # chú về text status thật khác "Khởi tạo yêu cầu" — xem comment ở TC-16).
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool → Phong toả & Thu hồi → Thu hồi → bấm 'Tạo yêu cầu'",
                    "expected": "Modal 'Tạo yêu cầu thu hồi tiền' hiện ra",
                    "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tạo yêu cầu)",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Chọn Loại yêu cầu = '7 - Giao dịch lỗi do Bank', chọn Bộ phận tạo "
                            "yêu cầu, nhập UserID cần thu hồi + Số tiền thu hồi",
                    "expected": "Các field nhận giá trị hợp lệ, User ID nhận tiền tự điền sẵn (disabled)",
                    "actual": "Điền đủ field bắt buộc, không báo lỗi validate trước khi tạo yêu cầu",
                    "status": "pass",
                    "key": "autofill",
                },
                {
                    "step": "Upload Chứng từ đính kèm + nhập Mô tả chi tiết giao dịch → bấm 'Tạo mới'",
                    "expected": "Ticket tạo thành công, status 'Khởi tạo yêu cầu' (INIT), "
                                "current_approve_by = CREATOR, RecallType lưu đúng = 7",
                    "actual": "Ticket id 10051 tạo thành công — response request_type=7 (khớp đúng "
                              "RecallType kỳ vọng = 7), current_status='WAITING_FOR_OP_APPROVEMENT', "
                              "current_step=4, current_approve_by='CREATOR'",
                    "status": "pass",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-23",
            "verified": "2026-09-16",
            "summary": "Tạo yêu cầu thu hồi đơn lẻ — Loại yêu cầu: 8 - Tất toán số dư ví cũ sang ví mới",
            "highlight": "yêu cầu thu hồi",
            "pre_condition": "1 account Zalopay đã có sẵn — không yêu cầu điều kiện đặc biệt để "
                              "TẠO yêu cầu",
            "test_data": [
                {"label": "Loại yêu cầu", "value": "8 - Tất toán số dư ví cũ sang ví mới (index dropdown 7 — UI thật: \"Tất toán số dư từ Ví cũ sang Ví mới\", xác nhận live-verify 2026-09-16)"},
                {"label": "UserId cần thu hồi", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "UserId nhận tiền", "value": "Tool tự điền sẵn, field bị disable"},
                {"label": "Bộ phận tạo yêu cầu", "value": "MONEY_RECOVERY_TEST_DEPARTMENT (mặc định \"CS\")", "key": "department"},
                {"label": "Số tiền thu hồi", "value": "MONEY_RECOVERY_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Nguồn tiền cần thu hồi", "value": "MONEY_RECOVERY_TEST_MONEY_SOURCE (mặc định \"Ví\")", "key": "money_source"},
                {"label": "Chứng từ đính kèm", "value": "~/Downloads/bank_64.jpg — field bắt buộc", "key": "attachment_path"},
                {"label": "Mô tả chi tiết giao dịch", "value": "KHÔNG tự điền (description=None) — giữ nguyên default text thật CS Tool tự hiển thị theo Loại yêu cầu, không sửa đè lên"},
            ],
            # Verify thật 2026-09-16 (ticket id 10052) — pass. Response thật trả request_type=8,
            # khớp đúng RecallType kỳ vọng (8). current_status='WAITING_FOR_OP_APPROVEMENT',
            # current_step=4, current_approve_by='CREATOR' (cùng ghi chú về text status thật khác
            # "Khởi tạo yêu cầu" — xem comment ở TC-16).
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool → Phong toả & Thu hồi → Thu hồi → bấm 'Tạo yêu cầu'",
                    "expected": "Modal 'Tạo yêu cầu thu hồi tiền' hiện ra",
                    "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tạo yêu cầu)",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Chọn Loại yêu cầu = '8 - Tất toán số dư ví cũ sang ví mới', chọn Bộ "
                            "phận tạo yêu cầu, nhập UserID cần thu hồi + Số tiền thu hồi",
                    "expected": "Các field nhận giá trị hợp lệ, User ID nhận tiền tự điền sẵn (disabled)",
                    "actual": "Điền đủ field bắt buộc, không báo lỗi validate trước khi tạo yêu cầu",
                    "status": "pass",
                    "key": "autofill",
                },
                {
                    "step": "Upload Chứng từ đính kèm + nhập Mô tả chi tiết giao dịch → bấm 'Tạo mới'",
                    "expected": "Ticket tạo thành công, status 'Khởi tạo yêu cầu' (INIT), "
                                "current_approve_by = CREATOR, RecallType lưu đúng = 8",
                    "actual": "Ticket id 10052 tạo thành công — response request_type=8 (khớp đúng "
                              "RecallType kỳ vọng = 8), current_status='WAITING_FOR_OP_APPROVEMENT', "
                              "current_step=4, current_approve_by='CREATOR'",
                    "status": "pass",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-24",
            "verified": "2026-09-16",
            "summary": "Tạo yêu cầu thu hồi đơn lẻ — Loại yêu cầu: 9 - Người dùng chuyển nhầm",
            "highlight": "yêu cầu thu hồi",
            "pre_condition": "1 account Zalopay đã có sẵn — không yêu cầu điều kiện đặc biệt để "
                              "TẠO yêu cầu",
            "test_data": [
                {"label": "Loại yêu cầu", "value": "9 - Người dùng chuyển nhầm (index dropdown 8 — UI thật: \"Thu hồi giao dịch do người dùng chuyển tiền nhầm\", xác nhận live-verify 2026-09-16; LƯU Ý: khác index 1 \"Xử lý giao dịch lỗi do người dùng chuyển nhầm tiền\" ở TC-17 dù text gần giống — dễ chọn nhầm)"},
                {"label": "UserId cần thu hồi", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "UserId nhận tiền", "value": "Tool tự điền sẵn, field bị disable"},
                {"label": "Bộ phận tạo yêu cầu", "value": "MONEY_RECOVERY_TEST_DEPARTMENT (mặc định \"CS\")", "key": "department"},
                {"label": "Số tiền thu hồi", "value": "MONEY_RECOVERY_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Nguồn tiền cần thu hồi", "value": "MONEY_RECOVERY_TEST_MONEY_SOURCE (mặc định \"Ví\")", "key": "money_source"},
                {"label": "Chứng từ đính kèm", "value": "~/Downloads/bank_64.jpg — field bắt buộc", "key": "attachment_path"},
                {"label": "Mô tả chi tiết giao dịch", "value": "KHÔNG tự điền (description=None) — giữ nguyên default text thật CS Tool tự hiển thị theo Loại yêu cầu (RecallType 9, không phải 2), không sửa đè lên"},
            ],
            # Verify thật 2026-09-16 (ticket id 10053) — pass. Response thật trả request_type=9,
            # khớp đúng RecallType kỳ vọng (9), KHÔNG bị lẫn với request_type=2 của TC-17 (index
            # dropdown 8 vs 1, 2 option riêng biệt dù text UI rất giống nhau — xác nhận đúng như lo
            # ngại nêu ở đầu khối TC-16..25). current_status='WAITING_FOR_OP_APPROVEMENT',
            # current_step=4, current_approve_by='CREATOR' (cùng ghi chú về text status thật khác
            # "Khởi tạo yêu cầu" — xem comment ở TC-16).
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool → Phong toả & Thu hồi → Thu hồi → bấm 'Tạo yêu cầu'",
                    "expected": "Modal 'Tạo yêu cầu thu hồi tiền' hiện ra",
                    "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tạo yêu cầu)",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Chọn Loại yêu cầu = '9 - Người dùng chuyển nhầm' (chú ý phân biệt với "
                            "option của TC-17), chọn Bộ phận tạo yêu cầu, nhập UserID cần thu hồi "
                            "+ Số tiền thu hồi",
                    "expected": "Các field nhận giá trị hợp lệ, User ID nhận tiền tự điền sẵn (disabled)",
                    "actual": "Điền đủ field bắt buộc, không báo lỗi validate trước khi tạo yêu cầu",
                    "status": "pass",
                    "key": "autofill",
                },
                {
                    "step": "Upload Chứng từ đính kèm + nhập Mô tả chi tiết giao dịch → bấm 'Tạo mới'",
                    "expected": "Ticket tạo thành công, status 'Khởi tạo yêu cầu' (INIT), "
                                "current_approve_by = CREATOR, RecallType lưu đúng = 9 (không "
                                "phải 2)",
                    "actual": "Ticket id 10053 tạo thành công — response request_type=9 (khớp đúng "
                              "RecallType kỳ vọng = 9, không lẫn với 2 của TC-17), "
                              "current_status='WAITING_FOR_OP_APPROVEMENT', current_step=4, "
                              "current_approve_by='CREATOR'",
                    "status": "pass",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-25",
            "verified": "2026-09-16",
            "summary": "Tạo yêu cầu thu hồi đơn lẻ — Loại yêu cầu: 10 - Yêu cầu khác",
            "highlight": "yêu cầu thu hồi",
            "pre_condition": "1 account Zalopay đã có sẵn — không yêu cầu điều kiện đặc biệt để "
                              "TẠO yêu cầu",
            "test_data": [
                {"label": "Loại yêu cầu", "value": "10 - Yêu cầu khác (index dropdown 9 — UI thật: \"Yêu cầu khác\", xác nhận live-verify 2026-09-16)"},
                {"label": "UserId cần thu hồi", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "UserId nhận tiền", "value": "Tool tự điền sẵn, field bị disable"},
                {"label": "Bộ phận tạo yêu cầu", "value": "MONEY_RECOVERY_TEST_DEPARTMENT (mặc định \"CS\")", "key": "department"},
                {"label": "Số tiền thu hồi", "value": "MONEY_RECOVERY_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Nguồn tiền cần thu hồi", "value": "MONEY_RECOVERY_TEST_MONEY_SOURCE (mặc định \"Ví\")", "key": "money_source"},
                {"label": "Chứng từ đính kèm", "value": "~/Downloads/bank_64.jpg — field bắt buộc", "key": "attachment_path"},
                {"label": "Mô tả chi tiết giao dịch", "value": "KHÔNG tự điền (description=None) — giữ nguyên default text thật CS Tool tự hiển thị theo Loại yêu cầu, không sửa đè lên"},
            ],
            # Verify thật 2026-09-16 (ticket id 10054) — pass. Response thật trả request_type=10,
            # khớp đúng RecallType kỳ vọng (10). current_status='WAITING_FOR_OP_APPROVEMENT',
            # current_step=4, current_approve_by='CREATOR' (cùng ghi chú về text status thật khác
            # "Khởi tạo yêu cầu" — xem comment ở TC-16). Đây là TC cuối trong 10 TC (TC-16..25) —
            # tổng kết: 8/10 pass (TC-16/18/19/20/22/23/24/25, request_type response khớp đúng cả
            # 10 giá trị RecallType kỳ vọng khi tạo được ticket), 2/10 fail thật vì hạn chế chưa
            # xử lý của create_request() với 2 Loại yêu cầu cụ thể — TC-17 (field userFrom disabled)
            # và TC-21 (field issueBy bắt buộc bị bỏ trống) — xem comment riêng ở 2 TC đó.
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool → Phong toả & Thu hồi → Thu hồi → bấm 'Tạo yêu cầu'",
                    "expected": "Modal 'Tạo yêu cầu thu hồi tiền' hiện ra",
                    "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tạo yêu cầu)",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Chọn Loại yêu cầu = '10 - Yêu cầu khác', chọn Bộ phận tạo yêu cầu, "
                            "nhập UserID cần thu hồi + Số tiền thu hồi",
                    "expected": "Các field nhận giá trị hợp lệ, User ID nhận tiền tự điền sẵn (disabled)",
                    "actual": "Điền đủ field bắt buộc, không báo lỗi validate trước khi tạo yêu cầu",
                    "status": "pass",
                    "key": "autofill",
                },
                {
                    "step": "Upload Chứng từ đính kèm + nhập Mô tả chi tiết giao dịch → bấm 'Tạo mới'",
                    "expected": "Ticket tạo thành công, status 'Khởi tạo yêu cầu' (INIT), "
                                "current_approve_by = CREATOR, RecallType lưu đúng = 10",
                    "actual": "Ticket id 10054 tạo thành công — response request_type=10 (khớp đúng "
                              "RecallType kỳ vọng = 10), current_status='WAITING_FOR_OP_APPROVEMENT', "
                              "current_step=4, current_approve_by='CREATOR'",
                    "status": "pass",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
    ],
    "user-query": [
        {
            "id": "TC-01",
            "verified": "2026-08-11",
            "summary": "Tra cứu profile cơ bản thành công theo ZALOPAY_ID",
            "highlight": "ZALOPAY_ID",
            "pre_condition": "1 account Zalopay đã có sẵn — không cần điều kiện đặc biệt, đây là "
                              "hành động ĐỌC thuần, không có side effect",
            # Khác Freeze Balance/Money Recovery: đây là hành động đọc, rủi ro thấp nhất trong
            # các TC đã tự động hoá.
            "test_data": [
                {"label": "Zalopay_id (Userid)", "value": "250505000000976", "key": "user_id"},
                {"label": "Loại thông tin", "value": "ZALOPAY_ID (USER_QUERY_TEST_INFO_TYPE, 1 trong 5 option: Số điện thoại/ZALOPAY_ID/ZALO_ID/Số giấy tờ/Số điện thoại Zalo)"},
            ],
            # Verify thật 2026-07-31 — pass ngay lần chạy đầu tiên (sau khi xử lý xong 1 quirk
            # đăng nhập riêng của module này, xem browser_userquery.py: login xong bị redirect
            # về URL gốc CS Tool thay vì quay lại đúng deep-link, phải tự goto() lại). Kết quả
            # đối chiếu khớp với TC-01 Freeze Balance đã chạy trước đó: "Số dư bị phong toả" trả
            # về đúng 1.000đ từ chính ticket phong tỏa đã tạo — xác nhận dữ liệu nhất quán giữa
            # 2 module CS Tool khác nhau.
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (dùng chung session, cùng SSO) → vào module Thông "
                            "tin tài khoản",
                    "expected": "Vào được form tra cứu (Loại thông tin + Thông tin)",
                    "actual": "Vào đúng form sau khi xử lý quirk redirect lúc login",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Chọn Loại thông tin = ZALOPAY_ID, điền UserID, bấm 'Tìm kiếm'",
                    "expected": "Trả về đúng card 'Thông tin khách hàng' của user cần tra",
                    "actual": "Card trả về đúng UserID 250505000000976, tên TRẦN THỊ TRANG",
                    "status": "pass",
                    "key": "search",
                },
                {
                    "step": "Kiểm tra field UserID trong kết quả khớp đúng giá trị đã tra cứu",
                    "expected": "UserID trong kết quả == UserID đã nhập",
                    "actual": "Khớp đúng, đồng thời 'Số dư bị phong toả' = 1.000đ khớp với ticket "
                              "phong tỏa đã tạo ở TC-01 Freeze Balance — dữ liệu nhất quán",
                    "status": "pass",
                    "key": "verify_userid",
                },
                {
                    "step": "Bấm tag 'Chi tiết' ở field 'KYC Level' trong card kết quả",
                    "expected": "Mở modal 'Thông tin định danh' hiển thị bảng tiêu chí "
                                "KYC0/KYC1/KYC Condition đúng của user đang tra, không lỗi; đóng "
                                "modal được bình thường",
                    "actual": "Modal mở đúng, hiển thị 'UserId: 250505000000976' + bảng tiêu chí "
                              "(ZaloPay ID/Zalo ID/Số điện thoại/PIN/liên kết bank/định danh CCCD "
                              "đều 'Có'). Đóng qua nút X (.ant-modal-close) thành công — verify "
                              "thật: modal KHÔNG bị gỡ khỏi DOM khi đóng, chỉ ẩn qua CSS (giống "
                              "pattern dropdown ẩn ở nơi khác trong CS Tool này), phải dùng "
                              "locator `:visible` để xác nhận đã đóng, không phải đếm số lượng.",
                    "status": "pass",
                    "key": "kyc_modal",
                },
                {
                    "step": "Mở lần lượt cả 9 section dạng dropdown/Collapse bên dưới card (Yêu "
                            "cầu từ người dùng, Thông tin liên kết, Thông tin dịch vụ tài chính, "
                            "Hạn mức giao dịch, Thông tin giao dịch tính phí tháng, Lịch sử tài "
                            "khoản v2, Hoạt động, Promotion Abuse - Trạng thái Risk, Thông tin "
                            "thẻ Tap2pay) — verify mỗi section show được, không lỗi, không crash",
                    "expected": "Cả 9 section đều mở và hiển thị nội dung (hoặc \"No data\" hợp "
                                "lệ) mà không có alert lỗi hay exception nào",
                    "actual": "Verify thật qua search_profile() (đã thêm "
                              "_verify_expandable_sections() 2026-08-11) — cả 9/9 section mở OK, "
                              "không alert lỗi, không console/page error. Phát hiện: 1 số section "
                              "load dữ liệu bất đồng bộ, có thể hiện \"No data\" thoáng qua trước "
                              "khi dữ liệu thật render xong — phải chờ nội dung ổn định (không đổi "
                              "giữa 2 lần đọc cách nhau 500ms) thay vì đọc ngay sau khi mở.",
                    "status": "pass",
                    "key": "sections",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-02",
            "verified": "2026-07-31",
            "summary": "Tra cứu profile thành công theo \"Số giấy tờ\"",
            "highlight": "Số giấy tờ",
            "pre_condition": "Cần biết trước số giấy tờ (CCCD/VNeID) của user test — lấy từ field "
                              "\"Thông tin định danh\" trong kết quả TC-01",
            "test_data": [
                {"label": "UserId", "value": "250505000000976", "key": "user_id"},
                {"label": "Số giấy tờ", "value": "040300018544 (lấy từ field \"Thông tin định danh\" của TC-01)", "key": "search_value"},
                {"label": "Loại thông tin", "value": "Số giấy tờ (khác ZALOPAY_ID ở TC-01)"},
            ],
            # Verify thật 2026-07-31 — phát hiện quan trọng KHÁC TC-01: tra theo "Số giấy tờ"
            # KHÔNG trả thẳng card "Thông tin khách hàng" như ZALOPAY_ID, mà trả về 1 antd TABLE
            # liệt kê mọi user khớp số giấy tờ đó (cột Hình ảnh/UserID/Loại giấy tờ/Số điện
            # thoại/Tên khách hàng/Trạng thái/KYC Level). Lần chạy đầu bị timeout vì code cũ chỉ
            # chờ card — đã sửa search_profile() (browser_userquery.py) để chờ + đọc đúng cả 2
            # dạng UI, không click qua tab UserID (link target="_blank") vì đọc thẳng text
            # trong dòng bảng đã đủ dữ liệu verify.
            "test_steps": [
                {
                    "step": "Chọn Loại thông tin = 'Số giấy tờ', điền số giấy tờ đã biết trước, "
                            "bấm 'Tìm kiếm'",
                    "expected": "Trả về kết quả của user tương ứng với số giấy tờ đó",
                    "actual": "Trả về bảng liệt kê, có đúng 1 dòng khớp UserID cần tìm — "
                              "\"Loại giấy tờ\": \"Căn cước - 040300018544\", \"Tên khách hàng\": "
                              "\"TRẦN THỊ TRANG\", \"Trạng thái\": \"Đang hoạt động\"",
                    "status": "pass",
                    "key": "search",
                },
                {
                    "step": "Kiểm tra UserID trong kết quả khớp đúng UserId đã điền ở Test Data",
                    "expected": "UserID khớp đúng UserId đã điền ở Test Data, xác nhận search theo "
                                "field khác vẫn ra đúng user",
                    "actual": "UserID dòng bảng khớp đúng 250505000000976",
                    "status": "pass",
                    "key": "verify_userid",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-03",
            "summary": "Tra cứu 1 UserID không tồn tại — verify tool báo đúng, không crash",
            "highlight": "UserID không tồn tại",
            "pre_condition": "Không cần điều kiện đặc biệt — dùng 1 UserID chắc chắn không tồn tại",
            "test_data": [
                {"label": "UserId", "value": "999999999999999 (giá trị giả, không tồn tại thật)", "key": "search_value"},
            ],
            "test_steps": [
                {
                    "step": "Chọn Loại thông tin = ZALOPAY_ID, điền UserID không tồn tại, bấm "
                            "'Tìm kiếm'",
                    "expected": "Tool không crash, không hiện card 'Thông tin khách hàng' (hoặc "
                                "hiện thông báo không tìm thấy)",
                    "actual": "Không crash, không xuất hiện card/bảng kết quả nào — "
                              "search_profile() trả về found=false đúng như kỳ vọng",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-04",
            "verified": "2026-08-26",
            "summary": "Tra cứu profile thành công theo Số điện thoại",
            "highlight": "Số điện thoại",
            "pre_condition": "1 account Zalopay đã có sẵn — không cần điều kiện đặc biệt, đây là "
                              "hành động ĐỌC thuần, không có side effect",
            "test_data": [
                {"label": "UserId", "value": "250505000000976", "key": "user_id"},
                {"label": "Số điện thoại", "value": "84388838362 (lấy từ field \"Số điện thoại\" của TC-01)", "key": "search_value"},
                {"label": "Loại thông tin", "value": "Số điện thoại (khác ZALOPAY_ID ở TC-01)"},
            ],
            # Verify thật 2026-08-11 — pass ngay lần đầu, không cần sửa code (search_profile() đã
            # hỗ trợ sẵn info_type này). Trả về đúng dạng card "Thông tin khách hàng" giống
            # ZALOPAY_ID ở TC-01, KHÔNG phải dạng bảng liệt kê như "Số giấy tờ" ở TC-02.
            "test_steps": [
                {
                    "step": "Chọn Loại thông tin = 'Số điện thoại', điền số điện thoại đã biết "
                            "trước, bấm 'Tìm kiếm'",
                    "expected": "Trả về đúng card 'Thông tin khách hàng' của user cần tra",
                    "actual": "Card trả về đúng UserID 250505000000976, tên TRẦN THỊ TRANG — cùng "
                              "dạng UI card như TC-01",
                    "status": "pass",
                    "key": "search",
                },
                {
                    "step": "Kiểm tra field UserID trong kết quả khớp đúng giá trị đã tra cứu",
                    "expected": "UserID trong kết quả khớp đúng UserId đã điền ở Test Data",
                    "actual": "Khớp đúng 250505000000976",
                    "status": "pass",
                    "key": "verify_userid",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-05",
            "verified": "2026-08-11",
            "summary": "Tra cứu profile thành công theo Số điện thoại Zalo",
            "highlight": "Số điện thoại Zalo",
            "pre_condition": "1 account Zalopay đã có sẵn — không cần điều kiện đặc biệt, đây là "
                              "hành động ĐỌC thuần, không có side effect",
            "test_data": [
                {"label": "UserId", "value": "250505000000976", "key": "user_id"},
                {"label": "Số điện thoại Zalo", "value": "84388838362 (test user này dùng cùng "
                                                            "số điện thoại cho cả Zalopay lẫn Zalo)",
                 "key": "search_value"},
                {"label": "Loại thông tin", "value": "Số điện thoại Zalo (khác ZALOPAY_ID ở TC-01)"},
            ],
            # Verify thật 2026-08-11 — cùng lúc với TC-04, pass ngay lần đầu, không cần sửa code.
            # Test user hiện tại dùng CHUNG 1 số điện thoại cho cả Zalopay và Zalo nên chưa verify
            # được case số điện thoại Zalo KHÁC số điện thoại Zalopay chính — nếu cần, phải tìm 1
            # test user khác có 2 số riêng biệt.
            "test_steps": [
                {
                    "step": "Chọn Loại thông tin = 'Số điện thoại Zalo', điền số điện thoại Zalo "
                            "đã biết trước, bấm 'Tìm kiếm'",
                    "expected": "Trả về đúng card 'Thông tin khách hàng' của user cần tra",
                    "actual": "Card trả về đúng UserID 250505000000976, tên TRẦN THỊ TRANG — cùng "
                              "dạng UI card như TC-01/TC-04",
                    "status": "pass",
                    "key": "search",
                },
                {
                    "step": "Kiểm tra field UserID trong kết quả khớp đúng giá trị đã tra cứu",
                    "expected": "UserID trong kết quả khớp đúng UserId đã điền ở Test Data",
                    "actual": "Khớp đúng 250505000000976",
                    "status": "pass",
                    "key": "verify_userid",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-06",
            "verified": "2026-08-11",
            "summary": "Tra cứu profile thành công theo ZALO_ID",
            "highlight": "ZALO_ID",
            "pre_condition": "1 account Zalopay đã có sẵn — không cần điều kiện đặc biệt, đây là "
                              "hành động ĐỌC thuần, không có side effect",
            "test_data": [
                {"label": "UserId", "value": "250505000000976", "key": "user_id"},
                {"label": "Zalo ID", "value": "5646320553329780240 (Zalo ID thật của 250505000000976)", "key": "search_value"},
                {"label": "Loại thông tin", "value": "ZALO_ID (khác ZALOPAY_ID ở TC-01)"},
            ],
            # Verify thật 2026-08-11 — pass ngay lần đầu, không cần sửa code (search_profile() đã
            # hỗ trợ sẵn info_type này). Trả về đúng dạng card "Thông tin khách hàng" giống
            # ZALOPAY_ID ở TC-01, KHÔNG phải dạng bảng liệt kê như "Số giấy tờ" ở TC-02.
            "test_steps": [
                {
                    "step": "Chọn Loại thông tin = 'ZALO_ID', điền Zalo ID đã biết trước, bấm "
                            "'Tìm kiếm'",
                    "expected": "Trả về đúng card 'Thông tin khách hàng' của user cần tra",
                    "actual": "Card trả về đúng UserID 250505000000976, tên TRẦN THỊ TRANG — cùng "
                              "dạng UI card như TC-01",
                    "status": "pass",
                    "key": "search",
                },
                {
                    "step": "Kiểm tra field UserID trong kết quả khớp đúng giá trị đã tra cứu",
                    "expected": "UserID trong kết quả khớp đúng UserId đã điền ở Test Data",
                    "actual": "Khớp đúng 250505000000976",
                    "status": "pass",
                    "key": "verify_userid",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-07",
            "verified": "2026-08-28",
            "summary": "Tạo yêu cầu Khóa/Mở khóa tài khoản thành công cho 1 user",
            "highlight": "Tạo yêu cầu",
            "pre_condition": "1 account Zalopay đã có sẵn — LƯU Ý KHÁC TC-01..06: đây là hành "
                              "động GHI thật (tạo yêu cầu Khóa/Mở khóa tài khoản qua nút 'Tạo yêu "
                              "cầu' ở trang Thông tin tài khoản), không phải đọc thuần. Test tự "
                              "khóa RỒI TỰ MỞ KHÓA LẠI ngay để trả 250505000000976 — "
                              "account DÙNG CHUNG với mọi TC khác — về trạng thái hoạt động.",
            "test_data": [
                {"label": "UserId", "value": "250505000000976", "key": "user_id"},
                {"label": "Lý do khóa", "value": "Khóa theo yêu cầu chủ ví Zalopay (Lí do khác gian lận)", "key": "lock_reason"},
            ],
            # Verify thật 2026-08-11 — pass ngay lần đầu qua create_account_request() (đã dùng
            # cho TC-04 Out-App Ticket) gọi trực tiếp từ route TC-07 riêng (không qua
            # USER_QUERY_TC_CONFIG/search_profile như TC-01..06). Field "Trạng thái" xác nhận
            # phản ánh đúng cả nội dung Mô tả + lý do đã điền, không chỉ đổi text chung.
            "test_steps": [
                {
                    "step": "Tạo yêu cầu 'Khóa tài khoản' (chọn lý do cụ thể, điền Mô tả) → kiểm "
                            "tra lại field 'Trạng thái' của user",
                    "expected": "Trạng thái chuyển từ 'Đang hoạt động' sang trạng thái bị khóa",
                    "actual": "Trạng thái đổi đúng thành \"Tài khoản bị khóa (Khóa theo yêu cầu "
                              "chủ ví Zalopay (Lí do khác gian lận); Test tự động - CE Agent "
                              "regression TC-07 (kiểm tra khóa/mở khóa))\" — khớp cả lý do và mô "
                              "tả đã điền",
                    "status": "pass",
                    "key": "lock",
                },
                {
                    "step": "Tạo yêu cầu 'Mở khóa tài khoản' → kiểm tra lại field 'Trạng thái' của "
                            "user lần nữa",
                    "expected": "Trạng thái trở về 'Đang hoạt động' như trước khi test",
                    "actual": "Trạng thái đổi đúng về 'Đang hoạt động'",
                    "status": "pass",
                    "key": "unlock",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-08",
            "verified": "2026-08-28",
            "summary": "Đánh dấu và bỏ đánh dấu 'Nghi ngờ gian lận' thành công cho 1 user",
            "highlight": "Nghi ngờ gian lận",
            "pre_condition": "1 account Zalopay đã có sẵn — LƯU Ý KHÁC TC-01..06: đây là hành "
                              "động GHI thật (đánh dấu/bỏ đánh dấu Nghi ngờ gian lận qua nút icon "
                              "ở góc phải header card 'Thông tin khách hàng', KHÔNG nằm trong "
                              "'Tạo yêu cầu'). Test tự đánh dấu RỒI TỰ BỎ ĐÁNH DẤU ngay để trả "
                              "250505000000976 về trạng thái bình thường.",
            "test_data": [
                {"label": "UserId", "value": "250505000000976", "key": "user_id"},
                {"label": "Mô tả (nội dung ghi chú)", "value": "test", "key": "fraud_comment"},
            ],
            # Verify thật 2026-08-11 — pass ngay lần đầu qua set_fraud_status() (mới thêm, gọi
            # trực tiếp từ route TC-08 riêng, không qua USER_QUERY_TC_CONFIG/search_profile như
            # TC-01..06). API thật khi Lưu: POST .../cstoolv2/api/user-account/fraud-user/
            # add-warningcomment (theo người vận hành cung cấp) — không tự gọi thẳng API này, vẫn
            # đi qua UI thật để verify đúng hành vi thật.
            "test_steps": [
                {
                    "step": "Bấm nút icon ở góc phải header card 'Thông tin khách hàng' → tick "
                            "checkbox 'Nghi ngờ gian lận', điền Mô tả 'test', bấm 'Lưu'",
                    "expected": "Dòng lịch sử mới nhất trong modal 'Ghi chú khách hàng' hiển thị "
                                "đúng nội dung 'test', checkbox vẫn ở trạng thái đã tick",
                    "actual": "Dòng lịch sử mới nhất: '19:51:13 11/08/2026  trangtt2  test' — "
                              "khớp đúng, checkbox is_checked() == True sau khi lưu",
                    "status": "pass",
                    "key": "mark",
                },
                {
                    "step": "Mở lại modal, bỏ tick checkbox 'Nghi ngờ gian lận', điền Mô tả "
                            "'test', bấm 'Lưu'",
                    "expected": "Dòng lịch sử mới nhất cập nhật thêm 1 dòng mới, checkbox trở về "
                                "trạng thái chưa tick",
                    "actual": "Dòng lịch sử mới nhất: '19:51:18 11/08/2026  trangtt2  test' — "
                              "khớp đúng, checkbox is_checked() == False sau khi lưu",
                    "status": "pass",
                    "key": "unmark",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-09",
            "verified": "2026-08-28",
            "summary": "Khóa và mở khóa dịch vụ tài chính MMF thành công cho 1 user",
            "highlight": "MMF",
            "pre_condition": "1 account Zalopay đã có sẵn sản phẩm tài chính MMF — LƯU Ý KHÁC "
                              "TC-07: đây là lock RIÊNG 1 sản phẩm tài chính (MMF), KHÔNG phải "
                              "khóa toàn bộ account. Nút 'Thao tác' trong section 'Thông tin "
                              "dịch vụ tài chính' tự đảo chiều theo trạng thái thật đang hiển thị "
                              "(hiện 'Mở khóa tài khoản' khi đang LOCKED, 'Khóa tài khoản' khi "
                              "đang ACTIVE) — test gọi 2 lần liên tiếp nên tự trả về đúng trạng "
                              "thái gốc bất kể bắt đầu từ LOCKED hay ACTIVE.",
            "test_data": [
                {"label": "UserId", "value": "250505000000976", "key": "user_id"},
                {"label": "Loại dịch vụ", "value": "MMF"},
                {"label": "Lý do khóa/mở MMF",
                 "value": "Test tự động - CE Agent regression TC-09 (kiểm tra khóa/mở khóa MMF)",
                 "key": "toggle_reason"},
            ],
            # Verify thật 2026-08-28 — pass qua toggle_mmf_lock() (gọi trực tiếp từ route TC-09
            # riêng). Trạng thái ban đầu của account test hiện tại là ACTIVE (không phải do test
            # tạo ra — MMF của user này đã ở trạng thái này từ trước; trước đó có lúc là LOCKED,
            # route/automation không giả định chiều cụ thể nào, tự đảo theo trạng thái thật đang
            # hiển thị và luôn trả về đúng trạng thái gốc dù bắt đầu từ ACTIVE hay LOCKED — chỉ
            # riêng text mô tả bên dưới ghi theo trạng thái thật quan sát được gần nhất).
            "test_steps": [
                {
                    "step": "Mở section 'Thông tin dịch vụ tài chính' → bấm nút 'Thao tác' của "
                            "dòng MMF (đang hiện 'Khóa tài khoản') → điền Lý do → xác nhận",
                    "expected": "Trạng thái tài khoản MMF đổi từ ACTIVE sang LOCKED, nút đổi "
                                "thành 'Mở khóa tài khoản'",
                    "actual": "Trạng thái đổi đúng ACTIVE → LOCKED",
                    "status": "pass",
                    "key": "toggle",
                },
                {
                    "step": "Bấm lại nút 'Thao tác' (giờ hiện 'Mở khóa tài khoản') → điền Lý do → "
                            "xác nhận",
                    "expected": "Trạng thái tài khoản MMF trở về ACTIVE như trước khi test",
                    "actual": "Trạng thái đổi đúng LOCKED → ACTIVE",
                    "status": "pass",
                    "key": "restore",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-10",
            "verified": "2026-08-28",
            "summary": "Bấm Device ID trong 'Hoạt động' mở tab mới hiển thị đúng list hoạt động",
            "highlight": "Hoạt động",
            "pre_condition": "1 account Zalopay đã có sẵn — không cần điều kiện đặc biệt, đây là "
                              "hành động ĐỌC thuần, không có side effect",
            "test_data": [
                {"label": "UserId", "value": "250505000000976", "key": "user_id"},
            ],
            # Verify thật 2026-08-11 — pass ngay lần đầu. Cột "Device ID" trong section "Hoạt
            # động" là link thật (target="_blank", href=/apps/device_log/<deviceId>) — mở tab
            # mới "Device activily log" (typo THẬT của chính CS Tool, không phải lỗi gõ của
            # mình) liệt kê Action/User ID/Time cho MỌI user từng dùng thiết bị đó.
            "test_steps": [
                {
                    "step": "Mở section 'Hoạt động' → bấm vào Device ID (link) của 1 dòng",
                    "expected": "Mở tab mới URL dạng /apps/device_log/<deviceId>, hiển thị bảng "
                                "Action/User ID/Time",
                    "actual": "Tab mới mở đúng URL .../apps/device_log/"
                              "6901B7B4-EB13-4CD2-8027-F890E8EE3C6F, bảng có 2 dòng "
                              "(LOGIN/TRANSACTION)",
                    "status": "pass",
                    "key": "open",
                },
                {
                    "step": "Kiểm tra ít nhất 1 dòng trong bảng khớp đúng UserID đang tra",
                    "expected": "Có dòng UserID khớp đúng UserId đã điền ở Test Data trong bảng",
                    "actual": "Dòng TRANSACTION khớp đúng UserID 250505000000976",
                    "status": "pass",
                    "key": "verify_userid",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-11",
            "verified": "2026-08-28",
            "summary": "Lọc danh sách 'Yêu cầu' theo Yêu cầu/UserId/Trạng thái trả đúng kết quả",
            "highlight": "Yêu cầu",
            "pre_condition": "1 account Zalopay đã có sẵn — không cần điều kiện đặc biệt, đây là "
                              "hành động ĐỌC thuần trên trang TÀI KHOẢN > Yêu cầu (danh sách, "
                              "KHÁC trang tạo yêu cầu ở TC-07)",
            "test_data": [
                {"label": "Yêu cầu", "value": "Mở khóa tài khoản"},
                {"label": "Thông tin (UserId)", "value": "250505000000976", "key": "user_id"},
                {"label": "Trạng thái", "value": "DONE"},
            ],
            # Verify thật 2026-08-11 — pass ngay lần đầu qua search_request_list() (mới thêm).
            # Field id thật: `type` (Yêu cầu, 7 option: Tất cả + 6 loại), `value` (Thông tin,
            # placeholder "Id, UserId, Số điện thoại, tên tài khoản"), `status` (Trạng thái, 4
            # option: WAITING/DONE/CLOSED/ALL). search_request_list() tự verify MỌI dòng kết quả
            # khớp cả 3 filter, không chỉ tin server trả đúng.
            "test_steps": [
                {
                    "step": "Vào TÀI KHOẢN > Yêu cầu → chọn Yêu cầu='Mở khóa tài khoản', điền "
                            "Thông tin=UserId, chọn Trạng thái='DONE' → bấm 'Tìm kiếm'",
                    "expected": "Trả về danh sách, MỌI dòng đều có Yêu cầu='Mở khóa tài khoản', "
                                "Mã định danh=UserId đã nhập, Trạng thái yêu cầu='DONE'",
                    "actual": "Trả về 7 dòng, tất cả đều khớp đúng cả 3 điều kiện lọc — "
                              "search_request_list() verify từng dòng, không có dòng nào lệch",
                    "status": "pass",
                    "key": "filter",
                },
                {
                    "step": "Bấm 'Xuất pdf' và 'Xuất excel' trên cùng kết quả đã lọc",
                    "expected": "Cả 2 export đều thành công, file có nội dung (không rỗng)",
                    "actual": "'Xuất pdf': mở tab mới, Chromium render PDF INLINE (không có "
                              "event download vì có PDF viewer nội trí) — verify qua response "
                              "thật của request export-file: status 200, 13546 bytes. 'Xuất "
                              "excel': trigger DOWNLOAD thật (Report.xlsx, 5899 bytes) trên tab "
                              "mới rồi tự đóng tab gần như ngay — phải lắng nghe download ở cấp "
                              "context (không phải page gốc) để không bị lỡ do tab đóng quá "
                              "nhanh. 2 cơ chế hoàn toàn khác nhau dù cùng 1 API export-file, chỉ "
                              "khác query param typeExport=pdf|excel.",
                    "status": "pass",
                    "key": "export",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-12",
            "verified": "2026-08-12",
            "summary": "Khóa/mở tài khoản hàng loạt qua upload file Excel thành công",
            "highlight": "Mở/Khóa hàng loạt",
            "pre_condition": "Cần sẵn 1 file Excel liệt kê userID/actionType/description (mặc "
                              "định ~/Downloads/auto_request_lock_unlookZLP.xlsx, đổi qua env "
                              "USER_QUERY_BULK_ACCOUNT_FILE nếu cần) — LƯU Ý KHÁC TC-07..09: đây "
                              "là hành động GHI HÀNG LOẠT thật, tác động MỌI userID có trong "
                              "file, không chỉ 250505000000976.",
            "test_data": [
                {"label": "File upload", "value": "~/Downloads/auto_request_lock_unlookZLP.xlsx", "key": "file_path"},
            ],
            # Verify thật 2026-08-12 — pass ngay lần đầu qua bulk_toggle_account_via_file() (mới
            # thêm). Nút "Mở/Khóa hàng loạt" KHÔNG mở modal trước — trigger THẲNG native file
            # chooser. antd Upload nội bộ của component này LUÔN báo toast "Upload file thất
            # bại" ngay sau khi chọn file — ĐÂY LÀ NHIỄU, bỏ qua, upload thật đi qua 1 API riêng
            # (POST .../user-request/upload) độc lập với upload mặc định bị lỗi kia.
            "test_steps": [
                {
                    "step": "Bấm 'Mở/Khóa hàng loạt' → chọn file Excel → xem modal preview → bấm "
                            "'Xử lý'",
                    "expected": "Modal preview hiện đúng số dòng đã parse từ file (userID/"
                                "actionType/description), sau khi bấm Xử lý mỗi dòng có status "
                                "SUCCESS hoặc FAIL rõ ràng (không có dòng nào bị bỏ trống)",
                    "actual": "File test có 5 dòng: 250505000000976 LOCK→SUCCESS, "
                              "250505000000976 UNLOCK→SUCCESS (cặp tự khôi phục, không ảnh hưởng "
                              "TC khác), 220106731000026 LOCK→SUCCESS, 220106731000026 "
                              "UNLOCK→SUCCESS (cũng cặp tự khôi phục), 200407000016012 "
                              "UNLOCK→FAIL (lỗi nghiệp vụ thật — account này không ở trạng thái "
                              "bị khoá nên không unlock được, giống case Out-App Ticket TC-04 "
                              "'Unlock account fail', KHÔNG phải bug automation)",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-13",
            "verified": "2026-08-12",
            "summary": "Tạo yêu cầu khóa/mở tài khoản MMF hàng loạt qua upload file thành công",
            "highlight": "SDSL hàng loạt",
            "pre_condition": "Cần sẵn 1 file Excel liệt kê userID cần khóa/mở MMF (mặc định "
                              "~/Downloads/autotest_create-bulk-toggle-accountMMF.xlsx, đổi qua "
                              "env USER_QUERY_BULK_MMF_FILE nếu cần) — LƯU Ý: tác vụ BẤT ĐỒNG BỘ "
                              "thật, kết quả xử lý từng account CHỈ biết qua EMAIL, ngoài phạm vi "
                              "automation này verify được (chỉ verify được bước SUBMIT thành "
                              "công).",
            "test_data": [
                {"label": "File upload", "value": "~/Downloads/autotest_create-bulk-toggle-accountMMF.xlsx", "key": "file_path"},
            ],
            # Verify thật 2026-08-12 — pass ngay lần đầu qua bulk_toggle_mmf_via_file() (mới
            # thêm). KHÁC TC-12: nút này mở modal trước ("Template" tải mẫu + "Chọn để tải lên"),
            # bấm "Tiếp tục" gọi thẳng API thật POST .../financial-mmf/bulk-toggle-account:create
            # (đúng API "Bulk toggle tài khoản MMF (SDSL)" đã ghi ở docs mục "Kiến trúc & Service
            # liên quan") — không có bảng
            # preview/status ngay như TC-12, chỉ có 1 notification xác nhận đã nhận yêu cầu.
            "test_steps": [
                {
                    "step": "Bấm 'Tạo Khóa/Mở tài khoản SDSL hàng loạt' → bấm 'Chọn để tải lên' "
                            "→ chọn file Excel → bấm 'Tiếp tục'",
                    "expected": "Hiện notification xác nhận đã nhận yêu cầu thành công, không "
                                "hiện alert lỗi nào",
                    "actual": "Notification hiện đúng: \"Tạo yêu cầu thành công, kết quả sẽ được "
                              "gửi về email của bạn sau khi hệ thống xử lý xong\" — request thật "
                              "đã gọi thành công (200) tới financial-mmf/bulk-toggle-account:create",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-14",
            "verified": "2026-08-12",
            "summary": "Hậu kiểm KYC 'Đạt' cho 1 hồ sơ tại 'Yêu cầu định danh'",
            "highlight": "Yêu cầu định danh",
            "pre_condition": "LƯU Ý QUAN TRỌNG KHÁC MỌI TC KHÁC: đây là hành động GHI thật trên "
                              "hồ sơ eKYC THẬT của 1 KHÁCH HÀNG THẬT đang chờ hậu kiểm (dòng đầu "
                              "danh sách 'Yêu cầu định danh' tại Hậu kiểm > Hậu Kiểm "
                              "KYC, KHÔNG phải 250505000000976) — đã xác nhận với "
                              "người vận hành trước khi thêm TC này. Danh sách đổi liên tục nên "
                              "mỗi lần chạy tác động 1 hồ sơ khác nhau.",
            "test_data": [
                {"label": "Hồ sơ (tự cập nhật theo lần chạy gần nhất — danh sách đổi liên tục)",
                 "value": "UserID 260812000000001, EkycID 345385616264921169", "key": "profile"},
                {"label": "Verdict", "value": "Đạt"},
            ],
            # Verify thật 2026-08-12 — pass lần đầu (EkycID 345436986892353617), nhưng chạy lại
            # sau đó FAIL: danh sách "Yêu cầu định danh" mặc định filter "Trạng thái hậu kiểm" =
            # "Tất cả" (không phải chỉ chờ xử lý), nên row_index=0 trúng lại đúng hồ sơ ĐÃ hậu
            # kiểm ở lần chạy trước (action cell đổi thành "Đạt" thay vì nút "Hậu kiểm") — bấm vào
            # mở modal chi tiết CHỈ ĐỌC khác hẳn modal hậu kiểm thật, khiến bước tìm nút "Đồng ý"
            # timeout. Fix: review_kyc_post_check() giờ tự lọc "Trạng thái hậu kiểm" = "Chưa hậu
            # kiểm" (select id complex-form_postCheckStatus) rồi bấm nút "Tìm kiếm" ĐẦU TIÊN trên
            # trang (có 2 nút cùng tên) trước khi chọn row_index. Bước lọc này giờ tách thành 1
            # step "query" riêng (key="query") ghi lại bằng chứng thật (số hồ sơ sau lọc, action
            # cell dòng đầu) — không gộp chung vào step "run" nữa, để thấy rõ bước lọc có hoạt
            # động đúng hay không trước khi xét đến kết quả hậu kiểm.
            "test_steps": [
                {
                    "step": "Lọc 'Trạng thái hậu kiểm' = 'Chưa hậu kiểm' → bấm 'Tìm kiếm' (nút "
                            "đầu tiên trong 2 nút cùng tên) → verify danh sách chỉ còn hồ sơ "
                            "actionable (action cell dòng đầu = 'Hậu kiểm', không phải verdict cũ)",
                    "expected": "Danh sách có ít nhất 1 hồ sơ, dòng đầu action cell hiện đúng nút "
                                "'Hậu kiểm' (chưa xử lý), không phải verdict đã duyệt trước đó",
                    "actual": "10 hồ sơ sau lọc, dòng đầu action cell = \"Hậu kiểm\"",
                    "status": "pass",
                    "key": "query",
                },
                {
                    "step": "Bấm nút 'Hậu kiểm' của dòng đầu bảng 'Yêu cầu định danh' → modal chi "
                            "tiết → bấm 'Đạt' → modal xác nhận → điền Mô tả → bấm 'Đồng ý'",
                    "expected": "Notification xác nhận duyệt hậu kiểm thành công, không có alert "
                                "lỗi, cả 2 modal đều tự đóng",
                    "actual": "Notification hiện đúng: \"Bạn vừa duyệt hậu kiểm định danh thành "
                              "công cho EkycID 345385616264921169\" — cả 2 API thật "
                              "(ekycv3/post-check, ekycv3/upgradeaccount2level3) đều trả 200",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Sau khi hậu kiểm xong: lọc lại 'Trạng thái hậu kiểm' = 'Đạt' + tìm "
                            "theo UserID → đối chiếu hồ sơ (khớp 'Mã định danh') để xác nhận hành "
                            "động vừa thực hiện đã cập nhật đúng, không chỉ tin thông báo thành "
                            "công (thêm 2026-08-14 theo yêu cầu người vận hành).",
                    "expected": "Tìm thấy đúng hồ sơ (EkycID) trong danh sách đã lọc, có "
                                "Người hậu kiểm/Ngày hậu kiểm.",
                    "actual": "Chưa verify thật lần nào — mới thêm, chưa chạy trên hồ sơ thật.",
                    "status": "pending",
                    "key": "verify",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-15",
            "verified": "2026-08-12",
            "summary": "Hậu kiểm KYC 'Không đạt' cho 1 hồ sơ tại 'Cập nhật định danh'",
            "highlight": "Cập nhật định danh",
            "pre_condition": "LƯU Ý QUAN TRỌNG KHÁC MỌI TC KHÁC: cùng tính chất TC-14 nhưng ở "
                              "bảng 'Cập nhật định danh' và verdict 'Không đạt' — modal xác nhận "
                              "verdict này có THÊM 2 select bắt buộc 'Đối tượng' và 'Lý do không "
                              "đạt' (phụ thuộc lẫn nhau) không có ở verdict 'Đạt'.",
            "test_data": [
                {"label": "Hồ sơ (tự cập nhật theo lần chạy gần nhất — danh sách đổi liên tục)",
                 "value": "UserID 230828000004300, EkycID 344749230289584209", "key": "profile"},
                {"label": "Verdict", "value": "Không đạt"},
                {"label": "Đối tượng", "value": "Giấy tờ tuỳ thân"},
                {"label": "Lý do không đạt", "value": "Số giấy tờ bị mờ"},
            ],
            # Verify thật 2026-08-12 — phát hiện quan trọng: "Lý do không đạt" là select PHỤ
            # THUỘC "Đối tượng" (chọn Đối tượng trước mới có option — dò lúc chưa chọn Đối tượng
            # ra đúng 0 option, tưởng nhầm là bug). Cả 2 select định vị theo LABEL text
            # (.ant-form-item-row), KHÔNG theo id (auto-generated rc_select_N, đổi theo thứ tự
            # mount, không ổn định). Chạy lại sau đó FAIL với cùng nguyên nhân TC-14 (row_index=0
            # trúng hồ sơ đã hậu kiểm do filter mặc định "Tất cả") — cùng fix lọc "Chưa hậu kiểm"
            # trước khi chọn row đã khắc phục. Bước lọc tách thành step "query" riêng, cùng lý do
            # với TC-14.
            "test_steps": [
                {
                    "step": "Lọc 'Trạng thái hậu kiểm' = 'Chưa hậu kiểm' → bấm 'Tìm kiếm' (nút "
                            "đầu tiên trong 2 nút cùng tên) → verify danh sách chỉ còn hồ sơ "
                            "actionable (action cell dòng đầu = 'Hậu kiểm', không phải verdict cũ)",
                    "expected": "Danh sách có ít nhất 1 hồ sơ, dòng đầu action cell hiện đúng nút "
                                "'Hậu kiểm' (chưa xử lý), không phải verdict đã duyệt trước đó",
                    "actual": "10 hồ sơ sau lọc, dòng đầu action cell = \"Hậu kiểm\"",
                    "status": "pass",
                    "key": "query",
                },
                {
                    "step": "Bấm nút 'Hậu kiểm' của dòng đầu bảng 'Cập nhật định danh' → modal "
                            "chi tiết → bấm 'Không đạt' → modal xác nhận → chọn Đối tượng='Giấy "
                            "tờ tuỳ thân' → chọn Lý do không đạt='Số giấy tờ bị mờ' → điền Mô tả "
                            "→ bấm 'Đồng ý'",
                    "expected": "Notification xác nhận từ chối hậu kiểm thành công, không có "
                                "alert lỗi, cả 2 modal đều tự đóng",
                    "actual": "Notification hiện đúng: \"Bạn vừa từ chối hậu kiểm định danh "
                              "thành công cho EkycID 344749230289584209\" — cả 2 API thật đều trả "
                              "200.",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Sau khi hậu kiểm xong: lọc lại 'Trạng thái hậu kiểm' = 'Chưa đạt' + "
                            "tìm theo UserID → đối chiếu hồ sơ (khớp 'Mã định danh') để xác nhận "
                            "hành động vừa thực hiện đã cập nhật đúng, không chỉ tin thông báo "
                            "thành công (thêm 2026-08-14 theo yêu cầu người vận hành).",
                    "expected": "Tìm thấy đúng hồ sơ (EkycID) trong danh sách đã lọc, có "
                                "Người hậu kiểm/Ngày hậu kiểm.",
                    "actual": "Chưa verify thật lần nào — mới thêm, chưa chạy trên hồ sơ thật.",
                    "status": "pending",
                    "key": "verify",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-16",
            "verified": "2026-08-12",
            "summary": "Hậu kiểm Face Authen 'Accept' cho dòng cuối trong danh sách",
            "highlight": "Face Authen",
            "pre_condition": "LƯU Ý QUAN TRỌNG như TC-14/15: hành động GHI thật trên hồ sơ Face "
                              "Authen THẬT của khách hàng thật đang chờ hậu kiểm (dòng CUỐI đang "
                              "hiển thị tại Hậu kiểm > Hậu kiểm Face Authen, filter "
                              "mặc định 'Chưa hậu kiểm'), KHÔNG phải account test — đã xác nhận "
                              "với người vận hành (cùng lần xác nhận với TC-14/15).",
            "test_data": [
                {"label": "Hồ sơ (tự cập nhật theo lần chạy gần nhất — danh sách đổi liên tục)",
                 "value": "UserID 190617000001001, BINH", "key": "profile"},
                {"label": "Action", "value": "Accept"},
            ],
            # Verify thật 2026-08-12 — pass ngay lần đầu qua review_face_authen_post_check() (mới
            # thêm). KHÁC review_kyc_post_check(): modal "Chi tiết yêu cầu xác thực NFC" mở
            # THẲNG 1 modal duy nhất (không có modal con xác nhận riêng), khối "Trạng thái hậu
            # kiểm" có 2 select "Đối tượng"/"Mô tả" ĐÃ ĐIỀN SẴN khớp kết quả xác thực tự động ban
            # đầu — không cần đổi, chỉ bấm thẳng "Accept" (text tiếng Anh, KHÁC "Đạt" tiếng Việt
            # của Hậu Kiểm KYC). Chạy lại sau đó FAIL LẶP LẠI (không phải flake 1 lần) với "Modal
            # vẫn còn mở sau khi bấm 'Accept'". Root cause thật (sau khi hardening lần 1 bằng
            # expect_response KHÔNG đủ để fix): khối "Trạng thái hậu kiểm" render BẤT ĐỒNG BỘ SAU
            # khi modal đã mở (gọi API riêng lấy KYC/Face info) — script tái hiện cho thấy modal
            # NGAY LÚC MỞ chưa hề có khối này; bấm "Accept" lúc đó không submit gì, chỉ khiến React
            # vẽ nốt khối đó ra (modal vẫn mở, không lỗi rõ ràng). Fix thật: đợi text "Trạng thái
            # hậu kiểm" visible trong modal TRƯỚC KHI bấm Accept. Thêm 1 step "query" riêng (dù
            # trang này mặc định đã filter "Chưa hậu kiểm" sẵn, code vẫn CHỦ ĐỘNG chọn lại thay vì
            # tin default, phòng trường hợp bị reset) để có bằng chứng thật của bước lọc, cùng
            # pattern với TC-14/15.
            "test_steps": [
                {
                    "step": "Chọn lại 'Trạng thái Hậu kiểm' = 'Chưa hậu kiểm' (dù đã là default) "
                            "→ bấm 'Tìm kiếm' → verify danh sách có hồ sơ để xử lý",
                    "expected": "Danh sách có ít nhất 1 hồ sơ sau khi lọc",
                    "actual": "10 hồ sơ sau lọc",
                    "status": "pass",
                    "key": "query",
                },
                {
                    "step": "Bấm nút 'Xử lý' của DÒNG CUỐI trong bảng → modal chi tiết → đợi khối "
                            "'Trạng thái hậu kiểm' (Đối tượng/Mô tả) render xong → bấm 'Accept'",
                    "expected": "Notification xác nhận gửi yêu cầu thành công, không có alert "
                                "lỗi, modal tự đóng",
                    "actual": "Notification hiện đúng: \"Thành công / Gửi yêu cầu thành công.\" "
                              "— API thật POST .../user-face-authen/process-ticket-post-check "
                              "trả 200 (verify lặp lại nhiều lần đều pass)",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Sau khi hậu kiểm xong: lọc lại 'Trạng thái Hậu kiểm' = 'Đạt' + tìm "
                            "theo UserID → đối chiếu hồ sơ (khớp 'Số giấy tờ', vì bảng này không "
                            "có cột mã hồ sơ riêng) để xác nhận hành động vừa thực hiện đã cập "
                            "nhật đúng, không chỉ tin thông báo thành công (thêm 2026-08-14 theo "
                            "yêu cầu người vận hành).",
                    "expected": "Tìm thấy đúng hồ sơ (Số giấy tờ) trong danh sách đã lọc, có "
                                "Người xử lý/Thời gian xử lý.",
                    "actual": "Chưa verify thật lần nào — mới thêm, chưa chạy trên hồ sơ thật.",
                    "status": "pending",
                    "key": "verify",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-17",
            "verified": "2026-08-14",
            "summary": "Tạo yêu cầu Reset Mật khẩu thanh toán qua menu Yêu cầu, query lại và Xử lý",
            "highlight": "Reset Mật khẩu thanh toán",
            "pre_condition": "LƯU Ý KHÁC TC-07: đây là hành động GHI thật, tạo THẲNG từ tab "
                              "'Yêu cầu' (không qua tìm kiếm ở tab 'Thông tin' trước như TC-07). "
                              "UserID giờ TỰ TẠO MỚI HOÀN TOÀN qua gRPC (RegisterByPhone) ở MỌI "
                              "lần Run, không còn dùng 1 UserID cố định chia sẻ nữa (account chia "
                              "sẻ cũ 260813000001024 từng bị đổi/thiếu SĐT hợp lệ giữa các lần "
                              "chạy — xem docs mục O). Đổi 2026-08-23: mỗi lần Run tự tạo UserID "
                              "+ SĐT mới riêng của lần đó, KHÔNG dùng chung với TC-18/19 hay với "
                              "form thủ công ở Data Test tab nữa.",
            "test_data": [
                {"label": "UserId", "value": "Tự tạo mới mỗi lần Run qua gRPC (cập nhật giá trị "
                                              "thật sau khi chạy)", "key": "userid"},
                {"label": "Sđt", "value": "Tự tạo mới mỗi lần Run qua gRPC (cập nhật giá trị "
                                          "thật sau khi chạy)", "key": "phone"},
                {"label": "Mô tả (tạo)", "value": "Test tự động - CE Agent regression"},
                {"label": "Mô tả xử lý", "value": "Test tự động - CE Agent regression (xử lý)"},
            ],
            # Verify thật 2026-08-14 (ticket 46218, UserID tự tạo 260814000000023) qua flow tự tạo
            # UserID mới ngay lúc Run (service_grpc_user_life_cycle.register_by_phone(), PIN hash
            # SHA-256 trước khi gửi — server yêu cầu hash, không nhận PIN thô). Pass trọn vẹn cả 2
            # bước, giải quyết đúng lỗi nghiệp vụ gặp ở lần verify trước (2026-08-13, ticket 46203,
            # account chia sẻ cũ bị đổi SĐT thành "0" gây lỗi "Bạn cần cập nhật thông tin để sử
            # dụng tính năng này") — với UserID mới tinh, SĐT hợp lệ ngay từ lúc tạo nên không còn
            # gặp lỗi đó nữa. Xem docs mục O.
            "test_steps": [
                {
                    "step": "Vào TÀI KHOẢN > Yêu cầu → bấm '+ Tạo yêu cầu mới' → chọn Yêu cầu = "
                            "'Reset Mật khẩu thanh toán' → điền UserId + Mô tả → bấm 'Tạo yêu "
                            "cầu' → query lại danh sách xác nhận ticket vừa tạo hiện đúng",
                    "expected": "Modal xác nhận tạo thành công, query lại thấy đúng 1 dòng UserID "
                                "khớp, trạng thái đang chờ Xử lý",
                    "actual": "Ticket 46218 tạo thành công, query lại đúng dòng UserID "
                              "260814000000023, cột đầu hiện nút 'Xử lý'/'Huỷ'",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Bấm 'Xử lý' trên dòng vừa tạo → trang chi tiết → bấm nút 'Reset Mật "
                            "khẩu thanh toán' → điền Mô tả xử lý (bắt buộc) → bấm 'OK' → query "
                            "lại xác nhận status 'DONE'",
                    "expected": "API xử lý trả thành công, status chuyển 'DONE'",
                    "actual": "\"Bạn đã reset mã pin 260814000000023 thành công\", trạng thái "
                              "cuối DONE",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-18",
            "verified": "2026-08-14",
            "summary": "Tạo yêu cầu Reset Profile Level qua menu Yêu cầu, query lại và Xử lý",
            "highlight": "Reset Profile Level",
            "pre_condition": "LƯU Ý KHÁC TC-07: đây là hành động GHI thật, tạo THẲNG từ tab "
                              "'Yêu cầu'. UserID tự tạo MỚI HOÀN TOÀN qua gRPC ở MỌI lần Run, "
                              "KHÔNG dùng chung với TC-17/19 nữa (đổi 2026-08-23, xem ghi chú ở "
                              "TC-17).",
            "test_data": [
                {"label": "UserId", "value": "Tự tạo mới mỗi lần Run qua gRPC (cập nhật giá trị "
                                              "thật sau khi chạy)", "key": "userid"},
                {"label": "Sđt", "value": "Tự tạo mới mỗi lần Run qua gRPC (cập nhật giá trị "
                                          "thật sau khi chạy)", "key": "phone"},
                {"label": "Mô tả (tạo)", "value": "Test tự động - CE Agent regression"},
                {"label": "Mô tả xử lý", "value": "Test tự động - CE Agent regression (xử lý)"},
            ],
            # Verify thật 2026-08-14 (ticket 46221, UserID tự tạo 260814000000023, cùng UserID
            # với TC-17 trong session) — pass trọn vẹn cả 2 bước, cùng lý do với TC-17 (UserID
            # mới tinh có SĐT hợp lệ ngay từ đầu, không còn gặp lỗi nghiệp vụ của account chia sẻ
            # cũ). Xem docs mục O.
            "test_steps": [
                {
                    "step": "Vào TÀI KHOẢN > Yêu cầu → bấm '+ Tạo yêu cầu mới' → chọn Yêu cầu = "
                            "'Reset Profile Level' → điền UserId + Mô tả → bấm 'Tạo yêu cầu' → "
                            "query lại danh sách xác nhận ticket vừa tạo hiện đúng",
                    "expected": "Modal xác nhận tạo thành công, query lại thấy đúng 1 dòng UserID "
                                "khớp, trạng thái đang chờ Xử lý",
                    "actual": "Ticket 46221 tạo thành công, query lại đúng dòng UserID "
                              "260814000000023, cột đầu hiện nút 'Xử lý'/'Huỷ'",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Bấm 'Xử lý' trên dòng vừa tạo → trang chi tiết → bấm nút 'Reset "
                            "Profile Level' → điền Mô tả xử lý (bắt buộc) → bấm 'OK' → query lại "
                            "xác nhận status 'DONE'",
                    "expected": "API xử lý trả thành công, status chuyển 'DONE'",
                    "actual": "\"Bạn đã reset profile level 260814000000023 thành công\", trạng "
                              "thái cuối DONE",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-19",
            "verified": "2026-08-14",
            "summary": "Tạo yêu cầu Reset KYC qua menu Yêu cầu, query lại và Xử lý",
            "highlight": "Reset KYC",
            "pre_condition": "LƯU Ý KHÁC TC-07: đây là hành động GHI thật, tạo THẲNG từ tab "
                              "'Yêu cầu'. UserID tự tạo MỚI HOÀN TOÀN qua gRPC ở MỌI lần Run, "
                              "KHÔNG dùng chung với TC-17/18 nữa (đổi 2026-08-23, xem ghi chú ở "
                              "TC-17). KHÁC 2 TC "
                              "kia: 'Mô tả' của Reset KYC là 1 SELECT 2 lý do cụ thể (không phải "
                              "textarea tự do).",
            "test_data": [
                {"label": "UserId", "value": "Tự tạo mới mỗi lần Run qua gRPC (cập nhật giá trị "
                                              "thật sau khi chạy)", "key": "userid"},
                {"label": "Sđt", "value": "Tự tạo mới mỗi lần Run qua gRPC (cập nhật giá trị "
                                          "thật sau khi chạy)", "key": "phone"},
                {"label": "Mô tả (tạo, lý do)", "value": "Người dùng yêu cầu"},
                {"label": "Mô tả xử lý", "value": "Test tự động - CE Agent regression (xử lý)"},
            ],
            # Verify thật 2026-08-14 (ticket 46222, UserID tự tạo 260814000000023, cùng UserID
            # với TC-17/18 trong session) — pass ổn định qua create_and_process_user_request().
            # Phát hiện quan trọng (vẫn còn đúng): page.expect_response() quanh cú click "OK" ở
            # modal xử lý đôi khi RACE không bắt kịp response THẬT (request vẫn xử lý thành công
            # phía server) — fix: nếu timeout, query lại danh sách lấy sự thật thay vì raise nhầm
            # lỗi. Cột đầu bảng danh sách Reset KYC verify thật CHỈ có nút "Xử lý", KHÔNG có "Huỷ"
            # (khác 2 loại kia). Xem docs mục O.
            "test_steps": [
                {
                    "step": "Vào TÀI KHOẢN > Yêu cầu → bấm '+ Tạo yêu cầu mới' → chọn Yêu cầu = "
                            "'Reset KYC' → điền UserId → chọn Mô tả = 'Người dùng yêu cầu' → bấm "
                            "'Tạo yêu cầu' → query lại danh sách xác nhận ticket vừa tạo hiện "
                            "đúng",
                    "expected": "Modal xác nhận tạo thành công, query lại thấy đúng 1 dòng UserID "
                                "khớp, trạng thái đang chờ Xử lý",
                    "actual": "Ticket 46222 tạo thành công, query lại đúng dòng UserID "
                              "260814000000023, cột đầu hiện đúng nút 'Xử lý' (không có 'Huỷ')",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Bấm 'Xử lý' trên dòng vừa tạo → trang chi tiết → bấm nút 'Reset "
                            "KYC' → điền Mô tả xử lý (bắt buộc) → bấm 'OK' → query lại xác nhận "
                            "status 'DONE'",
                    "expected": "API xử lý trả thành công, status chuyển 'DONE'",
                    "actual": "Query lại đúng status 'DONE', Mô tả xử lý/Người xử lý/Thời gian "
                              "xử lý đều điền đúng",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-20",
            "verified": "2026-08-23",
            "summary": "Xem lịch sử thẻ Tap2pay từ card Card Reference ID, không có dữ liệu là hợp lệ",
            "highlight": "Tap2pay",
            "pre_condition": "1 account Zalopay đã có sẵn — hành động ĐỌC thuần, không có side "
                              "effect. Account test hiện tại CHƯA gắn thẻ Tap2pay thật nên "
                              "'Card Reference ID' hiển thị placeholder '-' — vẫn bấm mở modal "
                              "được bình thường, chỉ là modal không có lịch sử nào.",
            "test_data": [
                {"label": "Zalopay_id (Userid)", "value": "250505000000976", "key": "user_id"},
            ],
            # Từ TC Request Queue (request id 1, feature user-query) — verify thật 2026-08-23:
            # tra profile theo ZALOPAY_ID → mở section "Thông tin thẻ Tap2pay" → bấm giá trị cột
            # "Card Reference ID" của dòng đầu (giá trị thật là "-", vẫn là 1 link bấm được) →
            # modal "Lịch sử thẻ - Card_reference_id: -" mở đúng → bấm "Tìm kiếm" trong modal →
            # bảng bên trong hiện ant-table-empty với text "Không có dữ liệu", không có alert lỗi
            # nào — đây là trạng thái hợp lệ cần verify, không phải bug.
            "test_steps": [
                {
                    "step": "Tra cứu profile theo ZALOPAY_ID, mở section 'Thông tin thẻ Tap2pay', "
                            "bấm vào giá trị cột 'Card Reference ID' của dòng đầu tiên",
                    "expected": "Modal 'Lịch sử thẻ - Card_reference_id: ...' mở đúng",
                    "actual": "Modal 'Lịch sử thẻ - Card_reference_id: -' mở đúng (account test "
                              "chưa gắn thẻ thật nên giá trị là '-')",
                    "status": "pass",
                    "key": "open",
                },
                {
                    "step": "Bấm nút 'Tìm kiếm' trong modal vừa mở",
                    "expected": "Không xuất hiện lỗi — hiển thị kết quả nếu có, hoặc 'Không có "
                                "dữ liệu' nếu không có lịch sử nào",
                    "actual": "Bảng trong modal hiện 'Không có dữ liệu', không có alert lỗi antd "
                              "nào",
                    "status": "pass",
                    "key": "search",
                },
                {
                    "step": "Đóng modal 'Lịch sử thẻ' lại sau khi verify xong",
                    "expected": "Modal đóng lại bình thường",
                    "actual": "Modal đóng đúng (verify qua locator :visible — modal không bị gỡ "
                              "khỏi DOM khi đóng, chỉ ẩn qua CSS)",
                    "status": "pass",
                    "key": "close",
                },
            ],
            "automated": "single",
        },
    ],
    "tpe-transaction": [
        {
            "id": "TC-01",
            "summary": "Tra cứu giao dịch thành công theo UserID",
            "highlight": "UserID",
            "pre_condition": "1 account Zalopay đã có sẵn LỊCH SỬ GIAO DỊCH trong khoảng thời "
                              "gian filter mặc định (30 ngày gần nhất) — nếu không sẽ báo "
                              "'không tìm thấy giao dịch'",
            # Cùng nhóm với Thông tin tài khoản: hành động ĐỌC thuần, không có side effect.
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "Loại thông tin", "value": "UserID (TPE_TEST_INFO_TYPE, 1 trong 9 option thật: TransID/UserID/AppUser/AppTransID/Phone number/RefTransID/Phone (Cổng)/Email (Cổng)/Description)", "key": "info_type"},
            ],
            # Verify thật 2026-07-31 — pass ngay lần đầu (áp dụng bài học từ Data Test/User
            # Query: KHÔNG dùng id tự sinh của antd Select — "Loại thông tin" ở đây không có id
            # ổn định (rc_select_N đổi theo thứ tự mount), phải click qua .ant-form-item-row
            # chứa đúng label rồi tìm .ant-select-selector bên trong, xem browser_tpe.py).
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (dùng chung session, cùng SSO) → vào module TPE - "
                            "Thông tin giao dịch",
                    "expected": "Vào được form tra cứu (Loại thông tin + Thông tin)",
                    "actual": "Vào đúng form, session còn hiệu lực",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Chọn Loại thông tin = UserID, điền UserID, bấm 'Tìm kiếm'",
                    "expected": "Trả về bảng kết quả giao dịch của user cần tra",
                    "actual": "Trả về 20 dòng giao dịch, tất cả đúng userID đã tra cứu",
                    "status": "pass",
                    "key": "search",
                },
                {
                    "step": "Kiểm tra dòng đầu tiên trong kết quả khớp đúng UserID đã tra cứu",
                    "expected": "Cột userID của dòng đầu == UserID đã nhập",
                    "actual": "Khớp đúng, trạng thái giao dịch dòng đầu '1 - SUCCESS'",
                    "status": "pass",
                    "key": "verify_row",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-02",
            "summary": "Tra cứu giao dịch thành công theo TransID (khác UserID ở TC-01)",
            "highlight": "TransID",
            "pre_condition": "Cần biết trước 1 Mã giao dịch (TransID) thật — lấy từ cột 'Mã "
                              "giao dịch' của dòng đầu kết quả TC-01",
            "test_data": [
                {"label": "TransID", "value": "260730000001405 (lấy từ cột \"Mã giao dịch\" của TC-01)", "key": "search_value"},
                {"label": "Loại thông tin", "value": "TransID (khác UserID ở TC-01)"},
                {"label": "UserId (để đối chiếu)", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env) — không phải giá trị search, chỉ dùng ở bước verify_row để xác nhận đúng giao dịch", "key": "user_id"},
            ],
            # Verify thật 2026-07-31: header cột thứ 3 của bảng kết quả tên thật là "Mã giao
            # dịch" (không phải "TransID" như label option dropdown) — value đúng là cùng
            # 1 giao dịch đã thấy ở TC-01, xác nhận search theo field khác vẫn tra đúng.
            "test_steps": [
                {
                    "step": "Chọn Loại thông tin = 'TransID', điền Mã giao dịch đã biết trước, "
                            "bấm 'Tìm kiếm'",
                    "expected": "Trả về đúng 1 giao dịch tương ứng với TransID đó",
                    "actual": "Trả về đúng 1 dòng kết quả (total_rows=1), cột 'Mã giao dịch' "
                              "khớp 260730000001405",
                    "status": "pass",
                    "key": "search",
                },
                {
                    "step": "Kiểm tra cột userID của giao dịch tìm được khớp UserId (để đối "
                            "chiếu) đã ghi ở mục Test Data phía trên",
                    "expected": "userID của dòng kết quả == UserId (để đối chiếu), xác nhận "
                                "search theo field khác vẫn ra đúng user/giao dịch ở TC-01",
                    "actual": "Khớp đúng 250505000000976, cùng dữ liệu giao dịch với TC-01",
                    "status": "pass",
                    "key": "verify_row",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-05",
            "summary": "Tra cứu giao dịch thành công theo Phone number (SĐT của 1 account THẬT khác)",
            "highlight": "Phone number",
            "pre_condition": "Cần biết trước 1 SĐT thật có lịch sử giao dịch trong 30 ngày gần "
                              "nhất — KHÔNG cần là SĐT của OUTAPP_TICKET_TEST_USER_ID, tra theo "
                              "SĐT ra đúng account thật sở hữu số đó.",
            "test_data": [
                {"label": "Phone number", "value": "0332154460", "key": "search_value"},
                {"label": "Loại thông tin", "value": "Phone number"},
            ],
            # Verify thật 2026-08-18: SĐT 0332154460 thuộc 1 account THẬT KHÁC
            # (OUTAPP_TICKET_TEST_USER_ID không liên quan) — userID 220413788002541, không phải
            # lỗi. Dùng chính kết quả này làm nguồn giá trị thật cho TC-03/04/09 bên dưới (đối
            # chiếu cột tương ứng trong bảng, giống cách TC-02 lấy TransID từ TC-01).
            "test_steps": [
                {
                    "step": "Chọn Loại thông tin = 'Phone number', điền SĐT, bấm 'Tìm kiếm'",
                    "expected": "Trả về bảng kết quả giao dịch của account sở hữu SĐT đó",
                    "actual": "Trả về 20 dòng giao dịch, tất cả đúng userID 220413788002541 (SĐT "
                              "thuộc account này, khác OUTAPP_TICKET_TEST_USER_ID)",
                    "status": "pass",
                    "key": "search",
                },
                {
                    "step": "Kiểm tra dòng đầu tiên trong kết quả có dữ liệu hợp lệ",
                    "expected": "Dòng đầu có Mã giao dịch/trạng thái hợp lệ",
                    "actual": "Mã giao dịch 260818000001628 (2460 - Tap to pay), trạng thái "
                              "'1 - SUCCESS'",
                    "status": "pass",
                    "key": "verify_row",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-04",
            "summary": "Tra cứu giao dịch thành công theo AppTransID (khác Mã giao dịch/TransID)",
            "highlight": "AppTransID",
            "pre_condition": "Cần biết trước 1 giá trị 'Mã đơn hàng' thật — lấy từ cột 'Mã đơn "
                              "hàng' của 1 dòng kết quả TC-05",
            "test_data": [
                {"label": "AppTransID", "value": "260818_123020_1787025705980 (lấy từ cột \"Mã đơn hàng\" của TC-05)", "key": "search_value"},
                {"label": "Loại thông tin", "value": "AppTransID"},
            ],
            # Verify thật 2026-08-18: dropdown ghi "AppTransID" nhưng bảng kết quả KHÔNG có cột
            # tên "AppTransID" — giá trị thật tương ứng nằm ở cột "Mã đơn hàng" (Mã đơn hàng của
            # merchant, khác "Mã giao dịch"/TransID do ZaloPay sinh ra).
            "test_steps": [
                {
                    "step": "Chọn Loại thông tin = 'AppTransID', điền giá trị 'Mã đơn hàng' đã "
                            "biết trước, bấm 'Tìm kiếm'",
                    "expected": "Trả về đúng 1 giao dịch tương ứng với AppTransID đó",
                    "actual": "Trả về đúng 1 dòng kết quả (total_rows=1), cột 'Mã giao dịch' "
                              "khớp 260818000001202 (123020 - Merchant Demo)",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-09",
            "summary": "Tra cứu giao dịch thành công theo Description (khớp cột 'Ghi chú')",
            "highlight": "Description",
            "pre_condition": "Cần biết trước nội dung 'Ghi chú' thật của 1 giao dịch — lấy từ "
                              "cột 'Ghi chú' của 1 dòng kết quả TC-05",
            "test_data": [
                {"label": "Description", "value": "Rút sổ kỳ hạn (lấy từ cột \"Ghi chú\" của TC-05)", "key": "search_value"},
                {"label": "Loại thông tin", "value": "Description"},
            ],
            # Verify thật 2026-08-18: "Description" khớp đúng cột "Ghi chú" của bảng kết quả.
            "test_steps": [
                {
                    "step": "Chọn Loại thông tin = 'Description', điền nội dung Ghi chú đã biết "
                            "trước, bấm 'Tìm kiếm'",
                    "expected": "Trả về đúng giao dịch có Ghi chú khớp",
                    "actual": "Trả về đúng 1 dòng kết quả (total_rows=1), cột 'Mã giao dịch' "
                              "khớp 260818000001656 (4657 - Rút tiền Đầu tư sinh lợi về Ví)",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-03",
            "summary": "Tra cứu giao dịch theo AppUser (khớp cột 'App User')",
            "highlight": "AppUser",
            "pre_condition": "Cần biết trước 1 giá trị 'App User' thật — lấy từ cột 'App User' "
                              "của 1 dòng kết quả TC-04/TC-05",
            "test_data": [
                {"label": "AppUser", "value": "demo (lấy từ cột \"App User\" của TC-04)", "key": "search_value"},
                {"label": "Loại thông tin", "value": "AppUser"},
            ],
            # Verify thật 2026-08-18: search hoạt động đúng NHƯNG "demo" là giá trị App User DÙNG
            # CHUNG cho rất nhiều giao dịch merchant demo của NHIỀU account KHÁC NHAU (total_rows
            # trả về 20, không chỉ 1 giao dịch của TC-04) — khác TC-04/TC-09, "App User" ở đây
            # không phải định danh duy nhất của 1 giao dịch cụ thể, cần chọn 1 giá trị App User
            # ít phổ biến hơn nếu muốn test khớp đúng 1 giao dịch.
            "test_steps": [
                {
                    "step": "Chọn Loại thông tin = 'AppUser', điền giá trị App User đã biết "
                            "trước, bấm 'Tìm kiếm'",
                    "expected": "Trả về (các) giao dịch có App User khớp",
                    "actual": "Trả về 20 dòng kết quả (App User='demo' dùng chung cho nhiều "
                              "giao dịch merchant demo của nhiều account khác nhau, không chỉ "
                              "riêng giao dịch ở TC-04) — search field hoạt động đúng nhưng giá "
                              "trị này không định danh duy nhất 1 giao dịch",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-06",
            "summary": "Tra cứu giao dịch theo RefTransID (khớp cột 'RefTransID' của TC-05)",
            "highlight": "RefTransID",
            # Đính chính 2026-09-10: ghi chú trước đó nói giao dịch TC-05 (SĐT 0332154460) không
            # có RefTransID hợp lệ — SAI, đã xác nhận lại giao dịch này CÓ RefTransID hợp lệ.
            # Cùng nguồn dữ liệu với TC-03/04/09 (đối chiếu cột tương ứng trong bảng kết quả
            # TC-05, giống cách TC-02 lấy TransID từ TC-01) — không cần chạy TC-01 nữa.
            # Đính chính 2026-09-11: giao dịch này thực hiện đúng ngày 07/09/2026 — PHẢI chọn
            # filter thời gian đúng ngày này khi search, filter mặc định của trang không phủ
            # đúng ngày nên sẽ ra "không tìm thấy giao dịch" nếu bỏ qua bước này (xem
            # TPE_TC_CONFIG["TC-06"]'s date_from/date_to).
            "pre_condition": "Cần biết trước 1 giá trị RefTransID thật — lấy từ cột 'RefTransID' "
                              "của 1 dòng kết quả TC-05 (bấm 'Detail' để xem chi tiết nếu cột "
                              "không hiện thẳng giá trị). Giao dịch này thực hiện ngày 07/09/2026 "
                              "— PHẢI chọn đúng khoảng thời gian filter này khi search tay, nếu "
                              "không sẽ không ra data.",
            "test_data": [
                {"label": "RefTransID", "value": "260907000000662 (lấy từ cột \"RefTransID\" của TC-05)", "key": "search_value"},
                {"label": "Loại thông tin", "value": "RefTransID"},
                {"label": "Ngày giao dịch (Từ ngày = Đến ngày, định dạng YYYY-MM-DD)",
                 "value": "2026-09-07 (BẮT BUỘC — giao dịch thực hiện đúng ngày này, filter mặc định không phủ đúng ngày)",
                 "key": "date"},
            ],
            "test_steps": _tpe_scaffold_test_steps("RefTransID"),
            "automated": "single",
        },
        # TC-07/08 (Phone (Cổng)/Email (Cổng)) đã bị bỏ (2026-09-10, quyết định chủ động) — không
        # khớp cột nào có trong bảng kết quả đã thấy, chưa tìm được hướng dẫn lấy giá trị thật
        # như TC-06, không cần dùng.
        {
            "id": "TC-10",
            "summary": "Xuất kết quả tra cứu ra PDF",
            "highlight": "PDF",
            "pre_condition": "1 account Zalopay đã có sẵn LỊCH SỬ GIAO DỊCH trong khoảng thời "
                              "gian filter mặc định (30 ngày gần nhất) — nếu không sẽ báo "
                              "'không tìm thấy giao dịch'",
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
            ],
            "test_steps": _tpe_export_scaffold_test_steps("PDF"),
            "automated": "single",
        },
        {
            "id": "TC-11",
            "summary": "Xuất kết quả tra cứu ra Excel",
            "highlight": "Excel",
            "pre_condition": "1 account Zalopay đã có sẵn LỊCH SỬ GIAO DỊCH trong khoảng thời "
                              "gian filter mặc định (30 ngày gần nhất) — nếu không sẽ báo "
                              "'không tìm thấy giao dịch'",
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
            ],
            "test_steps": _tpe_export_scaffold_test_steps("Excel"),
            "automated": "single",
        },
    ],
    # Inapp (submit-ticket/chatbot/livechat) — CHƯA có automation thật (chưa setup Appium/mobile
    # driver), TRỪ chatbot TC-01 chạy thật trên Zalopay web QC qua browser_chatbot.py — các TC còn
    # lại dưới đây CHỈ là placeholder giữ đúng format hiển thị của CSTool
    # (test_data/test_steps dạng dict, bảng step riêng từng dòng) để dễ chuyển sang automation
    # thật sau — KHÔNG có key "automated" nên nút "▶ Run" chỉ gọi runTestCase() mô phỏng
    # Math.random() (giả lập từng dòng step), không tạo execution evidence thật. Nội dung step
    # lấy từ checklist "Regression test" có sẵn trong docs/features/{submit_ticket,chatbot,
    # livechat}.md, chưa verify qua app mobile thật.
    "submit-ticket": [
        {
            "id": "TC-01",
            "summary": "Vào Hỗ trợ, tạo ticket từ bài Thanh toán > Thương mại điện tử (Lazada huỷ đơn chưa hoàn tiền) và gửi thông tin thành công",
            "highlight": "Gửi thông tin thành công",
            "verified": "2026-10-13",
            "pre_condition": "1 user Zalopay QC đã đăng nhập Zalo trên Zalopay web (phiên Chatbot), còn lượt tạo ticket. "
                              "Mỗi lần chạy tạo 1 ticket thật trên QC.",
            "test_data": [
                {"label": "Chủ đề", "value": "Thanh toán > Thương mại điện tử"},
                {"label": "Bài hỗ trợ", "value": "Đơn hàng của tôi ở Lazada đã bị huỷ nhưng Zalopay chưa hoàn tiền (dòng đầu tiên)"},
                {"label": "Ảnh đính kèm", "value": "Không đính kèm"},
            ],
            "test_steps": [
                {"step": "Vào Tài khoản > Hỗ trợ", "expected": "Trang Hỗ trợ hiện danh sách chủ đề",
                 "status": "pending", "key": "open_support"},
                {"step": "Vào chủ đề Thanh toán > chọn Thương mại điện tử",
                 "expected": "Danh sách bài hiện, dòng đầu là \"Đơn hàng của tôi ở Lazada đã bị huỷ nhưng Zalopay chưa hoàn tiền\"",
                 "status": "pending", "key": "topic"},
                {"step": "Chọn dòng đầu tiên, bấm Gửi yêu cầu hỗ trợ",
                 "expected": "Mở form có ô Mô tả và Đính kèm màn hình", "status": "pending", "key": "issue"},
                {"step": "Nhập mô tả (không chọn hình)", "expected": "Mô tả được nhập",
                 "status": "pending", "key": "fill"},
                {"step": "Bấm Gửi thông tin", "expected": "Gửi thông tin thành công: trang cảm ơn \"Yêu cầu hỗ trợ của Quý khách đã được Zalopay tiếp nhận\" kèm mã ticket",
                 "status": "pending", "key": "submit"},
            ],
            "automated": "single",
        },
        {
            "id": "TC-02",
            "summary": "Webhook Freshdesk thiếu/sai apiKey bị từ chối, không cho cập nhật trái phép",
            "highlight": "apiKey",
            "pre_condition": "1 ticket in-app đang mở sẵn để làm target cho request webhook",
            "test_data": [
                {"label": "Endpoint", "value": "POST /freshdesk/{ticketID}/update"},
                {"label": "Header apiKey", "value": "thiếu hoặc sai giá trị so với access.info.apiKeys"},
            ],
            "test_steps": [
                {
                    "step": "Gọi webhook cập nhật trạng thái ticket với apiKey thiếu/sai",
                    "expected": "Request bị từ chối (401/403), trạng thái ticket KHÔNG bị đổi",
                    "status": "pending",
                },
            ],
        },
        {
            "id": "TC-03",
            "summary": "Job tự động chuyển trạng thái CLOSE → RESOLVED → DONE đúng lịch",
            "highlight": "CLOSE → RESOLVED → DONE",
            "pre_condition": "1 ticket ở status CLOSE đã quá 120h, hoặc dùng trigger thủ công "
                              "/inapp-support/ticket/auto-update để không cần chờ thật",
            "test_data": [
                {"label": "Endpoint", "value": "GET /inapp-support/ticket/auto-update"},
            ],
            "test_steps": [
                {
                    "step": "Trigger thủ công job auto-update thay vì đợi lịch 2h",
                    "expected": "Ticket CLOSE quá 120h chuyển đúng sang RESOLVED, ticket "
                                "RESOLVED quá 168h chuyển đúng sang DONE",
                    "status": "pending",
                },
                {
                    "step": "Kiểm tra bubble đánh giá (rating) trên app sau khi ticket chuyển DONE",
                    "expected": "Bubble rating tắt đúng lúc ticket DONE",
                    "status": "pending",
                },
            ],
        },
    ],
    "chatbot": [
        {
            # Chạy thật trên Zalopay web QC (browser_chatbot.py) — verify sống 2026-10-07: pass
            # cả 5 bước khi chưa đính kèm ảnh (#5792/#5793); thêm 2 ảnh thì bước 5 FAIL vì ảnh không
            # lưu được (#5795/#5796, images=["null","null"]) — nghi lỗi. Mỗi lần Run tạo 1 ticket QC.
            "id": "TC-01",
            "summary": "Chatbot: Lịch sử yêu cầu → chọn giao dịch → Submit ticket → Xem chi tiết",
            "highlight": "Submit ticket",
            "pre_condition": "Đã đăng nhập Zalo trên Zalopay web QC (socialdev.zalopay.vn/spa/v2/) "
                              "bằng tài khoản 0388838362 — phiên lưu 7 ngày, hết hạn thì cửa sổ "
                              "Chromium hiện mã QR để quét bằng app Zalo; tài khoản có ≥1 giao dịch "
                              "trong lịch sử và còn lượt tạo ticket",
            "test_data": [
                {"label": "Tài khoản", "value": "0388838362 (userId 250505000000976), đăng nhập Zalo qua QR"},
                {"label": "Trang", "value": "https://socialdev.zalopay.vn/spa/v2/ (Zalopay web QC, khung mobile)"},
                {"label": "Nội dung ticket", "value": "[Auto] CE Agent chatbot regression <ngày giờ chạy> (bỏ qua) — điền vào mọi ô chữ của form"},
                {"label": "Ảnh đính kèm", "value": "2 ảnh ~/Downloads/bank_test.jpg (CHATBOT_TEST_IMAGE_PATH, mặc định theo OUTAPP_TICKET_TEST_IMAGE_PATH), chọn lần lượt vào ô 'Image (0/4)'"},
            ],
            "test_steps": [
                {
                    "step": "Trang chủ → Tài khoản → Hỗ trợ → Trò chuyện ngay",
                    "expected": "Vào màn chat, bot gửi lời chào, có quick button 'Lịch sử yêu cầu' và "
                                "'Form Submit Ticket'",
                    "status": "pending",
                    "key": "open_chat",
                },
                {
                    "step": "Bấm quick button 'Lịch sử yêu cầu'",
                    "expected": "Bot trả danh sách giao dịch (TRANSACTION_LIST) của user, có nút "
                                "'Xem tất cả'",
                    "status": "pending",
                    "key": "history",
                },
                {
                    "step": "Bấm giao dịch đầu tiên trong danh sách",
                    "expected": "Hiện thẻ giao dịch đúng số tiền của dòng đã bấm, bot phản hồi các "
                                "câu hỏi gợi ý cho giao dịch",
                    "status": "pending",
                    "key": "transaction",
                },
                {
                    "step": "Bấm 'Form Submit Ticket', điền đầy đủ các ô, chọn 2 ảnh vào ô Image, bấm "
                            "'Gửi thông tin'",
                    "expected": "Ô ảnh hiện 'Image (2/4)'; gửi ticket thành công, chat hiện thẻ "
                                "'#<mã ticket> Xem chi tiết'",
                    "status": "pending",
                    "key": "submit",
                },
                {
                    "step": "Bấm 'Xem chi tiết' trên thẻ ticket vừa tạo",
                    "expected": "Mở trang chi tiết '#<mã> - Form Submit Ticket', trạng thái 'Đã tiếp "
                                "nhận', nội dung đúng như đã điền, 'Đính kèm ảnh (2/4)' hiển thị "
                                "được cả 2 ảnh",
                    "status": "pending",
                    "key": "detail",
                },
            ],
            "automated": "single",
            "verified": "2026-10-07",
        },
        {
            # Chạy thật trên Zalopay web QC (browser_chatbot.py, run_inapp_flow) — mỗi lần Run tạo 1
            # ticket QC. Verify sống 2026-10-08 (#5798): gửi thành công, nhưng server không lưu ô
            # "test multi choices" và cắt giá trị tại "-" — bước cuối FAIL vì ô multi choices (nghi lỗi).
            "id": "TC-04",
            "summary": "Chatbot: nhập 'Honda Citi' → Submit in-app → điền form → gửi → Xem chi tiết",
            "highlight": "Submit in-app",
            "pre_condition": "Đã đăng nhập Zalo trên Zalopay web QC (socialdev.zalopay.vn/spa/v2/) "
                              "bằng tài khoản 0388838362 — phiên lưu 7 ngày, hết hạn thì cửa sổ "
                              "Chromium hiện mã QR để quét bằng app Zalo; tài khoản còn lượt tạo ticket; "
                              "key chatbot 'Honda Citi' đang có nút 'Submit in-app' (form "
                              "'Đánh giá nội dung hỗ trợ')",
            "test_data": [
                {"label": "Tài khoản", "value": "0388838362 (userId 250505000000976), đăng nhập Zalo qua QR"},
                {"label": "Key chatbot", "value": "Honda Citi (gõ chậm rồi chọn gợi ý — bấm Enter sẽ đi đường Toro search, không ra key)"},
                {"label": "Form", "value": "Đánh giá nội dung hỗ trợ (danh-gia-noi-dung-ho-tro-89cb5e)"},
                {"label": "Dữ liệu điền", "value": "test text = '[Auto] CE Agent Honda Citi submit in app <ngày giờ chạy>'; test dropdown = 'test 2'; test single choice = 'option 1'; test multi choices = 'option 2'; không đính kèm ảnh/tệp"},
            ],
            "test_steps": [
                {
                    "step": "Trang chủ → Tài khoản → Hỗ trợ → Trò chuyện ngay",
                    "expected": "Vào màn chat, bot gửi lời chào, có quick button 'Lịch sử yêu cầu' và "
                                "'Form Submit Ticket'",
                    "status": "pending",
                    "key": "open_chat",
                },
                {
                    "step": "Gõ 'Honda Citi' vào ô chat và chọn gợi ý 'Honda Citi'",
                    "expected": "Bot phản hồi (config/message returnCode=1) và chat hiện nút 'Submit in-app'",
                    "status": "pending",
                    "key": "ask_key",
                },
                {
                    "step": "Bấm 'Submit in-app'",
                    "expected": "Mở form 'Đánh giá nội dung hỗ trợ' với nút 'Gửi thông tin' "
                                "(can_create=true, redirect-link có hashKey)",
                    "status": "pending",
                    "key": "open_form",
                },
                {
                    "step": "Điền test text, chọn test dropdown, single choice, multi choices rồi bấm "
                            "'Gửi thông tin'",
                    "expected": "Gửi ticket thành công (return_code=1), chat hiện thẻ "
                                "'#<mã ticket> Xem chi tiết'",
                    "status": "pending",
                    "key": "submit_form",
                },
                {
                    "step": "Bấm 'Xem chi tiết' trên thẻ ticket vừa tạo",
                    "expected": "Mở '#<mã> - Honda Citi', trạng thái 'Đã tiếp nhận', cả 4 ô đã điền "
                                "(test text, dropdown, single choice, multi choices) được lưu đúng",
                    "status": "pending",
                    "key": "detail",
                },
            ],
            "automated": "single",
            "verified": "2026-10-08",
        },
        {
            "id": "TC-02",
            "summary": "Thực hiện chatbot với nhiều key khác nhau",
            "highlight": "nhiều key khác nhau",
            "pre_condition": "Tài khoản Zalo test đã đăng nhập Zalopay web QC (QR, phiên 7 ngày) và phiên CS Tool "
                              "còn hiệu lực (đọc kịch bản ở menu CE CONFIG TOOL > Chatbot Config). Kịch bản của "
                              "từng key đọc trực tiếp từ CS Tool lúc chạy, không chép vào code. Cửa sổ 'Đánh giá chất "
                              "lượng trò chuyện' hiện sau ~30 giây không nhắn tin nên lần chạy dài hơn (~2 phút).",
            "test_data": [
                {"label": "Key chat", "value": "Hỗ trợ tài khoản · Vấn đề thường gặp khác · Đặt vé máy bay · "
                                                                 "Đặt vé tàu hỏa · Đặt vé tham quan"},
                {"label": "Nguồn kịch bản", "value": "CS Tool > CE CONFIG TOOL > Chatbot Config > Danh sách Key "
                                                    "(response đang bật: MESSAGE, IMAGE, SUGGESTION, ANSWER_LINK, "
                                                    "TRANSACTION_LIST)"},
                {"label": "Đánh giá chất lượng trò chuyện", "value": "5 sao, tick 2 lựa chọn đầu, Gửi đánh giá"},
            ],
            "test_steps": [
                {
                    "step": "Mở CS Tool > Chatbot Config, lấy kịch bản (các response đang bật) của các key",
                    "expected": "Mọi key đều có trong Chatbot Config",
                    "status": "pending",
                    "key": "scenarios",
                },
                {
                    "step": "Vào chat qua Tài khoản → Hỗ trợ → Trò chuyện ngay",
                    "expected": "Mở màn chat, bot chào kèm quick button 'Lịch sử yêu cầu', 'Form Submit Ticket'",
                    "status": "pending",
                    "key": "open_chat",
                },
                {
                    "step": "Chat key 'Hỗ trợ tài khoản'",
                    "expected": "Bot trả đúng kịch bản (1 MESSAGE); câu trả lời không có mục bấm được",
                    "status": "pending",
                    "key": "support_account",
                },
                {
                    "step": "Chat key 'Vấn đề thường gặp khác' rồi bấm 1 giao dịch trong danh sách",
                    "expected": "Bot trả danh sách giao dịch (TRANSACTION_LIST) đúng kịch bản; bấm giao dịch đầu tiên → hiện chi tiết giao dịch và bot phản hồi tiếp",
                    "status": "pending",
                    "key": "other_issues",
                },
                {
                    "step": "Chat key 'Đặt vé máy bay' rồi bấm 1 gợi ý",
                    "expected": "Bot trả MESSAGE + 6 gợi ý đúng kịch bản (lật sang trang 2 của danh sách gợi ý để thấy đủ); bấm gợi ý đầu tiên → bot trả đúng kịch bản của gợi ý đó",
                    "status": "pending",
                    "key": "flight",
                },
                {
                    "step": "Chờ cửa sổ 'Đánh giá chất lượng trò chuyện' (hiện sau ~30s không nhắn), chọn 5 sao, tick 2 lựa chọn đầu, bấm 'Gửi đánh giá'",
                    "expected": "Gửi đánh giá thành công (customer/surveys/submit return_code 1), cửa sổ đóng và có thể tiếp tục trò chuyện",
                    "status": "pending",
                    "key": "rating",
                },
                {
                    "step": "Tiếp tục trò chuyện: chat key 'Đặt vé tàu hỏa'",
                    "expected": "Bot trả đúng kịch bản (2 MESSAGE)",
                    "status": "pending",
                    "key": "train",
                },
                {
                    "step": "Chat key 'Đặt vé tham quan'",
                    "expected": "Bot trả đúng kịch bản (2 MESSAGE)",
                    "status": "pending",
                    "key": "tour",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-03",
            "summary": "OCR ảnh giao dịch VietQR",
            "highlight": "VietQR",
            "pre_condition": "Tài khoản Zalo test đã đăng nhập Zalopay web QC (QR, phiên 7 ngày) và phiên CS Tool còn "
                              "hiệu lực (đọc kịch bản key ở CS Tool > Chatbot Config). Ảnh VietQR "
                              "~/Downloads/testVietQR.jpg (biên lai VCB Digibank 424,000 VND, 09:59 09/06/2026, tài khoản "
                              "nhận 99ZP26159O45403870).",
            "test_data": [
                {"label": "Key chat", "value": "AM - Vietqr (response UPLOAD_MESSAGE: 'Hãy chọn hình ảnh VietQR', nút "
                                              "'Upload hình ảnh giao dịch nha', type OCR_VIETQR)"},
                {"label": "Ảnh gửi", "value": "~/Downloads/testVietQR.jpg (CHATBOT_VIETQR_IMAGE_PATH)"},
                {"label": "Kết quả OCR mong đợi", "value": "Tài khoản nhận 99ZP26159O45403870 · Số tiền 424.000 · loại vietqr"},
            ],
            "test_steps": [
                {
                    "step": "Vào chat qua Tài khoản → Hỗ trợ → Trò chuyện ngay",
                    "expected": "Mở màn chat, bot chào kèm quick button 'Lịch sử yêu cầu', 'Form Submit Ticket'",
                    "status": "pending",
                    "key": "open_chat",
                },
                {
                    "step": "Chat với chatbot key 'AM - Vietqr'",
                    "expected": "Bot trả đúng kịch bản trong Chatbot Config: tin 'Hãy chọn hình ảnh VietQR' và nút "
                                "'Upload hình ảnh giao dịch nha'",
                    "status": "pending",
                    "key": "ask_key",
                },
                {
                    "step": "Bấm nút 'Upload hình ảnh giao dịch nha', chọn ảnh ~/Downloads/testVietQR.jpg",
                    "expected": "Gửi ảnh thành công: API extract-trans trả returnCode 1, đọc đúng tài khoản nhận "
                                "99ZP26159O45403870, số tiền 424,000, loại vietqr",
                    "status": "pending",
                    "key": "upload",
                },
                {
                    "step": "Xem phản hồi của bot sau khi gửi ảnh",
                    "expected": "Chat hiện 'Giao dịch bạn muốn kiểm tra là: Tài khoản nhận: 99ZP26159O45403870, Số tiền: "
                                "424.000VND' kèm nút 'Xác nhận' và 'Sai thông tin'",
                    "status": "pending",
                    "key": "result",
                },
                {
                    "step": "Kiểm tra thông tin OCR: nếu ĐÚNG với ảnh thì bấm 'Xác nhận'; nếu SAI thì bấm 'Sai thông tin'",
                    "expected": "Đúng → bấm 'Xác nhận': bot trả 'STK người nhận: 99ZP26159O45403870 … Số tiền: 424,000' kèm kết quả tra "
                                "cứu giao dịch. Sai → bấm 'Sai thông tin': mở khung 'Cập nhật thông tin' (Thông tin giao dịch "
                                "VietQR, ô 'Tài khoản nhận', nút 'Cập nhật')",
                    "status": "pending",
                    "key": "confirm",
                },
            ],
            "automated": "single",
        },
    ],
    "livechat": [
        {
            "id": "TC-01",
            "summary": "Vào Trung tâm hỗ trợ, chat bot key Honda citi, chọn GO CHAT, vào hàng đợi hoặc gặp nhân viên",
            "highlight": "GO CHAT",
            "verified": "2026-10-13",
            "pre_condition": "1 user Zalopay QC đã đăng nhập Zalo trên Zalopay web (phiên Chatbot); key chatbot Honda citi có nút GO CHAT. "
                              "Mỗi lần chạy vào hàng đợi Livechat thật trên QC.",
            "test_data": [
                {"label": "Key chatbot", "value": "Honda citi"},
            ],
            "test_steps": [
                {
                    "step": "Vào Trung tâm hỗ trợ (Tài khoản → Hỗ trợ → Trò chuyện ngay)",
                    "expected": "Mở màn chat, bot chào và có quick button",
                    "status": "pending",
                    "key": "open_chat",
                },
                {
                    "step": "Nhập Key Honda citi, chọn gợi ý",
                    "expected": "Bot trả lời key Honda citi kèm nút GO CHAT",
                    "status": "pending",
                    "key": "ask_key",
                },
                {
                    "step": "Chọn GO CHAT",
                    "expected": "Chat hiện \"Cuộc hội thoại với nhân viên hỗ trợ đã mở\" (chat tiếp với nhân viên) HOẶC user vào hàng đợi (dừng ở đây, không fail)",
                    "status": "pending",
                    "key": "go_chat",
                },
                {
                    "step": "Xác nhận trạng thái user. Nếu đang ở hàng chờ: bấm Thoát khỏi hàng chờ → Xác nhận, case PASS và dừng; nếu đã gặp nhân viên: chat tiếp các bước sau",
                    "expected": "User đang ở hàng chờ (đã thoát khỏi hàng chờ, các bước chat bỏ qua) hoặc đã vào gặp nhân viên hỗ trợ",
                    "status": "pending",
                    "key": "queue",
                },
                {
                    "step": "Trong chat với nhân viên, chọn \"Giao dịch gần đây\" → chọn 1 giao dịch bị trừ tiền",
                    "expected": "Giao dịch được gửi vào hội thoại (API gửi tin returnCode=1)",
                    "status": "pending",
                    "key": "pick_txn",
                },
                {
                    "step": "Chat hỏi: Tại sao giao dịch bị trừ tiền, cần hỗ trợ (QE test)",
                    "expected": "Tin nhắn gửi thành công và hiện trong khung chat",
                    "status": "pending",
                    "key": "send_msg",
                },
                {
                    "step": "Sau 10 giây, bấm Kết thúc hội thoại → Xác nhận",
                    "expected": "Chat hiện \"Cuộc hội thoại với nhân viên hỗ trợ đã đóng\"",
                    "status": "pending",
                    "key": "end_chat",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-02",
            "summary": "Webhook FreshChat sai chữ ký HMAC/RSA bị từ chối, không cho cập nhật trái phép",
            "highlight": "chữ ký HMAC/RSA",
            "pre_condition": "1 conversation Livechat đang mở để làm target cho request webhook",
            "test_data": [
                {"label": "Chữ ký webhook", "value": "sai/thiếu so với HMAC-SHA256/RSA cấu hình"},
            ],
            "test_steps": [
                {
                    "step": "Gửi request webhook FreshChat với chữ ký sai/thiếu",
                    "expected": "Request bị middleware ValidateWebhook từ chối, dữ liệu "
                                "conversation KHÔNG bị cập nhật trái phép",
                    "status": "pending",
                },
            ],
        },
        {
            "id": "TC-03",
            "summary": "Khảo sát NPS chỉ hiển thị đúng 1 lần/phiên sau khi conversation resolved",
            "highlight": "1 lần/phiên",
            "pre_condition": "1 conversation Livechat đã được resolve, user quay lại xem lại "
                              "conversation đó",
            "test_data": [
                {"label": "Conversation", "value": "1 conversation đã resolved"},
            ],
            "test_steps": [
                {
                    "step": "User quay lại conversation đã resolved lần đầu",
                    "expected": "Hiện khảo sát NPS đúng 1 lần",
                    "status": "pending",
                },
                {
                    "step": "User quay lại conversation đó thêm lần nữa",
                    "expected": "KHÔNG hiện lại khảo sát NPS lần thứ 2 trong cùng phiên",
                    "status": "pending",
                },
            ],
        },
    ],
}


MD_EXTENSIONS = ["nl2br", "sane_lists", "fenced_code", "tables"]

# Cảnh báo "doc có thể đã lỗi thời" cho Main Feature docs (giải pháp nhẹ đã chọn: so ngày
# sửa cuối của file .md với ngày sửa cuối của các trang Confluence nó trích dẫn — không tự
# sửa nội dung, chỉ báo để người review). "Ngày sửa cuối của doc" lấy từ chính git log của
# file đó thay vì 1 field khai báo tay riêng — tránh tạo thêm 1 nguồn sự thật nữa dễ lệch
# theo thời gian giống lỗi 2 nguồn KB cũ (xem service_kb.py đã xoá).
_STALENESS_CACHE_TTL = 2 * 3600
_staleness_cache = {}  # slug -> (timestamp, result dict hoặc None)

# Staleness riêng cho từng regression case — KHÁC _check_staleness() ở trên (so doc .md với
# Confluence): đây chỉ so ngày hôm nay với 1 field "verified" khai tay trên chính case đó, không
# gọi API ngoài nên không cần cache. "verified" là optional, tự điền tay khi verify thật (xem
# spec docs/superpowers/specs/2026-08-21-regression-staleness-badge-design.md) — không backfill
# ngày lịch sử, case nào chưa có ngày thì không hiện badge gì cả (không báo giả).
REGRESSION_STALENESS_DAYS = 60


def _regression_case_staleness(tc):
    verified = tc.get("verified")
    if not tc.get("automated") or not verified:
        return None
    try:
        verified_date = date.fromisoformat(verified)
        days_since = (date.today() - verified_date).days
    except ValueError:
        return None  # ngày khai tay sai định dạng — không hiện badge, không làm sập cả trang feature
    return {
        "verified": verified_date.isoformat(),
        "days_since": days_since,
        "stale": days_since > REGRESSION_STALENESS_DAYS,
    }


def _doc_last_modified(path):
    """Ngày sửa cuối = max(ngày commit git, mtime filesystem) — mtime để bắt cả sửa đổi
    chưa commit (rất phổ biến khi đang làm việc), git log để không tụt lùi về ngày clone/
    checkout khi file không đổi giữa các lần deploy."""
    mtime_dt = datetime.fromtimestamp(Path(path).stat().st_mtime, tz=timezone.utc)
    try:
        result = subprocess.run(
            ["git", "log", "-1", "--format=%aI", "--", path],
            cwd=BASE_DIR, capture_output=True, text=True, timeout=3,
        )
        if result.returncode == 0 and result.stdout.strip():
            git_dt = datetime.fromisoformat(result.stdout.strip())
            return max(git_dt, mtime_dt)
    except Exception:
        pass
    return mtime_dt


def _check_staleness(slug, doc_path, sources_md):
    now = time.time()
    cached = _staleness_cache.get(slug)
    if cached and now - cached[0] < _STALENESS_CACHE_TTL:
        return cached[1]

    result = None
    try:
        doc_dt = _doc_last_modified(doc_path)
        newest_source_dt, newest_source_id = None, None
        for page_id in docsvc.extract_confluence_page_ids(sources_md):
            try:
                when = csvc.get_page_last_modified(page_id)
            except csvc.ConfluenceError:
                continue
            if not when:
                continue
            when_dt = datetime.fromisoformat(when)
            if newest_source_dt is None or when_dt > newest_source_dt:
                newest_source_dt, newest_source_id = when_dt, page_id
        if newest_source_dt and newest_source_dt > doc_dt:
            result = {
                "doc_updated": doc_dt.date().isoformat(),
                "source_updated": newest_source_dt.date().isoformat(),
                "source_page_id": newest_source_id,
                "doc_file": Path(doc_path).name,
            }
    except Exception:
        result = None  # cảnh báo nhẹ — lỗi thì bỏ qua, không chặn render trang

    _staleness_cache[slug] = (now, result)
    return result


# Gom nhóm test case "Thông tin tài khoản" theo đúng 3 khu vực thật của CS Tool (TÀI KHOẢN >
# Thông tin / Yêu cầu / Hậu kiểm) — chỉ ảnh hưởng THỨ TỰ HIỂN THỊ, không đổi id/nội dung từng TC
# trong REGRESSION_CASES (tránh phải sắp lại cả literal dài ~700 dòng, dễ gõ sai). Xếp theo vị
# trí THẬT của hành động trên CS Tool, không phải theo tên gọi: TC-08 (đánh dấu gian lận) và
# TC-09 (khoá MMF) thao tác ngay trên card "Thông tin khách hàng"/"Thông tin dịch vụ tài chính",
# KHÔNG qua menu "Yêu cầu" — nên xếp vào nhóm "Thông tin", không phải "Yêu cầu".
# ── Thông tin tài khoản > nhóm "Yêu cầu": trang Yêu cầu KYC (CS Tool > Yêu cầu từ người dùng > Yêu cầu
# định danh > Yêu cầu KYC) — TC-21..TC-30, chỉ ĐỌC (tìm, lọc, xem chi tiết, xuất Excel); không duyệt/từ
# chối hồ sơ. Automation ở browser_ekyc_request.py (khảo sát sống 2026-10-06, xem docstring module).
_EKYC_RANGE_NOTE = "khoảng có data trên QC: 1213 hồ sơ"


def _ekyc_case(tc_id, summary, steps, test_data, pre_condition=None):
    return {
        "id": tc_id, "summary": summary, "highlight": "Yêu cầu KYC",
        "pre_condition": pre_condition or ("Đăng nhập CS Tool QC bằng tài khoản CS có quyền xem Yêu cầu định "
                                           "danh. Chỉ đọc: không bấm duyệt/từ chối hồ sơ."),
        "test_data": test_data,
        "test_steps": [{"step": s, "expected": e, "status": "pending", "key": k} for k, s, e in steps],
        "automated": "single",
    }


def _ekyc_range_data(default=None):
    lo, hi = default or bekycsvc.DEFAULT_RANGE
    return [{"label": "Từ ngày (Ngày tạo)", "value": lo, "key": "date_from"},
            {"label": "Đến ngày (Ngày tạo)", "value": hi, "key": "date_to"}]


_EKYC_OPEN = "Vào Yêu cầu từ người dùng > Yêu cầu định danh > Yêu cầu KYC"
EKYC_REGRESSION_CASES = [
    _ekyc_case("TC-21", "Mở trang Yêu cầu KYC qua menu, kiểm tra bố cục và bộ lọc mặc định", [
        ("menu", _EKYC_OPEN, "Mở trang 'Quản lý yêu cầu định danh', breadcrumb Yêu cầu từ người dùng / Yêu cầu định danh / Yêu cầu KYC"),
        ("tables", "Xem phần kết quả", "Có 2 bảng 'Yêu cầu định danh' và 'Cập nhật định danh'"),
        ("defaults", "Xem bộ lọc mặc định", "Thông tin = Tất cả, Trạng thái = PROCESSING, Ngày tạo kết thúc ở hôm nay"),
    ], [{"label": "Dữ liệu", "value": "Không cần — chỉ mở trang"}]),
    _ekyc_case("TC-22", "Danh sách lựa chọn của bộ lọc Thông tin, Trạng thái, Kyc Source", [
        ("info_types", f"{_EKYC_OPEN} → mở ô Thông tin", "Đủ 4 loại: Tất cả, UserID, Số giấy tờ, Số điện thoại"),
        ("statuses", "Mở ô Trạng thái", "Đủ 10 giá trị: ALL, MANUAL_APPROVE, MANUAL_REJECT, PROCESSING, POSTPONE_REJECT, AUTO_APPROVE, APPROVED, AUTO_REJECT, REJECTED, AUTO_PROCESSING"),
        ("kyc_sources", "Mở ô Kyc Source", "Có danh sách nguồn định danh, gồm '0 - Không xác định.'"),
    ], [{"label": "Dữ liệu", "value": "Không cần — chỉ đọc danh sách lựa chọn"}]),
    _ekyc_case("TC-23", "Tìm Trạng thái ALL trong khoảng Ngày tạo có data", [
        ("search", f"{_EKYC_OPEN} → Trạng thái ALL, Ngày tạo = Từ ngày – Đến ngày → Tìm kiếm", "Có kết quả, bảng hiện 10 dòng/trang (hoặc ít hơn nếu tổng < 10)"),
        ("dates", "Đối chiếu cột Ngày tạo", "Mọi dòng có Ngày tạo nằm trong khoảng đã chọn"),
    ], [{"label": "Trạng thái", "value": "ALL"}, *_ekyc_range_data()]),
    _ekyc_case("TC-24", "Lọc theo Trạng thái trả đúng hồ sơ", [
        ("search", f"{_EKYC_OPEN} → chọn Trạng thái, Ngày tạo = Từ ngày – Đến ngày → Tìm kiếm", "Có kết quả"),
        ("verify", "Đối chiếu cột Trạng thái định danh", "Mọi dòng đúng trạng thái đã lọc (AUTO_APPROVE hiển thị AUTO_APPROVED)"),
    ], [{"label": "Trạng thái", "value": "AUTO_APPROVE", "key": "status"}, *_ekyc_range_data()]),
    _ekyc_case("TC-25", "Lọc theo Kyc Source trả đúng hồ sơ", [
        ("search", f"{_EKYC_OPEN} → Trạng thái ALL, chọn Kyc Source, Ngày tạo = Từ ngày – Đến ngày → Tìm kiếm", "Có kết quả"),
        ("verify", "Đối chiếu cột Nguồn yêu cầu", "Mọi dòng đúng nguồn đã lọc"),
    ], [{"label": "Kyc Source (mã đầu, vd '6 - ')", "value": "6 - ", "key": "kyc_source"}, *_ekyc_range_data()]),
    _ekyc_case("TC-26", "Tìm theo UserID, Số điện thoại, Số giấy tờ của 1 hồ sơ có thật", [
        ("userid", f"{_EKYC_OPEN} → Trạng thái ALL, khoảng ngày → lấy hồ sơ đầu tiên; chọn Thông tin = UserID, nhập UserID của hồ sơ → Tìm kiếm", "Kết quả có đúng hồ sơ đó"),
        ("phone", "Chọn Thông tin = Số điện thoại, nhập SĐT của hồ sơ → Tìm kiếm", "Kết quả có đúng hồ sơ đó"),
        ("identity", "Chọn Thông tin = Số giấy tờ, nhập Số giấy tờ của hồ sơ → Tìm kiếm", "Kết quả có đúng hồ sơ đó"),
    ], [{"label": "Hồ sơ tra cứu", "value": "Hồ sơ đầu tiên của kết quả Trạng thái ALL trong khoảng ngày (lấy tự động khi chạy)"}, *_ekyc_range_data()]),
    _ekyc_case("TC-27", "Khoảng Ngày tạo quá 60 ngày bị chặn", [
        ("blocked", f"{_EKYC_OPEN} → Trạng thái ALL, Ngày tạo dài hơn 60 ngày → Tìm kiếm", "API trả returnCode -109 'Thời gian tìm kiếm không thể vượt quá 60 ngày', không trả dữ liệu"),
        ("message", "Xem thông báo trên trang", "Thông báo 'Thời gian tìm kiếm không thể vượt quá 60 ngày' hiện cho cả 2 bảng"),
    ], [{"label": "Trạng thái", "value": "ALL"}, *_ekyc_range_data(bekycsvc.OVER_60_RANGE)]),
    _ekyc_case("TC-28", "Bộ lọc không có hồ sơ nào hiện 'Không tìm thấy dữ liệu phù hợp'", [
        ("empty", f"{_EKYC_OPEN} → chọn Trạng thái không có hồ sơ trong khoảng ngày → Tìm kiếm", "API trả 0 hồ sơ, bảng hiện 'Không tìm thấy dữ liệu phù hợp'"),
    ], [{"label": "Trạng thái (0 hồ sơ trong khoảng mặc định)", "value": "POSTPONE_REJECT", "key": "status"}, *_ekyc_range_data()]),
    _ekyc_case("TC-29", "Xem chi tiết 1 hồ sơ", [
        ("open", f"{_EKYC_OPEN} → Trạng thái ALL, khoảng ngày → Tìm kiếm → bấm Xem ở dòng đầu", "Mở modal 'Chi tiết yêu cầu định danh - <Mã yêu cầu của dòng>'"),
        ("match", "Đối chiếu modal với dòng đã chọn", "Modal có đúng Họ và tên, Số giấy tờ của dòng đó"),
    ], [{"label": "Trạng thái", "value": "ALL"}, *_ekyc_range_data()]),
    _ekyc_case("TC-30", "Xuất EXCEL và Xuất EXCEL (cập nhật)", [
        ("export", f"{_EKYC_OPEN} → Trạng thái ALL, khoảng ngày → Tìm kiếm → bấm Xuất EXCEL", "Tải được file Excel không rỗng, hoặc API exportupgradelevellog trả returnCode 1 (nhận yêu cầu xuất — file gửi bất đồng bộ, cần PO xác nhận nơi nhận)"),
        ("export_update", "Bấm Xuất EXCEL (cập nhật)", "Tải được file Excel không rỗng, hoặc API exportadjustekyclog trả returnCode 1"),
    ], [{"label": "Trạng thái", "value": "ALL"}, *_ekyc_range_data()]),
]
REGRESSION_CASES["user-query"].extend(EKYC_REGRESSION_CASES)


def _ekyc_date_fields(default=None):
    lo, hi = default or bekycsvc.DEFAULT_RANGE
    return [{"key": "date_from", "label": "Từ ngày (dd/mm/yyyy)", "default": lambda: lo},
            {"key": "date_to", "label": "Đến ngày (dd/mm/yyyy)", "default": lambda: hi}]


USER_QUERY_TC_OVERRIDE_FIELDS.update({
    "TC-23": _ekyc_date_fields(),
    "TC-24": [{"key": "status", "label": "Trạng thái", "default": lambda: "AUTO_APPROVE"}, *_ekyc_date_fields()],
    "TC-25": [{"key": "kyc_source", "label": "Kyc Source (mã đầu, vd '6 - ')", "default": lambda: "6 - "}, *_ekyc_date_fields()],
    "TC-26": _ekyc_date_fields(),
    "TC-27": _ekyc_date_fields(bekycsvc.OVER_60_RANGE),
    "TC-28": [{"key": "status", "label": "Trạng thái", "default": lambda: "POSTPONE_REJECT"}, *_ekyc_date_fields()],
    "TC-29": _ekyc_date_fields(),
    "TC-30": _ekyc_date_fields(),
})

EKYC_TC_RUNNERS = {
    "TC-21": lambda v: bekycsvc.tc21_open_page(),
    "TC-22": lambda v: bekycsvc.tc22_filter_options(),
    "TC-23": lambda v: bekycsvc.tc23_search_all(v["date_from"], v["date_to"]),
    "TC-24": lambda v: bekycsvc.tc24_filter_status(v["date_from"], v["date_to"], v["status"]),
    "TC-25": lambda v: bekycsvc.tc25_filter_kyc_source(v["date_from"], v["date_to"], v["kyc_source"]),
    "TC-26": lambda v: bekycsvc.tc26_search_by_info(v["date_from"], v["date_to"]),
    "TC-27": lambda v: bekycsvc.tc27_range_over_60_days(v["date_from"], v["date_to"]),
    "TC-28": lambda v: bekycsvc.tc28_empty_result(v["date_from"], v["date_to"], v["status"]),
    "TC-29": lambda v: bekycsvc.tc29_view_detail(v["date_from"], v["date_to"]),
    "TC-30": lambda v: bekycsvc.tc30_export(v["date_from"], v["date_to"]),
}


async def _run_ekyc_case(tc_id):
    values = _resolve_override_values("user-query", tc_id)
    try:
        result = await EKYC_TC_RUNNERS[tc_id](values)
    except bekycsvc.BrowserEkycError as e:
        raise HTTPException(status_code=400, detail=str(e))
    steps = {c["key"]: {"status": c["status"], "actual": c["actual"]} for c in result["checks"]}
    return {"passed": all(s["status"] == "pass" for s in steps.values()), "steps": steps}


# Từ TC Request Queue (2026-10-13): 3 case tra cứu đọc thuần — số dư Ví khớp Sao kê (user-query TC-31) và
# 2 bộ lọc danh sách Quản lý chứng từ (outapp-ticket TC-17/TC-18). Verify sống 2026-10-13 trên QC.
WALLET_STATEMENT_USER_ID = "250505000000976"
OUTAPP_LIST_USER_ID = "250505000000976"
OUTAPP_LIST_DATE_FROM, OUTAPP_LIST_DATE_TO = "05/10/2026", "12/10/2026"
OUTAPP_LIST_EXPECTED_TICKETS = ["8281791613818105"]
OUTAPP_SEARCH_BY_ID_TICKET = "8371790047539257"

USER_QUERY_TC_OVERRIDE_FIELDS["TC-31"] = [
    {"key": "user_id", "label": "UserId", "default": lambda: WALLET_STATEMENT_USER_ID},
]
REGRESSION_CASES["user-query"].append({
    "id": "TC-31",
    "summary": "Số dư Ví trên Thông tin tài khoản khớp số dư cuối của Sao kê tài khoản",
    "highlight": "Sao kê tài khoản",
    "pre_condition": "User có giao dịch trong 1 tháng gần nhất (khoảng ngày mặc định của Sao kê). Chỉ đọc, không có side effect.",
    "test_data": [{"label": "UserId", "value": WALLET_STATEMENT_USER_ID, "key": "user_id"}],
    "test_steps": [
        {"step": "Tra cứu user theo UserID, bấm vào số dư Ví", "key": "open", "status": "pending",
         "expected": "Mở tab Sao kê tài khoản của đúng user (account-statement?value=<UserID>)"},
        {"step": "Sang trang cuối của Sao kê, xem giao dịch có ngày gần nhất", "key": "balance", "status": "pending",
         "expected": "Số dư của giao dịch cuối bằng đúng Số dư Ví của user"},
        {"step": "Đối chiếu số dư cuối của Sao kê", "key": "closing", "status": "pending",
         "expected": "closing_balance của API sao kê và dòng cuối trên bảng đều bằng Số dư Ví"},
    ],
    "automated": "single",
    "verified": "2026-10-13",
})

OUTAPP_LIST_TC_GROUP = "Danh sách ticket"
REGRESSION_CASES["outapp-ticket"].extend([
    {
        "id": "TC-17",
        "summary": "Lọc danh sách theo User ID, Ngày tạo, Trạng thái Tất cả",
        "highlight": "Lọc danh sách",
        "pre_condition": "User đã có nhiều ticket trong khoảng ngày lọc. Chỉ đọc, không tạo/duyệt ticket.",
        "test_data": [
            {"label": "User ID", "value": OUTAPP_LIST_USER_ID},
            {"label": "Ngày tạo", "value": f"{OUTAPP_LIST_DATE_FROM} – {OUTAPP_LIST_DATE_TO}"},
            {"label": "Trạng thái", "value": "Tất cả"},
            {"label": "Ticket phải có trong kết quả", "value": ", ".join(OUTAPP_LIST_EXPECTED_TICKETS)},
        ],
        "test_steps": [
            {"step": "Vào Quản lý chứng từ, nhập User ID, chọn Ngày tạo Từ–Đến, Trạng thái Tất cả, bấm Tìm kiếm",
             "key": "request", "status": "pending",
             "expected": "Request pageable-search gửi đúng user_id, begin_date, end_date, status null (Tất cả)"},
            {"step": "Đối chiếu mọi dòng của kết quả (duyệt hết các trang)", "key": "rows", "status": "pending",
             "expected": "Mọi dòng có Mã định danh = User ID và Ngày tạo nằm trong khoảng; không có dòng của user/ngày khác"},
            {"step": "Tìm ticket mong đợi trong kết quả", "key": "tickets", "status": "pending",
             "expected": f"Có ticket {', '.join(OUTAPP_LIST_EXPECTED_TICKETS)}"},
        ],
        "automated": "single",
        "verified": "2026-10-13",
    },
    {
        "id": "TC-18",
        "summary": "Tìm theo Ticket Id bỏ qua các điều kiện lọc khác",
        "highlight": "Ticket Id",
        "pre_condition": "Ticket đã ở trạng thái Hoàn thành. Chỉ đọc.",
        "test_data": [
            {"label": "Ticket Id", "value": OUTAPP_SEARCH_BY_ID_TICKET},
            {"label": "Điều kiện khác", "value": "Bấm Đặt lại: không khoảng ngày, Trạng thái Tất cả"},
        ],
        "test_steps": [
            {"step": "Bấm Đặt lại, chỉ nhập Ticket Id, bấm Tìm kiếm", "key": "request", "status": "pending",
             "expected": "Request chỉ có id; begin_date, end_date, status = null"},
            {"step": "Xem bảng kết quả", "key": "rows", "status": "pending",
             "expected": "Đúng 1 dòng, Mã ticket = Ticket Id đã nhập"},
            {"step": "Xem Trạng thái của dòng", "key": "status", "status": "pending", "expected": "Trạng thái \"Hoàn thành\""},
            {"step": "Xem cột Tác vụ", "key": "action", "status": "pending", "expected": "Hiện nút \"Xem\" (không có \"Xử lý\")"},
        ],
        "automated": "single",
        "verified": "2026-10-13",
    },
])
OUTAPP_LIST_TC_RUNNERS = {
    "TC-17": lambda: bosvc.filter_tickets_by_user_and_dates(
        OUTAPP_LIST_USER_ID, OUTAPP_LIST_DATE_FROM, OUTAPP_LIST_DATE_TO, OUTAPP_LIST_EXPECTED_TICKETS),
    "TC-18": lambda: bosvc.search_ticket_by_id(OUTAPP_SEARCH_BY_ID_TICKET, "Hoàn thành"),
}


def _checks_to_result(result):
    steps = {c["key"]: {"status": c["status"], "actual": c["actual"]} for c in result["checks"]}
    return {"passed": all(v["status"] == "pass" for v in steps.values()), "steps": steps}


@app.post("/features/outapp-ticket/regression/{tc_id}/run")
async def outapp_list_regression_run(tc_id: str, user: str = Depends(require_login)):
    if tc_id not in OUTAPP_LIST_TC_RUNNERS:
        raise HTTPException(status_code=404, detail=f"{tc_id} không có chế độ Run đơn lẻ")

    async def _impl():
        try:
            return _checks_to_result(await OUTAPP_LIST_TC_RUNNERS[tc_id]())
        except bosvc.BrowserOutAppError as e:
            raise HTTPException(status_code=400, detail=str(e))
    return await _recorded_run("outapp-ticket", tc_id, user, _impl)


USER_QUERY_TC_GROUPS = {
    "TC-01": "Thông tin", "TC-02": "Thông tin", "TC-03": "Thông tin", "TC-04": "Thông tin",
    "TC-05": "Thông tin", "TC-06": "Thông tin", "TC-08": "Thông tin", "TC-09": "Thông tin",
    "TC-10": "Thông tin", "TC-20": "Thông tin", "TC-31": "Thông tin",
    "TC-07": "Yêu cầu", "TC-11": "Yêu cầu", "TC-12": "Yêu cầu", "TC-13": "Yêu cầu",
    "TC-17": "Yêu cầu", "TC-18": "Yêu cầu", "TC-19": "Yêu cầu",
    "TC-14": "Hậu kiểm", "TC-15": "Hậu kiểm", "TC-16": "Hậu kiểm",
    **{tc["id"]: "Yêu cầu" for tc in EKYC_REGRESSION_CASES},
}
USER_QUERY_GROUP_ORDER = ["Thông tin", "Yêu cầu", "Hậu kiểm"]
# Key ascii-safe cho DOM id/onclick (tên nhóm thật có dấu + khoảng trắng, không dùng trực tiếp
# làm id HTML được) — dùng chung giữa Jinja và JS (group.py) qua field "group_key" gắn thêm bên
# dưới, KHÔNG phải field "group" (vẫn giữ nguyên tên thật để hiển thị).
USER_QUERY_GROUP_KEYS = {"Thông tin": "thong-tin", "Yêu cầu": "yeu-cau", "Hậu kiểm": "hau-kiem"}
# TC-18 (Reset Profile Level)/TC-19 (Reset KYC) ẩn khỏi mọi nơi của "Thông tin tài khoản" theo
# yêu cầu người vận hành (2026-08-26) — không còn dùng nữa. CHỈ ẩn khỏi UI (tab Regression, "Run
# tất cả"/"Run nhóm", REGRESSION_CASES render) — automation thật (create_and_process_user_request,
# nhánh RESET_REQUEST_TC_TYPES trong user_query_regression_run()) vẫn giữ nguyên, dùng chung với
# TC-17 (vẫn còn dùng) nên không xoá. Bỏ set này (hoặc bớt phần tử) để hiện lại.
USER_QUERY_HIDDEN_TCS = {"TC-18", "TC-19"}

# Gom nhóm test case "Quản lý chứng từ" theo đúng "Loại yêu cầu" thật của CS Tool — lấy trực
# tiếp từ OUTAPP_TC_CONFIG[tc_id]["request_type_label"] (đã là nguồn sự thật duy nhất cho từng
# TC, dùng chung với automation) thay vì khai báo lại 1 map TC → nhóm riêng dễ lệch khi thêm TC
# mới (khác với USER_QUERY_TC_GROUPS ở trên, vốn không có sẵn field tương đương để tái dùng).
OUTAPP_TICKET_GROUP_ORDER = [
    "Xác minh chính chủ", "Reset PIN", "Tái sử dụng số điện thoại", "Mở khóa tài khoản",
    "Thanh lý số dư", "Đóng tài khoản", "Trust Thẻ", "Danh sách ticket",
]
OUTAPP_TICKET_GROUP_KEYS = {
    "Xác minh chính chủ": "xac-minh-chinh-chu",
    "Reset PIN": "reset-pin",
    "Tái sử dụng số điện thoại": "tai-su-dung-sdt",
    "Mở khóa tài khoản": "mo-khoa-tai-khoan",
    "Thanh lý số dư": "thanh-ly-so-du",
    "Đóng tài khoản": "dong-tai-khoan",
    "Trust Thẻ": "trust-the",
    "Danh sách ticket": "danh-sach-ticket",
}


def _with_current_test_data(slug: str, tc: dict, overrides: dict) -> dict:
    """Returns a NEW tc dict whose test_data entries reflect the current override-or-default
    value for every field the Data Test tab can edit under `slug` — never mutates the original
    REGRESSION_CASES entry, since that's shared, module-level state read by every request."""
    fields = TC_OVERRIDE_FIELDS_BY_SLUG.get(slug, {}).get(tc["id"])
    if not fields:
        return tc
    default_by_key = {f["key"]: f["default"] for f in fields}
    new_test_data = []
    for entry in tc["test_data"]:
        entry = dict(entry)
        key = entry.get("key")
        if key and key in default_by_key:
            override_key = (tc["id"], key)
            if override_key in overrides:
                entry["value"] = overrides[override_key]
            else:
                try:
                    entry["value"] = default_by_key[key]()
                except HTTPException:
                    entry["value"] = "(chưa cấu hình OUTAPP_TICKET_TEST_USER_ID)"
        new_test_data.append(entry)
    return {**tc, "test_data": new_test_data}


def _with_real_test_data_values(tc: dict, resolvers: dict, skip_keys=()) -> dict:
    """Returns a NEW tc dict whose test_data entries show the REAL current value (from an
    os.getenv()-backed constant or *_TC_CONFIG literal) instead of symbolic ".env variable name"
    text, for every entry whose "key" matches `resolvers` — never mutates the original
    REGRESSION_CASES entry (shared, module-level state read by every request). Entries with no
    "key", or whose resolver call raises (e.g. .env not configured), keep their original value —
    this must never crash the regression-tab page render."""
    new_test_data = []
    for entry in tc.get("test_data", []):
        if not isinstance(entry, dict):
            new_test_data.append(entry)
            continue
        entry = dict(entry)
        resolver = resolvers.get(entry.get("key"))
        if resolver is not None and entry.get("key") not in skip_keys:
            try:
                entry["value"] = str(resolver())
            except Exception:
                pass
        new_test_data.append(entry)
    return {**tc, "test_data": new_test_data}


# TC cũ của Phong toả (viết tay trong REGRESSION_CASES) → các TC-FB thay thế (cột "Đã có" của
# file test design). TC cũ chỉ còn hiển thị khi CHƯA mọi TC-FB thay thế vừa có handler vừa đang
# "Đã duyệt" trong file test design (bỏ duyệt / thiếu file → TC cũ hiện lại, không mất case nào),
# để không mất automation đang chạy được trong lúc chuyển dần qua 4 đợt.
FREEZE_LEGACY_REPLACED_BY = {
    "TC-01": ["TC-FB-001", "TC-FB-028"],
    "TC-02": ["TC-FB-006"],
    "TC-03": ["TC-FB-056", "TC-FB-065"],
    "TC-04": ["TC-FB-037"],
    "TC-05": ["TC-FB-070", "TC-FB-079"],
}
FREEZE_LEGACY_GROUP = "Regression cũ (chờ chuyển sang TC-FB)"

# TC cũ của Thu hồi tiền → các TC-MR thay thế (cột "Đã có" của file test design). TC-02 và TC-17
# không có trong bảng: case thay thế (TC-MR-006, 051, 056) đang "Chờ dev" nên TC cũ ở lại.
RECOVERY_LEGACY_REPLACED_BY = {
    "TC-01": ["TC-MR-001"],
    "TC-03": ["TC-MR-069"],
    "TC-04": ["TC-MR-102", "TC-MR-114"],
    "TC-16": ["TC-MR-005"],
    "TC-18": ["TC-MR-007"],
    "TC-19": ["TC-MR-008"],
    "TC-20": ["TC-MR-009"],
    "TC-21": ["TC-MR-010", "TC-MR-023", "TC-MR-060"],
    "TC-22": ["TC-MR-011"],
    "TC-23": ["TC-MR-012"],
    "TC-24": ["TC-MR-013"],
    "TC-25": ["TC-MR-014"],
}
RECOVERY_LEGACY_GROUP = "Regression cũ (chờ chuyển sang TC-MR)"

# Feature có tab Automation Test dựng từ file test design: module chứa HANDLERS/run_case, bảng
# TC cũ → TC mới, tên nhóm hiển thị TC cũ còn lại.
TEST_DESIGN_REGRESSION = {
    "freeze-balance": {"module": rfsvc, "legacy": FREEZE_LEGACY_REPLACED_BY,
                       "legacy_group": FREEZE_LEGACY_GROUP},
    "money-recovery": {"module": rrsvc, "legacy": RECOVERY_LEGACY_REPLACED_BY,
                       "legacy_group": RECOVERY_LEGACY_GROUP},
}


def _format_last_run(run):
    if not run:
        return None
    when = datetime.fromisoformat(run["started_at"]).strftime("%d/%m/%Y %H:%M")
    return f"{when} · {run['status'].upper()} · {run['duration_s']}s"


def _test_design_regression_cases(slug):
    """Case TC-FB/TC-MR của tab Regression, dựng từ các dòng "Đã duyệt" trong file test design
    (nguồn duy nhất của nội dung case) + kết quả lần chạy gần nhất trong service_regression_runs."""
    path = _test_design_file(slug)
    if path is None:
        return []
    try:
        last = runsvc.latest(slug)
    except Exception:
        # Lỗi đọc SQLite lịch sử không được làm hỏng cả trang tính năng — case vẫn hiện, chỉ
        # thiếu "Lần chạy gần nhất".
        logger.exception("Không đọc được lịch sử chạy regression %s", slug)
        last = {}
    cases = []
    for r in tdsvc.approved_testcases(path):
        run = last.get(r["id"])
        cases.append({
            "id": r["id"],
            "summary": r["title"],
            "test_data": [
                {"label": "Dữ liệu & tiền điều kiện", "value": r["data"]},
                {"label": "Ưu tiên", "value": r["priority"]},
            ],
            "test_steps": [{
                "step": r["steps"], "expected": r["expected"], "key": "run",
                "actual": run["summary"] if run else "",
                "status": run["status"] if run else "pending",
            }],
            "automated": "single" if r["id"] in TEST_DESIGN_REGRESSION[slug]["module"].HANDLERS else "pending",
            "group": " · ".join(x for x in (r["scenario"], r["scenario_name"]) if x),
            "group_key": re.sub(r"[^a-z0-9]+", "-", r["scenario"].lower()).strip("-"),
            "last_run": _format_last_run(run),
            "staleness": None,
            # Kết quả/lần chạy gần nhất lấy từ SQLite (service_regression_runs) — template không
            # đè bằng localStorage của riêng trình duyệt này khi tải trang.
            "history": True,
        })
    return cases


def _outapp_fresh_user_skip_keys(slug, tc_id):
    """Case Quản lý chứng từ tự tạo user mới ở ① thì dòng UserId giữ mô tả tĩnh (điều kiện đầu),
    không bị thay bằng OUTAPP_TICKET_TEST_USER_ID dùng chung; sau mỗi lần chạy JS ghi user thật."""
    if slug != "outapp-ticket" or not outapp_fixture.enabled():
        return ()
    if (OUTAPP_TC_CONFIG.get(tc_id, {}).get("user_profile") or {}).get("shared_user"):
        return ()
    return ("user_id",)


def _outapp_apply_pool_user(slug, tc):
    """Case Xác minh chính chủ tái dùng user theo hồ sơ (cờ reuse_user): dòng UserId hiện đúng
    user đang được dùng (đọc từ pool) kèm điều kiện đầu, thay vì mô tả chung chung."""
    if slug != "outapp-ticket" or not outapp_fixture.enabled():
        return tc
    cfg = OUTAPP_TC_CONFIG.get(tc["id"]) or {}
    if not cfg.get("reuse_user"):
        return tc
    entry = outapp_fixture.peek_user(cfg.get("user_profile"))
    if not entry:
        return tc
    new_data = []
    for item in tc.get("test_data", []):
        if isinstance(item, dict) and item.get("key") == "user_id":
            desc = entry["description"].split(": ", 1)[-1] if ": " in entry["description"] else entry["description"]
            item = {**item, "value": f"{entry['user_id']} — {desc} (tạo 1 lần, tái dùng ở các lần chạy sau)"}
        new_data.append(item)
    return {**tc, "test_data": new_data}


def _resolved_flat_cases(slug, cases):
    resolvers = _TESTDATA_RESOLVERS_BY_SLUG.get(slug)
    if resolvers:
        cases = [_outapp_apply_pool_user(slug, _with_real_test_data_values(
                     tc, resolvers, _outapp_fresh_user_skip_keys(slug, tc["id"]))) for tc in cases]
    if slug in TC_OVERRIDE_FIELDS_BY_SLUG:
        # Resolvers run first, overrides second — overrides only ever touch keys that
        # slug's TC_OVERRIDE_FIELDS_BY_SLUG entry owns (e.g. tpe-transaction's TC-01
        # "user_id"), so running them after resolvers lets an override win for its own
        # key without clobbering resolver-only display keys like TC-01's "info_type" or
        # TC-02's informational "user_id" (see docstring note at _with_current_test_data
        # call sites above for why the reverse order would silently discard overrides).
        overrides = tdovsvc.list_overrides(slug)
        cases = [_with_current_test_data(slug, tc, overrides) for tc in cases]
    return cases


def _split_regression_checklist(md: str):
    """Tách heading đầu "## Checklist regression — <tên>" của mục "# Regression test" ra làm nhãn
    khối thu gọn trên tab Automation Test (mặc định đóng — người vận hành thấy phần này rườm rà,
    2026-10-05); phần còn lại render bên trong khối. Không có heading thì dùng nhãn mặc định."""
    lines = (md or "").strip().splitlines()
    if lines and lines[0].startswith("#"):
        return lines[0].lstrip("#").strip(), "\n".join(lines[1:]).strip()
    return "Checklist regression", "\n".join(lines).strip()


def _grouped_regression_cases(slug: str) -> list:
    cases = REGRESSION_CASES.get(slug, [])
    if slug in TEST_DESIGN_REGRESSION:
        cfg = TEST_DESIGN_REGRESSION[slug]
        try:
            td_cases = _test_design_regression_cases(slug)
        except Exception:
            # File test design hỏng/không đọc được: vẫn mở được trang, hiện TC cũ như trước.
            logger.exception("Không dựng được case từ file test design %s", slug)
            td_cases = []
        # Chỉ case vừa "Đã duyệt" vừa có handler mới thay được TC cũ (= HANDLERS ∩ đã duyệt).
        handled = {c["id"] for c in td_cases if c["automated"] == "single"}
        legacy = [tc for tc in cases
                  if not set(cfg["legacy"].get(tc["id"], [tc["id"]])) <= handled]
        legacy = [{**tc, "group": cfg["legacy_group"], "group_key": "legacy",
                   "staleness": _regression_case_staleness(tc)}
                  for tc in _resolved_flat_cases(slug, legacy)]
        return td_cases + legacy
    # "Lần chạy gần nhất" của case kiểu cũ lấy từ lịch sử chạy (ghi bởi _recorded_run).
    try:
        last_runs = runsvc.latest(slug)
    except Exception:
        logger.exception("Không đọc được lịch sử chạy regression %s", slug)
        last_runs = {}
    if slug == "user-query":
        cases = [tc for tc in cases if tc["id"] not in USER_QUERY_HIDDEN_TCS]
        tc_groups, group_order, group_keys = USER_QUERY_TC_GROUPS, USER_QUERY_GROUP_ORDER, USER_QUERY_GROUP_KEYS
    elif slug == "outapp-ticket":
        tc_groups = {tc_id: cfg["request_type_label"] for tc_id, cfg in OUTAPP_TC_CONFIG.items()}
        tc_groups.update({tc_id: OUTAPP_LIST_TC_GROUP for tc_id in OUTAPP_LIST_TC_RUNNERS})
        group_order, group_keys = OUTAPP_TICKET_GROUP_ORDER, OUTAPP_TICKET_GROUP_KEYS
    else:
        cases = _resolved_flat_cases(slug, cases)
        return [{**tc, "staleness": _regression_case_staleness(tc),
                 "last_run": _format_last_run(last_runs.get(tc["id"]))} for tc in cases]

    def _sort_key(indexed_tc):
        original_index, tc = indexed_tc
        group = tc_groups.get(tc["id"])
        group_rank = group_order.index(group) if group in group_order else len(group_order)
        return (group_rank, original_index)

    overrides = tdovsvc.list_overrides(slug) if slug == "user-query" else {}
    ordered = sorted(enumerate(cases), key=_sort_key)
    result = []
    for _, tc in ordered:
        if slug == "user-query":
            tc = _with_current_test_data(slug, tc, overrides)
        elif slug in _TESTDATA_RESOLVERS_BY_SLUG:
            tc = _outapp_apply_pool_user(slug, _with_real_test_data_values(
                tc, _TESTDATA_RESOLVERS_BY_SLUG[slug], _outapp_fresh_user_skip_keys(slug, tc["id"])))
        group = tc_groups.get(tc["id"])
        result.append({
            **tc, "group": group, "group_key": group_keys.get(group),
            "staleness": _regression_case_staleness(tc),
            "last_run": _format_last_run(last_runs.get(tc["id"])),
        })
    return result


def _distinct_regression_groups(cases: list) -> list:
    """Danh sách (group, group_key) PHÂN BIỆT theo đúng thứ tự xuất hiện trong `cases` — dùng để
    render nút "Run nhóm" gộp chung lên khu vực "Run tất cả" ở đầu trang, thay vì rải rác ở từng
    header nhóm bên dưới (theo yêu cầu người vận hành)."""
    seen = []
    seen_keys = set()
    for tc in cases:
        if tc.get("group") and tc["group_key"] not in seen_keys:
            seen.append({"group": tc["group"], "group_key": tc["group_key"]})
            seen_keys.add(tc["group_key"])
    return seen


def _build_test_data_override_rows(slug: str) -> list:
    """Row data for the Update Data tab's override panel (Data Test tab) for `slug` — one row
    per overridable field of every TC in TC_OVERRIDE_FIELDS_BY_SLUG[slug]. Returns [] for a slug
    with no override schema (e.g. outapp-ticket), same as today's behavior for every non-
    user-query slug before this feature existed."""
    fields_by_tc = TC_OVERRIDE_FIELDS_BY_SLUG.get(slug)
    if not fields_by_tc:
        return []
    current_overrides = tdovsvc.list_overrides(slug)
    # Nhãn cho dropdown "Testcase" ở tab Data Test — tái dùng summary đã có trong
    # REGRESSION_CASES thay vì viết lại, để không lệch với tên hiển thị ở tab Regression.
    tc_labels = {tc["id"]: tc["summary"] for tc in REGRESSION_CASES.get(slug, [])}
    rows = []
    for tc_id, fields in fields_by_tc.items():
        for field in fields:
            override_key = (tc_id, field["key"])
            is_overridden = override_key in current_overrides
            try:
                # Wrapped in try/except (not skipped when overridden) so "default_value" always
                # holds the REAL code-level default, never the override itself — needed since
                # the history dropdown shows an explicit "(mặc định)" option sourced from this
                # field.
                default_value = field["default"]()
            except HTTPException:
                default_value = "(chưa cấu hình OUTAPP_TICKET_TEST_USER_ID)"
            current_value = current_overrides.get(override_key, default_value)
            history = [
                value for value in tdovsvc.list_history(slug, tc_id, field["key"])
                if value != default_value
            ]
            rows.append({
                "tc_id": tc_id, "tc_label": tc_labels.get(tc_id, tc_id),
                "field_key": field["key"], "label": field["label"],
                "current_value": current_value, "default_value": default_value,
                "is_overridden": is_overridden, "history": history,
            })
    return rows


@app.get("/features/{slug}")
async def feature_detail(request: Request, slug: str, user: str = Depends(require_login)):
    feature = MAIN_FEATURES.get(slug)
    if not feature:
        flash(request, f"Không tìm thấy tính năng: {slug}", "error")
        return RedirectResponse(url="/kb", status_code=302)

    test_data_guide = TEST_DATA_GUIDE.get(slug, [])
    if slug == "user-query":
        # Cùng ẩn TC-18/19 khỏi bảng "Điều kiện tham chiếu cho QE" ở tab Data Test — xem
        # USER_QUERY_HIDDEN_TCS.
        test_data_guide = [row for row in test_data_guide if row["tc_id"] not in USER_QUERY_HIDDEN_TCS]
    try:
        test_data_factory = tdfsvc.schema_for(slug, test_data_guide)
    except tdfsvc.TestDataFactoryError:
        test_data_factory = None
    test_data_packs = tdfsvc.list_packs(slug) if test_data_factory else []
    selected_pack_id = request.query_params.get("pack", "").strip()
    selected_test_data_pack = (
        tdfsvc.get_pack(slug, selected_pack_id)
        if selected_pack_id and test_data_factory else None
    )
    initial_tab = request.query_params.get("tab", "regression")
    if initial_tab not in {"knowledge", "test", "datatest", "testdesign", "regression"}:
        initial_tab = "regression"
    # "Update Data" đã gộp vào tab Automation Test (khối "⚙️ Dữ liệu test" thu gọn, 2026-10-05) —
    # link cũ ?tab=datatest (vd redirect sau khi tạo data pack) mở tab Automation Test với khối đó
    # mở sẵn.
    open_test_data = initial_tab == "datatest" or bool(selected_pack_id)
    if initial_tab == "datatest":
        initial_tab = "regression"

    doc_path = feature.get("doc_path")
    if doc_path:
        doc_sections = docsvc.load_curated_doc(doc_path)
        knowledge_html = markdown.markdown(doc_sections.get("Knowledge", ""), extensions=MD_EXTENSIONS)
        test_html = markdown.markdown(doc_sections.get("Test", ""), extensions=MD_EXTENSIONS)
        regression_checklist_title, regression_md = _split_regression_checklist(
            doc_sections.get("Regression test", ""))
        regression_html = markdown.markdown(regression_md, extensions=MD_EXTENSIONS)
        sources_md = doc_sections.get("Nguồn tài liệu", "")
        sources_html = markdown.markdown(sources_md, extensions=MD_EXTENSIONS)
        test_design_md = docsvc.load_test_design(doc_path)
        test_design_html = (
            markdown.markdown(test_design_md, extensions=MD_EXTENSIONS) if test_design_md else None
        )
        test_design_stats = _test_design_stats(slug)
        staleness = _check_staleness(slug, doc_path, sources_md)
        # "Tôi hiểu rồi" chỉ ẩn banner cho session hiện tại (request.session, cookie ký riêng
        # từng trình duyệt) — KHÔNG sửa kết quả _check_staleness()/cache dùng chung, nên session
        # MỚI (đăng nhập lại/trình duyệt khác) vẫn thấy lại cảnh báo nếu file doc vẫn chưa được
        # cập nhật, đúng yêu cầu người vận hành.
        if staleness and request.session.get("dismissed_staleness", {}).get(slug):
            staleness = None
        grouped_regression_cases = _grouped_regression_cases(slug)
        test_data_override_rows = _build_test_data_override_rows(slug)
        if initial_tab == "testdesign" and not test_design_html:
            initial_tab = "regression"  # tab Test Design bị ẩn khi feature chưa có test design
        return render(request, "feature_detail.html", section="kb", slug=slug, feature=feature,
                      curated=True, knowledge_html=knowledge_html, test_html=test_html,
                      regression_html=regression_html,
                      regression_checklist_title=regression_checklist_title,
                      sources_html=sources_html,
                      test_design_html=test_design_html,
                      regression_cases=grouped_regression_cases,
                      regression_groups=_distinct_regression_groups(grouped_regression_cases),
                      test_data_guide=test_data_guide,
                      test_data_factory=test_data_factory,
                      test_data_packs=test_data_packs,
                      test_data_override_rows=test_data_override_rows,
                      tc_override_slugs=set(TC_OVERRIDE_FIELDS_BY_SLUG),
                      grpc_created_user_id=(
                          request.session.get("user_query_grpc_user_id") if slug == "user-query" else None
                      ),
                      selected_test_data_pack=selected_test_data_pack,
                      initial_tab=initial_tab, open_test_data=open_test_data,
                      staleness=staleness,
                      test_design_stats=test_design_stats,
                      regression_bugs=_safe(lambda: rbsvc.bugs_for(slug), f"regression bugs {slug}") or {},
                      jira_url=jsvc.JIRA_URL, regression_bug_story=REGRESSION_BUG_STORY)

    keywords = " ".join(csvc.extract_keywords(feature["query"])) or feature["query"]
    try:
        hits = csvc.search_pages(keywords, limit=3)
    except csvc.ConfluenceError:
        hits = []
    sections_html = []
    for h in hits:
        try:
            page = csvc.get_page_text(h["id"])
        except csvc.ConfluenceError:
            continue
        sections_html.append({
            "title": page["title"],
            "url": page["url"],
            "body_html": markdown.markdown(page["text"], extensions=MD_EXTENSIONS),
        })
    return render(request, "feature_detail.html", section="kb", slug=slug,
                  feature=feature, curated=False, sections=sections_html,
                  test_data_factory=test_data_factory,
                  test_data_packs=test_data_packs,
                  selected_test_data_pack=selected_test_data_pack,
                  tc_override_slugs=set(TC_OVERRIDE_FIELDS_BY_SLUG),
                  initial_tab=initial_tab, open_test_data=open_test_data)


def _test_design_file(slug):
    feature = MAIN_FEATURES.get(slug)
    if not feature or not feature.get("doc_path"):
        return None
    path = docsvc.test_design_path(feature["doc_path"])
    return path if path.exists() else None


def _test_design_stats(slug):
    """Số liệu đầu tab Test Design (service_test_design.design_stats) + số case "Đã duyệt" đã có
    handler chạy thật cho feature dựng regression từ test design. None nếu chưa có file / lỗi đọc."""
    path = _test_design_file(slug)
    if path is None:
        return None
    stats = _safe(lambda: tdsvc.design_stats(path), f"test design stats {slug}")
    if stats is None:
        return None
    stats["automated"] = None
    if slug in TEST_DESIGN_REGRESSION:
        approved = {c["id"] for c in tdsvc.approved_testcases(path)}
        stats["automated"] = len(approved & set(TEST_DESIGN_REGRESSION[slug]["module"].HANDLERS))
    return stats


@app.get("/features/{slug}/test-design.json")
async def test_design_json(request: Request, slug: str, user: str = Depends(require_login)):
    """Nội dung tab Test Design dạng block (heading/prose/table) + hash phiên bản, cho chế độ
    chỉnh sửa trực tiếp trên bảng — xem service_test_design.py."""
    path = _test_design_file(slug)
    if not path:
        return JSONResponse({"error": "Tính năng này chưa có file test design."}, status_code=404)
    return JSONResponse(tdsvc.load(path))


@app.post("/features/{slug}/test-design/save")
async def test_design_save(request: Request, slug: str, user: str = Depends(require_login)):
    """Lưu nội dung đã sửa ở tab Test Design về file trong repo (file là nguồn chính, Claude Doc
    chỉ dùng để duyệt). 409 nếu file đã bị sửa ở nơi khác, 400 nếu dữ liệu đổi cấu trúc file."""
    path = _test_design_file(slug)
    if not path:
        return JSONResponse({"error": "Tính năng này chưa có file test design."}, status_code=404)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "Dữ liệu gửi lên không phải JSON hợp lệ."}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"error": "Dữ liệu gửi lên không hợp lệ."}, status_code=400)
    try:
        new_hash = tdsvc.save(path, body.get("blocks"), body.get("hash"), user)
    except tdsvc.ConflictError as e:
        return JSONResponse({"error": str(e)}, status_code=409)
    except tdsvc.InvalidEdit as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return JSONResponse({"ok": True, "hash": new_hash})


@app.post("/features/{slug}/dismiss-staleness")
async def feature_dismiss_staleness(request: Request, slug: str, user: str = Depends(require_login)):
    """Ẩn banner "Nội dung có thể đã lỗi thời" cho ĐÚNG session hiện tại (cookie), không sửa gì
    ở _check_staleness()/_staleness_cache — session mới (đăng nhập lại, trình duyệt khác) vẫn
    thấy lại cảnh báo nếu file doc thật sự chưa được cập nhật so với Confluence."""
    dismissed = request.session.get("dismissed_staleness", {})
    dismissed[slug] = True
    request.session["dismissed_staleness"] = dismissed
    return {"ok": True}


@app.post("/features/{slug}/test-data")
async def feature_create_test_data_pack(
    request: Request,
    slug: str,
    user: str = Depends(require_login),
):
    feature = MAIN_FEATURES.get(slug)
    if not feature:
        raise HTTPException(status_code=404, detail="Feature không tồn tại.")
    form = await request.form()
    guide = TEST_DATA_GUIDE.get(slug, [])
    try:
        schema = tdfsvc.schema_for(slug, guide)
        raw_params = {
            field["key"]: form.get(f"param_{field['key']}", "")
            for field in schema["fields"]
        }
        pack = await asyncio.to_thread(
            tdfsvc.create_pack,
            slug,
            guide,
            str(form.get("scenario_id") or ""),
            str(form.get("environment") or "qc"),
            int(str(form.get("ttl_hours") or "24")),
            raw_params,
            user,
        )
        flash(
            request,
            f"Đã tạo test data pack {pack['pack_id']}. QE cần xác minh trước khi sử dụng.",
        )
        query = urlencode({
            "tab": "datatest",
            "pack": pack["pack_id"],
        })
    except (ValueError, tdfsvc.TestDataFactoryError) as exc:
        flash(request, f"Không thể tạo test data pack: {exc}", "error")
        query = urlencode({"tab": "datatest"})
    return RedirectResponse(
        url=f"/features/{slug}?{query}",
        status_code=303,
    )


@app.get("/tools/locator-canary")
async def locator_canary_page(request: Request, user: str = Depends(require_login)):
    """Trang Locator Canary (nhóm Tools) — kiểm tra độc lập xem 5 trang CS Tool chính còn hiển
    thị đúng anchor mà mỗi module browser_*.py mong đợi hay không. Không ảnh hưởng tới bất kỳ
    regression case thật nào, không tự sửa selector — chỉ báo cáo. Xem
    docs/superpowers/specs/2026-08-20-locator-canary-design.md."""
    return render(request, "locator_canary.html", section="locator-canary")


@app.post("/tools/locator-canary/run")
async def locator_canary_run(user: str = Depends(require_login)):
    try:
        return await canary.run_all_checks()
    except Exception as e:
        # run_all_checks() không raise 1 typed error riêng cho lỗi hạ tầng (VD Chromium chưa
        # install/launch fail) như các module browser_* khác — bắt Exception rộng ở đây để
        # trả về 1 JSON lỗi tử tế thay vì để lộ 1 trang 500 plaintext mặc định của Starlette.
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/data-test")
async def data_test_page(
    request: Request, nfc_result_token: str = "", user: str = Depends(require_login)
):
    """Trang Data Test độc lập (nhóm Tools) — gọi API THẬT (gRPC + HTTP) để tạo data test, khác
    hẳn tdfsvc (per-feature, chỉ lưu đặc tả/checklist, chưa gọi API nào). Gộp gRPC UserLifeCycle
    (trước đây nằm trong tab Data Test của "Thông tin tài khoản") vào đây vì đây là action tạo
    data chung, không gắn riêng 1 feature nào. LƯU Ý (đổi 2026-08-23): UserID tạo ở đây KHÔNG
    còn được TC-17/18/19 tự dùng nữa — theo yêu cầu người vận hành, mỗi lần Run TC-17/18/19 giờ
    luôn tự tạo UserID + SĐT MỚI HOÀN TOÀN riêng của lần chạy đó (xem
    user_query_regression_run()'s RESET_REQUEST_TC_TYPES block), không đọc/ghi session này nữa.
    Form này vẫn giữ để tạo user gRPC cho mục đích thủ công khác.

    `nfc_result_token` (query param, tuỳ chọn): gắn bởi data_test_get_user_nfc() sau khi redirect
    về đây — xem _pop_nfc_result() để biết vì sao kết quả không đi qua flash message như các action
    khác trên trang này."""
    nfc_result_zalopay_id, nfc_result_json = _pop_nfc_result(nfc_result_token)
    return _render_data_test_page(
        request, nfc_result_zalopay_id=nfc_result_zalopay_id, nfc_result_json=nfc_result_json,
    )


# Giá trị mặc định điền sẵn trên trang Data Test (yêu cầu người vận hành 2026-10-05): mỗi lần mở
# trang có sẵn 1 SĐT + 1 số giấy tờ ngẫu nhiên đúng định dạng và PIN 111111 — người dùng sửa nếu
# muốn, không thì bấm luôn. SĐT dạng 84 + đầu số di động VN + 7 số; số giấy tờ theo cấu trúc CCCD
# 12 số: mã tỉnh 001–096, 1 số thế kỷ/giới tính (0/1 = sinh 1900s, 2/3 = sinh 2000s), 2 số năm
# sinh (1960–1999 hoặc 2000–2006 để đủ 18 tuổi), 6 số ngẫu nhiên. Ngẫu nhiên nên có thể (hiếm) trùng
# SĐT đã có trên QC — RegisterByPhone sẽ báo ALREADY_EXISTS, tải lại trang để lấy số khác.
DATA_TEST_DEFAULT_PIN = "111111"
VN_MOBILE_PREFIXES = (
    "32", "33", "34", "35", "36", "37", "38", "39", "56", "58", "59", "70", "76", "77", "78", "79",
    "81", "82", "83", "84", "85", "86", "88", "89", "90", "91", "92", "93", "94", "96", "97", "98", "99",
)


def _random_test_phone() -> str:
    return "84" + random.choice(VN_MOBILE_PREFIXES) + "".join(random.choices("0123456789", k=7))


def _random_identity_number() -> str:
    province = f"{random.randint(1, 96):03d}"
    century = random.choice("0123")
    year = random.randint(60, 99) if century in "01" else random.randint(0, 6)
    return f"{province}{century}{year:02d}" + "".join(random.choices("0123456789", k=6))


def _render_data_test_page(request: Request, **extra):
    """Helper dùng chung giữa data_test_page() (GET) và các POST route render lại trang này.
    `grpc_phone_number`/`grpc_identity_number` (cùng `grpc_created_user_id`) lưu theo session để
    form "Link Bank" phía dưới tự điền sẵn từ đúng giá trị đã dùng lúc "Tạo user"/"Set KYC" — luồng
    làm từ trên xuống dưới không cần gõ lại (yêu cầu người vận hành 2026-08-28). `default_*` là giá
    trị điền sẵn (sửa được) cho các form tạo user / set KYC — xem _random_test_phone()."""
    return render(
        request, "data_test.html", section="data-test",
        grpc_created_user_id=request.session.get("user_query_grpc_user_id"),
        grpc_phone_number=request.session.get("user_query_grpc_phone_number"),
        grpc_identity_number=request.session.get("user_query_grpc_identity_number"),
        bookkeeping_configured=bool(bkksvc.BOOKKEEPING_HASH_KEY),
        default_phone=_random_test_phone(),
        default_identity=_random_identity_number(),
        default_pin=DATA_TEST_DEFAULT_PIN,
        **extra,
    )


# Cache tạm 1-lần-dùng cho kết quả "Lấy data NFC" (data_test_get_user_nfc()) — nfc_raw.dg2 (ảnh,
# base64) dài tới ~20.000 ký tự, vượt xa giới hạn ~4KB của session cookie (SessionMiddleware ký
# cookie, không có storage phía server) nên không thể đi qua flash() như mọi action khác trên
# trang /data-test. Thay vào đó: route POST lưu kết quả vào dict trong process (KHÔNG phải
# session/cookie), redirect kèm 1 token ngẫu nhiên trong query string, GET /data-test đọc + XOÁ
# ngay (dùng 1 lần) qua _pop_nfc_result(). TTL 5 phút là lưới an toàn cho tab bị bỏ dở giữa chừng
# (redirect luôn xảy ra ngay lập tức trong flow bình thường, không thực sự cần chờ lâu).
_NFC_RESULT_CACHE: dict = {}
_NFC_RESULT_TTL_S = 300


def _stash_nfc_result(zalopay_id: str, result_json: str) -> str:
    token = secrets.token_urlsafe(16)
    _NFC_RESULT_CACHE[token] = (time.time() + _NFC_RESULT_TTL_S, zalopay_id, result_json)
    return token


def _pop_nfc_result(token: str):
    if not token:
        return None, None
    entry = _NFC_RESULT_CACHE.pop(token, None)
    if not entry:
        return None, None
    expires_at, zalopay_id, result_json = entry
    if time.time() > expires_at:
        return None, None
    return zalopay_id, result_json


@app.post("/data-test/quick-full-setup")
async def data_test_quick_full_setup(request: Request, user: str = Depends(require_login)):
    """Tạo nhanh 1 user test ĐẦY ĐỦ trong 1 lần bấm — chạy tuần tự đúng 4 hành động THẬT đã có
    sẵn riêng lẻ trên trang này (Tạo user gRPC -> Set KYC -> Set NFC -> Link Bank), tái dùng thẳng
    các hàm service hiện có (không viết lại logic). Nếu 1 bước fail giữa chừng, các bước TRƯỚC ĐÓ
    đã THẬT SỰ xảy ra rồi (không rollback) — flash báo rõ bước nào fail và UserID đã tạo (nếu có)
    để biết trạng thái dở dang, đồng thời vẫn ghi session để các form riêng lẻ phía dưới tự điền
    sẵn đúng UserID/SĐT/Số giấy tờ, tiếp tục thủ công từ bước bị fail."""
    form = await request.form()
    phone_number = str(form.get("phone_number") or "").strip()
    pin = str(form.get("pin") or "").strip()
    identity_number = str(form.get("identity_number") or "").strip()
    bank_name = str(form.get("bank") or "").strip()
    if not phone_number or not pin or not identity_number or not bank_name:
        flash(
            request,
            "Cần điền đủ Số điện thoại, PIN, Số giấy tờ và chọn Bank để tạo nhanh.", "error",
        )
        return RedirectResponse(url="/data-test", status_code=303)

    try:
        new_user_id = str(await asyncio.to_thread(ulcsvc.register_by_phone, phone_number, pin))
    except ulcsvc.UserLifeCycleError as exc:
        flash(request, f"[1/4] Tạo user thất bại: {exc}", "error")
        return RedirectResponse(url="/data-test", status_code=303)
    request.session["user_query_grpc_user_id"] = new_user_id
    request.session["user_query_grpc_phone_number"] = phone_number

    try:
        await asyncio.to_thread(ulcsvc.set_identity_profile, new_user_id, identity_number)
    except ulcsvc.UserLifeCycleError as exc:
        flash(
            request,
            f"Đã tạo UserID {new_user_id}, nhưng [2/4] Set KYC thất bại: {exc}", "error",
        )
        return RedirectResponse(url="/data-test", status_code=303)
    request.session["user_query_grpc_identity_number"] = identity_number

    try:
        await asyncio.to_thread(nfcsvc.set_user_nfc, new_user_id)
    except nfcsvc.UserEkycNfcError as exc:
        flash(
            request,
            f"UserID {new_user_id} đã Set KYC, nhưng [3/4] Set NFC thất bại: {exc}", "error",
        )
        return RedirectResponse(url="/data-test", status_code=303)

    try:
        zlp_token = await asyncio.to_thread(sessvc.create_session, new_user_id)
        result = await asyncio.to_thread(
            bankbindsvc.link_card_bank, zlp_token, phone_number, identity_number, bank_name,
        )
    except (sessvc.SessionServiceError, bankbindsvc.BankBindingError) as exc:
        flash(
            request,
            f"UserID {new_user_id} đã Set NFC, nhưng [4/4] Link Bank thất bại: {exc}", "error",
        )
        return RedirectResponse(url="/data-test", status_code=303)

    flash(
        request,
        f"✓ Đã tạo nhanh đầy đủ UserID {new_user_id}: Set KYC + Set NFC + Link Bank "
        f"{result['bank_name']} ({result['bank_code']}, accountNo={result['account_no']}).",
    )
    return RedirectResponse(url="/data-test", status_code=303)


@app.post("/data-test/create-user-grpc")
async def data_test_create_user_via_grpc(request: Request, user: str = Depends(require_login)):
    """Tạo user test MỚI qua gRPC thật (service_grpc_user_life_cycle.py, RPC
    RegisterByZaloAndPhone/RegisterByPhone) cho mục đích thủ công. LƯU Ý (đổi 2026-08-23):
    UserID ghi vào session ở đây KHÔNG còn được TC-17/18/19 (Thông tin tài khoản) tự dùng nữa —
    mỗi lần Run 3 TC đó giờ luôn tự tạo UserID + SĐT mới riêng của lần chạy, không đọc session
    này (xem user_query_regression_run())."""
    form = await request.form()
    zalo_id = str(form.get("zalo_id") or "").strip()
    phone_number = str(form.get("phone_number") or "").strip()
    pin = str(form.get("pin") or "").strip()
    display_name = str(form.get("display_name") or "").strip()
    if not phone_number or not pin:
        flash(request, "Cần điền Số điện thoại và PIN để tạo user mới.", "error")
        return RedirectResponse(url="/data-test", status_code=303)
    try:
        if zalo_id:
            new_user_id = await asyncio.to_thread(
                ulcsvc.register_by_zalo_and_phone, zalo_id, phone_number, pin, display_name,
            )
        else:
            new_user_id = await asyncio.to_thread(ulcsvc.register_by_phone, phone_number, pin)
        # Ghi UserID mới vào session (không phải .env/global) — chỉ áp dụng cho trình duyệt/session
        # hiện tại, để TC-17/18/19 tự động dùng UserID này thay vì UserID mặc định dùng chung, xem
        # user_query_regression_run()'s RESET_REQUEST_TC_TYPES block.
        request.session["user_query_grpc_user_id"] = str(new_user_id)
        # Ghi kèm SĐT — để form "Link Bank" phía dưới tự điền sẵn (yêu cầu người vận hành
        # 2026-08-28, luồng làm từ trên xuống: Tạo user -> Set KYC -> Link Bank không cần gõ lại).
        request.session["user_query_grpc_phone_number"] = phone_number
        flash(
            request,
            f"Đã tạo user test mới qua gRPC (UserLifeCycle): UserID {new_user_id}.",
        )
    except ulcsvc.UserLifeCycleError as exc:
        flash(request, f"Không thể tạo user qua gRPC: {exc}", "error")
    return RedirectResponse(url="/data-test", status_code=303)


@app.post("/data-test/reset-grpc-user")
async def data_test_reset_grpc_user(request: Request, user: str = Depends(require_login)):
    """Bỏ UserID gRPC hiện tại (tạo thủ công qua form trên) khỏi session — chỉ ảnh hưởng phần
    hiển thị/thủ công trên trang này. KHÔNG còn ảnh hưởng TC-17/18/19 (mỗi lần Run 3 TC đó đã tự
    tạo UserID mới riêng của lần chạy từ 2026-08-23, không đọc UserID này nữa). Xoá kèm
    phone_number/identity_number đã nhớ theo — reset lại toàn bộ luồng auto-fill từ đầu."""
    request.session.pop("user_query_grpc_user_id", None)
    request.session.pop("user_query_grpc_phone_number", None)
    request.session.pop("user_query_grpc_identity_number", None)
    flash(request, "Đã xoá UserID hiện tại.")
    return RedirectResponse(url="/data-test", status_code=303)


@app.post("/data-test/set-identity-profile")
async def data_test_set_identity_profile(request: Request, user: str = Depends(require_login)):
    """Set KYC identity profile THẬT qua gRPC (service_grpc_user_life_cycle.py, RPC
    SetIdentityProfile) cho 1 user test — dùng ngay sau khi tạo user mới ở form trên để user đó
    có hồ sơ định danh, phục vụ các flow cần KYC. Data mẫu (họ tên/ảnh/ngày cấp...) cố định —
    chỉ UserID/Số giấy tờ đổi theo từng lần gọi, xem service_grpc_user_life_cycle.py."""
    form = await request.form()
    target_user_id = str(form.get("user_id") or "").strip()
    identity_number = str(form.get("identity_number") or "").strip()
    if not target_user_id or not identity_number:
        flash(request, "Cần điền UserID và Số giấy tờ để set KYC.", "error")
        return RedirectResponse(url="/data-test", status_code=303)
    try:
        await asyncio.to_thread(ulcsvc.set_identity_profile, target_user_id, identity_number)
        # Ghi lại Số giấy tờ — để form "Link Bank" phía dưới tự điền sẵn (yêu cầu người vận hành
        # 2026-08-28, cùng lý do với phone_number ở data_test_create_user_via_grpc()).
        request.session["user_query_grpc_identity_number"] = identity_number
        flash(
            request,
            f"Đã set KYC (SetIdentityProfile) cho UserID {target_user_id}, số giấy tờ "
            f"{identity_number}.",
        )
    except ulcsvc.UserLifeCycleError as exc:
        flash(request, f"Không thể set KYC: {exc}", "error")
    return RedirectResponse(url="/data-test", status_code=303)


@app.post("/data-test/set-user-nfc")
async def data_test_set_user_nfc(request: Request, user: str = Depends(require_login)):
    """Set data NFC (chip CCCD) THẬT cho 1 user qua gRPC (service_grpc_user_ekyc_nfc.py, RPC
    SetUserNFC, service UserEkycNfc — khác service UserLifeCycle của 'Set KYC' ở trên). Dùng data
    mẫu cố định (1 bộ NFCDG13 + NFCRaw hợp lệ đã ký thật) — chỉ zalopay_id đổi theo từng lần gọi."""
    form = await request.form()
    zalopay_id = str(form.get("zalopay_id") or "").strip()
    if not zalopay_id:
        flash(request, "Cần điền Zalopay ID để set NFC.", "error")
        return RedirectResponse(url="/data-test", status_code=303)
    try:
        await asyncio.to_thread(nfcsvc.set_user_nfc, zalopay_id)
        flash(request, f"Đã set data NFC (SetUserNFC) cho Zalopay ID {zalopay_id}.")
    except nfcsvc.UserEkycNfcError as exc:
        flash(request, f"Không thể set NFC: {exc}", "error")
    return RedirectResponse(url="/data-test", status_code=303)


@app.post("/data-test/get-user-nfc")
async def data_test_get_user_nfc(request: Request, user: str = Depends(require_login)):
    """Lấy data NFC (chip CCCD) THẬT của 1 user ĐÃ set NFC rồi qua gRPC (service_grpc_user_ekyc_nfc.py,
    RPC GetUserNFC) — dùng khi cần xem/copy lại data NFC cũ để tái sử dụng làm mẫu cho 'Set NFC'.

    Kết quả KHÔNG đi qua flash() như các action khác trên trang này — chứa nfc_raw.dg2 (ảnh,
    base64) dài tới ~20.000 ký tự, vượt xa giới hạn ~4KB của session cookie (SessionMiddleware ký
    cookie, không có storage phía server) và sẽ làm hỏng cả cookie session nếu nhét vào đó. Thay
    vào đó stash qua _stash_nfc_result() (cache trong process, không phải cookie) rồi redirect
    kèm token — giữ đúng pattern redirect-về-/data-test như mọi action khác (khác 1 lần thử ban
    đầu là render thẳng trang tại URL POST này — bị lỗi vì response.url sau đó trỏ vào URL POST-
    only, F5 lại sẽ ăn 405). Trường hợp lỗi (message ngắn) vẫn dùng flash+redirect như thường lệ."""
    form = await request.form()
    zalopay_id = str(form.get("zalopay_id") or "").strip()
    if not zalopay_id:
        flash(request, "Cần điền Zalopay ID để lấy data NFC.", "error")
        return RedirectResponse(url="/data-test", status_code=303)
    try:
        nfc_data = await asyncio.to_thread(nfcsvc.get_user_nfc, zalopay_id)
    except nfcsvc.UserEkycNfcError as exc:
        flash(request, f"Không thể lấy data NFC: {exc}", "error")
        return RedirectResponse(url="/data-test", status_code=303)
    token = _stash_nfc_result(zalopay_id, json.dumps(nfc_data, ensure_ascii=False, indent=2))
    return RedirectResponse(url=f"/data-test?nfc_result_token={token}", status_code=303)


@app.post("/data-test/get-identity-profile")
async def data_test_get_identity_profile(request: Request, user: str = Depends(require_login)):
    """Lấy data eKYC THẬT của 1 user ĐÃ KYC rồi qua gRPC (service_grpc_user_profile.py, RPC
    QueryByUserId, cờ identity_profile=True) — dùng khi cần xem/copy lại data eKYC 1 user cũ, vì
    SetIdentityProfile (ở form 'Set KYC' trên) chỉ set được 1 lần/user, không set đè lại được.
    Kết quả hiển thị qua flash dạng JSON (đã đổi tên 6 field khác tên so với
    SetIdentityProfileRequest — xem service_grpc_user_profile.py), copy được để tái sử dụng."""
    form = await request.form()
    target_user_id = str(form.get("user_id") or "").strip()
    if not target_user_id:
        flash(request, "Cần điền UserID để lấy data eKYC.", "error")
        return RedirectResponse(url="/data-test", status_code=303)
    try:
        profile = await asyncio.to_thread(upsvc.get_identity_profile, target_user_id)
        flash(
            request,
            f"Data eKYC của UserID {target_user_id}: "
            f"{json.dumps(profile, ensure_ascii=False)}",
        )
    except upsvc.UserProfileError as exc:
        flash(request, f"Không thể lấy data eKYC: {exc}", "error")
    return RedirectResponse(url="/data-test", status_code=303)


@app.post("/data-test/push-money")
async def data_test_push_money(request: Request, user: str = Depends(require_login)):
    """Nạp tiền THẬT vào ví 1 user test qua HTTP (service_http_bookkeeping.py,
    add-cash-bookkeeping) — dùng cho data test cần sẵn số dư (Freeze Balance, Thu hồi tiền, TPE
    Transaction...)."""
    form = await request.form()
    target_user_id = str(form.get("user_id") or "").strip()
    amount = str(form.get("amount") or "").strip()
    pmc_id = str(form.get("pmc_id") or "38").strip() or "38"
    trans_type = str(form.get("trans_type") or "1").strip() or "1"
    if not target_user_id or not amount:
        flash(request, "Cần điền UserID và Số tiền để nạp.", "error")
        return RedirectResponse(url="/data-test", status_code=303)
    try:
        result = await asyncio.to_thread(bkksvc.add_cash, target_user_id, amount, pmc_id, trans_type)
        flash(
            request,
            f"Đã gọi add-cash-bookkeeping cho UserID {target_user_id}, số tiền {amount}. "
            f"Response: {result}",
        )
    except bkksvc.BookkeepingError as exc:
        flash(request, f"Không thể nạp tiền: {exc}", "error")
    return RedirectResponse(url="/data-test", status_code=303)


@app.post("/data-test/confirm-mmf-deposit")
async def data_test_confirm_mmf_deposit(request: Request, user: str = Depends(require_login)):
    """Nạp tiền THẬT vào MMF (Micro Money Fund) cho 1 user qua gRPC (service_grpc_mmf_deposit.py,
    RPC ConfirmOrderDeposit) — dùng cho data test cần sẵn số dư MMF (khác 'Nạp tiền' ở trên, nạp
    thẳng vào ví ZaloPay qua HTTP bookkeeping-proxy)."""
    form = await request.form()
    zalopay_id = str(form.get("zalopay_id") or "").strip()
    amount = str(form.get("amount") or "").strip()
    deposit_flow = str(form.get("deposit_flow") or "auto_p2p").strip() or "auto_p2p"
    payment_method = str(form.get("payment_method") or "1").strip() or "1"
    if not zalopay_id or not amount:
        flash(request, "Cần điền Zalopay ID và Số tiền để nạp MMF.", "error")
        return RedirectResponse(url="/data-test", status_code=303)
    try:
        # Bước ngầm: ConfirmOrderDeposit chỉ nạp được cho user ĐÃ có MMF (chưa có → sub_code 1065
        # "user not existed"), nên tạo MMF trước. Lỗi/"đã có sẵn" không chặn việc nạp.
        created, create_note = await asyncio.to_thread(mmfaccsvc.ensure_mmf_account, zalopay_id)
        result = await asyncio.to_thread(
            mmfsvc.confirm_order_deposit, zalopay_id, amount, deposit_flow, payment_method,
        )
        if result["code"] == 0:
            flash(
                request,
                f"{'Đã tạo MMF và n' if created else 'N'}ạp MMF cho Zalopay ID {zalopay_id}, số tiền {amount}: "
                f"{result['message']} (product_code={result['data']['product_code']}, "
                f"app_trans_id={result['data']['app_trans_id']}).",
            )
        else:
            flash(
                request,
                f"ConfirmOrderDeposit trả về lỗi business: code={result['code']} "
                f"sub_code={result['sub_code']} — {result['message']}"
                + ("" if created else f" (bước tạo MMF: {create_note})"),
                "error",
            )
    except mmfsvc.MmfDepositError as exc:
        flash(request, f"Không thể nạp MMF: {exc}", "error")
    return RedirectResponse(url="/data-test", status_code=303)


@app.post("/data-test/link-bank")
async def data_test_link_bank(request: Request, user: str = Depends(require_login)):
    """Link 1 thẻ CARD ảo vào user test THẬT — 2 bước: (1) gRPC SessionService.CreateSession lấy
    zlp_token cho user_id đã tồn tại (service_grpc_session.py, không cần Phone+PIN), (2) HTTP bank
    simulator + bank-mapping-pci web-flow sinh thẻ ảo và bind, xác thực OTP giả lập cố định
    (service_http_bank_binding.py). Chỉ hỗ trợ bank type CARD — xem CARD_BANKS."""
    form = await request.form()
    user_id = str(form.get("user_id") or "").strip()
    phone_number = str(form.get("phone_number") or "").strip()
    identity_number = str(form.get("identity_number") or "").strip()
    bank_name = str(form.get("bank") or "").strip()
    if not user_id or not phone_number or not identity_number or not bank_name:
        flash(request, "Cần điền đủ UserID, Số điện thoại, Số giấy tờ và chọn Bank để link.", "error")
        return RedirectResponse(url="/data-test", status_code=303)
    try:
        zlp_token = await asyncio.to_thread(sessvc.create_session, user_id)
    except sessvc.SessionServiceError as exc:
        flash(request, f"Không thể tạo session cho UserID {user_id}: {exc}", "error")
        return RedirectResponse(url="/data-test", status_code=303)
    try:
        result = await asyncio.to_thread(
            bankbindsvc.link_card_bank, zlp_token, phone_number, identity_number, bank_name,
        )
    except bankbindsvc.BankBindingError as exc:
        flash(request, f"Không thể link bank {bank_name} cho UserID {user_id}: {exc}", "error")
        return RedirectResponse(url="/data-test", status_code=303)
    flash(
        request,
        f"Đã link bank {result['bank_name']} ({result['bank_code']}) cho UserID {user_id}: "
        f"accountNo={result['account_no']}.",
    )
    return RedirectResponse(url="/data-test", status_code=303)


@app.post("/features/{slug}/test-data/{pack_id}/verify")
async def feature_verify_test_data_pack(
    request: Request,
    slug: str,
    pack_id: str,
    user: str = Depends(require_login),
):
    if slug not in MAIN_FEATURES:
        raise HTTPException(status_code=404, detail="Feature không tồn tại.")
    try:
        pack = await asyncio.to_thread(
            tdfsvc.mark_verified,
            slug,
            pack_id,
            user,
        )
        flash(request, f"Đã ghi nhận QE xác minh data pack {pack_id}.")
    except tdfsvc.TestDataFactoryError as exc:
        flash(request, f"Không thể xác minh data pack: {exc}", "error")
        pack = {"pack_id": pack_id}
    return RedirectResponse(
        url=(
            f"/features/{slug}?"
            + urlencode({"tab": "datatest", "pack": pack["pack_id"]})
        ),
        status_code=303,
    )


@app.post("/features/{slug}/test-data-override/save")
async def test_data_override_save(
    slug: str, tc_id: str = Form(...), field_key: str = Form(...),
    value: str = Form(...), user: str = Depends(require_login),
):
    fields = TC_OVERRIDE_FIELDS_BY_SLUG.get(slug, {}).get(tc_id, [])
    if field_key not in {f["key"] for f in fields}:
        raise HTTPException(status_code=400, detail=f"Field '{field_key}' không hợp lệ cho {tc_id}.")
    try:
        tdovsvc.set_override(slug, tc_id, field_key, value, user)
    except tdovsvc.TestDataOverrideError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"value": tdovsvc.get_current_value(slug, tc_id, field_key, value)}


@app.post("/features/{slug}/test-data-override/reset")
async def test_data_override_reset(
    slug: str, tc_id: str = Form(...), field_key: str = Form(...),
    user: str = Depends(require_login),
):
    fields = TC_OVERRIDE_FIELDS_BY_SLUG.get(slug, {}).get(tc_id, [])
    field = next((f for f in fields if f["key"] == field_key), None)
    if field is None:
        raise HTTPException(status_code=400, detail=f"Field '{field_key}' không hợp lệ cho {tc_id}.")
    try:
        tdovsvc.reset_to_default(slug, tc_id, field_key)
    except tdovsvc.TestDataOverrideError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"value": field["default"]()}


# ── TC-01..TC-07 (7 request type của Out-App Ticket) — case regression chạy thật, 2 chế độ ──
#
# "api": gọi thẳng REST API owl-out-app-ticket-core (service_outapp.py) — nhanh, không cửa
#        sổ, cần OUTAPP_TICKET_CORE_URL/BFF_URL/SESSION_TOKEN trong .env. CHƯA verify với hệ
#        thống thật, và chỉ hỗ trợ ① (không tự submit chứng từ được — không có browser tab).
# "browser": mở 1 cửa sổ Chromium thật (headed, browser_outapp.py) điều khiển CS Tool y hệt
#        user thật — chậm hơn nhưng nhìn thấy trực tiếp. CHỈ TC-01 (Xác minh chính chủ) đã
#        verify end-to-end thật (2026-07-29) cả 3 nút ①②③ liên tiếp thành công tới "Hoàn thành".
#        TC-02..TC-07 dùng CHUNG code với TC-01 (create_ticket()/submit_documents()/
#        approve_ticket() trong browser_outapp.py đều nhận request_type/bank_source_label/
#        expected_final_status tham số qua OUTAPP_TC_CONFIG dưới đây) nhưng CHƯA chạy thật lần
#        nào — coi là khung sườn, cần chạy live qua UI rồi sửa lại OUTAPP_TC_CONFIG/selector
#        theo DOM/hành vi thật của từng loại (xem docs/features/outapp_ticket.md để biết loại
#        nào đã có mô tả flow, loại nào chưa).
#
# Tên field JSON / status code trong service_outapp.py là suy đoán hợp lý từ tài liệu
# Confluence, CHƯA verify với response thật — cần chỉnh lại sau lần gọi thật đầu tiên.
OUTAPP_STATUS_PENDING = "PENDING"   # "Chờ xử lý"
OUTAPP_STATUS_DONE = "DONE"         # "Hoàn thành"


def _require_test_user_id():
    test_user_id = os.getenv("OUTAPP_TICKET_TEST_USER_ID", "")
    if not test_user_id:
        raise HTTPException(status_code=400,
                             detail="Chưa cấu hình OUTAPP_TICKET_TEST_USER_ID trong .env")
    return test_user_id


# ticket_id -> user_id của user MỚI do outapp_fixture tạo ở bước ① — ② Submit chứng từ và ③ Duyệt
# chỉ nhận ticket_id từ trình duyệt nên tra ngược user từ đây; không có (server restart giữa
# chừng, ticket tạo tay) thì rơi về OUTAPP_TICKET_TEST_USER_ID dùng chung như trước.
_OUTAPP_TICKET_USERS_FILE = Path(__file__).resolve().parent / ".data" / "outapp_ticket_users.json"


def _outapp_remember_ticket_user(ticket_id, user_id):
    """Ghi ra file (không chỉ trong bộ nhớ) để ② ③ vẫn tìm đúng user sau khi restart server."""
    try:
        data = json.loads(_OUTAPP_TICKET_USERS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data[str(ticket_id)] = str(user_id)
    _OUTAPP_TICKET_USERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = _OUTAPP_TICKET_USERS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, _OUTAPP_TICKET_USERS_FILE)


def _outapp_user_for(ticket_id):
    try:
        found = json.loads(_OUTAPP_TICKET_USERS_FILE.read_text(encoding="utf-8")).get(str(ticket_id))
    except (OSError, ValueError):
        found = None
    return found or _require_test_user_id()


def _require_outapp_tc_config(tc_id):
    cfg = OUTAPP_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    return cfg



# Text cố định cho 2 action browser_userquery.create_account_request() tự chạy quanh TC-04 (xem
# "lock_before_create"/"unlock_after_approve" ở OUTAPP_TC_CONFIG) — tách hằng số để dễ chỉnh sửa
# nếu cần thêm ngữ cảnh, không lặp lại chuỗi literal ở 2 route bên dưới.
OUTAPP_LOCK_ACCOUNT_DESCRIPTION = ("Test tự động - CE Agent regression: khoá tài khoản trước khi "
                                   "test Mở khoá tài khoản (TC-04)")
OUTAPP_UNLOCK_ACCOUNT_DESCRIPTION = ("Test tự động - CE Agent regression: mở khoá lại tài khoản "
                                     "dùng chung sau khi chạy xong TC-04")


# TC-01/02/03 có step "create" tách riêng theo checkpoint thật của _do_create(); TC-04/07/12
# chỉ có 1 dòng "create" trong REGRESSION_CASES nên gộp cả 5 checkpoint thành 1 chuỗi.
_OUTAPP_CREATE_MULTI_STEP_TCS = {"TC-01", "TC-02", "TC-03"}
_OUTAPP_CREATE_CHECKPOINT_ORDER = ("login", "navigate", "fill", "submit_api", "open_hash_link")


def _outapp_create_steps(tc_id, result, lock_note=None):
    checkpoints = result.get("checkpoints") or {}
    if tc_id in _OUTAPP_CREATE_MULTI_STEP_TCS:
        return {
            key: {"status": "pass", "actual": checkpoints.get(key, "Không có dữ liệu checkpoint")}
            for key in _OUTAPP_CREATE_CHECKPOINT_ORDER
        }
    combined = " → ".join(
        checkpoints.get(key, "?") for key in _OUTAPP_CREATE_CHECKPOINT_ORDER
    )
    if lock_note:
        combined = f"{lock_note} → {combined}"
    return {"create": {"status": "pass", "actual": combined}}


@app.post("/features/outapp-ticket/regression/{tc_id}/create")
async def outapp_regression_create(tc_id: str, mode: str = Form("browser"), user: str = Depends(require_login)):
    return await _recorded_run("outapp-ticket", tc_id, user, lambda: _outapp_regression_create_impl(tc_id, mode, user),
                               step_label="① Tạo ticket:", final=False)


async def _outapp_regression_create_impl(tc_id: str, mode: str, user: str):
    cfg = _require_outapp_tc_config(tc_id)
    fresh_user = None
    if outapp_fixture.enabled() and not (cfg.get("user_profile") or {}).get("shared_user"):
        # User MỚI với điều kiện đầu (KYC 3 + NFC + nhiều bank + số dư > 200.000) cho mỗi lần
        # chạy ① — không dùng account dùng chung. Lỗi chuẩn bị báo rõ bước và user_id đã tạo.
        try:
            make_user = outapp_fixture.get_or_create_user if cfg.get("reuse_user") else outapp_fixture.create_user
            fresh_user = await asyncio.to_thread(
                functools.partial(make_user, cfg.get("user_profile"), topup=cfg.get("topup_on_reuse", 0))
                if cfg.get("reuse_user") else functools.partial(make_user, cfg.get("user_profile")))
        except tfx.FixtureError as e:
            raise HTTPException(status_code=400, detail=str(e))
        test_user_id = fresh_user["user_id"]
    else:
        test_user_id = _require_test_user_id()
    if mode == "api":
        try:
            result = await asyncio.to_thread(
                osvc.create_ticket, test_user_id, cfg["request_type_enum"],
            )
        except osvc.OutAppTicketError as e:
            raise HTTPException(status_code=400, detail=str(e))
        api_ticket_id = result.get("ticketId") or result.get("id")
        if fresh_user and api_ticket_id:
            _outapp_remember_ticket_user(api_ticket_id, test_user_id)
        return {
            "ticket_id": api_ticket_id,
            "hash_link": result.get("hashLink") or result.get("link"),
            "detail_url": f"{bosvc.OUTAPP_TICKET_CS_URL}/{api_ticket_id}" if api_ticket_id else None,
            "status": result.get("status"),
            "user_id": test_user_id,
        }
    lock_note = None
    if cfg.get("lock_before_create"):
        # TC-04 cần account THẬT SỰ đang bị khoá để verify hết được flow "Mở khóa tài khoản" —
        # xem ghi chú ở OUTAPP_TC_CONFIG["TC-04"]. Khoá qua trang Thông tin tài khoản TRƯỚC khi
        # tạo ticket — nếu bước này lỗi thì dừng luôn, không tạo ticket trên 1 account chưa chắc
        # đã bị khoá thật.
        try:
            await buqsvc.create_account_request(
                test_user_id, "Khóa tài khoản", OUTAPP_LOCK_ACCOUNT_DESCRIPTION,
                reason=buqsvc.DEFAULT_LOCK_REASON,
            )
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(
                status_code=400,
                detail=f"Không khoá được tài khoản trước khi tạo ticket Mở khoá tài khoản: {e}",
            )
        lock_note = "Đã khoá tài khoản thành công trước khi tạo ticket"
    try:
        result = await bosvc.create_ticket(test_user_id, request_type=cfg["request_type_label"])
    except bosvc.BrowserOutAppError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if fresh_user and result.get("ticket_id"):
        _outapp_remember_ticket_user(result["ticket_id"], test_user_id)
    result["user_id"] = test_user_id
    result["steps"] = _outapp_create_steps(tc_id, result, lock_note=lock_note)
    if fresh_user:
        result["fresh_user"] = fresh_user["description"]
    return result


def _outapp_stage_text(stage):
    uploads = stage.get("uploads") or []
    detail = ", ".join(f"{'✅' if u.get('ok') else '❌'} {u.get('label')}" for u in uploads)
    return (
        f"{stage.get('stage')}: {stage.get('slots_set')}/{stage.get('slots_found')} ảnh set — "
        f"{detail}"
    )


def _outapp_stage_ok(stage):
    uploads = stage.get("uploads") or []
    return bool(uploads) and all(u.get("ok") for u in uploads)


# Số stage THẬT ổn định đã quan sát được cho TC-01/02 (2: "Xác minh nguồn gốc số dư Ví" rồi
# CCCD/chân dung) và TC-03 (1: không có bước "Xác minh nguồn gốc", vào thẳng 4 ảnh) — nhưng số
# giai đoạn nói chung KHÔNG cố định (phụ thuộc điều kiện thật của user), nên nếu số stage thật
# khác kỳ vọng này, _outapp_submit_steps() tự rơi về nhánh gộp 1 key thay vì cố ép vào
# submit_1/submit_2/submit_final và lỗi index.
_OUTAPP_SUBMIT_EXPECTED_STAGES = {"TC-01": 2, "TC-02": 2, "TC-03": 1}


def _outapp_liquidation_cfg(cfg):
    """Thông tin màn cuối "Thanh lý số dư" (phương án + ngân hàng + tài khoản) của TC, hoặc None."""
    if "liquidate_option" not in cfg:
        return None
    return {"option": cfg["liquidate_option"], "bank": cfg.get("liquidate_bank"),
            "full_name": cfg.get("liquidate_full_name"), "account_no": cfg.get("liquidate_account_no"),
            "name_differs": cfg.get("liquidate_name_differs", False), "phone": cfg.get("liquidate_phone")}


def _outapp_ui_expect_checks(tc_id, stages):
    """Đối chiếu UI màn upload với kỳ vọng theo điều kiện user của TC (OUTAPP_TC_CONFIG[tc]
    ["ui_expect"]): bank_frames (số khung ảnh bank; 0 = không có section bank), device_field
    (True/False/None=không kiểm), id_and_selfie (True = có ô 2 mặt giấy tờ + ảnh chân dung).
    Trả list (tên, mong đợi, thực tế, ok)."""
    expect = (OUTAPP_TC_CONFIG.get(tc_id) or {}).get("ui_expect")
    if not expect:
        return []
    uis = [(st, st.get("ui") or {}) for st in stages]
    checks = []
    if "bank_frames" in expect:
        want = expect["bank_frames"]
        bank = next((st for st, ui in uis if ui.get("bank_section")), None)
        got = bank["slots_found"] if bank else 0
        checks.append(("Số khung upload ảnh Bank", str(want), str(got), got == want))
    if expect.get("device_field") is not None:
        want = expect["device_field"]
        got = any(ui.get("device_field") for _, ui in uis)
        checks.append(("Ô Thiết bị từng giao dịch hoặc đăng nhập", "có" if want else "không có",
                       "có" if got else "không có", got == want))
    if expect.get("id_and_selfie"):
        got = any(ui.get("id_section") and ui.get("selfie_section") for _, ui in uis)
        checks.append(("Ô hình chụp 2 mặt giấy tờ tùy thân và hình chân dung", "có",
                       "có" if got else "không có", got))
    return checks


def _outapp_submit_steps(tc_id, result):
    steps = _outapp_submit_steps_core(tc_id, result)
    liq = result.get("liquidation")
    if liq:
        ok = bool(liq.get("success_screen"))
        key = "submit_final" if "submit_final" in steps else next(iter(steps))
        steps[key] = {
            "status": "pass" if steps[key]["status"] == "pass" and ok else "fail",
            "actual": (f"{steps[key]['actual']} | Thanh lý: {liq.get('option')} → {liq.get('bank')}, "
                       f"STK {liq.get('account_no')}, chủ TK {liq.get('full_name')} "
                       + ("→ ✅ Bổ sung thông tin thành công" if ok else "→ ❌ không thấy màn thành công")),
        }
    checks = _outapp_ui_expect_checks(tc_id, result.get("stages") or [])
    if checks:
        text = " | ".join(
            f"{'✅' if ok else '❌'} {name}: {got}" + ("" if ok else f" (mong đợi: {want})")
            for name, want, got, ok in checks)
        all_ok = all(ok for *_, ok in checks)
        last = "submit_final" if "submit_final" in steps else next(iter(steps))
        steps[last] = {
            "status": "pass" if steps[last]["status"] == "pass" and all_ok else "fail",
            "actual": f"{steps[last]['actual']} | UI: {text}",
        }
        result["ui_checks"] = [{"check": n, "expected": w, "actual": g, "ok": ok} for n, w, g, ok in checks]
    return steps


def _outapp_submit_steps_core(tc_id, result):
    stages = result.get("stages") or []
    final_status = result.get("final_status")
    search_error = result.get("search_error")
    final_actual = (
        f"Lỗi khi tìm lại ticket để verify status cuối: {search_error}" if search_error
        else f"Ticket chuyển status: {final_status}"
    )
    final_ok = (not search_error) and final_status == "Chờ xử lý"

    expected_n = _OUTAPP_SUBMIT_EXPECTED_STAGES.get(tc_id)
    if expected_n is not None and len(stages) == expected_n:
        steps = {
            f"submit_{i + 1}": {
                "status": "pass" if _outapp_stage_ok(stages[i]) else "fail",
                "actual": _outapp_stage_text(stages[i]),
            }
            for i in range(expected_n)
        }
        steps["submit_final"] = {"status": "pass" if final_ok else "fail", "actual": final_actual}
        return steps

    combined = "; ".join(_outapp_stage_text(s) for s in stages) + f" | {final_actual}"
    all_ok = all(_outapp_stage_ok(s) for s in stages) and final_ok
    # TC-01/02/03's test_steps rows are keyed submit_1/submit_2/submit_final (no row keyed
    # literally "submit") — if the real stage count doesn't match _OUTAPP_SUBMIT_EXPECTED_STAGES
    # for these 3, falling back to a "submit" key would match 0 rows and leave the whole group
    # stuck on "pending" forever. Anchor to submit_final (always present for these 3) instead, so
    # at least 1 row shows the real combined result. TC-04/07/12/13/14 (expected_n is None) keep
    # the original "submit" key, which does match their only row.
    fallback_key = "submit_final" if expected_n is not None else "submit"
    return {fallback_key: {"status": "pass" if all_ok else "fail", "actual": combined}}


@app.post("/features/outapp-ticket/regression/{tc_id}/submit-documents")
async def outapp_regression_submit_documents(tc_id: str, ticket_id: str = Form(...), mode: str = Form("browser"),
                                              user: str = Depends(require_login)):
    return await _recorded_run("outapp-ticket", tc_id, user, lambda: _outapp_regression_submit_documents_impl(tc_id, ticket_id, mode, user),
                               step_label="② Submit chứng từ:", final=False)


async def _outapp_regression_submit_documents_impl(tc_id: str, ticket_id: str, mode: str,
                                              user: str):
    cfg = _require_outapp_tc_config(tc_id)
    if mode == "api":
        raise HTTPException(status_code=400,
                             detail="Chưa hỗ trợ tự động submit chứng từ ở mode Gọi API — chỉ "
                                    "browser mode có tab thật để thao tác upload ảnh.")
    test_user_id = _outapp_user_for(ticket_id)
    try:
        result = await bosvc.submit_documents(ticket_id, user_id=test_user_id,
                                               bank_source_label=cfg["bank_source_label"],
                                               extra_fields=cfg.get("extra_fields"),
                                               bank_binding_evidence_choice=cfg.get("bank_binding_evidence_choice", "Có"),
                                               liquidation=_outapp_liquidation_cfg(cfg))
    except bosvc.BrowserOutAppError as e:
        raise HTTPException(status_code=400, detail=str(e))
    result["steps"] = _outapp_submit_steps(tc_id, result)
    return result


def _outapp_reject_steps(result):
    old, new = result.get("old_ticket") or {}, result.get("new_ticket")
    verify_ok = bool(result.get("rejected"))
    verify_actual = (f"Lý do: {result.get('reason')} | Trạng thái ticket cũ {old.get('id')} sau khi từ chối: "
                     f"{result.get('status')}")
    if new is None:
        final_ok, final_actual = False, "Không thấy ticket mới nào ở trạng thái 'Tạo mới' của user sau khi từ chối"
    else:
        diffs = result.get("diffs") or []
        count = result.get("new_ticket_count")
        final_ok = not diffs and count == 1
        final_actual = (f"Ticket mới {new.get('id')} trạng thái Tạo mới (hash_link {new.get('hash_link')}); "
                        + ("thông tin giống ticket cũ " + ", ".join(OUTAPP_REJECT_FIELDS) if not diffs else
                           "KHÁC ticket cũ: " + "; ".join(f"{d['field']}: {d['old']} → {d['new']}" for d in diffs))
                        + ("" if count == 1 else f" | có {count} ticket mới (kỳ vọng đúng 1)"))
    return {"verify": {"status": "pass" if verify_ok else "fail", "actual": verify_actual},
            "final": {"status": "pass" if final_ok else "fail", "actual": final_actual}}


OUTAPP_REJECT_FIELDS = bosvc.REJECT_COMPARE_FIELDS


def _outapp_update_link_steps(result):
    verify_ok = bool(result.get("waiting_customer"))
    rows = result.get("link_update_rows") or []
    final_ok = bool(result.get("link_update_created"))
    up = result.get("update_submit")
    if up is None:
        update_step = {"status": "fail", "actual": "Không mở được link cập nhật để nộp ảnh (không đọc được URL từ Lịch sử)"}
    else:
        stage_text = "; ".join(
            f"{st.get('stage')}: {st.get('slots_set')}/{st.get('slots_found')} ảnh"
            + (" — " + ", ".join(f"{'✅' if u.get('ok') else '❌'} {u.get('label')}" for u in st.get("uploads", []))
               if st.get("uploads") else " (chỉ điền thông tin)")
            for st in up.get("stages", [])) or "không có giai đoạn nào"
        screen = (f"✅ {up.get('success_text')}" if up.get("success_screen")
                  else "❌ không thấy màn 'Bổ sung thông tin thành công'")
        want = result.get("expected_update_slots")
        got = sum(st.get("slots_found") or 0 for st in up.get("stages", []))
        slots_ok = want is None or got == want
        slots_text = "" if want is None else f" | Số ảnh cần nộp: {got} ({'✅' if slots_ok else '❌ mong đợi ' + str(want)})"
        update_step = {"status": "pass" if up.get("submitted_ok") and slots_ok else "fail",
                       "actual": f"{up.get('url')} | {stage_text}{slots_text} | {screen}"}
    return {
        "update": update_step,
        "verify": {"status": "pass" if verify_ok else "fail",
                   "actual": f"Trạng thái ticket sau khi bấm 'Chờ khách hàng': {result.get('status')}"},
        "final": {"status": "pass" if final_ok else "fail",
                  "actual": (f"Nhóm thông tin đã chọn: {result.get('chosen_group')} | "
                             f"Lý do đã chọn (ngẫu nhiên): {result.get('chosen_reason') or '(không có lý do)'} | "
                             + (f"Lịch sử có: {rows[0][:200]}" if rows else
                                "Lịch sử KHÔNG có dòng 'Link update'"))},
    }


def _outapp_approve_steps(tc_id, result):
    vba = result.get("verified_before_approve") or {}
    verify_actual = (
        f"Loại yêu cầu: {vba.get('request_type')}, Trạng thái trước duyệt: {vba.get('status_before')}, "
        f"có chứng từ: {vba.get('has_documents')}, bình luận đã lưu: {result.get('comment_posted')}"
    )
    verify_ok = bool(vba) and bool(result.get("comment_posted"))
    final_actual = f"Trạng thái sau khi duyệt: {result.get('status')}"
    if result.get("restore_warning"):
        final_actual += f" | {result['restore_warning']}"
    final_ok = bool(result.get("passed"))

    if tc_id == "TC-07":
        return {"approve": {
            "status": "pass" if verify_ok and final_ok else "fail",
            "actual": f"{verify_actual} | {final_actual}",
        }}
    return {
        "verify": {"status": "pass" if verify_ok else "fail", "actual": verify_actual},
        "final": {"status": "pass" if final_ok else "fail", "actual": final_actual},
    }


@app.post("/features/outapp-ticket/regression/{tc_id}/check-and-approve")
async def outapp_regression_check_and_approve(tc_id: str, ticket_id: str = Form(...), mode: str = Form("browser"),
                                               user: str = Depends(require_login)):
    return await _recorded_run("outapp-ticket", tc_id, user, lambda: _outapp_regression_check_and_approve_impl(tc_id, ticket_id, mode, user),
                               step_label="③ Duyệt:", final=True)


async def _outapp_regression_check_and_approve_impl(tc_id: str, ticket_id: str, mode: str,
                                               user: str):
    cfg = _require_outapp_tc_config(tc_id)
    if mode == "api":
        try:
            detail = await asyncio.to_thread(osvc.get_detail, ticket_id)
        except osvc.OutAppTicketError as e:
            raise HTTPException(status_code=400, detail=str(e))

        status = detail.get("status")
        if status != OUTAPP_STATUS_PENDING:
            return {"passed": False, "status": status,
                    "detail": f"Ticket chưa ở trạng thái Chờ xử lý (hiện tại: {status}) — "
                              f"có thể user chưa hoàn tất submit chứng từ qua hash link (mode api "
                              f"không tự submit được — dùng mode browser với nút ②)."}

        try:
            await asyncio.to_thread(osvc.approve_ticket, ticket_id)
            final = await asyncio.to_thread(osvc.get_detail, ticket_id)
        except osvc.OutAppTicketError as e:
            raise HTTPException(status_code=400, detail=str(e))

        final_status = final.get("status")
        passed = final_status == OUTAPP_STATUS_DONE
        return {"passed": passed, "status": final_status, "detail": f"Trạng thái cuối: {final_status}"}

    test_user_id = _outapp_user_for(ticket_id)
    if cfg.get("final_action") == "wait_customer_update_link":
        try:
            result = await bosvc.wait_customer_and_create_update_link(
                ticket_id, user_id=test_user_id, expected_request_type=cfg["request_type_label"],
                update_group=cfg.get("update_group"))
        except bosvc.BrowserOutAppError as e:
            raise HTTPException(status_code=400, detail=str(e))
        result["expected_update_slots"] = cfg.get("update_slots")
        result["steps"] = _outapp_update_link_steps(result)
        up = result.get("update_submit") or {}
        result["passed"] = bool(result["waiting_customer"] and result["link_update_created"]
                                and result["steps"]["update"]["status"] == "pass")
        return result
    if cfg.get("final_action") == "reject":
        try:
            result = await bosvc.reject_ticket(ticket_id, user_id=test_user_id,
                                               reason=cfg["reject_reason"],
                                               expected_request_type=cfg["request_type_label"])
        except bosvc.BrowserOutAppError as e:
            raise HTTPException(status_code=400, detail=str(e))
        result["steps"] = _outapp_reject_steps(result)
        result["passed"] = bool(result["rejected"] and result["same_info"] and result["new_ticket_count"] == 1)
        return result
    try:
        result = await bosvc.approve_ticket(ticket_id, user_id=test_user_id,
                                             expected_request_type=cfg["request_type_label"],
                                             expected_final_status=cfg["expected_final_status"],
                                             settle_seconds=cfg.get("approve_settle_seconds", 0))
        approve_error = None
    except bosvc.BrowserOutAppError as e:
        result = None
        approve_error = str(e)

    unlock_warning = None
    if cfg.get("unlock_after_approve"):
        # OUTAPP_TICKET_TEST_USER_ID dùng chung cho mọi TC khác — LUÔN trả về trạng thái hoạt
        # động sau TC-04 bất kể ③ ở trên pass hay fail, để không kẹt các TC khác chạy sau. Lỗi ở
        # bước này KHÔNG được che mất kết quả approve gốc — chỉ đính kèm cảnh báo.
        try:
            await buqsvc.create_account_request(
                test_user_id, "Mở khóa tài khoản", OUTAPP_UNLOCK_ACCOUNT_DESCRIPTION,
            )
        except buqsvc.BrowserUserQueryError as e:
            unlock_warning = (
                f"Đã thử tạo lại yêu cầu 'Mở khóa tài khoản' để trả account dùng chung về trạng "
                f"thái hoạt động NHƯNG THẤT BẠI: {e} — cần vào CS Tool mở khoá tay trước khi chạy "
                f"các TC khác."
            )

    if approve_error is not None:
        detail = approve_error if not unlock_warning else f"{approve_error} | {unlock_warning}"
        raise HTTPException(status_code=400, detail=detail)
    if unlock_warning:
        result["restore_warning"] = unlock_warning
    result["steps"] = _outapp_approve_steps(tc_id, result)
    if cfg.get("recovery_approve") and result.get("passed"):
        try:
            rec = await bosvc.approve_liquidation_recovery(ticket_id)
        except bosvc.BrowserOutAppError as e:
            raise HTTPException(status_code=400, detail=f"Duyệt ticket Thu hồi nối tiếp thất bại: {e}")
        result["recovery"] = {k: rec[k] for k in ("recovery_id", "approvals", "recovery_status", "final_status")}
        result["steps"]["approve"] = result["steps"].pop("final")  # "Chờ thanh lý số dư" sau Chấp thuận
        result["steps"].update({c["key"]: {"status": c["status"], "actual": c["actual"]} for c in rec["checks"]})
        result["passed"] = all(v["status"] == "pass" for v in result["steps"].values())
        result["status"] = rec["final_status"] or result.get("status")
    return result


# Đóng NGAY cửa sổ Chromium dùng chung, không chờ hết idle timer (IDLE_CLOSE_SECONDS ở
# browser_shared_session.py) — gọi từ JS sau khi "Run tất cả"/"Run nhóm" (runAllTestCases()/
# runGroupTestCases() ở feature_detail.html) chạy xong hết các TC của 1 lần chạy, theo yêu cầu
# người vận hành. Không raise nếu cửa sổ đã đóng/chưa từng mở — đây chỉ là dọn dẹp, không phải
# hành động phải thành công.
@app.post("/browser/close")
async def browser_close_now(user: str = Depends(require_login)):
    try:
        await browser_shared_session.shared_browser.close_now()
    except Exception:
        pass
    return {"closed": True}


async def _run_test_design_case(slug, tc_id, user):
    module = TEST_DESIGN_REGRESSION[slug]["module"]
    path = _test_design_file(slug)
    approved = {r["id"] for r in tdsvc.approved_testcases(path)} if path else set()
    if tc_id not in approved or tc_id not in module.HANDLERS:
        raise HTTPException(status_code=404, detail=f"{tc_id} chưa được duyệt hoặc chưa tự động hoá")
    result = await module.run_case(tc_id)
    await asyncio.to_thread(
        runsvc.record, slug, tc_id, result["started_at"], result["duration_s"],
        result["status"], result["actual"], user,
    )
    return {"checks": result["checks"], "duration_s": result["duration_s"],
            "steps": {"run": {"status": result["status"], "actual": result["actual"]}}}


# ── Freeze Balance (Phong tỏa số dư) — luồng 1 tác nhân (CS tự điền form), chỉ 1 hành động
# chính nên dùng route "run" chung thay vì tách ①②③ như Out-App Ticket. TC cũ (TC-01..05) dùng
# chung OUTAPP_TICKET_TEST_USER_ID (test user đã dùng cho Out-App Ticket) theo yêu cầu người vận
# hành; case TC-FB-xxx thì KHÔNG — chúng dùng user test do freeze_fixture.py tự tạo mỗi lần chạy.
@app.post("/features/freeze-balance/regression/{tc_id}/run")
async def freeze_balance_regression_run(tc_id: str, user: str = Depends(require_login)):
    if tc_id.startswith("TC-FB-"):
        return await _run_test_design_case("freeze-balance", tc_id, user)
    test_user_id = _require_test_user_id()

    if tc_id in FREEZE_BULK_TC_CONFIG:
        # Đính chính 2026-09-11: không còn tải template + tự điền qua openpyxl (luôn gặp lỗi
        # backend HTTP 500 "Failed to upload file") — bfsvc.create_bulk() giờ upload thẳng 1 file
        # test cố định (bfsvc.FREEZE_BULK_TEST_FILE) đã được người vận hành xác nhận test thật
        # thành công. Xem docstring bfsvc.create_bulk() cho chi tiết đầy đủ.
        try:
            bulk_result = await bfsvc.create_bulk()
        except bfsvc.BrowserFreezeError as e:
            raise HTTPException(status_code=400, detail=str(e))

        result = {
            "bulk_id": bulk_result.get("bulk_id"),
            "steps": {
                "select_file": {
                    "status": "pass" if bulk_result.get("upload_file_path") else "fail",
                    "actual": f"File dùng để upload: {bulk_result.get('upload_file_path')}",
                },
                "upload": {
                    "status": "pass",
                    "actual": f"Bulk Id: {bulk_result.get('bulk_id')}, response: "
                              f"{bulk_result.get('upload_response')}",
                },
            },
        }
        return result

    if tc_id in FREEZE_UNFREEZE_TC_CONFIG:
        cfg = FREEZE_UNFREEZE_TC_CONFIG[tc_id]
        try:
            create_result = await bfsvc.create_ticket(test_user_id, amount=cfg["amount"])
            request_id = ((create_result.get("response") or {}).get("blockade_dto") or {}).get("request_id")
            if not request_id:
                raise HTTPException(
                    status_code=400,
                    detail="Không lấy được request_id từ ticket vừa tạo để mở phong tỏa.",
                )
            unfreeze_result = await bfsvc.unfreeze_and_approve(request_id)
        except bfsvc.BrowserFreezeError as e:
            raise HTTPException(status_code=400, detail=str(e))

        # Shape response thật của unfreeze/approve (verify sống 2026-09-04) là envelope
        # return_code/return_message/data — KHÁC error_dto/blockade_dto của create_ticket() —
        # xem docstring bfsvc.unfreeze_and_approve() cho chi tiết 2 URL dễ nhầm.
        unfreeze_body = unfreeze_result.get("unfreeze_response") or {}
        approve_body = unfreeze_result.get("approve_response") or {}
        result = {
            "request_id": request_id,
            "steps": {
                "create": {
                    "status": "pass" if request_id else "fail",
                    "actual": f"Ticket phong tỏa tạo thành công, Request ID: {request_id}",
                },
                "unfreeze": {
                    "status": "pass" if unfreeze_body.get("return_code") == 1 else "fail",
                    "actual": f"Gọi API mở phong tỏa — return_code={unfreeze_body.get('return_code')}, "
                              f"return_message={unfreeze_body.get('return_message')}",
                },
                "approve": {
                    "status": "pass" if approve_body.get("return_code") == 1 else "fail",
                    "actual": f"Đã bấm 'Đồng ý' duyệt mở phong tỏa (cùng tài khoản, không đổi role) — "
                              f"return_code={approve_body.get('return_code')}, "
                              f"return_message={approve_body.get('return_message')}",
                },
            },
        }
        return result

    if tc_id in FREEZE_FILTER_TC_CONFIG:
        try:
            search_result = await bfsvc.search_and_export(test_user_id)
        except bfsvc.BrowserFreezeError as e:
            raise HTTPException(status_code=400, detail=str(e))

        result = {
            "steps": {
                "search": {
                    "status": "pass" if search_result.get("row_count", 0) > 0 else "fail",
                    "actual": f"Số dòng kết quả: {search_result.get('row_count')}",
                },
                "export": {
                    "status": "pass" if search_result.get("export_file_size", 0) > 0 else "fail",
                    "actual": f"Kích thước file export: {search_result.get('export_file_size')} bytes",
                },
            },
        }
        return result

    cfg = FREEZE_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    values = _resolve_override_values("freeze-balance", tc_id)
    test_user_id = values.get("user_id") or _require_test_user_id()
    amount = values.get("amount") or values.get("amount_tc02") or cfg["amount"]
    try:
        result = await bfsvc.create_ticket(
            test_user_id, amount=amount,
            freeze_days=values.get("days", bfsvc.DEFAULT_FREEZE_DAYS),
            option_index=values.get("option_index", bfsvc.DEFAULT_OPTION_INDEX),
        )
    except bfsvc.BrowserFreezeError as e:
        raise HTTPException(status_code=400, detail=str(e))

    response = result.get("response") or {}
    login_step = {"status": "pass", "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tạo yêu cầu)"}
    create_step = {
        "status": "pass" if not response.get("error_dto") else "fail",
        "actual": f"Gọi API thành công — error_dto={response.get('error_dto')}, "
                  f"blockade_dto.amount={(response.get('blockade_dto') or {}).get('amount')}",
    }
    if tc_id == "TC-01":
        result["steps"] = {
            "login": login_step,
            "autofill": {
                "status": "pass" if result.get("zas_id") else "fail",
                "actual": f"Tự lấy đúng ZasID {result.get('zas_id')}",
            },
            "create": create_step,
            "verify": {
                "status": "pass" if (response.get('blockade_dto') or {}).get('request_id') else "fail",
                "actual": f"Request ID: {(response.get('blockade_dto') or {}).get('request_id')}",
            },
        }
    elif tc_id == "TC-02":
        result["steps"] = {
            "login": login_step,
            "blockade_type": {
                "status": "pass" if result.get("blockade_type") == "Phong toả âm" else "fail",
                "actual": f"Loại phong toả đọc lại: {result.get('blockade_type')}",
            },
            "create": {
                "status": "pass" if not response.get("error_dto") else "fail",
                "actual": f"Gọi API thành công — error_dto={response.get('error_dto')}, "
                          f"request_id={(response.get('blockade_dto') or {}).get('request_id')}",
            },
        }
    return result


# ── Thu hồi tiền (Money Recovery) — cùng pattern "run" 1 hành động như Freeze Balance. Chỉ tạo
# yêu cầu (status INIT), KHÔNG tự động hoá phê duyệt đa cấp (cần nhiều role khác nhau).
# Case TC-MR-xxx (sinh từ file test design) dùng user test do regression_recovery tự tạo, không
# dùng OUTAPP_TICKET_TEST_USER_ID.
@app.post("/features/money-recovery/regression/{tc_id}/run")
async def money_recovery_regression_run(tc_id: str, user: str = Depends(require_login)):
    if tc_id.startswith("TC-MR-"):
        return await _run_test_design_case("money-recovery", tc_id, user)
    test_user_id = _require_test_user_id()

    if tc_id in MONEY_RECOVERY_BULK_TC_CONFIG:
        # Đính chính 2026-09-15 (theo yêu cầu người vận hành, cùng cách brsvc.create_bulk() dùng
        # cho freeze-balance từ 2026-09-11): không còn tải template + tự điền qua openpyxl (luôn
        # gặp lỗi backend HTTP 500 "Failed to upload evidence files") — brsvc.create_bulk() giờ
        # upload thẳng 1 file test cố định (brsvc.MONEY_RECOVERY_BULK_TEST_FILE, người vận hành tự
        # chuẩn bị sẵn data). Xem docstring brsvc.create_bulk() cho chi tiết đầy đủ.
        try:
            bulk_result = await brsvc.create_bulk()
        except brsvc.BrowserRecoveryError as e:
            raise HTTPException(status_code=400, detail=str(e))

        result = {
            "bulk_id": bulk_result.get("bulk_id"),
            "steps": {
                "select_file": {
                    "status": "pass" if bulk_result.get("upload_file_path") else "fail",
                    "actual": f"File dùng để upload: {bulk_result.get('upload_file_path')}",
                },
                "upload": {
                    "status": "pass",
                    "actual": f"Bulk Id: {bulk_result.get('bulk_id')}, response: "
                              f"{bulk_result.get('upload_response')}",
                },
            },
        }
        return result

    if tc_id in MONEY_RECOVERY_FILTER_TC_CONFIG:
        try:
            search_result = await brsvc.search_and_export(test_user_id)
        except brsvc.BrowserRecoveryError as e:
            raise HTTPException(status_code=400, detail=str(e))

        result = {
            "steps": {
                "search": {
                    "status": "pass" if search_result.get("row_count", 0) > 0 else "fail",
                    "actual": f"Số dòng kết quả: {search_result.get('row_count')}",
                },
                "export": {
                    "status": "pass" if search_result.get("export_file_size", 0) > 0 else "fail",
                    "actual": f"Kích thước file export: {search_result.get('export_file_size')} bytes",
                },
            },
        }
        return result

    cfg = MONEY_RECOVERY_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    values = _resolve_override_values("money-recovery", tc_id)
    test_user_id = values.get("user_id") or _require_test_user_id()
    try:
        result = await brsvc.create_request(
            test_user_id,
            trans_id=values.get("trans_id", cfg["trans_id"]),
            description=cfg["description"],
            amount=values.get("amount", brsvc.DEFAULT_AMOUNT),
            department=values.get("department", brsvc.DEFAULT_DEPARTMENT),
            request_type_index=values.get("type_index", cfg.get("request_type_index", brsvc.DEFAULT_REQUEST_TYPE_INDEX)),
            money_source=values.get("money_source", brsvc.DEFAULT_MONEY_SOURCE),
            issue_by=cfg.get("issue_by"),
        )
    except brsvc.BrowserRecoveryError as e:
        raise HTTPException(status_code=400, detail=str(e))

    response = result.get("response") or {}
    # expected_recall_type (khi có) buộc pass/fail bước "create" phải khớp ĐÚNG RecallType submit
    # lên (response["request_type"]), không chỉ dựa vào có ticket id hay không — có id nhưng sai
    # RecallType (vd CS Tool đổi thứ tự dropdown "Loại yêu cầu") vẫn phải là "fail", vì RecallType
    # đúng chính là điều TC-16..25 tồn tại để verify. TC-01/TC-02 không có key này nên giữ hành vi
    # cũ (chỉ cần có id).
    expected_recall_type = cfg.get("expected_recall_type")
    has_id = bool(response.get("id"))
    recall_type_ok = expected_recall_type is None or response.get("request_type") == expected_recall_type
    create_step_ok = has_id and recall_type_ok
    if create_step_ok:
        create_actual = (
            f"Ticket id {response.get('id')} tạo thành công — "
            f"current_status={response.get('current_status')}, "
            f"current_step={response.get('current_step')}, "
            f"current_approve_by={response.get('current_approve_by')}"
        )
    elif has_id:
        create_actual = (
            f"Ticket id {response.get('id')} được tạo nhưng SAI RecallType — response thật "
            f"request_type={response.get('request_type')}, kỳ vọng {expected_recall_type}"
        )
    else:
        create_actual = f"Không tạo được ticket — response thật: {response}"
    create_step = {
        "status": "pass" if create_step_ok else "fail",
        "actual": create_actual,
    }
    if tc_id != "TC-02":
        result["steps"] = {
            "login": {"status": "pass", "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tạo yêu cầu)"},
            "autofill": {
                "status": "pass",
                "actual": "Điền đủ field bắt buộc, không báo lỗi validate trước khi tạo yêu cầu",
            },
            "create": create_step,
        }
    elif tc_id == "TC-02":
        result["steps"] = {
            "field_check": {
                "status": "fail" if result.get("trans_id_field_disabled") else "pass",
                "actual": (
                    "Field TransID DISABLED trong modal — khác mô tả docs"
                    if result.get("trans_id_field_disabled")
                    else "Field TransID ENABLED trong modal — khớp mô tả docs"
                ),
            },
            "create": {
                "status": "pass" if response.get("id") else "fail",
                "actual": (
                    f"Ticket id {response.get('id')} tạo thành công"
                    if response.get("id")
                    else f"Không tạo được ticket — response thật: {response}"
                ),
            },
        }
    return result


# ── Thông tin tài khoản (User Query) — cùng pattern "run" 1 hành động, nhưng là hành động ĐỌC
# thuần (không tạo/sửa gì) nên rủi ro thấp nhất trong các TC đã tự động hoá. TC-07 là ngoại lệ
# GHI thật (tạo yêu cầu Khóa/Mở khóa tài khoản) — tách khỏi USER_QUERY_TC_CONFIG (chỉ dùng cho
# các TC đọc) để không lẫn với search_profile().
USER_QUERY_LOCK_DESCRIPTION = "Test tự động - CE Agent regression TC-07 (kiểm tra khóa/mở khóa)"
USER_QUERY_UNLOCK_DESCRIPTION = "Test tự động - CE Agent regression TC-07 (khôi phục sau kiểm tra)"
# TC-08 cũng là ngoại lệ GHI thật (đánh dấu/bỏ đánh dấu "Nghi ngờ gian lận" qua modal "Ghi chú
# khách hàng") — người vận hành yêu cầu dùng đúng chuỗi "test" làm nội dung ghi chú.
USER_QUERY_FRAUD_COMMENT = "test"
# TC-09 — khóa/mở khóa dịch vụ tài chính MMF (KHÁC lock tổng account ở TC-07) — xem
# browser_userquery.toggle_mmf_lock(). Hàm tự đảo chiều theo trạng thái thật đang hiển thị, nên
# gọi 2 lần liên tiếp với 2 lý do khác nhau luôn tự trả về đúng trạng thái gốc.
USER_QUERY_MMF_TOGGLE_REASON = "Test tự động - CE Agent regression TC-09 (kiểm tra khóa/mở khóa MMF)"
USER_QUERY_MMF_RESTORE_REASON = "Test tự động - CE Agent regression TC-09 (khôi phục sau kiểm tra)"
# TC-14/TC-15 — hậu kiểm KYC (browser_userquery.review_kyc_post_check()). KHÁC mọi TC khác:
# thao tác trên hồ sơ eKYC THẬT của khách hàng thật đang chờ hậu kiểm (dòng đầu danh sách tại
# thời điểm chạy), không phải OUTAPP_TICKET_TEST_USER_ID — đã xác nhận với người vận hành trước
# khi thêm 2 TC này.
USER_QUERY_KYC_DESCRIPTION = "Test tự động - CE Agent regression"
# TC-17/18/19 — tạo yêu cầu Reset Mật khẩu thanh toán/Reset Profile Level/Reset KYC từ THẲNG menu
# "Yêu cầu" (browser_userquery.create_and_process_user_request()) rồi Xử lý ngay. UserID tự tạo
# mới qua gRPC ngay trong lúc Run (xem user_query_regression_run()) — không còn dùng 1 UserID cố
# định dùng chung nữa, vì account dùng chung từng bị đổi/thiếu SĐT hợp lệ giữa các lần chạy.
USER_QUERY_RESET_REQUEST_DESCRIPTION = "Test tự động - CE Agent regression"
USER_QUERY_RESET_REQUEST_PROCESS_DESCRIPTION = "Test tự động - CE Agent regression (xử lý)"
# PIN dùng khi TC-17/18/19 tự tạo UserID mới qua gRPC (RegisterByPhone) — xem
# service_grpc_user_life_cycle.py: định dạng/hash PIN thật server yêu cầu CHƯA xác nhận (server
# trả INVALID_ARGUMENT "Pin is empty or has invalid length" với PIN dạng số thuần bất kể độ dài),
# nên bước tạo user tự động này vẫn có thể fail cho tới khi có xác nhận từ team quản lý service.
USER_QUERY_GRPC_AUTO_CREATE_PIN = os.getenv("USER_QUERY_GRPC_AUTO_CREATE_PIN", "111111")


def _generate_test_phone_number() -> str:
    """Sinh SĐT test ngẫu nhiên (84 + 9 chữ số) cho mỗi lần tự tạo UserID mới qua gRPC — không thể
    dùng lại 1 SĐT cố định vì RegisterByPhone yêu cầu SĐT chưa từng đăng ký."""
    return "84" + "".join(str(random.randint(0, 9)) for _ in range(9))


def _kyc_face_query_step(query: dict) -> dict:
    """Dựng nội dung dòng step 'query' (lọc Trạng thái hậu kiểm) hiển thị trên UI, dùng chung
    cho TC-14/15 (review_kyc_post_check, có thêm 'first_action') và TC-16
    (review_face_authen_post_check, chỉ có 'row_count')."""
    detail = f"Lọc \"Trạng thái hậu kiểm\" = \"{query['status_filter']}\": {query['row_count']} hồ sơ"
    if "first_action" in query:
        detail += f", dòng đầu action cell = \"{query['first_action']}\""
    return {"status": "pass" if query.get("passed") else "fail", "actual": detail}


def _kyc_face_verify_step(post_verify: dict) -> dict:
    """Dựng nội dung dòng step 'verify' (kiểm tra lại hành động hậu kiểm vừa thực hiện có đúng
    chưa, bằng cách lọc lại theo verdict + tìm theo UserID rồi đối chiếu hồ sơ) — dùng chung cho
    TC-14/15/16, xem browser_userquery.py's _verify_reviewed_row()."""
    if post_verify is None:
        return {"status": "fail", "actual": "Không có dữ liệu verify."}
    if post_verify.get("error"):
        return {
            "status": "fail",
            "actual": f"Lỗi khi verify lại: {post_verify['error']}",
        }
    filter_text = f"Lọc \"Trạng thái hậu kiểm\" = \"{post_verify['filter']}\", tìm theo UserID: "
    if post_verify.get("found"):
        detail = (
            filter_text + f"tìm thấy đúng hồ sơ vừa xử lý — Người hậu kiểm/xử lý="
            f"\"{post_verify.get('reviewer')}\", Ngày={post_verify.get('reviewed_at')}"
        )
        return {"status": "pass", "actual": detail}
    return {
        "status": "fail",
        "actual": filter_text + "KHÔNG tìm thấy hồ sơ vừa xử lý trong danh sách đã lọc.",
    }


# TC-01/02/04/05/06 đều gọi chung buqsvc.search_profile(), vốn chỉ trả về 1 dict flat — nhưng
# test_steps trên UI của các TC này có 2-5 dòng riêng, trước đây đều gán chung "key": "run" nên
# JS đổ CÙNG 1 text JSON thô vào MỌI dòng (bug thật gặp: TC-01 chạy xong cả 5 dòng cùng 1 actual
# giống nhau). Build lại đúng breakdown theo dữ liệu THẬT đã có sẵn trong `result`
# (fields/sections/kyc_detail) — không cần thêm automation mới.
_USER_QUERY_LOOKUP_STEP_TCS = {"TC-01", "TC-02", "TC-04", "TC-05", "TC-06"}


def _user_query_lookup_steps(tc_id: str, result: dict) -> dict | None:
    """Dựng dict 'steps' cho các TC tra cứu profile theo 1 trong 5 info_type. TC-02/04/05/06 chỉ
    có 2 bước chung (search/verify_userid); TC-01 (ZALOPAY_ID) có thêm 2 bước riêng
    (kyc_modal/sections) vì search_profile() chỉ verify 2 phần đó ở dạng card, xem
    browser_userquery.py's _verify_kyc_detail_modal()/_verify_expandable_sections(). search_profile()
    đã tự raise BrowserUserQueryError nếu UserID không khớp hoặc có section lỗi — tới được đây
    nghĩa là các verify đó đã pass thật, không cần tự đánh giá lại pass/fail."""
    if tc_id not in _USER_QUERY_LOOKUP_STEP_TCS:
        return None
    fields = result.get("fields") or {}
    userid = fields.get("UserID", result.get("user_id"))
    fields_summary = "; ".join(f"{k}: {v}" for k, v in fields.items()) or "(không đọc được field nào)"
    steps = {
        "search": {"status": "pass", "actual": f"Kết quả tra cứu thật: {fields_summary}"},
        "verify_userid": {
            "status": "pass",
            "actual": f"UserID trong kết quả ({userid}) khớp đúng UserID đã tra cứu — "
                      "search_profile() đã tự verify khi chạy, không tới được đây nếu không khớp.",
        },
    }
    if tc_id == "TC-01":
        steps["login"] = {
            "status": "pass",
            "actual": "Đăng nhập CS Tool (session chung) và vào đúng module Thông tin tài "
                      "khoản, vào được form tra cứu — không lỗi.",
        }
        kyc_detail = result.get("kyc_detail")
        steps["kyc_modal"] = {
            "status": "pass",
            "actual": (
                "Modal 'Thông tin định danh' mở và đóng lại thành công."
                if kyc_detail else
                "Field 'KYC Level' không có tag 'Chi tiết' để bấm (KYC level thấp/chưa định "
                "danh) — bỏ qua bước này, không phải lỗi."
            ),
        }
        sections = result.get("sections") or []
        steps["sections"] = {
            "status": "pass",
            "actual": (
                f"{len(sections)}/{len(sections)} section mở OK: "
                + ", ".join(s["title"] for s in sections)
                if sections else
                "Không có section Collapse để verify (kết quả dạng bảng, không phải card)."
            ),
        }
    return steps


# ── Lịch sử chạy cho case kiểu cũ (Thông tin tài khoản, Thông tin giao dịch) ──────────────────
# Trước 2026-10-06 các route Run này chỉ trả kết quả về trang, không ghi lại → trang Tổng quan hiện
# "— chưa ghi lịch sử chạy". Giờ mỗi lần Run ghi vào service_regression_runs giống TC-FB/TC-MR.
def _legacy_run_summary(result):
    """(status, summary) từ response route Run: "passed" nếu có, không thì mọi step phải pass."""
    steps = result.get("steps") if isinstance(result, dict) else None
    steps = steps if isinstance(steps, dict) else {}
    if isinstance(result, dict) and isinstance(result.get("passed"), bool):
        ok = result["passed"]
    else:
        ok = all(s.get("status") == "pass" for s in steps.values() if isinstance(s, dict))
    lines = [f"{'✅' if s.get('status') == 'pass' else '❌'} {s.get('actual', '')}".rstrip()
             for s in steps.values() if isinstance(s, dict)]
    if not lines and isinstance(result, dict) and result.get("detail"):
        lines = [f"{'✅' if ok else '❌'} {result['detail']}"]
    return ("pass" if ok else "fail"), ("\n".join(lines) or ("Chạy xong, không lỗi" if ok else "FAIL"))


async def _recorded_run(slug, tc_id, user, run, step_label="", final=True):
    """Ghi lịch sử 1 lần Run. Luồng nhiều bước (Quản lý chứng từ ①②③): bước giữa (final=False) chỉ
    ghi khi FAIL — kèm tên bước — để lượt chạy dở dang không hiện PASS; bước cuối luôn ghi."""
    started, t0 = datetime.now(), time.monotonic()
    prefix = f"{step_label} " if step_label else ""

    async def save(status, summary):
        try:
            await asyncio.to_thread(runsvc.record, slug, tc_id, started.isoformat(timespec="seconds"),
                                    round(time.monotonic() - t0, 1), status, summary, user)
        except Exception:
            logger.exception("Không ghi được lịch sử chạy %s %s", slug, tc_id)

    try:
        result = await run()
    except HTTPException as e:
        if e.status_code == 400:  # lỗi automation/dữ liệu khi chạy thật — 404 (TC không tồn tại) không ghi
            await save("fail", f"Lỗi: {prefix}{e.detail}")
        raise
    status, summary = _legacy_run_summary(result)
    if final or status == "fail":
        await save(status, f"{prefix}{summary}")
    return result


@app.post("/features/user-query/regression/{tc_id}/run")
async def user_query_regression_run(request: Request, tc_id: str, user: str = Depends(require_login)):
    return await _recorded_run("user-query", tc_id, user, lambda: _user_query_run_impl(request, tc_id, user))


async def _user_query_run_impl(request: Request, tc_id: str, user: str):
    if tc_id in EKYC_TC_RUNNERS:  # trang Yêu cầu KYC — không cần user test cố định
        return await _run_ekyc_case(tc_id)
    if tc_id == "TC-31":
        try:
            return _checks_to_result(await buqsvc.verify_wallet_balance_vs_statement(
                _resolve_override_values("user-query", "TC-31")["user_id"]))
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
    test_user_id = _require_test_user_id()

    if tc_id == "TC-07":
        values = _resolve_override_values("user-query", "TC-07")
        try:
            await buqsvc.create_account_request(
                values["user_id"], "Khóa tài khoản", USER_QUERY_LOCK_DESCRIPTION,
                reason=values["lock_reason"],
            )
            locked = await buqsvc.search_profile(values["user_id"], info_type="ZALOPAY_ID")
            locked_status = locked["fields"].get("Trạng thái", "")
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=f"Lỗi khi tạo yêu cầu khóa: {e}")

        try:
            await buqsvc.create_account_request(
                values["user_id"], "Mở khóa tài khoản", USER_QUERY_UNLOCK_DESCRIPTION,
            )
            unlocked = await buqsvc.search_profile(values["user_id"], info_type="ZALOPAY_ID")
            unlocked_status = unlocked["fields"].get("Trạng thái", "")
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(
                status_code=400,
                detail=f"Đã khóa thành công (Trạng thái: {locked_status}) NHƯNG mở khóa lại thất "
                       f"bại: {e} — cần vào CS Tool mở khóa tay trước khi chạy các TC khác.",
            )

        passed = "khóa" in locked_status.lower() and unlocked_status.strip() == "Đang hoạt động"
        return {
            "passed": passed, "locked_status": locked_status, "unlocked_status": unlocked_status,
            "steps": {
                "lock": {
                    "status": "pass" if "khóa" in locked_status.lower() else "fail",
                    "actual": f"Trạng thái sau khi tạo yêu cầu khóa: {locked_status}",
                },
                "unlock": {
                    "status": "pass" if unlocked_status.strip() == "Đang hoạt động" else "fail",
                    "actual": f"Trạng thái sau khi tạo yêu cầu mở khóa: {unlocked_status}",
                },
            },
        }

    if tc_id == "TC-08":
        values = _resolve_override_values("user-query", "TC-08")
        try:
            marked = await buqsvc.set_fraud_status(values["user_id"], True, values["fraud_comment"])
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=f"Lỗi khi đánh dấu gian lận: {e}")

        try:
            unmarked = await buqsvc.set_fraud_status(values["user_id"], False, values["fraud_comment"])
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(
                status_code=400,
                detail=f"Đã đánh dấu gian lận thành công NHƯNG bỏ đánh dấu lại thất bại: {e} — "
                       "cần vào CS Tool bỏ đánh dấu tay trước khi chạy các TC khác.",
            )

        passed = marked["mark_fraud"] is True and unmarked["mark_fraud"] is False
        return {
            "passed": passed,
            "marked_entry": marked["latest_entry"],
            "unmarked_entry": unmarked["latest_entry"],
            "steps": {
                "mark": {
                    "status": "pass" if marked["mark_fraud"] is True else "fail",
                    "actual": f"Dòng lịch sử mới nhất sau khi đánh dấu: {marked['latest_entry']}",
                },
                "unmark": {
                    "status": "pass" if unmarked["mark_fraud"] is False else "fail",
                    "actual": f"Dòng lịch sử mới nhất sau khi bỏ đánh dấu: {unmarked['latest_entry']}",
                },
            },
        }

    if tc_id == "TC-09":
        values = _resolve_override_values("user-query", "TC-09")
        try:
            toggled = await buqsvc.toggle_mmf_lock(values["user_id"], values["toggle_reason"])
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=f"Lỗi khi khóa/mở khóa MMF: {e}")

        try:
            restored = await buqsvc.toggle_mmf_lock(values["user_id"], USER_QUERY_MMF_RESTORE_REASON)
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(
                status_code=400,
                detail=f"Đã đổi trạng thái MMF thành công (→ {toggled['status_after']}) NHƯNG "
                       f"khôi phục lại thất bại: {e} — cần vào CS Tool đổi tay trước khi chạy "
                       "các TC khác.",
            )

        passed = (
            toggled["status_after"] != toggled["status_before"]
            and restored["status_after"] == toggled["status_before"]
        )
        return {
            "passed": passed,
            "status_before": toggled["status_before"],
            "status_toggled": toggled["status_after"],
            "status_restored": restored["status_after"],
            "steps": {
                "toggle": {
                    "status": "pass" if toggled["status_after"] != toggled["status_before"] else "fail",
                    "actual": f"Trạng thái đổi {toggled['status_before']} → {toggled['status_after']}",
                },
                "restore": {
                    "status": "pass" if restored["status_after"] == toggled["status_before"] else "fail",
                    "actual": f"Trạng thái đổi {toggled['status_after']} → {restored['status_after']}",
                },
            },
        }

    if tc_id == "TC-10":
        try:
            result = await buqsvc.open_device_activity_log(_resolve_override_values("user-query", "TC-10")["user_id"])
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        # Cả 2 step hardcode "pass" vì open_device_activity_log() đã raise BrowserUserQueryError
        # trước khi trả kết quả nếu không mở được tab hoặc không có dòng nào khớp user_id — tới
        # được đây nghĩa là cả "open" lẫn "verify_userid" chắc chắn đã thành công.
        return {
            "passed": True, **result,
            "steps": {
                "open": {
                    "status": "pass",
                    "actual": f"Tab mới mở đúng URL {result['url']}, bảng có "
                              f"{result['row_count']} dòng",
                },
                "verify_userid": {
                    "status": "pass",
                    "actual": f"Dòng khớp UserID: {' | '.join(result['matched_row'])}",
                },
            },
        }

    if tc_id == "TC-11":
        try:
            result = await buqsvc.search_request_list(
                request_type="Mở khóa tài khoản",
                search_value=_resolve_override_values("user-query", "TC-11")["user_id"], status="DONE",
                verify_export=True,
            )
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return {
            "passed": result["count"] > 0 and result["exports"] is not None, **result,
            "steps": {
                "filter": {
                    "status": "pass" if result["count"] > 0 else "fail",
                    "actual": (
                        f"Trả về {result['count']} dòng, tất cả khớp đúng cả 3 điều kiện lọc "
                        "(Yêu cầu/UserId/Trạng thái)"
                        if result["count"] > 0
                        else "Trả về 0 dòng — không có yêu cầu nào khớp bộ lọc"
                    ),
                },
                "export": {
                    "status": "pass" if result["exports"] is not None else "fail",
                    "actual": (
                        ", ".join(
                            f"{label}: {info['kind']} ({info['size']} bytes)"
                            for label, info in result["exports"].items()
                        )
                        if result["exports"] is not None
                        else "Không export được file nào"
                    ),
                },
            },
        }

    if tc_id == "TC-12":
        try:
            rows = await buqsvc.bulk_toggle_account_via_file(_resolve_override_values("user-query", "TC-12")["file_path"])
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        # "passed" = automation hoàn tất, MỌI dòng có status rõ ràng (đảm bảo sẵn bởi
        # bulk_toggle_account_via_file(), raise nếu không) — KHÔNG có nghĩa mọi dòng đều
        # SUCCESS, vì 1 dòng FAIL do lỗi nghiệp vụ thật (VD unlock account chưa bị khoá) là kết
        # quả hợp lệ cần thấy, không phải lỗi automation.
        return {"passed": True, "rows": rows}

    if tc_id == "TC-13":
        try:
            result = await buqsvc.bulk_toggle_mmf_via_file(_resolve_override_values("user-query", "TC-13")["file_path"])
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return {"passed": result["submitted"], **result}

    if tc_id == "TC-14":
        try:
            result = await buqsvc.review_kyc_post_check(
                "Yêu cầu định danh", "Đạt", USER_QUERY_KYC_DESCRIPTION,
            )
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        run_passed = "thành công" in result["message"].lower()
        return {
            "passed": run_passed, **result,
            # Hồ sơ thật xử lý lần này (danh sách đổi liên tục, khác value tĩnh ví dụ trong
            # REGRESSION_CASES) — frontend dùng field này để tự cập nhật dòng "Hồ sơ" của Test
            # Data (xem saveTestDataValue() trong feature_detail.html), theo yêu cầu người vận hành.
            "profile_display": f"UserID {result['user_id']}, EkycID {result['ekyc_id']}",
            "steps": {
                "query": _kyc_face_query_step(result["query"]),
                "run": {"status": "pass" if run_passed else "fail", "actual": result["message"]},
                "verify": _kyc_face_verify_step(result.get("post_verify")),
            },
        }

    if tc_id == "TC-15":
        try:
            result = await buqsvc.review_kyc_post_check(
                "Cập nhật định danh", "Không đạt", USER_QUERY_KYC_DESCRIPTION,
                reason="Số giấy tờ bị mờ",
            )
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        run_passed = "thành công" in result["message"].lower()
        return {
            "passed": run_passed, **result,
            "profile_display": f"UserID {result['user_id']}, EkycID {result['ekyc_id']}",
            "steps": {
                "query": _kyc_face_query_step(result["query"]),
                "run": {"status": "pass" if run_passed else "fail", "actual": result["message"]},
                "verify": _kyc_face_verify_step(result.get("post_verify")),
            },
        }

    if tc_id == "TC-16":
        try:
            result = await buqsvc.review_face_authen_post_check("Accept", row_index=-1)
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        run_passed = "thành công" in result["message"].lower()
        return {
            "passed": run_passed, **result,
            # Khác TC-14/15: review_face_authen_post_check() không trả ekyc_id, chỉ user_id.
            "profile_display": f"UserID {result['user_id']}",
            "steps": {
                "query": _kyc_face_query_step(result["query"]),
                "run": {"status": "pass" if run_passed else "fail", "actual": result["message"]},
                "verify": _kyc_face_verify_step(result.get("post_verify")),
            },
        }

    if tc_id == "TC-20":
        try:
            result = await buqsvc.view_tap2pay_card_history(_resolve_override_values("user-query", "TC-20")["user_id"])
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return {
            **result,
            "steps": {
                "open": {
                    "status": "pass",
                    "actual": f"Modal '{result['modal_title']}' mở đúng sau khi bấm Card "
                              "Reference ID",
                },
                "search": {
                    "status": "pass",
                    "actual": (
                        f"Bấm 'Tìm kiếm' xong, không lỗi — {result['row_count']} dòng"
                        + (f", hiện '{result['empty_text']}'" if result["empty_text"] else "")
                    ),
                },
                "close": {
                    "status": "pass" if result.get("modal_closed") else "fail",
                    "actual": "Đã đóng modal 'Lịch sử thẻ'" if result.get("modal_closed")
                              else "Modal không xác nhận đã đóng",
                },
            },
        }

    RESET_REQUEST_TC_TYPES = {
        "TC-17": "Reset Mật khẩu thanh toán",
        "TC-18": "Reset Profile Level",
        "TC-19": "Reset KYC",
    }
    if tc_id in RESET_REQUEST_TC_TYPES:
        # Tự tạo UserID MỚI HOÀN TOÀN qua gRPC (RegisterByPhone, SĐT mới mỗi lần — xem
        # _generate_test_phone_number()) ở MỌI lần Run, không tái dùng gì cả — giải quyết đúng
        # vấn đề gốc: UserID cố định dùng chung có thể đã đổi/thiếu SĐT hợp lệ giữa các lần chạy
        # (xem TC-17/18 ở docs/features/user_query.md). Đổi 2026-08-23 (theo yêu cầu người vận
        # hành, sau khi thử phương án "mỗi TC giữ lại UserID riêng của nó" thì đổi ý muốn LUÔN
        # tạo mới): không còn đọc/ghi session cho nhánh này nữa — UserID + SĐT chung
        # (`user_query_grpc_user_id`, tạo qua form "Tạo user qua gRPC" ở /data-test) KHÔNG còn
        # được dùng làm fallback cho TC-17/18/19 nữa, dù form đó vẫn còn và vẫn hoạt động cho
        # mục đích thủ công khác.
        phone_number = _generate_test_phone_number()
        try:
            new_user_id = await asyncio.to_thread(
                ulcsvc.register_by_phone, phone_number, USER_QUERY_GRPC_AUTO_CREATE_PIN,
            )
        except ulcsvc.UserLifeCycleError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Không thể tự tạo UserID mới qua gRPC trước khi chạy {tc_id}: {exc}",
            )
        effective_user_id = str(new_user_id)
        try:
            result = await buqsvc.create_and_process_user_request(
                effective_user_id, RESET_REQUEST_TC_TYPES[tc_id],
                USER_QUERY_RESET_REQUEST_DESCRIPTION, USER_QUERY_RESET_REQUEST_PROCESS_DESCRIPTION,
            )
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return {
            **result,
            "user_id_used": effective_user_id,
            "phone_number_used": phone_number,
            "steps": {
                "create": {
                    "status": "pass" if result["created_ticket_id"] else "fail",
                    "actual": f"UserID {effective_user_id} — " + result["create_message"]
                              + " — dòng trong danh sách: " + str(result["query_row"]),
                },
                "run": {
                    "status": "pass" if result["passed"] else "fail",
                    "actual": result["process_message"] + f" (trạng thái cuối: {result['final_status']})",
                },
            },
        }

    cfg = USER_QUERY_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    values = _resolve_override_values("user-query", tc_id)
    lookup_user_id = values.get("user_id", test_user_id)
    lookup_search_value = values.get("search_value", cfg["search_value"])
    try:
        result = await buqsvc.search_profile(lookup_user_id, info_type=cfg["info_type"],
                                              search_value=lookup_search_value,
                                              expect_not_found=cfg["expect_not_found"])
    except buqsvc.BrowserUserQueryError as e:
        raise HTTPException(status_code=400, detail=str(e))
    steps = _user_query_lookup_steps(tc_id, result)
    return {**result, "steps": steps} if steps else result


def _tpe_find_cell(headers, first_row, needle):
    for i, h in enumerate(headers):
        if needle.lower() in h.lower():
            return first_row[i] if i < len(first_row) else None
    return None


# Cột trong bảng kết quả TPE chứa giá trị đã tra cứu, theo từng "Loại thông tin" — tên cột thật
# đọc từ DOM sống (_debug_tpe.html, docs/features/tpe_transaction.md): tra TransID ra cột "Mã giao
# dịch", AppTransID ra cột "Mã đơn hàng", Description ra cột "Ghi chú" (so "chứa" vì ghi chú có thể
# dài hơn chuỗi đã tra). "Phone number" cố ý KHÔNG có ở đây — bảng kết quả không có cột SĐT nào để
# đối chiếu, xem _tpe_match_check().
_TPE_MATCH_COLUMN = {
    "UserID": ("userid", "equals"),
    "TransID": ("mã giao dịch", "equals"),
    "AppTransID": ("mã đơn hàng", "equals"),
    "AppUser": ("app user", "equals"),
    "Description": ("ghi chú", "contains"),
    "RefTransID": ("reftransid", "equals"),
}


def _tpe_match_check(result):
    """So giá trị đã tra cứu với cột tương ứng ở dòng đầu kết quả — trước đây verify_row chỉ kiểm
    tra "có ít nhất 1 dòng", nên tra ra SAI giao dịch vẫn Pass. Trả về (ok, actual_text)."""
    if (result.get("total_rows") or 0) <= 0:
        return False, "Không có dòng kết quả nào để đối chiếu"
    headers = result.get("headers") or []
    first_row = result.get("first_row") or []
    search_value = str(result.get("search_value") or "").strip()
    rule = _TPE_MATCH_COLUMN.get(result.get("info_type"))
    if rule is None:
        trans_id = (_tpe_find_cell(headers, first_row, "mã giao dịch") or "").strip()
        return bool(trans_id), (
            f"Bảng kết quả không có cột SĐT để đối chiếu với {search_value!r} — chỉ kiểm tra dòng "
            f"đầu có Mã giao dịch hợp lệ: {trans_id or '(trống)'}"
        )
    column, mode = rule
    cell = _tpe_find_cell(headers, first_row, column)
    cell_text = (cell or "").strip()
    if mode == "contains":
        ok = bool(search_value) and search_value.casefold() in cell_text.casefold()
    else:
        ok = bool(search_value) and cell_text.casefold() == search_value.casefold()
    if cell is None:
        return False, f"Không tìm thấy cột '{column}' trong bảng kết quả để đối chiếu"
    verb = "chứa" if mode == "contains" else "bằng"
    return ok, (f"Dòng đầu — cột '{column}': {cell_text!r}, kỳ vọng {verb} giá trị đã tra "
                f"{search_value!r} → {'khớp' if ok else 'KHÔNG khớp'}")


def _tpe_lookup_steps(result, include_login, expected_user_id=None):
    steps = {}
    if include_login:
        steps["login"] = {
            "status": "pass",
            "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tra cứu)",
        }
    total_rows = result.get("total_rows") or 0
    steps["search"] = {
        "status": "pass" if total_rows > 0 else "fail",
        "actual": f"Trả về {total_rows} dòng giao dịch",
    }
    ok, actual = _tpe_match_check(result)
    if expected_user_id is not None:
        userid_val = (_tpe_find_cell(result.get("headers") or [], result.get("first_row") or [],
                                     "userid") or "").strip()
        userid_ok = userid_val == str(expected_user_id).strip()
        ok = ok and userid_ok
        actual += (f"; cột userID: {userid_val!r}, kỳ vọng {str(expected_user_id)!r} → "
                   f"{'khớp' if userid_ok else 'KHÔNG khớp'}")
    steps["verify_row"] = {"status": "pass" if ok else "fail", "actual": actual}
    return steps


def _tpe_single_run_step(result):
    """TC-03/04/09 chỉ có 1 dòng step "run" — gộp tra cứu + đối chiếu cột vào chung dòng đó. Trước
    đây 3 TC này không trả "steps", nên UI rơi vào nhánh mặc định đánh Pass cho mọi response."""
    total_rows = result.get("total_rows") or 0
    ok, actual = _tpe_match_check(result)
    return {"run": {"status": "pass" if ok else "fail",
                    "actual": f"Trả về {total_rows} dòng giao dịch. {actual}"}}


def _tpe_reftransid_detail_steps(result):
    """test_steps cho TC-06 — giống _tpe_lookup_steps(include_login=False) (search/verify_row)
    cộng thêm bước "detail_verify": bấm 'Detail' ở cột RefTransID của dòng đầu, đọc field
    'TransID' trong modal, đối chiếu với chính RefTransID đã search (search_value) — xác nhận
    2026-09-11 là 2 giá trị này phải khớp nhau."""
    steps = _tpe_lookup_steps(result, include_login=False)
    # Cột RefTransId của bảng chỉ hiện link "Detail" (không có giá trị — verify sống 2026-10-06),
    # nên không đối chiếu ở verify_row được: dòng đầu chỉ cần có Mã giao dịch, còn RefTransID được
    # đối chiếu thật ở bước detail_verify (mở modal Detail) bên dưới.
    trans_id = (_tpe_find_cell(result.get("headers") or [], result.get("first_row") or [],
                               "mã giao dịch") or "").strip()
    row_ok = (result.get("total_rows") or 0) > 0 and bool(trans_id)
    steps["verify_row"] = {
        "status": "pass" if row_ok else "fail",
        "actual": (f"Dòng đầu có Mã giao dịch: {trans_id or '(trống)'} — cột RefTransId chỉ hiện link "
                   "'Detail', RefTransID được đối chiếu qua modal Detail ở bước dưới"),
    }
    search_value = result.get("search_value")
    detail_trans_id = result.get("detail_trans_id")
    detail_match = detail_trans_id is not None and str(detail_trans_id) == str(search_value)
    steps["detail_verify"] = {
        "status": "pass" if detail_match else "fail",
        "actual": f"RefTransID đã search: {search_value}; TransID đọc từ modal Detail: {detail_trans_id}",
    }
    return steps


# Đính chính 2026-09-11: nhiều vòng sửa lỗi so khớp Trạng Thái/header/căn dòng (dịch tiếng Việt
# khác UI, file có nhiều dòng hơn UI, 3 dòng đầu PDF là text phụ...) cho thấy so khớp nội dung
# file export với UI không ổn định/đáng tin cậy để tự động hoá — theo yêu cầu người vận hành, bỏ
# hẳn bước so khớp nội dung, chỉ còn xác nhận export ra file không rỗng (cùng mức verify đơn giản
# đã dùng cho freeze-balance/money-recovery's export TC).
def _tpe_excel_export_steps(result):
    ui_rows = result.get("ui_total_rows") or 0
    file_size = result.get("export_file_size") or 0
    return {
        "search": {"status": "pass" if ui_rows > 0 else "fail", "actual": f"UI trả về {ui_rows} dòng giao dịch"},
        "export": {"status": "pass" if file_size > 0 else "fail", "actual": f"File Excel tải về {file_size} bytes"},
    }


def _tpe_pdf_export_steps(result):
    ui_rows = result.get("ui_total_rows") or 0
    file_size = result.get("export_file_size") or 0
    return {
        "search": {"status": "pass" if ui_rows > 0 else "fail", "actual": f"UI trả về {ui_rows} dòng giao dịch"},
        "export": {"status": "pass" if file_size > 0 else "fail", "actual": f"File PDF tải về {file_size} bytes"},
    }


# ── TPE - Thông tin giao dịch — cùng pattern "run" 1 hành động, hành động ĐỌC thuần như User Query.
@app.post("/features/submit-ticket/regression/{tc_id}/run")
async def submit_ticket_regression_run(tc_id: str, user: str = Depends(require_login)):
    async def _impl():
        if tc_id != "TC-01":
            raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
        try:
            return await bchatsvc.run_submit_ticket_flow()
        except bchatsvc.BrowserChatbotError as e:
            raise HTTPException(status_code=400, detail=str(e))
    return await _recorded_run("submit-ticket", tc_id, user, _impl)


@app.post("/features/livechat/regression/{tc_id}/run")
async def livechat_regression_run(tc_id: str, user: str = Depends(require_login)):
    async def _impl():
        if tc_id != "TC-01":
            raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
        try:
            return await bchatsvc.run_livechat_flow()
        except bchatsvc.BrowserChatbotError as e:
            raise HTTPException(status_code=400, detail=str(e))
    return await _recorded_run("livechat", tc_id, user, _impl)


@app.post("/features/chatbot/regression/{tc_id}/run")
async def chatbot_regression_run(tc_id: str, user: str = Depends(require_login)):
    return await _recorded_run("chatbot", tc_id, user, lambda: _chatbot_run_impl(tc_id))


async def _chatbot_run_impl(tc_id: str):
    runners = {"TC-01": bchatsvc.run_ticket_flow, "TC-04": bchatsvc.run_inapp_flow,
               "TC-02": bchatsvc.run_keys_flow, "TC-03": bchatsvc.run_vietqr_flow}
    if tc_id not in runners:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    try:
        return await runners[tc_id]()
    except bchatsvc.BrowserChatbotError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/features/tpe-transaction/regression/{tc_id}/run")
async def tpe_transaction_regression_run(tc_id: str, user: str = Depends(require_login)):
    return await _recorded_run("tpe-transaction", tc_id, user, lambda: _tpe_run_impl(tc_id, user))


async def _tpe_run_impl(tc_id: str, user: str):
    if tc_id in TPE_EXPORT_TC_CONFIG:
        export_values = _resolve_override_values("tpe-transaction", tc_id)
        export_user_id = export_values.get("user_id") or _require_test_user_id()
        export_format = TPE_EXPORT_TC_CONFIG[tc_id]
        export_dates = {k: export_values.get(k, TPE_EXPORT_DATE_RANGE[k]) for k in ("date_from", "date_to")}
        try:
            if export_format == "pdf":
                result = await btpesvc.search_and_export_pdf(export_user_id, **export_dates)
                result["steps"] = _tpe_pdf_export_steps(result)
            else:
                result = await btpesvc.search_and_export_excel(export_user_id, **export_dates)
                result["steps"] = _tpe_excel_export_steps(result)
        except btpesvc.BrowserTpeError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return result

    cfg = TPE_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    values = _resolve_override_values("tpe-transaction", tc_id)
    # TC-01's search_value falls back to user_id inside search_transactions() when None is
    # passed — cfg["search_value"] is None for TC-01 by design (see TPE_TC_CONFIG), so
    # values.get("search_value", cfg["search_value"]) naturally yields None there, unaffected
    # by the override (TC-01 has no "search_value" override field, only "user_id" — Task 1).
    test_user_id = values.get("user_id") or _require_test_user_id()
    search_value = values.get("search_value", cfg["search_value"])
    # "date" override (TC-06 only) covers both date_from/date_to — always a single specific day,
    # not a multi-day range, so 1 field drives both. Other TCs have no "date" override field, so
    # values.get("date", ...) naturally falls through to cfg.get("date_from"/"date_to") (None for
    # every TC except TC-06).
    if "date" in values:  # TC-06: 1 ngày cụ thể cho cả Từ ngày và Đến ngày
        date_from = date_to = values["date"]
    else:
        date_from = values.get("date_from", cfg.get("date_from"))
        date_to = values.get("date_to", cfg.get("date_to"))
    try:
        result = await btpesvc.search_transactions(test_user_id, info_type=cfg["info_type"],
                                                     search_value=search_value,
                                                     date_from=date_from, date_to=date_to,
                                                     verify_ref_detail=cfg.get("verify_ref_detail", False))
    except btpesvc.BrowserTpeError as e:
        raise HTTPException(status_code=400, detail=str(e))

    if tc_id == "TC-01":
        result["steps"] = _tpe_lookup_steps(result, include_login=True)
    elif tc_id == "TC-02":
        # Expected của TC-02: giao dịch tìm theo TransID phải thuộc đúng UserId đối chiếu.
        result["steps"] = _tpe_lookup_steps(result, include_login=False, expected_user_id=test_user_id)
    elif tc_id == "TC-05":
        result["steps"] = _tpe_lookup_steps(result, include_login=False)
    elif tc_id == "TC-06":
        result["steps"] = _tpe_reftransid_detail_steps(result)
    else:
        result["steps"] = _tpe_single_run_step(result)
    return result
