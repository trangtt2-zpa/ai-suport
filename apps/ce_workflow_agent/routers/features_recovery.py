"""Thu hồi tiền: chạy regression từ test design và case legacy."""
from fastapi import APIRouter
from fastapi import Depends, HTTPException
from automation import browser_recovery as brsvc
from config.tc_configs import MONEY_RECOVERY_TC_CONFIG
from web_core import require_login
from web_shared import _require_test_user_id
from routers.features import (
    _resolve_override_values,
    _run_test_design_case,
)
router = APIRouter()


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

# ── Thu hồi tiền (Money Recovery) — cùng pattern "run" 1 hành động như Freeze Balance. Chỉ tạo
# yêu cầu (status INIT), KHÔNG tự động hoá phê duyệt đa cấp (cần nhiều role khác nhau).
# Case TC-MR-xxx (sinh từ file test design) dùng user test do regression_recovery tự tạo, không
# dùng OUTAPP_TICKET_TEST_USER_ID.
@router.post("/features/money-recovery/regression/{tc_id}/run")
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
    # Case chỉ điền TransID (cfg["trans_only"]): không cần user, CS Tool tự điền từ TransID.
    test_user_id = None if cfg.get("trans_only") else (values.get("user_id") or _require_test_user_id())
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
