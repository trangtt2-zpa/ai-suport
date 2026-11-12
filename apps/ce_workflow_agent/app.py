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
from config.features import (
    FEATURE_DOCS_DIR,
    MAIN_FEATURES,
)
from config.tc_configs import (
    OUTAPP_TC_CONFIG,
    MONEY_RECOVERY_TC_CONFIG,
)
from config.test_data_guide import (
    TEST_DATA_GUIDE,
)
from config.regression_cases import (
    _outapp_scaffold_test_data,
    _outapp_scaffold_test_steps,
    _tpe_scaffold_test_steps,
    _tpe_export_scaffold_test_steps,
    REGRESSION_CASES,
)
from routers.quality_time_machine import router as quality_time_machine_router
from routers.plans import router as plans_router
from routers.tc_requests import router as tc_requests_router
from routers.notes import router as notes_router
from routers.jira import router as jira_router
from routers.test_design import router as test_design_router
from routers.kb import router as kb_router
from routers.tools import router as tools_router
from web_core import (
    BASE_DIR,
    templates,
    STATUS_LABEL,
    templates,
    _static_version,
    templates,
    NotAuthenticated,
    require_login,
    flash,
    pop_flashes,
    render,
    _title_used,
    _render_llm_markdown,
)
from routers.quality_time_machine import (
    quality_time_machine,
    quality_time_machine_analyze,
    quality_time_machine_context,
    quality_time_machine_gitlab_context,
    quality_time_machine_feedback,
    quality_time_machine_sync_jira,
    quality_time_machine_sync_testlink,
)
from routers.plans import (
    PLANS_PAGE_SIZE,
    plans_list,
    _lookup_project_id,
    plan_new_form,
    AUTO_ADD_SUITE_NAME,
    plan_new_submit,
    _all_cases,
    _active_cases,
    _JIRA_KEY_RE,
    _attach_cicd_links,
    plan_detail,
    _back,
    create_build,
    create_build_triplet,
    create_case,
    report_result,
    report_bulk,
)
from routers.tc_requests import (
    TC_REQUEST_FEATURES,
    TC_REQUEST_FEATURE_LABELS,
    TC_REQUEST_STATUSES,
    TC_REQUEST_STATUS_LABELS,
    tc_requests_page,
    tc_requests_save,
    tc_request_detail,
)
from routers.notes import (
    notes_page,
    notes_save,
)
from routers.jira import (
    DEFAULT_JQL,
    JIRA_PAGE_SIZE,
    jira_list,
    jira_detail,
    jira_add_comment,
    _safe_next,
    jira_report_bug,
)
from routers.test_design import (
    _generate_checklist,
    test_design,
    test_design_preview,
    test_design_comment,
)
from routers.kb import (
    _used_pages,
    kb_ask,
    _sse,
    _page_refs,
    _visible_answer,
    _kb_stream_events,
    kb_stream,
)
from routers.tools import (
    locator_canary_page,
    locator_canary_run,
)

logger = logging.getLogger("app")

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


@app.exception_handler(NotAuthenticated)
async def auth_exception_handler(request: Request, exc: NotAuthenticated):
    return RedirectResponse(url=f"/login?next={request.url.path}", status_code=302)


app.include_router(quality_time_machine_router)
app.include_router(plans_router)
app.include_router(tc_requests_router)
app.include_router(notes_router)
app.include_router(jira_router)
app.include_router(test_design_router)
app.include_router(kb_router)
app.include_router(tools_router)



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


# ── Plan detail (tabs: builds / cases / report / result / audit) ────────


# ── Builds ───────────────────────────────────────────────────────────────


# TestLink server hiện tại không hỗ trợ tl.updateBuild / tl.deleteBuild qua XML-RPC
# nên 2 action này đã bị bỏ khỏi web app (giữ nguyên trong testlink_api.py CLI gốc).


# ── Cases ────────────────────────────────────────────────────────────────


# ── Report result ─────────────────────────────────────────────────────────


# ── Jira ─────────────────────────────────────────────────────────────────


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



# ── Test Design Assistant (sinh checklist test từ Jira ticket) ───────────


# ── Quality Time Machine (release pre-mortem, read-only) ─────────────────


# ── Main Feature (trang tổng hợp tĩnh từ file .md có sẵn, không gọi AI) ─────────



# ── TC Request Queue ────────────────────────────────────────────────────
# Shared backlog for proposing new automated regression testcases — this feature only stores and
# displays requests, it never generates or runs automation code. See
# docs/superpowers/specs/2026-08-21-tc-request-queue-design.md.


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
