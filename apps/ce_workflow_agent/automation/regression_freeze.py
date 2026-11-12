"""Regression Phong toả số dư sinh từ bộ test design đã duyệt (TC-FB-xxx) — xem spec
docs/superpowers/specs/2026-10-04-freeze-regression-from-test-design-design.md.

Nội dung case (bước, kết quả mong đợi) nằm ở docs/features/test_design/freeze_balance.md; file
này CHỈ chứa phần chạy: mỗi handler thao tác thật trên CS Tool QC rồi ghi từng kiểm tra qua
ctx.check(). run_case() gom kiểm tra thành PASS/FAIL, bọc timeout + trace như các module
browser_*.py khác. Thao tác UI dùng chung nằm ở freeze_form.py. Phần lõi (Ctx, run_case, khoá,
chặn non-QC) nằm ở regression_core.py, dùng chung với Thu hồi tiền."""

import asyncio
import re
from datetime import datetime, timedelta
from pathlib import Path
from app_paths import APP_DIR

from automation import browser_freeze as bfsvc
from automation import freeze_fixture as ffix
from automation import freeze_form as ff
from automation import regression_core as core
from services import service_test_design as tdsvc
from automation.regression_core import CaseAbort, Ctx, summarize  # noqa: F401 — tên cũ dùng trong handler/test

CASE_TIMEOUT_S = core.CASE_TIMEOUT_S
DEBUG_DUMP_TIMEOUT_S = core.DEBUG_DUMP_TIMEOUT_S
DEBUG_DIR = APP_DIR
HANDLERS = {}


def handler(tc_id):
    def register(fn):
        HANDLERS[tc_id] = fn
        return fn
    return register


async def _default_open_page():
    """Mở tab freeze của browser dùng chung VÀ đăng nhập CS Tool trước khi bấm giờ case: chờ SSO
    (_ensure_logged_in() có thể chờ ~5 phút người vận hành đăng nhập) không bị tính vào
    CASE_TIMEOUT_S. Handler gọi lại ff.open_create_form() → _ensure_logged_in() lần nữa, lúc đó
    session đã sẵn nên chỉ là điều hướng qua menu."""
    await bfsvc._session.ensure_ready()
    page = bfsvc._session.page
    await bfsvc._ensure_logged_in(page)
    return page


async def run_case(tc_id, fixture=None, open_page=None):
    # Đọc CASE_TIMEOUT_S / DEBUG_DUMP_TIMEOUT_S / bfsvc.CS_ROOT_URL lúc gọi (test patch các tên này).
    return await core.run_case(
        tc_id, HANDLERS, fixture=fixture or ffix.fixture,
        open_page=open_page or _default_open_page, cs_url=bfsvc.CS_ROOT_URL, label="TC-FB",
        trace_name="freeze-regression", debug_prefix=DEBUG_DIR / "_debug_freeze_regression",
        timeout_s=CASE_TIMEOUT_S, dump_timeout_s=DEBUG_DUMP_TIMEOUT_S,
        on_finish=None if open_page else bfsvc._session.schedule_idle_close,
    )


TEST_DESIGN_FILE = APP_DIR / "docs" / "features" / "test_design" / "freeze_balance.md"
# Tên cột danh sách và nhãn trang chi tiết — đối chiếu với kết quả dò DOM ở Task 6.
COL = {"requested": "Số tiền yêu cầu", "frozen": "Số tiền phong toả", "type": "Loại phong toả",
       "status": "Trạng thái", "actions": "Tác vụ", "description": "Mô tả chi tiết"}
DETAIL = {"created": "Ngày tạo", "expiry": "Thời hạn phong toả",
          "attachments": "Chứng từ đính kèm", "description": "Mô tả chi tiết"}
FAILED_NOTICE = "Tạo ticket thất bại"
UNKNOWN_USER = "999999999999999"


async def _form_for(ctx, user_id):
    await ff.open_create_form(ctx.page)
    info = await ff.fill_user(ctx.page, user_id)
    if not info["zas_id"]:
        raise CaseAbort(f"UserID {user_id} không có ZasID trên form — dữ liệu test chưa đúng")
    return info


def _request_ids(result):
    return [rid for rid in (ff.request_id_of(p) for p in ff.create_calls(result)) if rid]


