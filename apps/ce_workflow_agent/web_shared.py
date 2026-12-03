"""Phần dùng chung của web app: Jinja templates, render, flash, require_login và helper dùng chung giữa các router."""
import os
import re
import logging
from datetime import date, datetime
from fastapi import HTTPException
from services import service_docs as docsvc
from services import service_test_design as tdsvc
from automation import regression_freeze as rfsvc
from automation import regression_recovery as rrsvc
from services import service_regression_runs as runsvc
from automation import browser_ekyc_request as bekycsvc
from automation import browser_outapp as bosvc
from automation import browser_freeze as bfsvc
from automation import browser_recovery as brsvc
from automation import browser_userquery as buqsvc
from automation import browser_tpe as btpesvc
from automation import outapp_fixture
from services import service_test_data_override as tdovsvc
from config.features import MAIN_FEATURES
from config.tc_configs import OUTAPP_TC_CONFIG, MONEY_RECOVERY_TC_CONFIG
from config.regression_cases import REGRESSION_CASES


logger = logging.getLogger("app")

def _safe(fn, label):
    try:
        return fn()
    except Exception:
        logger.exception("Không tính được %s", label)
        return None

# Config riêng từng TC cho Freeze Balance — TC-01 amount nhỏ (dương, trong balance), TC-02
# amount CỰC LỚN (chắc chắn vượt balance thật, dù balance thay đổi theo thời gian do "số dư
# sinh lời") để buộc tool tự chuyển sang "Phong toả âm" — xem browser_freeze.py's create_ticket().
FREEZE_TC_CONFIG = {
    "TC-01": {"amount": bfsvc.DEFAULT_AMOUNT},
    "TC-02": {"amount": "999999999999"},
}

# TC-01 tra theo ZALOPAY_ID (search_value=None → dùng chính user_id). TC-02 tra theo "Số giấy
# tờ" bằng giá trị "Thông tin định danh" đã đọc được từ TC-01 (040300018544) — verify search
# theo field KHÁC vẫn trả về đúng user đó. TC-03 tra 1 UserID không tồn tại — verify tool báo
# "không tìm thấy" gracefully, không crash.
USER_QUERY_TC_CONFIG = {
    "TC-01": {"info_type": "ZALOPAY_ID", "search_value": None, "expect_not_found": False},
    "TC-02": {"info_type": "Số giấy tờ", "search_value": "040300018544", "expect_not_found": False},
    "TC-03": {"info_type": "ZALOPAY_ID", "search_value": "999999999999999", "expect_not_found": True},
    "TC-04": {"info_type": "Số điện thoại", "search_value": "84388838362", "expect_not_found": False},
    "TC-05": {"info_type": "Số điện thoại Zalo", "search_value": "84388838362", "expect_not_found": False},
    "TC-06": {"info_type": "ZALO_ID", "search_value": "5646320553329780240", "expect_not_found": False},
}

# Field schema for the editable-test-data feature (Data Test tab) — one entry per TC that
# supports an override, each field's "default" a zero-arg callable so it's read live from the
# same constant the route already used, never duplicated as a second literal. TC-14/15/16
# (act on whichever row is first/last in a live real-customer queue — no "test data" concept)
# and TC-17/18/19 (deliberately self-generate a brand-new UserID+phone every Run) are
# intentionally absent — see docs/superpowers/specs/2026-08-24-user-query-test-data-override-design.md.
USER_QUERY_TC_OVERRIDE_FIELDS = {
    "TC-01": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
    ],
    "TC-02": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
        {"key": "search_value", "label": "Số giấy tờ",
         "default": lambda: USER_QUERY_TC_CONFIG["TC-02"]["search_value"]},
    ],
    # Không có field "user_id" riêng cho TC-03 — search_value CHÍNH là id giả dùng để tra (test
    # user thật chỉ truyền kèm cho search_profile() nhưng bị bỏ qua vì expect_not_found=True).
    "TC-03": [
        {"key": "search_value", "label": "UserId giả (không tồn tại)",
         "default": lambda: USER_QUERY_TC_CONFIG["TC-03"]["search_value"]},
    ],
    "TC-04": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
        {"key": "search_value", "label": "Số điện thoại",
         "default": lambda: USER_QUERY_TC_CONFIG["TC-04"]["search_value"]},
    ],
    "TC-05": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
        {"key": "search_value", "label": "Số điện thoại Zalo",
         "default": lambda: USER_QUERY_TC_CONFIG["TC-05"]["search_value"]},
    ],
    "TC-06": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
        {"key": "search_value", "label": "Zalo ID",
         "default": lambda: USER_QUERY_TC_CONFIG["TC-06"]["search_value"]},
    ],
    "TC-07": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
        {"key": "lock_reason", "label": "Lý do khóa",
         "default": lambda: buqsvc.DEFAULT_LOCK_REASON},
    ],
    "TC-08": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
        {"key": "fraud_comment", "label": "Mô tả (nội dung ghi chú)",
         "default": lambda: USER_QUERY_FRAUD_COMMENT},
    ],
    "TC-09": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
        {"key": "toggle_reason", "label": "Lý do khóa/mở MMF",
         "default": lambda: USER_QUERY_MMF_TOGGLE_REASON},
    ],
    "TC-10": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
    ],
    "TC-11": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
    ],
    "TC-12": [
        {"key": "file_path", "label": "File upload",
         "default": lambda: buqsvc.BULK_ACCOUNT_TEST_FILE},
    ],
    "TC-13": [
        {"key": "file_path", "label": "File upload",
         "default": lambda: buqsvc.BULK_MMF_TEST_FILE},
    ],
    "TC-20": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
    ],
}

# Field schema mirroring USER_QUERY_TC_OVERRIDE_FIELDS above, for tpe-transaction (pilot feature
# for generalizing the override-and-run mechanism beyond user-query — see
# docs/superpowers/specs/2026-09-10-generalize-test-data-override-design.md). "info_type" ("Loại
# thông tin") is deliberately NOT overridable here — it's fixed per TC by design (it's what makes
# TC-02 test TransID search vs TC-05 testing Phone number search), not operator-editable data.
def _tpe_date_fields(tc_id):
    """Biến "Từ ngày"/"Đến ngày" (dd/mm/yyyy) cho TC có ô Thời gian — mặc định theo TPE_TC_CONFIG
    (hoặc TPE_EXPORT_DATE_RANGE cho TC xuất file), xem TPE_DEFAULT_DATE_FROM."""
    def default(key):
        return lambda: (TPE_TC_CONFIG.get(tc_id) or TPE_EXPORT_DATE_RANGE)[key]
    return [
        {"key": "date_from", "label": "Từ ngày (dd/mm/yyyy)", "default": default("date_from")},
        {"key": "date_to", "label": "Đến ngày (dd/mm/yyyy)", "default": default("date_to")},
    ]

