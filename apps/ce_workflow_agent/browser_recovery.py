"""Browser automation cho regression test "Thu hồi tiền" (Money Recovery) — điều khiển 1 cửa
sổ Chromium THẬT (headed) để tạo 1 yêu cầu thu hồi đơn lẻ trên CS Tool, giống cách
browser_freeze.py làm cho Phong tỏa số dư.

Dùng LẠI session đăng nhập đã lưu của browser_outapp.py (`.playwright_outapp_state.json`) —
cùng domain CS Tool (qc-support.zalopay.vn). Chỉ tự động hoá bước TẠO yêu cầu (`INIT`) — quy
trình phê duyệt đa cấp (trưởng bộ phận → ... → CEO) không tự động hoá được vì cần nhiều role
khác nhau mà 1 operator/test account không có sẵn.

Field ID thật của modal "Tạo yêu cầu thu hồi tiền" (verify DOM thật 2026-07-30) — form có id
literal là chuỗi "Tạo yêu cầu" (không phải tên field tiếng Anh), field con nối theo pattern
`{form_id}_{field}` giống browser_outapp.py._field_id()."""

import asyncio
import os
from pathlib import Path

from playwright.async_api import async_playwright

import browser_trace

CS_ROOT_URL = os.getenv("CS_URL", "https://qc-support.zalopay.vn/ce/master/v4")
MONEY_RECOVERY_CS_URL = CS_ROOT_URL.rstrip("/") + "/apps/cxm_regain_money_module/requests"
STATE_PATH = Path(__file__).resolve().parent / ".playwright_outapp_state.json"
LOGIN_WAIT_TIMEOUT_MS = 5 * 60 * 1000
CREATE_REQUEST_TIMEOUT_S = 360  # xem lý do ở browser_freeze.py (cửa sổ mất focus có thể treo)
# Tự đóng browser nếu không có action mới trong 2 phút — tránh treo cửa sổ/tốn RAM khi người
# vận hành quên đóng sau khi test xong. Login vẫn giữ được nhờ storage_state đã lưu.
IDLE_CLOSE_SECONDS = 120

MODAL_FORM_NAME = "Tạo yêu cầu"
DEFAULT_AMOUNT = os.getenv("MONEY_RECOVERY_TEST_AMOUNT", "1000")
DEFAULT_DEPARTMENT = os.getenv("MONEY_RECOVERY_TEST_DEPARTMENT", "CE")
DEFAULT_DESCRIPTION = "Test tự động - CE Agent regression"
# Loại yêu cầu (RecallType) verify thật 2026-07-30 — dropdown thật có 10 option, text khác chút
# so với tên enum ngắn trong docs/features/money_recovery.md. Chọn theo INDEX, mặc định index 3
# = "Xử lý giao dịch lỗi do nội bộ" (RT_FROM_INTERNAL) — loại trung tính, không đụng tới luồng
# liên hệ Freeze Balance (case thu hồi thiếu tiền) hay luồng gian lận cần điều tra Risk.
DEFAULT_REQUEST_TYPE_INDEX = int(os.getenv("MONEY_RECOVERY_TEST_TYPE_INDEX", "3"))
# "User ID nhận tiền" (userTo) tự động điền sẵn giá trị mặc định NÀY và bị disabled trên UI thật
# (verify DOM 2026-07-30, value="181203000001502") — không cần/không thể tự điền tay.
# "Chứng từ đính kèm" là field bắt buộc duy nhất cần file thật — dùng CHUNG ảnh test đã có sẵn
# cho Out-App Ticket (OUTAPP_TICKET_TEST_IMAGE_PATH) vì chỉ cần 1 file hợp lệ, không có yêu cầu
# nội dung ảnh cụ thể.
ATTACHMENT_PATH = Path(
    os.getenv("OUTAPP_TICKET_TEST_IMAGE_PATH", str(Path.home() / "Downloads" / "bank_test.jpg"))
)


class BrowserRecoveryError(Exception):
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


def _field_id(field):
    return f"{MODAL_FORM_NAME}_{field}"


