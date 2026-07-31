"""CE Agent — giao diện web cho team CE: TestLink, Jira, và (sau này) trợ lý AI."""

import os
import json
import re
import time
import asyncio
import subprocess
import markdown
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urlencode

from fastapi import FastAPI, Request, Depends, Form, HTTPException
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

import service as svc
import service_jira as jsvc
import service_confluence as csvc
import service_docs as docsvc
import service_outapp as osvc
import browser_outapp as bosvc
import browser_freeze as bfsvc
import browser_recovery as brsvc
import browser_userquery as buqsvc
import browser_tpe as btpesvc
import service_quality_time_machine as qtmsvc
import service_teams as teamsvc
import service_gitlab as gitsvc
import service_test_data_factory as tdfsvc
import assistant
import llm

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
async def login_form(request: Request, next: str = "/kb"):
    if request.session.get("user"):
        return RedirectResponse(url=next or "/kb", status_code=302)
    return render(request, "login.html", next=next)


@app.post("/login")
async def login_submit(request: Request, username: str = Form(...), password: str = Form(...), next: str = Form("/kb")):
    if username == WEB_USER and password == WEB_PASSWORD:
        request.session["user"] = username
        return RedirectResponse(url=next or "/kb", status_code=302)
    flash(request, "Sai tài khoản hoặc mật khẩu.", "error")
    return RedirectResponse(url=f"/login?next={next}", status_code=302)


@app.get("/logout")
async def logout(request: Request):
    request.session.clear()
    return RedirectResponse(url="/login", status_code=302)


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


@app.get("/plans/new")
async def plan_new_form(request: Request, project_name: str = "", user: str = Depends(require_login)):
    return render(request, "plan_new.html", project_name=project_name)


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

@app.get("/plans/{plan_id}")
async def plan_detail(request: Request, plan_id: str, project_id: str = "", tab: str = "builds",
                       build_id: str = "", suite_id: str = "", user: str = Depends(require_login)):
    ctx = {"plan_id": plan_id, "plan_name": "", "project_id": project_id, "tab": tab,
           "build_id": build_id, "suite_id": suite_id, "builds": [], "suites": [],
           "all_suites": [], "cases": [], "report": None, "sync": None, "audit": None}
    try:
        plan = svc.get_plan(plan_id, project_id=project_id)
        if isinstance(plan, dict):
            ctx["plan_name"] = plan.get("name", "")
        if tab == "builds":
            ctx["builds"] = svc.list_builds(plan_id) or []
        elif tab == "cases":
            ctx["suites"] = svc.suites_tree(svc.list_suites(plan_id))
            ctx["all_suites"] = svc.project_suites_tree(project_id)
            raw = svc.list_cases(plan_id)
            cases = svc.flatten_cases(raw)
            cases = [c for c in cases if c.get("status") != "n"]
            if suite_id:
                suite_case_ids = svc.list_case_ids_for_suite(suite_id)
                cases = [c for c in cases if str(c["id"]) in suite_case_ids]
            if build_id:
                cases = [c for c in cases if c.get("build_id") == build_id]
            ctx["cases"] = cases
            ctx["builds"] = svc.list_builds(plan_id) or []
        elif tab == "report":
            ctx["builds"] = svc.list_builds(plan_id) or []
            ctx["report"] = svc.get_report(plan_id)
            if build_id:
                ctx["sync"] = svc.sync_report(plan_id, build_id)
            else:
                ctx["sync"] = svc.sync_report(plan_id)
        elif tab == "result":
            ctx["builds"] = svc.list_builds(plan_id) or []
        elif tab == "audit":
            ctx["audit"] = svc.audit_cicd(plan_id)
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

@app.post("/plans/{plan_id}/cases/add")
async def add_cases(request: Request, plan_id: str, project_id: str = Form(...),
                     suite_id: str = Form(...), version: str = Form(""),
                     user: str = Depends(require_login)):
    try:
        results = svc.add_cases_by_suite(plan_id, project_id, suite_id, version or None)
        flash(request, f"Đã thêm {len(results)} test case từ suite vào plan")
    except Exception as e:
        flash(request, f"Lỗi thêm test case: {e}", "error")
    return _back(plan_id, project_id, "cases")


@app.post("/plans/{plan_id}/cases/create")
async def create_case(request: Request, plan_id: str, project_id: str = Form(...),
                       suite_id: str = Form(...), name: str = Form(...),
                       summary: str = Form(""), preconditions: str = Form(""),
                       importance: str = Form("2"), execution_type: str = Form("1"),
                       steps_json: str = Form(""), user: str = Depends(require_login)):
    try:
        steps = json.loads(steps_json) if steps_json.strip() else []
        svc.create_case(suite_id, project_id, name, summary, steps, preconditions,
                         importance, execution_type)
        flash(request, f"Đã tạo test case: {name}")
    except Exception as e:
        flash(request, f"Lỗi tạo test case: {e}", "error")
    return _back(plan_id, project_id, "cases", suite_id=suite_id)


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
               'AND status not in ("Done","Closed","Live","Cancelled") ORDER BY updated DESC')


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


# ── Hỏi CE (Domain Knowledge Assistant) ───────────────────────────────────

def _title_used(title, used_labels):
    """So khớp lỏng: model có thể không copy y hệt label (bỏ tiền tố, thêm url...),
    nên chỉ cần tiêu đề xuất hiện như substring trong 1 trong các label đã khai báo."""
    title_l = title.lower()
    return any(title_l in lbl.lower() for lbl in used_labels)


def _ask_kb(question):
    context_blocks, confluence_pages = assistant.gather_context(question)
    answer, used_labels = llm.answer_question(question, context_blocks)

    if used_labels is None:
        # Model không tuân thủ format khai báo nguồn -> fallback hiển thị hết để không mất thông tin
        return answer, confluence_pages

    confluence_pages = [p for p in confluence_pages if _title_used(p["title"], used_labels)]
    return answer, confluence_pages


@app.get("/kb")
async def kb_ask(request: Request, q: str = "", user: str = Depends(require_login)):
    answer_html = None
    confluence_used = []
    if q:
        try:
            answer, confluence_used = await asyncio.to_thread(_ask_kb, q)
            answer_html = markdown.markdown(answer, extensions=["nl2br", "sane_lists", "fenced_code"])
        except llm.LLMError as e:
            flash(request, f"Lỗi hỏi đáp: {e}", "error")
    return render(request, "kb.html", section="kb", q=q, answer_html=answer_html,
                  confluence_used=confluence_used)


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
            checklist_html = markdown.markdown(checklist_raw, extensions=["nl2br", "sane_lists", "fenced_code"])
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
    return {"html": markdown.markdown(body, extensions=["nl2br", "sane_lists", "fenced_code"])}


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
        teams_status=teamsvc.status(),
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