async def _expect_blocked(ctx, user_id, result, field, field_name, expected_error=None, before=None):
    """Kiểm tra form chặn không tạo ticket. Verify Task 6: số tiền 0 trả response lỗi KHÔNG có
    request_id nhưng backend vẫn lưu ticket hỏng — nên ngoài request_id trong response còn đếm lại
    danh sách ticket của UserID (`before` = số ticket đếm trước khi mở form)."""
    # Đọc lỗi dưới field TRƯỚC khi đóng form (đếm danh sách sẽ rời khỏi form).
    err = await ff.field_error(ctx.page, field)
    await ff.close_form(ctx.page)
    rids = _request_ids(result)
    new = 0
    if user_id and before is not None:
        new = max(0, await ff.ticket_count(ctx.page, user_id) - before)
    created = bool(rids) or new > 0
    if created and user_id:
        ctx.fixture.mark_dirty(user_id)
    if created:
        actual = (f"{max(new, len(rids))} ticket mới trên danh sách "
                  f"(Request ID: {', '.join(rids) or 'không có trong response'})")
    else:
        actual = "không tạo"
    ctx.check("Không tạo ticket", "không có ticket mới", actual, ok=not created)
    if expected_error:
        ctx.check(f"Lỗi dưới {field_name}", expected_error, err or "(không có lỗi)")
    else:
        ctx.check(f"Có lỗi dưới {field_name}", "có thông báo lỗi", err or "(không có lỗi)", ok=bool(err))


def _check_failed_notice(ctx, result):
    shown = " | ".join(result["notices"]) or "(không có thông báo)"
    ctx.check("Popup góc phải báo lỗi", f"Lỗi - {FAILED_NOTICE}", shown,
              ok=any(FAILED_NOTICE in n for n in result["notices"]))


def _check_no_create_call(ctx, result):
    calls = ff.create_calls(result)
    ctx.check("Không gọi ticket:create", "0 lần gọi", f"{len(calls)} lần gọi", ok=not calls)


@handler("TC-FB-002")
async def tc_002(ctx):
    page = ctx.page
    await ff.open_create_form(page)
    ctx.check("Tiêu đề form", "Tạo yêu cầu phong toả số dư ví", await ff.modal_title(page))
    ctx.check("Số tiền mặc định", "1,000", await ff.amount_value(page))
    ctx.check("Số ngày mặc định", "30", await ff.days_value(page))
    ctx.check("Số dư ví", "0", await ff.balance_text(page))
    ctx.check("ZasID", "", await ff.control_value(page, "zasId"))
    locked = [await ff.is_locked(page, "balance"), await ff.is_locked(page, "zasId")]
    ctx.check("Số dư ví và ZasID bị khoá", "khoá cả 2", locked, ok=all(locked))
    ctx.check("Option Loại phong toả khi số dư 0", [ff.NEGATIVE], await ff.dropdown_options(page, "blockadeType"))
    for field, name in (("type", "Loại yêu cầu"), ("department", "Nguồn tiếp nhận"), ("reason", "Lý do")):
        ph = await ff.placeholder_text(page, field)
        ctx.check(f"Placeholder {name}", "- Chọn ... -", ph or "(trống)",
                  ok=ph.startswith("- Chọn") and ph.endswith("-"))
    boxes = await ff.zms_checkboxes(page)
    ctx.check("2 checkbox ZMS đều tick", "2 ô, đều tick", boxes,
              ok=len(boxes) == 2 and all(checked for _, checked in boxes))
    want = ["UserID", "ZasID", "Loại phong toả", "Loại yêu cầu", "Nguồn tiếp nhận", "Lý do"]
    got = await ff.required_labels(page)
    ctx.check("Dấu bắt buộc", ", ".join(want), ", ".join(got), ok=all(w in got for w in want))
    buttons = await ff.modal_buttons(page)
    ctx.check("Nút Huỷ và Tạo", "Huỷ, Tạo", ", ".join(buttons),
              ok="Tạo" in buttons and any(b in ("Huỷ", "Hủy") for b in buttons))
    await ff.close_form(page)