TPE_TC_OVERRIDE_FIELDS = {
    "TC-01": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
        *_tpe_date_fields("TC-01"),
    ],
    "TC-02": [
        {"key": "search_value", "label": "TransID",
         "default": lambda: TPE_TC_CONFIG["TC-02"]["search_value"]},
    ],
    "TC-03": [
        {"key": "search_value", "label": "AppUser",
         "default": lambda: TPE_TC_CONFIG["TC-03"]["search_value"]},
        *_tpe_date_fields("TC-03"),
    ],
    "TC-04": [
        {"key": "search_value", "label": "AppTransID",
         "default": lambda: TPE_TC_CONFIG["TC-04"]["search_value"]},
    ],
    "TC-05": [
        {"key": "search_value", "label": "Phone number",
         "default": lambda: TPE_TC_CONFIG["TC-05"]["search_value"]},
        *_tpe_date_fields("TC-05"),
    ],
    "TC-06": [
        {"key": "search_value", "label": "RefTransID",
         "default": lambda: TPE_TC_CONFIG["TC-06"]["search_value"]},
        # Cùng 1 giá trị dùng cho cả "Từ ngày" và "Đến ngày" (luôn là 1 ngày cụ thể, không phải
        # khoảng nhiều ngày) — RefTransID trên chỉ tra ra data đúng ngày giao dịch thật xảy ra,
        # giá trị này cần cập nhật lại nếu RefTransID mặc định ở trên đổi sang giao dịch khác.
        {"key": "date", "label": "Ngày giao dịch (Từ ngày = Đến ngày)",
         "default": lambda: TPE_TC_CONFIG["TC-06"]["date_from"]},
    ],
    "TC-09": [
        {"key": "search_value", "label": "Description",
         "default": lambda: TPE_TC_CONFIG["TC-09"]["search_value"]},
        *_tpe_date_fields("TC-09"),
    ],
    "TC-10": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
        *_tpe_date_fields("TC-10"),
    ],
    "TC-11": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
        *_tpe_date_fields("TC-11"),
    ],
}

# TC-01 tra theo UserID (search_value=None → dùng chính user_id). TC-02 tra theo TransID bằng
# 1 TransID thật đã đọc được từ kết quả TC-01 — verify search theo field KHÁC vẫn ra đúng
# giao dịch/user đó (đối chiếu cột UserID của dòng kết quả == OUTAPP_TICKET_TEST_USER_ID).
#
# TC-03/04/05/09 verify thật 2026-08-18 bằng cách tra theo Phone number = 0332154460 trước
# (KHÔNG phải OUTAPP_TICKET_TEST_USER_ID — SĐT này thuộc 1 account THẬT khác, userID
# 220413788002541), rồi lấy các cột kết quả của chính giao dịch đó làm search_value cho các
# Loại thông tin còn lại (đối chiếu cột tương ứng trong bảng kết quả, giống cách TC-02 lấy
# TransID từ TC-01):
#   - AppTransID  ← cột "Mã đơn hàng"    (KHÔNG có cột riêng tên "AppTransID"/"App TransID")
#   - AppUser     ← cột "App User"       (giá trị "demo" — CHUNG cho rất nhiều giao dịch merchant
#     demo của NHIỀU account khác nhau, tra ra 20 dòng chứ không chỉ 1, xem ghi chú ở TC-03)
#   - Description ← cột "Ghi chú"
#   - RefTransID  ← cột "RefTransID"     (TC-06 — đính chính 2026-09-10: ghi chú cũ nói giao dịch
#     này KHÔNG có RefTransID hợp lệ là SAI, đã xác nhận lại CÓ, giá trị thật "260907000000662")
# TC-07/08 (Phone (Cổng)/Email (Cổng)) đã bỏ (2026-09-10, không cần dùng — không khớp cột nào có
# trong bảng kết quả, chưa có hướng dẫn tìm giá trị).
# Khoảng "Thời gian" mặc định cho các TC có ô Thời gian (2026-10-06, người vận hành chọn): trang
# TPE mặc định chỉ lọc 1 tháng gần nhất và data test hiện có nằm ở 07/2026 — verify sống cùng
# ngày: với khoảng mặc định TC-01/03/05/09 ra 0 dòng (Fail), với 01/07–31/07/2026 ra 20 dòng.
# TransID / AppTransID (TC-02/04) không có ô Thời gian; TC-06 giữ ngày riêng của giao dịch.
# Sửa được từng TC qua biến "Từ ngày"/"Đến ngày" (TPE_TC_OVERRIDE_FIELDS).
TPE_DEFAULT_DATE_FROM = "01/07/2026"

TPE_DEFAULT_DATE_TO = "31/07/2026"

_TPE_JULY = {"date_from": TPE_DEFAULT_DATE_FROM, "date_to": TPE_DEFAULT_DATE_TO}

TPE_TC_CONFIG = {
    "TC-01": {"info_type": "UserID", "search_value": None, **_TPE_JULY},
    "TC-02": {"info_type": "TransID", "search_value": "260730000001405"},
    "TC-03": {"info_type": "AppUser", "search_value": "demo", **_TPE_JULY},
    "TC-04": {"info_type": "AppTransID", "search_value": "260818_123020_1787025705980"},
    "TC-05": {"info_type": "Phone number", "search_value": "0332154460", **_TPE_JULY},
    # date_from/date_to (2026-09-11, người vận hành xác nhận): giao dịch RefTransID này thực
    # hiện đúng ngày 07/09/2026 — filter thời gian mặc định của trang KHÔNG phủ đúng ngày này,
    # search sẽ ra "không tìm thấy giao dịch" nếu bỏ qua bước chọn ngày (xem
    # search_transactions()'s date_from/date_to trong browser_tpe.py).
    "TC-06": {"info_type": "RefTransID", "search_value": "260907000000662",
              "date_from": "2026-09-07", "date_to": "2026-09-07", "verify_ref_detail": True},
    # "Rút sổ kỳ hạn" không còn giao dịch nào trong 07/2026 (verify 2026-10-06) — dùng "Ghi chú"
    # thật của giao dịch 07/2026 của user test (20 dòng).
    "TC-09": {"info_type": "Description", "search_value": "Nhận tiền tự động vào Số dư sinh lời", **_TPE_JULY},
}

