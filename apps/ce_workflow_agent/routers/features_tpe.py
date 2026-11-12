"""Thông tin giao dịch (TPE): chạy regression tra cứu, export, chi tiết."""
from fastapi import APIRouter
from fastapi import Depends, HTTPException
from automation import browser_tpe as btpesvc
from web_core import require_login
from web_shared import TPE_EXPORT_DATE_RANGE, TPE_TC_CONFIG, _require_test_user_id
from routers.features import (
    _recorded_run,
    _resolve_override_values,
)
router = APIRouter()


# TC-10 (Xuất PDF) / TC-11 (Xuất Excel) — 2 TC test tính năng xuất file, verify data khớp giữa
# UI và file (khác freeze-balance/money-recovery's export TC, vốn chỉ verify "file > 0 byte" —
# xem docs/superpowers/specs/2026-09-11-tpe-export-verification-design.md). Dùng dict RIÊNG
# (không gộp vào TPE_TC_CONFIG) vì route dispatch cho 2 TC này hoàn toàn khác nhánh info_type/
# search_value — cùng lý do freeze-balance/money-recovery tách FREEZE_BULK_TC_CONFIG/
# MONEY_RECOVERY_BULK_TC_CONFIG riêng khỏi *_TC_CONFIG.
TPE_EXPORT_TC_CONFIG = {"TC-10": "pdf", "TC-11": "excel"}

def _tpe_find_cell(headers, first_row, needle):
    for i, h in enumerate(headers):
        if needle.lower() in h.lower():
            return first_row[i] if i < len(first_row) else None
    return None

# Cột trong bảng kết quả TPE chứa giá trị đã tra cứu, theo từng "Loại thông tin" — tên cột thật
# đọc từ DOM sống (_debug_tpe.html, docs/features/tpe_transaction.md): tra TransID ra cột "Mã giao
# dịch", AppTransID ra cột "Mã đơn hàng", Description ra cột "Ghi chú" (so "chứa" vì ghi chú có thể
# dài hơn chuỗi đã tra). "Phone number" cố ý KHÔNG có ở đây — bảng kết quả không có cột SĐT nào để
# đối chiếu, xem _tpe_match_check().
_TPE_MATCH_COLUMN = {
    "UserID": ("userid", "equals"),
    "TransID": ("mã giao dịch", "equals"),
    "AppTransID": ("mã đơn hàng", "equals"),
    "AppUser": ("app user", "equals"),
    "Description": ("ghi chú", "contains"),
    "RefTransID": ("reftransid", "equals"),
}

def _tpe_match_check(result):
    """So giá trị đã tra cứu với cột tương ứng ở dòng đầu kết quả — trước đây verify_row chỉ kiểm
    tra "có ít nhất 1 dòng", nên tra ra SAI giao dịch vẫn Pass. Trả về (ok, actual_text)."""
    if (result.get("total_rows") or 0) <= 0:
        return False, "Không có dòng kết quả nào để đối chiếu"
    headers = result.get("headers") or []
    first_row = result.get("first_row") or []
    search_value = str(result.get("search_value") or "").strip()
    rule = _TPE_MATCH_COLUMN.get(result.get("info_type"))
    if rule is None:
        trans_id = (_tpe_find_cell(headers, first_row, "mã giao dịch") or "").strip()
        return bool(trans_id), (
            f"Bảng kết quả không có cột SĐT để đối chiếu với {search_value!r} — chỉ kiểm tra dòng "
            f"đầu có Mã giao dịch hợp lệ: {trans_id or '(trống)'}"
        )
    column, mode = rule
    cell = _tpe_find_cell(headers, first_row, column)
    cell_text = (cell or "").strip()
    if mode == "contains":
        ok = bool(search_value) and search_value.casefold() in cell_text.casefold()
    else:
        ok = bool(search_value) and cell_text.casefold() == search_value.casefold()
    if cell is None:
        return False, f"Không tìm thấy cột '{column}' trong bảng kết quả để đối chiếu"
    verb = "chứa" if mode == "contains" else "bằng"
    return ok, (f"Dòng đầu — cột '{column}': {cell_text!r}, kỳ vọng {verb} giá trị đã tra "
                f"{search_value!r} → {'khớp' if ok else 'KHÔNG khớp'}")

