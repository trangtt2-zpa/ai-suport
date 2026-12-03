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
    STATUS_LABEL,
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
from routers.features import router as features_router
from routers.robot_window import router as robot_window_router
from routers.data_test import router as data_test_router
from routers.overview import router as overview_router
from routers.qc_report import router as qc_report_router
from routers.test_plan import router as test_plan_router
from web_shared import (
    logger,
    _safe,
    FREEZE_TC_CONFIG,
    USER_QUERY_TC_CONFIG,
    USER_QUERY_TC_OVERRIDE_FIELDS,
    _tpe_date_fields,
    TPE_TC_OVERRIDE_FIELDS,
    TPE_DEFAULT_DATE_FROM,
    TPE_DEFAULT_DATE_TO,
    _TPE_JULY,
    TPE_TC_CONFIG,
    TPE_EXPORT_DATE_RANGE,
    FREEZE_BALANCE_TC_OVERRIDE_FIELDS,
    MONEY_RECOVERY_TC_OVERRIDE_FIELDS,
    TC_OVERRIDE_FIELDS_BY_SLUG,
    _OUTAPP_TESTDATA_RESOLVERS,
    _FREEZE_TESTDATA_RESOLVERS,
    _MONEY_RECOVERY_TESTDATA_RESOLVERS,
    _TPE_TESTDATA_RESOLVERS,
    _TESTDATA_RESOLVERS_BY_SLUG,
    MD_EXTENSIONS,
    REGRESSION_STALENESS_DAYS,
    _regression_case_staleness,
    _ekyc_case,
    _ekyc_range_data,
    _EKYC_OPEN,
    EKYC_REGRESSION_CASES,
    OUTAPP_LIST_USER_ID,
    OUTAPP_LIST_DATE_FROM,
    OUTAPP_LIST_DATE_TO,
    OUTAPP_LIST_EXPECTED_TICKETS,
    OUTAPP_SEARCH_BY_ID_TICKET,
    OUTAPP_LIST_TC_GROUP,
    OUTAPP_LIST_TC_RUNNERS,
    USER_QUERY_TC_GROUPS,
    USER_QUERY_GROUP_ORDER,
    USER_QUERY_GROUP_KEYS,
    USER_QUERY_HIDDEN_TCS,
    OUTAPP_TICKET_GROUP_ORDER,
    OUTAPP_TICKET_GROUP_KEYS,
    _with_current_test_data,
    _with_real_test_data_values,
    FREEZE_LEGACY_REPLACED_BY,
    FREEZE_LEGACY_GROUP,
    RECOVERY_LEGACY_REPLACED_BY,
    RECOVERY_LEGACY_GROUP,
    TEST_DESIGN_REGRESSION,
    _format_last_run,
    _test_design_regression_cases,
    _outapp_fresh_user_skip_keys,
    _outapp_apply_pool_user,
    _resolved_flat_cases,
    _grouped_regression_cases,
    _test_design_file,
    _require_test_user_id,
    USER_QUERY_FRAUD_COMMENT,
    USER_QUERY_MMF_TOGGLE_REASON,
)
from routers.features import (
    REGRESSION_BUG_STORY,
    REGRESSION_BUG_EPIC,
    regression_report_bug,
    regression_bug_status,
    _resolve_override_values,
    _STALENESS_CACHE_TTL,
    _staleness_cache,
    _doc_last_modified,
    _check_staleness,
    _checks_to_result,
    _split_regression_checklist,
    _distinct_regression_groups,
    _build_test_data_override_rows,
    feature_detail,
    _test_design_stats,
    test_design_json,
    test_design_save,
    feature_dismiss_staleness,
    feature_create_test_data_pack,
    feature_verify_test_data_pack,
    test_data_override_save,
    test_data_override_reset,
    _run_test_design_case,
    _legacy_run_summary,
    _recorded_run,
)
from routers.features_outapp import (
    outapp_list_regression_run,
    OUTAPP_STATUS_PENDING,
    OUTAPP_STATUS_DONE,
    _OUTAPP_TICKET_USERS_FILE,
    _outapp_remember_ticket_user,
    _outapp_user_for,
    _require_outapp_tc_config,
    OUTAPP_LOCK_ACCOUNT_DESCRIPTION,
    OUTAPP_UNLOCK_ACCOUNT_DESCRIPTION,
    _OUTAPP_CREATE_MULTI_STEP_TCS,
    _OUTAPP_CREATE_CHECKPOINT_ORDER,
    _outapp_create_steps,
    outapp_regression_create,
    _outapp_regression_create_impl,
    _outapp_stage_text,
    _outapp_stage_ok,
    _OUTAPP_SUBMIT_EXPECTED_STAGES,
    _outapp_liquidation_cfg,
    _outapp_ui_expect_checks,
    _outapp_submit_steps,
    _outapp_submit_steps_core,
    outapp_regression_submit_documents,
    _outapp_regression_submit_documents_impl,
    _outapp_reject_steps,
    OUTAPP_REJECT_FIELDS,
    _outapp_update_link_steps,
    _outapp_approve_steps,
    outapp_regression_check_and_approve,
    _outapp_regression_check_and_approve_impl,
)
from routers.features_freeze import (
    FREEZE_UNFREEZE_TC_CONFIG,
    FREEZE_BULK_TC_CONFIG,
    FREEZE_FILTER_TC_CONFIG,
    freeze_balance_regression_run,
)
from routers.features_recovery import (
    MONEY_RECOVERY_BULK_TC_CONFIG,
    MONEY_RECOVERY_FILTER_TC_CONFIG,
    money_recovery_regression_run,
)
from routers.features_user_query import (
    EKYC_TC_RUNNERS,
    _run_ekyc_case,
    USER_QUERY_LOCK_DESCRIPTION,
    USER_QUERY_UNLOCK_DESCRIPTION,
    USER_QUERY_MMF_RESTORE_REASON,
    USER_QUERY_KYC_DESCRIPTION,
    USER_QUERY_RESET_REQUEST_DESCRIPTION,
    USER_QUERY_RESET_REQUEST_PROCESS_DESCRIPTION,
    USER_QUERY_GRPC_AUTO_CREATE_PIN,
    _generate_test_phone_number,
    _kyc_face_query_step,
    _kyc_face_verify_step,
    _USER_QUERY_LOOKUP_STEP_TCS,
    _user_query_lookup_steps,
    user_query_regression_run,
    _user_query_run_impl,
)
from routers.features_tpe import (
    TPE_EXPORT_TC_CONFIG,
    _tpe_find_cell,
    _TPE_MATCH_COLUMN,
    _tpe_match_check,
    _tpe_lookup_steps,
    _tpe_single_run_step,
    _tpe_reftransid_detail_steps,
    _tpe_excel_export_steps,
    _tpe_pdf_export_steps,
    tpe_transaction_regression_run,
    _tpe_run_impl,
)
from routers.features_chat import (
    submit_ticket_regression_run,
    livechat_regression_run,
    chatbot_regression_run,
    _chatbot_run_impl,
)
from routers.features_outapp import router as features_outapp_router
from routers.features_freeze import router as features_freeze_router
from routers.features_recovery import router as features_recovery_router
from routers.features_user_query import router as features_user_query_router
from routers.features_tpe import router as features_tpe_router
from routers.features_chat import router as features_chat_router
from routers.data_test import (
    data_test_page,
    DATA_TEST_DEFAULT_PIN,
    VN_MOBILE_PREFIXES,
    _random_test_phone,
    _random_identity_number,
    _render_data_test_page,
    _NFC_RESULT_CACHE,
    _NFC_RESULT_TTL_S,
    _stash_nfc_result,
    _pop_nfc_result,
    data_test_quick_full_setup,
    data_test_create_user_via_grpc,
    data_test_reset_grpc_user,
    data_test_set_identity_profile,
    data_test_set_user_nfc,
    data_test_get_user_nfc,
    data_test_get_identity_profile,
    data_test_push_money,
    data_test_confirm_mmf_deposit,
    data_test_link_bank,
)
from routers.overview import (
    OVERVIEW_CS_FEATURES,
    OVERVIEW_INAPP_FEATURES,
    _automated_case_count,
    overview,
)
from routers.qc_report import (
    _qc_report_context,
    qc_report_page,
    qc_report_preview,
    qc_report_run,
)
from routers.test_plan import (
    _test_plan_context,
    test_plan_page,
    test_plan_resolve_epic,
    test_plan_generate,
    test_plan_preview,
    test_plan_create_draft,
)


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