# Xuất file cũng tra theo UserID (có ô Thời gian) → cùng khoảng mặc định 07/2026.
TPE_EXPORT_DATE_RANGE = dict(_TPE_JULY)

# Field schema for freeze-balance's TC-01/TC-02 (single-create cases only — TC-03/04/05 are
# bulk/unfreeze/filter branches with no per-TC config dict, out of scope for override, see
# docs/superpowers/specs/2026-09-10-freeze-money-recovery-test-data-override-design.md).
FREEZE_BALANCE_TC_OVERRIDE_FIELDS = {
    "TC-01": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
        {"key": "amount", "label": "Số tiền đóng băng", "default": lambda: bfsvc.DEFAULT_AMOUNT},
        {"key": "days", "label": "Đóng băng trong (ngày)", "default": lambda: bfsvc.DEFAULT_FREEZE_DAYS},
        {"key": "option_index", "label": "Loại yêu cầu / Nguồn tiếp nhận / Lý do",
         "default": lambda: bfsvc.DEFAULT_OPTION_INDEX},
    ],
    # "amount_tc02" is a SEPARATE key from TC-01's "amount" — TC-01 tests a valid amount, TC-02
    # tests a deliberately over-limit amount; sharing one key would let editing one TC's value
    # silently change the other TC's scenario.
    "TC-02": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
        {"key": "amount_tc02", "label": "Số tiền đóng băng (vượt hạn mức)",
         "default": lambda: FREEZE_TC_CONFIG["TC-02"]["amount"]},
    ],
}

# Field schema for money-recovery's TC-01/TC-02 (single-create cases only — TC-03/04 are
# bulk/filter branches, out of scope). "attachment_path" is deliberately NOT overridable here —
# brsvc.create_request() has no kwarg to thread a custom file path through, it stays resolver-
# only (read-only live display via _MONEY_RECOVERY_TESTDATA_RESOLVERS).
MONEY_RECOVERY_TC_OVERRIDE_FIELDS = {
    "TC-01": [
        {"key": "user_id", "label": "UserId cần thu hồi", "default": lambda: _require_test_user_id()},
        {"key": "type_index", "label": "Loại yêu cầu", "default": lambda: brsvc.DEFAULT_REQUEST_TYPE_INDEX},
        {"key": "department", "label": "Bộ phận tạo yêu cầu", "default": lambda: brsvc.DEFAULT_DEPARTMENT},
        {"key": "amount", "label": "Số tiền thu hồi", "default": lambda: brsvc.DEFAULT_AMOUNT},
        {"key": "money_source", "label": "Nguồn tiền cần thu hồi (⚠ MMF cần type_index=0)", "default": lambda: brsvc.DEFAULT_MONEY_SOURCE},
    ],
    "TC-02": [
        {"key": "trans_id", "label": "TransID",
         "default": lambda: MONEY_RECOVERY_TC_CONFIG["TC-02"]["trans_id"]},
    ],
}

TC_OVERRIDE_FIELDS_BY_SLUG = {
    "user-query": USER_QUERY_TC_OVERRIDE_FIELDS,
    "tpe-transaction": TPE_TC_OVERRIDE_FIELDS,
    "freeze-balance": FREEZE_BALANCE_TC_OVERRIDE_FIELDS,
    "money-recovery": MONEY_RECOVERY_TC_OVERRIDE_FIELDS,
}

_OUTAPP_TESTDATA_RESOLVERS = {
    "user_id": lambda: _require_test_user_id(),
    "zns_phone": lambda: bosvc.DEFAULT_ZNS_PHONE,
    "image_path": lambda: str(bosvc.BANK_TEST_IMAGE_PATH),
    "new_phone": lambda: bosvc.DEFAULT_TEST_PHONE_NUMBER,
    "device_text": lambda: OUTAPP_TC_CONFIG["TC-13"]["extra_fields"][
        "Nhập thông tin thiết bị (VD: Iphone 17, ...)"
    ],
    "device_text_tc16": lambda: OUTAPP_TC_CONFIG["TC-16"]["extra_fields"][
        "Nhập thông tin thiết bị (VD: Iphone 17, ...)"
    ],
}

# freeze-balance TC-02 dùng số tiền CỐ ĐỊNH khác TC-01 (không qua bfsvc.DEFAULT_AMOUNT) — đọc
# thẳng từ FREEZE_TC_CONFIG để không lặp lại literal ở 2 nơi.
_FREEZE_TESTDATA_RESOLVERS = {
    "user_id": lambda: _require_test_user_id(),
    "amount": lambda: bfsvc.DEFAULT_AMOUNT,
    "days": lambda: bfsvc.DEFAULT_FREEZE_DAYS,
    "option_index": lambda: bfsvc.DEFAULT_OPTION_INDEX,
    "amount_tc02": lambda: FREEZE_TC_CONFIG["TC-02"]["amount"],
}

_MONEY_RECOVERY_TESTDATA_RESOLVERS = {
    "user_id": lambda: _require_test_user_id(),
    "type_index": lambda: brsvc.DEFAULT_REQUEST_TYPE_INDEX,
    "department": lambda: brsvc.DEFAULT_DEPARTMENT,
    "amount": lambda: brsvc.DEFAULT_AMOUNT,
    "money_source": lambda: brsvc.DEFAULT_MONEY_SOURCE,
    "attachment_path": lambda: str(brsvc.ATTACHMENT_PATH),
}

_TPE_TESTDATA_RESOLVERS = {
    "user_id": lambda: _require_test_user_id(),
    "info_type": lambda: btpesvc.DEFAULT_INFO_TYPE,
}

_TESTDATA_RESOLVERS_BY_SLUG = {
    "outapp-ticket": _OUTAPP_TESTDATA_RESOLVERS,
    "freeze-balance": _FREEZE_TESTDATA_RESOLVERS,
    "money-recovery": _MONEY_RECOVERY_TESTDATA_RESOLVERS,
    "tpe-transaction": _TPE_TESTDATA_RESOLVERS,
}

