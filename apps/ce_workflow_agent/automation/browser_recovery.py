"""Browser automation cho regression test "Thu hồi tiền" (Money Recovery) — điều khiển 1 cửa
sổ Chromium THẬT (headed) để tạo 1 yêu cầu thu hồi đơn lẻ trên CS Tool, giống cách
browser_freeze.py làm cho Phong tỏa số dư.

Dùng CHUNG 1 browser Chromium với các module khác qua browser_shared_session.py (tab riêng
tên "recovery") — không tự launch Chromium/context riêng nữa. Chỉ tự động hoá bước TẠO yêu cầu (`INIT`) — quy
trình phê duyệt đa cấp (trưởng bộ phận → ... → CEO) không tự động hoá được vì cần nhiều role
khác nhau mà 1 operator/test account không có sẵn.

Field ID thật của modal "Tạo yêu cầu thu hồi tiền" (verify DOM thật 2026-07-30) — form có id
literal là chuỗi "Tạo yêu cầu" (không phải tên field tiếng Anh), field con nối theo pattern
`{form_id}_{field}` giống browser_outapp.py._field_id()."""

import asyncio
import os
import tempfile
from pathlib import Path
from app_paths import APP_DIR

from automation import browser_shared_session as shared_session
from automation import browser_trace

CS_ROOT_URL = os.getenv("CS_URL", "https://qc-support.zalopay.vn/ce/master/v4")
MONEY_RECOVERY_CS_URL = CS_ROOT_URL.rstrip("/") + "/apps/cxm_regain_money_module/requests"
LOGIN_WAIT_TIMEOUT_MS = 5 * 60 * 1000
CREATE_REQUEST_TIMEOUT_S = 360  # xem lý do ở browser_freeze.py (cửa sổ mất focus có thể treo)

MODAL_FORM_NAME = "Tạo yêu cầu"
DEFAULT_AMOUNT = os.getenv("MONEY_RECOVERY_TEST_AMOUNT", "1000")
DEFAULT_DEPARTMENT = os.getenv("MONEY_RECOVERY_TEST_DEPARTMENT", "CS")
DEFAULT_DESCRIPTION = "Test tự động - CE Agent regression"
# "Nguồn tiền cần thu hồi" — field mới trên modal "Tạo yêu cầu thu hồi tiền" đơn lẻ (verify DOM
# thật 2026-09-14), cùng ý nghĩa/2 lựa chọn với field cùng tên đã có sẵn ở template bulk
# (xem create_bulk() docstring): "Ví" (gộp các loại thu hồi cũ, hành vi mặc định trước khi field
# này tồn tại) / "MMF" (thu hồi do giao dịch số dư sinh lời).
DEFAULT_MONEY_SOURCE = os.getenv("MONEY_RECOVERY_TEST_MONEY_SOURCE", "Ví")
# ⚠ Đừng set MONEY_RECOVERY_TEST_MONEY_SOURCE=MMF trong .env — Đính chính 2026-09-15: TC-02
# KHÔNG còn ép request_type_index=8 nữa (xem MONEY_RECOVERY_TC_CONFIG trong app.py), nên giờ CẢ
# TC-01 và TC-02 đều rơi về DEFAULT_REQUEST_TYPE_INDEX=3 khi không override — index 3 không tồn
# tại dưới "MMF" (chỉ còn 1 option, index 0), sẽ làm hỏng cả 2 TC. Xem docstring create_request()
# (2 RÀNG BUỘC THẬT) để biết chi tiết đầy đủ.
# File Excel CỐ ĐỊNH dùng để upload trực tiếp cho TC-03 (bulk) — theo yêu cầu người vận hành
# 2026-09-15, cùng lý do/cách làm với browser_freeze.py's FREEZE_BULK_TEST_FILE: cách cũ (tải
# template thật rồi tự điền qua openpyxl) luôn gặp GIỚI HẠN ĐÃ BIẾT ở endpoint bulk-requests:create
# (HTTP 500 "Failed to upload evidence files", verify 2026-09-04 — xem REGRESSION_CASES
# money-recovery TC-03 trong app.py), nghi ngờ cùng nguyên nhân đã xác nhận ở freeze-balance:
# `openpyxl` re-save làm hỏng metadata/format nội bộ mà backend validate chặt.
MONEY_RECOVERY_BULK_TEST_FILE = os.getenv(
    "MONEY_RECOVERY_BULK_TEST_FILE", str(Path.home() / "Downloads" / "filetest_Thu hồi hàng loạt.xlsx"),
)
# Loại yêu cầu (RecallType) verify thật 2026-07-30 — dropdown thật có 10 option, text khác chút
# so với tên enum ngắn trong docs/features/money_recovery.md. Chọn theo INDEX, mặc định index 3
# = "Xử lý giao dịch lỗi do nội bộ" (RT_FROM_INTERNAL) — loại trung tính, không đụng tới luồng
# liên hệ Freeze Balance (case thu hồi thiếu tiền) hay luồng gian lận cần điều tra Risk.
DEFAULT_REQUEST_TYPE_INDEX = int(os.getenv("MONEY_RECOVERY_TEST_TYPE_INDEX", "3"))
# "User ID nhận tiền" (userTo) tự động điền sẵn giá trị mặc định NÀY và bị disabled trên UI thật
# (verify DOM 2026-07-30, value="181203000001502") — không cần/không thể tự điền tay.
DEFAULT_USER_TO = "181203000001502"
# "Chứng từ đính kèm" là field bắt buộc duy nhất cần file thật — dùng CHUNG ảnh test đã có sẵn
# cho Out-App Ticket (OUTAPP_TICKET_TEST_IMAGE_PATH) vì chỉ cần 1 file hợp lệ, không có yêu cầu
# nội dung ảnh cụ thể.
ATTACHMENT_PATH = Path(
    os.getenv("OUTAPP_TICKET_TEST_IMAGE_PATH", str(Path.home() / "Downloads" / "bank_test.jpg"))
).expanduser()


