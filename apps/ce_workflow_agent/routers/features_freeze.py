"""Phong toả số dư: chạy regression từ test design và case legacy."""
from fastapi import APIRouter
from fastapi import Depends, HTTPException
from automation import browser_freeze as bfsvc
from web_core import require_login
from web_shared import FREEZE_TC_CONFIG, _require_test_user_id
from routers.features import (
    _resolve_override_values,
    _run_test_design_case,
)
router = APIRouter()


# TC-03 tái sử dụng create_ticket() (TC-01's amount nhỏ) để có 1 ticket phong tỏa DƯƠNG thật, rồi
# gọi unfreeze_and_approve() ngay trên ticket đó — verify sống 2026-09-04: cùng 1 tài khoản CS
# làm được cả 2 bước, không cần đổi role.
FREEZE_UNFREEZE_TC_CONFIG = {
    "TC-03": {"amount": bfsvc.DEFAULT_AMOUNT},
}

# TC-04 dùng bfsvc.create_bulk() — không cần config theo từng TC (chỉ 1 TC dùng chung hàm này),
# giữ dict rỗng để đồng nhất pattern kiểm tra "if tc_id in ..._TC_CONFIG" với 2 config phía trên.
FREEZE_BULK_TC_CONFIG = {
    "TC-04": {},
}

# TC-05 dùng bfsvc.search_and_export() — không cần config theo từng TC (chỉ 1 TC dùng chung hàm
# này), giữ dict rỗng để đồng nhất pattern kiểm tra "if tc_id in ..._TC_CONFIG" giống
# FREEZE_BULK_TC_CONFIG.
FREEZE_FILTER_TC_CONFIG = {
    "TC-05": {},
}

# ── Freeze Balance (Phong tỏa số dư) — luồng 1 tác nhân (CS tự điền form), chỉ 1 hành động
# chính nên dùng route "run" chung thay vì tách ①②③ như Out-App Ticket. TC cũ (TC-01..05) dùng
# chung OUTAPP_TICKET_TEST_USER_ID (test user đã dùng cho Out-App Ticket) theo yêu cầu người vận
# hành; case TC-FB-xxx thì KHÔNG — chúng dùng user test do freeze_fixture.py tự tạo mỗi lần chạy.
@router.post("/features/freeze-balance/regression/{tc_id}/run")
async def freeze_balance_regression_run(tc_id: str, user: str = Depends(require_login)):
    if tc_id.startswith("TC-FB-"):
        return await _run_test_design_case("freeze-balance", tc_id, user)
    test_user_id = _require_test_user_id()

    if tc_id in FREEZE_BULK_TC_CONFIG:
        # Đính chính 2026-09-11: không còn tải template + tự điền qua openpyxl (luôn gặp lỗi
        # backend HTTP 500 "Failed to upload file") — bfsvc.create_bulk() giờ upload thẳng 1 file
        # test cố định (bfsvc.FREEZE_BULK_TEST_FILE) đã được người vận hành xác nhận test thật
        # thành công. Xem docstring bfsvc.create_bulk() cho chi tiết đầy đủ.
        try:
            bulk_result = await bfsvc.create_bulk()
        except bfsvc.BrowserFreezeError as e:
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

    if tc_id in FREEZE_UNFREEZE_TC_CONFIG:
        cfg = FREEZE_UNFREEZE_TC_CONFIG[tc_id]
        try:
            create_result = await bfsvc.create_ticket(test_user_id, amount=cfg["amount"])
            request_id = ((create_result.get("response") or {}).get("blockade_dto") or {}).get("request_id")
            if not request_id:
                raise HTTPException(
                    status_code=400,
                    detail="Không lấy được request_id từ ticket vừa tạo để mở phong tỏa.",
                )
            unfreeze_result = await bfsvc.unfreeze_and_approve(request_id)
        except bfsvc.BrowserFreezeError as e:
            raise HTTPException(status_code=400, detail=str(e))

        # Shape response thật của unfreeze/approve (verify sống 2026-09-04) là envelope
        # return_code/return_message/data — KHÁC error_dto/blockade_dto của create_ticket() —
        # xem docstring bfsvc.unfreeze_and_approve() cho chi tiết 2 URL dễ nhầm.
        unfreeze_body = unfreeze_result.get("unfreeze_response") or {}
        approve_body = unfreeze_result.get("approve_response") or {}
        result = {
            "request_id": request_id,
            "steps": {
                "create": {
                    "status": "pass" if request_id else "fail",
                    "actual": f"Ticket phong tỏa tạo thành công, Request ID: {request_id}",
                },
                "unfreeze": {
                    "status": "pass" if unfreeze_body.get("return_code") == 1 else "fail",
                    "actual": f"Gọi API mở phong tỏa — return_code={unfreeze_body.get('return_code')}, "
                              f"return_message={unfreeze_body.get('return_message')}",
                },
                "approve": {
                    "status": "pass" if approve_body.get("return_code") == 1 else "fail",
                    "actual": f"Đã bấm 'Đồng ý' duyệt mở phong tỏa (cùng tài khoản, không đổi role) — "
                              f"return_code={approve_body.get('return_code')}, "
                              f"return_message={approve_body.get('return_message')}",
                },
            },
        }
        return result

    if tc_id in FREEZE_FILTER_TC_CONFIG:
        try:
            search_result = await bfsvc.search_and_export(test_user_id)
        except bfsvc.BrowserFreezeError as e:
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

    cfg = FREEZE_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    values = _resolve_override_values("freeze-balance", tc_id)
    test_user_id = values.get("user_id") or _require_test_user_id()
    amount = values.get("amount") or values.get("amount_tc02") or cfg["amount"]
    try:
        result = await bfsvc.create_ticket(
            test_user_id, amount=amount,
            freeze_days=values.get("days", bfsvc.DEFAULT_FREEZE_DAYS),
            option_index=values.get("option_index", bfsvc.DEFAULT_OPTION_INDEX),
        )
    except bfsvc.BrowserFreezeError as e:
        raise HTTPException(status_code=400, detail=str(e))

    response = result.get("response") or {}
    login_step = {"status": "pass", "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tạo yêu cầu)"}
    create_step = {
        "status": "pass" if not response.get("error_dto") else "fail",
        "actual": f"Gọi API thành công — error_dto={response.get('error_dto')}, "
                  f"blockade_dto.amount={(response.get('blockade_dto') or {}).get('amount')}",
    }
    if tc_id == "TC-01":
        result["steps"] = {
            "login": login_step,
            "autofill": {
                "status": "pass" if result.get("zas_id") else "fail",
                "actual": f"Tự lấy đúng ZasID {result.get('zas_id')}",
            },
            "create": create_step,
            "verify": {
                "status": "pass" if (response.get('blockade_dto') or {}).get('request_id') else "fail",
                "actual": f"Request ID: {(response.get('blockade_dto') or {}).get('request_id')}",
            },
        }
    elif tc_id == "TC-02":
        result["steps"] = {
            "login": login_step,
            "blockade_type": {
                "status": "pass" if result.get("blockade_type") == "Phong toả âm" else "fail",
                "actual": f"Loại phong toả đọc lại: {result.get('blockade_type')}",
            },
            "create": {
                "status": "pass" if not response.get("error_dto") else "fail",
                "actual": f"Gọi API thành công — error_dto={response.get('error_dto')}, "
                          f"request_id={(response.get('blockade_dto') or {}).get('request_id')}",
            },
        }
    return result