@handler("TC-FB-008")
async def tc_008(ctx):
    page = ctx.page
    user_id = await ctx.shared_user()
    info = await _form_for(ctx, user_id)
    x = ff.money(info["balance"])
    if not x:
        raise CaseAbort(f"Số dư ví đọc được không hợp lệ: {info['balance']!r}")
    await ff.set_amount(page, x + 1000)
    ctx.check(f"Số tiền {x + 1000:,} (lớn hơn số dư) → Loại phong toả", ff.NEGATIVE, await ff.blockade_value(page))
    await ff.set_amount(page, 1000)
    opts = await ff.dropdown_options(page, "blockadeType")
    ctx.check("Sửa về 1,000 → dropdown có lại 2 option", 2, len(opts))
    ctx.check("Sửa về 1,000 → giá trị tự về", ff.POSITIVE, await ff.blockade_value(page))
    await ff.close_form(page)


@handler("TC-FB-010")
async def tc_010(ctx):
    page = ctx.page
    await ff.open_create_form(page)
    info = await ff.fill_user(page, UNKNOWN_USER)
    err = await ff.field_error(page, "userId")
    ctx.check("Thông báo dưới UserID (BUG-FB-05 nếu trống)", "UserID không chính xác", err or "(không có)")
    ctx.check("Số dư ví", "0", info["balance"], ok=ff.money(info["balance"]) in (0, None))
    ctx.check("ZasID", "", info["zas_id"])
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    result = await ff.submit(page)
    zas_err = await ff.field_error(page, "zasId")
    ctx.check("Bấm Tạo bị chặn tại ZasID", "có lỗi dưới ZasID", zas_err or "(không có lỗi)", ok=bool(zas_err))
    _check_no_create_call(ctx, result)
    _check_failed_notice(ctx, result)
    await ff.close_form(page)


@handler("TC-FB-012")
async def tc_012(ctx):
    page = ctx.page
    await ff.open_create_form(page)
    await ff.type_into(page, "userId", "1")
    await ff.type_into(page, "userId", "")
    await ff.blur(page)
    ctx.check("Thông báo dưới UserID", "Vui lòng nhập UserID", await ff.field_error(page, "userId") or "(không có)")
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    result = await ff.submit(page)
    _check_no_create_call(ctx, result)
    _check_failed_notice(ctx, result)
    await ff.close_form(page)


@handler("TC-FB-013")
async def tc_013(ctx):
    page = ctx.page
    await ff.open_create_form(page)
    seen = await ff.type_into(page, "amount", "abc")
    ctx.check("Ô không nhận chữ khi gõ", "không xuất hiện chữ", seen,
              ok=not any(re.search(r"[A-Za-z]", s) for s in seen))
    await ff.blur(page)
    ctx.check("Giá trị sau khi rời ô", "0", await ff.amount_value(page))
    await ff.close_form(page)


@handler("TC-FB-014")
async def tc_014(ctx):
    page = ctx.page
    await ff.open_create_form(page)
    seen = await ff.type_into(page, "amount", "1000.5")
    ctx.check('Ô không nhận dấu "." khi gõ', 'không có "."', seen, ok=not any("." in s for s in seen))
    await ff.blur(page)
    value = await ff.amount_value(page)
    ctx.check('Giá trị sau khi rời ô (dấu "." bị bỏ, chỉ giữ chữ số)', "10,005", value, ok=ff.money(value) == 10005)
    await ff.close_form(page)


@handler("TC-FB-015")
async def tc_015(ctx):
    page = ctx.page
    user_id = await ctx.shared_user()
    await _form_for(ctx, user_id)
    seen = await ff.type_into(page, "amount", "-1000")
    ctx.check('Ô không nhận dấu "-" khi gõ', 'không có "-"', seen, ok=not any("-" in s for s in seen))
    await ff.blur(page)
    value = await ff.amount_value(page)
    ctx.check('Giá trị sau khi rời ô (dấu "-" bị bỏ, chỉ giữ chữ số)', "1,000", value,
              ok="-" not in value and ff.money(value) == 1000)
    ctx.note("Bước 3 (bấm Tạo) không có kết quả mong đợi riêng nên không bấm, tránh tạo ticket "
             "thừa trên user test.")
    # Dán/paste: cũng bị bỏ dấu "-" như gõ phím (đúng thiết kế) — chỉ ghi chú giá trị đọc được.
    await ff.set_amount(page, "-1000")
    ctx.note(f'Dán "-1000" bằng paste → ô hiển thị "{await ff.amount_value(page)}"')
    await ff.close_form(page)