class BrowserRecoveryError(Exception):
    pass


_session = shared_session.make_session("recovery")


def _field_id(field):
    return f"{MODAL_FORM_NAME}_{field}"


async def _navigate_to_money_recovery(page):
    """Click qua menu thật từ trang gốc CS Tool tới Thu hồi tiền. Verify sống 2026-08-22:
    "Phong toả & Thu hồi" là 1 group cần expand trước — group header text CHỨA substring
    "Thu hồi" của chính item con này, nên click item con PHẢI exact=True (non-exact trúng nhầm
    header, đóng lại group thay vì mở đúng item — đây là ví dụ THẬT gặp phải của bug này). Kiểm
    tra leaf đã hiển thị sẵn trước khi bấm group header — group có thể đã mở sẵn từ 1 lần gọi
    trước trong cùng tab/session (vd retry loop gọi lại hàm này), bấm lại group header lúc đó sẽ
    ĐÓNG group thay vì mở (không idempotent), khiến click leaf kế tiếp thất bại."""
    leaf = page.get_by_text("Thu hồi", exact=True).first
    if not await leaf.is_visible():
        await page.get_by_text("Phong toả & Thu hồi", exact=True).first.click(timeout=5000)
        await page.wait_for_timeout(500)
    await leaf.click(timeout=5000)


async def _ensure_logged_in(page):
    """Điều hướng tới trang Thu hồi tiền qua menu thật (xem _navigate_to_money_recovery()); nếu
    session hết hạn thì lái qua Login + account picker. Đổi 2026-08-22: thêm vòng lặp
    poll+goto-root-lại (trước đây chỉ chờ 1 lần rồi hard-fail) — cùng lý do đồng nhất với
    browser_freeze.py.

    GAP ĐÃ BIẾT (2026-08-22): nhánh retry chưa verify sống được, xem
    browser_userquery.py._ensure_logged_in() cho chi tiết."""
    await page.goto(CS_ROOT_URL, wait_until="domcontentloaded")
    try:
        await _navigate_to_money_recovery(page)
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

    last_error = None
    deadline_polls = LOGIN_WAIT_TIMEOUT_MS // 20000
    for _ in range(deadline_polls):
        try:
            await _navigate_to_money_recovery(page)
            await page.get_by_role("button", name="Tạo yêu cầu", exact=True).wait_for(timeout=20000)
            await _session.save_state()
            return
        except Exception as e:
            last_error = e
            try:
                if shared_session.on_cs_host(page, CS_ROOT_URL):
                    await page.goto(CS_ROOT_URL, wait_until="domcontentloaded", timeout=10000)
            except Exception:
                pass

    debug_dir = APP_DIR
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
    ) from last_error


