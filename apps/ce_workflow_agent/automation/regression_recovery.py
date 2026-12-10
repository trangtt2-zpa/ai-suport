"""Regression Thu hồi tiền sinh từ bộ test design đã duyệt (TC-MR-xxx) — xem spec
docs/superpowers/specs/2026-10-05-money-recovery-regression-from-test-design-design.md.

Nội dung case nằm ở docs/features/test_design/money_recovery.md; file này CHỈ chứa phần chạy.
Lõi (Ctx, run_case, khoá, chặn non-QC) ở regression_core.py dùng chung với Phong toả; thao tác
UI trên màn Thu hồi ở recovery_form.py. Tên Loại yêu cầu / Mô tả mặc định đọc từ bảng "Mã Loại
yêu cầu" của file test design (type_table()), không chép vào code."""

import asyncio
import os
import re
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path
from app_paths import APP_DIR

from automation import browser_freeze as bfsvc
from automation import browser_recovery as brsvc
from automation import freeze_form as ff
from automation import recovery_form as rf
from automation import regression_core as core
from services import service_grpc_mmf_deposit as mmfsvc
from services import service_mmf_account as mmfaccsvc
from services import service_test_design as tdsvc
from automation import test_fixture as tfix
from automation.regression_core import CaseAbort, Ctx  # noqa: F401

CASE_TIMEOUT_S = core.CASE_TIMEOUT_S
DEBUG_DUMP_TIMEOUT_S = core.DEBUG_DUMP_TIMEOUT_S
DEBUG_DIR = APP_DIR
TEST_DESIGN_FILE = DEBUG_DIR / "docs" / "features" / "test_design" / "money_recovery.md"
HANDLERS = {}
fixture = tfix.UserFixture()


def handler(tc_id):
    def register(fn):
        HANDLERS[tc_id] = fn
        return fn
    return register


async def _default_open_page():
    """Mở tab "recovery" của browser dùng chung và đăng nhập trước khi bấm giờ case (chờ SSO
    không bị tính vào CASE_TIMEOUT_S) — cùng cách regression_freeze._default_open_page()."""
    await brsvc._session.ensure_ready()
    page = brsvc._session.page
    await brsvc._ensure_logged_in(page)
    return page


async def run_case(tc_id, fixture=None, open_page=None):
    return await core.run_case(
        tc_id, HANDLERS, fixture=fixture or globals()["fixture"],
        open_page=open_page or _default_open_page, cs_url=brsvc.CS_ROOT_URL, label="TC-MR",
        trace_name="recovery-regression", debug_prefix=DEBUG_DIR / "_debug_recovery_regression",
        timeout_s=CASE_TIMEOUT_S, dump_timeout_s=DEBUG_DUMP_TIMEOUT_S,
        on_finish=None if open_page else brsvc._session.schedule_idle_close,
    )


TYPE_TABLE_HEADER = ["Mã", "Loại yêu cầu (nguồn Ví)", "Mô tả mặc định", "Khoá thêm", "User ID nhận tiền"]


# Khoá cache theo (path, mtime) thay vì functools.lru_cache theo path — review Final findings
# 2026-10-05: lru_cache trơ với nội dung file, nên sửa file test design qua tab Test Design (web
# app) không có hiệu lực tới khi restart server.
_TYPE_TABLE_CACHE = {}


def type_table(path=TEST_DESIGN_FILE):
    """{mã request_type: {"name", "desc", "receiver_locked"}} từ bảng "Mã Loại yêu cầu ..." của
    file test design (mã 11 là loại duy nhất của nguồn MMF, tên bỏ hậu tố "(nguồn MMF)")."""
    path = Path(path)
    mtime = path.stat().st_mtime
    cached = _TYPE_TABLE_CACHE.get(path)
    if cached is not None and cached[0] == mtime:
        return cached[1]
    for block in tdsvc.parse(path.read_text(encoding="utf-8")):
        if block["type"] == "table" and block["header"] == TYPE_TABLE_HEADER:
            table = {
                int(r[0]): {"name": re.sub(r"\s*\(nguồn MMF\)$", "", r[1]).strip(), "desc": r[2],
                            "receiver_locked": r[4] == "Khoá"}
                for r in block["rows"]
            }
            _TYPE_TABLE_CACHE[path] = (mtime, table)
            return table
    raise tfix.FixtureError("Không thấy bảng Mã Loại yêu cầu trong file test design Thu hồi tiền")


def type_name(code):
    return type_table()[code]["name"]


def type_desc(code):
    return type_table()[code]["desc"]


SHARED_USER = "250505000000976"
SHARED_USER_LABEL = "Trang Trang - 84388838362"
UNKNOWN_USER = "999999999999999"
RECEIVER = "181203000001502"
RECEIVER_LABEL = "Qtran - 84983692452"
NONRECOVERABLE_TRANS = "260818000001295"
# TransID giao dịch CHUYỂN TIỀN thật trên QC do người vận hành cấp 2026-11-13 (dùng cho case cần TransID
# chuyển tiền, vd TC-MR-059 — các loại 2, 9 chỉ nhận giao dịch chuyển tiền).
TRANSFER_TRANS = "261102000001584"
WALLET, MMF = "Ví", "MMF"
INTERNAL = 4  # mã "Xử lý giao dịch lỗi do nội bộ" — loại dùng cho luồng tạo chuẩn
CS_ACCOUNT = os.getenv("OUTAPP_TICKET_SSO_EMAIL", "trangtt2@vng.com.vn").split("@")[0]
ISSUE_BY_CS = "CS - Phòng CSKH"
DEPARTMENTS = ["CS", "FA", "OP"]
USER_REQUIRED_MSG = "Please enter User ID cần thu hồi"
TRANS_NOT_INT_MSG = "TransID phải là số nguyên dương"
TRANS_NOT_FOUND_MSG = "Đã xảy ra lỗi khi lấy thông tin giao dịch: Transaction with transID= 123456789 does not exist"
FORM_TITLE = "Tạo yêu cầu thu hồi tiền"
FIRST_ISSUE_BY = "BC - Bộ phận KT Kết nối Ngân hàng"
LAST_ISSUE_BY = "WALLET - Phòng PT Hạ tầng sản phẩm (WALLET)"
WALLET_BALANCE, FROZEN_BALANCE = "Số dư ví", "Số dư bị phong tỏa"
REQUIRED = ["Người tạo yêu cầu", "Ngày yêu cầu", "Nguồn tiền cần thu hồi", "Loại yêu cầu",
            "Bộ phận tạo yêu cầu", "User ID cần thu hồi", "User ID nhận tiền", "Số tiền thu hồi",
            "Chứng từ đính kèm", "Mô tả chi tiết giao dịch"]
# Chuỗi kỳ vọng phải viết trong code — test LiteralsInTestDesignTest kiểm chúng có trong file.
LITERALS = [SHARED_USER_LABEL, RECEIVER_LABEL, NONRECOVERABLE_TRANS, TRANSFER_TRANS, ISSUE_BY_CS, USER_REQUIRED_MSG,
            TRANS_NOT_INT_MSG, TRANS_NOT_FOUND_MSG, FORM_TITLE, "Chọn nguồn tiền cần thu hồi",
            "Chọn loại yêu cầu", "Nhập bộ phận", "Vui lòng chọn", "Số dư MMF: 1,104", "Trạng thái MMF: Open",
            "EF-TEST-001", "Ghi chú test thu hồi", "Thu hồi từ yêu cầu",
            FIRST_ISSUE_BY, LAST_ISSUE_BY, "01/09/2026", "2026-09-01", WALLET_BALANCE,
            FROZEN_BALANCE] + REQUIRED


