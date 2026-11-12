"""Quality Time Machine: báo cáo rủi ro release từ Jira/GitLab/Confluence."""
from fastapi import APIRouter
import re
import asyncio
from urllib.parse import urlencode
from fastapi import Request, Depends, Form
from fastapi.responses import RedirectResponse
from services import service_jira as jsvc
from services import service_quality_time_machine as qtmsvc
from services import service_gitlab as gitsvc
from services import llm
from web_core import (
    flash,
    render,
    require_login,
)
router = APIRouter()


@router.get("/quality-time-machine")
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

@router.post("/quality-time-machine/analyze")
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

@router.post("/quality-time-machine/context")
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

@router.post("/quality-time-machine/gitlab-context")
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

@router.post("/quality-time-machine/feedback")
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

@router.post("/quality-time-machine/sync-jira")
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

@router.post("/quality-time-machine/sync-testlink")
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
