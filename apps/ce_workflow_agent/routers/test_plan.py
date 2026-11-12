"""Generate Test Plan lên Confluence (/test-plan)."""
from fastapi import APIRouter
import os
import asyncio
import markdown
from fastapi import Request, Depends, Form, HTTPException
from services import service_jira as jsvc
from services import service_confluence as csvc
from services import service_test_plan as testplansvc
from services import llm
from web_core import require_login, flash, render
from web_shared import (
    MD_EXTENSIONS,
)
router = APIRouter()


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

@router.get("/test-plan")
async def test_plan_page(request: Request, user: str = Depends(require_login)):
    return render(request, "test_plan.html", **_test_plan_context(
        space_key=os.getenv("CONFLUENCE_DRAFT_SPACE_KEY", ""),
    ))

@router.get("/test-plan/resolve-epic")
async def test_plan_resolve_epic(
    epic_key: str,
    user: str = Depends(require_login),
):
    try:
        return await asyncio.to_thread(jsvc.get_epic_scope, epic_key, testplansvc.MAX_TICKETS)
    except jsvc.JiraError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None

@router.post("/test-plan/generate")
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

@router.post("/test-plan/preview")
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

@router.post("/test-plan/create-draft")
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
