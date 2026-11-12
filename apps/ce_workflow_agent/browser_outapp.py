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
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

import browser_shared_session as shared_session
import browser_trace

CS_ROOT_URL = os.getenv("CS_URL", "https://qc-support.zalopay.vn/ce/master/v4")
OUTAPP_TICKET_CS_URL = CS_ROOT_URL.rstrip("/") + "/apps/out_app_ticket"
LOGIN_WAIT_TIMEOUT_MS = 5 * 60 * 1000  # 5 phút — thời gian chờ user tự đăng nhập tay lần đầu
# Bọc mỗi action chính (create/submit/approve) trong asyncio.wait_for() — thiếu bước này module
# này từng bị TREO VÔ THỜI HẠN khi cửa sổ Chromium mất OS focus giữa chừng (verify thật
# 2026-08-13, phát hiện lúc debug TC-07: submit_documents() chạy quá 2 phút không log, không
# lỗi, không kết quả — mọi module khác trong repo đều đã có guard này (browser_freeze.py,
# browser_userquery.py, ...), riêng module đầu tiên viết này thì thiếu). Cùng ngưỡng thời gian
# với các module còn lại.
ACTION_TIMEOUT_S = 360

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
).expanduser()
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
    """Giữ 1 TAB riêng ("outapp") trong browser Chromium DÙNG CHUNG (browser_shared_session.py)
    — module này KHÔNG tự launch Chromium riêng nữa. Trước đây mỗi module launch browser riêng,
    khiến 1 lần chạy TC-04 (Mở khóa tài khoản) mở tới 2 cửa sổ Chromium cùng lúc: 1 cửa của
    browser_userquery.py (khoá tài khoản trước) và 1 cửa của module này (tạo ticket Out-App) —
    theo yêu cầu người vận hành, gộp về dùng chung đúng 1 cửa sổ."""

    def __init__(self):
        self.page = None
        self.submit_page = None  # tab riêng cho trang /submit/... do create_ticket() mở

    async def ensure_ready(self):
        self.page = await shared_session.shared_browser.get_page("outapp")

    @property
    def context(self):
        return shared_session.shared_browser.context

    async def save_state(self):
        await shared_session.shared_browser.save_state()

    def schedule_idle_close(self):
        shared_session.shared_browser.schedule_idle_close()


_session = _Session()


async def _navigate_to_outapp_ticket(page):
    """Click qua UI thật từ trang gốc CS Tool tới Out-App Ticket — feature này KHÔNG có mục
    riêng trong sidebar, chỉ tìm được qua search chung (icon 🔍 ở header). Verify sống
    2026-08-22: nút search không có aria-label/tên accessible nào để chọn theo — nó là nút
    icon-only THỨ 2 trong header (nút đầu là icon help/chat), chọn theo index đã verify ổn
    định. Kết quả search hiện đúng text "Outapp - Quản lý chứng từ" — exact=True để tránh khớp
    nhầm kết quả khác. Ô nhập tìm kiếm scope vào `.ant-modal` (không phải input:visible toàn
    trang) — tránh trúng nhầm 1 input visible khác nếu trang gốc render sẵn."""
    await page.locator("header button.ant-btn-icon-only").nth(1).click(timeout=5000)
    await page.wait_for_timeout(500)
    await page.locator(".ant-modal input:visible").first.fill("chứng từ")
    await page.wait_for_timeout(800)
    await page.get_by_text("Outapp - Quản lý chứng từ", exact=True).first.click(timeout=5000)


async def _ensure_logged_in(page, navigate=None, ready=None):
    """Điều hướng tới CS Tool qua menu/search thật (xem _navigate_to_outapp_ticket()); nếu chưa
    đăng nhập (session hết hạn — xảy ra ~hàng ngày), tự lái qua bấm "Login" + chọn account
    trong picker (hoặc điền email nếu picker không hiện) — verify thật 2026-07-29 các bước này
    tự động được, KHÔNG cần chính chủ. Chỉ còn lại đúng phần thật sự cần user tự thao tác:
    Face/fingerprint/PIN/security key (và "Stay signed in?" nếu hiện).

    QUAN TRỌNG (phát hiện 2026-08-11, giống browser_userquery.py/browser_tpe.py): sau khi user
    thao tác xong bước sinh trắc học, CS Tool CÓ THỂ redirect về URL GỐC thay vì quay lại đúng
    trang đích — poll + tự `goto()` lại trang gốc rồi click/search lại thay vì chỉ chờ 1 lần để
    chịu được cả 2 trường hợp.

    GAP ĐÃ BIẾT (2026-08-22): nhánh retry chưa verify sống được, xem
    browser_userquery.py._ensure_logged_in() cho chi tiết."""
    # Mặc định vào Quản lý chứng từ và chờ nút "Tạo Link"; module khác truyền `navigate` (đi tới trang của mình)
    # và `ready` (chờ dấu hiệu trang đã tải xong, nhận page + timeout_ms).
    navigate = navigate or _navigate_to_outapp_ticket

    async def default_ready(pg, timeout_ms):
        await pg.get_by_role("button", name="Tạo Link").wait_for(timeout=timeout_ms)

    ready = ready or default_ready
    await page.goto(CS_ROOT_URL, wait_until="domcontentloaded")
    try:
        await navigate(page)
        await ready(page, 5000)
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

    deadline_polls = LOGIN_WAIT_TIMEOUT_MS // 20000
    for _ in range(deadline_polls):
        try:
            await navigate(page)
            await ready(page, 20000)
            await _session.save_state()
            return
        except Exception:
            try:
                if shared_session.on_cs_host(page, CS_ROOT_URL):
                    await page.goto(CS_ROOT_URL, wait_until="domcontentloaded", timeout=10000)
            except Exception:
                pass

    raise BrowserOutAppError(
        "Không thấy màn hình Out-App Ticket sau khi chờ đăng nhập — "
        "kiểm tra lại URL CS Tool / thao tác đăng nhập trong cửa sổ vừa mở."
    )


def _field_id(field):
    return f"{MODAL_FORM_NAME}_{field}"


async def _dismiss_stray_modal(page):
    """`_session.page` dùng chung giữa nhiều lần gọi create_ticket() — nếu lần gọi trước lỡ fail
    giữa chừng (vd _select_antd_option flake, xem bên dưới), modal "Tạo yêu cầu cung cấp chứng
    từ" có thể vẫn còn mở. Lần gọi sau bấm "Tạo Link" sẽ không mở được modal MỚI (bị modal cũ
    che/chặn), khiến các bước sau đó target nhầm field của modal cũ — dọn trước khi bắt đầu,
    không lỗi nếu không có modal nào đang mở (cùng pattern đã dùng ở browser_userquery.py)."""
    try:
        modal = page.locator(".ant-modal-content:visible").first
        if await modal.count():
            close_btn = modal.locator(".ant-modal-close")
            if await close_btn.count():
                await close_btn.first.click(force=True)
            else:
                await page.keyboard.press("Escape")
            await page.wait_for_timeout(300)
    except Exception:
        pass


