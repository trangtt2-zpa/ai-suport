"""Browser automation cho regression test "Phong tỏa số dư" (Freeze Balance) — điều khiển 1
cửa sổ Chromium THẬT (headed) để tạo ticket phong tỏa đơn lẻ trên CS Tool, giống cách
browser_outapp.py làm cho Out-App Ticket.

Dùng LẠI session đăng nhập đã lưu của browser_outapp.py (`.playwright_outapp_state.json`) —
cùng domain CS Tool (qc-support.zalopay.vn), không cần đăng nhập riêng lần 2. Mỗi module vẫn
giữ singleton browser session RIÊNG (cửa sổ Chromium khác nhau), chỉ chia sẻ file cookie login.

Field ID thật của modal "Tạo yêu cầu phong toả số dư ví" (verify DOM thật 2026-07-30, xem
docstring create_ticket() để biết chi tiết dò tìm) — không đoán theo tên hiển thị UI vì label
và control không phải sibling trực tiếp trong DOM antd.
"""

import asyncio
import os
from pathlib import Path

from playwright.async_api import async_playwright

import browser_trace

CS_ROOT_URL = os.getenv("CS_URL", "https://qc-support.zalopay.vn/ce/master/v4")
FREEZE_BALANCE_CS_URL = CS_ROOT_URL.rstrip("/") + "/apps/freeze_balance_module/ticket-list"
# Dùng CHUNG file state với browser_outapp.py — cùng domain/session CS Tool, tránh phải đăng
# nhập tay lần 2 cho module khác trong cùng CS Tool.
STATE_PATH = Path(__file__).resolve().parent / ".playwright_outapp_state.json"
LOGIN_WAIT_TIMEOUT_MS = 5 * 60 * 1000
# An toàn chặn treo vô hạn (verify thật 2026-07-30: cửa sổ mất focus có thể khiến 1 action
# Playwright treo mãi không lỗi, gặp lần đầu ở browser_outapp.py với Trust Thẻ, gặp lại ở đây).
# 360s = đủ rộng cho cả trường hợp session vừa hết hạn cần chờ login tay thật (tối đa
# LOGIN_WAIT_TIMEOUT_MS = 5 phút, nằm trong _ensure_logged_in) CỘNG THÊM buffer cho phần điền
# form (~10-20s bình thường) — vẫn có giới hạn rõ ràng, không còn treo vô thời hạn như trước.
CREATE_TICKET_TIMEOUT_S = 360
# Tự đóng browser nếu không có action mới trong 2 phút — tránh treo cửa sổ/tốn RAM khi người
# vận hành quên đóng sau khi test xong. Login vẫn giữ được nhờ storage_state đã lưu.
IDLE_CLOSE_SECONDS = 120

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


class _Session:
    """Giữ 1 browser context + page duy nhất cho cả process — riêng cửa sổ so với
    browser_outapp.py, chỉ dùng chung file login state."""

    def __init__(self):
        self.playwright = None
        self.browser = None
        self.context = None
        self.page = None
        self.idle_close_task = None

    async def ensure_ready(self):
        self._cancel_idle_close()
        if self.page is not None:
            try:
                if not self.page.is_closed() and self.browser.is_connected():
                    return
            except Exception:
                pass
            self.playwright = None
            self.browser = None
            self.context = None
            self.page = None

        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(
            headless=False, args=["--start-maximized"]
        )
        storage_state = str(STATE_PATH) if STATE_PATH.exists() else None
        self.context = await self.browser.new_context(storage_state=storage_state, no_viewport=True)
        await self.context.tracing.start(screenshots=True, snapshots=True, sources=True)
        self.page = await self.context.new_page()

    async def save_state(self):
        await self.context.storage_state(path=str(STATE_PATH))

    def _cancel_idle_close(self):
        if self.idle_close_task and not self.idle_close_task.done():
            self.idle_close_task.cancel()
        self.idle_close_task = None

    def schedule_idle_close(self):
        self._cancel_idle_close()
        self.idle_close_task = asyncio.create_task(self._close_after_idle())

    async def _close_after_idle(self):
        try:
            await asyncio.sleep(IDLE_CLOSE_SECONDS)
        except asyncio.CancelledError:
            return
        try:
            if self.browser:
                await self.browser.close()
            if self.playwright:
                await self.playwright.stop()
        except Exception:
            pass
        self.playwright = None
        self.browser = None
        self.context = None
        self.page = None
        self.idle_close_task = None


_session = _Session()


async def _ensure_logged_in(page):
    """Điều hướng tới trang danh sách Freeze Balance; nếu session hết hạn thì lái qua bước
    Login + account picker giống browser_outapp.py._ensure_logged_in() (cùng SSO CS Tool)."""
    await page.goto(FREEZE_BALANCE_CS_URL, wait_until="domcontentloaded")
    try:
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

    try:
        await page.get_by_role("button", name="Tạo yêu cầu").wait_for(timeout=LOGIN_WAIT_TIMEOUT_MS)
    except Exception as e:
        raise BrowserFreezeError(
            "Không thấy màn hình Freeze Balance sau khi chờ đăng nhập — kiểm tra lại URL CS "
            "Tool / thao tác đăng nhập trong cửa sổ vừa mở."
        ) from e
    await _session.save_state()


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
