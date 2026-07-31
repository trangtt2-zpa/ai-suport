"""Browser automation cho TC-01 (Xác minh chính chủ) — điều khiển 1 cửa sổ Chromium THẬT
(headed, không headless) để thao tác trên CS Tool y hệt user thật, người vận hành nhìn
thấy trực tiếp và có thể tự làm bước submit chứng từ (upload ảnh thật) ngay trong cùng cửa sổ đó.

Đây là chế độ browser thật, tồn tại song song với chế độ gọi API trực tiếp qua
`packages/ce_clients/outapp_ticket_api.py`. Browser mode không cần session token/API base URL,
chỉ cần 1 lần đăng nhập tay đầu tiên (SSO Microsoft, có thể yêu cầu
Face/fingerprint/PIN/security key tuỳ máy); session sau đó được lưu lại
(`storage_state`) để không phải đăng nhập lại mỗi lần chạy.

create_ticket() dưới đây đã được verify trực tiếp với DOM thật của CS Tool QC (không còn là
suy đoán) — xem lịch sử chat lúc dò selector để biết chi tiết. Modal "Tạo yêu cầu cung cấp
chứng từ" có 4 field bắt buộc (UserId, Loại yêu cầu, Nguồn yêu cầu, SĐT nhận ZNS) — nhiều hơn
so với suy đoán ban đầu (chỉ có UserId + Loại yêu cầu). ticket_id/hash_link đọc thẳng từ
response thật của POST .../api/ticket/create (bắt qua page.expect_response()) — cách cũ (tìm
lại qua bảng danh sách rồi bấm icon Copy đọc clipboard) từng bắt NHẦM ticket cũ khi có nhiều
ticket cùng loại, đã bỏ hẳn.

submit_documents() tự động hoá bước "submit chứng từ" giữa 2 nút ①② — trước đây bước này để
thao tác tay vì tưởng chỉ cần verify-phone/OTP, nhưng thực ra là 1 form nhiều giai đoạn khá
phức tạp (Xác minh nguồn gốc số dư Ví: 2 ảnh → CCCD 2 mặt + chân dung: 3 ảnh), KHÔNG có bước
OTP nào. Test với ảnh rỗng/placeholder từng bị hệ thống âm thầm từ chối ở đoạn CCCD/chân dung
(không sinh network call, ticket kẹt ở "Tạo mới") — submit_documents() dùng ảnh test THẬT
(BANK_TEST_IMAGE_PATH) cho mọi ô upload và verify từng ảnh qua network response thật, không
che giấu nếu vẫn fail.

approve_ticket() cũng đã verify thật (2026-07-29, cùng ticket) — nút thật tên "Chấp thuận" (không
phải "Chấp nhận"), dialog xác nhận bấm "Đồng ý" (không phải "Xác nhận"), và bấm "Xử lý" trên
dòng ticket mở ra 1 TAB MỚI (trang chi tiết riêng), không xử lý ngay trong bảng danh sách như
suy đoán ban đầu. Toàn bộ chuỗi Tạo mới → Chờ xử lý → Hoàn thành đã chạy thật thành công.

Verify thật thêm 2026-07-30: trước khi bấm "Chấp thuận", approve_ticket() giờ tự đọc lại
"Loại yêu cầu"/"Trạng thái"/mục "Chứng từ" ngay trên trang chi tiết và dừng lại (ném lỗi) nếu có
gì bất thường (vd. ticket chưa ở "Chờ xử lý", hoặc chưa có chứng từ nào) — KHÔNG duyệt mù theo
kịch bản cũ. Field label/value trên form này nằm ở 2 cột CÙNG CẤP trong 1 `.ant-form-item-row`
(label không có sibling trực tiếp là value — phải đi lên cha rồi mới sang cột kế bên, xem
`_read_labeled_value()`). Verify xong mới điền textarea `#basic_comment` = "Oke" và bấm nút
submit thật (phân biệt với nút toggle-accordion cùng tên "Bình luận" qua `button[type=submit]`),
bắt qua response thật `POST .../api/ticket/comment` (return_code==1) để chắc chắn đã lưu trước
khi mới cho duyệt tiếp.
"""

import asyncio
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.async_api import async_playwright

CS_ROOT_URL = os.getenv("CS_URL", "https://qc-support.zalopay.vn/ce/master/v4")
OUTAPP_TICKET_CS_URL = CS_ROOT_URL.rstrip("/") + "/apps/out_app_ticket"
STATE_PATH = Path(__file__).resolve().parent / ".playwright_outapp_state.json"
LOGIN_WAIT_TIMEOUT_MS = 5 * 60 * 1000  # 5 phút — thời gian chờ user tự đăng nhập tay lần đầu
# Tự đóng browser nếu không có action mới (create/submit/approve) trong 2 phút — tránh treo cửa
# sổ/tốn RAM khi người vận hành quên đóng sau khi test xong. Login vẫn giữ được nhờ storage_state
# đã lưu, lần gọi kế tiếp tự mở lại bình thường qua ensure_ready().
IDLE_CLOSE_SECONDS = 120