MD_EXTENSIONS = ["nl2br", "sane_lists", "fenced_code", "tables"]

# Staleness riêng cho từng regression case — KHÁC _check_staleness() ở trên (so doc .md với
# Confluence): đây chỉ so ngày hôm nay với 1 field "verified" khai tay trên chính case đó, không
# gọi API ngoài nên không cần cache. "verified" là optional, tự điền tay khi verify thật (xem
# spec docs/superpowers/specs/2026-08-21-regression-staleness-badge-design.md) — không backfill
# ngày lịch sử, case nào chưa có ngày thì không hiện badge gì cả (không báo giả).
REGRESSION_STALENESS_DAYS = 60

def _regression_case_staleness(tc):
    verified = tc.get("verified")
    if not tc.get("automated") or not verified:
        return None
    try:
        verified_date = date.fromisoformat(verified)
        days_since = (date.today() - verified_date).days
    except ValueError:
        return None  # ngày khai tay sai định dạng — không hiện badge, không làm sập cả trang feature
    return {
        "verified": verified_date.isoformat(),
        "days_since": days_since,
        "stale": days_since > REGRESSION_STALENESS_DAYS,
    }

def _ekyc_case(tc_id, summary, steps, test_data, pre_condition=None):
    return {
        "id": tc_id, "summary": summary, "highlight": "Yêu cầu KYC",
        "pre_condition": pre_condition or ("Đăng nhập CS Tool QC bằng tài khoản CS có quyền xem Yêu cầu định "
                                           "danh. Chỉ đọc: không bấm duyệt/từ chối hồ sơ."),
        "test_data": test_data,
        "test_steps": [{"step": s, "expected": e, "status": "pending", "key": k} for k, s, e in steps],
        "automated": "single",
    }

def _ekyc_range_data(default=None):
    lo, hi = default or bekycsvc.DEFAULT_RANGE
    return [{"label": "Từ ngày (Ngày tạo)", "value": lo, "key": "date_from"},
            {"label": "Đến ngày (Ngày tạo)", "value": hi, "key": "date_to"}]

_EKYC_OPEN = "Vào Yêu cầu từ người dùng > Yêu cầu định danh > Yêu cầu KYC"

