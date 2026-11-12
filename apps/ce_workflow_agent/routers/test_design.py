"""Design Checklist sinh từ ticket Jira (/test-design)."""
from fastapi import APIRouter
import asyncio
from fastapi import Request, Depends, Form, HTTPException
from services import service_jira as jsvc
from services import service_quality_time_machine as qtmsvc
from services import assistant
from services import llm
from web_core import (
    _render_llm_markdown,
    _title_used,
    flash,
    render,
    require_login,
)
router = APIRouter()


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

@router.get("/test-design")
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

@router.post("/test-design/preview")
async def test_design_preview(body: str = Form(...), user: str = Depends(require_login)):
    return {"html": _render_llm_markdown(body)}

@router.post("/test-design/comment")
async def test_design_comment(key: str = Form(...), body: str = Form(...), user: str = Depends(require_login)):
    try:
        jsvc.add_comment(key, body)
    except jsvc.JiraError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True}