MODAL_FORM_NAME = "Tạo yêu cầu cung cấp chứng từ"
# Text hiển thị đúng như option trong dropdown "Loại yêu cầu" của modal — chỉ "Xác minh chính
# chủ" đã verify thật khớp với option (TC-01, 2026-07-29). 6 loại còn lại lấy tên từ bảng
# request type trong docs/features/outapp_ticket.md, CHƯA verify text có khớp y hệt option
# hiển thị trên UI hay không — cần chạy thật ① để biết chắc, sửa lại _select_antd_option nếu
# get_by_text không match được.
DEFAULT_REQUEST_TYPE = "Xác minh chính chủ"
DEFAULT_REQUEST_SOURCE = "Call"
# SĐT nhận ZNS cho ticket test — không có chuẩn riêng, tái dùng SĐT đã gắn sẵn với
# OUTAPP_TICKET_TEST_USER_ID trong các ticket cũ (tra được qua search trên CS Tool).
DEFAULT_ZNS_PHONE = os.getenv("OUTAPP_TICKET_TEST_ZNS_PHONE", "84388838362")
# Ảnh test thật (không phải placeholder nữa) — dùng cho MỌI ô upload ở bước submit chứng từ
# (2 ảnh xác minh nguồn gốc số dư + 3 ảnh CCCD/chân dung), theo yêu cầu người vận hành.
BANK_TEST_IMAGE_PATH = Path(
    os.getenv("OUTAPP_TICKET_TEST_IMAGE_PATH", str(Path.home() / "Downloads" / "bank_test.jpg"))
)
# SĐT test dùng cho field text riêng của 1 số loại request type (vd. "Số điện thoại cần đăng ký
# Zalopay" của Tái sử dụng SĐT, verify thật 2026-07-30) — không có chuẩn riêng, chỉ cần đúng
# format SĐT VN hợp lệ cho mục đích test.
DEFAULT_TEST_PHONE_NUMBER = os.getenv("OUTAPP_TICKET_TEST_NEW_PHONE", "0909000111")
# Email SSO Microsoft dùng để tự điền/chọn account picker khi session hết hạn — chỉ để lại
# đúng phần THẬT SỰ cần chính chủ (Face/fingerprint/PIN/security key) cho user tự thao tác.
SSO_EMAIL = os.getenv("OUTAPP_TICKET_SSO_EMAIL", "trangtt2@vng.com.vn")


class BrowserOutAppError(Exception):
    pass


class _Session:
    """Giữ 1 browser context + page duy nhất cho cả process, không đóng giữa các lần gọi."""

    def __init__(self):
        self.playwright = None
        self.browser = None
        self.context = None
        self.page = None
        self.submit_page = None  # tab riêng cho trang /submit/... do create_ticket() mở
        self.idle_close_task = None

    async def ensure_ready(self):
        self._cancel_idle_close()
        if self.page is not None:
            # `page is not None` không có nghĩa là còn dùng được — cửa sổ có thể đã bị đóng/crash
            # (user tự tắt, hết bộ nhớ, ...) giữa các lần gọi. Không check thì mọi lần chạy sau
            # đều lỗi ngay ("Target page, context or browser has been closed") cho tới khi restart
            # cả server — verify thật 2026-07-30, tự relaunch nếu phát hiện đã chết thay vì kẹt cứng.
            try:
                if not self.page.is_closed() and self.browser.is_connected():
                    return
            except Exception:
                pass
            self.playwright = None
            self.browser = None
            self.context = None
            self.page = None
            self.submit_page = None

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
        self.submit_page = None
        self.idle_close_task = None


_session = _Session()


