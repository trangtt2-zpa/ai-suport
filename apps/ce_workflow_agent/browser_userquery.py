"""Browser automation cho regression test "Thông tin tài khoản" (User Query) — điều khiển 1
cửa sổ Chromium THẬT (headed) để tra cứu profile 1 user trên CS Tool. KHÁC 2 module trước
(Freeze Balance/Money Recovery): đây là hành động ĐỌC thuần (không tạo ticket, không side
effect thật nào trên hệ thống) nên rủi ro thấp hơn hẳn.

Dùng LẠI session đăng nhập đã lưu của browser_outapp.py (`.playwright_outapp_state.json`) —
cùng domain CS Tool. Verify DOM thật 2026-07-31: sau khi hoàn tất SSO login, trang redirect về
URL GỐC của CS Tool (`.../v4`) thay vì quay lại đúng deep-link `ce_user_information` như các
module khác — phải tự `goto()` lại URL đích sau khi phát hiện đã login xong, không chỉ chờ
element xuất hiện trên trang hiện tại (xem _ensure_logged_in())."""

import asyncio
import os
from pathlib import Path

from playwright.async_api import async_playwright

CS_ROOT_URL = os.getenv("CS_URL", "https://qc-support.zalopay.vn/ce/master/v4")
USER_QUERY_CS_URL = CS_ROOT_URL.rstrip("/") + "/apps/ce_user_information"
STATE_PATH = Path(__file__).resolve().parent / ".playwright_outapp_state.json"
LOGIN_WAIT_TIMEOUT_MS = 5 * 60 * 1000
SEARCH_TIMEOUT_S = 360  # xem lý do ở browser_freeze.py (cửa sổ mất focus có thể treo)
# Tự đóng browser nếu không có action mới trong 2 phút — tránh treo cửa sổ/tốn RAM khi người
# vận hành quên đóng sau khi test xong. Login vẫn giữ được nhờ storage_state đã lưu.
IDLE_CLOSE_SECONDS = 120

# "Loại thông tin" — verify thật 2026-07-31, dropdown có đúng 5 option: Số điện thoại,
# ZALOPAY_ID, ZALO_ID, Số giấy tờ, Số điện thoại Zalo. Khác Freeze Balance/Money Recovery, 5
# option này text RÕ NGHĨA và phân biệt được nên chọn theo TEXT thay vì index.
DEFAULT_INFO_TYPE = os.getenv("USER_QUERY_TEST_INFO_TYPE", "ZALOPAY_ID")


class BrowserUserQueryError(Exception):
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
    """Điều hướng tới trang Thông tin tài khoản; nếu session hết hạn thì lái qua Login +
    account picker. QUAN TRỌNG (verify thật 2026-07-31): sau khi login xong, trang redirect về
    URL GỐC CS Tool (`.../v4`) — KHÔNG tự quay lại đúng deep-link như Out-App Ticket/Freeze
    Balance/Money Recovery. Phải tự `goto()` lại URL đích, lặp lại tối đa 15 lần x 20s (~5 phút)
    để chờ user thao tác Face/PIN/security key xong rồi mới goto lại thành công."""
    await page.goto(USER_QUERY_CS_URL, wait_until="load")
    try:
        await page.locator('[id="type"]').wait_for(timeout=4000)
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
            await page.locator('[id="type"]').wait_for(timeout=20000)
            await _session.save_state()
            return
        except Exception:
            try:
                await page.goto(USER_QUERY_CS_URL, wait_until="load", timeout=10000)
            except Exception:
                pass

    raise BrowserUserQueryError(
        "Không thấy màn hình Thông tin tài khoản sau khi chờ đăng nhập — kiểm tra lại thao tác "
        "đăng nhập trong cửa sổ vừa mở."
    )