async def _open_wallet_internal(ctx):
    await rf.open_create_form(ctx.page)
    await rf.select_text(ctx.page, "source", WALLET)
    await rf.select_text(ctx.page, "type", type_name(INTERNAL))


def _is_now(text, not_before=None, tolerance_s=180):
    """`text` (YYYY-MM-DD HH:MM:SS) là thời điểm hiện tại (lệch tối đa `tolerance_s`) và không sớm
    hơn `not_before` — Reset đặt lại Ngày yêu cầu về giờ hiện tại chứ không giữ giá trị lúc mở form."""
    try:
        got = datetime.strptime((text or "").strip(), "%Y-%m-%d %H:%M:%S")
        floor = datetime.strptime((not_before or "").strip(), "%Y-%m-%d %H:%M:%S") if not_before else None
    except ValueError:
        return False
    return abs((datetime.now() - got).total_seconds()) <= tolerance_s and (floor is None or got >= floor)


def _same_text(actual, expected):
    norm = lambda t: "".join((t or "").lower().split())
    return norm(actual) == norm(expected)


def _check_no_create_call(ctx, result):
    calls = rf.create_calls(result)
    ctx.check("Không gửi requests:create", "0 lần gọi", f"{len(calls)} lần gọi", ok=not calls)


MMF_OPEN_DEPOSIT = 10_000
SHARED_USER_MMF_BALANCE = "Số dư MMF: 1,104"
USER_FROM_POSITIVE_INT_MSG = "User ID cần thu hồi phải là số nguyên dương"
USER_FROM_REQUIRED_MSG = "User ID cần thu hồi không được để trống"
ERROR_DESC_WITH_TRANS = "Zalopay xử lý giao dịch lỗi từ giao dịch"


def _desc_with_trans(code, trans_id):
    """Mô tả mặc định khi có TransID (TC-MR-059): nhóm lỗi và loại 10 → mô tả nhóm lỗi + TransID;
    nhóm chuyển nhầm → mô tả + TransID; tất toán và loại 6 giữ nguyên mô tả không TransID."""
    error_desc, mistransfer_desc = type_desc(1), type_desc(9)
    desc = type_desc(code)
    if code == 10 or desc == error_desc:
        # Từ 28/10/2026 mô tả mặc định không TransID là "Zalopay xử lý giao dịch lỗi", còn khi có
        # TransID vẫn là "Zalopay xử lý giao dịch lỗi từ giao dịch {TransID}" (user xác nhận).
        return f"{ERROR_DESC_WITH_TRANS} {trans_id}"
    if desc == mistransfer_desc:
        return f"{mistransfer_desc} {trans_id}"
    return desc


def _money(text):
    return ff.money(text)


async def _visible_notices(page):
    """Thông báo antd (notification/message) đang hiện trên trang."""
    return [t.strip() for t in await page.locator(rf.NOTICE).all_inner_texts() if t.strip()]


async def _reopen_create_form(page):
    """Bấm lại "Tạo yêu cầu" trên trang đang mở, KHÔNG tải lại trang. rf.open_create_form() đi qua
    brsvc._ensure_logged_in() (page.goto root + menu) nên trạng thái form cũ bị xoá theo lần tải
    trang — mở lại kiểu đó sẽ che BUG-MR-07 (TC-MR-042: Số tiền còn giữ sau Huỷ rồi mở lại)."""
    await page.get_by_role("button", name="Tạo yêu cầu", exact=True).click()
    await rf.modal(page).locator(".ant-modal-title").wait_for(state="visible", timeout=10000)
    await rf.wait_defaults(page)


@handler("TC-MR-002")
async def tc_002(ctx):
    page = ctx.page
    opened = datetime.now()
    await rf.open_create_form(page)
    ctx.check("Tiêu đề", FORM_TITLE, await rf.modal_title(page))
    creator = await rf.value(page, "creator")
    ctx.check("Người tạo yêu cầu", CS_ACCOUNT, creator, ok=CS_ACCOUNT in creator)
    req_date = await rf.value(page, "requestDate")
    try:
        parsed = datetime.strptime(req_date, "%Y-%m-%d %H:%M:%S")
        fresh = abs(parsed - opened) < timedelta(minutes=2)
    except ValueError:
        fresh = False
    ctx.check("Ngày yêu cầu = lúc mở form, dạng yyyy-MM-dd HH:mm:ss", opened.strftime("%Y-%m-%d %H:%M:%S"),
              req_date, ok=fresh)
    for key in ("creator", "requestDate"):
        ctx.check(f"{rf.LABELS[key]} bị khoá", True, await rf.is_locked(page, key))
    ctx.check("Placeholder Nguồn tiền", "Chọn nguồn tiền cần thu hồi", await rf.placeholder(page, "source"))
    ctx.check("Placeholder Loại yêu cầu", "Chọn loại yêu cầu", await rf.placeholder(page, "type"))
    ctx.check("Loại yêu cầu bị khoá", True, await rf.is_locked(page, "type"))
    ctx.check("User ID nhận tiền mặc định", RECEIVER, await rf.value(page, "receiver"))
    ctx.check("User ID nhận tiền bị khoá", True, await rf.is_locked(page, "receiver"))
    lines = await rf.help_lines(page, "receiver")
    ctx.check("Dòng dưới User ID nhận tiền", RECEIVER_LABEL, lines, ok=RECEIVER_LABEL in lines)
    for key in ("amount", "recovered"):
        ctx.check(f"Placeholder {rf.LABELS[key]}", "0", await rf.placeholder(page, key))
    for key in ("recovered", "reason"):
        ctx.check(f"{rf.LABELS[key]} bị khoá", True, await rf.is_locked(page, key))
    ctx.check("Mô tả chi tiết giao dịch trống", "", await rf.value(page, "reason"))
    required = await rf.required_labels(page)
    ctx.check("Field có dấu bắt buộc", sorted(REQUIRED), sorted(required))
    # NFC: chữ "ỷ" có thể là ký tự dựng sẵn hoặc tổ hợp tuỳ cách FE render.
    buttons = [unicodedata.normalize("NFC", b) for b in await rf.modal_buttons(page)]
    ctx.check("Nút trên form", "Huỷ, Reset, Tạo mới", buttons,
              ok=all(unicodedata.normalize("NFC", want) in buttons for want in ("Huỷ", "Reset", "Tạo mới")))
    await rf.close_form(page)


@handler("TC-MR-003")
async def tc_003(ctx):
    page = ctx.page
    await _open_wallet_internal(ctx)
    info = await rf.fill_user(page, SHARED_USER)
    lines, api = info["lines"], info["api"] or {}
    data = api.get("data", api) if isinstance(api, dict) else {}
    ctx.check("Tên - SĐT", SHARED_USER_LABEL, lines, ok=SHARED_USER_LABEL in lines)
    for label, key in (("Số dư ví", "balance"), ("Số dư bị phong tỏa", "frozen_balance")):
        amount = (data or {}).get(key)
        want = f"{label}: {int(amount):,}" if amount is not None else f"{label}: <users:read.{key}>"
        ctx.check(f"{label} khớp users:read", want, lines, ok=amount is not None and want in lines)
    state = await rf.freeze_toggle_state(page)
    ctx.check(f'Checkbox "{rf.FREEZE_TOGGLE}" có và chưa tick', "có, chưa tick",
              f"{'có' if state['present'] else 'không có'}, {'đã tick' if state['checked'] else 'chưa tick'}",
              ok=state["present"] and not state["checked"])
    await rf.close_form(page)