EKYC_REGRESSION_CASES = [
    _ekyc_case("TC-21", "Mở trang Yêu cầu KYC qua menu, kiểm tra bố cục và bộ lọc mặc định", [
        ("menu", _EKYC_OPEN, "Mở trang 'Quản lý yêu cầu định danh', breadcrumb Yêu cầu từ người dùng / Yêu cầu định danh / Yêu cầu KYC"),
        ("tables", "Xem phần kết quả", "Có 2 bảng 'Yêu cầu định danh' và 'Cập nhật định danh'"),
        ("defaults", "Xem bộ lọc mặc định", "Thông tin = Tất cả, Trạng thái = PROCESSING, Ngày tạo kết thúc ở hôm nay"),
    ], [{"label": "Dữ liệu", "value": "Không cần — chỉ mở trang"}]),
    _ekyc_case("TC-22", "Danh sách lựa chọn của bộ lọc Thông tin, Trạng thái, Kyc Source", [
        ("info_types", f"{_EKYC_OPEN} → mở ô Thông tin", "Đủ 4 loại: Tất cả, UserID, Số giấy tờ, Số điện thoại"),
        ("statuses", "Mở ô Trạng thái", "Đủ 10 giá trị: ALL, MANUAL_APPROVE, MANUAL_REJECT, PROCESSING, POSTPONE_REJECT, AUTO_APPROVE, APPROVED, AUTO_REJECT, REJECTED, AUTO_PROCESSING"),
        ("kyc_sources", "Mở ô Kyc Source", "Có danh sách nguồn định danh, gồm '0 - Không xác định.'"),
    ], [{"label": "Dữ liệu", "value": "Không cần — chỉ đọc danh sách lựa chọn"}]),
    _ekyc_case("TC-23", "Tìm Trạng thái ALL trong khoảng Ngày tạo có data", [
        ("search", f"{_EKYC_OPEN} → Trạng thái ALL, Ngày tạo = Từ ngày – Đến ngày → Tìm kiếm", "Có kết quả, bảng hiện 10 dòng/trang (hoặc ít hơn nếu tổng < 10)"),
        ("dates", "Đối chiếu cột Ngày tạo", "Mọi dòng có Ngày tạo nằm trong khoảng đã chọn"),
        ("info_name", "Đối chiếu cột Họ và tên", "Mọi dòng có Họ và tên (không rỗng)"),
        ("info_idnum", "Đối chiếu cột Số giấy tờ", "Mọi dòng có Số giấy tờ (không rỗng)"),
    ], [{"label": "Trạng thái", "value": "ALL"}, *_ekyc_range_data()]),
    _ekyc_case("TC-24", "Lọc theo Trạng thái trả đúng hồ sơ", [
        ("search", f"{_EKYC_OPEN} → chọn Trạng thái, Ngày tạo = Từ ngày – Đến ngày → Tìm kiếm", "Có kết quả"),
        ("verify", "Đối chiếu cột Trạng thái định danh", "Mọi dòng đúng trạng thái đã lọc (AUTO_APPROVE hiển thị AUTO_APPROVED)"),
    ], [{"label": "Trạng thái", "value": "AUTO_APPROVE", "key": "status"}, *_ekyc_range_data()]),
    _ekyc_case("TC-25", "Lọc theo Kyc Source trả đúng hồ sơ", [
        ("search", f"{_EKYC_OPEN} → Trạng thái ALL, chọn Kyc Source, Ngày tạo = Từ ngày – Đến ngày → Tìm kiếm", "Có kết quả"),
        ("verify", "Đối chiếu cột Nguồn yêu cầu", "Mọi dòng đúng nguồn đã lọc"),
    ], [{"label": "Kyc Source (mã đầu, vd '6 - ')", "value": "6 - ", "key": "kyc_source"}, *_ekyc_range_data()]),
    _ekyc_case("TC-26", "Tìm theo UserID, Số điện thoại, Số giấy tờ của 1 hồ sơ có thật", [
        ("userid", f"{_EKYC_OPEN} → Trạng thái ALL, khoảng ngày → lấy hồ sơ đầu tiên; chọn Thông tin = UserID, nhập UserID của hồ sơ → Tìm kiếm", "Kết quả có đúng hồ sơ đó"),
        ("phone", "Chọn Thông tin = Số điện thoại, nhập SĐT của hồ sơ → Tìm kiếm", "Kết quả có đúng hồ sơ đó"),
        ("identity", "Chọn Thông tin = Số giấy tờ, nhập Số giấy tờ của hồ sơ → Tìm kiếm", "Kết quả có đúng hồ sơ đó"),
    ], [{"label": "Hồ sơ tra cứu", "value": "Hồ sơ đầu tiên của kết quả Trạng thái ALL trong khoảng ngày (lấy tự động khi chạy)"}, *_ekyc_range_data()]),
    _ekyc_case("TC-27", "Khoảng Ngày tạo quá 60 ngày bị chặn", [
        ("blocked", f"{_EKYC_OPEN} → Trạng thái ALL, Ngày tạo dài hơn 60 ngày → Tìm kiếm", "API trả returnCode -109 'Thời gian tìm kiếm không thể vượt quá 60 ngày', không trả dữ liệu"),
        ("message", "Xem thông báo trên trang", "Thông báo 'Thời gian tìm kiếm không thể vượt quá 60 ngày' hiện cho cả 2 bảng"),
    ], [{"label": "Trạng thái", "value": "ALL"}, *_ekyc_range_data(bekycsvc.OVER_60_RANGE)]),
    _ekyc_case("TC-28", "Bộ lọc không có hồ sơ nào hiện 'Không tìm thấy dữ liệu phù hợp'", [
        ("empty", f"{_EKYC_OPEN} → chọn Trạng thái không có hồ sơ trong khoảng ngày → Tìm kiếm", "API trả 0 hồ sơ, bảng hiện 'Không tìm thấy dữ liệu phù hợp'"),
    ], [{"label": "Trạng thái (0 hồ sơ trong khoảng mặc định)", "value": "POSTPONE_REJECT", "key": "status"}, *_ekyc_range_data()]),
    _ekyc_case("TC-29", "Xem chi tiết 1 hồ sơ", [
        ("open", f"{_EKYC_OPEN} → Trạng thái ALL, khoảng ngày → Tìm kiếm → bấm Xem ở dòng đầu", "Mở modal 'Chi tiết yêu cầu định danh - <Mã yêu cầu của dòng>'"),
        ("match", "Đối chiếu modal với dòng đã chọn", "Modal có đúng Họ và tên, Số giấy tờ của dòng đó"),
    ], [{"label": "Trạng thái", "value": "ALL"}, *_ekyc_range_data()]),
    _ekyc_case("TC-30", "Xuất EXCEL và Xuất EXCEL (cập nhật)", [
        ("export", f"{_EKYC_OPEN} → Trạng thái ALL, khoảng ngày → Tìm kiếm → bấm Xuất EXCEL", "Tải được file Excel không rỗng, hoặc API exportupgradelevellog trả returnCode 1 (nhận yêu cầu xuất — file gửi bất đồng bộ, cần PO xác nhận nơi nhận)"),
        ("export_update", "Bấm Xuất EXCEL (cập nhật)", "Tải được file Excel không rỗng, hoặc API exportadjustekyclog trả returnCode 1"),
    ], [{"label": "Trạng thái", "value": "ALL"}, *_ekyc_range_data()]),
    _ekyc_case("TC-32", "Dữ liệu mọi dòng đủ thông tin qua nhiều trang", [
        ("search", f"{_EKYC_OPEN} → Trạng thái ALL, khoảng ngày → Tìm kiếm", "API trả > 10 hồ sơ"),
        ("page1", "Đọc trang 1", "Mọi dòng có Mã yêu cầu, Họ và tên, Số giấy tờ (không rỗng)"),
        ("page2", "Sang trang 2", "Mọi dòng có Mã yêu cầu, Họ và tên, Số giấy tờ (không rỗng)"),
        ("page3", "Sang trang 3", "Mọi dòng có Mã yêu cầu, Họ và tên, Số giấy tờ (không rỗng)"),
    ], [{"label": "Trạng thái", "value": "ALL"}, *_ekyc_range_data()]),
    _ekyc_case("TC-33", "Bảng Cập nhật định danh có cột và dòng đủ dữ liệu", [
        ("headers", f"{_EKYC_OPEN} → Trạng thái ALL, khoảng ngày → Tìm kiếm → xem bảng 'Cập nhật định danh'", "Bảng có các cột"),
        ("rows", "Đọc các dòng bảng 2", "Không có dòng trống hoàn toàn"),
    ], [{"label": "Trạng thái", "value": "ALL"}, *_ekyc_range_data()]),
    _ekyc_case("TC-34", "Kết hợp lọc Trạng thái và Kyc Source", [
        ("search", f"{_EKYC_OPEN} → Trạng thái AUTO_APPROVE + Kyc Source '6 - ', khoảng ngày → Tìm kiếm", "Có hồ sơ"),
        ("status", "Đối chiếu cột Trạng thái định danh", "Mọi dòng bắt đầu bằng AUTO_APPROVE"),
        ("source", "Đối chiếu cột Nguồn yêu cầu", "Mọi dòng bắt đầu bằng '6 - '"),
    ], [{"label": "Trạng thái", "value": "AUTO_APPROVE"}, {"label": "Kyc Source", "value": "6 - "}, *_ekyc_range_data()]),
    _ekyc_case("TC-35", "Tìm kiếm lặp 10 lần luôn trả đủ dữ liệu", [
        ("stable_total", f"{_EKYC_OPEN} → Trạng thái ALL, khoảng ngày → Tìm kiếm 10 lần", "Tổng hồ sơ không đổi giữa các lần"),
        ("rows_full", "Đọc trang 1 sau mỗi lần tìm", "Luôn 10 dòng, đủ Họ và tên và Số giấy tờ"),
    ], [{"label": "Trạng thái", "value": "ALL"}, *_ekyc_range_data()]),
    _ekyc_case("TC-36", "Tìm theo UserID của 3 hồ sơ khác nhau", [
        ("user1", f"{_EKYC_OPEN} → Thông tin = UserID của dòng 1 → Tìm kiếm", "Request gửi đúng UserID, ra đúng hồ sơ, có Họ và tên"),
        ("user2", "Lặp với UserID của dòng 2", "Như trên"),
        ("user3", "Lặp với UserID của dòng 3", "Như trên"),
    ], [{"label": "Trạng thái", "value": "ALL"}, *_ekyc_range_data()]),
]