@app.post("/quality-time-machine/sync-teams")
async def quality_time_machine_sync_teams(
    request: Request,
    issue_key: str = Form(""),
    context_id: str = Form(""),
    user: str = Depends(require_login),
):
    try:
        result = await asyncio.to_thread(teamsvc.sync_sources)
        flash(
            request,
            (
                f"Đã đồng bộ {result['saved']} CE bug signal từ "
                f"{len(result['sources'])} nguồn Teams được cho phép."
            ),
        )
    except teamsvc.TeamsEvidenceError as exc:
        flash(request, f"Không thể đồng bộ Teams: {exc}", "error")
    key = issue_key.strip().upper()
    return RedirectResponse(
        url=(
            f"/quality-time-machine{f'?key={key}' if key else ''}"
            + (f"{'&' if key else '?'}context_id={context_id}" if context_id else "")
        ),
        status_code=303,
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
        "title": "TPE - Thông tin giao dịch",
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
        "request_type_label": "Xác minh chính chủ",
        "request_type_enum": "IDENTITY_VERIFICATION",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Hoàn thành",
        # pre_condition không cần ở đây — TC-01 tự khai trong REGRESSION_CASES (dữ liệu đã verify
        # thật, không sinh từ scaffold như TC-02..07).
    },
    "TC-02": {
        "request_type_label": "Reset PIN",
        "request_type_enum": "RESET_PIN",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Hoàn thành",
        "pre_condition": "1 account Zalopay đã có sẵn, cần Reset PIN",
    },
    "TC-03": {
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
        "request_type_label": "Mở khóa tài khoản",
        "request_type_enum": "ACCOUNT_REGISTER",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Hoàn thành",
        "pre_condition": "1 account Zalopay đã có sẵn đang bị khoá, cần mở khoá tài khoản",
    },
    "TC-05": {
        "request_type_label": "Thanh lý số dư",  # verify thật 2026-07-30 — dropdown KHÔNG có chữ "ví"
        "request_type_enum": "LIQUIDATE_BALANCE",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Chờ Thanh lý số dư",
        "pre_condition": "1 account Zalopay đã có sẵn, cần thanh lý số dư ví — LƯU Ý: luồng thật có "
                          "thêm bước chọn 1 trong 3 phương án (Bank/Ví/Từ bỏ) mà automation hiện tại "
                          "CHƯA xử lý, xem docs/features/outapp_ticket.md mục A",
    },
    "TC-06": {
        "request_type_label": "Đóng tài khoản",
        "request_type_enum": "CLOSE_ACCOUNT",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Hoàn thành",
        "pre_condition": "1 account Zalopay đã có sẵn, cần đóng tài khoản",
    },
    "TC-07": {
        "request_type_label": "Trust Thẻ",  # verify thật 2026-07-30 — dropdown ghi "Trust Thẻ", không phải "Xác thực thẻ"
        "request_type_enum": "TRUST_CARD",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Hoàn thành",
        "pre_condition": "1 account Zalopay đã có sẵn, cần xác thực thẻ",
    },
}

# Config riêng từng TC cho Freeze Balance — TC-01 amount nhỏ (dương, trong balance), TC-02
# amount CỰC LỚN (chắc chắn vượt balance thật, dù balance thay đổi theo thời gian do "số dư
# sinh lời") để buộc tool tự chuyển sang "Phong toả âm" — xem browser_freeze.py's create_ticket().
FREEZE_TC_CONFIG = {
    "TC-01": {"amount": bfsvc.DEFAULT_AMOUNT},
    "TC-02": {"amount": "999999999999"},
}

# TC-01 điền description tay như cũ. TC-02 truyền trans_id + description=None để QUAN SÁT hành
# vi tự điền "Diễn giải" mà docs/features/money_recovery.md mô tả, không tự điền tay — xem
# browser_recovery.py create_request().
MONEY_RECOVERY_TC_CONFIG = {
    "TC-01": {"trans_id": None, "description": brsvc.DEFAULT_DESCRIPTION},
    "TC-02": {"trans_id": "123456789", "description": None},
}

# TC-01 tra theo ZALOPAY_ID (search_value=None → dùng chính user_id). TC-02 tra theo "Số giấy
# tờ" bằng giá trị "Thông tin định danh" đã đọc được từ TC-01 (040300018544) — verify search
# theo field KHÁC vẫn trả về đúng user đó. TC-03 tra 1 UserID không tồn tại — verify tool báo
# "không tìm thấy" gracefully, không crash.
USER_QUERY_TC_CONFIG = {
    "TC-01": {"info_type": "ZALOPAY_ID", "search_value": None, "expect_not_found": False},
    "TC-02": {"info_type": "Số giấy tờ", "search_value": "040300018544", "expect_not_found": False},
    "TC-03": {"info_type": "ZALOPAY_ID", "search_value": "999999999999999", "expect_not_found": True},
}