@handler("TC-MR-015")
async def tc_015(ctx):
    page = ctx.page
    await rf.open_create_form(page)
    opens = await rf.dropdown_opens(page, "type")
    ctx.check("Loại yêu cầu không mở khi chưa chọn Nguồn tiền", "không mở", "mở" if opens else "không mở",
              ok=not opens)
    await rf.select_text(page, "source", WALLET)
    want = [type_name(c) for c in range(1, 11)]
    ctx.check("10 Loại yêu cầu đúng thứ tự (nguồn Ví)", want, await rf.dropdown_options(page, "type"))
    await rf.close_form(page)


@handler("TC-MR-016")
async def tc_016(ctx):
    page = ctx.page
    await rf.open_create_form(page)
    ctx.check("Nguồn tiền", [WALLET, MMF], await rf.dropdown_options(page, "source"))
    ctx.check("Bộ phận tạo yêu cầu", DEPARTMENTS, await rf.dropdown_options(page, "department"))
    ctx.check("Placeholder Bộ phận", "Nhập bộ phận", await rf.placeholder(page, "department"))
    await rf.close_form(page)


@handler("TC-MR-017")
async def tc_017(ctx):
    page = ctx.page
    await rf.open_create_form(page)
    options = await rf.dropdown_options(page, "issueBy")
    junk = [o for o in options if not re.match(r"^[A-Z0-9_]+ - \S", o)]
    ctx.check("Có 23 phòng ban dạng Mã - Tên", 23, len(options) - len(junk))
    ctx.check("Không có option rác (BUG-MR-08 nếu có \"Vui lòng chọn\")", "không có", junk or "không có",
              ok=not junk)
    ctx.check("Option đầu", FIRST_ISSUE_BY, options[0] if options else "(rỗng)")
    ctx.check("Option cuối", LAST_ISSUE_BY, options[-1] if options else "(rỗng)")
    await rf.close_form(page)


@handler("TC-MR-019")
async def tc_019(ctx):
    """Chọn Ví + loại nội bộ, KHÔNG nhập User ID, bấm Tạo mới → dưới ô User ID cần thu hồi hiện
    "User ID cần thu hồi không được để trống" và không gửi requests:create (mong đợi do người vận
    hành chốt 2026-11-13; trước đó case xoá chữ rồi Tab ra và chờ "Please enter ...")."""
    page = ctx.page
    await _open_wallet_internal(ctx)
    result = await rf.submit(page)
    err = await rf.field_error(page, "userFrom")
    ctx.check("Thông báo dưới User ID cần thu hồi", USER_FROM_REQUIRED_MSG, err or "(không có)",
              ok=(err or "").strip() == USER_FROM_REQUIRED_MSG)
    _check_no_create_call(ctx, result)
    ctx.check("Modal vẫn mở", "mở", "mở" if result["modal_open"] else "đóng")
    await rf.close_form(page)


@handler("TC-MR-026")
async def tc_026(ctx):
    page = ctx.page
    await rf.open_create_form(page)
    seen = await rf.type_into(page, "amount", "abc")
    ctx.check("Ô Số tiền không nhận chữ khi gõ", "không xuất hiện chữ", seen,
              ok=not any(re.search(r"[A-Za-z]", s) for s in seen))
    await rf.blur(page)
    ctx.check("Giá trị sau khi rời ô", "", await rf.value(page, "amount"))
    await rf.close_form(page)


@handler("TC-MR-027")
async def tc_027(ctx):
    page = ctx.page
    await rf.open_create_form(page)
    seen = await rf.type_into(page, "amount", "1000.5")
    ctx.check('Ô không nhận dấu "." khi gõ', 'không có "."', seen, ok=not any("." in s for s in seen))
    await rf.blur(page)
    value = await rf.value(page, "amount")
    ctx.check('Giá trị sau khi rời ô (dấu "." bị bỏ, chỉ giữ chữ số)', "10,005", value, ok=_money(value) == 10005)
    await rf.close_form(page)


@handler("TC-MR-028")
async def tc_028(ctx):
    page = ctx.page
    await rf.open_create_form(page)
    seen = await rf.type_into(page, "amount", "-1000")
    ctx.check('Ô không nhận dấu "-" khi gõ', 'không có "-"', seen, ok=not any("-" in s for s in seen))
    await rf.blur(page)
    value = await rf.value(page, "amount")
    ctx.check('Giá trị sau khi rời ô (dấu "-" bị bỏ, chỉ giữ chữ số)', "1,000", value,
              ok="-" not in value and _money(value) == 1000)
    await rf.close_form(page)


@handler("TC-MR-032")
async def tc_032(ctx):
    page = ctx.page
    await rf.open_create_form(page)
    for pasted, shown in ((" 500 ", "500"), ("1,000", "1,000")):
        await rf.paste(page, "amount", pasted)
        ctx.check(f'Dán "{pasted}" → ô Số tiền', shown, await rf.value(page, "amount"))
    await rf.close_form(page)


@handler("TC-MR-041")
async def tc_041(ctx):
    page = ctx.page
    await _open_wallet_internal(ctx)
    before = await rf.value(page, "reason")
    ctx.check("Mô tả chi tiết giao dịch", type_desc(INTERNAL), before)
    ctx.check("Mô tả chi tiết giao dịch bị khoá", True, await rf.is_locked(page, "reason"))
    try:
        await rf.control(page, "reason").click(timeout=2000)
        await page.keyboard.type("x")
    except Exception:
        pass
    ctx.check("Gõ vào ô không đổi nội dung", before, await rf.value(page, "reason"))
    await rf.close_form(page)


@handler("TC-MR-042")
async def tc_042(ctx):
    page = ctx.page
    await _open_wallet_internal(ctx)
    first_date = await rf.value(page, "requestDate")
    await rf.fill_user(page, SHARED_USER)
    await rf.fill(page, "amount", 5000)
    await rf.fill(page, "note", "ghi chu")
    posts = []

    def on_response(resp):
        if rf.CREATE_MARK in resp.url:
            posts.append(resp.url)
    page.on("response", on_response)
    try:
        await rf.cancel(page)
    finally:
        page.remove_listener("response", on_response)
    ctx.check("Modal đóng sau Huỷ", "đóng", "vẫn mở" if await rf.modal_open(page) else "đóng")
    ctx.check("Huỷ không gửi request tạo", 0, len(posts))
    await page.wait_for_timeout(1100)
    await _reopen_create_form(page)
    for key in ("source", "type", "userFrom", "amount", "note"):
        ctx.check(f"Mở lại: {rf.LABELS[key]} trống (BUG-MR-07 nếu Số tiền còn giữ 5,000)", "",
                  await rf.value(page, key))
    ctx.check("Mở lại: Ngày yêu cầu cập nhật giờ mới", f"khác {first_date}", await rf.value(page, "requestDate"),
              ok=await rf.value(page, "requestDate") != first_date)
    await rf.close_form(page)


@handler("TC-MR-043")
async def tc_043(ctx):
    page = ctx.page
    await _open_wallet_internal(ctx)
    creator = await rf.value(page, "creator")
    req_date = await rf.value(page, "requestDate")
    receiver = await rf.value(page, "receiver")
    await rf.fill_user(page, SHARED_USER)
    await rf.fill(page, "amount", 1000)
    await rf.fill_trans_id(page, NONRECOVERABLE_TRANS)
    await rf.fill(page, "eform", "EF123")
    await rf.fill(page, "note", "ghi chu test")
    await rf.reset(page)
    for key in ("source", "type", "userFrom", "amount", "transId", "eform", "note"):
        ctx.check(f"Sau Reset: {rf.LABELS[key]} trống", "", await rf.value(page, key))
    ctx.check("Sau Reset: Loại yêu cầu khoá lại", True, await rf.is_locked(page, "type"))
    ctx.check("Sau Reset: Người tạo giữ nguyên", creator, await rf.value(page, "creator"))
    after_date = await rf.value(page, "requestDate")
    ctx.check("Sau Reset: Ngày yêu cầu đặt lại về thời điểm hiện tại", f"gần {datetime.now():%Y-%m-%d %H:%M:%S}",
              after_date or "(trống)", ok=_is_now(after_date, not_before=req_date))
    ctx.check("Sau Reset: User ID nhận tiền giữ nguyên", RECEIVER, await rf.value(page, "receiver"),
              ok=await rf.value(page, "receiver") == receiver == RECEIVER)
    for key in ("recovered",):
        v = await rf.value(page, key)
        ctx.check(f"Sau Reset: {rf.LABELS[key]} về 0 (BUG-MR-07)", "0", v or "(trống)", ok=_money(v) in (0, None))
    await rf.close_form(page)