async def _select_antd_option(page, field, option_text):
    """Mở 1 antd Select trong modal (theo id field) rồi chọn option theo text hiển thị.
    Option render qua portal ở CUỐI DOM nên phải lấy match `.last`, không phải `.first`
    (match đầu thường trùng với text ở bảng/nội dung phía sau modal, bị overlay che).

    Verify + retry (thêm 2026-08-13, bug thật gặp với request_type "Trust Thẻ" ở TC-07): dropdown
    antd đôi khi đóng lại/không kịp mở TRƯỚC khi click option (race giữa animation đóng dropdown
    của field trước và mở dropdown field này) — verify lại sau khi click, retry tối đa 3 lần nếu
    chưa chọn được. QUAN TRỌNG: `[id="..."]` là input tìm kiếm BÊN TRONG antd Select (luôn rỗng,
    không phải chỗ hiển thị giá trị đã chọn) — đọc giá trị thật qua
    `.ant-select-selection-item` của khối `.ant-select` cha (dò DOM thật xác nhận, xem
    `~/.claude/skills/automating-antd-apps/`), không đọc `inner_text()` của chính input đó."""
    selector = page.locator(f'[id="{_field_id(field)}"]')
    ant_select = selector.locator("xpath=ancestor::div[contains(@class,'ant-select')][1]")
    last_error = None
    for _attempt in range(3):
        try:
            await selector.click(force=True)
            option = page.locator(
                ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content",
                has_text=option_text,
            ).last
            await option.wait_for(state="visible", timeout=10000)
            await page.wait_for_timeout(300)  # để dropdown hết animation trước khi click
            await option.click(force=True, timeout=5000)
        except Exception as e:
            last_error = e
            await page.wait_for_timeout(500)
            continue
        selection_item = ant_select.locator(".ant-select-selection-item")
        selected_text = (await selection_item.inner_text()).strip() if await selection_item.count() else ""
        if option_text in selected_text:
            return
        last_error = BrowserOutAppError(
            f"sau khi click, select box hiện {selected_text!r} thay vì {option_text!r}"
        )
        await page.wait_for_timeout(500)
    raise BrowserOutAppError(
        f"Không chọn được '{option_text}' cho field '{field}' sau 3 lần thử: {last_error}"
    )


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

    async def _do_create():
        checkpoints = {}
        await _ensure_logged_in(page)
        await _dismiss_stray_modal(page)
        checkpoints["login"] = "Đăng nhập CS Tool thành công (không lỗi tới bước mở modal)"

        await page.get_by_role("button", name="Tạo Link").click()
        checkpoints["navigate"] = "Modal 'Tạo yêu cầu cung cấp chứng từ' mở đúng"
        await page.locator(f'[id="{_field_id("user_id")}"]').fill(user_id)
        await _select_antd_option(page, "request_type", request_type)
        await _select_antd_option(page, "request_source", request_source)
        await page.locator(f'[id="{_field_id("zns_phone_number")}"]').fill(zns_phone)
        checkpoints["fill"] = (
            f"Điền đủ 4 field: UserId={user_id}, Loại yêu cầu={request_type}, "
            f"Nguồn yêu cầu={request_source}, SĐT nhận ZNS={zns_phone} — không lỗi validate"
        )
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
        checkpoints["submit_api"] = f"Gọi API thành công, ticket {ticket_id} sinh ra đúng status '{status}'"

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
            checkpoints["open_hash_link"] = f"Mở hash link {hash_link} thành công ở tab mới"
        except Exception:
            # không chặn kết quả chính — user vẫn có thể tự bấm hash_link nếu tab lỗi
            checkpoints["open_hash_link"] = (
                f"Không tự mở được tab hash link {hash_link} (lỗi không chặn kết quả chính) — "
                "người vận hành cần tự bấm link"
            )

        return {
            "ticket_id": ticket_id, "hash_link": hash_link, "detail_url": detail_url, "status": status,
            "checkpoints": checkpoints,
        }

    try:
        async with browser_trace.traced_action(
            _session.context, name="outapp-create_ticket",
            debug_path=Path(__file__).resolve().parent / "_debug_outapp_create_trace.zip",
        ):
            return await asyncio.wait_for(_do_create(), timeout=ACTION_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_outapp.png"), full_page=True)
            (debug_dir / "_debug_outapp.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserOutAppError(
            f"Timeout sau {ACTION_TIMEOUT_S}s khi tạo ticket — cửa sổ Chromium có thể đang bị "
            "che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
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


# Ô "Thiết bị từng giao dịch hoặc đăng nhập" hiện hay không tuỳ điều kiện thật của user (số bank
# liên kết, eKYC...) chứ không cố định theo TC — verify 2026-10-06: TC-01 fail vì user test giờ có
# >3 bank, form hiện ô này (bắt buộc) mà TC-01 không truyền extra_fields → 'Tiếp tục' bị chặn, không
# gửi upload nào. Luôn điền giá trị mặc định nếu ô xuất hiện; extra_fields của TC vẫn được ưu tiên.
DEVICE_FIELD_PLACEHOLDER = "Nhập thông tin thiết bị (VD: Iphone 17, ...)"
DEFAULT_DEVICE_TEXT = "iPhone 15 Pro Max (test)"


def _user_search_box(page):
    """Ô tìm "User ID / SĐT" ở danh sách Quản lý chứng từ — placeholder đổi 2026-10-06 từ
    "User ID/Số điện thoại" sang "User ID hoặc số điện thoại"; nhận cả 2 để không gãy khi đổi lại."""
    return page.get_by_placeholder("User ID hoặc số điện thoại").or_(
        page.get_by_placeholder("User ID/Số điện thoại")).first


async def _fill_extra_text_fields(page, extra_fields):
    """Điền các input text KHÔNG PHẢI file mà 1 số request type yêu cầu ngay trên cùng màn hình
    upload ảnh — vd. "Số điện thoại cần đăng ký Zalopay" của Tái sử dụng SĐT (verify thật
    2026-07-30: thiếu field này khiến 'Tiếp tục' bị chặn bởi validate client-side, KHÔNG gửi
    request nào nên _click_continue_and_verify báo thiếu response, dễ hiểu lầm là lỗi API).
    `extra_fields` là dict {placeholder text: value}; bỏ qua an toàn nếu không tìm thấy field
    đó trên trang, vì hầu hết request type khác không có field phụ nào."""
    fields = {DEVICE_FIELD_PLACEHOLDER: DEFAULT_DEVICE_TEXT, **(extra_fields or {})}
    for placeholder, value in fields.items():
        try:
            field = page.get_by_placeholder(placeholder)
            if await field.count():
                await field.fill(value)
        except Exception:
            pass


async def _select_bank_binding_evidence_choice(page, choice="Có"):
    """Bước MỚI ở "Xác minh nguồn gốc số dư Ví" (PCPOP-119250, verify thật 2026-08-18): trước khi
    vào "Cung cấp đầy đủ hình ảnh", form hỏi thêm 1 câu Có/Không "Bạn có thể cung cấp tất cả hình
    ảnh thẻ ngân hàng/số tài khoản đang liên kết với tài khoản không" — đây là bước THAY THẾ cho
    3-option chọn nguồn cũ (Lịch sử giao dịch ngân hàng/Nhận tiền từ người khác/Nhận tiền từ
    khuyến mãi, xem `bank_source_label` bên dưới), ít nhất với "Xác minh chính chủ". Chọn "Có" đi
    vào đúng luồng đếm số ảnh theo rule mới (user <=3 bank liên kết -> tối thiểu 1 khung upload
    ảnh bank, >3 bank -> tối thiểu 3 khung — verify thật với OUTAPP_TICKET_TEST_USER_ID có 6 bank
    liên kết, ra đúng 3 khung).

    Radio là custom component KHÔNG PHẢI antd (khác mọi chỗ khác trong CS Tool) — dò DOM thật cho
    thấy mỗi lựa chọn là 1 `<label value="YES"|"NO">` bọc quanh `input[type=radio]` + text, click
    thẳng lên input/svg bên trong không đổi state được (không rõ vì sao, có thể do onClick gắn ở
    ngoài) nên phải click lên chính thẻ `<label>` ngoài cùng. Bỏ qua an toàn nếu không tìm thấy
    (giống cách xử lý `bank_source_label` cũ) — không phải request type nào cũng có bước này.

    QUAN TRỌNG #1 (verify thật 2026-08-18): tab submit mới mở chỉ chờ `domcontentloaded`
    (create_ticket()), radio custom component này còn cần thời gian hydrate SAU đó — dùng
    `count()` ngay lập tức từng đọc ra 0 (bỏ qua nhầm cả bước này), phải `wait_for(state=
    "visible", ...)` với timeout đủ dài thay vì đọc count() tức thời.

    QUAN TRỌNG #2 (verify thật 2026-08-18): chọn radio KHÔNG tự lộ luôn khung upload ảnh trên
    CÙNG màn hình — vẫn phải bấm "Tiếp tục" 1 LẦN NỮA để rời màn câu hỏi Có/Không này, RỒI màn
    "Cung cấp đầy đủ các hình ảnh" (khung upload + field Thiết bị) mới xuất hiện. Cái bấm "Tiếp
    tục" NÀY khác với các lần "Tiếp tục" bên trong `_run_document_stages()`/`_click_continue_and_
    verify()` — nó chỉ chuyển màn (không gọi API upload-file nào) nên KHÔNG verify qua network
    response, chỉ chờ DOM đổi (mất label câu hỏi Có/Không). Thiếu bước bấm này khiến
    `_run_document_stages()` đọc `slots_found=0` ngay ở stage đầu (màn câu hỏi Có/Không không có
    input[type=file] nào) và dừng vòng lặp ngay lập tức, coi như "hết giai đoạn" trong khi thực
    ra còn nguyên màn ảnh CHƯA hiện ra — bug này khiến `stages: []` giả, cần bấm thêm bước này
    mới lộ đúng khung upload thật."""
    value = "YES" if choice == "Có" else "NO"
    try:
        label = page.locator(f'label[value="{value}"]')
        await label.wait_for(state="visible", timeout=8000)
        await label.click(force=True)
        await page.wait_for_timeout(500)
        await page.get_by_text("Tiếp tục", exact=False).click()
        await page.get_by_text(
            "Bạn có thể cung cấp tất cả hình ảnh thẻ ngân hàng", exact=False
        ).wait_for(state="hidden", timeout=8000)
        # Màn kế (Cung cấp đầy đủ hình ảnh) còn cần thêm chút thời gian hydrate SAU KHI câu hỏi
        # Có/Không đã ẩn — chờ input[type=file] ĐẦU TIÊN xuất hiện rồi CHỜ THÊM (các ô còn lại
        # mount rải rác, không cùng lúc — verify thật 2026-08-18: đợi mỗi ô đầu tiên xong gọi
        # _upload_stage() ngay sau vẫn có lần chỉ đọc được 1/3 ô) thay vì trả về ngay.
        try:
            await page.locator('input[type="file"]').first.wait_for(state="attached", timeout=5000)
            await page.wait_for_timeout(1500)
        except Exception:
            pass
    except Exception:
        pass


BANK_CARD_SECTION_LABEL = "Hình ảnh thẻ/tài khoản ngân hàng đang liên kết"


def _section_file_inputs(page, label):
    """Định vị các `input[type=file]` chỉ BÊN TRONG 1 section cụ thể (theo heading text), thay
    vì `input[type=file]` toàn trang — cần thiết cho Trust Thẻ vì trang có NHIỀU section cùng
    lúc (CCCD, chân dung, thẻ ngân hàng) và chỉ set đúng field theo vị trí tuyệt đối
    (`.nth(i)` toàn trang) sẽ set NHẦM section nếu thứ tự set không đúng ý (verify thật
    2026-08-14, xem docstring `_run_trust_card_document_flow`)."""
    heading = page.get_by_text(label, exact=True).last
    return heading.locator('xpath=ancestor::div[.//input[@type="file"]][1]').locator('input[type="file"]')


async def _run_trust_card_document_flow(page):
    """Luồng upload chứng từ RIÊNG cho Trust Thẻ — KHÁC hẳn mọi request type khác, phát hiện
    thật 2026-08-14 sau khi TC-07 báo "0/N response" dù đã set đủ file vào mọi ô:

    Trust Thẻ có 3 section cùng hiển thị 1 lúc (CCCD 2 mặt, chân dung, VÀ THÊM "Hình ảnh thẻ/
    tài khoản ngân hàng đang liên kết" — section này KHÔNG có ở loại yêu cầu khác), nhưng bấm
    "Tiếp tục" xử lý theo ĐÚNG 2 BƯỚC tuần tự, không phải 1 lần cho cả 5 ô như các loại khác:

    1. Set 2 ảnh vào ĐÚNG section "thẻ ngân hàng" (không đụng CCCD/chân dung) → bấm "Tiếp tục"
       → gọi API `extract-bank-card` (OCR đọc số thẻ) cho từng ảnh — ảnh vẫn giữ nguyên, trang
       KHÔNG chuyển bước, "Tiếp tục" vẫn còn.
    2. Set tiếp CCCD (2) + chân dung (1) → bấm "Tiếp tục" LẦN 2 → gọi API `check-bank-binding`
       (kiểm tra thẻ vừa OCR có khớp với 1 tài khoản ngân hàng ĐÃ LIÊN KẾT thật của user hay
       không, trả về `{"number_of_binding_bank": N}`).

    QUAN TRỌNG: nếu set cả 5 ô CÙNG LÚC rồi bấm "Tiếp tục" 1 lần (như code chung
    `_run_document_stages` làm cho mọi loại khác), toàn bộ 3 ảnh CCCD/chân dung bị RESET về
    trống kèm lỗi ẩn "Vui lòng nhập đầy đủ hình ảnh" — không phải bug automation, mà do trang
    xử lý bank-card TRƯỚC, và nếu gọi "Tiếp tục" khi cả 5 ô đã điền, nó vẫn coi là bước 1
    (chỉ xử lý phần thẻ) nhưng lại xoá luôn phần CCCD do model 2-bước không khớp cách gọi 1 lần.

    Nếu `number_of_binding_bank == 0` (user test không có thẻ/tài khoản ngân hàng nào liên kết
    — ĐÃ XÁC NHẬN THẬT với OUTAPP_TICKET_TEST_USER_ID hiện tại), Trust Thẻ KHÔNG THỂ pass được
    dù ảnh gì đi nữa — đây là giới hạn DATA của account test, không phải lỗi automation. Trả về
    ngay ở bước này với "ok": False và detail giải thích rõ, không đoán tiếp bước sau (chưa có
    account test nào để verify chuyện gì xảy ra khi > 0)."""
    stages = []

    bankcard_inputs = _section_file_inputs(page, BANK_CARD_SECTION_LABEL)
    bankcard_count = await bankcard_inputs.count()
    for _ in range(bankcard_count):
        await bankcard_inputs.nth(0).set_input_files(str(BANK_TEST_IMAGE_PATH))
        await page.wait_for_timeout(400)

    extract_responses = []

    def on_extract(resp):
        if "extract-bank-card" in resp.url:
            extract_responses.append(resp)

    page.on("response", on_extract)
    try:
        await page.get_by_text("Tiếp tục", exact=False).click()
        for _ in range(30):
            if len(extract_responses) >= bankcard_count:
                break
            await page.wait_for_timeout(1000)
    finally:
        page.remove_listener("response", on_extract)

    extract_uploads = []
    for i, resp in enumerate(extract_responses):
        try:
            body = await resp.json()
            pan_read = bool((body.get("data") or {}).get("pan"))
            ok = resp.ok and body.get("status_code") == 200
            detail = body if ok else f"HTTP {resp.status}: {body}"
            if ok and not pan_read:
                detail = f"{body} — CẢNH BÁO: không đọc được số thẻ (pan=null) từ ảnh test"
            extract_uploads.append({"label": f"ảnh thẻ {i + 1}", "ok": ok, "detail": detail})
        except Exception as e:
            extract_uploads.append({"label": f"ảnh thẻ {i + 1}", "ok": False, "detail": f"Không đọc được response: {e}"})
    stages.append({
        "stage": "Thẻ ngân hàng (OCR extract-bank-card)",
        "slots_found": bankcard_count, "slots_set": bankcard_count, "uploads": extract_uploads,
    })

    remaining_labels = [(CCCD_SECTION_LABEL, 2), (SELFIE_SECTION_LABEL, 1)]
    identity_slots_set = 0
    for label, expected in remaining_labels:
        inputs = _section_file_inputs(page, label)
        count = await inputs.count()
        for _ in range(count):
            await inputs.nth(0).set_input_files(str(BANK_TEST_IMAGE_PATH))
            await page.wait_for_timeout(400)
            identity_slots_set += 1

    # Verify thật 2026-08-14: bấm "Tiếp tục" lần 2 KHÔNG luôn đi cùng 1 nhánh — có lần gọi
    # `check-bank-binding` (trả number_of_binding_bank=0, form reset về trống, chặn hẳn), có lần
    # KHÔNG gọi check-bank-binding gì cả mà đi thẳng N `upload-file` + 1 `submit-document` (pass
    # thật, hiện màn "Bổ sung thông tin thành công"). Khả năng do OCR đọc ảnh test (không phải
    # ảnh thẻ thật) cho kết quả không nhất quán giữa các lần — không phải bug automation, nhưng
    # code phải nhận diện ĐÚNG CẢ 2 nhánh thay vì chỉ đợi 1 loại response cố định.
    binding_responses, upload_responses, submit_responses = [], [], []

    def on_resp(resp):
        if "check-bank-binding" in resp.url:
            binding_responses.append(resp)
        elif "upload-file" in resp.url:
            upload_responses.append(resp)
        elif "submit-document" in resp.url:
            submit_responses.append(resp)

    page.on("response", on_resp)
    try:
        await page.get_by_text("Tiếp tục", exact=False).click()
        for _ in range(20):
            if binding_responses or submit_responses:
                break
            await page.wait_for_timeout(1000)
    finally:
        page.remove_listener("response", on_resp)

    identity_uploads = []
    if submit_responses or upload_responses:
        for i, resp in enumerate(upload_responses):
            try:
                body = await resp.json()
                ok = resp.ok and body.get("return_code") == 1
                identity_uploads.append({"label": f"ảnh {i + 1}", "ok": ok, "detail": body if ok else f"HTTP {resp.status}: {body}"})
            except Exception as e:
                identity_uploads.append({"label": f"ảnh {i + 1}", "ok": False, "detail": f"Không đọc được response: {e}"})
        if not identity_uploads:
            identity_uploads.append({
                "label": "giấy tờ tuỳ thân + chân dung", "ok": bool(submit_responses),
                "detail": "submit-document gọi thành công, không thấy upload-file riêng từng ảnh.",
            })
    elif binding_responses:
        try:
            body = await binding_responses[0].json()
            bound_count = (body.get("data") or {}).get("number_of_binding_bank", 0)
            if bound_count and bound_count > 0:
                identity_uploads.append({
                    "label": "giấy tờ tuỳ thân + chân dung", "ok": True,
                    "detail": f"check-bank-binding: number_of_binding_bank={bound_count}",
                })
            else:
                identity_uploads.append({
                    "label": "giấy tờ tuỳ thân + chân dung", "ok": False,
                    "detail": (
                        "check-bank-binding trả number_of_binding_bank=0 — user test KHÔNG có "
                        "thẻ/tài khoản ngân hàng nào liên kết, nên Trust Thẻ không thể pass được "
                        "dù ảnh gì đi nữa (giới hạn DATA của account test, không phải lỗi "
                        "automation). Cần account test có ít nhất 1 bank card liên kết để verify "
                        "tiếp bước sau. LƯU Ý: nhánh này không luôn xảy ra — verify thật cho thấy "
                        "có lần request KHÁC pass thẳng qua upload-file, có thể do OCR đọc ảnh "
                        "test không nhất quán."
                    ),
                })
        except Exception as e:
            identity_uploads.append({"label": "giấy tờ tuỳ thân + chân dung", "ok": False,
                                      "detail": f"Không đọc được response check-bank-binding: {e}"})
    else:
        identity_uploads.append({
            "label": "giấy tờ tuỳ thân + chân dung", "ok": False,
            "detail": "Không thấy network call upload-file/submit-document/check-bank-binding nào "
                      "trong 20s sau khi bấm 'Tiếp tục' lần 2.",
        })
    stages.append({
        "stage": "Giấy tờ tuỳ thân",
        "slots_found": identity_slots_set, "slots_set": identity_slots_set, "uploads": identity_uploads,
    })
    return stages


CCCD_SECTION_LABEL = "Hình chụp 2 mặt giấy tờ tuỳ thân(CCCD/VNEID)"
SELFIE_SECTION_LABEL = "Hình chân dung rõ mặt (cầm giấy tờ tuỳ thân)"


async def _observe_stage_ui(page):
    """Chụp lại những gì màn upload ĐANG HIỂN THỊ (trước khi điền/bấm gì) để TC đối chiếu với kỳ
    vọng theo điều kiện user: có section ảnh bank không, có 2 mặt giấy tờ + chân dung không, có ô
    "Thiết bị từng giao dịch hoặc đăng nhập" không."""
    async def present(locator):
        try:
            return await locator.count() > 0
        except Exception:
            return False
    return {
        "bank_section": await present(page.get_by_text(BANK_CARD_SECTION_LABEL, exact=True)),
        "id_section": await present(page.get_by_text(CCCD_SECTION_LABEL, exact=True)),
        "selfie_section": await present(page.get_by_text(SELFIE_SECTION_LABEL, exact=True)),
        "device_field": await present(page.get_by_placeholder(DEVICE_FIELD_PLACEHOLDER)),
    }


async def _run_document_stages(page, extra_fields=None):
    """Lặp qua TẤT CẢ giai đoạn upload mà form thực tế hiển thị cho ticket này, thay vì giả
    định cố định 2 giai đoạn (2 ảnh số dư rồi 3 ảnh CCCD/chân dung) như trước — số giai đoạn và
    số ô upload mỗi giai đoạn THAY ĐỔI theo điều kiện thật của từng user (balance, ngân hàng
    liên kết, ...), CS Tool mới là nguồn sự thật cho việc user này cần nộp gì, không tự đoán
    theo business rule. Mỗi vòng: set CÙNG 1 ảnh test (BANK_TEST_IMAGE_PATH) vào mọi ô
    `input[type=file]` đang hiển thị, điền field text phụ nếu có (`extra_fields`), bấm 'Tiếp
    tục', verify qua network response thật, rồi lặp lại — dừng ngay khi 1 vòng không còn thấy ô
    upload nào (form đã hết giai đoạn thật).

    NGOẠI LỆ: nếu trang có section "Hình ảnh thẻ/tài khoản ngân hàng đang liên kết" ĐỒNG THỜI với
    CCCD_SECTION_LABEL/SELFIE_SECTION_LABEL trên CÙNG 1 màn hình (chỉ Trust Thẻ mới có, verify
    thật 2026-08-14), rẽ qua `_run_trust_card_document_flow()` — luồng 2 bước riêng biệt, KHÔNG
    dùng được cách "set hết rồi bấm Tiếp tục 1 lần" ở đây (xem docstring hàm đó để biết lý do).

    QUAN TRỌNG (verify thật 2026-08-18, PCPOP-119250): "Xác minh chính chủ" giờ CŨNG có section
    "Hình ảnh thẻ/tài khoản ngân hàng đang liên kết" (cùng tên với Trust Thẻ) NHƯNG hiện RIÊNG 1
    mình nó trên 1 màn hình — CCCD/chân dung nằm ở 1 giai đoạn KHÁC, SAU đó (không co-located như
    Trust Thẻ). Chỉ rẽ qua nhánh Trust Thẻ khi CCCD_SECTION_LABEL cũng có mặt CÙNG LÚC — nếu
    không, coi bank-card section này như 1 giai đoạn BÌNH THƯỜNG của vòng lặp dưới (dùng được
    `extra_fields` để điền field "Thiết bị từng giao dịch hoặc đăng nhập" mới, thứ mà nhánh Trust
    Thẻ không hỗ trợ)."""
    is_trust_card_layout = (
        await page.get_by_text(BANK_CARD_SECTION_LABEL, exact=True).count() > 0
        and await page.get_by_text(CCCD_SECTION_LABEL, exact=True).count() > 0
    )
    if is_trust_card_layout:
        return await _run_trust_card_document_flow(page)

    stages = []
    for stage_index in range(1, MAX_DOCUMENT_STAGES + 1):
        stage = await _upload_stage(page, BANK_TEST_IMAGE_PATH, f"Giai đoạn {stage_index}")
        if stage["slots_found"] == 0:
            break
        stage["ui"] = await _observe_stage_ui(page)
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

    requests_seen = []

    def on_req(req):
        if "upload-file" in req.url:
            requests_seen.append(req)

    page.on("response", on_resp)
    page.on("request", on_req)
    try:
        # Verify sống 2026-10-06: chọn ảnh bank giờ gọi ngay OCR `extract-bank-card` (vài giây/ảnh);
        # bấm 'Tiếp tục' khi OCR chưa xong thì nút không nhận → không gửi upload nào (TC-01 fail
        # "thiếu 3 response" lúc 21:10). Chờ trang hết request đang chạy rồi mới bấm, và bấm lại
        # tối đa 2 lần nếu 15s sau vẫn chưa có request upload-file nào.
        try:
            await page.wait_for_load_state("networkidle", timeout=15000)
        except Exception:
            pass
        await page.get_by_text("Tiếp tục", exact=False).click()
        deadline_checks = 60  # 60 x 1s = tối đa 60s chờ đủ response
        retries_left = 2
        for second in range(1, deadline_checks + 1):
            if len(responses) >= expected_upload_count:
                break
            await page.wait_for_timeout(1000)
            if not requests_seen and second % 15 == 0 and retries_left:
                retries_left -= 1
                try:
                    await page.get_by_text("Tiếp tục", exact=False).click()
                except Exception:
                    pass
    finally:
        page.remove_listener("response", on_resp)
        page.remove_listener("request", on_req)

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


LIQUIDATE_OPTION_VALUES = {"Thanh lý về Bank": "Bank", "Thanh lý về Ví mới": "Wallet", "Từ bỏ số dư": "Give Up"}


async def _complete_liquidation(page, liquidation):
    """Màn cuối của "Thanh lý số dư" (verify sống 2026-10-12): "Chọn 1 nguồn tiền" với 3 lựa chọn
    (label value="Bank"|"Wallet"|"Give Up"). "Thanh lý về ngân hàng" mở thêm: nút "Chọn ngân hàng"
    (danh sách ngân hàng, vd "Bản Việt"), ô "Số tài khoản/Số thẻ", ô "Tên chủ tài khoản/chủ thẻ" (ô
    tick "Tên chủ tài khoản khác thông tin Zalopay" KHÔNG bắt buộc). Bấm "Tiếp tục" → màn "Bổ sung
    thông tin thành công". `liquidation`: dict option/bank/full_name/account_no."""
    value = LIQUIDATE_OPTION_VALUES.get(liquidation["option"])
    if value is None:
        raise BrowserOutAppError(f"Phương án thanh lý không hỗ trợ: {liquidation['option']!r}")
    option = page.locator(f'label[value="{value}"]').first
    await option.wait_for(state="visible", timeout=30000)
    await option.click()
    await page.wait_for_timeout(1000)
    if value == "Bank":
        await page.get_by_text("Chọn ngân hàng", exact=True).nth(1).click()
        bank = page.get_by_text(liquidation["bank"], exact=True).first
        await bank.wait_for(state="visible", timeout=8000)
        await bank.click()
        await page.wait_for_timeout(500)
        await page.get_by_placeholder("Số tài khoản/Số thẻ").fill(liquidation["account_no"])
        await page.get_by_placeholder("Tên chủ tài khoản/chủ thẻ").fill(liquidation["full_name"])
        if liquidation.get("name_differs"):
            # Tên chủ tài khoản ngân hàng KHÁC tên eKYC của user (user test eKYC mặc định "VO VAN A")
            await page.get_by_text("Tên chủ tài khoản ngân hàng khác với thông tin tài khoản Zalopay của tôi",
                                   exact=False).first.click()
        await page.wait_for_timeout(500)
    elif value == "Wallet":
        # Thanh lý về Ví mới: chỉ 1 ô "Số điện thoại" (input number) của ví nhận tiền
        await page.get_by_placeholder("Số điện thoại").fill(liquidation["phone"])
        await page.wait_for_timeout(500)
    await page.get_by_text("Tiếp tục", exact=False).first.click()
    success = page.get_by_text(UPDATE_SUCCESS_TEXT, exact=False)
    try:
        await success.first.wait_for(state="visible", timeout=20000)
        ok = True
    except Exception:
        ok = False
    return {**{k: liquidation.get(k) for k in ("option", "bank", "full_name", "account_no", "name_differs", "phone")},
            "success_screen": ok}


async def submit_documents(ticket_id, user_id=None, bank_source_label="Lịch sử giao dịch ngân hàng",
                            extra_fields=None, bank_binding_evidence_choice="Có", liquidation=None):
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

    `bank_binding_evidence_choice` ("Có"/"Không", mặc định "Có"): PCPOP-119250, verify thật
    2026-08-18 — riêng "Xác minh chính chủ" giờ hỏi thêm câu Có/Không "cung cấp được hết ảnh thẻ
    ngân hàng đang liên kết không" TRƯỚC bank_source_label (xem
    `_select_bank_binding_evidence_choice()`); màn hình cũ (3 option Lịch sử giao dịch ngân
    hàng/...) không còn xuất hiện ở request type này nữa nên bước click `bank_source_label` bên
    dưới giờ sẽ tự bỏ qua (không tìm thấy) cho riêng loại này — vẫn giữ lại để không phá các loại
    khác chưa xác nhận có bị đổi tương tự hay không.

    `extra_fields` (dict {placeholder: value}, xem `_fill_extra_text_fields()`) điền các input
    text KHÔNG PHẢI file mà 1 số loại yêu cầu thêm ngay trên màn hình upload — vd. "Số điện
    thoại cần đăng ký Zalopay" của Tái sử dụng SĐT (verify thật 2026-07-30: thiếu field này làm
    'Tiếp tục' bị validate chặn, KHÔNG gửi request nào, dễ hiểu lầm thành lỗi API upload), hoặc
    "Nhập thông tin thiết bị (VD: Iphone 17, ...)" — field "Thiết bị từng giao dịch hoặc đăng
    nhập" MỚI của PCPOP-119250 (chỉ xuất hiện sau khi chọn "Có" ở bước bank_binding_evidence_choice).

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

    async def _do_submit():
        await _select_bank_binding_evidence_choice(page, choice=bank_binding_evidence_choice)
        if bank_source_label:
            try:
                await page.get_by_text(bank_source_label, exact=False).click()
                await page.wait_for_timeout(500)
            except Exception:
                pass  # loại request type này có thể không có bước chọn nguồn — không chặn luồng

        # Chụp lại màn "Cung cấp đầy đủ hình ảnh" TRƯỚC KHI upload — khác _debug_outapp.html bên
        # dưới (chụp SAU khi hết giai đoạn, có thể đã qua màn xác nhận cuối). Cần snapshot này để
        # biết chính xác field nào (vd "Thiết bị từng giao dịch hoặc đăng nhập") thực sự có trên
        # form TẠI THỜI ĐIỂM upload, không suy luận qua slots_found/slots_set (chỉ đếm
        # input[type=file], không phản ánh field text) — bài học từ lần đọc sai debug_outapp.html
        # của TC-16 (2026-09-11).
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_outapp_before_upload.png"), full_page=True)
            (debug_dir / "_debug_outapp_before_upload.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass

        results["stages"] = await _run_document_stages(page, extra_fields=extra_fields)
        if liquidation:
            results["liquidation"] = await _complete_liquidation(page, liquidation)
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
                await _user_search_box(cs_page).fill(str(user_id))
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
        results["passed"] = (all_uploads_ok and results["final_status"] == "Chờ xử lý"
                             and (not liquidation or results["liquidation"]["success_screen"]))
        return results

    try:
        async with browser_trace.traced_action(
            _session.context, name="outapp-submit_documents",
            debug_path=Path(__file__).resolve().parent / "_debug_outapp_submit_trace.zip",
        ):
            return await asyncio.wait_for(_do_submit(), timeout=ACTION_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_outapp.png"), full_page=True)
            (debug_dir / "_debug_outapp.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserOutAppError(
            f"Timeout sau {ACTION_TIMEOUT_S}s khi submit chứng từ — cửa sổ Chromium có thể đang "
            "bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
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


REJECT_COMPARE_FIELDS = ("user_id", "request_type", "request_name", "request_source", "source",
                         "phone_number", "phone_zns")


async def _search_user_tickets_json(page, user_id):
    """Tìm theo user_id với Trạng thái "Tất cả" và trả danh sách ticket (JSON thật của
    pageable-search, đủ trường để so sánh) — danh sách UI chỉ có cột rút gọn, JSON mới có
    request_source/phone_zns/status số... Dùng cho bước so sánh ticket cũ/mới sau khi từ chối."""
    if user_id:
        await _user_search_box(page).fill(str(user_id))
    status_dd = page.locator('[id="basic_status"]')
    if await status_dd.count():
        await status_dd.click(force=True)
        status_all = page.get_by_text("Tất cả", exact=False).last
        await status_all.wait_for(state="visible", timeout=5000)
        await status_all.click()
    async with page.expect_response(
        lambda r: "pageable-search" in r.url and r.request.method == "POST", timeout=15000
    ) as resp_info:
        await page.get_by_role("button", name="Tìm kiếm").click()
    body = await (await resp_info.value).json()
    await page.wait_for_load_state("networkidle", timeout=10000)
    return ((body.get("data") or {}).get("content")) or []


async def _dump_reject_debug(target_page):
    debug_dir = Path(__file__).resolve().parent
    try:
        await target_page.screenshot(path=str(debug_dir / "_debug_outapp_reject.png"), full_page=True)
        (debug_dir / "_debug_outapp_reject.html").write_text(await target_page.content(), encoding="utf-8")
    except Exception:
        pass


async def reject_ticket(ticket_id, user_id=None, reason="", expected_request_type=DEFAULT_REQUEST_TYPE):
    """Từ chối ticket "Chờ xử lý" với 1 lý do rồi verify hệ thống TẠO TICKET MỚI trạng thái "Tạo mới"
    mang thông tin giống ticket cũ vừa bị từ chối (cùng user, loại yêu cầu, nguồn, SĐT ZNS...).

    Luồng: search theo user_id (chụp JSON ticket cũ) → "Xử lý" mở tab chi tiết → verify
    Loại yêu cầu/Trạng thái "Chờ xử lý" → bấm "Từ chối" → chọn `reason` trong dialog → "Đồng ý" →
    đọc lại Trạng thái trên trang chi tiết (kỳ vọng "Từ chối") → search lại cùng user_id, tìm ticket
    MỚI (id khác, status "Tạo mới", tạo sau ticket cũ) và so các trường REJECT_COMPARE_FIELDS."""
    await _session.ensure_ready()
    page = _session.page

    detail_holder = []

    async def _do_reject():
        await _ensure_logged_in(page)
        await page.bring_to_front()
        before = await _search_user_tickets_json(page, user_id)
        old = next((r for r in before if str(r.get("id")) == str(ticket_id)), None)
        if old is None:
            raise BrowserOutAppError(f"Không thấy ticket {ticket_id} trong danh sách của user {user_id}")
        known_ids = {str(r.get("id")) for r in before}

        row = page.locator("tr", has_text=str(ticket_id)).first
        await row.wait_for(state="visible", timeout=8000)
        async with page.context.expect_page() as new_page_info:
            await row.get_by_role("button", name="Xử lý").click()
        detail_page = await new_page_info.value
        detail_holder.append(detail_page)
        await detail_page.wait_for_load_state("networkidle", timeout=10000)
        await detail_page.wait_for_timeout(1000)

        request_type = await _read_labeled_value(detail_page, "Loại yêu cầu")
        status_before = await _read_labeled_value(detail_page, "Trạng thái")
        errors = []
        if request_type != expected_request_type:
            errors.append(f"Loại yêu cầu không đúng (kỳ vọng {expected_request_type!r}, thực tế: {request_type!r})")
        if status_before != "Chờ xử lý":
            errors.append(f"Trạng thái không phải 'Chờ xử lý' (thực tế: {status_before!r})")
        if errors:
            raise BrowserOutAppError("Verify thông tin ticket trước khi từ chối thất bại: " + "; ".join(errors))

        reject_btn = detail_page.get_by_role("button", name="Từ chối")
        await reject_btn.scroll_into_view_if_needed()
        await reject_btn.click()
        dialog = detail_page.locator(".ant-modal:visible, [role='dialog']:visible").last
        await dialog.wait_for(state="visible", timeout=8000)
        select = dialog.locator(".ant-select").first
        if await select.count():
            await select.click()
            option = detail_page.locator(".ant-select-dropdown:visible").get_by_text(reason, exact=False).first
        else:
            option = dialog.get_by_text(reason, exact=False).first
        try:
            # Dropdown antd là virtual list: chỉ ~10 lựa chọn đầu được render, lý do ở cuối danh
            # sách chỉ xuất hiện sau khi cuộn — vừa chờ vừa cuộn dần tới khi thấy.
            for _ in range(20):
                if await option.count() and await option.is_visible():
                    break
                await detail_page.evaluate(
                    """() => { const h = document.querySelector('.ant-select-dropdown:not([style*="display: none"]) .rc-virtual-list-holder');
                               if (h) h.scrollTop += 120; }""")
                await detail_page.wait_for_timeout(250)
            await option.wait_for(state="visible", timeout=3000)
        except Exception:
            seen = await detail_page.locator(
                ".ant-select-item-option-content, .ant-modal label, .ant-modal .ant-radio-wrapper"
            ).all_inner_texts()
            raise BrowserOutAppError(
                f"Không thấy lý do {reason!r} trong dialog Từ chối; các lựa chọn đang hiện: {seen}")
        await option.click()
        confirm_btn = dialog.get_by_role("button", name="Đồng ý")
        await confirm_btn.wait_for(state="visible", timeout=5000)
        await confirm_btn.click()
        await detail_page.wait_for_timeout(2500)
        status_after = await _read_labeled_value(detail_page, "Trạng thái") or "?"

        # Ticket mới (nếu có): search lại cùng user_id trên tab danh sách
        await page.bring_to_front()
        after = await _search_user_tickets_json(page, user_id)
        new_rows = [r for r in after if str(r.get("id")) not in known_ids and r.get("status") == 1]
        new = max(new_rows, key=lambda r: r.get("created_date") or 0) if new_rows else None
        diffs = []
        if new is not None:
            for f in REJECT_COMPARE_FIELDS:
                if str(old.get(f)) != str(new.get(f)):
                    diffs.append({"field": f, "old": old.get(f), "new": new.get(f)})
        await _session.save_state()
        return {
            "status": status_after,
            "rejected": status_after == "Từ chối",
            "reason": reason,
            "verified_before_reject": {"request_type": request_type, "status_before": status_before},
            "old_ticket": {f: old.get(f) for f in ("id", "status") + REJECT_COMPARE_FIELDS},
            "new_ticket": ({f: new.get(f) for f in ("id", "status", "hash_link") + REJECT_COMPARE_FIELDS}
                           if new else None),
            "new_ticket_count": len(new_rows),
            "diffs": diffs,
            "same_info": new is not None and not diffs,
        }

    try:
        async with browser_trace.traced_action(
            _session.context, name="outapp-reject_ticket",
            debug_path=Path(__file__).resolve().parent / "_debug_outapp_reject_trace.zip",
        ):
            return await asyncio.wait_for(_do_reject(), timeout=ACTION_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        raise BrowserOutAppError(f"Timeout sau {ACTION_TIMEOUT_S}s khi từ chối ticket") from e
    except BrowserOutAppError:
        await _dump_reject_debug(detail_holder[-1] if detail_holder else page)
        raise
    except Exception as e:
        await _dump_reject_debug(detail_holder[-1] if detail_holder else page)
        raise BrowserOutAppError(f"Lỗi khi từ chối ticket qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()




KNOWN_TICKET_STATUSES = ("Tạo mới", "Chờ xử lý", "Chờ bộ phận khác xử lý", "Chờ khách hàng", "Chờ Risk",
                         "Chờ Lead", "Chờ thanh lý số dư", "Từ chối", "Hoàn thành", "Hết hạn", "Đóng")


def _status_only(text):
    """Trường Trạng thái ở "Chờ khách hàng" dính liền nút "Tạo link cập nhật" cùng ô (đọc ra
    'Chờ khách hàngTạo link cập nhật', verify sống 2026-10-12) — cắt về đúng tên trạng thái."""
    text = (text or "").strip()
    for known in sorted(KNOWN_TICKET_STATUSES, key=len, reverse=True):
        if text.startswith(known):
            return known
    return text


def _re_urls(text):
    import re
    return re.findall(r"https?://\S+", " ".join((text or "").split()))


UPDATE_SUCCESS_TEXT = "Bổ sung thông tin thành công"
UPDATE_FILL_TEXT = "Test tự động"


async def _fill_empty_text_inputs(page):
    """Điền mọi ô text/textarea đang trống trên form cập nhật (nhóm thông tin khác nhau yêu cầu ô
    text khác nhau, vd "Thiết bị từng giao dịch hoặc đăng nhập") — ô Thiết bị dùng giá trị mặc định
    sẵn có, các ô khác dùng UPDATE_FILL_TEXT."""
    await _fill_extra_text_fields(page, None)
    boxes = page.locator("textarea:visible, input[type='text']:visible, input:not([type]):visible")
    for i in range(await boxes.count()):
        box = boxes.nth(i)
        try:
            if not (await box.input_value()).strip():
                await box.fill(UPDATE_FILL_TEXT)
        except Exception:
            pass


async def _submit_update_link(url):
    """Mở LINK CẬP NHẬT (ghi ở Lịch sử "Link update: ...") trong tab mới và nộp như khách hàng.
    Form chỉ hỏi đúng NHÓM THÔNG TIN đã chọn khi tạo link (ngẫu nhiên) nên mỗi vòng xử lý theo
    những gì đang hiển thị: chọn "Có" nếu có câu hỏi Có/Không, điền ô text trống, set ảnh test vào
    mọi ô tải ảnh rồi bấm 'Tiếp tục' và verify qua network upload-file (return_code 1); lặp tới khi
    thấy màn "Bổ sung thông tin thành công" (verify sống 2026-10-12)."""
    page = await _session.context.new_page()
    try:
        return await _drive_update_form(page, url)
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_outapp_update_fail.png"), full_page=True)
            (debug_dir / "_debug_outapp_update_fail.html").write_text(await page.content(), encoding="utf-8")
            visible = " ".join((await page.locator("body").inner_text()).split())[:400]
        except Exception:
            visible = "?"
        raise BrowserOutAppError(f"Không nộp được link cập nhật {url}: {e} | Màn hình: {visible}") from e
    finally:
        try:
            await page.close()
        except Exception:
            pass


async def _drive_update_form(page, url):
    if True:
        await page.goto(url, wait_until="domcontentloaded")
        await page.wait_for_timeout(3000)
        success_loc = page.get_by_text(UPDATE_SUCCESS_TEXT, exact=False)
        stages = []
        for index in range(1, MAX_DOCUMENT_STAGES + 1):
            if await success_loc.count():
                break
            ui = await _observe_stage_ui(page)
            yes = page.locator('label[value="YES"]')
            if await yes.count():
                try:
                    await yes.first.click()
                except Exception:
                    pass
            await _fill_empty_text_inputs(page)
            stage = await _upload_stage(page, BANK_TEST_IMAGE_PATH, f"Giai đoạn {index}")
            stage["ui"] = ui
            if stage["slots_found"]:
                stage["uploads"] = await _click_continue_and_verify(page, stage["slots_set"])
            else:
                stage["uploads"] = []
                await page.get_by_text("Tiếp tục", exact=False).first.click()
            stages.append(stage)
            await page.wait_for_timeout(2000)
        success = await success_loc.count() > 0
        success_text = ""
        if success:
            try:
                success_text = " ".join((await success_loc.first.locator("xpath=..").inner_text()).split())[:200]
            except Exception:
                success_text = UPDATE_SUCCESS_TEXT
        uploads_ok = all(u.get("ok") for st in stages for u in st.get("uploads", []))
        try:
            await page.screenshot(path=str(Path(__file__).resolve().parent / "_debug_outapp_update_submit.png"),
                                  full_page=True)
        except Exception:
            pass
        return {"url": url, "stages": stages, "all_uploads_ok": uploads_ok, "success_screen": success,
                "success_text": success_text, "submitted_ok": bool(success and uploads_ok)}


async def _click_centered(locator):
    """Cuộn nút vào GIỮA khung nhìn rồi click — header cố định và vùng form phía trên có thể che
    nút khi chỉ scroll_into_view mặc định (verify sống 2026-10-12: "Tạo link cập nhật" bị header
    chặn pointer events, click timeout 30s)."""
    await locator.evaluate("el => el.scrollIntoView({block: 'center', inline: 'nearest'})")
    await locator.page.wait_for_timeout(300)
    # "Tạo link cập nhật" nằm chồng lên ô "Người xử lý" (xem _debug_outapp_reject.png) nên click theo
    # toạ độ trúng div bên dưới, không trúng nút — gọi click() trực tiếp trên chính phần tử nút.
    await locator.evaluate("el => el.click()")


async def _open_ticket_detail(page, ticket_id, user_id):
    """Search theo user_id (Trạng thái "Tất cả") rồi bấm "Xử lý" trên đúng dòng → tab chi tiết."""
    await _search_user_tickets_json(page, user_id)
    row = page.locator("tr", has_text=str(ticket_id)).first
    await row.wait_for(state="visible", timeout=8000)
    async with page.context.expect_page() as new_page_info:
        await row.get_by_role("button", name="Xử lý").click()
    detail_page = await new_page_info.value
    await detail_page.wait_for_load_state("networkidle", timeout=10000)
    await detail_page.wait_for_timeout(1000)
    return detail_page


async def wait_customer_and_create_update_link(ticket_id, user_id=None,
                                               expected_request_type=DEFAULT_REQUEST_TYPE,
                                               update_group=None):
    """Chuyển ticket "Chờ xử lý" sang "Chờ khách hàng" rồi "Tạo link cập nhật":
    1) Xử lý → bấm "Chờ khách hàng" (xác nhận "Đồng ý" nếu có dialog) → Trạng thái phải là
       "Chờ khách hàng".
    2) Bấm "Tạo link cập nhật" → chọn Nhóm thông tin (`update_group` nếu truyền, mặc định NGẪU
       NHIÊN) và 1 Lý do ngẫu nhiên → "Tạo link".
    3) Verify tạo thành công: bảng Lịch sử thao tác có dòng "Link update: ..." (lấy text dòng đó)."""
    import random
    await _session.ensure_ready()
    page = _session.page
    holder = []

    async def _do():
        await _ensure_logged_in(page)
        await page.bring_to_front()
        detail = await _open_ticket_detail(page, ticket_id, user_id)
        holder.append(detail)

        request_type = await _read_labeled_value(detail, "Loại yêu cầu")
        status_before = _status_only(await _read_labeled_value(detail, "Trạng thái"))
        errors = []
        if request_type != expected_request_type:
            errors.append(f"Loại yêu cầu không đúng (kỳ vọng {expected_request_type!r}, thực tế: {request_type!r})")
        already_waiting = status_before == "Chờ khách hàng"  # chỉ gặp khi chạy lại ③ trên ticket cũ
        if status_before not in ("Chờ xử lý", "Chờ khách hàng"):
            errors.append(f"Trạng thái không phải 'Chờ xử lý' (thực tế: {status_before!r})")
        if errors:
            raise BrowserOutAppError("Verify thông tin ticket thất bại: " + "; ".join(errors))

        if not already_waiting:
            wait_btn = detail.get_by_role("button", name="Chờ khách hàng")
            await _click_centered(wait_btn)
            confirm = detail.get_by_role("button", name="Đồng ý")
            try:
                await confirm.wait_for(state="visible", timeout=3000)
                await confirm.click()
            except Exception:
                pass  # không phải lúc nào cũng có dialog xác nhận
            await detail.wait_for_timeout(2500)
        status_waiting = _status_only(await _read_labeled_value(detail, "Trạng thái")) or "?"

        links_before = {m for h in await detail.locator("tr", has_text="Link update").all_inner_texts()
                        for m in _re_urls(h)}
        create_btn = detail.get_by_role("button", name="Tạo link cập nhật")
        await create_btn.wait_for(state="visible", timeout=8000)
        await _click_centered(create_btn)
        dialog = detail.locator(
            ".ant-modal:visible, [role='dialog']:visible, .ant-drawer-content:visible, .ant-popover:visible").last
        await dialog.wait_for(state="visible", timeout=8000)

        # Dialog "Tạo link cập nhật chứng từ" (verify sống 2026-10-12): ô "Nhóm thông tin"
        # (#components_0_componentId) + ô "Chọn lý do (không bắt buộc)" (#components_0_reasonId), nút
        # "Tạo link". Chọn nhóm ngẫu nhiên trước (danh sách lý do có thể phụ thuộc nhóm), rồi chọn
        # 1 lý do ngẫu nhiên trong ô thứ hai.
        async def _pick_random_option(select_locator, fixed=None):
            await select_locator.click()
            options = detail.locator(".ant-select-dropdown:visible .ant-select-item-option-content")
            await options.first.wait_for(state="visible", timeout=8000)
            labels = [t.strip() for t in await options.all_inner_texts() if t.strip()]
            if fixed:
                matches = [t for t in labels if fixed in t]
                if not matches:
                    raise BrowserOutAppError(f"Không thấy nhóm {fixed!r} trong dialog; các nhóm: {labels}")
                choice = matches[0]
            else:
                choice = random.choice(labels)
            await detail.locator(".ant-select-dropdown:visible").get_by_text(choice, exact=True).first.click()
            await detail.wait_for_timeout(400)
            return choice

        selects = dialog.locator(".ant-select")
        if await selects.count() < 1:
            raise BrowserOutAppError("Không thấy ô Nhóm thông tin trong dialog Tạo link cập nhật")
        chosen = await _pick_random_option(selects.nth(0), update_group)
        chosen_reason = None
        if await selects.count() >= 2:
            try:
                chosen_reason = await _pick_random_option(selects.nth(1))
            except Exception:
                chosen_reason = None  # ô lý do không bắt buộc, nhóm này có thể không có lý do nào
        try:  # lưu lại dialog đã chọn để đối chiếu cấu trúc khi UI đổi
            await detail.screenshot(path=str(Path(__file__).resolve().parent / "_debug_outapp_update_dialog.png"))
            (Path(__file__).resolve().parent / "_debug_outapp_update_dialog.html").write_text(
                await dialog.inner_html(), encoding="utf-8")
        except Exception:
            pass
        submit = dialog.get_by_role("button", name="Tạo link")
        await submit.click()
        await detail.wait_for_timeout(2500)
        await detail.reload()
        await detail.wait_for_load_state("networkidle", timeout=10000)
        await detail.wait_for_timeout(1000)
        history = await detail.locator("tr", has_text="Link update").all_inner_texts()
        waiting_rows = await detail.locator("tr", has_text="RS_PENDING_FOR_WAITING_CUSTOMER").count()
        update_submit = None
        # Link VỪA TẠO = link chưa có trong Lịch sử trước khi bấm "Tạo link" (ticket chạy lại nhiều
        # lần có nhiều dòng "Link update"; lấy dòng đầu từng mở nhầm link cũ đã nộp → "Đã quá 72 giờ").
        new_links = [u for h in history for u in _re_urls(h) if u not in links_before]
        if new_links:
            update_submit = await _submit_update_link(new_links[0])
        await _session.save_state()
        return {
            "status": status_waiting,
            "waiting_customer": status_waiting == "Chờ khách hàng",
            "chosen_group": chosen,
            "chosen_reason": chosen_reason,
            "link_update_rows": [" ".join(h.split()) for h in history],
            "update_submit": update_submit,
            "link_update_created": bool(history),
            "waiting_history_rows": waiting_rows,
            "verified_before": {"request_type": request_type, "status_before": status_before},
        }

    try:
        async with browser_trace.traced_action(
            _session.context, name="outapp-update_link",
            debug_path=Path(__file__).resolve().parent / "_debug_outapp_update_link_trace.zip",
        ):
            return await asyncio.wait_for(_do(), timeout=ACTION_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        raise BrowserOutAppError(f"Timeout sau {ACTION_TIMEOUT_S}s khi tạo link cập nhật") from e
    except BrowserOutAppError:
        await _dump_reject_debug(holder[-1] if holder else page)
        raise
    except Exception as e:
        await _dump_reject_debug(holder[-1] if holder else page)
        raise BrowserOutAppError(f"Lỗi khi tạo link cập nhật qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()


async def approve_ticket(ticket_id, user_id=None, expected_request_type=DEFAULT_REQUEST_TYPE,
                          expected_final_status="Hoàn thành", settle_seconds=0):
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

    async def _do_approve():
        await _ensure_logged_in(page)
        await page.bring_to_front()

        if user_id:
            await _user_search_box(page).fill(str(user_id))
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
        if settle_seconds:
            # Thanh lý về Bank chuyển tiền IBFT bất đồng bộ — chờ rồi tải lại trang chi tiết để lấy
            # lại Trạng thái thật (không đọc ngay lúc vừa bấm Đồng ý).
            await detail_page.wait_for_timeout(int(settle_seconds * 1000))
            await detail_page.reload()
            await detail_page.wait_for_load_state("networkidle", timeout=15000)
            await detail_page.wait_for_timeout(1000)

        status = _status_only(await _read_labeled_value(detail_page, "Trạng thái")) or "?"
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

    try:
        async with browser_trace.traced_action(
            _session.context, name="outapp-approve_ticket",
            debug_path=Path(__file__).resolve().parent / "_debug_outapp_approve_trace.zip",
        ):
            return await asyncio.wait_for(_do_approve(), timeout=ACTION_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_outapp.png"), full_page=True)
            (debug_dir / "_debug_outapp.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserOutAppError(
            f"Timeout sau {ACTION_TIMEOUT_S}s khi duyệt ticket — cửa sổ Chromium có thể đang bị "
            "che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
    except BrowserOutAppError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_outapp.png"), full_page=True)
            (debug_dir / "_debug_outapp.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserOutAppError(f"Lỗi khi duyệt ticket qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()


# ---------------------------------------------------------------------------
# Tra cứu danh sách ticket (TC-17 lọc User ID + Ngày tạo + Trạng thái, TC-18 tìm theo Ticket Id).
# Verify sống 2026-10-13: bộ lọc gọi POST .../api/ticket/pageable-search; "Đặt lại" xoá cả khoảng
# ngày lẫn Trạng thái (body gửi begin_date/end_date/status = null); ô ngày nhận gõ dd/mm/yyyy + Enter;
# created_date trong JSON là epoch ms (giờ VN +07), mỗi trang 10 dòng, nút phân trang ".ant-pagination-next".
# ---------------------------------------------------------------------------
_VN_TZ = timezone(timedelta(hours=7))
LIST_MAX_PAGES = 10


def _is_search_response(r):
    return "pageable-search" in r.url and r.request.method == "POST"


async def _search_and_capture(page):
    async with page.expect_response(_is_search_response, timeout=20000) as resp_info:
        await page.get_by_role("button", name="Tìm kiếm").click()
    resp = await resp_info.value
    body = await resp.json()
    await page.wait_for_load_state("networkidle", timeout=10000)
    return json.loads(resp.request.post_data or "{}"), (body.get("data") or {})


async def _set_status_all(page):
    await page.locator('[id="basic_status"]').click(force=True)
    await page.wait_for_timeout(400)
    option = page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) "
                          ".ant-select-item-option-content", has_text="Tất cả").first
    await option.wait_for(state="visible", timeout=5000)
    await option.click()


async def _set_created_range(page, date_from, date_to):
    start = page.locator('[id="basic_createdDate"]')
    end = page.get_by_placeholder("Đến ngày").first
    for box, value in ((start, date_from), (end, date_to)):
        await box.click()
        await box.press("Control+a")
        await box.fill(value)
        await box.press("Enter")


def _check(key, ok, actual):
    return {"key": key, "status": "pass" if ok else "fail", "actual": actual}


def _fmt_ts(ms):
    return datetime.fromtimestamp(int(ms) / 1000, _VN_TZ).strftime("%d/%m/%Y %H:%M:%S")


async def _list_action(name, fn, debug_prefix):
    await _session.ensure_ready()
    page = _session.page
    try:
        async with browser_trace.traced_action(
            _session.context, name=f"outapp-{name}",
            debug_path=Path(__file__).resolve().parent / f"_debug_outapp_{name}_trace.zip",
        ):
            return await asyncio.wait_for(fn(page), timeout=ACTION_TIMEOUT_S)
    except BrowserOutAppError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / f"_debug_outapp_{debug_prefix}.png"), full_page=True)
            (debug_dir / f"_debug_outapp_{debug_prefix}.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        kind = "Timeout" if isinstance(e, asyncio.TimeoutError) else "Lỗi"
        raise BrowserOutAppError(f"{kind} khi tra cứu danh sách ticket qua browser: {e!r}") from e
    finally:
        _session.schedule_idle_close()


async def filter_tickets_by_user_and_dates(user_id, date_from, date_to, expected_ticket_ids):
    """Danh sách Quản lý chứng từ: nhập User ID + Ngày tạo (Từ–Đến) + Trạng thái "Tất cả" → Tìm kiếm.
    Verify request gửi đúng 3 điều kiện, MỌI dòng (duyệt hết các trang) đúng user + Ngày tạo nằm trong
    khoảng, có đủ `expected_ticket_ids` và không dòng nào của user/ngày khác. Trả {"checks": [...]}."""
    async def _do(page):
        await _ensure_logged_in(page)
        await _user_search_box(page).fill(str(user_id))
        await _set_status_all(page)
        await _set_created_range(page, date_from, date_to)
        sent, data = await _search_and_capture(page)
        total = data.get("totalElements")
        rows = list(data.get("content") or [])
        pages = 1
        while len(rows) < (total or 0) and pages < LIST_MAX_PAGES:
            nxt = page.locator(".ant-pagination-next")
            if "ant-pagination-disabled" in (await nxt.get_attribute("class") or ""):
                break
            async with page.expect_response(_is_search_response, timeout=20000) as resp_info:
                await nxt.click()
            rows += ((await (await resp_info.value).json()).get("data") or {}).get("content") or []
            pages += 1
        lo = datetime.strptime(date_from, "%d/%m/%Y").replace(tzinfo=_VN_TZ)
        hi = datetime.strptime(date_to, "%d/%m/%Y").replace(tzinfo=_VN_TZ) + timedelta(days=1)
        lo_ms, hi_ms = int(lo.timestamp() * 1000), int(hi.timestamp() * 1000)

        sent_ok = (sent.get("user_id") == str(user_id) and sent.get("begin_date") == date_from
                   and sent.get("end_date") == date_to and sent.get("status") is None)
        wrong_user = [r["id"] for r in rows if str(r.get("user_id")) != str(user_id)]
        out_of_range = [f"{r['id']} ({_fmt_ts(r['created_date'])})" for r in rows
                        if not lo_ms <= int(r["created_date"]) < hi_ms]
        have = {str(r["id"]) for r in rows}
        missing = [t for t in expected_ticket_ids if str(t) not in have]
        return {"total": total, "loaded": len(rows), "checks": [
            _check("request", sent_ok, f"Request gửi user_id={sent.get('user_id')}, begin_date={sent.get('begin_date')}, "
                   f"end_date={sent.get('end_date')}, status={sent.get('status')}"
                   + ("" if sent_ok else f" (mong đợi {user_id}, {date_from}, {date_to}, status null = Tất cả)")),
            _check("rows", bool(rows) and not wrong_user and not out_of_range,
                   f"{len(rows)}/{total} dòng đã duyệt qua {pages} trang"
                   + (f"; ❌ sai user: {wrong_user[:5]}" if wrong_user else "")
                   + (f"; ❌ ngoài khoảng ngày: {out_of_range[:5]}" if out_of_range else "")
                   + ("" if rows else "; ❌ không có dòng nào")),
            _check("tickets", not missing,
                   f"Có đủ ticket {', '.join(map(str, expected_ticket_ids))}" if not missing
                   else f"❌ thiếu ticket {missing} trong kết quả"),
        ]}

    return await _list_action("filter_list", _do, "filter_list")


async def search_ticket_by_id(ticket_id, expected_status_text="Hoàn thành"):
    """Danh sách Quản lý chứng từ: bấm "Đặt lại" (bỏ khoảng ngày + Trạng thái) rồi CHỈ nhập Ticket Id →
    Tìm kiếm. Verify request chỉ có `id` (begin_date/end_date/status = null), kết quả đúng 1 dòng
    ticket đó, Trạng thái `expected_status_text` và cột Tác vụ hiện nút "Xem". Trả {"checks": [...]}."""
    async def _do(page):
        await _ensure_logged_in(page)
        await page.get_by_role("button", name="Đặt lại").click()
        await page.wait_for_timeout(800)
        await page.locator('[id="basic_ticketId"]').fill(str(ticket_id))
        sent, data = await _search_and_capture(page)
        rows = data.get("content") or []
        sent_ok = (str(sent.get("id")) == str(ticket_id) and sent.get("begin_date") is None
                   and sent.get("end_date") is None and sent.get("status") is None and not sent.get("user_id"))
        one = len(rows) == 1 and str(rows[0].get("id")) == str(ticket_id)
        ui_rows = page.locator("tbody tr.ant-table-row")
        row_text = " ".join((await ui_rows.first.inner_text()).split()) if await ui_rows.count() else ""
        action_btns = [t.strip() for t in await ui_rows.first.locator("button").all_inner_texts()] if await ui_rows.count() else []
        return {"checks": [
            _check("request", sent_ok, f"Request chỉ gửi id={sent.get('id')}; begin_date={sent.get('begin_date')}, "
                   f"end_date={sent.get('end_date')}, status={sent.get('status')}"
                   + ("" if sent_ok else " (mong đợi chỉ có id, các điều kiện khác null)")),
            _check("rows", one and await ui_rows.count() == 1,
                   f"Bảng có đúng 1 dòng, Mã ticket {ticket_id}" if one else
                   f"❌ mong đợi đúng 1 dòng {ticket_id}, thực tế {len(rows)} dòng {[r.get('id') for r in rows][:5]}"),
            _check("status", expected_status_text in row_text,
                   f"Trạng thái \"{expected_status_text}\"" if expected_status_text in row_text
                   else f"❌ dòng không có trạng thái \"{expected_status_text}\": {row_text[-60:]}"),
            _check("action", "Xem" in action_btns and "Xử lý" not in action_btns,
                   f"Cột Tác vụ hiện nút: {', '.join(action_btns)}" if "Xem" in action_btns and "Xử lý" not in action_btns
                   else f"❌ cột Tác vụ mong đợi nút \"Xem\", thực tế: {action_btns}"),
        ]}

    return await _list_action("search_by_id", _do, "search_by_id")


# ---------------------------------------------------------------------------
# Thanh lý về Ví mới (TC-08): sau "Chấp thuận" ticket sang "Chờ thanh lý số dư" và tự tạo ticket Thu hồi (link ở
# dòng "Ticket thu hồi" của trang chi tiết, .../cxm_regain_money_module/request/<id>). Verify sống 2026-10-13:
# trang Thu hồi có nút "Xử lý" → dialog "Phê duyệt yêu cầu" (Ghi chú* + Reject/Approve); phải Approve 2 lần
# (Trưởng phòng Vận hành → Kế toán trưởng) rồi hệ thống tự thu hồi ("Thu hồi tiền thành công"), ~10s sau ticket
# Thanh lý chuyển "Hoàn thành".
# ---------------------------------------------------------------------------
RECOVERY_APPROVE_COMMENT = "Oke"
RECOVERY_DONE_TEXT = "Thu hồi tiền thành công"
RECOVERY_MAX_APPROVALS = 4
LIQUIDATION_DONE_WAIT_S = 90


async def _recovery_current_step(page):
    text = " ".join((await page.locator("body").inner_text()).split())
    marker = text.find("Hiện tại")
    return text[marker + len("Hiện tại"):marker + 90].split("Tiếp theo")[0].split("Người tạo yêu cầu")[0].strip() if marker >= 0 else ""


async def approve_liquidation_recovery(ticket_id):
    """Từ ticket Thanh lý (đã "Chờ thanh lý số dư"): mở link Ticket thu hồi → Approve qua các cấp phê duyệt tới khi
    "Thu hồi tiền thành công" → chờ ticket Thanh lý "Hoàn thành". Trả {"recovery_id", "approvals", "recovery_status",
    "final_status", "checks": [...]}."""
    async def _do(page):
        detail_url = f"{OUTAPP_TICKET_CS_URL}/{ticket_id}"
        await page.goto(detail_url, wait_until="domcontentloaded")
        link = page.locator("a[href*='cxm_regain_money_module/request/']").first
        await link.wait_for(state="visible", timeout=20000)
        recovery_id = (await link.inner_text()).strip()
        await link.click()
        await page.wait_for_url("**/cxm_regain_money_module/request/**", timeout=20000)
        approvals = 0
        step = ""
        for _ in range(RECOVERY_MAX_APPROVALS + 1):
            await page.wait_for_timeout(2500)
            step = await _recovery_current_step(page)
            if RECOVERY_DONE_TEXT in step:
                break
            if approvals >= RECOVERY_MAX_APPROVALS:
                break
            await page.locator("button", has_text="Xử lý").first.click()
            await page.locator(".ant-modal:visible textarea").first.fill(RECOVERY_APPROVE_COMMENT)
            await page.get_by_role("button", name="Approve", exact=True).click()
            approvals += 1
            await page.wait_for_timeout(3000)
            await page.reload(wait_until="domcontentloaded")
        recovery_done = RECOVERY_DONE_TEXT in step

        final_status = ""
        deadline = LIQUIDATION_DONE_WAIT_S
        waited = 0
        while recovery_done and waited <= deadline:
            await page.goto(detail_url, wait_until="domcontentloaded")
            await page.wait_for_timeout(3500)
            final_status = (await _read_labeled_value(page, "Trạng thái")) or ""
            if final_status == "Hoàn thành":
                break
            await page.wait_for_timeout(6000)
            waited += 10
        await _session.save_state()
        return {"recovery_id": recovery_id, "approvals": approvals, "recovery_status": step,
                "final_status": final_status, "checks": [
            _check("recovery", recovery_done,
                   f"Mở ticket Thu hồi {recovery_id}, Approve {approvals} lần (Ghi chú '{RECOVERY_APPROVE_COMMENT}') → {step}"
                   if recovery_done else
                   f"❌ ticket Thu hồi {recovery_id} sau {approvals} lần Approve vẫn ở '{step}' (mong đợi: {RECOVERY_DONE_TEXT})"),
            _check("final", final_status == "Hoàn thành",
                   f"Ticket Thanh lý {ticket_id} chuyển 'Hoàn thành' sau khi thu hồi thành công"
                   if final_status == "Hoàn thành" else
                   f"❌ ticket Thanh lý {ticket_id} ở '{final_status or 'chưa đọc được'}' (mong đợi: Hoàn thành)"),
        ]}

    return await _list_action("liquidation_recovery", _do, "liquidation_recovery")