async def _ensure_logged_in(page):
    await page.goto(MONEY_RECOVERY_CS_URL, wait_until="domcontentloaded")
    try:
        await page.get_by_role("button", name="Tạo yêu cầu", exact=True).wait_for(timeout=5000)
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
        await page.get_by_role("button", name="Tạo yêu cầu", exact=True).wait_for(timeout=LOGIN_WAIT_TIMEOUT_MS)
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        current_url = "unknown"
        try:
            current_url = page.url
            await page.screenshot(path=str(debug_dir / "_debug_recovery.png"), full_page=True)
            (debug_dir / "_debug_recovery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserRecoveryError(
            "Không thấy màn hình Thu hồi tiền sau khi chờ đăng nhập — kiểm tra lại URL CS Tool / "
            f"thao tác đăng nhập trong cửa sổ vừa mở. URL hiện tại khi timeout: {current_url}"
        ) from e
    await _session.save_state()


async def _select_by_index(page, field_id, index):
    """Giống browser_freeze.py._select_by_index() — loại trừ panel dropdown antd cũ còn ẩn
    trong DOM (`ant-select-dropdown-hidden`) để không trúng nhầm panel đã đóng từ lần mở trước."""
    await page.locator(f'[id="{field_id}"]').click(force=True)
    await page.wait_for_timeout(400)
    options = page.locator(
        ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content"
    )
    await options.first.wait_for(state="visible", timeout=10000)
    await options.nth(index).click(force=True)
    await page.wait_for_timeout(200)


async def _select_by_text(page, field_id, text):
    """Giống _select_by_index() nhưng khớp option theo TEXT hiển thị thay vì vị trí — dùng khi
    biết tên option cần chọn (vd tên phòng ban "CE") nhưng chưa xác định được index cố định qua
    dò DOM thật. Phát hiện thật (2026-08-06): "Bộ phận tạo yêu cầu" (`createdByDepartment`) là
    antd Select, KHÔNG PHẢI text input như ghi nhận ban đầu ở docstring create_request() — .fill()
    không có tác dụng thật trên field này."""
    await page.locator(f'[id="{field_id}"]').click(force=True)
    await page.wait_for_timeout(400)
    options = page.locator(
        ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content"
    )
    await options.first.wait_for(state="visible", timeout=10000)
    await options.filter(has_text=text).first.click(force=True)
    await page.wait_for_timeout(200)