@handler("TC-MR-047")
async def tc_047(ctx):
    page = ctx.page
    await rf.open_create_form(page)
    await rf.select_text(page, "source", MMF)
    ctx.check("Loại yêu cầu nguồn MMF", [type_name(11)], await rf.dropdown_options(page, "type"))
    await rf.select_text(page, "type", type_name(11))
    ctx.check("Mô tả chi tiết", type_desc(11), await rf.value(page, "reason"))
    lines = (await rf.fill_user(page, SHARED_USER))["lines"]
    # QE 18/11: user dùng chung có MMF Open, số dư 1,104 → 3 dòng dưới User ID.
    for want in (SHARED_USER_LABEL, SHARED_USER_MMF_BALANCE, "Trạng thái MMF: Open"):
        ctx.check(f'Dòng "{want}" dưới User ID', want, lines, ok=want in lines)
    state = await rf.freeze_toggle_state(page)
    ctx.check(f'Không có checkbox "{rf.FREEZE_TOGGLE}"', "không có", "có" if state["present"] else "không có")
    await rf.close_form(page)

    # Phần 2 (người vận hành yêu cầu 2026-11-13): user có MMF đang Open — hiện "Trạng thái MMF:
    # Open" và Số dư MMF đúng số vừa nạp. Nạp MMF (gRPC ConfirmOrderDeposit) có lúc bảo trì
    # ("Service undermaintenance") — khi đó số dư mong đợi là 0 và ghi chú rõ lý do.
    user_id = await ctx.fresh_user(0)
    created, note = await asyncio.to_thread(mmfaccsvc.ensure_mmf_account, user_id)
    ctx.note(f"Tạo MMF cho {user_id}: {'đã tạo' if created else note}")
    expected_balance = 0
    try:
        dep = await asyncio.to_thread(mmfsvc.confirm_order_deposit, user_id, MMF_OPEN_DEPOSIT)
        if dep.get("code") == 0:
            expected_balance = MMF_OPEN_DEPOSIT
        else:
            ctx.note(f"Nạp MMF không thành công (code={dep.get('code')}, {dep.get('message')}) — mong đợi số dư 0")
    except mmfsvc.MmfDepositError as exc:
        ctx.note(f"Không nạp được MMF ({exc}) — mong đợi số dư 0")
    await rf.open_create_form(page)
    await rf.select_text(page, "source", MMF)
    await rf.select_text(page, "type", type_name(11))
    lines = (await rf.fill_user(page, user_id))["lines"]
    ctx.check("User MMF Open: Trạng thái MMF", "Trạng thái MMF: Open", lines,
              ok="Trạng thái MMF: Open" in lines)
    balance = next((ln for ln in lines if ln.startswith("Số dư MMF")), "(không có dòng Số dư MMF)")
    ctx.check("User MMF Open: Số dư MMF", expected_balance, balance,
              ok=_money(balance.split(":", 1)[-1]) == expected_balance)
    await rf.close_form(page)


MMF_CREATE_DEPOSIT = 50_000


@handler("TC-MR-046")
async def tc_046(ctx):
    """Tạo yêu cầu thu hồi nguồn MMF: user test mới có MMF Open 50.000đ → tạo thành công, response
    source_type = 2, cột Nguồn tiền "MMF", ticket vào bước chờ duyệt đầu tiên (không kẹt Khởi tạo,
    BUG-MR-12). Ví nạp 100.000đ rồi gửi MMF 50.000đ qua gRPC; nạp lỗi (bảo trì) thì dừng, không tạo ticket."""
    page = ctx.page
    user_id = await ctx.fresh_user(100_000)  # ví 100.000đ rồi gửi MMF 50.000đ (nạp MMF trừ ví)
    created, note = await asyncio.to_thread(mmfaccsvc.ensure_mmf_account, user_id)
    ctx.note(f"Tạo MMF cho {user_id}: {'đã tạo' if created else note}")
    try:
        dep = await asyncio.to_thread(mmfsvc.confirm_order_deposit, user_id, MMF_CREATE_DEPOSIT)
    except mmfsvc.MmfDepositError as exc:
        raise CaseAbort(f"Không nạp được MMF cho user test ({exc}) nên không tạo được yêu cầu MMF") from exc
    if dep.get("code") != 0:
        raise CaseAbort(f"Nạp MMF không thành công (code={dep.get('code')}, {dep.get('message')})")

    await rf.open_create_form(page)
    await rf.select_text(page, "source", MMF)
    await rf.select_text(page, "type", type_name(11))
    await rf.select_text(page, "department", "CS")
    lines = (await rf.fill_user(page, user_id))["lines"]
    balance = next((ln for ln in lines if ln.startswith("Số dư MMF")), "(không có dòng Số dư MMF)")
    ctx.check("Số dư MMF dưới User ID", MMF_CREATE_DEPOSIT, balance,
              ok=_money(balance.split(":", 1)[-1]) == MMF_CREATE_DEPOSIT)
    ctx.check("Trạng thái MMF", "Trạng thái MMF: Open", lines, ok="Trạng thái MMF: Open" in lines)
    ctx.check("User ID nhận tiền bị khoá", True, await rf.is_locked(page, "receiver"))
    await rf.fill(page, "amount", 1000)
    await rf.upload_attachment(page, await _attachment())
    result = await rf.submit(page)
    tid = _expect_created(ctx, user_id, result)
    data = rf.created_data(rf.create_calls(result)[0])
    ctx.check("response source_type", 2, data.get("source_type"), ok=str(data.get("source_type")) == "2")
    ctx.check("Modal đóng sau khi tạo", "đóng", "vẫn mở" if result["modal_open"] else "đóng")
    row = await rf.find_row(page, tid, user_id)
    ctx.check("Cột Nguồn tiền", MMF, row.get(COL["source"]))
    status = row.get(COL["status"]) or ""
    ctx.check("Trạng thái là bước chờ phê duyệt đầu tiên (BUG-MR-12)", "bước chờ phê duyệt đầu tiên",
              status, ok=_first_approval_status(status))


@handler("TC-MR-050")
async def tc_050(ctx):
    page = ctx.page
    await _open_wallet_internal(ctx)
    await rf.fill_user(page, SHARED_USER)
    wallet_types = [type_name(c) for c in range(1, 11)]
    for source, types, needle in ((MMF, [type_name(11)], "Số dư MMF"), (WALLET, wallet_types, "Số dư ví")):
        await rf.select_text(page, "source", source)
        await page.wait_for_timeout(800)
        ctx.check(f"Đổi sang {source}: Loại yêu cầu về placeholder", "", await rf.value(page, "type"))
        ctx.check(f"Đổi sang {source}: Mô tả chi tiết xoá trống", "", await rf.value(page, "reason"))
        ctx.check(f"Đổi sang {source}: danh sách loại", types, await rf.dropdown_options(page, "type"))
        lines = await rf.help_lines(page, "userFrom")
        ctx.check(f"Đổi sang {source}: thông tin dưới User ID có \"{needle}\"", needle, lines,
                  ok=any(ln.startswith(needle) for ln in lines))
    await rf.close_form(page)


