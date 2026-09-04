"""Browser automation cho regression test "Phong tỏa số dư" (Freeze Balance) — điều khiển 1
cửa sổ Chromium THẬT (headed) để tạo ticket phong tỏa đơn lẻ trên CS Tool, giống cách
browser_outapp.py làm cho Out-App Ticket.

Dùng CHUNG 1 browser Chromium với các module khác qua browser_shared_session.py (tab riêng tên
"freeze") — không tự launch Chromium/context riêng nữa như trước.

Field ID thật của modal "Tạo yêu cầu phong toả số dư ví" (verify DOM thật 2026-07-30, xem
docstring create_ticket() để biết chi tiết dò tìm) — không đoán theo tên hiển thị UI vì label
và control không phải sibling trực tiếp trong DOM antd.
"""

import asyncio
import os
import tempfile
from pathlib import Path

import openpyxl

import browser_shared_session as shared_session
import browser_trace

CS_ROOT_URL = os.getenv("CS_URL", "https://qc-support.zalopay.vn/ce/master/v4")
FREEZE_BALANCE_CS_URL = CS_ROOT_URL.rstrip("/") + "/apps/freeze_balance_module/ticket-list"
LOGIN_WAIT_TIMEOUT_MS = 5 * 60 * 1000
# An toàn chặn treo vô hạn (verify thật 2026-07-30: cửa sổ mất focus có thể khiến 1 action
# Playwright treo mãi không lỗi, gặp lần đầu ở browser_outapp.py với Trust Thẻ, gặp lại ở đây).
# 360s = đủ rộng cho cả trường hợp session vừa hết hạn cần chờ login tay thật (tối đa
# LOGIN_WAIT_TIMEOUT_MS = 5 phút, nằm trong _ensure_logged_in) CỘNG THÊM buffer cho phần điền
# form (~10-20s bình thường) — vẫn có giới hạn rõ ràng, không còn treo vô thời hạn như trước.
CREATE_TICKET_TIMEOUT_S = 360

DEFAULT_AMOUNT = os.getenv("FREEZE_BALANCE_TEST_AMOUNT", "1000")
DEFAULT_FREEZE_DAYS = os.getenv("FREEZE_BALANCE_TEST_DAYS", "30")
DEFAULT_DESCRIPTION = "Test tự động - CE Agent regression"
# 3 dropdown "Loại yêu cầu"/"Nguồn tiếp nhận"/"Lý do" (field type/department/reason) verify
# thật 2026-07-30 đều load ra CÙNG 1 danh sách 5 option giống nhau (nhìn như danh sách "lý do
# phát sinh lỗi") — không rõ đây là thiết kế cố ý dùng chung 1 bảng tham chiếu hay bug UI QC,
# nhưng vì cả 3 field đều bắt buộc và chỉ có đúng 1 bộ option này để chọn, tự động hoá chọn
# theo INDEX (không theo text, vì text không phân biệt được field nào "nên" có nghĩa gì).
DEFAULT_OPTION_INDEX = int(os.getenv("FREEZE_BALANCE_TEST_OPTION_INDEX", "1"))  # "Lỗi phát sinh nội bộ"


class BrowserFreezeError(Exception):
    pass


_session = shared_session.make_session("freeze")


async def _navigate_to_freeze_balance(page):
    """Click qua menu thật từ trang gốc CS Tool tới Phong tỏa số dư (Đóng băng số dư). Verify
    sống 2026-08-22: "Phong toả & Thu hồi" là 1 group cần expand trước — group header text CHỨA
    substring "Thu hồi" (của item con Money Recovery), nên mọi click ở đây PHẢI exact=True, xem
    browser_recovery.py._navigate_to_money_recovery() cho chi tiết bug thật gặp. Kiểm tra leaf đã
    hiển thị sẵn trước khi bấm group header — group có thể đã mở sẵn từ 1 lần gọi trước trong
    cùng tab/session (vd retry loop gọi lại hàm này), bấm lại group header lúc đó sẽ ĐÓNG group
    thay vì mở (không idempotent), khiến click leaf kế tiếp thất bại."""
    leaf = page.get_by_text("Đóng băng số dư", exact=True).first
    if not await leaf.is_visible():
        await page.get_by_text("Phong toả & Thu hồi", exact=True).first.click(timeout=5000)
        await page.wait_for_timeout(500)
    await leaf.click(timeout=5000)