@handler("TC-FB-016")
async def tc_016(ctx):
    page = ctx.page
    user_id = await ctx.shared_user()
    before = await ff.ticket_count(page, user_id)
    await _form_for(ctx, user_id)
    await ff.set_amount(page, 0)
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    result = await ff.submit(page)
    await _expect_blocked(ctx, user_id, result, "amount", "Số tiền", "Số tiền phải lớn hơn 0",
                          before=before)
    _check_failed_notice(ctx, result)
    await ff.close_form(page)


@handler("TC-FB-019")
async def tc_019(ctx):
    page = ctx.page
    user_id = await ctx.shared_user()
    before = await ff.ticket_count(page, user_id)
    await _form_for(ctx, user_id)
    await ff.type_into(page, "amount", "")
    await ff.blur(page)
    value = await ff.amount_value(page)
    ctx.check("Ô Số tiền sau khi xoá trắng không tự về 0", "(trống)", value or "(trống)", ok=value == "")
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    result = await ff.submit(page)
    await _expect_blocked(ctx, user_id, result, "amount", "Số tiền", before=before)
    await ff.close_form(page)


@handler("TC-FB-020")
async def tc_020(ctx):
    page = ctx.page
    for value in ("abc", "1000.5", " 500 "):
        user_id = await ctx.shared_user()  # user mới nếu lần trước lỡ tạo được ticket
        before = await ff.ticket_count(page, user_id)
        await _form_for(ctx, user_id)
        await ff.set_days(page, value)
        await ff.select_category(page, *ff.DEFAULT_CATEGORY)
        result = await ff.submit(page)
        await _expect_blocked(ctx, user_id, result, "freezePeriod", f'Số ngày (nhập "{value}", BUG-FB-04)',
                              before=before)
        await ff.close_form(page)


@handler("TC-FB-024")
async def tc_024(ctx):
    page = ctx.page
    user_id = await ctx.shared_user()
    before = await ff.ticket_count(page, user_id)
    await _form_for(ctx, user_id)
    await ff.set_days(page, "")
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    result = await ff.submit(page)
    await _expect_blocked(ctx, user_id, result, "freezePeriod", "Số ngày (không được bỏ trống)",
                          before=before)
    await ff.close_form(page)


def _check_options(ctx, name, expected, actual):
    """So danh sách option ĐÚNG THỨ TỰ: "đúng danh sách theo bảng mã" gồm cả thứ tự trong bảng mã
    (quyết định của controller). Lệch thứ tự hiện ❌ với cả 2 danh sách để người đọc thấy rõ."""
    ctx.check(name, list(expected), list(actual))


@handler("TC-FB-025")
async def tc_025(ctx):
    page = ctx.page
    tree = tdsvc.category_tree(TEST_DESIGN_FILE)
    await ff.open_create_form(page)
    ctx.check("Nguồn tiếp nhận trước khi chọn Loại", [], await ff.dropdown_options(page, "department"))
    ctx.check("Lý do trước khi chọn Loại", [], await ff.dropdown_options(page, "reason"))
    _check_options(ctx, "Loại yêu cầu có đúng 5 option", tree, await ff.dropdown_options(page, "type"))
    for type_, departments in tree.items():
        await ff.select_text(page, "type", type_)
        _check_options(ctx, f"Nguồn của {type_}", departments, await ff.dropdown_options(page, "department"))
        for department, reasons in departments.items():
            await ff.select_text(page, "department", department)
            _check_options(ctx, f"Lý do của {type_} / {department}", reasons,
                           await ff.dropdown_options(page, "reason"))
    await ff.close_form(page)


@handler("TC-FB-026")
async def tc_026(ctx):
    page = ctx.page
    await ff.open_create_form(page)
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    await ff.select_text(page, "type", "Giao dịch gian lận")
    for field, name in (("department", "Nguồn tiếp nhận"), ("reason", "Lý do")):
        chosen = await ff.selected_text(page, field)
        ph = await ff.placeholder_text(page, field)
        ctx.check(f"{name} reset về placeholder", "- Chọn ... -", chosen or ph or "(trống)",
                  ok=not chosen and ph.startswith("- Chọn"))
    await ff.close_form(page)