@handler("TC-MR-052")
async def tc_052(ctx):
    page = ctx.page
    await _open_wallet_internal(ctx)
    r = await rf.fill_trans_id(page, NONRECOVERABLE_TRANS)
    want = f"Xem chi tiết giao dịch với transID {NONRECOVERABLE_TRANS}"
    ctx.check("Link xem chi tiết giao dịch", want, r["link"])
    if r["link"]:
        link = rf.modal(page).get_by_text(want).first
        async with page.context.expect_page(timeout=15000) as info:
            await link.click()
        tpe = await info.value
        try:
            await tpe.wait_for_load_state("domcontentloaded")
            await tpe.wait_for_timeout(3000)
            body = await tpe.locator("body").inner_text()
            ctx.check("Tab mới mở màn TPE - Lịch sử giao dịch đúng TransID", NONRECOVERABLE_TRANS,
                      tpe.url, ok=NONRECOVERABLE_TRANS in body or NONRECOVERABLE_TRANS in tpe.url)
        finally:
            # Lỗi chờ tiêu đề/nội dung tab TPE không được để rò rỉ tab (review Final findings
            # 2026-10-05, cùng vấn đề với recovery_form.open_detail).
            await tpe.close()
    ctx.check("Form không mất dữ liệu: Nguồn tiền", WALLET, await rf.value(page, "source"))
    ctx.check("Form không mất dữ liệu: TransID", NONRECOVERABLE_TRANS, await rf.value(page, "transId"))
    await rf.close_form(page)


@handler("TC-MR-054")
async def tc_054(ctx):
    page = ctx.page
    # QE 18/11: chọn Nguồn tiền → Loại 2 (chuyển nhầm tiền) → Bộ phận, SAU ĐÓ mới nhập TransID.
    await rf.open_create_form(page)
    await rf.select_text(page, "source", WALLET)
    await rf.select_text(page, "type", type_name(2))
    await rf.select_text(page, "department", "CS")
    r = await rf.fill_trans_id(page, "123456789")
    ctx.check("Thông báo dưới TransID", TRANS_NOT_FOUND_MSG, r["error"])
    _check_no_create_call(ctx, await rf.submit(page))
    await rf.close_form(page)


@handler("TC-MR-055")
async def tc_055(ctx):
    page = ctx.page
    await _open_wallet_internal(ctx)
    r = await rf.fill_trans_id(page, "abc")
    ctx.check("Thông báo dưới TransID", TRANS_NOT_INT_MSG, r["error"])
    ctx.check("Không gọi trans-info:read", 0, r["lookups"])
    await rf.close_form(page)


@handler("TC-MR-058")
async def tc_058(ctx):
    page = ctx.page
    await rf.open_create_form(page)
    await rf.select_text(page, "source", WALLET)
    for code in range(1, 11):
        await rf.select_text(page, "type", type_name(code))
        ctx.check(f"Loại {code}: Mô tả chi tiết mặc định", type_desc(code), await rf.value(page, "reason"))
        ctx.check(f"Loại {code}: ô bị khoá", True, await rf.is_locked(page, "reason"))
    await rf.close_form(page)


@handler("TC-MR-059")
async def tc_059(ctx):
    page = ctx.page
    await rf.open_create_form(page)
    await rf.select_text(page, "source", WALLET)
    for code in range(1, 11):
        await rf.select_text(page, "type", type_name(code))
        await rf.fill_trans_id(page, TRANSFER_TRANS)
        ctx.check(f"Loại {code} có TransID: Mô tả chi tiết", _desc_with_trans(code, TRANSFER_TRANS),
                  await rf.value(page, "reason"))
    await rf.close_form(page)


@handler("TC-MR-061")
async def tc_061(ctx):
    page = ctx.page
    await _open_wallet_internal(ctx)
    await rf.fill_trans_id(page, NONRECOVERABLE_TRANS)
    await rf.fill_trans_id(page, "")
    ctx.check("Mô tả chi tiết trả về mặc định", type_desc(INTERNAL), await rf.value(page, "reason"))
    ctx.check("Ngày giao dịch trống (BUG-MR-06)", "", await rf.value(page, "transDate"))
    ctx.check("Ngày giao dịch nhập lại được (BUG-MR-06)", False, await rf.is_locked(page, "transDate"))
    ctx.check("User ID nhận tiền về mặc định (BUG-MR-06)", RECEIVER, await rf.value(page, "receiver"))
    for key in ("recovered",):
        v = await rf.value(page, key)
        ctx.check(f"{rf.LABELS[key]} về 0 (BUG-MR-06)", "0", v or "(trống)", ok=_money(v) in (0, None))
    await rf.close_form(page)


@handler("TC-MR-062")
async def tc_062(ctx):
    page = ctx.page
    await _open_wallet_internal(ctx)
    await rf.fill_trans_id(page, NONRECOVERABLE_TRANS)
    await rf.select_text(page, "type", type_name(9))
    ctx.check("Mô tả cập nhật theo loại mới, giữ TransID", _desc_with_trans(9, NONRECOVERABLE_TRANS),
              await rf.value(page, "reason"))
    await rf.close_form(page)


async def _attachment():
    return await asyncio.to_thread(tfix.jpeg_attachment)


async def _expect_blocked(ctx, user_id, result, key, before=None):
    """Form phải chặn: không có ticket mới (response không có id VÀ danh sách của user không tăng —
    bài học Phong toả: backend có thể lưu ticket hỏng dù response lỗi) và có lỗi dưới field `key`."""
    err = await rf.field_error(ctx.page, key)
    await rf.close_form(ctx.page)
    ids = [i for i in (rf.created_id(p) for p in rf.create_calls(result)) if i]
    new = 0
    if user_id and before is not None:
        new = max(0, await rf.ticket_count(ctx.page, user_id) - before)
    created = bool(ids) or new > 0
    if created and user_id:
        ctx.fixture.mark_dirty(user_id)
    actual = (f"{max(new, len(ids))} ticket mới (ID: {', '.join(ids) or 'không có trong response'})"
              if created else "không tạo")
    ctx.check("Không tạo ticket", "không có ticket mới", actual, ok=not created)
    ctx.check(f"Có lỗi dưới {rf.LABELS[key]}", "có thông báo lỗi", err or f"(không có lỗi) — {_blocked_context(result)}",
              ok=bool(err))


def _blocked_context(result):
    """Form không báo lỗi dưới field — ghi lại thứ khác đã hiện (notice, lỗi requests:create) để
    người đọc kết quả biết form chặn bằng cách nào, nếu có. Chỉ để chẩn đoán, không đổi kết quả."""
    calls = rf.create_calls(result)
    errors = [e for e in (rf.error_of(p) for p in calls) if e]
    return (f"thông báo: {'; '.join(result.get('notices') or []) or '(không có)'}; requests:create: "
            f"{len(calls)} lần{' (lỗi: ' + '; '.join(errors) + ')' if errors else ''}")


@handler("TC-MR-020")
async def tc_020(ctx):
    page = ctx.page
    await rf.open_create_form(page)
    result = await rf.submit(page)
    _check_no_create_call(ctx, result)
    for key in ("source", "type", "department", "userFrom", "amount", "attachment"):
        err = await rf.field_error(page, key)
        ctx.check(f"Lỗi bắt buộc dưới {rf.LABELS[key]}", "có thông báo lỗi", err or "(không có)", ok=bool(err))
    ctx.check("Modal vẫn mở", "mở", "mở" if result["modal_open"] else "đóng")
    await rf.close_form(page)


