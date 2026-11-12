"""Hàng đợi yêu cầu testcase tự động hoá (/tc-requests)."""
from fastapi import APIRouter
from fastapi import Request, Depends, Form
from fastapi.responses import RedirectResponse
from services import service_tc_requests as tcreqsvc
from config.features import MAIN_FEATURES
from web_core import (
    flash,
    render,
    require_login,
)
router = APIRouter()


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

@router.get("/tc-requests")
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

@router.post("/tc-requests/save")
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

@router.get("/tc-requests/{request_id}")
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