app.include_router(features_router)
app.include_router(robot_window_router)
app.include_router(features_outapp_router)
app.include_router(features_freeze_router)
app.include_router(features_recovery_router)
app.include_router(features_user_query_router)
app.include_router(features_tpe_router)
app.include_router(features_chat_router)
app.include_router(data_test_router)
app.include_router(overview_router)
app.include_router(qc_report_router)
app.include_router(test_plan_router)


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


# ── QC Report Automation (explicit TestLink/Jira write workflow) ─────────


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



# ── Hỏi CE (Domain Knowledge Assistant) ───────────────────────────────────


def _ask_kb(question):
    context_blocks, confluence_pages = assistant.gather_context(question)
    answer, used_labels = llm.answer_question(question, context_blocks)
    return answer, _used_pages(confluence_pages, used_labels)



# ── Test Design Assistant (sinh checklist test từ Jira ticket) ───────────


# ── Quality Time Machine (release pre-mortem, read-only) ─────────────────


# ── Main Feature (trang tổng hợp tĩnh từ file .md có sẵn, không gọi AI) ─────────



# ── TC Request Queue ────────────────────────────────────────────────────
# Shared backlog for proposing new automated regression testcases — this feature only stores and
# displays requests, it never generates or runs automation code. See
# docs/superpowers/specs/2026-08-21-tc-request-queue-design.md.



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
    **{tc: _ekyc_date_fields() for tc in ("TC-32", "TC-33", "TC-34", "TC-35", "TC-36")},
})


# Từ TC Request Queue (2026-10-13): 3 case tra cứu đọc thuần — số dư Ví khớp Sao kê (user-query TC-31) và
# 2 bộ lọc danh sách Quản lý chứng từ (outapp-ticket TC-17/TC-18). Verify sống 2026-10-13 trên QC.
WALLET_STATEMENT_USER_ID = "250505000000976"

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