async def _blocked_standard(ctx, key, *, amount=1000, department="CS", attachment=True, type_code=INTERNAL,
                            no_create_call=False):
    """Luồng tạo chuẩn trên user test mới, thiếu / sai đúng 1 field → phải bị chặn. `no_create_call`:
    dòng test design ghi rõ "không gửi requests:create" (chặn ở FE) chứ không chỉ "không tạo ticket"."""
    page = ctx.page
    user_id = await ctx.fresh_user(100_000)
    before = await rf.ticket_count(page, user_id)
    await rf.open_create_form(page)
    await rf.fill_standard(page, user_id, type_=type_name(type_code), department=department,
                           amount=amount, attachment=await _attachment() if attachment else None)
    result = await rf.submit(page)
    await _expect_blocked(ctx, user_id, result, key, before=before)
    if no_create_call:
        _check_no_create_call(ctx, result)


@handler("TC-MR-021")
async def tc_021(ctx):
    await _blocked_standard(ctx, "department", department=None, no_create_call=True)


@handler("TC-MR-022")
async def tc_022(ctx):
    await _blocked_standard(ctx, "attachment", attachment=False)


@handler("TC-MR-023")
async def tc_023(ctx):
    await _blocked_standard(ctx, "issueBy", type_code=6)


@handler("TC-MR-029")
async def tc_029(ctx):
    await _blocked_standard(ctx, "amount", amount=0)


@handler("TC-MR-033")
async def tc_033(ctx):
    await _blocked_standard(ctx, "amount", amount=None)


@handler("TC-MR-024")
async def tc_024(ctx):
    """250505000000976 chỉ dùng để tra (form hiện thông tin user) — KHÔNG được ghi. BUG-MR-04: form
    giữ thông tin user cũ sau khi đổi sang user không tồn tại, nên nếu bấm Tạo mới mà request tạo
    mang User ID dùng chung thì request đó bị chặn ngay ở trình duyệt (route abort) và case FAIL."""
    page = ctx.page
    before = await rf.ticket_count(page, UNKNOWN_USER)
    await _open_wallet_internal(ctx)
    prev = (await rf.fill_user(page, SHARED_USER))["lines"]
    info = await rf.fill_user(page, UNKNOWN_USER)
    stale = [ln for ln in info["lines"] if ln in prev]
    ctx.check("Xoá thông tin user trước (BUG-MR-04)", f"không còn dòng nào của {SHARED_USER_LABEL}",
              info["lines"], ok=SHARED_USER_LABEL not in info["lines"] and not stale)
    err = await rf.field_error(page, "userFrom")
    ctx.check("Báo user không tồn tại dưới ô (BUG-MR-04)", "có thông báo", err or "(không có)", ok=bool(err))
    await rf.select_text(page, "department", "CS")
    await rf.fill(page, "amount", 1000)
    await rf.upload_attachment(page, await _attachment())
    blocked_shared = []

    async def guard(route):
        body = route.request.post_data or ""
        if SHARED_USER in body:
            at = body.find(SHARED_USER)
            blocked_shared.append(body[max(0, at - 120):at + 40])
            await route.abort()
        else:
            await route.continue_()
    pattern = re.compile(re.escape(rf.CREATE_MARK))
    await page.route(pattern, guard)
    try:
        result = await rf.submit(page)
    finally:
        await page.unroute(pattern, guard)
    ctx.check(f"Request tạo không mang User ID {SHARED_USER} của user trước (BUG-MR-04)", "không",
              f"có — đã chặn {len(blocked_shared)} request ở trình duyệt, body: …{blocked_shared[0]}…"
              if blocked_shared else "không",
              ok=not blocked_shared)
    ids = [i for i in (rf.created_id(p) for p in rf.create_calls(result)) if i]
    await rf.close_form(page)
    new = max(0, await rf.ticket_count(page, UNKNOWN_USER) - before)
    ctx.check("Không tạo ticket cho UserID không tồn tại", "không tạo",
              f"{max(new, len(ids))} ticket mới (ID: {', '.join(ids) or 'không có trong response'})"
              if (ids or new) else "không tạo", ok=not ids and not new)


@handler("TC-MR-025")
async def tc_025(ctx):
    """Nhập chữ vào User ID cần thu hồi → báo cần là số nguyên dương (mong đợi do người vận hành
    chốt 2026-11-13); so khớp không phân biệt hoa/thường và khoảng trắng ("Userid" = "User ID")."""
    page = ctx.page
    await _open_wallet_internal(ctx)
    await rf.fill(page, "userFrom", "abc")
    on_blur = await rf.field_error(page, "userFrom")
    result = await rf.submit(page)
    err = await rf.field_error(page, "userFrom")
    ctx.check("Báo UserID phải là số nguyên dương", USER_FROM_POSITIVE_INT_MSG,
              f"{err or '(không có)'} (khi rời ô: {on_blur or 'không báo'})",
              ok=_same_text(err, USER_FROM_POSITIVE_INT_MSG))
    _check_no_create_call(ctx, result)
    await rf.close_form(page)


@handler("TC-MR-053")
async def tc_053(ctx):
    page = ctx.page
    user_id = await ctx.fresh_user(100_000)
    trans_id = tfix.trans_id_of(ctx.fixture.cash_responses.get(user_id))
    if not trans_id:
        raise tfix.FixtureError(
            "Chuẩn bị dữ liệu thất bại: không có TransID thu hồi được của user test (response nạp "
            "tiền không có TransID) — cần TransID thật chưa thu hồi theo câu hỏi Q8 của test design")
    before = await rf.ticket_count(page, user_id)
    # Phải chọn loại 2 "Xử lý giao dịch lỗi do người dùng chuyển nhầm tiền" (người vận hành chốt
    # 2026-11-13): loại này lấy User ID cần thu hồi + Số tiền từ giao dịch của TransID (cả hai bị
    # khoá cho tới khi tra được TransID), nên không điền User ID tay như loại nội bộ.
    await rf.open_create_form(page)
    await rf.select_text(page, "source", WALLET)
    await rf.select_text(page, "type", type_name(2))
    await rf.fill_trans_id(page, trans_id)
    await rf.select_text(page, "department", "CS")
    if await rf.is_locked(page, "amount"):
        raise tfix.FixtureError(
            "Chuẩn bị dữ liệu thất bại: loại 2 vẫn khoá Số tiền sau khi tra TransID "
            f"{trans_id} (TransID không phải giao dịch chuyển tiền thu hồi được, Q8) nên không sửa "
            "được thành 11000 — cần TransID chuyển tiền P2P thật hoặc cập nhật bước 2 của case")
    await rf.fill(page, "amount", 11000)
    await rf.upload_attachment(page, await _attachment())
    result = await rf.submit(page)
    shown = " | ".join(result["notices"] + [rf.error_of(p) for p in rf.create_calls(result) if rf.error_of(p)])
    ctx.check("Có thông báo số tiền khác số tiền giao dịch", "có thông báo rõ ràng", shown or "(không có)",
              ok=bool(shown))
    await _expect_blocked(ctx, user_id, result, "amount", before=before)


# Tên cột danh sách / nhãn trang chi tiết — verify sống Task 3 (05/10). Trang chi tiết gọi field
# "Mô tả" của form tạo là "Ghi chú"; Phòng ban gây lỗi hiện MÃ ("CS"), không phải cả nhãn.
COL = {"id": "ID", "content": "Nội dung yêu cầu", "source": "Nguồn tiền", "created": "Ngày tạo yêu cầu",
       "status": "Trạng thái", "creator": "Người tạo", "approver": "Người phê duyệt"}
