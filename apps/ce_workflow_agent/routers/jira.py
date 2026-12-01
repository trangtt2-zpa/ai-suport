"""Danh sách và chi tiết ticket Jira (/jira)."""
from fastapi import APIRouter
from fastapi import Request, Depends, Form
from fastapi.responses import RedirectResponse
from services import service_jira as jsvc
from web_core import (
    flash,
    render,
    require_login,
)
router = APIRouter()


DEFAULT_JQL = ('project = PCPOP AND "Workstream" = "User Operation" '
               'AND issuetype != Epic AND ("QC PIC" = "Trang. Trần Thị (2)" '
               'OR assignee = "Trang. Trần Thị (2)") '
               'AND status not in ("Done","Closed","Live","Cancelled","Blocked / On hold") '
               'ORDER BY updated DESC')

JIRA_PAGE_SIZE = 10

@router.get("/jira")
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

@router.get("/jira/{key}")
async def jira_detail(request: Request, key: str, user: str = Depends(require_login)):
    issue = None
    try:
        issue = jsvc.get_issue(key)
    except jsvc.JiraError as e:
        flash(request, f"Lỗi tải ticket: {e}", "error")
    return render(request, "jira_detail.html", section="jira", key=key, issue=issue)

@router.post("/jira/{key}/comment")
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

@router.post("/jira/{key}/report-bug")
async def jira_report_bug(request: Request, key: str,
                          summary: str = Form(...), description: str = Form(...),
                          priority: str = Form("P3 (Medium)"), assignee: str = Form(""),
                          severity: str = Form("Medium"), environments: str = Form("Sandbox_QC"),
                          epic_link: str = Form(""),
                          sub_domain: str = Form("Internal Tool"),
                          next: str = Form(""),
                          user: str = Depends(require_login)):
    try:
        bug_key, warning = jsvc.report_bug(key, summary, description,
                                           priority=priority, assignee=assignee or None,
                                           severity=severity, environments=environments,
                                           epic_link=epic_link or None,
                                           sub_domain=sub_domain or None)
        if warning:
            flash(request, warning, "error")
        else:
            flash(request, f"Đã tạo bug {bug_key} và link tới {key}")
    except jsvc.JiraError as e:
        flash(request, f"Lỗi tạo bug: {e}", "error")
    return RedirectResponse(url=_safe_next(next, f"/jira/{key}"), status_code=302)