OUTAPP_LIST_USER_ID = "250505000000976"

OUTAPP_LIST_DATE_FROM, OUTAPP_LIST_DATE_TO = "05/10/2026", "12/10/2026"

OUTAPP_LIST_EXPECTED_TICKETS = ["8281791613818105"]

OUTAPP_SEARCH_BY_ID_TICKET = "8371790047539257"

OUTAPP_LIST_TC_GROUP = "Danh sách ticket"

OUTAPP_LIST_TC_RUNNERS = {
    "TC-17": lambda: bosvc.filter_tickets_by_user_and_dates(
        OUTAPP_LIST_USER_ID, OUTAPP_LIST_DATE_FROM, OUTAPP_LIST_DATE_TO, OUTAPP_LIST_EXPECTED_TICKETS),
    "TC-18": lambda: bosvc.search_ticket_by_id(OUTAPP_SEARCH_BY_ID_TICKET, "Hoàn thành"),
}

USER_QUERY_TC_GROUPS = {
    "TC-01": "Thông tin", "TC-02": "Thông tin", "TC-03": "Thông tin", "TC-04": "Thông tin",
    "TC-05": "Thông tin", "TC-06": "Thông tin", "TC-08": "Thông tin", "TC-09": "Thông tin",
    "TC-10": "Thông tin", "TC-20": "Thông tin", "TC-31": "Thông tin",
    "TC-07": "Yêu cầu", "TC-11": "Yêu cầu", "TC-12": "Yêu cầu", "TC-13": "Yêu cầu",
    "TC-17": "Yêu cầu", "TC-18": "Yêu cầu", "TC-19": "Yêu cầu",
    "TC-14": "Hậu kiểm", "TC-15": "Hậu kiểm", "TC-16": "Hậu kiểm",
    **{tc["id"]: "Yêu cầu" for tc in EKYC_REGRESSION_CASES},
}

USER_QUERY_GROUP_ORDER = ["Thông tin", "Yêu cầu", "Hậu kiểm"]

# Key ascii-safe cho DOM id/onclick (tên nhóm thật có dấu + khoảng trắng, không dùng trực tiếp
# làm id HTML được) — dùng chung giữa Jinja và JS (group.py) qua field "group_key" gắn thêm bên
# dưới, KHÔNG phải field "group" (vẫn giữ nguyên tên thật để hiển thị).
USER_QUERY_GROUP_KEYS = {"Thông tin": "thong-tin", "Yêu cầu": "yeu-cau", "Hậu kiểm": "hau-kiem"}

# TC-18 (Reset Profile Level)/TC-19 (Reset KYC) ẩn khỏi mọi nơi của "Thông tin tài khoản" theo
# yêu cầu người vận hành (2026-08-26) — không còn dùng nữa. CHỈ ẩn khỏi UI (tab Regression, "Run
# tất cả"/"Run nhóm", REGRESSION_CASES render) — automation thật (create_and_process_user_request,
# nhánh RESET_REQUEST_TC_TYPES trong user_query_regression_run()) vẫn giữ nguyên, dùng chung với
# TC-17 (vẫn còn dùng) nên không xoá. Bỏ set này (hoặc bớt phần tử) để hiện lại.
USER_QUERY_HIDDEN_TCS = {"TC-18", "TC-19"}

# Gom nhóm test case "Quản lý chứng từ" theo đúng "Loại yêu cầu" thật của CS Tool — lấy trực
# tiếp từ OUTAPP_TC_CONFIG[tc_id]["request_type_label"] (đã là nguồn sự thật duy nhất cho từng
# TC, dùng chung với automation) thay vì khai báo lại 1 map TC → nhóm riêng dễ lệch khi thêm TC
# mới (khác với USER_QUERY_TC_GROUPS ở trên, vốn không có sẵn field tương đương để tái dùng).
OUTAPP_TICKET_GROUP_ORDER = [
    "Xác minh chính chủ", "Reset PIN", "Tái sử dụng số điện thoại", "Mở khóa tài khoản",
    "Thanh lý số dư", "Đóng tài khoản", "Trust Thẻ", "Danh sách ticket",
]

OUTAPP_TICKET_GROUP_KEYS = {
    "Xác minh chính chủ": "xac-minh-chinh-chu",
    "Reset PIN": "reset-pin",
    "Tái sử dụng số điện thoại": "tai-su-dung-sdt",
    "Mở khóa tài khoản": "mo-khoa-tai-khoan",
    "Thanh lý số dư": "thanh-ly-so-du",
    "Đóng tài khoản": "dong-tai-khoan",
    "Trust Thẻ": "trust-the",
    "Danh sách ticket": "danh-sach-ticket",
}

def _with_current_test_data(slug: str, tc: dict, overrides: dict) -> dict:
    """Returns a NEW tc dict whose test_data entries reflect the current override-or-default
    value for every field the Data Test tab can edit under `slug` — never mutates the original
    REGRESSION_CASES entry, since that's shared, module-level state read by every request."""
    fields = TC_OVERRIDE_FIELDS_BY_SLUG.get(slug, {}).get(tc["id"])
    if not fields:
        return tc
    default_by_key = {f["key"]: f["default"] for f in fields}
    new_test_data = []
    for entry in tc["test_data"]:
        entry = dict(entry)
        key = entry.get("key")
        if key and key in default_by_key:
            override_key = (tc["id"], key)
            if override_key in overrides:
                entry["value"] = overrides[override_key]
            else:
                try:
                    entry["value"] = default_by_key[key]()
                except HTTPException:
                    entry["value"] = "(chưa cấu hình OUTAPP_TICKET_TEST_USER_ID)"
        new_test_data.append(entry)
    return {**tc, "test_data": new_test_data}