@handler("TC-FB-027")
async def tc_027(ctx):
    page = ctx.page
    type_, department, reason = ff.DEFAULT_CATEGORY
    cases = (("reason", "Lý do", (type_, department, None)),
             ("department", "Nguồn tiếp nhận", (type_, None, None)),
             ("type", "Loại yêu cầu", (None, None, None)))
    for field, name, chosen in cases:
        user_id = await ctx.shared_user()
        before = await ff.ticket_count(page, user_id)
        await _form_for(ctx, user_id)
        if chosen[0]:
            await ff.select_category(page, *chosen)
        result = await ff.submit(page)
        await _expect_blocked(ctx, user_id, result, field, f"{name} (bỏ trống)", before=before)
        await ff.close_form(page)


# ---- Task 8: case tạo ticket thật (user test mới) rồi kiểm tra danh sách / chi tiết / số dư ----

def _expect_created(ctx, user_id, result):
    calls = ff.create_calls(result)
    rid = ff.request_id_of(calls[0]) if calls else None
    err = ff.error_dto_of(calls[0]) if calls else "không gọi API tạo"
    if rid:
        ctx.fixture.mark_dirty(user_id)
    ctx.check("Tạo ticket thành công", "có Request ID, error_dto rỗng",
              f"Request ID {rid}, error_dto={err}", ok=bool(rid) and not err)
    if not rid:
        raise CaseAbort("Không tạo được ticket nên không kiểm tra tiếp")
    ctx.note(f"UserID {user_id} — Request ID {rid}")
    return rid


def _check_row(ctx, row, column, expected, as_money=False):
    actual = row.get(column)
    if actual is None:
        ctx.check(column, expected, f"(không có cột {column})", ok=False)
    elif as_money:
        # Danh sách hiện số tiền không định dạng ("1000") — so theo giá trị số.
        ctx.check(column, f"{expected:,}", actual, ok=ff.money(actual) == expected)
    else:
        ctx.check(column, expected, actual)


async def _create(ctx, user_id, amount=None, description=True):
    """Mở form cho user, (đặt số tiền), chọn danh mục mặc định, (mô tả), bấm Tạo, trả về
    (request_id, info form, loại phong toả lúc bấm)."""
    page = ctx.page
    info = await _form_for(ctx, user_id)
    if amount is not None:
        await ff.set_amount(page, amount)
    blockade = await ff.blockade_value(page)
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    if description:
        await ff.set_description(page, ctx.description)
    rid = _expect_created(ctx, user_id, await ff.submit(page))
    return rid, info, blockade


@handler("TC-FB-001")
async def tc_001(ctx):
    page = ctx.page
    user_id = await ctx.fresh_user(100_000)
    info = await _form_for(ctx, user_id)
    ctx.check("Số dư ví tự điền", "100,000", info["balance"], ok=ff.money(info["balance"]) == 100_000)
    ctx.check("ZasID tự điền", "có giá trị", info["zas_id"], ok=bool(info["zas_id"]))
    ctx.check("Loại phong toả mặc định", ff.POSITIVE, await ff.blockade_value(page))
    ctx.check("Số tiền giữ mặc định", "1,000", await ff.amount_value(page))
    ctx.check("Số ngày giữ mặc định", "30", await ff.days_value(page))
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    await ff.set_description(page, ctx.description)
    rid = _expect_created(ctx, user_id, await ff.submit(page))
    row = await ff.find_row(page, rid, user_id)
    _check_row(ctx, row, COL["requested"], 1000, as_money=True)
    _check_row(ctx, row, COL["frozen"], 1000, as_money=True)
    _check_row(ctx, row, COL["type"], ff.POSITIVE)
    _check_row(ctx, row, COL["status"], "Đã phong toả")
    actions = row.get(COL["actions"], "")
    ctx.check("Tác vụ có Mở phong toả và Xem chi tiết", "Mở phong toả, Xem chi tiết", actions or "(trống)",
              ok="Mở phong toả" in actions and "Xem chi tiết" in actions)


@handler("TC-FB-003")
async def tc_003(ctx):
    page = ctx.page
    user_id = await ctx.fresh_user(100_000)
    info = await _form_for(ctx, user_id)
    x = ff.money(info["balance"])
    if not x:
        raise CaseAbort(f"Số dư ví đọc được không hợp lệ: {info['balance']!r}")
    await ff.set_amount(page, x)
    ctx.check(f"Số tiền = số dư {x:,} → Loại phong toả", ff.POSITIVE, await ff.blockade_value(page))
    ctx.check("Loại phong toả vẫn có 2 option", 2, len(await ff.dropdown_options(page, "blockadeType")))
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    await ff.set_description(page, ctx.description)
    rid = _expect_created(ctx, user_id, await ff.submit(page))
    row = await ff.find_row(page, rid, user_id)
    _check_row(ctx, row, COL["frozen"], x, as_money=True)
    _check_row(ctx, row, COL["type"], ff.POSITIVE)