async def _read_all_description_fields(page):
    """Đọc toàn bộ cặp label/value trong khối antd Descriptions ("Thông tin khách hàng") — dùng
    class `ant-descriptions-item-label`/`-content` chung của antd, không cần biết trước danh
    sách field cụ thể (tool có thể thêm/đổi field theo thời gian).

    QUAN TRỌNG (verify thật 2026-07-31, bug thật gặp): dòng "Tên" hiển thị KHÔNG có label kèm
    theo (chỉ có `.ant-descriptions-item-content`, không có `.ant-descriptions-item-label` cùng
    hàng) — nếu query 2 class riêng rồi zip() theo vị trí, thiếu 1 label sẽ làm lệch toàn bộ
    cặp label/value về sau (VD "UserID" bị khớp nhầm với giá trị của "Tên"). Phải đọc theo từng
    `.ant-descriptions-item-container` (label+value luôn cùng 1 container), bỏ qua container
    không có label thay vì zip 2 danh sách tách rời."""
    containers = page.locator(".ant-descriptions-item-container")
    count = await containers.count()
    fields = {}
    for i in range(count):
        container = containers.nth(i)
        label_el = container.locator(".ant-descriptions-item-label")
        if await label_el.count() == 0:
            continue
        label = (await label_el.inner_text()).strip()
        value = (await container.locator(".ant-descriptions-item-content").inner_text()).strip()
        fields[label] = value
    return fields


async def _read_table_row_fields(page, row):
    """Đọc 1 dòng bảng liệt kê kết quả (xem docstring `search_profile`) thành dict theo header
    text của bảng — không hard-code tên/thứ tự cột vì antd Table có thể đổi cột theo thời gian."""
    headers = page.locator(".ant-table-thead .ant-table-cell")
    header_count = await headers.count()
    header_texts = [(await headers.nth(i).inner_text()).strip() for i in range(header_count)]
    cells = row.locator(".ant-table-cell")
    cell_count = await cells.count()
    fields = {}
    for i in range(min(header_count, cell_count)):
        fields[header_texts[i]] = (await cells.nth(i).inner_text()).strip()
    return fields


async def _find_table_row_by_user_id(page, user_id):
    """Tìm dòng trong bảng liệt kê có cột UserID khớp đúng `user_id`. Trả về `None` nếu không
    có dòng nào khớp (KHÔNG raise — để caller tự quyết định đó là lỗi hay kết quả hợp lệ khi
    `expect_not_found=True`)."""
    headers = page.locator(".ant-table-thead .ant-table-cell")
    header_texts = [(await headers.nth(i).inner_text()).strip() for i in range(await headers.count())]
    try:
        userid_col = header_texts.index("UserID")
    except ValueError:
        userid_col = 1  # fallback quan sát thật 2026-07-31: cột UserID luôn đứng thứ 2 (sau ảnh)

    rows = page.locator(".ant-table-tbody tr.ant-table-row")
    for i in range(await rows.count()):
        row = rows.nth(i)
        cell_text = (await row.locator(".ant-table-cell").nth(userid_col).inner_text()).strip()
        if cell_text == str(user_id):
            return row
    return None