# TC-01 tra theo UserID (search_value=None → dùng chính user_id). TC-02 tra theo TransID bằng
# 1 TransID thật đã đọc được từ kết quả TC-01 — verify search theo field KHÁC vẫn ra đúng
# giao dịch/user đó (đối chiếu cột UserID của dòng kết quả == OUTAPP_TICKET_TEST_USER_ID).
TPE_TC_CONFIG = {
    "TC-01": {"info_type": "UserID", "search_value": None},
    "TC-02": {"info_type": "TransID", "search_value": "260730000001405"},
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
            "tc_id": "TC-05", "request_type": "Thanh lý số dư ví", "documented": True,
            "condition": "eKYC ghi ngày sinh DƯỚI 16 TUỔI + ví Zalopay có balance > 0.",
            "prep": "Dùng account đã eKYC với data dưới 16 tuổi, nạp ví > 0 qua giao dịch thật "
                    "(Confluence không có API set balance trực tiếp).",
            "qe_contact": "nhuvth",
        },
        {
            "tc_id": "TC-06", "request_type": "Đóng tài khoản", "documented": False,
            "condition": "Cột \"Test data\" trống trên Confluence. Verify thật 2026-07-30: dùng "
                         "CHUNG sub-flow \"Thanh lý số dư\" (3 lựa chọn Bank/Ví/Từ bỏ) trước khi "
                         "đóng — có thể cần điều kiện tương tự TC-05 (eKYC dưới 16 tuổi + balance) "
                         "nhưng chưa verify chắc.",
            "prep": "Chưa có hướng dẫn chuẩn bị chính thức.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-07", "request_type": "Trust Thẻ", "documented": False,
            "condition": "Cột \"Test data\" trống trên Confluence — chưa ghi nhận điều kiện cụ thể.",
            "prep": "Chưa có hướng dẫn chuẩn bị.",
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
    "user-query": [
        {
            "tc_id": "Case 1", "request_type": "User đa dạng KYC/lock/PIN status", "documented": True,
            "condition": "Cần vài user mẫu ở các KYC level, lock status, PIN status KHÁC NHAU để "
                         "verify hiển thị đúng cho từng trường hợp.",
            "prep": "Chưa có danh sách UID mẫu sẵn — cần tự tra/gom qua module Thông tin tài khoản "
                    "hoặc hỏi team QE có sẵn set UID mẫu theo từng trạng thái không.",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 2", "request_type": "User bị đánh dấu gian lận", "documented": True,
            "condition": "Cần 1 user đã được Risk Platform (Helios) đánh dấu fraud/blacklist.",
            "prep": "Chưa có hướng dẫn tự đánh dấu — cần phối hợp team Risk hoặc dùng chức năng "
                    "\"đánh dấu user gian lận\" ngay trên CXM Tool nếu có quyền.",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 3", "request_type": "NFC eKYC / Face Authen ticket chờ xử lý", "documented": True,
            "condition": "Cần sẵn ≥1 ticket NFC eKYC và ≥1 ticket Face Authentication ở trạng thái "
                         "chờ phê duyệt.",
            "prep": "Xem mục \"Set NFC scan/VNeID data\" trong Confluence Test Data Centralization "
                    "(User management, ID 6-8) để tạo data NFC không cần đi flow thật.",
            "qe_contact": "minh2",
        },
        {
            "tc_id": "Case 4", "request_type": "Snapshot lịch sử tài khoản", "documented": True,
            "condition": "Cần 1 user có NHIỀU lần thay đổi profile theo thời gian (để so sánh "
                         "snapshot tại các mốc khác nhau).",
            "prep": "Chưa có hướng dẫn tạo nhanh — cần chọn user có lịch sử thao tác lâu dài trên "
                    "hệ thống thật.",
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
    """test_data cho TC-02..07 — CHƯA verify thật (khác TC-01, xem REGRESSION_CASES bên dưới)."""
    return [
        {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (cấu hình trong .env)"},
        {"label": "Loại yêu cầu", "value": cfg["request_type_label"]},
        {"label": "Nguồn yêu cầu", "value": "Call"},
        {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)"},
        {"label": "Ảnh chứng từ (nếu form có ô upload)",
         "value": "~/Downloads/bank_test.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH) — chưa rõ loại này có "
                  "cần upload ảnh hay không, cần verify live"},
    ]


def _outapp_scaffold_test_steps(cfg):
    """test_steps cho TC-02..07 — khung sườn dùng chung modal/flow đã biết ở TC-01, nhưng để
    status "pending" (không có "actual") thay vì bịa kết quả pass/fail chưa từng chạy thật.
    Step vẫn gắn "key" đúng chuẩn create/submit/approve để 3 nút ①②③ tự điền actual/status khi
    chạy live, giống cơ chế của TC-01 (xem recomputeStatus() trong feature_detail.html)."""
    label = cfg["request_type_label"]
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
            "summary": "Hoàn thành flow Xác minh chính chủ ngẫu nhiên với 1 user",
            "highlight": "Xác minh chính chủ",
            "pre_condition": "1 account Zalopay đã có sẵn, cần xác minh là tài khoản chính chủ (theo yêu cầu Risk)",
            # Khớp đúng 4 field bắt buộc của modal "Tạo yêu cầu cung cấp chứng từ" (đã verify —
            # xem browser_outapp.py). UserId/SĐT lấy từ .env, Loại yêu cầu/Nguồn yêu cầu hardcode
            # trong create_ticket() vì TC-01 chỉ test đúng 1 luồng Xác minh chính chủ.
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (cấu hình trong .env)"},
                {"label": "Loại yêu cầu", "value": "Xác minh chính chủ"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)"},
                {"label": "Ảnh chứng từ (mọi ô upload)", "value": "~/Downloads/bank_test.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)"},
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
                    # ticket nếu chưa đăng nhập xong) — gộp key "create" để nút ① tự cập nhật cả
                    # step này, không thì Run all thành công thật vẫn không tự set được step 1,
                    # tổng không bao giờ lên "Pass" (bug phát hiện 2026-07-30).
                    "key": "create",
                },
                {
                    "step": "Vào Outapp - Quản lý chứng từ → bấm 'Tạo Link'",
                    "expected": "Modal 'Tạo yêu cầu cung cấp chứng từ' mở ra",
                    "actual": "Modal mở đúng, đủ 4 field UserId/Loại yêu cầu/Nguồn yêu cầu/SĐT nhận ZNS",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Điền modal: UserId, Loại yêu cầu = Xác minh chính chủ, Nguồn yêu cầu "
                            "(Call/Inapp/Chat), SĐT nhận ZNS — cả 4 field đều bắt buộc",
                    "expected": "Cả 4 field nhận giá trị hợp lệ, không báo lỗi validate",
                    "actual": "Điền đủ 4 field, không có lỗi validate",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Bấm 'Tạo'",
                    "expected": "Gọi thành công POST /ce/out-app-ticket-core/api/ticket/create, "
                                "ticket sinh ra với status 'Tạo mới'",
                    "actual": "Gọi API thành công, ticket sinh ra đúng status 'Tạo mới'",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Tìm lại ticket vừa tạo trong danh sách (đổi filter Trạng thái sang 'Tất "
                            "cả' vì mặc định ẩn 'Tạo mới'), bấm icon Copy trên dòng đó để lấy hash link",
                    "expected": "Tìm thấy đúng ticket vừa tạo, copy được hash link qua icon (link "
                                "KHÔNG hiện dạng text trong DOM)",
                    "actual": "Tìm thấy ticket, copy hash link qua clipboard thành công",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Mở hash link (không cần đăng nhập) — tự động, mở sẵn ở tab mới kế "
                            "bên tab CS Tool",
                    "expected": "Vào đúng trang /submit/web/identity-verification",
                    "actual": "Redirect đúng, không cần đăng nhập",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Mục 'Xác minh nguồn gốc số dư Ví': chọn 1 nguồn (Lịch sử giao dịch "
                            "ngân hàng) rồi upload 2 ảnh — dùng ảnh test thật tại "
                            "~/Downloads/bank_test.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)",
                    "expected": "Upload thành công, gọi POST .../api/outapp-ticket/upload-file, "
                                "verify qua network response (return_code == 1)",
                    "actual": "2/2 ảnh upload SUCCESS, verify qua network response thật (API chỉ "
                              "gửi request lúc bấm 'Tiếp tục' của cả mục, không phải ngay sau mỗi ảnh)",
                    "status": "pass",
                    "key": "submit",
                },
                {
                    "step": "Bấm 'Tiếp tục' → hiện thêm mục 'Cung cấp đầy đủ hình ảnh': 2 mặt "
                            "CCCD/VNEID + 1 ảnh chân dung rõ mặt cầm giấy tờ tuỳ thân (3 ảnh) — "
                            "dùng chung ảnh test tại ~/Downloads/bank_test.jpg cho cả 3 ô",
                    "expected": "Hiện đúng 3 ô upload (2 mặt CCCD + 1 chân dung), upload verify "
                                "qua network response",
                    "actual": "Hiện đúng 3 ô, cả 3 ảnh upload SUCCESS — ảnh bank_test.jpg dùng chung "
                              "cho cả CCCD/chân dung vẫn được hệ thống chấp nhận",
                    "status": "pass",
                    "key": "submit",
                },
                {
                    "step": "Bấm 'Tiếp tục' lần 2 (submit cuối)",
                    "expected": "Ticket chuyển sang status 'Chờ xử lý'",
                    "actual": "Ticket chuyển đúng sang 'Chờ xử lý' (verify qua tìm lại ticket theo "
                              "ticket_id trên CS Tool)",
                    "status": "pass",
                    "key": "submit",
                },
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' trên dòng ticket (mở tab chi tiết riêng) → "
                            "bấm 'Chấp thuận' → xác nhận 'Đồng ý' ở dialog",
                    "expected": "Xử lý thành công, không báo lỗi",
                    "actual": "Toast 'Thành công', lịch sử ticket ghi nhận UPDATE_STATUS → "
                              "RS_APPROVED",
                    "status": "pass",
                    "key": "approve",
                },
                {
                    "step": "Kiểm tra ticket chuyển sang status 'Hoàn thành' và user nhận được ZMS qua SĐT",
                    "expected": "Status 'Hoàn thành', ZMS gửi đúng cho user qua SĐT",
                    "actual": "Trạng thái trên trang chi tiết ticket hiện đúng 'Hoàn thành'. Chưa "
                              "verify được phần ZMS (không có quyền truy cập SMS thật của SĐT test).",
                    "status": "pass",
                    "key": "approve",
                },
            ],
            # Case duy nhất gọi API thật (owl-out-app-ticket-core) thay vì demo Math.random() —
            # xem browser_outapp.py/service_outapp.py.
            "automated": True,
        },
        {
            "id": "TC-02",
            "summary": "Hoàn thành flow Reset PIN ngẫu nhiên với 1 user",
            "highlight": "Reset PIN",
            "pre_condition": "1 account Zalopay đã có sẵn, cần Reset PIN",
            # Verify thật 2026-07-30 (ticket 9271785399614924) — cùng modal/luồng với TC-01, chỉ
            # đổi Loại yêu cầu. Phát hiện quan trọng: bước "Xác minh nguồn gốc số dư Ví" ở đầu
            # submit chứng từ là màn hình CHUNG cho mọi request type, KHÔNG riêng gì Xác minh
            # chính chủ như suy đoán ban đầu khi viết OUTAPP_TC_CONFIG — xem browser_outapp.py.
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (cấu hình trong .env)"},
                {"label": "Loại yêu cầu", "value": "Reset PIN"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)"},
                {"label": "Ảnh chứng từ (mọi ô upload)", "value": "~/Downloads/bank_test.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)"},
            ],
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (session còn hiệu lực từ lần đăng nhập trước, không "
                            "cần xác thực lại)",
                    "expected": "Đăng nhập thành công, vào được màn hình Out-App Ticket (nút 'Tạo Link' hiển thị)",
                    "actual": "Session còn hiệu lực, vào thẳng màn hình Out-App Ticket",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Vào Outapp - Quản lý chứng từ → bấm 'Tạo Link'",
                    "expected": "Modal 'Tạo yêu cầu cung cấp chứng từ' mở ra",
                    "actual": "Modal mở đúng, đủ 4 field UserId/Loại yêu cầu/Nguồn yêu cầu/SĐT nhận ZNS",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Điền modal: UserId, Loại yêu cầu = Reset PIN, Nguồn yêu cầu (Call/Inapp/"
                            "Chat), SĐT nhận ZNS — cả 4 field đều bắt buộc",
                    "expected": "Cả 4 field nhận giá trị hợp lệ, không báo lỗi validate",
                    "actual": "Điền đủ 4 field, không có lỗi validate — option 'Reset PIN' khớp đúng "
                              "text trong dropdown 'Loại yêu cầu'",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Bấm 'Tạo'",
                    "expected": "Gọi thành công POST .../api/ticket/create, ticket sinh ra với status 'Tạo mới'",
                    "actual": "Gọi API thành công, ticket 9271785399614924 sinh ra đúng status 'Tạo mới'",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Lấy ticket_id/hash_link trực tiếp từ response API tạo ticket, tự mở hash "
                            "link ở tab mới kế bên tab CS Tool",
                    "expected": "Mở hash link thành công, không cần đăng nhập",
                    "actual": "Redirect đúng vào trang submit chứng từ, không cần đăng nhập",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Mục 'Xác minh nguồn gốc số dư Ví': chọn 1 nguồn (Lịch sử giao dịch ngân "
                            "hàng) rồi upload 2 ảnh — dùng ảnh test thật tại ~/Downloads/bank_test.jpg",
                    "expected": "Upload thành công, verify qua network response upload-file (return_code == 1)",
                    "actual": "2/2 ảnh upload SUCCESS, verify qua network response thật",
                    "status": "pass",
                    "key": "submit",
                },
                {
                    "step": "Bấm 'Tiếp tục' → hiện thêm mục CCCD/VNEID 2 mặt + 1 ảnh chân dung (3 ảnh) "
                            "— dùng chung ảnh test cho cả 3 ô",
                    "expected": "Hiện đúng 3 ô upload, cả 3 ảnh verify qua network response thành công",
                    "actual": "Hiện đúng 3 ô, cả 3 ảnh upload SUCCESS — cấu trúc 2+3 ảnh giống hệt TC-01",
                    "status": "pass",
                    "key": "submit",
                },
                {
                    "step": "Bấm 'Tiếp tục' lần 2 (submit cuối)",
                    "expected": "Ticket chuyển sang status 'Chờ xử lý'",
                    "actual": "Ticket chuyển đúng sang 'Chờ xử lý'",
                    "status": "pass",
                    "key": "submit",
                },
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' trên dòng ticket (mở tab chi tiết riêng) → verify "
                            "Loại yêu cầu/Trạng thái/Chứng từ → bấm 'Chấp thuận' → xác nhận 'Đồng ý'",
                    "expected": "Verify đúng Loại yêu cầu 'Reset PIN', Trạng thái 'Chờ xử lý', có "
                                "chứng từ đã nộp — xử lý thành công",
                    "actual": "Verify khớp cả 3 điều kiện, bình luận 'Oke' lưu thành công qua API, "
                              "'Chấp thuận' + 'Đồng ý' xử lý không lỗi",
                    "status": "pass",
                    "key": "approve",
                },
                {
                    "step": "Kiểm tra ticket chuyển sang status 'Hoàn thành' (không gọi API riêng, "
                            "giống Xác minh chính chủ theo docs)",
                    "expected": "Status 'Hoàn thành'",
                    "actual": "Trạng thái trên trang chi tiết ticket hiện đúng 'Hoàn thành'",
                    "status": "pass",
                    "key": "approve",
                },
            ],
            "automated": True,
        },
        {
            "id": "TC-03",
            "summary": "Hoàn thành flow Tái sử dụng số điện thoại ngẫu nhiên với 1 user",
            "highlight": "Tái sử dụng số điện thoại",
            "pre_condition": "1 account Zalopay đã có sẵn, cần tái sử dụng số điện thoại đã đổi",
            # Verify thật 2026-07-30 (ticket 2731785401142720). Khác TC-01/02: KHÔNG có bước
            # "Xác minh nguồn gốc số dư Ví" — vào thẳng 1 giai đoạn duy nhất 4 ảnh, và có THÊM 1
            # field text "Số điện thoại cần đăng ký Zalopay" bắt buộc mà TC-01/02 không có (xem
            # _fill_extra_text_fields() trong browser_outapp.py) — xác nhận mỗi request type có
            # bộ giấy tờ/field khác nhau thật, đúng lý do submit_documents() được thiết kế tự dò
            # DOM thay vì hard-code.
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (cấu hình trong .env)"},
                {"label": "Loại yêu cầu", "value": "Tái sử dụng số điện thoại"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)"},
                {"label": "Số điện thoại cần đăng ký Zalopay", "value": "OUTAPP_TICKET_TEST_NEW_PHONE (mặc định 0909000111 nếu chưa set trong .env)"},
                {"label": "Ảnh chứng từ (4 ô: CCCD 2 mặt + chân dung + SIM/thuê bao)", "value": "~/Downloads/bank_test.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)"},
            ],
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (session còn hiệu lực từ lần đăng nhập trước)",
                    "expected": "Đăng nhập thành công, vào được màn hình Out-App Ticket (nút 'Tạo Link' hiển thị)",
                    "actual": "Session còn hiệu lực, vào thẳng màn hình Out-App Ticket",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Vào Outapp - Quản lý chứng từ → bấm 'Tạo Link'",
                    "expected": "Modal 'Tạo yêu cầu cung cấp chứng từ' mở ra",
                    "actual": "Modal mở đúng, đủ 4 field UserId/Loại yêu cầu/Nguồn yêu cầu/SĐT nhận ZNS",
                    "status": "pass",
                    "key": "create",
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
                    "key": "create",
                },
                {
                    "step": "Bấm 'Tạo'",
                    "expected": "Gọi thành công POST .../api/ticket/create, ticket sinh ra với status 'Tạo mới'",
                    "actual": "Gọi API thành công, ticket 2731785401142720 sinh ra đúng status 'Tạo mới'",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Lấy ticket_id/hash_link trực tiếp từ response API tạo ticket, tự mở hash "
                            "link ở tab mới kế bên tab CS Tool",
                    "expected": "Mở hash link thành công, không cần đăng nhập",
                    "actual": "Redirect đúng vào trang submit chứng từ, không cần đăng nhập",
                    "status": "pass",
                    "key": "create",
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
                    "key": "submit",
                },
                {
                    "step": "Bấm 'Tiếp tục' (submit cuối)",
                    "expected": "Ticket chuyển sang status 'Chờ xử lý'",
                    "actual": "Ticket chuyển đúng sang 'Chờ xử lý'",
                    "status": "pass",
                    "key": "submit",
                },
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' trên dòng ticket (mở tab chi tiết riêng) → verify "
                            "Loại yêu cầu/Trạng thái/Chứng từ → bấm 'Chấp thuận' → xác nhận 'Đồng ý'",
                    "expected": "Verify đúng Loại yêu cầu 'Tái sử dụng số điện thoại', Trạng thái 'Chờ "
                                "xử lý', có chứng từ đã nộp — xử lý thành công",
                    "actual": "Verify khớp cả 3 điều kiện, bình luận 'Oke' lưu thành công qua API, "
                              "'Chấp thuận' + 'Đồng ý' xử lý không lỗi",
                    "status": "pass",
                    "key": "approve",
                },
                {
                    "step": "Kiểm tra ticket chuyển sang status 'Hoàn thành'",
                    "expected": "Status 'Hoàn thành'",
                    "actual": "Trạng thái trên trang chi tiết ticket hiện đúng 'Hoàn thành'",
                    "status": "pass",
                    "key": "approve",
                },
            ],
            "automated": True,
        },
        {
            "id": "TC-04",
            "summary": "Hoàn thành flow Mở khóa tài khoản ngẫu nhiên với 1 user",
            "highlight": "Mở khóa tài khoản",
            "pre_condition": "1 account Zalopay ĐANG BỊ KHOÁ — LƯU Ý: OUTAPP_TICKET_TEST_USER_ID hiện "
                              "tại KHÔNG ở trạng thái bị khoá (dùng chung cho mọi TC khác nên phải ở "
                              "trạng thái hoạt động bình thường), nên ③ sẽ luôn fail cho tới khi có 1 "
                              "test user riêng đang bị khoá thật — xem step cuối bên dưới.",
            # Verify thật 2026-07-30 (ticket 10901785401356247). ①② chạy đúng, cấu trúc giống
            # TC-01/02 (2 giai đoạn 2+3 ảnh). ③ mở tab chi tiết, verify Loại yêu cầu/Trạng thái/
            # Chứng từ đều đúng, bình luận 'Oke' lưu thành công, NHƯNG bấm 'Chấp thuận' → backend
            # trả toast "Thất bại — Unlock account fail" — đây là lỗi NGHIỆP VỤ THẬT (không unlock
            # được 1 account đang không bị khoá), không phải bug automation. Ticket vẫn kẹt ở
            # "Chờ xử lý" sau khi duyệt.
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (cấu hình trong .env) — cần đang bị khoá để ③ pass thật"},
                {"label": "Loại yêu cầu", "value": "Mở khóa tài khoản"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)"},
                {"label": "Ảnh chứng từ (2+3 ô, giống TC-01/02)", "value": "~/Downloads/bank_test.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)"},
            ],
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (session còn hiệu lực) → 'Tạo Link' → điền modal "
                            "Loại yêu cầu = Mở khóa tài khoản → bấm 'Tạo'",
                    "expected": "Ticket sinh ra đúng status 'Tạo mới'",
                    "actual": "Ticket 10901785401356247 sinh ra đúng status 'Tạo mới' — option 'Mở "
                              "khóa tài khoản' khớp đúng text trong dropdown 'Loại yêu cầu'",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Submit chứng từ qua hash link: 'Xác minh nguồn gốc số dư Ví' (2 ảnh) → "
                            "'Tiếp tục' → CCCD 2 mặt + chân dung (3 ảnh) → 'Tiếp tục' (submit cuối)",
                    "expected": "Cả 5 ảnh upload SUCCESS, ticket chuyển 'Chờ xử lý'",
                    "actual": "5/5 ảnh upload SUCCESS (2 giai đoạn, giống cấu trúc TC-01/02), ticket "
                              "chuyển đúng 'Chờ xử lý'",
                    "status": "pass",
                    "key": "submit",
                },
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' → verify Loại yêu cầu/Trạng thái/Chứng từ → "
                            "bình luận 'Oke' → bấm 'Chấp thuận' → xác nhận 'Đồng ý'",
                    "expected": "Verify đúng cả 3 điều kiện, bình luận lưu thành công, xử lý duyệt "
                                "không lỗi",
                    "actual": "Verify khớp cả 3 điều kiện, bình luận 'Oke' lưu thành công qua API. "
                              "Bấm 'Chấp thuận' + 'Đồng ý' KHÔNG lỗi ở phía automation, nhưng backend "
                              "trả toast 'Thất bại — Unlock account fail'",
                    "status": "fail",
                    "key": "approve",
                },
                {
                    "step": "Kiểm tra ticket chuyển sang status 'Hoàn thành'",
                    "expected": "Status 'Hoàn thành'",
                    "actual": "Ticket vẫn kẹt ở 'Chờ xử lý' — KHÔNG unlock được vì "
                              "OUTAPP_TICKET_TEST_USER_ID hiện không ở trạng thái bị khoá. Cần 1 "
                              "user test riêng đang bị khoá thật để verify hết được bước này.",
                    "status": "fail",
                    "key": "approve",
                },
            ],
            "automated": True,
        },
        # TC-05..07: khung tự động hoá cho 3 request type còn lại, dùng CHUNG code đã verify của
        # TC-01/02/03/04 (create_ticket()/submit_documents()/approve_ticket() nhận tham số qua
        # OUTAPP_TC_CONFIG) — nhưng CHƯA từng chạy live nên test_steps để "pending", không bịa
        # "actual"/"pass". Chạy thật qua ①②③ trên UI để lấy actual/status thật, rồi sửa lại
        # OUTAPP_TC_CONFIG/selector trong browser_outapp.py theo DOM/hành vi thật phát hiện được.
        *[
            {
                "id": tc_id,
                "summary": f"Hoàn thành flow {OUTAPP_TC_CONFIG[tc_id]['request_type_label']} "
                           f"ngẫu nhiên với 1 user",
                "highlight": OUTAPP_TC_CONFIG[tc_id]["request_type_label"],
                "pre_condition": OUTAPP_TC_CONFIG[tc_id]["pre_condition"],
                "test_data": _outapp_scaffold_test_data(OUTAPP_TC_CONFIG[tc_id]),
                "test_steps": _outapp_scaffold_test_steps(OUTAPP_TC_CONFIG[tc_id]),
                "automated": True,
            }
            for tc_id in ["TC-05", "TC-06", "TC-07"]
        ],
    ],
    "freeze-balance": [
        {
            "id": "TC-01",
            "summary": "Tạo ticket phong tỏa đơn lẻ thành công cho 1 user ngẫu nhiên (phong tỏa dương)",
            "highlight": "phong tỏa đơn lẻ",
            "pre_condition": "1 account Zalopay đã có sẵn, balance ví > số tiền dự kiến phong tỏa "
                              "(để tool tự chọn \"Chỉ phong toả số dư ví\" — xem tab Data Test)",
            # Khác Out-App Ticket: đây là luồng 1 tác nhân (CS tự điền form, không có hash link
            # cho user ngoài submit) nên chỉ có 1 hành động chính, không tách ①②③.
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)"},
                {"label": "Số dư ví / ZasID", "value": "Tool tự động lấy sau khi điền UserId (readonly)"},
                {"label": "Số tiền đóng băng", "value": "FREEZE_BALANCE_TEST_AMOUNT (mặc định 1.000đ)"},
                {"label": "Đóng băng trong (ngày)", "value": "FREEZE_BALANCE_TEST_DAYS (mặc định 30)"},
                {"label": "Loại phong toả", "value": "Tool tự chọn theo balance vs số tiền (không tự chọn tay)"},
                {"label": "Loại yêu cầu / Nguồn tiếp nhận / Lý do", "value": "Chọn theo index (mặc định index 1) — 3 field verify thật đều load cùng 1 danh sách option"},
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
                    "key": "run",
                },
                {
                    "step": "Bấm 'Tạo yêu cầu' → điền UserID → Tab ra để tool tự lấy Số dư ví/ZasID",
                    "expected": "Số dư ví và ZasID tự hiển thị đúng, không phải điền tay",
                    "actual": "Tự lấy đúng ZasID 725149925815795718 và số dư ví hiện tại",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Điền Số tiền đóng băng (1.000đ), Đóng băng trong (ngày), chọn Loại yêu "
                            "cầu/Nguồn tiếp nhận/Lý do (theo index — 3 field load cùng 1 danh sách "
                            "option), bấm 'Tạo'",
                    "expected": "Gọi thành công API tạo ticket phong tỏa, không báo lỗi validate",
                    "actual": "Gọi API thành công, response error_dto=null, blockade_dto.amount=1000",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Kiểm tra ticket vừa tạo — trạng thái đúng theo Loại phong toả đã chọn",
                    "expected": "Ticket xuất hiện trong danh sách với Request ID/ZasID/UserID khớp",
                    "actual": "Request ID 26073022541809350000 trả về đúng trong response tạo ticket",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-02",
            "summary": "Tạo ticket phong tỏa đơn lẻ thành công cho 1 user ngẫu nhiên (phong tỏa âm)",
            "highlight": "phong tỏa âm",
            "pre_condition": "Không cần điều kiện đặc biệt — dùng số tiền phong tỏa CỰC LỚN "
                              "(999,999,999,999đ) để chắc chắn vượt balance thật của user, buộc "
                              "tool tự chuyển sang \"Phong toả âm\"",
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)"},
                {"label": "Số tiền đóng băng", "value": "999,999,999,999đ (cố định trong FREEZE_TC_CONFIG, vượt xa balance thật)"},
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
                    "key": "run",
                },
                {
                    "step": "Bấm 'Tạo yêu cầu' → điền UserID → điền Số tiền đóng băng CỰC LỚN "
                            "(vượt balance thật) → đọc lại 'Loại phong toả'",
                    "expected": "Tool tự chuyển 'Loại phong toả' sang 'Phong toả âm' (khác nhánh "
                                "dương ở TC-01)",
                    "actual": "Đọc lại đúng 'Phong toả âm' (sau khi fix bug antd giữ span giá trị "
                              "cũ trong DOM)",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Điền Loại yêu cầu/Nguồn tiếp nhận/Lý do, bấm 'Tạo'",
                    "expected": "Gọi thành công API tạo ticket phong tỏa âm, không báo lỗi validate",
                    "actual": "Gọi API thành công, response error_dto=null, request_id "
                              "26073112555009350000",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
    ],
    "money-recovery": [
        {
            "id": "TC-01",
            "summary": "Tạo yêu cầu thu hồi tiền đơn lẻ thành công cho 1 user ngẫu nhiên",
            "highlight": "yêu cầu thu hồi",
            "pre_condition": "1 account Zalopay đã có sẵn — không yêu cầu điều kiện đặc biệt để "
                              "TẠO yêu cầu (khác lúc duyệt, cần balance đủ/thiếu tuỳ case — xem "
                              "tab Data Test)",
            # Chỉ tự động hoá bước TẠO yêu cầu (status INIT) — quy trình phê duyệt đa cấp
            # (trưởng bộ phận → ... → CEO) cần nhiều role khác nhau, không tự động hoá được.
            "test_data": [
                {"label": "UserId cần thu hồi", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)"},
                {"label": "UserId nhận tiền", "value": "Tool tự điền sẵn, field bị disable (không cần/không thể điền tay)"},
                {"label": "Loại yêu cầu", "value": "Chọn theo index (mặc định index 3 = \"Xử lý giao dịch lỗi do nội bộ\")"},
                {"label": "Bộ phận tạo yêu cầu", "value": "MONEY_RECOVERY_TEST_DEPARTMENT (mặc định \"CE\")"},
                {"label": "Số tiền thu hồi", "value": "MONEY_RECOVERY_TEST_AMOUNT (mặc định 1.000đ)"},
                {"label": "Chứng từ đính kèm", "value": "~/Downloads/bank_test.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH, dùng chung ảnh test) — field bắt buộc"},
            ],
            # Verify thật 2026-07-31 (ticket id 9972) — pass ngay lần chạy đầu tiên, không gặp bug
            # nào (khác Freeze Balance, nhờ áp dụng luôn 2 bài học: loại panel dropdown antd ẩn +
            # exact=True cho nút submit). "User ID nhận tiền" tự điền sẵn "181203000001502"
            # (field disabled, verify khớp DOM lúc dò), file chứng từ upload thành công qua
            # owl-storage (evidence_files trả về đúng tên/size file thật).
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (dùng chung session với Out-App Ticket/Freeze Balance, cùng SSO)",
                    "expected": "Vào được màn hình Phong toả & Thu hồi → Thu hồi",
                    "actual": "Vào đúng màn hình, session còn hiệu lực",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Bấm 'Tạo yêu cầu' → chọn Loại yêu cầu, điền Bộ phận tạo yêu cầu, "
                            "UserID cần thu hồi, Số tiền thu hồi",
                    "expected": "Điền đủ field bắt buộc, không báo lỗi validate",
                    "actual": "Điền đủ, 'User ID nhận tiền' tự động điền sẵn 181203000001502 "
                              "(field disabled, không cần điền tay)",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Upload Chứng từ đính kèm (bắt buộc) + Mô tả chi tiết giao dịch, bấm "
                            "'Tạo mới'",
                    "expected": "Gọi thành công API tạo yêu cầu, ticket sinh ra ở status 'INIT'",
                    "actual": "Ticket id 9972 tạo thành công, current_status='Khởi tạo yêu cầu', "
                              "current_step=1, current_approve_by='CREATOR', evidence_files trả "
                              "đúng tên file bank_test.jpg đã upload",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-02",
            "summary": "Kiểm tra hành vi tự điền \"Diễn giải\" khi có TransID cho 1 giao dịch ngẫu nhiên",
            "highlight": "tự điền Diễn giải",
            "pre_condition": "Không cần điều kiện đặc biệt — verify hành vi UI thuần, không phụ "
                              "thuộc TransID có thật tồn tại hay không",
            "test_data": [
                {"label": "TransID", "value": "123456789 (giá trị bất kỳ — chỉ để kiểm tra UI, không cần giao dịch thật)"},
                {"label": "Mô tả chi tiết giao dịch", "value": "KHÔNG tự điền tay — để quan sát tool tự điền gì (nếu có)"},
            ],
            # Verify thật 2026-07-31 — PHÁT HIỆN QUAN TRỌNG khác doc gốc: field TransID trong
            # modal "Tạo yêu cầu" ĐƠN LẺ mặc định bị DISABLED (không cho điền), nên hành vi tự
            # điền "Diễn giải" mà docs/features/money_recovery.md mô tả (mục A2: "Diễn giải mặc
            # định điền 'Thu hồi cho giao dịch {transid}'") KHÔNG quan sát được ở luồng này — có
            # thể doc đang mô tả 1 luồng/version UI khác (VD bulk, hoặc màn hình tạo từ 1 giao
            # dịch có sẵn), cần hỏi lại team hoặc dò thêm trước khi sửa doc.
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (dùng chung session) → bấm 'Tạo yêu cầu' → kiểm "
                            "tra field TransID có điền được không",
                    "expected": "Theo docs: điền được TransID, field 'Mô tả chi tiết giao dịch' "
                                "tự điền 'Thu hồi cho giao dịch {transid}'",
                    "actual": "Field TransID mặc định DISABLED trong modal đơn lẻ — không điền "
                              "được, khác hẳn mô tả trong docs",
                    "status": "fail",
                    "key": "run",
                },
                {
                    "step": "Do TransID không điền được, tự điền fallback vào 'Mô tả chi tiết "
                            "giao dịch' để không bị chặn submit (field bắt buộc), bấm 'Tạo mới'",
                    "expected": "Ticket vẫn tạo thành công dù không test được hành vi auto-fill",
                    "actual": "Ticket id 9973 tạo thành công, reason lưu đúng giá trị fallback "
                              "đã điền tay",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
    ],
    "user-query": [
        {
            "id": "TC-01",
            "summary": "Tra cứu profile cơ bản thành công theo ZALOPAY_ID cho 1 user ngẫu nhiên",
            "highlight": "tra cứu profile",
            "pre_condition": "1 account Zalopay đã có sẵn — không cần điều kiện đặc biệt, đây là "
                              "hành động ĐỌC thuần, không có side effect",
            # Khác Freeze Balance/Money Recovery: đây là hành động đọc, rủi ro thấp nhất trong
            # các TC đã tự động hoá.
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)"},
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
                    "key": "run",
                },
                {
                    "step": "Chọn Loại thông tin = ZALOPAY_ID, điền UserID, bấm 'Tìm kiếm'",
                    "expected": "Trả về đúng card 'Thông tin khách hàng' của user cần tra",
                    "actual": "Card trả về đúng UserID 250505000000976, tên TRẦN THỊ TRANG",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Kiểm tra field UserID trong kết quả khớp đúng giá trị đã tra cứu",
                    "expected": "UserID trong kết quả == UserID đã nhập",
                    "actual": "Khớp đúng, đồng thời 'Số dư bị phong toả' = 1.000đ khớp với ticket "
                              "phong tỏa đã tạo ở TC-01 Freeze Balance — dữ liệu nhất quán",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-02",
            "summary": "Tra cứu profile thành công theo \"Số giấy tờ\" cho 1 user ngẫu nhiên",
            "highlight": "Số giấy tờ",
            "pre_condition": "Cần biết trước số giấy tờ (CCCD/VNeID) của user test — lấy từ field "
                              "\"Thông tin định danh\" trong kết quả TC-01",
            "test_data": [
                {"label": "Số giấy tờ", "value": "040300018544 (lấy từ field \"Thông tin định danh\" của TC-01)"},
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
                    "key": "run",
                },
                {
                    "step": "Kiểm tra UserID trong kết quả khớp đúng OUTAPP_TICKET_TEST_USER_ID",
                    "expected": "UserID == OUTAPP_TICKET_TEST_USER_ID, xác nhận search theo field "
                                "khác vẫn ra đúng user",
                    "actual": "UserID dòng bảng khớp đúng 250505000000976",
                    "status": "pass",
                    "key": "run",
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
                {"label": "UserId", "value": "999999999999999 (giá trị giả, không tồn tại thật)"},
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
    ],
    "tpe-transaction": [
        {
            "id": "TC-01",
            "summary": "Tra cứu giao dịch thành công theo UserID cho 1 user ngẫu nhiên",
            "highlight": "tra cứu giao dịch",
            "pre_condition": "1 account Zalopay đã có sẵn LỊCH SỬ GIAO DỊCH trong khoảng thời "
                              "gian filter mặc định (30 ngày gần nhất) — nếu không sẽ báo "
                              "'không tìm thấy giao dịch'",
            # Cùng nhóm với Thông tin tài khoản: hành động ĐỌC thuần, không có side effect.
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)"},
                {"label": "Loại thông tin", "value": "UserID (TPE_TEST_INFO_TYPE, 1 trong 9 option thật: TransID/UserID/AppUser/AppTransID/Phone number/RefTransID/Phone (Cổng)/Email (Cổng)/Description)"},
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
                    "key": "run",
                },
                {
                    "step": "Chọn Loại thông tin = UserID, điền UserID, bấm 'Tìm kiếm'",
                    "expected": "Trả về bảng kết quả giao dịch của user cần tra",
                    "actual": "Trả về 20 dòng giao dịch, tất cả đúng userID đã tra cứu",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Kiểm tra dòng đầu tiên trong kết quả khớp đúng UserID đã tra cứu",
                    "expected": "Cột userID của dòng đầu == UserID đã nhập",
                    "actual": "Khớp đúng, trạng thái giao dịch dòng đầu '1 - SUCCESS'",
                    "status": "pass",
                    "key": "run",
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
                {"label": "TransID", "value": "260730000001405 (lấy từ cột \"Mã giao dịch\" của TC-01)"},
                {"label": "Loại thông tin", "value": "TransID (khác UserID ở TC-01)"},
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
                    "key": "run",
                },
                {
                    "step": "Kiểm tra cột userID của giao dịch tìm được khớp "
                            "OUTAPP_TICKET_TEST_USER_ID",
                    "expected": "userID == OUTAPP_TICKET_TEST_USER_ID, xác nhận search theo "
                                "field khác vẫn ra đúng user/giao dịch ở TC-01",
                    "actual": "Khớp đúng 250505000000976, cùng dữ liệu giao dịch với TC-01",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
    ],
    # Inapp (submit-ticket/chatbot/livechat) — CHƯA có automation thật (chưa setup Appium/mobile
    # driver), nên các TC dưới đây CHỈ là placeholder giữ đúng format hiển thị của CSTool
    # (test_data/test_steps dạng dict, bảng step riêng từng dòng) để dễ chuyển sang automation
    # thật sau — KHÔNG có key "automated" nên nút "▶ Run" chỉ gọi runTestCase() mô phỏng
    # Math.random() (giả lập từng dòng step), không tạo execution evidence thật. Nội dung step
    # lấy từ checklist "Regression test" có sẵn trong docs/features/{submit_ticket,chatbot,
    # livechat}.md, chưa verify qua app mobile thật.
    "submit-ticket": [
        {
            "id": "TC-01",
            "summary": "Tạo ticket hỗ trợ cơ bản từ app — verify status NEW và mirror Freshdesk",
            "highlight": "mirror Freshdesk",
            "pre_condition": "1 account Zalopay đã đăng nhập trong app, có 1 giao dịch/transID "
                              "dùng để gắn vào ticket hỗ trợ",
            "test_data": [
                {"label": "Loại vấn đề", "value": "1 issue bất kỳ trong /support/issues"},
                {"label": "TransID", "value": "1 giao dịch thật của user test"},
            ],
            "test_steps": [
                {
                    "step": "Từ app, chọn loại vấn đề + transID liên quan, gửi tạo ticket "
                            "(create-support-ticket)",
                    "expected": "Ticket được tạo với status NEW(0)",
                    "status": "pending",
                },
                {
                    "step": "Kiểm tra ticket vừa tạo đã mirror sang Freshdesk",
                    "expected": "Ticket xuất hiện đúng trên Freshdesk, đồng bộ userID/transID/"
                                "description",
                    "status": "pending",
                },
            ],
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
            "id": "TC-01",
            "summary": "User chọn 1 key có sẵn — verify trả đúng response đã cấu hình",
            "highlight": "key có sẵn",
            "pre_condition": "Đã có sẵn ít nhất 1 key/response được publish trên CXM Tool",
            "test_data": [
                {"label": "Key", "value": "1 key đã publish sẵn"},
            ],
            "test_steps": [
                {
                    "step": "Từ chatbot trong app, chọn 1 key có sẵn",
                    "expected": "Trả đúng response đã cấu hình (đúng loại, đúng nội dung, đúng "
                                "thứ tự order)",
                    "status": "pending",
                },
            ],
        },
        {
            "id": "TC-02",
            "summary": "AI Assistant Toro trả lời đúng ngữ cảnh cho câu hỏi tự nhiên (semantic search)",
            "highlight": "semantic search",
            "pre_condition": "Không cần điều kiện đặc biệt — hỏi 1 câu tự nhiên không khớp key cứng",
            "test_data": [
                {"label": "Câu hỏi", "value": "1 câu hỏi tự nhiên, không khớp key/response có sẵn"},
            ],
            "test_steps": [
                {
                    "step": "Khởi tạo conversation với Toro, gửi câu hỏi tự nhiên",
                    "expected": "AI trả lời đúng ngữ cảnh (qua search-keys-by-query), không chỉ "
                                "khớp từ khóa chính xác",
                    "status": "pending",
                },
                {
                    "step": "Rate câu trả lời (like/dislike)",
                    "expected": "Ghi đúng vào bảng ratings (riêng, không lẫn với rating "
                                "key/response MESSAGE)",
                    "status": "pending",
                },
            ],
        },
        {
            "id": "TC-03",
            "summary": "OCR ảnh giao dịch (Toro Vision) — verify rate limit 3 req/60s/user",
            "highlight": "rate limit 3 req/60s",
            "pre_condition": "1 ảnh giao dịch (screenshot) hợp lệ dùng làm input cho extract-trans",
            "test_data": [
                {"label": "Ảnh", "value": "1 screenshot giao dịch hợp lệ"},
                {"label": "Số request liên tiếp", "value": "4 request trong 60 giây, cùng 1 user"},
            ],
            "test_steps": [
                {
                    "step": "Gửi liên tiếp 4 request extract-trans trong vòng 60 giây, cùng 1 user",
                    "expected": "3 request đầu xử lý bình thường, request thứ 4 bị chặn "
                                "(429 hoặc tương đương)",
                    "status": "pending",
                },
            ],
        },
    ],
    "livechat": [
        {
            "id": "TC-01",
            "summary": "Vào hàng đợi đúng thứ tự FIFO, chuyển sang Ongoing đúng user đầu hàng",
            "highlight": "hàng đợi",
            "pre_condition": "Có ít nhất 2 user cùng vào hàng đợi Livechat để verify thứ tự FIFO",
            "test_data": [
                {"label": "Số user vào hàng đợi", "value": "2 user liên tiếp"},
            ],
            "test_steps": [
                {
                    "step": "2 user liên tiếp vào hàng đợi Livechat",
                    "expected": "Thứ tự hàng đợi đúng FIFO theo idx/startReq",
                    "status": "pending",
                },
                {
                    "step": "Agent tiếp nhận — kiểm tra user được chuyển sang Ongoing",
                    "expected": "User đầu hàng đợi được phân phối đúng, conversation mới liên "
                                "kết đúng fc_conversation_id từ FreshChat",
                    "status": "pending",
                },
            ],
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


@app.get("/features/{slug}")
async def feature_detail(request: Request, slug: str, user: str = Depends(require_login)):
    feature = MAIN_FEATURES.get(slug)
    if not feature:
        flash(request, f"Không tìm thấy tính năng: {slug}", "error")
        return RedirectResponse(url="/kb", status_code=302)

    test_data_guide = TEST_DATA_GUIDE.get(slug, [])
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
    initial_tab = request.query_params.get("tab", "knowledge")
    if initial_tab not in {"knowledge", "test", "datatest", "regression"}:
        initial_tab = "knowledge"

    doc_path = feature.get("doc_path")
    if doc_path:
        doc_sections = docsvc.load_curated_doc(doc_path)
        knowledge_html = markdown.markdown(doc_sections.get("Knowledge", ""), extensions=MD_EXTENSIONS)
        test_html = markdown.markdown(doc_sections.get("Test", ""), extensions=MD_EXTENSIONS)
        regression_html = markdown.markdown(doc_sections.get("Regression test", ""), extensions=MD_EXTENSIONS)
        sources_md = doc_sections.get("Nguồn tài liệu", "")
        sources_html = markdown.markdown(sources_md, extensions=MD_EXTENSIONS)
        staleness = _check_staleness(slug, doc_path, sources_md)
        return render(request, "feature_detail.html", section="kb", slug=slug, feature=feature,
                      curated=True, knowledge_html=knowledge_html, test_html=test_html,
                      regression_html=regression_html, sources_html=sources_html,
                      regression_cases=REGRESSION_CASES.get(slug, []),
                      test_data_guide=test_data_guide,
                      test_data_factory=test_data_factory,
                      test_data_packs=test_data_packs,
                      selected_test_data_pack=selected_test_data_pack,
                      initial_tab=initial_tab,
                      staleness=staleness)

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
                  initial_tab=initial_tab)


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


def _require_outapp_tc_config(tc_id):
    cfg = OUTAPP_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    return cfg


@app.post("/features/outapp-ticket/regression/{tc_id}/create")
async def outapp_regression_create(tc_id: str, mode: str = Form("browser"), user: str = Depends(require_login)):
    cfg = _require_outapp_tc_config(tc_id)
    test_user_id = _require_test_user_id()
    if mode == "api":
        try:
            result = await asyncio.to_thread(
                osvc.create_ticket, test_user_id, cfg["request_type_enum"],
            )
        except osvc.OutAppTicketError as e:
            raise HTTPException(status_code=400, detail=str(e))
        api_ticket_id = result.get("ticketId") or result.get("id")
        return {
            "ticket_id": api_ticket_id,
            "hash_link": result.get("hashLink") or result.get("link"),
            "detail_url": f"{bosvc.OUTAPP_TICKET_CS_URL}/{api_ticket_id}" if api_ticket_id else None,
            "status": result.get("status"),
        }
    try:
        return await bosvc.create_ticket(test_user_id, request_type=cfg["request_type_label"])
    except bosvc.BrowserOutAppError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/features/outapp-ticket/regression/{tc_id}/submit-documents")
async def outapp_regression_submit_documents(tc_id: str, ticket_id: str = Form(...), mode: str = Form("browser"),
                                              user: str = Depends(require_login)):
    cfg = _require_outapp_tc_config(tc_id)
    if mode == "api":
        raise HTTPException(status_code=400,
                             detail="Chưa hỗ trợ tự động submit chứng từ ở mode Gọi API — chỉ "
                                    "browser mode có tab thật để thao tác upload ảnh.")
    test_user_id = _require_test_user_id()
    try:
        return await bosvc.submit_documents(ticket_id, user_id=test_user_id,
                                             bank_source_label=cfg["bank_source_label"],
                                             extra_fields=cfg.get("extra_fields"))
    except bosvc.BrowserOutAppError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/features/outapp-ticket/regression/{tc_id}/check-and-approve")
async def outapp_regression_check_and_approve(tc_id: str, ticket_id: str = Form(...), mode: str = Form("browser"),
                                               user: str = Depends(require_login)):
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

    test_user_id = _require_test_user_id()
    try:
        return await bosvc.approve_ticket(ticket_id, user_id=test_user_id,
                                           expected_request_type=cfg["request_type_label"],
                                           expected_final_status=cfg["expected_final_status"])
    except bosvc.BrowserOutAppError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ── Freeze Balance (Phong tỏa số dư) — luồng 1 tác nhân (CS tự điền form), chỉ 1 hành động
# chính nên dùng route "run" chung thay vì tách ①②③ như Out-App Ticket. Dùng chung
# OUTAPP_TICKET_TEST_USER_ID (test user đã dùng cho Out-App Ticket) theo yêu cầu người vận hành.
@app.post("/features/freeze-balance/regression/{tc_id}/run")
async def freeze_balance_regression_run(tc_id: str, user: str = Depends(require_login)):
    cfg = FREEZE_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    test_user_id = _require_test_user_id()
    try:
        return await bfsvc.create_ticket(test_user_id, amount=cfg["amount"])
    except bfsvc.BrowserFreezeError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ── Thu hồi tiền (Money Recovery) — cùng pattern "run" 1 hành động như Freeze Balance. Chỉ tạo
# yêu cầu (status INIT), KHÔNG tự động hoá phê duyệt đa cấp (cần nhiều role khác nhau).
@app.post("/features/money-recovery/regression/{tc_id}/run")
async def money_recovery_regression_run(tc_id: str, user: str = Depends(require_login)):
    cfg = MONEY_RECOVERY_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    test_user_id = _require_test_user_id()
    try:
        return await brsvc.create_request(test_user_id, trans_id=cfg["trans_id"], description=cfg["description"])
    except brsvc.BrowserRecoveryError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ── Thông tin tài khoản (User Query) — cùng pattern "run" 1 hành động, nhưng là hành động ĐỌC
# thuần (không tạo/sửa gì) nên rủi ro thấp nhất trong các TC đã tự động hoá.
@app.post("/features/user-query/regression/{tc_id}/run")
async def user_query_regression_run(tc_id: str, user: str = Depends(require_login)):
    cfg = USER_QUERY_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    test_user_id = _require_test_user_id()
    try:
        return await buqsvc.search_profile(test_user_id, info_type=cfg["info_type"],
                                            search_value=cfg["search_value"],
                                            expect_not_found=cfg["expect_not_found"])
    except buqsvc.BrowserUserQueryError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ── TPE - Thông tin giao dịch — cùng pattern "run" 1 hành động, hành động ĐỌC thuần như User Query.
@app.post("/features/tpe-transaction/regression/{tc_id}/run")
async def tpe_transaction_regression_run(tc_id: str, user: str = Depends(require_login)):
    cfg = TPE_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    test_user_id = _require_test_user_id()
    try:
        return await btpesvc.search_transactions(test_user_id, info_type=cfg["info_type"],
                                                   search_value=cfg["search_value"])
    except btpesvc.BrowserTpeError as e:
        raise HTTPException(status_code=400, detail=str(e))