async def _ensure_logged_in(page):
    """Điều hướng tới CS Tool; nếu chưa đăng nhập (session hết hạn — xảy ra ~hàng ngày), tự lái
    qua bấm "Login" + chọn account trong picker (hoặc điền email nếu picker không hiện) — verify
    thật 2026-07-29 các bước này tự động được, KHÔNG cần chính chủ. Chỉ còn lại đúng phần thật
    sự cần user tự thao tác: Face/fingerprint/PIN/security key (và "Stay signed in?" nếu hiện),
    nên vẫn phải chờ tới LOGIN_WAIT_TIMEOUT_MS cho bước đó."""
    await page.goto(OUTAPP_TICKET_CS_URL, wait_until="domcontentloaded")
    try:
        await page.get_by_role("button", name="Tạo Link").wait_for(timeout=5000)
        return  # đã đăng nhập sẵn (storage_state còn hiệu lực)
    except Exception:
        pass

    try:
        await page.get_by_text("Login", exact=False).first.click(timeout=5000)
        await page.wait_for_timeout(1000)
    except Exception:
        pass  # có thể trang đã ở bước khác (session còn dở dang) — không chặn luồng

    try:
        account_tile = page.get_by_text(SSO_EMAIL.split("@")[0], exact=False).first
        await account_tile.wait_for(timeout=6000)
        await account_tile.click()
    except Exception:
        try:
            email_box = page.get_by_placeholder("Email, phone, or Skype")
            await email_box.wait_for(timeout=6000)
            await email_box.fill(SSO_EMAIL)
            await page.get_by_role("button", name="Next").click()
        except Exception:
            pass  # không thấy account picker lẫn email box — để user tự thao tác trong lúc chờ dưới

    try:
        await page.get_by_role("button", name="Tạo Link").wait_for(timeout=LOGIN_WAIT_TIMEOUT_MS)
    except Exception as e:
        raise BrowserOutAppError(
            "Không thấy màn hình Out-App Ticket sau khi chờ đăng nhập — "
            "kiểm tra lại URL CS Tool / thao tác đăng nhập trong cửa sổ vừa mở."
        ) from e
    await _session.save_state()


def _field_id(field):
    return f"{MODAL_FORM_NAME}_{field}"


async def _select_antd_option(page, field, option_text):
    """Mở 1 antd Select trong modal (theo id field) rồi chọn option theo text hiển thị.
    Option render qua portal ở CUỐI DOM nên phải lấy match `.last`, không phải `.first`
    (match đầu thường trùng với text ở bảng/nội dung phía sau modal, bị overlay che)."""
    await page.locator(f'[id="{_field_id(field)}"]').click(force=True)
    option = page.get_by_text(option_text, exact=False).last
    await option.wait_for(state="visible", timeout=10000)
    await page.wait_for_timeout(300)  # để dropdown hết animation trước khi click, tránh flake
    await option.click(force=True)