async def _select_by_index(page, field_id, index):
    """Giống browser_freeze.py._select_by_index() — loại trừ panel dropdown antd cũ còn ẩn
    trong DOM (`ant-select-dropdown-hidden`) để không trúng nhầm panel đã đóng từ lần mở trước."""
    await page.locator(f'[id="{field_id}"]').click(force=True)
    await page.wait_for_timeout(400)
    options = page.locator(
        ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content"
    )
    await options.first.wait_for(state="visible", timeout=10000)
    option_count = await options.count()
    if index >= option_count:
        raise BrowserRecoveryError(
            f"Field '{field_id}': không có option ở index {index} (dropdown hiện chỉ có "
            f"{option_count} option) — kiểm tra lại tổ hợp money_source/request_type_index "
            "tương thích thay vì chờ timeout."
        )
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
                          trans_id=None, money_source=DEFAULT_MONEY_SOURCE, issue_by=None):
    """Mở/điều khiển cửa sổ thật, tạo 1 yêu cầu thu hồi tiền đơn lẻ, trả về response thật.

    Field id thật (dò DOM 2026-07-30, đính chính 2026-08-06): `requestType` (select, Loại yêu cầu
    — 10 option, chọn theo index), `createdByDepartment` (**select** antd, Bộ phận tạo yêu cầu —
    bắt buộc, chọn theo TEXT qua `_select_by_text()` — ghi nhận ban đầu là "text" SAI, .fill()
    không có tác dụng thật), `userFrom` (text,
    User ID cần thu hồi), `files` (input type=file, Chứng từ đính kèm — BẮT BUỘC, dùng
    ATTACHMENT_PATH), `reason` (textarea, Mô tả chi tiết giao dịch — bắt buộc). `userCreate`/
    `requestDate` readonly tự điền. `userTo` (User ID nhận tiền) disabled với giá trị mặc định
    có sẵn, không cần điền. `amount` field không theo prefix modal (id="amount" trơn).

    `sourceType` (Nguồn tiền cần thu hồi, verify DOM thật 2026-09-14): **select** antd chuẩn,
    cùng shape với `requestType`/`createdByDepartment` — KHÔNG PHẢI radio/label component. 2
    option đúng verbatim "Ví"/"MMF" (title attribute và textContent khớp nhau, không prefix/suffix).
    Chọn qua `_select_by_text()` giống `createdByDepartment`, mặc định "Ví" để giữ hành vi
    TC-01/TC-02 hiện có trước khi field này tồn tại.

    HAI RÀNG BUỘC THẬT phát hiện qua live-verify 2026-09-14 (không suy đoán từ docs):
    1. **Thứ tự chọn field**: `requestType` ("Loại yêu cầu") hiện DISABLED (mờ, không mở được
       dropdown) cho tới khi `sourceType` đã có giá trị — ngược lại với thứ tự đọc trên UI
       (sourceType nằm CỘT TRÁI, requestType CỘT PHẢI, cùng 1 dòng, nên trực giác sẽ đoán không
       phụ thuộc nhau). Code phải gọi `_select_by_text(sourceType)` TRƯỚC `_select_by_index
       (requestType)`, không theo thứ tự field khai báo trên UI. Verify sống: gọi requestType
       trước sourceType → dropdown không mở được, timeout 10s ngay ở bước requestType.
    2. **`sourceType="MMF"` giới hạn `requestType` chỉ còn 1 option** (không phải 10 option như
       với "Ví"): duy nhất "Thu hồi do lỗi giao dịch Số dư sinh lời" (index 0). `DEFAULT_
       REQUEST_TYPE_INDEX=3` (mặc định module, ứng với "Xử lý giao dịch lỗi do nội bộ" khi có 10
       option) KHÔNG TỒN TẠI khi `money_source="MMF"` — verify sống: gọi `create_request(...,
       money_source="MMF")` với `request_type_index` mặc định (3) → `.nth(3)` timeout 30s vì
       dropdown MMF chỉ có 1 phần tử (index 0). Gọi lại với `request_type_index=0` thì tạo yêu
       cầu thành công (id 10039, response `source_type: 2`, so với `source_type: 1` khi
       `money_source="Ví"` id 10038 — 2 mã nội bộ khác nhau, không phải cùng field trùng tên).
       **Người gọi `create_request(money_source="MMF", ...)` phải tự truyền `request_type_index=0`
       — hàm KHÔNG tự validate/tự sửa cặp giá trị không tương thích này**, giống cách TransID chỉ
       enable cho 1 RecallType cụ thể đã ghi nhận trước đây trong module này.

    HAI PHÁT HIỆN THẬT khác phát hiện qua live-verify TC-16..25 2026-09-16 (1/2 đã fix — xem
    `issue_by` bên dưới):
    1. **`request_type_index=1`** ("Xử lý giao dịch lỗi do người dùng chuyển nhầm tiền", RecallType
       2): field `userFrom` ("User ID cần thu hồi") hiện DISABLED trên DOM thật — khác mọi index
       khác đã test (0, 2, 3, 4, 6, 7, 8, 9), nơi field này luôn điền được bình thường. Hàm này
       vẫn cố `.fill()` field đó một cách vô điều kiện nên combination này hiện fail với
       Playwright timeout 30s ở bước fill — **CHƯA XỬ LÝ**.

       Live-verify 2026-09-17 (theo yêu cầu người vận hành, 3 TransID thật khác nhau —
       260916000001645, 260819000000391, 260917000000253): giả thuyết ban đầu "userFrom tự suy
       ra từ tra cứu TransID" KHÔNG đúng đơn giản như vậy — cả 3 TransID đều khiến CS Tool báo
       LỖI GIỐNG HỆT NHAU ngay dưới field TransID: "Đã xảy ra lỗi khi lấy thông tin giao dịch: Đây
       không phải giao dịch chuyển tiền. Không thu hồi được." — và `userFrom` VẪN disabled/rỗng
       sau đó ở cả 3 lần thử. Vì 3 TransID thật khác nhau đều fail giống hệt nhau, nghi ngờ đây là
       giới hạn/bug thật của CS Tool cho riêng RecallType này (định nghĩa "giao dịch chuyển tiền"
       mà lookup này chấp nhận có thể hẹp hơn cách hiểu thông thường, hoặc bản thân validate này
       có vấn đề) — CHƯA XÁC ĐỊNH ĐƯỢC nguyên nhân gốc, chưa có TransID nào khiến lookup thành
       công để quan sát tiếp userFrom có được enable/tự điền hay không. Xem
       `REGRESSION_CASES["money-recovery"]` TC-17 trong `app.py` cho bằng chứng thật đầy đủ
       (screenshot/HTML dump debug).
    2. **`request_type_index=5`** ("Thu hồi tiền theo yêu cầu của cơ quan có thẩm quyền", RecallType
       6): field `issueBy` ("Phòng ban / Merchant / Bank gây lỗi") trở thành BẮT BUỘC (trước đó
       hàm chưa từng đụng tới field này) — **ĐÃ SỬA 2026-09-16**: thêm tham số `issue_by=None`,
       khi có giá trị thì chọn qua `_select_by_text(issueBy)` giống `createdByDepartment` (cùng
       shape antd Select, verify DOM thật 2026-09-16 — 10 option, danh sách phòng ban giống
       `createdByDepartment`, KHÔNG PHẢI free-text). `issue_by=None` (mặc định, giữ hành vi cũ cho
       9 RecallType không cần field này) bỏ qua field, không cố chọn gì. Xem
       `REGRESSION_CASES["money-recovery"]` TC-21 trong `app.py` cho kết quả live-verify thật.

    `trans_id` (optional, không có id ổn định — dùng placeholder "Nhập TransID"): docs mô tả
    field "Diễn giải" tự điền "Thu hồi cho giao dịch {transid}" khi có TransID ≠ 0. Nếu truyền
    `trans_id` VÀ `description=None`, hàm sẽ điền TransID rồi ĐỌC LẠI `reason` thay vì tự điền,
    để verify đúng hành vi auto-fill này — không suy đoán từ doc.

    **Đính chính 2026-09-15**: field TransID KHÔNG còn giới hạn ở 1 Loại yêu cầu cụ thể như ghi
    nhận trước đó (2026-09-10, "chỉ enable khi Loại yêu cầu = 9 - Người dùng chuyển nhầm") — đúng
    theo PRD Confluence "[CXM][Recall] Phase 2" (pageId 316882385): "Able field Transid ở tất cả
    các yêu cầu + ko required". Live-verify sống 2026-09-15 xác nhận: field TransID **ENABLED ở
    MỌI `request_type_index` đã thử** (0, 3 — mặc định module, và 8 — loại cũ từng nghĩ là duy
    nhất), auto-fill "Diễn giải" hoạt động đúng ở cả 3 index (vd index 3 → "Zalopay xử lý giao
    dịch lỗi từ giao dịch {transid}", index 8 → "Zalopay xử lý giao dịch chuyển nhầm tiền
    {transid}" — khớp bảng mapping theo Loại yêu cầu trong PRD, chưa implement đầy đủ ở đây), và
    tạo ticket thành công khi để trống TransID (field không bắt buộc). Đoạn đính chính 2026-09-10
    ở trên giờ đã LỖI THỜI — giữ lại chỉ để có lịch sử, xem comment ở khối `if trans_id:` bên dưới
    cho lý do check `is_disabled()` vẫn được giữ làm safety net.

    LƯU Ý PHÁT SINH khi live-verify (KHÔNG liên quan tới enable/disable ở trên): điền 1 TransID
    **không thật** (số bất kỳ hoặc theo đúng format ngày+seq của giao dịch thật, cả 2 dạng đã thử)
    khiến submit trả lỗi nghiệp vụ `FailedPrecondition: "Nhập thông tin sai định dạng, vui lòng
    nhập lại."` — khớp bước "opt transID provided → ES transactionLogsV2 → Validate amount ==
    transAmount" trong PRD, backend tra TransID thật qua ES nên 1 TransID không tồn tại/không
    khớp amount sẽ bị chặn ở tầng nghiệp vụ (response HTTP vẫn `ok`, lỗi nằm trong JSON body, hàm
    này KHÔNG coi đây là lỗi để raise). Verify sống: lỗi này xảy ra GIỐNG NHAU ở index 0, 3, VÀ 8
    — tức không phải hồi quy do đổi Loại yêu cầu, chỉ là hệ quả của dùng TransID giả khi test tự
    động.

    HAI PHÁT HIỆN THẬT KHÁC khi verify với 1 TransID THẬT (260818000001295, người vận hành cung
    cấp 2026-09-16, source_type=Ví — khớp giao dịch thật đang tồn tại trên QC, không phải giá trị
    giả như đoạn trên):
    1. **`userFrom` ("User ID cần thu hồi") bị CS Tool RESET về RỖNG** ngay sau khi field TransID
       nhận diện đúng 1 giao dịch thật (hiện link "Xem chi tiết giao dịch với transID ..." — khác
       hẳn TransID giả ở trên, không có lookup thật nên không trigger reset này). `userFrom` đã
       điền ở dòng trước `if trans_id:` nên bị ghi đè bởi reset này — hàm ĐÃ SỬA (2026-09-16):
       kiểm tra lại giá trị `userFrom` ngay sau khi điền `trans_id` + Tab, điền lại nếu bị rỗng
       (xem code trong khối `if trans_id:` bên dưới).
    2. **VẪN CHƯA tự động hoá được dù đã sửa #1** — sau khi mọi field đều đúng (đã xác nhận bằng
       screenshot: `userFrom` đúng giá trị, không còn field nào báo lỗi validate), bấm "Tạo mới"
       khiến modal ĐÓNG NGAY (~100ms) mà KHÔNG có request POST nào được gửi đi (đã log toàn bộ
       network requests + console + page errors — không có gì bất thường xuất hiện, chỉ vài GET
       lặp lại giống lúc mở modal mới), KHÔNG toast lỗi, KHÔNG dialog xác nhận, và xác nhận qua
       search list KHÔNG có ticket nào được tạo với TransID này. Nguyên nhân gốc CHƯA XÁC ĐỊNH
       ĐƯỢC (có thể là bug CS Tool riêng với luồng TransID thật, hoặc 1 điều kiện/field ẩn khác
       chưa phát hiện) — cần điều tra thêm trước khi TC-02 pass được với TransID thật. Xem
       `REGRESSION_CASES["money-recovery"]` TC-02 trong `app.py` cho chi tiết đầy đủ.

    Nút submit thật tên "Tạo mới" (khác nút "Tạo yêu cầu" mở modal — dùng exact=True để không
    nhầm, học từ bug thật gặp ở browser_freeze.py với nút "Tạo")."""
    await _session.ensure_ready()
    page = _session.page

    async def _do_create():
        nonlocal user_id
        await _ensure_logged_in(page)

        await page.get_by_role("button", name="Tạo yêu cầu", exact=True).click()
        await page.wait_for_timeout(1000)

        # Verify DOM thật 2026-09-14: "Loại yêu cầu" (requestType) chỉ ENABLE sau khi "Nguồn
        # tiền cần thu hồi" (sourceType) đã được chọn — trước khi sourceType có field mới này,
        # requestType chọn được ngay; giờ requestType hiện disabled (mờ, "ant-select-disabled")
        # cho tới khi sourceType có giá trị. Live-verify: gọi requestType trước khi sourceType
        # timeout đúng ở bước này (dropdown không mở vì input bị disabled) — phải chọn
        # sourceType TRƯỚC requestType, khác thứ tự field hiển thị trên UI (sourceType nằm bên
        # trái, requestType bên phải, cùng 1 dòng).
        await _select_by_text(page, _field_id("sourceType"), money_source)
        await _select_by_index(page, _field_id("requestType"), request_type_index)
        await _select_by_text(page, _field_id("createdByDepartment"), department)
        if issue_by:
            # "Phòng ban / Merchant / Bank gây lỗi" (issueBy) — chỉ BẮT BUỘC ở 1 số Loại yêu cầu
            # (verify thật: request_type_index=5, RecallType 6 "Thu hồi tiền theo yêu cầu của cơ
            # quan có thẩm quyền"), field ẩn/optional ở các Loại yêu cầu khác nên chỉ chọn khi
            # caller thật sự truyền issue_by — không tự đoán khi nào field này bắt buộc.
            await _select_by_text(page, _field_id("issueBy"), issue_by)
        # QE 18/11: loại 2 (chuyển nhầm tiền) lấy User ID cần thu hồi + Số tiền từ TransID nên chỉ
        # điền TransID, KHÔNG điền user (user_id=None) — userFrom/amount bị khoá tới khi tra được.
        if user_id is not None:
            await page.locator(f'[id="{_field_id("userFrom")}"]').fill(str(user_id))
            await page.locator('[id="amount"]').fill(str(amount))

        auto_filled_reason = None
        trans_id_field_disabled = None
        if trans_id:
            trans_id_field = page.get_by_placeholder("Nhập TransID")
            trans_id_field_disabled = await trans_id_field.is_disabled()
            if trans_id_field_disabled:
                # Live-verify 2026-09-15 (PRD "[CXM][Recall] Phase 2", pageId 316882385) confirms
                # TransID is now ENABLED for every Loại yêu cầu tried (index 0, 3, 8) — the old
                # 2026-07-31/2026-09-10 assumptions that it was disabled by default, or enabled
                # only for RecallType 9 "Người dùng chuyển nhầm", are both superseded. This branch
                # is kept purely as a defensive safety net in case CS Tool regresses/reintroduces
                # a disabled state for some future Loại yêu cầu — not because disabled is expected
                # today. Don't fight a disabled field with fill() (it would just timeout); skip
                # and let the caller see `trans_id_field_disabled=True` in the result instead.
                pass
            else:
                await trans_id_field.fill(str(trans_id))
                await page.keyboard.press("Tab")
                await page.wait_for_timeout(500)
                auto_filled_reason = (await page.locator(f'[id="{_field_id("reason")}"]').input_value()).strip()
                # Live-verify 2026-09-16: nhập 1 TransID THẬT (khớp giao dịch có sẵn trong ES —
                # hiện link "Xem chi tiết giao dịch với transID ...", khác hẳn TransID giả trước
                # đó không có lookup thật) khiến CS Tool RESET "User ID cần thu hồi" (userFrom) về
                # RỖNG (báo lỗi "Please enter User ID cần thu hồi" khi submit) — có lẽ do lookup
                # giao dịch thật kích hoạt logic riêng của form. userFrom đã điền ở dòng trên
                # (trước khi biết trans_id có phải giao dịch thật hay không) nên phải kiểm tra lại
                # và điền lại nếu bị reset, không phụ thuộc thứ tự field khai báo trên UI.
                user_from_field = page.locator(f'[id="{_field_id("userFrom")}"]')
                if user_id is None:
                    await page.wait_for_timeout(1500)  # chờ lookup TransID điền User ID
                    user_id = (await user_from_field.input_value()).strip() or None
                    if not user_id:
                        raise BrowserRecoveryError(
                            f"TransID {trans_id} không điền được User ID cần thu hồi (không phải "
                            "giao dịch chuyển tiền thu hồi được) — kiểm tra TransID")
                elif (await user_from_field.input_value()).strip() != str(user_id):
                    await user_from_field.fill(str(user_id))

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
            # Đính chính 2026-09-16 (theo yêu cầu người vận hành, live-verify sống): "Mô tả chi
            # tiết giao dịch" LUÔN có sẵn default text thật hiển thị dù TransID để trống (vd
            # "Zalopay xử lý giao dịch lỗi từ giao dịch" — mẫu theo Loại yêu cầu, khác theo từng
            # RecallType, xem PRD "[CXM][Recall] Phase 2" mục default description table) — KHÔNG
            # rỗng như giả định ban đầu. Không còn tự điền đè lên giá trị mặc định này nữa (người
            # vận hành muốn giữ nguyên, không sửa) — chỉ điền fallback nếu field THẬT SỰ còn rỗng
            # (an toàn, chưa gặp trường hợp này nhưng phòng hờ field trống chặn submit).
            reason_field = page.locator(f'[id="{_field_id("reason")}"]')
            if not (await reason_field.input_value()).strip():
                await reason_field.fill(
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
            "money_source": money_source,
            "issue_by": issue_by,
            "response": data,
        }

    try:
        async with browser_trace.traced_action(
            _session.context, name="recovery-create_request",
            debug_path=APP_DIR / "_debug_recovery_trace.zip",
        ):
            return await asyncio.wait_for(_do_create(), timeout=CREATE_REQUEST_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = APP_DIR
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
        debug_dir = APP_DIR
        try:
            await page.screenshot(path=str(debug_dir / "_debug_recovery.png"), full_page=True)
            (debug_dir / "_debug_recovery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserRecoveryError(f"Lỗi khi tạo yêu cầu thu hồi qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()


async def create_bulk(reason=DEFAULT_DESCRIPTION):
    """Mở/điều khiển cửa sổ thật, tạo yêu cầu thu hồi HÀNG LOẠT qua modal "Tạo thu hồi hàng
    loạt": bấm nút toolbar "Tạo yêu cầu hàng loạt" (KHÁC "Tạo hàng loạt" — nút submit trong modal,
    tên đảo ngược với freeze-balance's cặp "Tạo hàng loạt"(toolbar)/"Tạo"(submit)) → đọc `Bulk Id`
    tự sinh (dạng `UFB_<timestamp>`, readonly) → `set_input_files()` thẳng file CỐ ĐỊNH
    `MONEY_RECOVERY_BULK_TEST_FILE` vào input thật `create-bulk-request_requestDataFile` (id thật,
    verify DOM 2026-09-04; KHÔNG cần bấm nút "Chọn để tải lên" trước, set thẳng vào input ẩn vẫn
    kích hoạt đúng onChange của antd Upload) → điền `reason` vào textarea BẮT BUỘC
    `create-bulk-request_reason` (field "Lý do" — CHỈ có ở modal bulk, KHÔNG có ở modal đơn lẻ) →
    bấm nút "Tạo hàng loạt" (scope trong `modal`, `exact=True` — phân biệt với nút toolbar "Tạo
    yêu cầu hàng loạt" mở modal, tuy 2 tên không trùng substring nhưng vẫn áp dụng exact=True theo
    đúng bug pattern đã gặp ở `create_request()`/`create_ticket()`/freeze-balance's `create_bulk()`
    để an toàn).

    Đính chính 2026-09-15 (theo yêu cầu người vận hành, cùng lý do đã áp dụng cho
    browser_freeze.py's create_bulk() ngày 2026-09-11): cách cũ (tải template thật qua
    `page.expect_download()`, đọc cột bằng `openpyxl.load_workbook()`, tự điền dữ liệu test rồi
    ghi lại file, upload file đã điền) gặp GIỚI HẠN ĐÃ BIẾT — request thật `POST
    .../recover-money/bulk-requests:create` luôn trả HTTP 500 "Failed to upload evidence files" ở
    môi trường QC (live-verify 2026-09-04, thử cả file gốc không sửa, file đã điền test data,
    có/không đính kèm chứng từ ở modal — cả 3 biến thể đều lỗi giống hệt nhau, xem
    `REGRESSION_CASES["money-recovery"]` TC-03 trong `app.py`). Nghi ngờ CÙNG nguyên nhân đã xác
    nhận ở freeze-balance: `openpyxl` re-save làm hỏng metadata/format nội bộ mà backend validate
    chặt. Từ giờ hàm này KHÔNG còn tải template/đọc cột/tự điền dữ liệu nữa — chỉ upload thẳng
    file cố định (`MONEY_RECOVERY_BULK_TEST_FILE`, mặc định `~/Downloads/filetest_Thu hồi hàng
    loạt.xlsx`, người vận hành tự chuẩn bị sẵn data trong file). Tham số `rows` (trước đây dùng để
    điền template) đã bị XOÁ khỏi signature vì không còn cần thiết — **CHƯA verify sống lại với
    cách upload mới**, xem `REGRESSION_CASES["money-recovery"]` TC-03 (`test_steps` status
    `"pending"`).

    QUAN TRỌNG — kết quả submit THẬT (khi verify lại): request `POST
    .../recover-money/bulk-requests:create` bắt được qua `page.expect_response()` — xem
    `docs/features/money_recovery.md` mục B (đoạn "Verify qua browser automation thật") và
    `REGRESSION_CASES["money-recovery"]` TC-03 trong `app.py` cho kết quả HTTP/status thật đã ghi
    nhận, KHÔNG fabricate "pass" nếu response thật báo lỗi.

    Bọc toàn bộ trong `asyncio.wait_for(..., timeout=CREATE_REQUEST_TIMEOUT_S)` giống
    `create_request()`."""
    await _session.ensure_ready()
    page = _session.page

    async def _do_create_bulk():
        await _ensure_logged_in(page)

        upload_path = Path(MONEY_RECOVERY_BULK_TEST_FILE).expanduser()
        if not upload_path.exists():
            raise BrowserRecoveryError(
                f"Không tìm thấy file test cố định để upload: {upload_path} — kiểm tra lại biến "
                "môi trường MONEY_RECOVERY_BULK_TEST_FILE hoặc đặt file đúng vị trí mặc định."
            )

        await page.get_by_role("button", name="Tạo yêu cầu hàng loạt", exact=True).click()
        await page.wait_for_timeout(800)

        modal = page.locator(".ant-modal-content", has_text="Tạo thu hồi hàng loạt")

        bulk_id_field = modal.locator('[id="create-bulk-request_bulkId"]')
        bulk_id = (await bulk_id_field.input_value()).strip() if await bulk_id_field.count() else None

        upload_input = modal.locator('[id="create-bulk-request_requestDataFile"]')
        await upload_input.set_input_files(str(upload_path))
        await page.wait_for_timeout(1200)

        reason_field = modal.locator('[id="create-bulk-request_reason"]')
        await reason_field.fill(reason)

        submit_btn = modal.get_by_role("button", name="Tạo hàng loạt", exact=True)
        await submit_btn.wait_for(state="visible", timeout=10000)

        async with page.expect_response(
            lambda r: "bulk-requests" in r.url and r.request.method == "POST",
            timeout=20000,
        ) as create_resp_info:
            await submit_btn.click()
        create_resp = await create_resp_info.value
        try:
            create_body = await create_resp.json()
        except Exception:
            create_body = await create_resp.text()
        if not create_resp.ok:
            raise BrowserRecoveryError(
                f"API tạo bulk thu hồi trả lỗi: HTTP {create_resp.status}: {create_body}"
            )

        await page.wait_for_timeout(1000)
        await _session.save_state()

        return {
            "bulk_id": bulk_id,
            "upload_file_path": str(upload_path),
            "upload_response": create_body,
        }

    try:
        async with browser_trace.traced_action(
            _session.context, name="recovery-create_bulk",
            debug_path=APP_DIR / "_debug_recovery_bulk_trace.zip",
        ):
            return await asyncio.wait_for(_do_create_bulk(), timeout=CREATE_REQUEST_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = APP_DIR
        try:
            await page.screenshot(path=str(debug_dir / "_debug_recovery.png"), full_page=True)
            (debug_dir / "_debug_recovery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserRecoveryError(
            f"Timeout sau {CREATE_REQUEST_TIMEOUT_S}s khi tạo bulk thu hồi."
        ) from e
    except BrowserRecoveryError:
        raise
    except Exception as e:
        debug_dir = APP_DIR
        try:
            await page.screenshot(path=str(debug_dir / "_debug_recovery.png"), full_page=True)
            (debug_dir / "_debug_recovery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserRecoveryError(f"Lỗi khi tạo bulk thu hồi qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()


async def search_and_export(user_id):
    """Mở/điều khiển cửa sổ thật ở trang danh sách "Yêu cầu thu hồi tiền": điền ô "User ID cần
    thu hồi" bằng `user_id` → bấm "Search" → đọc số dòng kết quả trong bảng → bấm "DOWNLOAD
    REPORT" → chọn định dạng "Excel" trong dropdown mở ra → bắt file tải về qua
    `page.expect_download()`, verify file > 0 byte.

    Field/nút thật (verify DOM sống 2026-09-04, đúng như brief đoán ở 2 điểm — KHÁC freeze-balance
    ở 1 điểm quan trọng thứ 3):
    - Ô "User ID cần thu hồi" dùng `page.get_by_placeholder("Nhập user id cần thu hồi")` — verify
      sống: count=1, KHÔNG bị strict-mode violation như trang freeze-balance (trang đó có 1
      combobox ẩn khác cùng chứa substring placeholder). Trang money-recovery này không có field
      ẩn nào trùng, nên placeholder locator dùng thẳng được, không cần đổi sang id như freeze.
    - Nút "Search": `get_by_role("button", name="Search", exact=True)` KHÔNG khớp (0 phần tử) dù
      `inner_text()` của nút đúng là "Search" — text thật trong DOM bọc bởi non-breaking space
      (`&nbsp;Search&nbsp;`), khiến accessible name tính ra khác chuỗi "Search" thuần nên
      exact=True thất bại. Verify sống: `exact=False` khớp ĐÚNG 1 phần tử trong toàn bộ 14 button
      trên trang (không nhầm nút nào khác chứa substring "search").
    - Nút "DOWNLOAD REPORT" — ĐIỂM KHÁC QUAN TRỌNG so với freeze-balance's "Export" (khác brief mô
      tả đơn giản là "1 click tải file ngay"): đây KHÔNG PHẢI nút tải trực tiếp. Click nút này chỉ
      MỞ 1 dropdown menu antd với 2 lựa chọn định dạng ("Excel"/"PDF") — verify sống: click xong
      chờ `page.expect_download(timeout=10000)` TIMEOUT (không có download nào bắt đầu) cho tới khi
      click tiếp vào menu item "Excel" (`get_by_role("menuitem", name="Excel", exact=False)`, xác
      nhận count=1) thì download mới thật sự trigger (`RecallTicketsReport_Part1.xlsx`, 29192
      bytes verify sống với `OUTAPP_TICKET_TEST_USER_ID` đã có 10 yêu cầu thu hồi từ các TC trước
      đó). Mũi tên dropdown cạnh nút không phải icon trang trí của 1 nút đơn — toàn bộ
      "DOWNLOAD REPORT" + mũi tên nằm trong CÙNG 1 `<button>`, bọc trong `<a class=
      "ant-dropdown-trigger">` — click bất kỳ đâu trên nút đều mở menu, không có phần "click ngay
      để tải" tách riêng như brief cảnh báo cần xác nhận.
    - Đếm số dòng bằng `.ant-table-row` (giống freeze-balance) — verify sống: 10 dòng với
      `limit=10` mặc định trên URL request thật (`GET .../recover-money/requests:read?...`).

    Bọc toàn bộ trong `asyncio.wait_for(..., timeout=CREATE_REQUEST_TIMEOUT_S)` giống các hàm khác
    trong module này."""
    await _session.ensure_ready()
    page = _session.page

    async def _do_search_and_export():
        await _ensure_logged_in(page)

        search_field = page.get_by_placeholder("Nhập user id cần thu hồi")
        await search_field.fill(str(user_id))

        search_btn = page.get_by_role("button", name="Search", exact=False)
        async with page.expect_response(
            lambda r: "recover-money/requests:read" in r.url and r.request.method == "GET",
            timeout=20000,
        ):
            await search_btn.click()
        await page.wait_for_timeout(500)

        rows = page.locator(".ant-table-row")
        row_count = await rows.count()

        download_btn = page.get_by_role("button", name="DOWNLOAD REPORT", exact=False)
        await download_btn.click()
        await page.wait_for_timeout(400)

        excel_item = page.get_by_role("menuitem", name="Excel", exact=False)
        async with page.expect_download() as download_info:
            await excel_item.click()
        download = await download_info.value
        export_path = Path(tempfile.gettempdir()) / f"recovery_export_{os.getpid()}.xlsx"
        await download.save_as(str(export_path))
        export_file_size = export_path.stat().st_size

        return {
            "row_count": row_count,
            "export_file_size": export_file_size,
        }

    try:
        async with browser_trace.traced_action(
            _session.context, name="recovery-search_and_export",
            debug_path=APP_DIR / "_debug_recovery_export_trace.zip",
        ):
            return await asyncio.wait_for(_do_search_and_export(), timeout=CREATE_REQUEST_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = APP_DIR
        try:
            await page.screenshot(path=str(debug_dir / "_debug_recovery.png"), full_page=True)
            (debug_dir / "_debug_recovery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserRecoveryError(
            f"Timeout sau {CREATE_REQUEST_TIMEOUT_S}s khi search/export."
        ) from e
    except BrowserRecoveryError:
        raise
    except Exception as e:
        debug_dir = APP_DIR
        try:
            await page.screenshot(path=str(debug_dir / "_debug_recovery.png"), full_page=True)
            (debug_dir / "_debug_recovery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserRecoveryError(f"Lỗi khi search/export qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()