def _with_real_test_data_values(tc: dict, resolvers: dict, skip_keys=()) -> dict:
    """Returns a NEW tc dict whose test_data entries show the REAL current value (from an
    os.getenv()-backed constant or *_TC_CONFIG literal) instead of symbolic ".env variable name"
    text, for every entry whose "key" matches `resolvers` — never mutates the original
    REGRESSION_CASES entry (shared, module-level state read by every request). Entries with no
    "key", or whose resolver call raises (e.g. .env not configured), keep their original value —
    this must never crash the regression-tab page render."""
    new_test_data = []
    for entry in tc.get("test_data", []):
        if not isinstance(entry, dict):
            new_test_data.append(entry)
            continue
        entry = dict(entry)
        resolver = resolvers.get(entry.get("key"))
        if resolver is not None and entry.get("key") not in skip_keys:
            try:
                entry["value"] = str(resolver())
            except Exception:
                pass
        new_test_data.append(entry)
    return {**tc, "test_data": new_test_data}

# TC cũ của Phong toả (viết tay trong REGRESSION_CASES) → các TC-FB thay thế (cột "Đã có" của
# file test design). TC cũ chỉ còn hiển thị khi CHƯA mọi TC-FB thay thế vừa có handler vừa đang
# "Đã duyệt" trong file test design (bỏ duyệt / thiếu file → TC cũ hiện lại, không mất case nào),
# để không mất automation đang chạy được trong lúc chuyển dần qua 4 đợt.
FREEZE_LEGACY_REPLACED_BY = {
    "TC-01": ["TC-FB-001", "TC-FB-028"],
    "TC-02": ["TC-FB-006"],
    "TC-03": ["TC-FB-056", "TC-FB-065"],
    "TC-04": ["TC-FB-037"],
    "TC-05": ["TC-FB-070", "TC-FB-079"],
}

FREEZE_LEGACY_GROUP = "Regression cũ (chờ chuyển sang TC-FB)"

# TC cũ của Thu hồi tiền → các TC-MR thay thế (cột "Đã có" của file test design). TC-02 và TC-17
# không có trong bảng: case thay thế (TC-MR-006, 051, 056) đang "Chờ dev" nên TC cũ ở lại.
RECOVERY_LEGACY_REPLACED_BY = {
    "TC-01": ["TC-MR-001"],
    "TC-03": ["TC-MR-069"],
    "TC-04": ["TC-MR-102", "TC-MR-114"],
    "TC-16": ["TC-MR-005"],
    "TC-18": ["TC-MR-007"],
    "TC-19": ["TC-MR-008"],
    "TC-20": ["TC-MR-009"],
    "TC-21": ["TC-MR-010", "TC-MR-023", "TC-MR-060"],
    "TC-22": ["TC-MR-011"],
    "TC-23": ["TC-MR-012"],
    "TC-24": ["TC-MR-013"],
    "TC-25": ["TC-MR-014"],
}

RECOVERY_LEGACY_GROUP = "Regression cũ (chờ chuyển sang TC-MR)"

# Feature có tab Automation Test dựng từ file test design: module chứa HANDLERS/run_case, bảng
# TC cũ → TC mới, tên nhóm hiển thị TC cũ còn lại.
TEST_DESIGN_REGRESSION = {
    "freeze-balance": {"module": rfsvc, "legacy": FREEZE_LEGACY_REPLACED_BY,
                       "legacy_group": FREEZE_LEGACY_GROUP},
    "money-recovery": {"module": rrsvc, "legacy": RECOVERY_LEGACY_REPLACED_BY,
                       "legacy_group": RECOVERY_LEGACY_GROUP},
}

def _format_last_run(run):
    if not run:
        return None
    when = datetime.fromisoformat(run["started_at"]).strftime("%d/%m/%Y %H:%M")
    return f"{when} · {run['status'].upper()} · {run['duration_s']}s"

def _test_design_regression_cases(slug):
    """Case TC-FB/TC-MR của tab Regression, dựng từ các dòng "Đã duyệt" trong file test design
    (nguồn duy nhất của nội dung case) + kết quả lần chạy gần nhất trong service_regression_runs."""
    path = _test_design_file(slug)
    if path is None:
        return []
    try:
        last = runsvc.latest(slug)
    except Exception:
        # Lỗi đọc SQLite lịch sử không được làm hỏng cả trang tính năng — case vẫn hiện, chỉ
        # thiếu "Lần chạy gần nhất".
        logger.exception("Không đọc được lịch sử chạy regression %s", slug)
        last = {}
    cases = []
    for r in tdsvc.approved_testcases(path):
        run = last.get(r["id"])
        cases.append({
            "id": r["id"],
            "summary": r["title"],
            "test_data": [
                {"label": "Dữ liệu & tiền điều kiện", "value": r["data"]},
                {"label": "Ưu tiên", "value": r["priority"]},
            ],
            "test_steps": [{
                "step": r["steps"], "expected": r["expected"], "key": "run",
                "actual": run["summary"] if run else "",
                "status": run["status"] if run else "pending",
            }],
            "automated": "single" if r["id"] in TEST_DESIGN_REGRESSION[slug]["module"].HANDLERS else "pending",
            "group": " · ".join(x for x in (r["scenario"], r["scenario_name"]) if x),
            "group_key": re.sub(r"[^a-z0-9]+", "-", r["scenario"].lower()).strip("-"),
            "last_run": _format_last_run(run),
            "staleness": None,
            # Kết quả/lần chạy gần nhất lấy từ SQLite (service_regression_runs) — template không
            # đè bằng localStorage của riêng trình duyệt này khi tải trang.
            "history": True,
        })
    return cases

def _outapp_fresh_user_skip_keys(slug, tc_id):
    """Case Quản lý chứng từ tự tạo user mới ở ① thì dòng UserId giữ mô tả tĩnh (điều kiện đầu),
    không bị thay bằng OUTAPP_TICKET_TEST_USER_ID dùng chung; sau mỗi lần chạy JS ghi user thật."""
    if slug != "outapp-ticket" or not outapp_fixture.enabled():
        return ()
    if (OUTAPP_TC_CONFIG.get(tc_id, {}).get("user_profile") or {}).get("shared_user"):
        return ()
    return ("user_id",)

def _outapp_apply_pool_user(slug, tc):
    """Case Xác minh chính chủ tái dùng user theo hồ sơ (cờ reuse_user): dòng UserId hiện đúng
    user đang được dùng (đọc từ pool) kèm điều kiện đầu, thay vì mô tả chung chung."""
    if slug != "outapp-ticket" or not outapp_fixture.enabled():
        return tc
    cfg = OUTAPP_TC_CONFIG.get(tc["id"]) or {}
    if not cfg.get("reuse_user"):
        return tc
    entry = outapp_fixture.peek_user(cfg.get("user_profile"))
    if not entry:
        return tc
    new_data = []
    for item in tc.get("test_data", []):
        if isinstance(item, dict) and item.get("key") == "user_id":
            desc = entry["description"].split(": ", 1)[-1] if ": " in entry["description"] else entry["description"]
            item = {**item, "value": f"{entry['user_id']} — {desc} (tạo 1 lần, tái dùng ở các lần chạy sau)"}
        new_data.append(item)
    return {**tc, "test_data": new_data}