def _tpe_lookup_steps(result, include_login, expected_user_id=None):
    steps = {}
    if include_login:
        steps["login"] = {
            "status": "pass",
            "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tra cứu)",
        }
    total_rows = result.get("total_rows") or 0
    steps["search"] = {
        "status": "pass" if total_rows > 0 else "fail",
        "actual": f"Trả về {total_rows} dòng giao dịch",
    }
    ok, actual = _tpe_match_check(result)
    if expected_user_id is not None:
        userid_val = (_tpe_find_cell(result.get("headers") or [], result.get("first_row") or [],
                                     "userid") or "").strip()
        userid_ok = userid_val == str(expected_user_id).strip()
        ok = ok and userid_ok
        actual += (f"; cột userID: {userid_val!r}, kỳ vọng {str(expected_user_id)!r} → "
                   f"{'khớp' if userid_ok else 'KHÔNG khớp'}")
    steps["verify_row"] = {"status": "pass" if ok else "fail", "actual": actual}
    return steps

def _tpe_single_run_step(result):
    """TC-03/04/09 chỉ có 1 dòng step "run" — gộp tra cứu + đối chiếu cột vào chung dòng đó. Trước
    đây 3 TC này không trả "steps", nên UI rơi vào nhánh mặc định đánh Pass cho mọi response."""
    total_rows = result.get("total_rows") or 0
    ok, actual = _tpe_match_check(result)
    return {"run": {"status": "pass" if ok else "fail",
                    "actual": f"Trả về {total_rows} dòng giao dịch. {actual}"}}

def _tpe_reftransid_detail_steps(result):
    """test_steps cho TC-06 — giống _tpe_lookup_steps(include_login=False) (search/verify_row)
    cộng thêm bước "detail_verify": bấm 'Detail' ở cột RefTransID của dòng đầu, đọc field
    'TransID' trong modal, đối chiếu với chính RefTransID đã search (search_value) — xác nhận
    2026-09-11 là 2 giá trị này phải khớp nhau."""
    steps = _tpe_lookup_steps(result, include_login=False)
    # Cột RefTransId của bảng chỉ hiện link "Detail" (không có giá trị — verify sống 2026-10-06),
    # nên không đối chiếu ở verify_row được: dòng đầu chỉ cần có Mã giao dịch, còn RefTransID được
    # đối chiếu thật ở bước detail_verify (mở modal Detail) bên dưới.
    trans_id = (_tpe_find_cell(result.get("headers") or [], result.get("first_row") or [],
                               "mã giao dịch") or "").strip()
    row_ok = (result.get("total_rows") or 0) > 0 and bool(trans_id)
    steps["verify_row"] = {
        "status": "pass" if row_ok else "fail",
        "actual": (f"Dòng đầu có Mã giao dịch: {trans_id or '(trống)'} — cột RefTransId chỉ hiện link "
                   "'Detail', RefTransID được đối chiếu qua modal Detail ở bước dưới"),
    }
    search_value = result.get("search_value")
    detail_trans_id = result.get("detail_trans_id")
    detail_match = detail_trans_id is not None and str(detail_trans_id) == str(search_value)
    steps["detail_verify"] = {
        "status": "pass" if detail_match else "fail",
        "actual": f"RefTransID đã search: {search_value}; TransID đọc từ modal Detail: {detail_trans_id}",
    }
    return steps

# Đính chính 2026-09-11: nhiều vòng sửa lỗi so khớp Trạng Thái/header/căn dòng (dịch tiếng Việt
# khác UI, file có nhiều dòng hơn UI, 3 dòng đầu PDF là text phụ...) cho thấy so khớp nội dung
# file export với UI không ổn định/đáng tin cậy để tự động hoá — theo yêu cầu người vận hành, bỏ
# hẳn bước so khớp nội dung, chỉ còn xác nhận export ra file không rỗng (cùng mức verify đơn giản
# đã dùng cho freeze-balance/money-recovery's export TC).
def _tpe_excel_export_steps(result):
    ui_rows = result.get("ui_total_rows") or 0
    file_size = result.get("export_file_size") or 0
    return {
        "search": {"status": "pass" if ui_rows > 0 else "fail", "actual": f"UI trả về {ui_rows} dòng giao dịch"},
        "export": {"status": "pass" if file_size > 0 else "fail", "actual": f"File Excel tải về {file_size} bytes"},
    }