@handler("TC-FB-004")
async def tc_004(ctx):
    user_id = await ctx.fresh_user(100_000)
    rid, _, _ = await _create(ctx, user_id)
    detail = await ff.open_detail(ctx.page, rid, user_id)
    created = ff.parse_cs_time(detail.get(DETAIL["created"]))
    expiry = ff.parse_cs_time(detail.get(DETAIL["expiry"]))
    want = created + timedelta(days=30) if created else None
    ctx.check("Thời hạn phong toả = Ngày tạo + 30 ngày, cùng giờ phút giây",
              want.strftime("%H:%M:%S - %d/%m/%Y") if want else f"(không đọc được {DETAIL['created']})",
              detail.get(DETAIL["expiry"], f"(không có {DETAIL['expiry']})"),
              ok=bool(want and expiry and expiry == want))


@handler("TC-FB-005")
async def tc_005(ctx):
    page = ctx.page
    user_id = await ctx.fresh_user(100_000)
    rid1, _, b1 = await _create(ctx, user_id, amount=60_000)
    ctx.check("Ticket 1 (60,000 / số dư 100,000) → Loại phong toả", ff.POSITIVE, b1)
    info2 = await _form_for(ctx, user_id)
    ctx.note(f"Ticket 1: {rid1}. Form ticket 2 hiển thị Số dư ví {info2['balance']}")
    await ff.set_amount(page, 60_000)
    b2 = await ff.blockade_value(page)
    ctx.check("Ticket 2 phân loại theo số dư khả dụng còn lại (40,000 < 60,000)", ff.NEGATIVE, b2)
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    await ff.set_description(page, ctx.description)
    rid2 = _expect_created(ctx, user_id, await ff.submit(page))
    _check_row(ctx, await ff.find_row(page, rid2, user_id), COL["type"], ff.NEGATIVE)


@handler("TC-FB-006")
async def tc_006(ctx):
    page = ctx.page
    user_id = await ctx.fresh_user(100_000)
    await _form_for(ctx, user_id)
    await ff.set_amount(page, 999_999_999_999)
    ctx.check("Dropdown Loại phong toả chỉ còn", [ff.NEGATIVE], await ff.dropdown_options(page, "blockadeType"))
    ctx.check("Loại phong toả tự chọn", ff.NEGATIVE, await ff.blockade_value(page))
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    await ff.set_description(page, ctx.description)
    rid = _expect_created(ctx, user_id, await ff.submit(page))
    row = await ff.find_row(page, rid, user_id)
    _check_row(ctx, row, COL["type"], ff.NEGATIVE)
    _check_row(ctx, row, COL["frozen"], 999_999_999_999, as_money=True)
    _check_row(ctx, row, COL["status"], "Đã phong toả")


@handler("TC-FB-007")
async def tc_007(ctx):
    page = ctx.page
    user_id = await ctx.fresh_user(100_000)
    info = await _form_for(ctx, user_id)
    x = ff.money(info["balance"])
    if not x:
        raise CaseAbort(f"Số dư ví đọc được không hợp lệ: {info['balance']!r}")
    await ff.set_amount(page, x + 1)
    ctx.check(f"Số tiền {x + 1:,} → chỉ còn option", [ff.NEGATIVE], await ff.dropdown_options(page, "blockadeType"))
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    await ff.set_description(page, ctx.description)
    rid = _expect_created(ctx, user_id, await ff.submit(page))
    _check_row(ctx, await ff.find_row(page, rid, user_id), COL["type"], ff.NEGATIVE)