async def _ensure_logged_in(page):
    """Điều hướng tới trang danh sách Freeze Balance qua menu thật (xem
    _navigate_to_freeze_balance()); nếu session hết hạn thì lái qua bước Login + account picker
    giống browser_outapp.py._ensure_logged_in() (cùng SSO CS Tool). Đổi 2026-08-22: thêm vòng
    lặp poll+goto-root-lại (trước đây chỉ chờ 1 lần rồi hard-fail) — từ nay điều hướng vào đầu
    luôn xuất phát từ trang gốc giống 3 module kia (userquery/tpe/outapp), nên áp dụng đồng nhất
    cấu trúc retry của các module đó, đề phòng login redirect về gốc giống các module kia.

    GAP ĐÃ BIẾT (2026-08-22): nhánh retry chưa verify sống được, xem
    browser_userquery.py._ensure_logged_in() cho chi tiết."""
    await page.goto(CS_ROOT_URL, wait_until="domcontentloaded")
    try:
        await _navigate_to_freeze_balance(page)
        await page.get_by_role("button", name="Tạo yêu cầu").wait_for(timeout=5000)
        return
    except Exception:
        pass

    try:
        await page.get_by_text("Login", exact=False).first.click(timeout=5000)
        await page.wait_for_timeout(1000)
    except Exception:
        pass

    try:
        sso_email = os.getenv("OUTAPP_TICKET_SSO_EMAIL", "trangtt2@vng.com.vn")
        account_tile = page.get_by_text(sso_email.split("@")[0], exact=False).first
        await account_tile.wait_for(timeout=6000)
        await account_tile.click()
    except Exception:
        pass

    deadline_polls = LOGIN_WAIT_TIMEOUT_MS // 20000
    for _ in range(deadline_polls):
        try:
            await _navigate_to_freeze_balance(page)
            await page.get_by_role("button", name="Tạo yêu cầu").wait_for(timeout=20000)
            await _session.save_state()
            return
        except Exception:
            try:
                await page.goto(CS_ROOT_URL, wait_until="domcontentloaded", timeout=10000)
            except Exception:
                pass

    raise BrowserFreezeError(
        "Không thấy màn hình Freeze Balance sau khi chờ đăng nhập — kiểm tra lại URL CS "
        "Tool / thao tác đăng nhập trong cửa sổ vừa mở."
    )


async def _select_by_index(page, field_id, index):
    """Mở 1 antd Select theo field id, chọn option theo INDEX (không theo text — xem lý do ở
    DEFAULT_OPTION_INDEX phía trên). Đóng dropdown bằng Escape sau khi chọn — verify thật
    2026-07-30: bấm ra ngoài modal (vd click title) không đóng được dropdown, gây lẫn danh sách
    option của lần mở trước sang lần sau; Escape đóng đúng dropdown mà KHÔNG đóng cả modal.

    QUAN TRỌNG (verify thật 2026-07-30): antd KHÔNG xoá panel dropdown cũ khỏi DOM khi đóng, chỉ
    thêm class `ant-select-dropdown-hidden` — query `.ant-select-item-option-content` chung sẽ
    khớp CẢ panel ẩn từ lần mở trước, và `.first` có thể trúng đúng panel ẩn đó (chờ visible mãi
    không được, timeout). Phải loại trừ panel có class `-hidden` để chỉ lấy panel đang mở thật."""
    await page.locator(f'[id="{field_id}"]').click(force=True)
    await page.wait_for_timeout(400)
    options = page.locator(
        ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content"
    )
    await options.first.wait_for(state="visible", timeout=10000)
    await options.nth(index).click(force=True)
    await page.wait_for_timeout(200)