async def create_request(user_id, amount=DEFAULT_AMOUNT, department=DEFAULT_DEPARTMENT,
                          request_type_index=DEFAULT_REQUEST_TYPE_INDEX, description=DEFAULT_DESCRIPTION,
                          trans_id=None):
    """Mở/điều khiển cửa sổ thật, tạo 1 yêu cầu thu hồi tiền đơn lẻ, trả về response thật.

    Field id thật (dò DOM 2026-07-30, đính chính 2026-08-06): `requestType` (select, Loại yêu cầu
    — 10 option, chọn theo index), `createdByDepartment` (**select** antd, Bộ phận tạo yêu cầu —
    bắt buộc, chọn theo TEXT qua `_select_by_text()` — ghi nhận ban đầu là "text" SAI, .fill()
    không có tác dụng thật), `userFrom` (text,
    User ID cần thu hồi), `files` (input type=file, Chứng từ đính kèm — BẮT BUỘC, dùng
    ATTACHMENT_PATH), `reason` (textarea, Mô tả chi tiết giao dịch — bắt buộc). `userCreate`/
    `requestDate` readonly tự điền. `userTo` (User ID nhận tiền) disabled với giá trị mặc định
    có sẵn, không cần điền. `amount` field không theo prefix modal (id="amount" trơn).

    `trans_id` (optional, không có id ổn định — dùng placeholder "Nhập TransID"): docs mô tả
    field "Diễn giải" tự điền "Thu hồi cho giao dịch {transid}" khi có TransID ≠ 0. Nếu truyền
    `trans_id` VÀ `description=None`, hàm sẽ điền TransID rồi ĐỌC LẠI `reason` thay vì tự điền,
    để verify đúng hành vi auto-fill này — không suy đoán từ doc.

    Nút submit thật tên "Tạo mới" (khác nút "Tạo yêu cầu" mở modal — dùng exact=True để không
    nhầm, học từ bug thật gặp ở browser_freeze.py với nút "Tạo")."""
    await _session.ensure_ready()
    page = _session.page

    async def _do_create():
        await _ensure_logged_in(page)

        await page.get_by_role("button", name="Tạo yêu cầu", exact=True).click()
        await page.wait_for_timeout(1000)

        await _select_by_index(page, _field_id("requestType"), request_type_index)
        await _select_by_text(page, _field_id("createdByDepartment"), department)
        await page.locator(f'[id="{_field_id("userFrom")}"]').fill(str(user_id))
        await page.locator('[id="amount"]').fill(str(amount))

        auto_filled_reason = None
        trans_id_field_disabled = None
        if trans_id:
            trans_id_field = page.get_by_placeholder("Nhập TransID")
            trans_id_field_disabled = await trans_id_field.is_disabled()
            if trans_id_field_disabled:
                # Verify thật 2026-07-31: field TransID mặc định DISABLED trong modal "Tạo yêu
                # cầu" đơn lẻ — không suy đoán tại sao (có thể cần chọn 1 Loại yêu cầu cụ thể
                # nào đó mới enable), chỉ ghi nhận đúng quan sát, không cố ép điền vào field
                # disabled (fill() sẽ timeout chờ enabled vô ích).
                pass
            else:
                await trans_id_field.fill(str(trans_id))
                await page.keyboard.press("Tab")
                await page.wait_for_timeout(500)
                auto_filled_reason = (await page.locator(f'[id="{_field_id("reason")}"]').input_value()).strip()

        if not ATTACHMENT_PATH.exists():
            raise BrowserRecoveryError(
                f"Không tìm thấy file chứng từ tại {ATTACHMENT_PATH} — đặt file test vào đúng "
                "đường dẫn này (hoặc set OUTAPP_TICKET_TEST_IMAGE_PATH trong .env)."
            )
        await page.locator(f'[id="{_field_id("files")}"]').set_input_files(str(ATTACHMENT_PATH))
        await page.wait_for_timeout(500)

        if description:
            await page.locator(f'[id="{_field_id("reason")}"]').fill(description)
        elif not auto_filled_reason:
            # "Mô tả chi tiết giao dịch" là field bắt buộc — nếu không tự điền tay (description
            # rỗng để quan sát auto-fill) VÀ tool cũng không tự điền gì, phải tự điền fallback để
            # không bị chặn submit vì field trống, vẫn giữ nguyên auto_filled_reason="" đã quan
            # sát được để TC báo đúng thực tế (không phải suy đoán).
            await page.locator(f'[id="{_field_id("reason")}"]').fill(
                f"Test tự động - CE Agent regression (TransID {trans_id})"
            )

        submit_btn = page.get_by_role("button", name="Tạo mới", exact=True)
        await submit_btn.wait_for(state="visible", timeout=10000)

        async with page.expect_response(
            lambda r: "requests" in r.url and r.request.method == "POST",
            timeout=20000,
        ) as create_resp_info:
            await submit_btn.click()
        create_resp = await create_resp_info.value
        create_body = await create_resp.json()
        if not create_resp.ok:
            raise BrowserRecoveryError(f"API tạo yêu cầu thu hồi trả lỗi: HTTP {create_resp.status}: {create_body}")

        data = create_body.get("data", create_body)
        await _session.save_state()

        return {
            "user_id": user_id,
            "amount": amount,
            "trans_id": trans_id,
            "trans_id_field_disabled": trans_id_field_disabled,
            "auto_filled_reason": auto_filled_reason,
            "response": data,
        }

    try:
        async with browser_trace.traced_action(
            _session.context, name="recovery-create_request",
            debug_path=Path(__file__).resolve().parent / "_debug_recovery_trace.zip",
        ):
            return await asyncio.wait_for(_do_create(), timeout=CREATE_REQUEST_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_recovery.png"), full_page=True)
            (debug_dir / "_debug_recovery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserRecoveryError(
            f"Timeout sau {CREATE_REQUEST_TIMEOUT_S}s khi tạo yêu cầu thu hồi — cửa sổ Chromium "
            "có thể đang bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
    except BrowserRecoveryError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_recovery.png"), full_page=True)
            (debug_dir / "_debug_recovery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserRecoveryError(f"Lỗi khi tạo yêu cầu thu hồi qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()