@handler("TC-FB-009")
async def tc_009(ctx):
    user_id = await ctx.fresh_user(100_000)
    before = await ff.account_balances(user_id)
    ctx.note(f"Trước khi phong toả: {before}")
    await _create(ctx, user_id, amount=10_000)
    await asyncio.sleep(3)
    after = await ff.account_balances(user_id)
    ctx.note(f"Sau khi phong toả: {after}")
    for needles, delta, name in ((("bị phong toả",), 10_000, "Số dư bị phong toả tăng 10,000"),
                                 (("khả dụng",), -10_000, "Số dư khả dụng giảm 10,000"),
                                 (("số dư ví",), 0, "Số dư Ví không đổi")):
        b, a = ff.pick(before, *needles), ff.pick(after, *needles)
        ctx.check(name, f"chênh {delta:+,}", f"{b} → {a}",
                  ok=a is not None and b is not None and a - b == delta)


@handler("TC-FB-017")
async def tc_017(ctx):
    user_id = await ctx.fresh_user(100_000)
    rid, _, _ = await _create(ctx, user_id, amount=1)
    _check_row(ctx, await ff.find_row(ctx.page, rid, user_id), COL["frozen"], 1, as_money=True)


@handler("TC-FB-028")
async def tc_028(ctx):
    user_id = await ctx.fresh_user(100_000)
    rid, _, _ = await _create(ctx, user_id, description=False)
    detail = await ff.open_detail(ctx.page, rid, user_id)
    for key in ("attachments", "description"):
        label = DETAIL[key]
        value = detail.get(label)
        ctx.check(f"{label} trống", "(trống)", value if value is not None else f"(không có nhãn {label})",
                  ok=value is not None and ff.is_blank(value))


@handler("TC-FB-033")
async def tc_033(ctx):
    page = ctx.page
    # Ký tự cuối KHÔNG được là khoảng trắng: verify sống 04/10 chuỗi cắt [:300] cũ kết thúc bằng
    # " " nên ô danh sách (innerText, đã strip) luôn lệch 1 dấu cách dù dữ liệu lưu đủ.
    text300 = ("Mô tả kiểm thử biên 300 ký tự CE Agent. " * 10)[:299] + "#"
    user_id = await ctx.fresh_user(100_000)
    await _form_for(ctx, user_id)
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    await ff.set_description(page, text300)
    rid = _expect_created(ctx, user_id, await ff.submit(page))
    _check_row(ctx, await ff.find_row(page, rid, user_id), COL["description"], text300)
    # Phần 301 ký tự: đếm ticket TRƯỚC khi mở form để phát hiện ticket lỡ được lưu.
    other = await ctx.shared_user()
    before = await ff.ticket_count(page, other)
    await _form_for(ctx, other)
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    await ff.set_description(page, text300 + "x")
    await ff.blur(page)
    result = await ff.submit(page)
    await _expect_blocked(ctx, other, result, "description", "Mô tả (301 ký tự)",
                          "Mô tả không được vượt quá 300 ký tự", before=before)
    await ff.close_form(page)


@handler("TC-FB-036")
async def tc_036(ctx):
    page = ctx.page
    user_id = await ctx.fresh_user(100_000)
    await _form_for(ctx, user_id)
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    await ff.set_description(page, ctx.description)
    result = await ff.submit(page, clicks=3, wait_ms=6000)
    await ff.close_form(page)
    rids = _request_ids(result)
    if rids:
        ctx.fixture.mark_dirty(user_id)
    # User mới chưa có ticket nào — số dòng trên danh sách chính là số ticket được tạo (bắt cả
    # ticket lưu mà response không trả request_id, như bug số tiền 0 ở Task 6).
    count = await ff.ticket_count(page, user_id)
    ctx.check("Bấm Tạo 3 lần nhanh → số ticket được tạo", 1,
              f"{count} dòng trên danh sách, {len(rids)} Request ID trong response "
              f"({', '.join(rids) or 'không có'})",
              ok=count == 1 and len(rids) <= 1)
    ctx.check("Nút bị khoá hoặc loading khi đang chờ", "khoá/loading",
              f"{'khoá/loading' if result['button_busy'] else 'không khoá, không loading'} "
              f"(bấm được {result.get('clicked', '?')}/3 lần trước khi form đóng)",
              ok=result["button_busy"])


# ---- Task 9: chứng từ đính kèm (định dạng, dung lượng, số lượng) ----
# "Được nhận" = upload-file trả thành công (item antd trạng thái done), không chỉ có tên trong danh
# sách: verify sống Task 9, file bị nginx trả 413 vẫn nằm lại danh sách ở trạng thái uploading.

