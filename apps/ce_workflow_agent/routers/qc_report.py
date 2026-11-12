"""QC Report Automation (/qc-report)."""
from fastapi import APIRouter
import asyncio
from fastapi import Request, Depends, Form
from services import service_jira as jsvc
from services import service_qc_report as qcreportsvc
from web_core import require_login, flash, render
router = APIRouter()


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

@router.get("/qc-report")
async def qc_report_page(request: Request, user: str = Depends(require_login)):
    return render(request, "qc_report.html", **_qc_report_context())

@router.post("/qc-report/preview")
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

@router.post("/qc-report/run")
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