async def create_ticket(user_id, amount=DEFAULT_AMOUNT, freeze_days=DEFAULT_FREEZE_DAYS,
                         option_index=DEFAULT_OPTION_INDEX, description=DEFAULT_DESCRIPTION):
    """Mở/điều khiển cửa sổ thật, tạo 1 ticket phong tỏa đơn lẻ, trả về thông tin ticket vừa tạo.

    Field ID thật (dò DOM 2026-07-30, xem freeze_modal.html lúc verify): `userId` (text, điền
    UserID rồi Tab ra để tool tự gọi API lấy `Số dư ví`/`ZasID` hiển thị — 2 field này readonly,
    không tự điền), `blockadeType` (Loại phong toả — tool tự chọn "Chỉ phong toả số dư ví" khi
    balance > amount, "Phong toả âm" khi ngược lại, KHÔNG cần tự chọn tay), `type` (Loại yêu
    cầu), `department` (Nguồn tiếp nhận), `reason` (Lý do) — cả 3 field sau verify thật đều load
    ra CÙNG 1 danh sách 5 option, chọn theo `option_index`. Amount field không có id, dùng
    placeholder "Nhập số tiền đóng băng".

    Bấm nút "Tạo" (phân biệt với nút "Tạo yêu cầu" mở modal và title modal cùng chứa chữ "Tạo"
    — dùng get_by_role("button") để không nhầm) rồi bắt response thật của request tạo ticket để
    lấy Request ID, không suy đoán từ UI.

    Bọc toàn bộ trong `asyncio.wait_for(..., timeout=CREATE_TICKET_TIMEOUT_S)` — verify thật
    2026-07-30: khi cửa sổ Chromium bị che/mất focus (chuyển Space khác), 1 số action Playwright
    có thể treo VÔ THỜI HẠN không lỗi không timeout (gặp lần đầu với Trust Thẻ ở
    browser_outapp.py, gặp lại ở đây) — nếu không có timeout tổng, request HTTP phía FastAPI
    treo mãi theo, không có cách nào phát hiện/hồi phục được từ phía server."""
    await _session.ensure_ready()
    page = _session.page

    async def _do_create():
        await _ensure_logged_in(page)

        await page.get_by_role("button", name="Tạo yêu cầu").click()
        await page.locator('[id="userId"]').fill(str(user_id))
        await page.keyboard.press("Tab")
        await page.wait_for_timeout(2000)  # chờ tool tự gọi API lấy Số dư ví/ZasID

        zas_id = (await page.locator('[id="zasId"]').input_value()).strip()
        if not zas_id:
            raise BrowserFreezeError(
                f"Không lấy được ZasID cho UserID {user_id} — kiểm tra lại UserID có hợp lệ trên "
                "môi trường QC không."
            )

        amount_field = page.get_by_placeholder("Nhập số tiền đóng băng")
        await amount_field.fill("")
        await amount_field.fill(str(amount))

        freeze_days_field = page.locator('[id="freezePeriod"]')
        await freeze_days_field.fill("")
        await freeze_days_field.fill(str(freeze_days))

        # Đọc lại "Loại phong toả" SAU khi điền amount — tool tự chuyển giữa "Chỉ phong toả số
        # dư ví" (dương) và "Phong toả âm" theo amount vs balance thật tại thời điểm điền, không
        # đoán trước; TC gọi hàm này với amount lớn/nhỏ khác nhau để test cả 2 nhánh.
        # QUAN TRỌNG (verify thật): antd giữ lại span giá trị CŨ khi giá trị select đổi (tương tự
        # kiểu giữ panel dropdown ẩn) — query chung ra 2 span title khác nhau, span ĐẦU TIÊN mới
        # là giá trị hiện tại, phải dùng `.first`.
        blockade_type_text = (
            await page.locator(".ant-row.ant-form-item-row", has_text="Loại phong toả")
            .locator(".ant-select-selection-item")
            .first.inner_text()
        ).strip()

        await _select_by_index(page, "type", option_index)
        await _select_by_index(page, "department", option_index)
        await _select_by_index(page, "reason", option_index)

        if description:
            await page.locator('[id="description"]').fill(description)

        submit_btn = page.get_by_role("button", name="Tạo", exact=True)
        await submit_btn.wait_for(state="visible", timeout=10000)

        async with page.expect_response(
            lambda r: "freeze-balance" in r.url and r.request.method == "POST",
            timeout=20000,
        ) as create_resp_info:
            await submit_btn.click()
        create_resp = await create_resp_info.value
        create_body = await create_resp.json()
        if not create_resp.ok:
            raise BrowserFreezeError(f"API tạo ticket phong tỏa trả lỗi: HTTP {create_resp.status}: {create_body}")

        data = create_body.get("data", create_body)
        await _session.save_state()

        return {
            "user_id": user_id,
            "zas_id": zas_id,
            "amount": amount,
            "blockade_type": blockade_type_text,
            "response": data,
        }

    try:
        async with browser_trace.traced_action(
            _session.context, name="freeze-create_ticket",
            debug_path=Path(__file__).resolve().parent / "_debug_freeze_trace.zip",
        ):
            return await asyncio.wait_for(_do_create(), timeout=CREATE_TICKET_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_freeze.png"), full_page=True)
            (debug_dir / "_debug_freeze.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserFreezeError(
            f"Timeout sau {CREATE_TICKET_TIMEOUT_S}s khi tạo ticket phong tỏa — cửa sổ Chromium "
            "có thể đang bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
    except BrowserFreezeError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_freeze.png"), full_page=True)
            (debug_dir / "_debug_freeze.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserFreezeError(f"Lỗi khi tạo ticket phong tỏa qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()


UNFREEZE_APPROVE_TIMEOUT_S = 360  # cùng lý do timeout ở create_ticket() — cửa sổ mất focus có
                                   # thể treo action vô thời hạn


async def unfreeze_and_approve(request_id, reason=DEFAULT_DESCRIPTION):
    """Mở/điều khiển cửa sổ thật, thực hiện 2 bước NỐI TIẾP trên CÙNG 1 ticket đã phong tỏa,
    CÙNG 1 tài khoản CS (verify sống 2026-09-04, KHÔNG cần đổi role — khác Money Recovery):

    Bước 1 (Mở phong toả): tìm dòng có Request ID khớp `request_id` trong bảng danh sách, bấm nút
    "Mở phong toả" (riêng của dòng đó) → điền field Lý do (`#unfreezeTicketForm_
    updateUnfreezeReason`, textarea, bắt buộc) → bấm "Lưu" → bắt response POST thật của
    `.../freeze-balance/update-unfreeze:update`. Sau khi bắt được, nút của ĐÚNG dòng đó tự đổi
    text thành "Xử lý" (không cần reload trang).

    Bước 2 (Duyệt mở phong toả): bấm "Xử lý" → mở modal `confirmUnfreezeTicketForm` (text xác
    nhận "Yêu cầu mở phong toả này cần bạn phê duyệt! Nhập mô tả xử lý") → điền field Mô tả
    (`#confirmUnfreezeTicketForm_confirmUnfreezeReason`, textarea, bắt buộc) → bấm "Đồng ý" → bắt
    response POST thật của `.../freeze-balance/unfreeze:update`.

    QUAN TRỌNG (verify sống 2026-09-04, khác giả định ban đầu trong brief): bấm "Đồng ý" ở bước 2
    THẬT SỰ CÓ 1 network response riêng bắt được qua `page.expect_response()` — không phải suy
    đoán/không tồn tại như brief đã nghi ngờ. URL của nó (`.../freeze-balance/unfreeze:update`)
    chỉ khác URL của bước 1 (`.../freeze-balance/update-unfreeze:update`) đúng 1 tiền tố
    "update-" — lọc chung theo substring "unfreeze" (cả 2 URL đều chứa) sẽ KHÔNG phân biệt được 2
    request, nên phải lọc bằng `.endswith("/update-unfreeze:update")` (bước 1) và
    `.endswith("/unfreeze:update")` (bước 2, không match "update-unfreeze:update" vì ký tự ngay
    trước "unfreeze:update" ở URL bước 1 là "-" chứ không phải "/").

    Cả 2 response đều dùng chung 1 envelope KHÁC với `create_ticket()`'s `error_dto`/
    `blockade_dto` — JSON thật là `{"data": {"request_id":..., "return_code": 1,
    "return_message": "SUCCESS", "data": {...}}}` (gateway bọc thêm 1 lớp "data" ngoài cùng,
    unwrap 1 lần giống `create_ticket()` để lấy envelope `return_code`/`return_message`/`data`
    thật). `return_code == 1` là điều kiện thành công DUY NHẤT mà hàm này tự kiểm tra (không có
    code nào đọc lại cột "Trạng thái" trong bảng ở đây). Verify thật 2026-09-04, ticket request_id
    26090410183001140000: bước 1 return_code=1/return_message=SUCCESS, bước 2
    return_code=1/return_message=SUCCESS — riêng cột "Trạng thái" đổi thành "Đã mở phong toả" là
    quan sát BẰNG MẮT qua 1 script debug tạm (`row.inner_text()`, không thuộc code đã commit) lúc
    live-verify, chỉ để CHÉO KIỂM chứ không phải logic hàm này dựa vào.

    Bọc toàn bộ trong `asyncio.wait_for(..., timeout=UNFREEZE_APPROVE_TIMEOUT_S)` giống
    `create_ticket()`."""
    await _session.ensure_ready()
    page = _session.page

    async def _do_unfreeze_and_approve():
        await _ensure_logged_in(page)

        row = page.locator(".ant-table-row", has_text=str(request_id))
        await row.wait_for(state="visible", timeout=10000)

        unfreeze_btn = row.get_by_role("button", name="Mở phong toả", exact=True)
        await unfreeze_btn.click(timeout=5000)
        await page.wait_for_timeout(800)

        reason_field = page.locator("#unfreezeTicketForm_updateUnfreezeReason")
        await reason_field.fill(reason)

        save_btn = page.get_by_role("button", name="Lưu", exact=True)
        async with page.expect_response(
            lambda r: r.url.endswith("/update-unfreeze:update") and r.request.method == "POST",
            timeout=15000,
        ) as unfreeze_resp_info:
            await save_btn.click()
        unfreeze_resp = await unfreeze_resp_info.value
        unfreeze_raw = await unfreeze_resp.json()
        if not unfreeze_resp.ok:
            raise BrowserFreezeError(
                f"API mở phong tỏa trả lỗi: HTTP {unfreeze_resp.status}: {unfreeze_raw}"
            )
        unfreeze_body = unfreeze_raw.get("data", unfreeze_raw)
        if unfreeze_body.get("return_code") != 1:
            raise BrowserFreezeError(
                f"API mở phong tỏa trả return_code khác 1: {unfreeze_body}"
            )

        await page.wait_for_timeout(1000)

        xu_ly_btn = row.get_by_role("button", name="Xử lý", exact=True)
        await xu_ly_btn.wait_for(state="visible", timeout=10000)
        await xu_ly_btn.click(timeout=5000)
        await page.wait_for_timeout(800)

        confirm_field = page.locator("#confirmUnfreezeTicketForm_confirmUnfreezeReason")
        await confirm_field.fill(reason)

        agree_btn = page.get_by_role("button", name="Đồng ý", exact=True)
        async with page.expect_response(
            lambda r: r.url.endswith("/unfreeze:update") and r.request.method == "POST",
            timeout=15000,
        ) as approve_resp_info:
            await agree_btn.click()
        approve_resp = await approve_resp_info.value
        approve_raw = await approve_resp.json()
        if not approve_resp.ok:
            raise BrowserFreezeError(
                f"API duyệt mở phong tỏa trả lỗi: HTTP {approve_resp.status}: {approve_raw}"
            )
        approve_body = approve_raw.get("data", approve_raw)
        if approve_body.get("return_code") != 1:
            raise BrowserFreezeError(
                f"API duyệt mở phong tỏa trả return_code khác 1: {approve_body}"
            )

        await page.wait_for_timeout(1000)

        await _session.save_state()

        return {
            "request_id": request_id,
            "unfreeze_response": unfreeze_body,
            "approve_response": approve_body,
        }

    try:
        async with browser_trace.traced_action(
            _session.context, name="freeze-unfreeze_and_approve",
            debug_path=Path(__file__).resolve().parent / "_debug_freeze_unfreeze_trace.zip",
        ):
            return await asyncio.wait_for(
                _do_unfreeze_and_approve(), timeout=UNFREEZE_APPROVE_TIMEOUT_S
            )
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_freeze.png"), full_page=True)
            (debug_dir / "_debug_freeze.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserFreezeError(
            f"Timeout sau {UNFREEZE_APPROVE_TIMEOUT_S}s khi mở/duyệt phong tỏa — cửa sổ Chromium "
            "có thể đang bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
    except BrowserFreezeError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_freeze.png"), full_page=True)
            (debug_dir / "_debug_freeze.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserFreezeError(f"Lỗi khi mở/duyệt phong tỏa qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()


async def _select_bulk_blockade_type(page, modal, label):
    """Chọn giá trị `label` ở dropdown "Loại phong toả" trong modal "Tạo yêu cầu phong toả hàng
    loạt" — field id thật `bulkFreezeTicketForm_blockadeType` (verify DOM 2026-09-04), KHÁC hẳn
    id `blockadeType` dùng ở modal tạo đơn lẻ (`create_ticket()`), nên không tái sử dụng được
    `_select_by_index()` nguyên trạng cho field này (khác form, khác id).

    QUAN TRỌNG (verify thật 2026-09-04, hành vi KHÁC `_select_by_index()`): bấm chọn 1 option antd
    Select tự đóng dropdown đó ngay, KHÔNG cần thêm phím Escape như `_select_by_index()` vẫn làm
    ở modal đơn lẻ. Ở modal bulk NÀY, bấm thêm Escape sau khi dropdown đã tự đóng sẽ đóng LUÔN CẢ
    modal (khác hẳn modal đơn lẻ, nơi Escape chỉ đóng dropdown) — lỗi thật gặp lúc verify, làm mất
    hết Bulk Id/file đã upload phải làm lại từ đầu. Vì vậy hàm này KHÔNG gọi `keyboard.press`
    Escape ở cuối."""
    await modal.locator('[id="bulkFreezeTicketForm_blockadeType"]').click(force=True)
    await page.wait_for_timeout(400)
    options = page.locator(
        ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content"
    )
    await options.first.wait_for(state="visible", timeout=10000)
    await options.filter(has_text=label).first.click(force=True)
    await page.wait_for_timeout(200)


async def create_bulk(rows, blockade_type_label="Chỉ phong toả số dư ví"):
    """Mở/điều khiển cửa sổ thật, tạo 1 yêu cầu phong tỏa HÀNG LOẠT qua modal "Tạo yêu cầu phong
    toả hàng loạt": bấm nút "Tạo hàng loạt" (nút toolbar, KHÁC "Tạo yêu cầu" của modal đơn lẻ) →
    đọc `Bulk Id` tự sinh (dạng `FBT_...`, readonly) → tải template THẬT qua
    `page.expect_download()` (link `<a>` thật tên "Chọn để tải về", KHÔNG phải nút JS — verify
    DOM 2026-09-04: có tới 3 form ẩn khác nhau cùng mang chữ "Chọn để tải về" y hệt trong DOM
    cùng lúc, get_by_text không scope theo modal sẽ dính strict-mode violation, PHẢI scope qua
    locator `modal` riêng của form bulk) → đọc cột thật bằng `openpyxl.load_workbook()` (KHÔNG
    đoán tên cột — verify thật: 2 sheet `"Freeze Balance"` (data, có sẵn 1 dòng ví dụ ở dòng 2 từ
    lần dùng trước) + `"ENUM"` (rỗng ở lần verify này); cột thật đọc được ở `sheet[1]`:
    `["User ID", "Số tiền yêu cầu", "Đóng băng trong(ngày)", "Loại yêu cầu", "Nguồn tiếp nhận",
    "Lý do", "Mô tả chi tiết", "Gửi zms khi phong toả", "Gửi zms khi mở phong toả"]` — KHÁC hẳn
    tên cột đoán ban đầu trong brief (`"UserID"`/`"Số tiền đóng băng"`)) → ghi `rows` (list[dict],
    mỗi dict dùng ĐÚNG tên cột thật ở trên làm khoá) vào 1 file tạm bằng openpyxl, chỉ ghi đè các
    cột có mặt trong `rows`, GIỮ NGUYÊN giá trị mẫu sẵn có ở các cột khác của template (các cột
    "Loại yêu cầu"/"Nguồn tiếp nhận"/"Lý do" trong file thật là ID tham chiếu bảng
    `Type`/`Department`/`Reason` thật — KHÁC hẳn index 0-based dùng ở dropdown modal đơn lẻ —
    không tự đoán giá trị, cứ giữ nguyên mẫu có sẵn từ template) → `set_input_files()` file vừa
    ghi vào input thật `bulkFreezeTicketForm_requestDataFile` (id thật, verify DOM 2026-09-04;
    KHÔNG cần bấm nút "Chọn để tải lên" trước — set thẳng vào input ẩn vẫn kích hoạt đúng onChange
    của antd Upload) → chọn `blockade_type_label` ở dropdown `bulkFreezeTicketForm_blockadeType`
    (id thật, KHÁC id `blockadeType` của modal đơn lẻ — xem `_select_bulk_blockade_type()`) → bấm
    nút "Tạo" (scope trong `modal`, KHÔNG dùng `page.get_by_role` không scope vì trùng chữ "Tạo"
    với 2 nút toolbar "Tạo hàng loạt"/"Tạo yêu cầu").

    QUAN TRỌNG — GIỚI HẠN ĐÃ BIẾT (live-verify 2026-09-04, KHÔNG PHẢI lỗi automation): request
    thật `POST .../freeze-balance/bulk-ticket:create` bắt được qua `page.expect_response()`
    LUÔN LUÔN trả về **HTTP 500, body text thuần "Failed to upload file"** (không phải JSON) ở
    môi trường QC tại thời điểm verify — đã thử LẶP LẠI với: (1) file template gốc tải về KHÔNG
    sửa gì; (2) file đã điền `rows` qua openpyxl; (3) có/không đính kèm thêm "Chứng từ đính kèm"
    (`bulkFreezeTicketForm_attachment`); (4) chọn tường minh lại "Loại phong toả" dù giá trị mặc
    định đã đúng — CẢ 4 biến thể đều lỗi giống hệt nhau, kèm toast UI thật "Lỗi — Tạo ticket hàng
    loạt chưa thành công". Kết luận: đây là lỗi/giới hạn phía backend hoặc môi trường QC của
    riêng endpoint `bulk-ticket:create` tại thời điểm verify, KHÔNG phải do nội dung file hay
    logic automation ở đây — phần tải template thật + đọc cột thật bằng openpyxl + điền + upload
    file đều xác nhận hoạt động đúng (browser nhận file, hiển thị tên file đã đính kèm, Bulk Id
    tự sinh đúng). Hàm này vẫn raise `BrowserFreezeError` với message gốc (status + body thật,
    không giả định JSON) khi response lỗi, để nếu backend được sửa sau này, hàm vẫn hoạt động
    đúng mà không cần sửa lại logic bắt lỗi.

    Bọc toàn bộ trong `asyncio.wait_for(..., timeout=CREATE_TICKET_TIMEOUT_S)` giống
    `create_ticket()`."""
    await _session.ensure_ready()
    page = _session.page

    async def _do_create_bulk():
        await _ensure_logged_in(page)

        await page.get_by_role("button", name="Tạo hàng loạt", exact=True).click()
        await page.wait_for_timeout(800)

        modal = page.locator(".ant-modal-content", has_text="Tạo yêu cầu phong toả hàng loạt")

        bulk_id_field = modal.locator('[id="bulkFreezeTicketForm_bulkId"]')
        bulk_id = (await bulk_id_field.input_value()).strip() if await bulk_id_field.count() else None

        async with page.expect_download() as download_info:
            await modal.get_by_role("link", name="Chọn để tải về", exact=True).click()
        download = await download_info.value
        template_path = Path(tempfile.gettempdir()) / f"freeze_bulk_template_{os.getpid()}.xlsx"
        await download.save_as(str(template_path))

        wb = openpyxl.load_workbook(str(template_path))
        sheet = wb.worksheets[0]
        header_row = [cell.value for cell in sheet[1]]

        filled_path = Path(tempfile.gettempdir()) / f"freeze_bulk_filled_{os.getpid()}.xlsx"
        for i, row_data in enumerate(rows, start=2):
            for col_idx, col_name in enumerate(header_row, start=1):
                if col_name in row_data:
                    sheet.cell(row=i, column=col_idx, value=row_data[col_name])
        wb.save(str(filled_path))

        upload_input = modal.locator('[id="bulkFreezeTicketForm_requestDataFile"]')
        await upload_input.set_input_files(str(filled_path))
        await page.wait_for_timeout(1200)

        await _select_bulk_blockade_type(page, modal, blockade_type_label)

        submit_btn = modal.get_by_role("button", name="Tạo", exact=True)
        await submit_btn.wait_for(state="visible", timeout=10000)

        async with page.expect_response(
            lambda r: "bulk-ticket:create" in r.url and r.request.method == "POST",
            timeout=20000,
        ) as create_resp_info:
            await submit_btn.click()
        create_resp = await create_resp_info.value
        try:
            create_body = await create_resp.json()
        except Exception:
            create_body = await create_resp.text()
        if not create_resp.ok:
            raise BrowserFreezeError(
                f"API tạo bulk phong tỏa trả lỗi: HTTP {create_resp.status}: {create_body}"
            )

        await page.wait_for_timeout(1000)
        await _session.save_state()

        return {
            "bulk_id": bulk_id,
            "template_columns": header_row,
            "upload_response": create_body,
        }

    try:
        async with browser_trace.traced_action(
            _session.context, name="freeze-create_bulk",
            debug_path=Path(__file__).resolve().parent / "_debug_freeze_bulk_trace.zip",
        ):
            return await asyncio.wait_for(_do_create_bulk(), timeout=CREATE_TICKET_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_freeze.png"), full_page=True)
            (debug_dir / "_debug_freeze.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserFreezeError(
            f"Timeout sau {CREATE_TICKET_TIMEOUT_S}s khi tạo bulk phong tỏa."
        ) from e
    except BrowserFreezeError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_freeze.png"), full_page=True)
            (debug_dir / "_debug_freeze.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserFreezeError(f"Lỗi khi tạo bulk phong tỏa qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()


async def search_and_export(user_id):
    """Mở/điều khiển cửa sổ thật ở trang danh sách "Đóng băng số dư": điền ô "Thông tin cần
    tìm" bằng `user_id` (giữ nguyên "Loại thông tin" mặc định "Mã định danh" — verify sống
    2026-09-04 KHÔNG cần đổi sang option khác, search theo "Mã định danh" đã trả đúng các dòng có
    cột "User ID" khớp `user_id`) → bấm "Tìm kiếm" → đọc số dòng kết quả trong bảng → bấm
    "Export" → bắt file tải về qua `page.expect_download()`, verify file > 0 byte.

    Field/nút thật (verify DOM sống 2026-09-04, xem `explore_freeze_filter*.py` lúc điều tra —
    KHÁC brief ban đầu ở 1 điểm quan trọng): ô "Thông tin cần tìm" có id thật
    `advanced_search_searchInput`, nhưng `page.get_by_placeholder("Nhập thông tin")` (như brief
    gợi ý ban đầu) KHÔNG dùng được — nó khớp CẢ ô combobox ẩn "Nhập thông tin tra cứu" (dùng cho
    "Quản lý chứng từ") vì placeholder đó CHỨA substring "Nhập thông tin", gây strict-mode
    violation dù ô kia đang ẩn (`visible=False`). Vì vậy dùng locator theo id
    `[id="advanced_search_searchInput"]` thay vì placeholder.

    Trang có ĐÚNG NHƯ BRIEF cảnh báo — 3 nút cùng chứa chữ "Export": "Export UserID có thể thu
    hồi", "Export kết quả phong toả hàng loạt", và nút "Export" đơn (đúng nút cần bấm, nằm ngay
    cạnh "Tìm kiếm", export kết quả filter hiện tại) — `get_by_role("button", name="Export",
    exact=True)` verify sống chỉ khớp ĐÚNG 1 phần tử (nút "Export" đơn), không nhầm 2 nút kia vì
    tên đầy đủ của chúng không bằng chính xác "Export".

    Verify sống 2026-09-04 với `OUTAPP_TICKET_TEST_USER_ID` (đã có nhiều ticket phong tỏa thật từ
    TC-01/02/03/04 chạy trong session): search trả về 20 dòng kết quả (`row_count=20`), export
    tải file `.xlsx` thật (`Freeze_request_<ngày>.xlsx`) kích thước 12022 bytes.

    Request tìm kiếm thật là `GET .../cxm-transaction/freeze-balance/tickets:read` (bắt qua
    `page.expect_response()` để chờ tin cậy thay vì `wait_for_timeout` mù) — chờ xong response
    này rồi mới đợi thêm 1 khoảng ngắn để bảng React kịp render trước khi đếm `.ant-table-row`.

    Bọc toàn bộ trong `asyncio.wait_for(..., timeout=CREATE_TICKET_TIMEOUT_S)` giống các hàm khác
    trong module này — cửa sổ mất focus có thể khiến 1 action Playwright treo vô thời hạn."""
    await _session.ensure_ready()
    page = _session.page

    async def _do_search_and_export():
        await _ensure_logged_in(page)

        search_field = page.locator('[id="advanced_search_searchInput"]')
        await search_field.fill(str(user_id))

        search_btn = page.get_by_role("button", name="Tìm kiếm", exact=True)
        async with page.expect_response(
            lambda r: "freeze-balance/tickets:read" in r.url and r.request.method == "GET",
            timeout=20000,
        ):
            await search_btn.click()
        await page.wait_for_timeout(500)

        rows = page.locator(".ant-table-row")
        row_count = await rows.count()

        export_btn = page.get_by_role("button", name="Export", exact=True)
        async with page.expect_download() as download_info:
            await export_btn.click()
        download = await download_info.value
        export_path = Path(tempfile.gettempdir()) / f"freeze_export_{os.getpid()}.xlsx"
        await download.save_as(str(export_path))
        export_file_size = export_path.stat().st_size

        return {
            "row_count": row_count,
            "export_file_size": export_file_size,
        }

    try:
        async with browser_trace.traced_action(
            _session.context, name="freeze-search_and_export",
            debug_path=Path(__file__).resolve().parent / "_debug_freeze_export_trace.zip",
        ):
            return await asyncio.wait_for(_do_search_and_export(), timeout=CREATE_TICKET_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_freeze.png"), full_page=True)
            (debug_dir / "_debug_freeze.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserFreezeError(
            f"Timeout sau {CREATE_TICKET_TIMEOUT_S}s khi search/export."
        ) from e
    except BrowserFreezeError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_freeze.png"), full_page=True)
            (debug_dir / "_debug_freeze.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserFreezeError(f"Lỗi khi search/export qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()