def _upload_text(up):
    items = ", ".join(f"{name} ({status or '?'})" for name, status in up["items"]) or "danh sách trống"
    msgs = " | ".join(m.replace("\n", " - ") for m in up["messages"]) or "(không có)"
    http = f"; HTTP upload-file: {', '.join(map(str, up['uploads']))}" if up["uploads"] else ""
    return f"{items}; thông báo: {msgs}{http}"


SIZE_WORDS = ("dung lượng", "mb", "kích thước", "quá lớn")


@handler("TC-FB-029")
async def tc_029(ctx):
    page = ctx.page
    files = await asyncio.to_thread(ffix.doc_files)
    paths = list(files.values())
    for batch in (paths[:5], paths[5:]):  # tối đa 5 file mỗi ticket
        user_id = await ctx.fresh_user(100_000)
        await _form_for(ctx, user_id)
        up = await ff.upload(page, batch)
        names = ", ".join(p.name for p in batch)
        ctx.check(f"Nhận đủ {len(batch)} file ({names})", f"{len(batch)} file upload thành công",
                  f"{up['done']} file thành công — {_upload_text(up)}", ok=up["done"] == len(batch))
        await ff.select_category(page, *ff.DEFAULT_CATEGORY)
        await ff.set_description(page, ctx.description)
        rid = _expect_created(ctx, user_id, await ff.submit(page))
        await ff.open_detail(page, rid, user_id)
        shown = await ff.attachment_names(page)
        for p in batch:
            if p.name not in shown:
                # Không bấm/chờ link không có (mỗi lần chờ tốn cả timeout, 8 file vượt 300s).
                ctx.check(f"Tải lại {p.name}", "đúng tên và nội dung",
                          f"không có file trong Chứng từ đính kèm (đang hiện: {', '.join(shown) or 'trống'})",
                          ok=False)
                continue
            name, data = await ff.download_attachment(page, p.name)
            ctx.check(f"Tải lại {p.name}", "đúng tên và nội dung",
                      f"{name}, {len(data)} bytes", ok=name == p.name and data == p.read_bytes())
        await ff.close_form(page)


@handler("TC-FB-030")
async def tc_030(ctx):
    page = ctx.page
    await ff.open_create_form(page)
    for p in await asyncio.to_thread(ffix.invalid_files):
        before = await ff.upload_count(page)
        up = await ff.upload(page, [p])
        ctx.check(f"Chặn file {p.suffix}", "không vào danh sách, có thông báo",
                  f"{up['count'] - before} file thêm vào — {_upload_text(up)}",
                  ok=up["count"] == before and bool(up["messages"]))
    await ff.close_form(page)


@handler("TC-FB-031")
async def tc_031(ctx):
    page = ctx.page
    small = await asyncio.to_thread(ffix.sized_pdf, "2.9MB")
    big = await asyncio.to_thread(ffix.sized_pdf, "3.1MB")
    await ff.open_create_form(page)
    up = await ff.upload(page, [small])
    ctx.check("pdf 2,9MB được nhận", "upload thành công", _upload_text(up),
              ok=(small.name, "done") in [tuple(i) for i in up["items"]])
    before = up["count"]
    up = await ff.upload(page, [big])
    size_msg = any(w in m.casefold() for m in up["messages"] for w in SIZE_WORDS)
    ctx.check("pdf 3,1MB bị chặn với thông báo vượt dung lượng",
              "không vào danh sách, có thông báo vượt dung lượng", _upload_text(up),
              ok=up["count"] == before and big.name not in [n for n, _ in up["items"]] and size_msg)
    await ff.close_form(page)


@handler("TC-FB-032")
async def tc_032(ctx):
    page = ctx.page
    pngs = await asyncio.to_thread(ffix.png_files, 6)
    await ff.open_create_form(page)
    up = await ff.upload(page, pngs[:5])
    ctx.check("5 file png được nhận", "5 file upload thành công",
              f"{up['done']} file thành công — {_upload_text(up)}", ok=up["done"] == 5)
    up = await ff.upload(page, pngs[5:])
    ctx.check("File thứ 6 bị chặn", "vẫn 5 file", f"{up['count']} file — {_upload_text(up)}",
              ok=up["count"] == 5 and pngs[5].name not in [n for n, _ in up["items"]])
    await ff.close_form(page)