def _resolved_flat_cases(slug, cases):
    resolvers = _TESTDATA_RESOLVERS_BY_SLUG.get(slug)
    if resolvers:
        cases = [_outapp_apply_pool_user(slug, _with_real_test_data_values(
                     tc, resolvers, _outapp_fresh_user_skip_keys(slug, tc["id"]))) for tc in cases]
    if slug in TC_OVERRIDE_FIELDS_BY_SLUG:
        # Resolvers run first, overrides second — overrides only ever touch keys that
        # slug's TC_OVERRIDE_FIELDS_BY_SLUG entry owns (e.g. tpe-transaction's TC-01
        # "user_id"), so running them after resolvers lets an override win for its own
        # key without clobbering resolver-only display keys like TC-01's "info_type" or
        # TC-02's informational "user_id" (see docstring note at _with_current_test_data
        # call sites above for why the reverse order would silently discard overrides).
        overrides = tdovsvc.list_overrides(slug)
        cases = [_with_current_test_data(slug, tc, overrides) for tc in cases]
    return cases

def _grouped_regression_cases(slug: str) -> list:
    cases = REGRESSION_CASES.get(slug, [])
    if slug in TEST_DESIGN_REGRESSION:
        cfg = TEST_DESIGN_REGRESSION[slug]
        try:
            td_cases = _test_design_regression_cases(slug)
        except Exception:
            # File test design hỏng/không đọc được: vẫn mở được trang, hiện TC cũ như trước.
            logger.exception("Không dựng được case từ file test design %s", slug)
            td_cases = []
        # Chỉ case vừa "Đã duyệt" vừa có handler mới thay được TC cũ (= HANDLERS ∩ đã duyệt).
        handled = {c["id"] for c in td_cases if c["automated"] == "single"}
        legacy = [tc for tc in cases
                  if not set(cfg["legacy"].get(tc["id"], [tc["id"]])) <= handled]
        legacy = [{**tc, "group": cfg["legacy_group"], "group_key": "legacy",
                   "staleness": _regression_case_staleness(tc)}
                  for tc in _resolved_flat_cases(slug, legacy)]
        return td_cases + legacy
    # "Lần chạy gần nhất" của case kiểu cũ lấy từ lịch sử chạy (ghi bởi _recorded_run).
    try:
        last_runs = runsvc.latest(slug)
    except Exception:
        logger.exception("Không đọc được lịch sử chạy regression %s", slug)
        last_runs = {}
    if slug == "user-query":
        cases = [tc for tc in cases if tc["id"] not in USER_QUERY_HIDDEN_TCS]
        tc_groups, group_order, group_keys = USER_QUERY_TC_GROUPS, USER_QUERY_GROUP_ORDER, USER_QUERY_GROUP_KEYS
    elif slug == "outapp-ticket":
        tc_groups = {tc_id: cfg["request_type_label"] for tc_id, cfg in OUTAPP_TC_CONFIG.items()}
        tc_groups.update({tc_id: OUTAPP_LIST_TC_GROUP for tc_id in OUTAPP_LIST_TC_RUNNERS})
        group_order, group_keys = OUTAPP_TICKET_GROUP_ORDER, OUTAPP_TICKET_GROUP_KEYS
    else:
        cases = _resolved_flat_cases(slug, cases)
        return [{**tc, "staleness": _regression_case_staleness(tc),
                 "last_run": _format_last_run(last_runs.get(tc["id"]))} for tc in cases]

    def _sort_key(indexed_tc):
        original_index, tc = indexed_tc
        group = tc_groups.get(tc["id"])
        group_rank = group_order.index(group) if group in group_order else len(group_order)
        return (group_rank, original_index)

    overrides = tdovsvc.list_overrides(slug) if slug == "user-query" else {}
    ordered = sorted(enumerate(cases), key=_sort_key)
    result = []
    for _, tc in ordered:
        if slug == "user-query":
            tc = _with_current_test_data(slug, tc, overrides)
        elif slug in _TESTDATA_RESOLVERS_BY_SLUG:
            tc = _outapp_apply_pool_user(slug, _with_real_test_data_values(
                tc, _TESTDATA_RESOLVERS_BY_SLUG[slug], _outapp_fresh_user_skip_keys(slug, tc["id"])))
        group = tc_groups.get(tc["id"])
        result.append({
            **tc, "group": group, "group_key": group_keys.get(group),
            "staleness": _regression_case_staleness(tc),
            "last_run": _format_last_run(last_runs.get(tc["id"])),
        })
    return result

def _test_design_file(slug):
    feature = MAIN_FEATURES.get(slug)
    if not feature or not feature.get("doc_path"):
        return None
    path = docsvc.test_design_path(feature["doc_path"])
    return path if path.exists() else None

def _require_test_user_id():
    test_user_id = os.getenv("OUTAPP_TICKET_TEST_USER_ID", "")
    if not test_user_id:
        raise HTTPException(status_code=400,
                             detail="Chưa cấu hình OUTAPP_TICKET_TEST_USER_ID trong .env")
    return test_user_id

# TC-08 cũng là ngoại lệ GHI thật (đánh dấu/bỏ đánh dấu "Nghi ngờ gian lận" qua modal "Ghi chú
# khách hàng") — người vận hành yêu cầu dùng đúng chuỗi "test" làm nội dung ghi chú.
USER_QUERY_FRAUD_COMMENT = "test"

# TC-09 — khóa/mở khóa dịch vụ tài chính MMF (KHÁC lock tổng account ở TC-07) — xem
# browser_userquery.toggle_mmf_lock(). Hàm tự đảo chiều theo trạng thái thật đang hiển thị, nên
# gọi 2 lần liên tiếp với 2 lý do khác nhau luôn tự trả về đúng trạng thái gốc.
USER_QUERY_MMF_TOGGLE_REASON = "Test tự động - CE Agent regression TC-09 (kiểm tra khóa/mở khóa MMF)"