def _tpe_pdf_export_steps(result):
    ui_rows = result.get("ui_total_rows") or 0
    file_size = result.get("export_file_size") or 0
    return {
        "search": {"status": "pass" if ui_rows > 0 else "fail", "actual": f"UI trả về {ui_rows} dòng giao dịch"},
        "export": {"status": "pass" if file_size > 0 else "fail", "actual": f"File PDF tải về {file_size} bytes"},
    }

@router.post("/features/tpe-transaction/regression/{tc_id}/run")
async def tpe_transaction_regression_run(tc_id: str, user: str = Depends(require_login)):
    return await _recorded_run("tpe-transaction", tc_id, user, lambda: _tpe_run_impl(tc_id, user))

async def _tpe_run_impl(tc_id: str, user: str):
    if tc_id in TPE_EXPORT_TC_CONFIG:
        export_values = _resolve_override_values("tpe-transaction", tc_id)
        export_user_id = export_values.get("user_id") or _require_test_user_id()
        export_format = TPE_EXPORT_TC_CONFIG[tc_id]
        export_dates = {k: export_values.get(k, TPE_EXPORT_DATE_RANGE[k]) for k in ("date_from", "date_to")}
        try:
            if export_format == "pdf":
                result = await btpesvc.search_and_export_pdf(export_user_id, **export_dates)
                result["steps"] = _tpe_pdf_export_steps(result)
            else:
                result = await btpesvc.search_and_export_excel(export_user_id, **export_dates)
                result["steps"] = _tpe_excel_export_steps(result)
        except btpesvc.BrowserTpeError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return result

    cfg = TPE_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    values = _resolve_override_values("tpe-transaction", tc_id)
    # TC-01's search_value falls back to user_id inside search_transactions() when None is
    # passed — cfg["search_value"] is None for TC-01 by design (see TPE_TC_CONFIG), so
    # values.get("search_value", cfg["search_value"]) naturally yields None there, unaffected
    # by the override (TC-01 has no "search_value" override field, only "user_id" — Task 1).
    test_user_id = values.get("user_id") or _require_test_user_id()
    search_value = values.get("search_value", cfg["search_value"])
    # "date" override (TC-06 only) covers both date_from/date_to — always a single specific day,
    # not a multi-day range, so 1 field drives both. Other TCs have no "date" override field, so
    # values.get("date", ...) naturally falls through to cfg.get("date_from"/"date_to") (None for
    # every TC except TC-06).
    if "date" in values:  # TC-06: 1 ngày cụ thể cho cả Từ ngày và Đến ngày
        date_from = date_to = values["date"]
    else:
        date_from = values.get("date_from", cfg.get("date_from"))
        date_to = values.get("date_to", cfg.get("date_to"))
    try:
        result = await btpesvc.search_transactions(test_user_id, info_type=cfg["info_type"],
                                                     search_value=search_value,
                                                     date_from=date_from, date_to=date_to,
                                                     verify_ref_detail=cfg.get("verify_ref_detail", False))
    except btpesvc.BrowserTpeError as e:
        raise HTTPException(status_code=400, detail=str(e))

    if tc_id == "TC-01":
        result["steps"] = _tpe_lookup_steps(result, include_login=True)
    elif tc_id == "TC-02":
        # Expected của TC-02: giao dịch tìm theo TransID phải thuộc đúng UserId đối chiếu.
        result["steps"] = _tpe_lookup_steps(result, include_login=False, expected_user_id=test_user_id)
    elif tc_id == "TC-05":
        result["steps"] = _tpe_lookup_steps(result, include_login=False)
    elif tc_id == "TC-06":
        result["steps"] = _tpe_reftransid_detail_steps(result)
    else:
        result["steps"] = _tpe_single_run_step(result)
    return result
