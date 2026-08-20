"""Browser automation cho regression test "TPE - Thông tin giao dịch" — điều khiển 1 cửa sổ
Chromium THẬT (headed) để tra cứu log giao dịch theo UserID trên CS Tool. Giống
browser_userquery.py: đây là hành động ĐỌC thuần, không có side effect.

Dùng LẠI session đăng nhập đã lưu của browser_outapp.py (`.playwright_outapp_state.json`)."""

import asyncio
import os
from pathlib import Path

from playwright.async_api import async_playwright

import browser_trace

CS_ROOT_URL = os.getenv("CS_URL", "https://qc-support.zalopay.vn/ce/master/v4")
TPE_CS_URL = CS_ROOT_URL.rstrip("/") + "/ce_loopup/tpe"
STATE_PATH = Path(__file__).resolve().parent / ".playwright_outapp_state.json"
LOGIN_WAIT_TIMEOUT_MS = 5 * 60 * 1000
SEARCH_TIMEOUT_S = 360
# Tự đóng browser nếu không có action mới trong 2 phút — tránh treo cửa sổ/tốn RAM khi người
# vận hành quên đóng sau khi test xong. Login vẫn giữ được nhờ storage_state đã lưu.
IDLE_CLOSE_SECONDS = 120

# "Loại thông tin" verify thật 2026-07-31 — dropdown thật có 9 option (nhiều hơn 4 InfoType
# ghi trong docs/features/tpe_transaction.md: TransID/UserID/AppUser/AppTransID/Phone number/
# RefTransID/Phone (Cổng)/Email (Cổng)/Description). Chọn theo TEXT "UserID" vì rõ nghĩa.
DEFAULT_INFO_TYPE = os.getenv("TPE_TEST_INFO_TYPE", "UserID")


class BrowserTpeError(Exception):
    pass


class _Session:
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
    """Giống browser_userquery.py._ensure_logged_in() — sau login CÓ THỂ bị redirect về URL
    gốc CS Tool thay vì quay lại đúng deep-link, nên poll + tự goto() lại thay vì chỉ chờ 1 lần."""
    await page.goto(TPE_CS_URL, wait_until="load")
    try:
        await page.get_by_role("button", name="Tìm kiếm", exact=True).wait_for(timeout=4000)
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
            await page.get_by_role("button", name="Tìm kiếm", exact=True).wait_for(timeout=20000)
            await _session.save_state()
            return
        except Exception:
            try:
                await page.goto(TPE_CS_URL, wait_until="load", timeout=10000)
            except Exception:
                pass

    raise BrowserTpeError(
        "Không thấy màn hình TPE - Thông tin giao dịch sau khi chờ đăng nhập — kiểm tra lại "
        "thao tác đăng nhập trong cửa sổ vừa mở."
    )


async def search_transactions(user_id, info_type=DEFAULT_INFO_TYPE, search_value=None):
    """Mở/điều khiển cửa sổ thật, tra cứu log giao dịch theo `info_type` (mặc định UserID), trả
    về tổng số dòng kết quả + dữ liệu dòng đầu tiên.

    `search_value` (mặc định = `user_id` nếu không truyền): giá trị THẬT điền vào ô tra cứu —
    tách riêng khỏi `user_id` để hỗ trợ tra theo field KHÁC UserID (VD "TransID") mà vẫn verify
    được kết quả đúng thuộc `user_id` nào (đối chiếu cột UserID của dòng kết quả).

    "Loại thông tin" không có id ổn định trên DOM thật (antd sinh id tự động `rc_select_N`, đổi
    theo số Select đã mount trước đó trên trang) — click qua `.ant-form-item-row` chứa đúng
    label "Loại thông tin" rồi tìm `.ant-select-selector` bên trong, KHÔNG dùng id trực tiếp."""
    await _session.ensure_ready()
    page = _session.page
    if search_value is None:
        search_value = user_id

    async def _do_search():
        await _ensure_logged_in(page)

        row = page.locator(".ant-row.ant-form-item-row", has_text="Loại thông tin")
        await row.locator(".ant-select-selector").click(force=True)
        await page.wait_for_timeout(400)
        option = page.locator(
            ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content",
            has_text=info_type,
        ).first
        await option.wait_for(state="visible", timeout=10000)
        await option.click(force=True)
        await page.wait_for_timeout(200)

        await page.locator('[id="infoValues"]').fill(str(search_value))
        await page.get_by_role("button", name="Tìm kiếm", exact=True).click()

        result_rows = page.locator(".ant-table-tbody tr.ant-table-row")
        try:
            await result_rows.first.wait_for(state="visible", timeout=15000)
        except Exception:
            raise BrowserTpeError(
                f"Không tìm thấy giao dịch nào cho {info_type}={search_value!r} — kiểm tra lại "
                "giá trị tra cứu hoặc khoảng thời gian filter mặc định."
            )
        await page.wait_for_timeout(500)

        total_rows = await result_rows.count()
        first_row_cells = await result_rows.first.locator("td").all_inner_texts()
        header_cells = await page.locator(".ant-table-thead th.ant-table-cell").all_inner_texts()

        await _session.save_state()
        return {
            "user_id": user_id,
            "info_type": info_type,
            "search_value": search_value,
            "total_rows": total_rows,
            "headers": header_cells,
            "first_row": first_row_cells,
        }

    try:
        async with browser_trace.traced_action(
            _session.context, name="tpe-search_transactions",
            debug_path=Path(__file__).resolve().parent / "_debug_tpe_trace.zip",
        ):
            return await asyncio.wait_for(_do_search(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_tpe.png"), full_page=True)
            (debug_dir / "_debug_tpe.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserTpeError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi tra cứu giao dịch — cửa sổ Chromium có thể "
            "đang bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
    except BrowserTpeError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_tpe.png"), full_page=True)
            (debug_dir / "_debug_tpe.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserTpeError(f"Lỗi khi tra cứu giao dịch qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()