DETAIL = {"reason": "Mô tả chi tiết giao dịch", "issueBy": "Phòng ban / Merchant / Bank gây lỗi",
          "eform": "Số eform", "note": "Ghi chú", "transDate": "Ngày giao dịch", "remaining": "Số tiền còn lại"}


def _expect_created(ctx, user_id, result):
    calls = rf.create_calls(result)
    tid = rf.created_id(calls[0]) if calls else None
    err = rf.error_of(calls[0]) if calls else "không gọi requests:create"
    if tid:
        ctx.fixture.mark_dirty(user_id)
    ctx.check("Tạo yêu cầu thành công", "có ID ticket, không lỗi", f"ID {tid}, lỗi: {err or 'không'}",
              ok=bool(tid) and not err)
    if not tid:
        raise CaseAbort("Không tạo được ticket nên không kiểm tra tiếp")
    ctx.note(f"UserID {user_id} — Ticket ID {tid}")
    return tid


def _content_ok(content, ticket_id, user_id, amount):
    m = re.fullmatch(rf"TH-(\d{{6}}){re.escape(str(ticket_id))} Thu hồi {amount} từ {re.escape(str(user_id))} "
                     rf"qua {RECEIVER}", (content or "").strip())
    return bool(m) and m.group(1) == datetime.now().strftime("%y%m%d")


def _first_approval_status(status):
    """Cột Trạng thái hiện mã enum (verify sống 05/10: WAITING_FOR_OP_APPROVEMENT) — bước chờ phê
    duyệt đầu tiên là trạng thái chờ duyệt, không còn Khởi tạo / INIT."""
    s = (status or "").strip()
    if not s or "khởi tạo" in s.lower() or "INIT" in s.upper():
        return False
    return "WAITING" in s.upper() or "chờ phê duyệt" in s.lower()


def _shown_date(text):
    """Ngày (yyyy-MM-dd) đọc đúng theo chữ hiển thị — dd/MM/yyyy, dd-MM-yyyy hoặc yyyy-MM-dd[T...]; KHÔNG
    tự đổi múi giờ (UTC thô lệch ngày là lỗi hiển thị BUG-MR-13, phải lộ ra)."""
    t = (text or "").strip()
    m = re.match(r"(\d{2})[/-](\d{2})[/-](\d{4})", t)
    if m:
        return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", t)
    return m.group(0) if m else None
async def _detail(ctx, ticket_id, user_id):
    detail_page, fields = await rf.open_detail(ctx.page, ticket_id, user_id)
    try:
        return fields
    finally:
        await detail_page.close()


async def _create_type(ctx, code, *, amount=1000, issue_by=None, before_submit=None):
    """Tạo 1 yêu cầu luồng chuẩn (Ví, Bộ phận CS, user test mới 100.000đ, chứng từ < 1MB) với Loại
    `code`; kiểm Mô tả mặc định hiện đúng và bị khoá trước khi bấm; `before_submit(page)` cho case
    cần điền thêm field."""
    page = ctx.page
    user_id = await ctx.fresh_user(100_000)
    await rf.open_create_form(page)
    await rf.fill_standard(page, user_id, type_=type_name(code), issue_by=issue_by, amount=amount,
                           attachment=await _attachment())
    ctx.check(f"Mô tả chi tiết mặc định loại {code}", type_desc(code), await rf.value(page, "reason"))
    ctx.check("Mô tả chi tiết bị khoá", True, await rf.is_locked(page, "reason"))
    if before_submit:
        await before_submit(page)
    result = await rf.submit(page)
    tid = _expect_created(ctx, user_id, result)
    data = rf.created_data(rf.create_calls(result)[0])
    ctx.check("response request_type", code, data.get("request_type"),
              ok=str(data.get("request_type")) == str(code))
    return tid, user_id, result


async def _top_row_id(page):
    """ID dòng đầu danh sách KHÔNG lọc User ID (mặc định sắp Ngày tạo giảm dần)."""
    await rf._search(page, "")
    header = [t.strip() for t in await page.locator(".ant-table-thead th").all_inner_texts()]
    row = page.locator(".ant-table-tbody .ant-table-row").first
    if not await row.count():
        return ""
    cells = [t.strip() for t in await row.locator("td").all_inner_texts()]
    return dict(zip(header, cells)).get(COL["id"], "")


@handler("TC-MR-001")
async def tc_001(ctx):
    page = ctx.page
    tid, user_id, result = await _create_type(ctx, INTERNAL)
    ctx.check("Modal đóng sau khi tạo", "đóng", "vẫn mở" if result["modal_open"] else "đóng")
    ctx.check("Dòng mới ở đầu danh sách (không lọc)", tid, await _top_row_id(page))
    row = await rf.find_row(page, tid, user_id)
    ctx.check("Dòng mới có ID = id trả về", tid, row.get(COL["id"]))
    want = f"TH-{{yyMMdd}}{tid} Thu hồi 1000 từ {user_id} qua {RECEIVER}"
    ctx.check("Nội dung yêu cầu", want, row.get(COL["content"]), ok=_content_ok(row.get(COL["content"]), tid, user_id, 1000))
    ctx.check("Nguồn tiền", WALLET, row.get(COL["source"]))
    ctx.check("Người tạo", CS_ACCOUNT, row.get(COL["creator"]), ok=CS_ACCOUNT in (row.get(COL["creator"]) or ""))
    status = row.get(COL["status"]) or ""
    ctx.check("Trạng thái là bước chờ phê duyệt đầu tiên (không còn Khởi tạo)", "bước chờ phê duyệt đầu tiên",
              status, ok=_first_approval_status(status))
    fields = await _detail(ctx, tid, user_id)
    ctx.check("Mô tả chi tiết giao dịch đã lưu", type_desc(INTERNAL), fields.get(DETAIL["reason"]))


def _type_handler(tc_id, code, issue_by=None, extra=None):
    @handler(tc_id)
    async def run(ctx):
        tid, user_id, _ = await _create_type(ctx, code, issue_by=issue_by)
        if extra:
            await extra(ctx, tid, user_id)
    run.__name__ = f"tc_{tc_id[-3:]}"
    return run


async def _receiver_default(ctx, tid, user_id):
    fields = await _detail(ctx, tid, user_id)
    ctx.check("User ID nhận tiền = mặc định", RECEIVER, fields.get(rf.LABELS["receiver"]))


async def _type6_extra(ctx, tid, user_id):
    fields = await _detail(ctx, tid, user_id)
    # Dòng TC-MR-010: "chi tiết lưu Phòng ban "CS"" — verify sống 05/10 trang chi tiết hiện mã.
    ctx.check("Chi tiết lưu Phòng ban gây lỗi CS", "CS", fields.get(DETAIL["issueBy"]))
    ctx.check("Mô tả chi tiết lưu id thật", f"Thu hồi từ yêu cầu {tid}", fields.get(DETAIL["reason"]))


_type_handler("TC-MR-005", 1)
_type_handler("TC-MR-007", 3, extra=_receiver_default)
_type_handler("TC-MR-008", 4)
_type_handler("TC-MR-009", 5)
_type_handler("TC-MR-011", 7)
_type_handler("TC-MR-012", 8, extra=_receiver_default)
_type_handler("TC-MR-013", 9)
_type_handler("TC-MR-014", 10)


@handler("TC-MR-010")
async def tc_010(ctx):
    async def required_mark(p):
        labels = await rf.required_labels(p)
        ctx.check("Phòng ban gây lỗi có dấu bắt buộc khi chọn loại 6", rf.LABELS["issueBy"], labels,
                  ok=rf.LABELS["issueBy"] in labels)
    tid, user_id, _ = await _create_type(ctx, 6, issue_by=ISSUE_BY_CS, before_submit=required_mark)
    await _type6_extra(ctx, tid, user_id)