async def create_ticket(user_id, request_type=DEFAULT_REQUEST_TYPE, request_source=DEFAULT_REQUEST_SOURCE,
                         zns_phone=DEFAULT_ZNS_PHONE):
    """Mở/điều khiển cửa sổ thật, tạo ticket theo `request_type`, trả về ticket_id/hash_link/status.
    Chỉ luồng "Xác minh chính chủ" (request_type mặc định) đã verify thật — 6 loại request type
    còn lại dùng CHUNG modal/luồng tạo ticket này (theo docs/features/outapp_ticket.md), nhưng
    CHƯA verify text "Loại yêu cầu" có khớp đúng option hiển thị trên UI hay không.

    ticket_id/hash_link lấy TRỰC TIẾP từ response thật của POST .../api/ticket/create (bắt qua
    page.expect_response() quanh cú click "Tạo") — KHÔNG tìm lại qua bảng danh sách như cách cũ.
    Cách cũ (search theo UserId + lấy dòng `.first` khớp "Xác minh chính chủ") không đáng tin:
    với nhiều ticket cùng loại đã tạo trong ngày, `.first` có lúc bắt nhầm 1 ticket CŨ (verify
    thật 2026-07-29 — cùng 1 ticket_id lặp lại y hệt qua nhiều lần chạy khác nhau, trong khi
    hash_link lại khác nhau mỗi lần, tức đang đọc nhầm ticket). Đọc thẳng từ response API loại
    bỏ hẳn rủi ro này, cũng không cần quyền clipboard nữa.

    Sau khi lấy được hash link, tự mở nó ở 1 tab mới ngay trong cùng cửa sổ Chromium (kế bên
    tab CS Tool) và focus vào đó — người vận hành thấy sẵn màn hình submit chứng từ, không cần
    tự bấm link, chỉ cần thao tác tay tiếp (chọn nguồn/upload ảnh) ngay trong tab đó. Tab CS
    Tool (`_session.page`) vẫn giữ nguyên để `approve_ticket()` dùng lại sau này."""
    await _session.ensure_ready()
    page = _session.page
    try:
        await _ensure_logged_in(page)

        await page.get_by_role("button", name="Tạo Link").click()
        await page.locator(f'[id="{_field_id("user_id")}"]').fill(user_id)
        await _select_antd_option(page, "request_type", request_type)
        await _select_antd_option(page, "request_source", request_source)
        await page.locator(f'[id="{_field_id("zns_phone_number")}"]').fill(zns_phone)
        submit_btn = page.get_by_text("Tạo", exact=False).last
        await submit_btn.wait_for(state="visible", timeout=10000)

        async with page.expect_response(
            lambda r: "/api/ticket/create" in r.url and r.request.method == "POST",
            timeout=20000,
        ) as create_resp_info:
            await submit_btn.click()
        create_resp = await create_resp_info.value
        create_body = await create_resp.json()
        if not create_resp.ok or create_body.get("return_code") != 1:
            raise BrowserOutAppError(f"API tạo ticket trả lỗi: HTTP {create_resp.status}: {create_body}")
        data = create_body.get("data", {})
        ticket_id = str(data.get("id"))
        hash_link_id = data.get("hash_link")
        if not ticket_id or not hash_link_id:
            raise BrowserOutAppError(f"Response tạo ticket thiếu id/hash_link: {create_body}")
        status = "Tạo mới"  # ticket vừa tạo luôn ở trạng thái này, không cần đọc lại

        parsed_cs_url = urlsplit(OUTAPP_TICKET_CS_URL)
        hash_link = f"{parsed_cs_url.scheme}://{parsed_cs_url.netloc}/submit/{hash_link_id}"
        # Trang chi tiết ticket trong CS Tool (cùng URL mở ra khi bấm nút "Xử lý" trên dòng ticket
        # ở bảng danh sách — xem approve_ticket()) — dùng để hiện link "Mark" cho người vận hành
        # nhảy thẳng vào xem/xử lý ticket mà không cần tự search lại.
        detail_url = f"{OUTAPP_TICKET_CS_URL}/{ticket_id}"

        try:
            await page.locator(".ant-modal-wrap").wait_for(state="hidden", timeout=10000)
        except Exception:
            pass  # không quan trọng nữa — ticket_id/hash_link đã lấy được từ response rồi

        await _session.save_state()

        try:
            submit_page = await _session.context.new_page()
            await submit_page.goto(hash_link, wait_until="domcontentloaded")
            await submit_page.bring_to_front()
            _session.submit_page = submit_page
        except Exception:
            pass  # không chặn kết quả chính — user vẫn có thể tự bấm hash_link nếu tab lỗi

        return {"ticket_id": ticket_id, "hash_link": hash_link, "detail_url": detail_url, "status": status}
    except BrowserOutAppError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_outapp.png"), full_page=True)
            (debug_dir / "_debug_outapp.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserOutAppError(f"Lỗi khi tạo ticket qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()


async def _upload_stage(page, file_paths, stage_label):
    """Set file vào TỪNG ô upload đang trống (không đợi network ở bước này — ảnh chỉ hiện
    thumbnail preview client-side, request thật chỉ được gửi khi bấm 'Tiếp tục' cho cả stage,
    không phải ngay sau mỗi ảnh — khác với suy đoán ban đầu). Trả về số ảnh đã set thành công
    theo UI (thumbnail xuất hiện)."""
    count = await page.locator('input[type="file"]').count()
    set_ok = 0
    for i in range(count):
        try:
            await page.locator('input[type="file"]').nth(0).set_input_files(str(file_paths))
            await page.wait_for_timeout(400)
            set_ok += 1
        except Exception:
            break
    return {"stage": stage_label, "slots_found": count, "slots_set": set_ok}


MAX_DOCUMENT_STAGES = 6  # an toàn chặn loop vô hạn nếu DOM đổi bất ngờ — thực tế quan sát 2-3 giai đoạn


async def _fill_extra_text_fields(page, extra_fields):
    """Điền các input text KHÔNG PHẢI file mà 1 số request type yêu cầu ngay trên cùng màn hình
    upload ảnh — vd. "Số điện thoại cần đăng ký Zalopay" của Tái sử dụng SĐT (verify thật
    2026-07-30: thiếu field này khiến 'Tiếp tục' bị chặn bởi validate client-side, KHÔNG gửi
    request nào nên _click_continue_and_verify báo thiếu response, dễ hiểu lầm là lỗi API).
    `extra_fields` là dict {placeholder text: value}; bỏ qua an toàn nếu không tìm thấy field
    đó trên trang, vì hầu hết request type khác không có field phụ nào."""
    if not extra_fields:
        return
    for placeholder, value in extra_fields.items():
        try:
            field = page.get_by_placeholder(placeholder)
            if await field.count():
                await field.fill(value)
        except Exception:
            pass


async def _run_document_stages(page, extra_fields=None):
    """Lặp qua TẤT CẢ giai đoạn upload mà form thực tế hiển thị cho ticket này, thay vì giả
    định cố định 2 giai đoạn (2 ảnh số dư rồi 3 ảnh CCCD/chân dung) như trước — số giai đoạn và
    số ô upload mỗi giai đoạn THAY ĐỔI theo điều kiện thật của từng user (balance, ngân hàng
    liên kết, ...), CS Tool mới là nguồn sự thật cho việc user này cần nộp gì, không tự đoán
    theo business rule. Mỗi vòng: set CÙNG 1 ảnh test (BANK_TEST_IMAGE_PATH) vào mọi ô
    `input[type=file]` đang hiển thị, điền field text phụ nếu có (`extra_fields`), bấm 'Tiếp
    tục', verify qua network response thật, rồi lặp lại — dừng ngay khi 1 vòng không còn thấy ô
    upload nào (form đã hết giai đoạn thật)."""
    stages = []
    for stage_index in range(1, MAX_DOCUMENT_STAGES + 1):
        stage = await _upload_stage(page, BANK_TEST_IMAGE_PATH, f"Giai đoạn {stage_index}")
        if stage["slots_found"] == 0:
            break
        await _fill_extra_text_fields(page, extra_fields)
        stage["uploads"] = await _click_continue_and_verify(page, stage["slots_set"])
        stages.append(stage)
        await page.wait_for_timeout(1500)  # cho DOM giai đoạn kế (nếu có) kịp render trước vòng sau
    return stages


async def _click_continue_and_verify(page, expected_upload_count):
    """Bấm 'Tiếp tục' rồi verify qua network response thật của
    .../api/outapp-ticket/upload-file (return_code == 1) — request chỉ được gửi lúc submit cả
    stage, không phải ngay sau mỗi ảnh. Gom đủ `expected_upload_count` response trong 1 cửa sổ
    chờ duy nhất thay vì đợi riêng từng cái, vì không rõ trước tự thứ tự/số lượng chính xác."""
    responses = []

    def on_resp(resp):
        if "upload-file" in resp.url:
            responses.append(resp)

    page.on("response", on_resp)
    try:
        await page.get_by_text("Tiếp tục", exact=False).click()
        deadline_checks = 60  # 60 x 1s = tối đa 60s chờ đủ response
        for _ in range(deadline_checks):
            if len(responses) >= expected_upload_count:
                break
            await page.wait_for_timeout(1000)
    finally:
        page.remove_listener("response", on_resp)

    results = []
    for i, resp in enumerate(responses):
        try:
            body = await resp.json()
            ok = resp.ok and body.get("return_code") == 1
            results.append({"label": f"ảnh {i + 1}", "ok": ok, "detail": body if ok else f"HTTP {resp.status}: {body}"})
        except Exception as e:
            results.append({"label": f"ảnh {i + 1}", "ok": False, "detail": f"Không đọc được response: {e}"})
    if len(results) < expected_upload_count:
        results.append({
            "label": f"(thiếu {expected_upload_count - len(results)} response)",
            "ok": False,
            "detail": f"Chỉ thấy {len(results)}/{expected_upload_count} network call upload-file "
                      "trong 60s sau khi bấm 'Tiếp tục'.",
        })
        debug_dir = Path(__file__).resolve().parent  # thiếu response — chụp lại để debug DOM thật
        try:
            await page.screenshot(path=str(debug_dir / "_debug_outapp.png"), full_page=True)
            (debug_dir / "_debug_outapp.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
    return results


async def submit_documents(ticket_id, user_id=None, bank_source_label="Lịch sử giao dịch ngân hàng",
                            extra_fields=None):
    """Tự động hoá bước "Submit chứng từ" (giữa nút ①②) trên tab do create_ticket() mở sẵn
    (_session.submit_page) — dùng CHUNG 1 ảnh test thật tại BANK_TEST_IMAGE_PATH
    (~/Downloads/bank_test.jpg, đổi qua OUTAPP_TICKET_TEST_IMAGE_PATH nếu cần) cho MỌI ô upload,
    ở BAO NHIÊU giai đoạn mà form thật hiển thị cho ticket này (_run_document_stages) — số giai
    đoạn/số ô mỗi giai đoạn KHÔNG cố định 2 (2 ảnh số dư + 3 ảnh CCCD/chân dung) như bản cũ, vì
    nó phụ thuộc điều kiện thật của từng user (balance, ngân hàng liên kết, ...) mà mình không
    tự đoán trước được — chỉ upload cùng 1 ảnh test vào mọi ô cho tới khi form hết giai đoạn.

    Verify thật 2026-07-30 (TC-02 Reset PIN): bước "Xác minh nguồn gốc số dư Ví" chọn qua
    `bank_source_label` là màn hình CHUNG cho MỌI request type, không riêng gì "Xác minh chính
    chủ" như suy đoán ban đầu — bỏ qua bước click này thay vì lỗi cứng nếu không tìm thấy, để
    không chặn các loại vẫn chưa biết rõ UI.

    `extra_fields` (dict {placeholder: value}, xem `_fill_extra_text_fields()`) điền các input
    text KHÔNG PHẢI file mà 1 số loại yêu cầu thêm ngay trên màn hình upload — vd. "Số điện
    thoại cần đăng ký Zalopay" của Tái sử dụng SĐT (verify thật 2026-07-30: thiếu field này làm
    'Tiếp tục' bị validate chặn, KHÔNG gửi request nào, dễ hiểu lầm thành lỗi API upload).

    QUAN TRỌNG (verify thật 2026-07-29): chọn file chỉ hiện thumbnail preview client-side — API
    upload-file thật chỉ được GỬI KHI BẤM 'TIẾP TỤC' cho cả stage, không phải ngay sau mỗi ảnh
    như suy đoán ban đầu (_click_continue_and_verify xử lý đúng thứ tự này). Cuối cùng quay lại
    tab CS Tool để đọc trạng thái ticket thật (không đoán) sau khi submit."""
    if not BANK_TEST_IMAGE_PATH.exists():
        raise BrowserOutAppError(
            f"Không tìm thấy ảnh test tại {BANK_TEST_IMAGE_PATH} — đặt ảnh chứng từ test vào "
            "đúng đường dẫn này (hoặc set OUTAPP_TICKET_TEST_IMAGE_PATH trong .env)."
        )
    page = _session.submit_page
    if page is None:
        raise BrowserOutAppError("Chưa có tab submit chứng từ — chạy nút ① (Tạo ticket) trước.")

    results = {"stages": [], "final_status": None, "search_error": None}
    try:
        if bank_source_label:
            try:
                await page.get_by_text(bank_source_label, exact=False).click()
                await page.wait_for_timeout(500)
            except Exception:
                pass  # loại request type này có thể không có bước chọn nguồn — không chặn luồng

        results["stages"] = await _run_document_stages(page, extra_fields=extra_fields)
        # Luôn chụp lại trang submit ngay sau khi hết giai đoạn upload (0 file input nữa) — có
        # thể trang vẫn CHƯA thực sự xong (vd. Thanh lý số dư còn 1 bước chọn phương án Bank/
        # Ví/Từ bỏ sau ảnh, không phải file input nên loop không thấy) nên cần nhìn DOM thật để
        # biết bước tiếp theo là gì, không đoán.
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_outapp.png"), full_page=True)
            (debug_dir / "_debug_outapp.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass

        await page.wait_for_timeout(4000)  # cho backend thời gian cập nhật trạng thái ticket

        cs_page = _session.page
        await cs_page.bring_to_front()
        try:
            # Ô search "User ID/Số điện thoại" chỉ nhận user_id/SĐT, KHÔNG nhận ticket_id — phải
            # search theo user_id trước (mở rộng danh sách), rồi mới match đúng dòng theo
            # ticket_id (unique) ở bước dưới. Cũng cần đổi Trạng thái sang "Tất cả" phòng khi
            # trạng thái mới không nằm trong filter mặc định.
            if user_id:
                await cs_page.get_by_placeholder("User ID/Số điện thoại").fill(str(user_id))
            status_dd = cs_page.locator('[id="basic_status"]')
            if await status_dd.count():
                await status_dd.click(force=True)
                status_all = cs_page.get_by_text("Tất cả", exact=False).last
                await status_all.wait_for(state="visible", timeout=5000)
                await status_all.click()
            await cs_page.get_by_role("button", name="Tìm kiếm").click()
            await cs_page.wait_for_load_state("networkidle", timeout=10000)
        except Exception as e:
            results["search_error"] = str(e)  # không giấu lỗi — final_status=None kèm lý do rõ ràng
        # Match theo đúng ticket_id (unique), KHÔNG theo text "Xác minh chính chủ" — nhiều ticket
        # cùng loại có thể tồn tại cùng lúc, match theo loại từng đọc nhầm ticket khác (xem
        # docstring create_ticket()). networkidle chỉ đảm bảo hết request, KHÔNG đảm bảo bảng đã
        # re-render xong — verify thật cho thấy row có thể chưa xuất hiện ngay dù data đã về, nên
        # dùng wait_for (tự poll) thay vì count() 1 lần.
        row = cs_page.locator("tr", has_text=str(ticket_id)).first
        try:
            await row.wait_for(state="visible", timeout=8000)
            results["final_status"] = (await row.locator(".ant-tag").inner_text()).strip()
        except Exception:
            debug_dir = Path(__file__).resolve().parent
            try:
                await cs_page.screenshot(path=str(debug_dir / "_debug_outapp.png"), full_page=True)
            except Exception:
                pass

        all_uploads = [u for stage in results["stages"] for u in stage["uploads"]]
        # all([]) == True — phải tự loại trừ case "không có giai đoạn nào chạy" (vd. bank_source_label
        # không tìm thấy) để không báo pass giả khi thực chất chẳng upload được gì.
        all_uploads_ok = bool(all_uploads) and all(r["ok"] for r in all_uploads)
        results["all_uploads_ok"] = all_uploads_ok
        results["passed"] = all_uploads_ok and results["final_status"] == "Chờ xử lý"
        return results
    except BrowserOutAppError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_outapp.png"), full_page=True)
            (debug_dir / "_debug_outapp.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserOutAppError(f"Lỗi khi submit chứng từ qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()


async def _read_labeled_value(page, label):
    """Đọc giá trị của 1 field trên form chi tiết ticket (vd. "Trạng thái" -> "Chờ xử lý").
    Verify thật DOM 2026-07-30: mỗi field là 1 `.ant-row.ant-form-item-row` chứa 2 cột con —
    `<label>` nằm trong cột đầu (`.ant-form-item-label`), giá trị nằm trong CỘT KẾ BÊN
    (`.ant-form-item-control`, sibling của cột label chứ KHÔNG PHẢI sibling của chính thẻ
    <label>) — nên phải đi lên `label` cha (`../`) rồi mới lấy `following-sibling::*[1]`.
    Dùng exact=True vì trang có nhiều label gần giống nhau (vd. "Trạng thái" vs "Trạng thái tài
    khoản" vs "Trạng thái định danh") — match lỏng sẽ đọc nhầm field."""
    value_el = page.get_by_text(label, exact=True).locator("xpath=../following-sibling::*[1]")
    if await value_el.count():
        return (await value_el.inner_text()).strip()
    return None


async def approve_ticket(ticket_id, user_id=None, expected_request_type=DEFAULT_REQUEST_TYPE,
                          expected_final_status="Hoàn thành"):
    """Verify thật 2026-07-29 (ticket 8691785320805083, Tạo mới → Chờ xử lý → Hoàn thành đầy đủ)
    — CHỈ cho luồng "Xác minh chính chủ" (`expected_request_type`/`expected_final_status` mặc
    định); verify riêng phần verify-info + comment 2026-07-30. 6 loại request type khác dùng
    CHUNG hàm này qua 2 tham số trên nhưng CHƯA verify thật — vd. "Thanh lý số dư ví" theo docs
    không đi thẳng lên "Hoàn thành" mà qua "Chờ Thanh lý số dư" hoặc bàn giao sang ticket Thu
    hồi, cần chỉnh `expected_final_status` đúng sau khi chạy thật (xem OUTAPP_TC_CONFIG trong
    app.py).

    Trên tab CS Tool: search theo user_id (như submit_documents — ô search KHÔNG nhận ticket_id),
    bấm nút "Xử lý" trong đúng dòng ticket → mở TAB MỚI trang chi tiết
    (/out_app_ticket/{ticket_id}).

    Trước khi bấm "Chấp thuận", tự verify lại thông tin ticket ngay trên trang chi tiết đó —
    "Trạng thái" phải đang là "Chờ xử lý" (chưa xử lý thì không được duyệt) và "Loại yêu cầu"
    đúng `expected_request_type` và mục "Chứng từ" không phải "No data" (tức đã có tài liệu nộp
    lên, không duyệt 1 ticket chưa có chứng từ gì) — nếu sai bất kỳ điều nào thì dừng lại, KHÔNG
    bấm duyệt, ném lỗi rõ ràng cho operator biết vì sao.

    Verify info xong mới điền textarea #basic_comment = "Oke" và bấm nút submit "Bình luận"
    (KHÔNG PHẢI nút toggle accordion "Bình luận" — trang có 2 nút cùng tên, phải phân biệt qua
    `button[type="submit"]`), bắt qua response thật POST .../api/ticket/comment (return_code==1)
    để chắc chắn comment đã lưu trước khi cho duyệt tiếp.

    Sau đó mới bấm "Chấp thuận" (KHÔNG PHẢI "Chấp nhận" như suy đoán ban đầu) → hiện dialog xác
    nhận "Bạn chắc chắn muốn xác minh chính chủ..." → bấm "Đồng ý" (KHÔNG PHẢI "Xác nhận"). Đọc
    lại field "Trạng thái" trên chính trang chi tiết đó để lấy status cuối — đáng tin hơn hẳn so
    với đoán qua text lân cận trong bảng danh sách."""
    await _session.ensure_ready()
    page = _session.page
    try:
        await _ensure_logged_in(page)
        await page.bring_to_front()

        if user_id:
            await page.get_by_placeholder("User ID/Số điện thoại").fill(str(user_id))
        status_dd = page.locator('[id="basic_status"]')
        if await status_dd.count():
            await status_dd.click(force=True)
            status_all = page.get_by_text("Tất cả", exact=False).last
            await status_all.wait_for(state="visible", timeout=5000)
            await status_all.click()
        await page.get_by_role("button", name="Tìm kiếm").click()
        await page.wait_for_load_state("networkidle", timeout=10000)

        row = page.locator("tr", has_text=str(ticket_id)).first
        await row.wait_for(state="visible", timeout=8000)

        async with page.context.expect_page() as new_page_info:
            await row.get_by_role("button", name="Xử lý").click()
        detail_page = await new_page_info.value
        await detail_page.wait_for_load_state("networkidle", timeout=10000)
        await detail_page.wait_for_timeout(1000)

        # --- Verify thông tin ticket trước khi cho duyệt ---
        request_type = await _read_labeled_value(detail_page, "Loại yêu cầu")
        current_status = await _read_labeled_value(detail_page, "Trạng thái")
        # Chỉ đếm "Preview" xuất hiện SAU heading "Chứng từ" — không dùng "No data" để check vì
        # bảng "Ngân hàng | Số thẻ/TK" phía trên luôn hiện "No data" ngay cả khi ticket hợp lệ,
        # dùng chung sẽ báo sai (false negative) cho mọi ticket.
        has_documents = await detail_page.get_by_text("Chứng từ", exact=True).first.locator(
            "xpath=following::*[contains(text(),'Preview')]"
        ).count() > 0
        verify_errors = []
        if request_type != expected_request_type:
            verify_errors.append(f"Loại yêu cầu không đúng (kỳ vọng {expected_request_type!r}, thực tế: {request_type!r})")
        if current_status != "Chờ xử lý":
            verify_errors.append(f"Trạng thái không phải 'Chờ xử lý' (thực tế: {current_status!r}) — ticket chưa sẵn sàng để duyệt")
        if not has_documents:
            verify_errors.append("Không tìm thấy chứng từ đã nộp trên trang chi tiết")
        if verify_errors:
            raise BrowserOutAppError(
                "Verify thông tin ticket trước khi duyệt thất bại: " + "; ".join(verify_errors)
            )

        # --- Bình luận "Oke" trước khi duyệt ---
        await detail_page.locator('[id="basic_comment"]').fill("Oke")
        async with detail_page.expect_response(
            lambda r: "api/ticket/comment" in r.url, timeout=10000
        ) as comment_resp_info:
            await detail_page.locator('button[type="submit"]', has_text="Bình luận").click()
        comment_resp = await comment_resp_info.value
        comment_body = await comment_resp.json()
        if comment_body.get("return_code") != 1:
            raise BrowserOutAppError(f"Bình luận 'Oke' thất bại: {comment_body}")

        approve_btn = detail_page.get_by_role("button", name="Chấp thuận")
        await approve_btn.scroll_into_view_if_needed()
        await approve_btn.click()

        confirm_btn = detail_page.get_by_role("button", name="Đồng ý")
        await confirm_btn.wait_for(state="visible", timeout=5000)
        await confirm_btn.click()
        await detail_page.wait_for_timeout(2000)

        status = await _read_labeled_value(detail_page, "Trạng thái") or "?"
        passed = status == expected_final_status
        if not passed:
            # Trạng thái cuối không khớp kỳ vọng — chụp lại trang chi tiết để debug (khác case
            # lỗi ném exception ở dưới, đây vẫn chạy hết luồng không lỗi nhưng kết quả sai kỳ vọng).
            debug_dir = Path(__file__).resolve().parent
            try:
                await detail_page.screenshot(path=str(debug_dir / "_debug_outapp.png"), full_page=True)
                (debug_dir / "_debug_outapp.html").write_text(await detail_page.content(), encoding="utf-8")
            except Exception:
                pass
        await _session.save_state()
        return {
            "status": status,
            "passed": passed,
            "detail": f"Trạng thái sau khi duyệt: {status}",
            "verified_before_approve": {"request_type": request_type, "status_before": current_status, "has_documents": has_documents},
            "comment_posted": True,
        }
    except BrowserOutAppError:
        raise
    except Exception as e:
        raise BrowserOutAppError(f"Lỗi khi duyệt ticket qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()
