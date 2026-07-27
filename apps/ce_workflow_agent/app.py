"""CE Agent — giao diện web cho team CE: TestLink, Jira, và (sau này) trợ lý AI."""

import os
import json
import asyncio
import markdown
from pathlib import Path

from fastapi import FastAPI, Request, Depends, Form, HTTPException
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

import service as svc
import service_jira as jsvc
import service_confluence as csvc
import service_docs as docsvc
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

def _generate_checklist(key):
    issue = jsvc.get_issue(key)
    context_blocks, confluence_pages = assistant.gather_context(issue["summary"])
    checklist, used_labels = llm.generate_test_checklist(issue, context_blocks)

    if used_labels is not None:
        confluence_pages = [p for p in confluence_pages if _title_used(p["title"], used_labels)]

    return issue, checklist, confluence_pages


@app.get("/test-design")
async def test_design(request: Request, key: str = "", user: str = Depends(require_login)):
    issue = None
    checklist_html = None
    checklist_raw = None
    confluence_used = []
    key = key.strip()
    if key:
        try:
            issue, checklist_raw, confluence_used = await asyncio.to_thread(_generate_checklist, key)
            checklist_html = markdown.markdown(checklist_raw, extensions=["nl2br", "sane_lists", "fenced_code"])
        except jsvc.JiraError as e:
            flash(request, f"Lỗi tải ticket: {e}", "error")
        except llm.LLMError as e:
            flash(request, f"Lỗi sinh checklist: {e}", "error")
    return render(request, "test_design.html", section="test-design", key=key, issue=issue,
                  checklist_html=checklist_html, checklist_raw=checklist_raw,
                  confluence_used=confluence_used)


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


# Test case regression có cấu trúc (Summary/Test Data/Test Step/Expected Result), hiện chỉ có cho
# Outapp Ticket. Nút "Run" trên UI CHỈ giả lập kết quả để demo giao diện — không gọi hệ thống thật,
# không lưu lại (xem ghi chú "kết quả giả lập" trong feature_detail.html).
REGRESSION_CASES = {
    "outapp-ticket": [
        {
            "id": "TC-01",
            "summary": "Hash link không dùng lại được sau khi ticket đã Hoàn thành",
            "test_data": "1 ticket Reset PIN đã xử lý xong, status = Hoàn thành; hash link gốc của ticket đó",
            "test_steps": [
                "Lấy hash link đã dùng để submit chứng từ cho ticket đã Hoàn thành",
                "Truy cập lại chính hash link đó sau khi ticket đã Hoàn thành",
            ],
            "expected_result": "Hệ thống từ chối truy cập / báo link không còn hiệu lực, không cho submit lại chứng từ hay xem lại dữ liệu nhạy cảm",
        },
        {
            "id": "TC-02",
            "summary": "Hash link hết hạn đúng thời điểm cấu hình",
            "test_data": "1 ticket vừa tạo (Chờ xử lý), hash link còn hạn",
            "test_steps": [
                "Tạo ticket mới qua CS Tool, lấy hash link",
                "Chờ đến sau thời điểm hết hạn cấu hình của hash link",
                "Truy cập lại hash link đó",
            ],
            "expected_result": "Link báo hết hạn đúng thời điểm cấu hình, không cho submit chứng từ sau khi hết hạn",
        },
        {
            "id": "TC-03",
            "summary": "Bàn giao 'Thanh lý về Ví mới' sang ticket Thu hồi khớp đúng UserID/số tiền",
            "test_data": "1 ticket Thanh lý số dư, chọn option 'Thanh lý về Ví mới'",
            "test_steps": [
                "Xử lý ticket Thanh lý số dư, chọn 'Thanh lý về Ví mới'",
                "Xác nhận hệ thống tự tạo 1 link Thu hồi kèm hyperlink",
                "Click vào link Thu hồi vừa tạo, đối chiếu UserID và số tiền với ticket Thanh lý gốc",
            ],
            "expected_result": "Chỉ tạo đúng 1 ticket Thu hồi, UserID và số tiền khớp chính xác với ticket Thanh lý số dư gốc",
        },
        {
            "id": "TC-04",
            "summary": "Race condition khi F5/thao tác lại trong lúc chờ IBFT cập nhật status (~10s)",
            "test_data": "1 ticket Thanh lý số dư, chọn option 'Thanh lý về Bank'",
            "test_steps": [
                "Xử lý ticket, chọn 'Thanh lý về Bank' → Chấp nhận (IBFT bắt đầu chạy)",
                "Trong lúc hệ thống đang chờ ~10s cập nhật status, F5 trang hoặc bấm Chấp nhận lần nữa",
                "Đợi hệ thống cập nhật xong, kiểm tra trạng thái & lịch sử giao dịch",
            ],
            "expected_result": "Không tạo giao dịch IBFT trùng lặp, ticket chuyển đúng 1 trạng thái cuối cùng nhất quán",
        },
        {
            "id": "TC-05",
            "summary": "link_update chỉ ghi nhận đúng lần submit hợp lệ gần nhất",
            "test_data": "1 ticket đang chờ bổ sung chứng từ qua link_update",
            "test_steps": [
                "CS tạo link_update yêu cầu bổ sung chứng từ",
                "User submit chứng từ lần 1 (thiếu/sai định dạng)",
                "User submit lại lần 2 (đúng định dạng) trước khi CS xử lý",
            ],
            "expected_result": "Hệ thống chỉ giữ lại đúng bộ chứng từ của lần submit hợp lệ gần nhất (lần 2), không lẫn dữ liệu lần 1",
        },
        {
            "id": "TC-06",
            "summary": "Ticket bị từ chối chỉ tạo đúng 1 link submit chứng từ mới, không tạo trùng",
            "test_data": "1 ticket đang ở bước chờ CS Chấp nhận/Từ chối",
            "test_steps": [
                "CS chọn Từ chối, nhập lý do",
                "Kiểm tra số lượng link submit chứng từ mới được tạo cho ticket",
                "Thử bấm Từ chối thêm lần nữa (nếu UI cho phép) trên cùng ticket",
            ],
            "expected_result": "Mỗi lần từ chối chỉ tạo đúng 1 link submit chứng từ mới tương ứng, không phát sinh link trùng lặp gây nhầm lẫn cho user",
        },
    ],
}


MD_EXTENSIONS = ["nl2br", "sane_lists", "fenced_code"]


@app.get("/features/{slug}")
async def feature_detail(request: Request, slug: str, user: str = Depends(require_login)):
    feature = MAIN_FEATURES.get(slug)
    if not feature:
        flash(request, f"Không tìm thấy tính năng: {slug}", "error")
        return RedirectResponse(url="/kb", status_code=302)

    doc_path = feature.get("doc_path")
    if doc_path:
        doc_sections = docsvc.load_curated_doc(doc_path)
        knowledge_html = markdown.markdown(doc_sections.get("Knowledge", ""), extensions=MD_EXTENSIONS)
        test_html = markdown.markdown(doc_sections.get("Test", ""), extensions=MD_EXTENSIONS)
        regression_html = markdown.markdown(doc_sections.get("Regression test", ""), extensions=MD_EXTENSIONS)
        sources_html = markdown.markdown(doc_sections.get("Nguồn tài liệu", ""), extensions=MD_EXTENSIONS)
        return render(request, "feature_detail.html", section="kb", slug=slug, feature=feature,
                      curated=True, knowledge_html=knowledge_html, test_html=test_html,
                      regression_html=regression_html, sources_html=sources_html,
                      regression_cases=REGRESSION_CASES.get(slug, []))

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
                  feature=feature, curated=False, sections=sections_html)