@handler("TC-MR-030")
async def tc_030(ctx):
    page = ctx.page
    tid, user_id, _ = await _create_type(ctx, INTERNAL, amount=1)
    row = await rf.find_row(page, tid, user_id)
    ctx.check("Nội dung yêu cầu", f"... Thu hồi 1 từ {user_id} qua {RECEIVER}", row.get(COL["content"]),
              ok=_content_ok(row.get(COL["content"]), tid, user_id, 1))


@handler("TC-MR-039")
async def tc_039(ctx):
    async def fill_extra(page):
        await rf.fill(page, "eform", "EF-TEST-001")
        await rf.fill(page, "note", "Ghi chú test thu hồi")
    tid, user_id, _ = await _create_type(ctx, INTERNAL, before_submit=fill_extra)
    fields = await _detail(ctx, tid, user_id)
    ctx.check("Chi tiết hiện Số eform", "EF-TEST-001", fields.get(DETAIL["eform"]))
    ctx.check("Chi tiết hiện Ghi chú", "Ghi chú test thu hồi", fields.get(DETAIL["note"]))
    ctx.note("Phần \"để trống 2 field vẫn tạo được\" đã kiểm ở TC-MR-001 (tạo không điền Số eform / Mô tả).")


@handler("TC-MR-044")
async def tc_044(ctx):
    page = ctx.page
    user_id = await ctx.fresh_user(100_000)
    await rf.open_create_form(page)
    await rf.fill_standard(page, user_id, type_=type_name(INTERNAL), attachment=await _attachment())
    result = await rf.submit(page, clicks=3)
    ids = [i for i in (rf.created_id(p) for p in rf.create_calls(result)) if i]
    if ids:
        ctx.fixture.mark_dirty(user_id)
        ctx.note(f"UserID {user_id} — Ticket ID {', '.join(ids)}")
    await rf.close_form(page)
    rows = await rf.ticket_count(page, user_id)
    if rows:
        ctx.fixture.mark_dirty(user_id)
    ctx.check("Chỉ 1 ticket được tạo", "1 dòng trên danh sách",
              f"{rows} dòng; {len(ids)} ID trong response; {result['clicked']}/3 lần bấm", ok=rows == 1 and len(ids) <= 1)
    ctx.check("Nút khoá hoặc loading khi đang chờ", True, result["button_busy"])


@handler("TC-MR-060")
async def tc_060(ctx):
    for code, issue_by in ((6, ISSUE_BY_CS), (10, None)):
        tid, user_id, _ = await _create_type(ctx, code, issue_by=issue_by)
        fields = await _detail(ctx, tid, user_id)
        ctx.check(f"Loại {code}: Mô tả chi tiết lưu id thật", f"Thu hồi từ yêu cầu {tid}", fields.get(DETAIL["reason"]))
    ctx.note("Phần \"giao dịch thu hồi trên Trans History dùng đúng mô tả\" chỉ kiểm được sau khi thu hồi "
             "được thực thi (Đợt 4).")


async def _user_with_freezes(ctx, amounts):
    """User F: user test mới 100.000đ + các ticket phong toả dương `amounts` tạo bằng form Đóng băng
    số dư (tab "freeze" của browser dùng chung, cùng helper đã verify của regression Phong toả).
    Ticket không tạo được → lỗi chuẩn bị dữ liệu (không chạy tiếp trên dữ liệu thiếu)."""
    user_id = await ctx.fresh_user(100_000)
    await bfsvc._session.ensure_ready()
    fpage = bfsvc._session.page
    request_ids = []
    for amount in amounts:
        await ff.open_create_form(fpage)
        await ff.fill_user(fpage, user_id)
        await ff.set_amount(fpage, amount)
        await ff.select_category(fpage, *ff.DEFAULT_CATEGORY)
        await ff.set_description(fpage, f"Chuẩn bị dữ liệu {ctx.tc_id}")
        result = await ff.submit(fpage)
        calls = ff.create_calls(result)
        rid = ff.request_id_of(calls[0]) if calls else None
        if not rid:
            await ff.close_form(fpage)
            err = ff.error_dto_of(calls[0]) if calls else "không gọi API tạo"
            raise tfix.FixtureError(
                f"Chuẩn bị dữ liệu thất bại ở bước tạo phong toả {amount}đ cho {user_id}: {err}")
        request_ids.append(str(rid))
    ctx.note(f"User F {user_id} — phong toả {', '.join(request_ids)}")
    return user_id, request_ids


def _has_line(lines, label, amount):
    """Có đúng dòng "{label}: {amount}" dưới User ID (help_lines() trả list dòng đã gộp khoảng trắng)."""
    return f"{label}: {amount}" in (lines or [])


async def _tick_freeze_toggle(page):
    """Tick "Mở phong tỏa khi thu hồi", trả số lời gọi unfreeze-balance-tickets:read thấy được
    (row TC-MR-064 ghi rõ danh sách lấy từ API này)."""
    seen = []

    def on_response(resp):
        if rf.FREEZE_TICKETS_MARK in resp.url:
            seen.append(resp.url)

    page.on("response", on_response)
    try:
        await rf.set_freeze_toggle(page, True)
    finally:
        page.remove_listener("response", on_response)
    return seen


@handler("TC-MR-064")
async def tc_064(ctx):
    amounts = [10_000, 20_000]
    user_id, rids = await _user_with_freezes(ctx, amounts)
    page = ctx.page
    await _open_wallet_internal(ctx)
    lines = (await rf.fill_user(page, user_id))["lines"]
    for label, amount in ((WALLET_BALANCE, "100,000"), (FROZEN_BALANCE, "30,000")):
        ctx.check(f'Dòng "{label}: {amount}"', f"{label}: {amount}", lines, ok=_has_line(lines, label, amount))
    calls = await _tick_freeze_toggle(page)
    ctx.check(f"Gọi {rf.FREEZE_TICKETS_MARK} khi tick", "có gọi", f"{len(calls)} lần gọi", ok=bool(calls))
    options = await rf.freeze_ticket_options(page)
    want = sorted(f"{rid} - {amt:,}" for rid, amt in zip(rids, amounts))
    ctx.check("Danh sách ticket phong toả", want, sorted(o["text"] for o in options))
    ticked = [o["text"] for o in options if o["checked"]]
    ctx.check("Các ticket phong toả chưa tick", "chưa tick", ticked or "chưa tick", ok=not ticked)
    await rf.close_form(page)


@handler("TC-MR-068")
async def tc_068(ctx):
    page = ctx.page
    user_id = await ctx.fresh_user(100_000)
    await _open_wallet_internal(ctx)
    lines = (await rf.fill_user(page, user_id))["lines"]
    ctx.check(f'Dòng "{FROZEN_BALANCE}: 0"', f"{FROZEN_BALANCE}: 0", lines, ok=_has_line(lines, FROZEN_BALANCE, "0"))
    state = await rf.freeze_toggle_state(page)
    await rf.set_freeze_toggle(page, True)
    options = await rf.freeze_ticket_options(page)
    ctx.check("Danh sách ticket phong toả trống hoặc checkbox bị khoá", "trống / khoá",
              f"{len(options)} ticket; checkbox {'khoá' if state['disabled'] else 'mở'}",
              ok=not options or state["disabled"])
    await rf.set_freeze_toggle(page, False)
    ctx.check('Không tick "Mở phong tỏa khi thu hồi" khi tạo', False, (await rf.freeze_toggle_state(page))["checked"])
    await rf.select_text(page, "department", "CS")
    await rf.fill(page, "amount", 1000)
    await rf.upload_attachment(page, await _attachment())
    _expect_created(ctx, user_id, await rf.submit(page))