async def search_profile(user_id, info_type=DEFAULT_INFO_TYPE, search_value=None,
                          expect_not_found=False):
    """Mở/điều khiển cửa sổ thật, tra cứu profile theo `info_type` (mặc định ZALOPAY_ID), trả
    về toàn bộ field hiển thị trong kết quả.

    `search_value` (mặc định = `user_id` nếu không truyền): giá trị THẬT sẽ điền vào ô tra cứu
    — tách riêng khỏi `user_id` để hỗ trợ tra cứu bằng field KHÁC UserID (VD "Số giấy tờ") mà
    vẫn verify đúng kết quả trả về là của `user_id` nào. `expect_not_found=True`: dùng cho case
    user không tồn tại — không coi "không thấy kết quả" là lỗi, mà là kết quả ĐÚNG cần verify
    (tool xử lý gracefully, không crash).

    QUAN TRỌNG (verify thật 2026-07-31): kết quả tra cứu có 2 DẠNG UI KHÁC NHAU tuỳ `info_type`
    — tra theo ZALOPAY_ID trả thẳng 1 card antd Descriptions ("Thông tin khách hàng", field id
    unique). Nhưng tra theo field khác (VD "Số giấy tờ") trả về 1 antd TABLE liệt kê MỌI user
    khớp field đó (cột Hình ảnh/UserID/Loại giấy tờ/Số điện thoại/Tên khách hàng/Trạng thái/KYC
    Level — UserID là link `<a target="_blank">` nhưng KHÔNG cần click qua tab mới, đọc thẳng
    text trong ô là đủ dữ liệu để verify). Code phải chờ và phân biệt cả 2 dạng (`_wait_for_...`
    dùng `Locator.or_()`) thay vì chỉ chờ card như trước — chờ cứng riêng card từng gây timeout
    thật khi tra theo "Số giấy tờ".

    Field id thật (dò DOM 2026-07-31): `type` (select, Loại thông tin), `infoValue` (text, ô
    nhập giá trị tra cứu). Verify khớp: sau khi search, field "UserID" trong kết quả (card HOẶC
    dòng bảng đã tìm đúng) phải khớp `user_id` — nếu không khớp/không thấy (và
    `expect_not_found=False`), coi là tra cứu thất bại (không đoán mù)."""
    await _session.ensure_ready()
    page = _session.page
    if search_value is None:
        search_value = user_id

    async def _do_search():
        await _ensure_logged_in(page)

        await page.locator('[id="type"]').click(force=True)
        await page.wait_for_timeout(400)
        option = page.locator(
            ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content",
            has_text=info_type,
        ).first
        await option.wait_for(state="visible", timeout=10000)
        await option.click(force=True)
        await page.wait_for_timeout(200)

        await page.locator('[id="infoValue"]').fill(str(search_value))
        await page.get_by_role("button", name="Tìm kiếm", exact=True).click()

        card_marker = page.locator(".ant-descriptions-item-label", has_text="UserID")
        table_marker = page.locator(".ant-table-tbody tr.ant-table-row")
        either_marker = card_marker.or_(table_marker)

        try:
            await either_marker.first.wait_for(
                state="visible", timeout=8000 if expect_not_found else 15000
            )
        except Exception:
            if expect_not_found:
                await _session.save_state()
                return {"user_id": user_id, "info_type": info_type, "search_value": search_value, "found": False}
            raise

        if await table_marker.count() > 0:
            row = await _find_table_row_by_user_id(page, user_id)
            if row is None:
                if expect_not_found:
                    await _session.save_state()
                    return {"user_id": user_id, "info_type": info_type, "search_value": search_value, "found": False}
                raise BrowserUserQueryError(
                    f"Bảng kết quả tra cứu không có dòng nào khớp UserID {user_id!r}."
                )
            fields = await _read_table_row_fields(page, row)
        else:
            await page.wait_for_timeout(500)  # cho các field còn lại (balance, KYC...) render xong
            fields = await _read_all_description_fields(page)

        found_user_id = fields.get("UserID", "").strip()

        if expect_not_found:
            # Tìm thấy kết quả dù kỳ vọng không có — vẫn trả về thật (không đoán), để TC tự
            # đánh giá đây là fail hay 1 kết quả bất ngờ cần xem lại.
            await _session.save_state()
            return {"user_id": user_id, "info_type": info_type, "search_value": search_value,
                     "found": True, "fields": fields}

        if found_user_id != str(user_id):
            raise BrowserUserQueryError(
                f"Kết quả tra cứu không khớp UserID — kỳ vọng {user_id!r}, thấy {found_user_id!r} "
                f"(hoặc không tìm thấy user)."
            )

        await _session.save_state()
        return {"user_id": user_id, "info_type": info_type, "fields": fields}

    try:
        return await asyncio.wait_for(_do_search(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi tra cứu profile — cửa sổ Chromium có thể đang "
            "bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
    except BrowserUserQueryError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(f"Lỗi khi tra cứu profile qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()
