"""Thao tác Playwright dùng chung trên màn "Thu hồi" (Phong toả & Thu hồi > Thu hồi) cho regression
TC-MR (regression_recovery.py). Cùng kỹ thuật freeze_form.py: tìm field theo NHÃN của form item
antd (không theo id tự sinh), panel dropdown loại trừ `-hidden`, nút bấm `exact=True`. Selector
dò sống ở Task 3 của plan Đợt 1 — xem mục "Verify Đợt 1 — dò DOM sống (Task 3)" trong spec.
Field id đã biết từ browser_recovery.py: `Tạo yêu cầu_sourceType/requestType/createdByDepartment/
issueBy/userFrom/files/reason`, `amount`."""

import asyncio
import re

from playwright.async_api import TimeoutError as PlaywrightTimeout

from automation import browser_recovery as brsvc

MODAL = ".ant-modal-wrap:not([style*='display: none']) .ant-modal"
OPEN_DROPDOWN = ".ant-select-dropdown:not(.ant-select-dropdown-hidden)"
NOTICE = ".ant-notification-notice, .ant-message-notice"
# Verify sống 05/10: mọi API của form/danh sách nằm dưới
# https://qc-support.zalopay.vn/v1/cxm/collection/api/cxm-transaction/recover-money/...
API_MARK = "recover-money"
CREATE_MARK = "requests:create"
USER_READ_MARK = "users:read"
TRANS_READ_MARK = "trans-info:read"
FREEZE_TICKETS_MARK = "unfreeze-balance-tickets:read"
LIST_READ_MARK = "recover-money/requests:read"
LABELS = {
    "creator": "Người tạo yêu cầu", "requestDate": "Ngày yêu cầu",
    "source": "Nguồn tiền cần thu hồi", "type": "Loại yêu cầu",
    "department": "Bộ phận tạo yêu cầu", "issueBy": "Phòng ban / Merchant / Bank gây lỗi",
    "userFrom": "User ID cần thu hồi", "receiver": "User ID nhận tiền", "transId": "TransID",
    "transDate": "Ngày giao dịch", "amount": "Số tiền thu hồi", "recovered": "Số tiền đã thu hồi",
    "remaining": "Số tiền còn lại", "attachment": "Chứng từ đính kèm",
    "reason": "Mô tả chi tiết giao dịch", "eform": "Số eform", "note": "Mô tả",
}
SELECTS = {"source", "type", "department", "issueBy"}
# Verify sống 05/10: "Bộ phận tạo yêu cầu" và "Phòng ban / Merchant / Bank gây lỗi" là antd
# AutoComplete (`ant-select-auto-complete`, input gõ được), KHÔNG phải Select thường: giá trị nằm
# trong ô input (không có `.ant-select-selection-item`), chọn option thì ô nhận MÃ ("BC", "WALLET")
# chứ không phải cả nhãn "BC - Bộ phận KT Kết nối Ngân hàng", danh sách option bị LỌC theo chữ
# đang có trong ô, và Escape XOÁ chữ trong ô.
AUTOCOMPLETES = {"department", "issueBy"}
FREEZE_TOGGLE = "Mở phong tỏa khi thu hồi"


def modal(page):
    return page.locator(MODAL).last


def form_item(page, key):
    label = page.locator(f'label:text-is("{LABELS[key]}")')
    return modal(page).locator(".ant-form-item").filter(has=label).first


def control(page, key):
    item = form_item(page, key)
    if key in SELECTS:
        return item.locator(".ant-select").first
    if key == "attachment":
        return item.locator('input[type="file"]').first
    return item.locator("input, textarea").first


async def blur(page):
    await page.keyboard.press("Tab")
    await page.wait_for_timeout(400)


async def open_create_form(page):
    await brsvc._ensure_logged_in(page)
    await page.get_by_role("button", name="Tạo yêu cầu", exact=True).click()
    await modal(page).locator(".ant-modal-title").wait_for(state="visible", timeout=10000)
    await wait_defaults(page)


async def wait_defaults(page, timeout_ms=10000):
    """Chờ form điền xong giá trị mặc định. Verify sống 05/10 (Task 4): ngay khi modal hiện, Người
    tạo yêu cầu và User ID nhận tiền còn trống, dòng "Qtran - ..." dưới User ID nhận tiền hiện sau
    lời gọi users:read của ví nhận. Hết giờ thì thôi (không raise) để case đọc và báo đúng cái
    form đang hiện."""
    for _ in range(max(1, timeout_ms // 250)):
        try:
            if (await value(page, "creator") and await value(page, "receiver")
                    and await help_lines(page, "receiver")):
                return
        except Exception:
            pass
        await page.wait_for_timeout(250)


async def modal_open(page):
    return await page.locator(MODAL).count() > 0 and await modal(page).is_visible()


async def close_form(page):
    if not await modal_open(page):
        return
    try:
        await modal(page).locator(".ant-modal-close").click(timeout=3000)
        await page.locator(MODAL).first.wait_for(state="hidden", timeout=5000)
    except Exception:
        await page.keyboard.press("Escape")


async def cancel(page):
    await modal(page).get_by_role("button", name=re.compile(r"^\s*Hu[ỷỷ]\s*$")).click()
    await page.wait_for_timeout(500)


async def reset(page):
    await modal(page).get_by_role("button", name="Reset", exact=True).click()
    await page.wait_for_timeout(500)


async def modal_title(page):
    return (await modal(page).locator(".ant-modal-title").inner_text()).strip()


async def modal_buttons(page):
    # Verify sống 05/10: Huỷ / Reset / Tạo mới nằm ở .ant-modal-footer; ".ant-form button" kéo
    # thêm nút "Click to Upload" của ô Chứng từ — không phải nút thao tác của modal.
    texts = await modal(page).locator(".ant-modal-footer button").all_inner_texts()
    return [" ".join(t.split()) for t in texts if t.strip()]


async def required_labels(page):
    texts = await modal(page).locator("label.ant-form-item-required").all_inner_texts()
    return [t.strip() for t in texts]


async def value(page, key):
    if key == "attachment":  # input file không giữ tên — đọc danh sách file antd Upload
        names = await form_item(page, key).locator(".ant-upload-list-item-name, .ant-upload-list-item").all_inner_texts()
        return ", ".join(dict.fromkeys(n.strip() for n in names if n.strip()))
    if key in AUTOCOMPLETES:
        return (await form_item(page, key).locator("input").first.input_value()).strip()
    if key in SELECTS:
        item = form_item(page, key).locator(".ant-select-selection-item")
        return (await item.first.inner_text()).strip() if await item.count() else ""
    return (await control(page, key).input_value()).strip()


async def placeholder(page, key):
    # AUTOCOMPLETES không cần nhánh riêng: verify sống 05/10, ô rỗng vẫn render
    # `.ant-select-selection-placeholder` ("Nhập bộ phận", "Nhập phòng ban") như select thường.
    if key in SELECTS:
        ph = form_item(page, key).locator(".ant-select-selection-placeholder")
        return (await ph.first.inner_text()).strip() if await ph.count() else ""
    return (await control(page, key).get_attribute("placeholder") or "").strip()


async def is_locked(page, key):
    if key in SELECTS:
        cls = await control(page, key).get_attribute("class") or ""
        return "ant-select-disabled" in cls
    c = control(page, key)
    return await c.is_disabled() or (await c.get_attribute("readonly")) is not None


async def _close_dropdown(page):
    """Đóng dropdown đang mở bằng Escape — CHỈ khi có dropdown mở. Verify sống 05/10: Escape khi
    không có dropdown nào mở (vd bấm vào select đang khoá) ĐÓNG LUÔN modal "Tạo yêu cầu thu hồi
    tiền"; Escape khi dropdown đang mở chỉ đóng dropdown, modal giữ nguyên."""
    if await page.locator(OPEN_DROPDOWN).count():
        # Escape xoá chữ trong ô AutoComplete (Bộ phận / Phòng ban) — đóng bằng cách bấm ra ngoài
        # (tiêu đề modal) trước, chỉ dùng Escape nếu dropdown vẫn mở (select thường).
        await modal(page).locator(".ant-modal-title").click()
        await page.wait_for_timeout(300)
    if await page.locator(OPEN_DROPDOWN).count():
        await page.keyboard.press("Escape")
        await page.wait_for_timeout(200)


async def dropdown_opens(page, key):
    await control(page, key).click(force=True)
    await page.wait_for_timeout(600)
    opened = await page.locator(OPEN_DROPDOWN).count() > 0
    await _close_dropdown(page)
    return opened


async def _open_list(page, key):
    """Mở danh sách option của field, trả giá trị ô trước khi mở. Ô AutoComplete (AUTOCOMPLETES)
    lọc option theo chữ đang có trong ô (verify sống 05/10: ô "BC" chỉ còn 1 option) nên được
    XOÁ chữ trước để thấy đủ danh sách; select thường chỉ cần bấm, giá trị trả "" (không đổi)."""
    if key in AUTOCOMPLETES:
        inp = form_item(page, key).locator("input").first
        previous = (await inp.input_value()).strip()
        await inp.click()
        await inp.select_text()
        await page.keyboard.press("Backspace")
        return previous
    await control(page, key).click(force=True)
    return ""


async def _restore_autocomplete(page, key, previous):
    """Gõ lại giá trị cũ vào ô AutoComplete sau khi đã xoá để liệt kê option — giá trị AutoComplete
    chính là chữ trong ô (chọn option cũng chỉ ghi mã, vd "BC"), nên gõ lại = giá trị như trước.
    Đóng dropdown bằng bấm tiêu đề modal (Escape sẽ xoá ô)."""
    if key not in AUTOCOMPLETES or not previous:
        return
    await form_item(page, key).locator("input").first.fill(previous)
    await page.wait_for_timeout(300)
    await _close_dropdown(page)


async def _collect_options(page):
    """Đọc mọi option của dropdown đang mở theo thứ tự — list ảo antd chỉ render ~8 dòng nên cuộn
    `.rc-virtual-list-holder` (từ đầu: antd mở lại list ở vị trí option đang chọn) tới khi không
    thấy option mới."""
    await page.wait_for_timeout(500)
    seen = []
    holder = page.locator(f"{OPEN_DROPDOWN} .rc-virtual-list-holder")
    if await holder.count():
        await holder.first.evaluate("e => e.scrollTop = 0")
        await page.wait_for_timeout(200)
    for _ in range(30):
        texts = await page.locator(f"{OPEN_DROPDOWN} .ant-select-item-option-content").all_inner_texts()
        new = [t.strip() for t in texts if t.strip() not in seen]
        seen += new
        if not new or not await holder.count():
            break
        await holder.first.evaluate("e => e.scrollTop += 160")
        await page.wait_for_timeout(200)
    return seen


async def dropdown_options(page, key):
    """Toàn bộ option theo thứ tự. Ô AutoComplete (Bộ phận / Phòng ban gây lỗi) được xoá chữ để
    danh sách không bị lọc, rồi GÕ LẠI giá trị cũ — gọi hàm này không làm đổi giá trị field."""
    previous = await _open_list(page, key)
    try:
        options = await _collect_options(page)
        await _close_dropdown(page)
    finally:
        await _restore_autocomplete(page, key, previous)
    return options


async def select_text(page, key, text):
    """Chọn option có nhãn đúng `text`. Ô AutoComplete (AUTOCOMPLETES) được xoá chữ cũ trước để
    danh sách không bị lọc (_open_list); sau khi chọn, value() của ô đó là MÃ phần trước " - "
    của nhãn."""
    await _open_list(page, key)
    holder = page.locator(f"{OPEN_DROPDOWN} .rc-virtual-list-holder")
    option = page.locator(f"{OPEN_DROPDOWN} .ant-select-item-option-content").filter(
        has_text=re.compile("^" + re.escape(text) + "$"))
    await page.wait_for_timeout(400)
    if await holder.count():
        await holder.first.evaluate("e => e.scrollTop = 0")
        await page.wait_for_timeout(200)
    for _ in range(30):
        if await option.count() and await option.first.is_visible():
            break
        if not await holder.count():
            break
        await holder.first.evaluate("e => e.scrollTop += 160")
        await page.wait_for_timeout(200)
    # Verify Task 8 (2026-10-05, TC-MR-059 lần chạy 1): click force=True bấm thẳng toạ độ nên khi
    # list còn đang mở/cuộn, cú bấm rơi xuống mask ngoài modal → modal "Tạo yêu cầu thu hồi tiền"
    # đóng im lặng, bước sau timeout. Bấm thường trước (Playwright chờ option ổn định và đúng là
    # phần tử nhận click), chỉ force khi bấm thường không được.
    try:
        await option.first.click(timeout=5000)
    except PlaywrightTimeout:
        await option.first.click(force=True, timeout=10000)
    await page.wait_for_timeout(400)
    if not await page.locator(MODAL).count():
        raise RuntimeError(f'Modal tạo yêu cầu đã đóng sau khi chọn "{text}" ở {LABELS.get(key, key)}')


async def fill(page, key, text):
    c = control(page, key)
    await c.fill("")
    await c.fill(str(text))
    await blur(page)


async def type_into(page, key, text):
    """Gõ từng phím như người dùng; trả giá trị ô sau mỗi phím (biết ký tự nào bị FE chặn). Bấm lại
    vào ô + End nếu ô render lại và mất focus (gặp ở ô Số tiền màn Phong toả)."""
    c = control(page, key)
    await c.click()
    await c.select_text()
    await page.keyboard.press("Backspace")
    seen = []
    for ch in text:
        if not await c.evaluate("e => document.activeElement === e"):
            await c.click()
            await page.keyboard.press("End")
        await page.keyboard.type(ch)
        seen.append(await c.input_value())
    return seen


async def paste(page, key, text):
    c = control(page, key)
    await c.click()
    await c.select_text()
    await page.keyboard.insert_text(text)
    await blur(page)


FIELD_ERROR = '.ant-form-item-explain-error, .ant-form-item-control-input-content span[style*="color: red"]'


async def field_error(page, key):
    """Lỗi dưới field. Verify sống 05/10: lỗi validate antd ("Please enter ...") ở
    `.ant-form-item-explain-error`; riêng lỗi tra cứu TransID ("TransID phải là số nguyên dương",
    "Đã xảy ra lỗi khi lấy thông tin giao dịch: ...") là `<span style="color: red">` tự vẽ nằm
    NGAY trong `.ant-form-item-control-input-content`, cạnh input."""
    texts = await form_item(page, key).locator(FIELD_ERROR).all_inner_texts()
    return " ".join(t.strip() for t in texts if t.strip())


_HELP_JS = """item => {
    const lines = [];
    const norm = ln => ln.replace(/\\s+/g, ' ').trim();
    const push = el => {
        if (!el) return;
        // innerText của node tách khỏi DOM (cloneNode) không xuống dòng ở <br> — đọc node thật
        // rồi bỏ các dòng thuộc checkbox / lỗi.
        const skip = new Set([...el.querySelectorAll('.ant-checkbox-wrapper, .ant-form-item-explain-error')]
            .flatMap(x => x.innerText.split('\\n').map(norm)));
        for (const ln of el.innerText.split('\\n')) {
            const t = norm(ln);
            if (t && !skip.has(t)) lines.push(t);
        }
    };
    item.querySelectorAll('.ant-form-item-extra, .ant-form-item-explain:not(:has(.ant-form-item-explain-error))')
        .forEach(push);
    const col = item.parentElement.closest('.ant-col');
    const row = col && col.parentElement;
    if (!row) return lines;
    const idx = [...row.children].indexOf(col);
    for (let n = row.nextElementSibling; n; n = n.nextElementSibling) {
        if (n.querySelector('.ant-form-item')) break;
        if (n.classList.contains('ant-row')) push(n.children[idx]);
    }
    return lines;
}"""


async def help_lines(page, key):
    """Dòng chữ hiển thị dưới control (vd "Trang Trang - 84388838362", "Số dư ví: 213,456"), không
    gồm lỗi validate, checkbox và giá trị của chính control.

    Verify sống 05/10: các dòng này KHÔNG nằm trong `.ant-form-item` mà ở 1 `.ant-row` riêng
    (không chứa form item) ngay sau hàng của field, cùng vị trí cột (cột trái = User ID cần thu
    hồi, cột phải = User ID nhận tiền "Qtran - 84983692452"); số tiền bọc `&nbsp;` nên gộp khoảng
    trắng. Checkbox "Mở phong tỏa khi thu hồi" cũng nằm trong cột đó — đọc riêng qua
    freeze_toggle_state()/freeze_ticket_options()."""
    return await form_item(page, key).evaluate(_HELP_JS)


async def fill_user(page, user_id):
    api = None
    try:
        # Verify sống 05/10: form cũng gọi users:read cho User ID nhận tiền (user_id=181203000001502)
        # — lọc đúng user_id vừa nhập để không đọc nhầm response của ví nhận.
        async with page.expect_response(
                lambda r: USER_READ_MARK in r.url and f"user_id={user_id}" in r.url, timeout=10000) as info:
            await fill(page, "userFrom", user_id)
        try:
            api = await (await info.value).json()
        except Exception:
            api = None
    except Exception:
        pass  # không có lời gọi (vd ô rỗng) — đọc những gì form hiện
    await page.wait_for_timeout(800)
    return {"lines": await help_lines(page, "userFrom"), "api": api}


async def fill_trans_id(page, text):
    """Điền TransID + Tab. Verify sống 05/10 (GET `.../recover-money/trans-info:read?trans_id=..
    &info_type=4`, chỉ gọi khi ô là số): "abc" → 0 lookup, lỗi "TransID phải là số nguyên dương";
    "123456789" → 1 lookup (body `return_code -102`), lỗi "Đã xảy ra lỗi khi lấy thông tin giao
    dịch: Transaction with transID= 123456789 does not exist" VÀ vẫn hiện link "Xem chi tiết giao
    dịch với transID 123456789"; "260818000001295" → 1 lookup, lỗi "Giao dịch này không thể thực
    hiện thu hồi", link, xoá User ID cần thu hồi, User ID nhận tiền = 250505000000976, Số tiền
    10,000, Số tiền đã thu hồi 10000, Ngày giao dịch 2026-08-18 13:53:08 (khoá) — BUG-MR-05.
    Ô rỗng → 0 lookup, không lỗi."""
    lookups = []

    def on_request(req):
        if TRANS_READ_MARK in req.url:
            lookups.append(req.url)
    page.on("request", on_request)
    try:
        await fill(page, "transId", text)
        await page.wait_for_timeout(1500)
    finally:
        page.remove_listener("request", on_request)
    link = modal(page).get_by_text(re.compile(r"Xem chi tiết giao dịch với transID"))
    link_text = (await link.first.inner_text()).strip() if await link.count() else ""
    return {"lookups": len(lookups), "error": await field_error(page, "transId"), "link": link_text}


def _freeze_toggle(page):
    return modal(page).locator(".ant-checkbox-wrapper").filter(has_text=FREEZE_TOGGLE).first


async def freeze_toggle_state(page):
    w = _freeze_toggle(page)
    if not await w.count():
        return {"present": False, "checked": False, "disabled": False}
    cls = await w.get_attribute("class") or ""
    return {"present": True, "checked": "ant-checkbox-wrapper-checked" in cls,
            "disabled": "ant-checkbox-wrapper-disabled" in cls}


async def set_freeze_toggle(page, checked):
    state = await freeze_toggle_state(page)
    if state["present"] and not state["disabled"] and state["checked"] != checked:
        if checked:
            try:
                async with page.expect_response(lambda r: FREEZE_TICKETS_MARK in r.url, timeout=10000):
                    await _freeze_toggle(page).click()
            except Exception:
                pass
        else:
            await _freeze_toggle(page).click()
        await page.wait_for_timeout(600)


async def freeze_ticket_options(page):
    """Ticket phong toả hiện sau khi tick "Mở phong tỏa khi thu hồi" — verify sống 05/10: 1
    `.ant-checkbox-group` dọc ngay dưới checkbox, mỗi item "{Request ID} - {số tiền}" (vd
    "26100409552405910000 - 1,111"), input value = Request ID."""
    out = []
    boxes = modal(page).locator(".ant-checkbox-group .ant-checkbox-wrapper")
    for i in range(await boxes.count()):
        b = boxes.nth(i)
        cls = await b.get_attribute("class") or ""
        out.append({"text": " ".join((await b.inner_text()).split()),
                    "checked": "ant-checkbox-wrapper-checked" in cls,
                    "disabled": "ant-checkbox-wrapper-disabled" in cls})
    return out


async def set_freeze_ticket(page, request_id, checked=True):
    """Tick / bỏ tick ticket phong toả có Request ID `request_id` trong danh sách dưới User ID."""
    box = modal(page).locator(".ant-checkbox-group .ant-checkbox-wrapper").filter(
        has=page.locator(f'input[value="{request_id}"]')).first
    cls = await box.get_attribute("class") or ""
    if ("ant-checkbox-wrapper-checked" in cls) != checked:
        await box.click()
        await page.wait_for_timeout(300)


async def upload_attachment(page, path):
    await control(page, "attachment").set_input_files(str(path))
    await page.wait_for_timeout(800)


async def fill_standard(page, user_id, *, source="Ví", type_=None, department="CS", amount=1000,
                        attachment=None, issue_by=None):
    """Điền form tạo theo luồng chuẩn. Nguồn tiền PHẢI chọn trước Loại yêu cầu (Loại bị khoá tới
    khi có Nguồn tiền — verify sống 2026-09-14 trong browser_recovery.create_request)."""
    if source:
        await select_text(page, "source", source)
    if type_:
        await select_text(page, "type", type_)
    if department:
        await select_text(page, "department", department)
    if issue_by:
        await select_text(page, "issueBy", issue_by)
    if user_id is not None:
        await fill_user(page, user_id)
    if amount is not None:
        await fill(page, "amount", amount)
    if attachment is not None:
        await upload_attachment(page, attachment)


_BUSY_WATCH_JS = """b => {
    const mark = () => {
        if (b.classList.contains('ant-btn-loading') || b.disabled) window.__ceBtnBusy = true;
    };
    window.__ceBtnBusy = false;
    new MutationObserver(mark).observe(b, {attributes: true, childList: true, subtree: true});
}"""


async def submit(page, clicks=1, wait_ms=4000):
    """Bấm "Tạo mới" `clicks` lần, ghi mọi response POST của API Thu hồi và mọi thông báo hiện ra
    trong `wait_ms` — cùng cách freeze_form.submit().

    Verify sống 05/10 (tạo 10079): chứng từ KHÔNG upload lúc chọn file mà lúc bấm Tạo mới — 2 POST
    nối tiếp: `.../recover-money/evidence:upload` (`{"returnCode": 1, "data": [{name, url,
    size}]}`) rồi `.../recover-money/requests:create` (`{"data": {"id": 10079, "request_type": 4,
    "current_status": "Khởi tạo yêu cầu", ...}}`); notice "Tạo yêu cầu thu hồi tiền thành công",
    modal tự đóng. Form trống: không POST nào, lỗi "Please enter <nhãn>" dưới 7 field."""
    posts, tasks = [], []

    async def grab(resp):
        try:
            body = await resp.json()
        except Exception:
            body = None
        posts.append({"url": resp.url, "status": resp.status, "body": body})

    def on_response(resp):
        if resp.request.method == "POST" and (API_MARK in resp.url or CREATE_MARK in resp.url):
            tasks.append(asyncio.ensure_future(grab(resp)))

    page.on("response", on_response)
    seen, busy, clicked = [], False, 0
    try:
        btn = modal(page).get_by_role("button", name="Tạo mới", exact=True)
        try:
            await btn.evaluate(_BUSY_WATCH_JS, timeout=3000)
        except Exception:
            pass
        for _ in range(clicks):
            try:
                await btn.click(force=True, no_wait_after=True, timeout=3000)
                clicked += 1
            except Exception:
                break
        try:
            busy = bool(await page.evaluate("() => window.__ceBtnBusy === true"))
        except Exception:
            pass
        for _ in range(max(1, wait_ms // 500)):
            for n in [t.strip() for t in await page.locator(NOTICE).all_inner_texts() if t.strip()]:
                if n not in seen:
                    seen.append(n)
            await page.wait_for_timeout(500)
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
    finally:
        page.remove_listener("response", on_response)
    return {"posts": posts, "notices": seen, "button_busy": busy, "clicked": clicked,
            "modal_open": await modal_open(page)}


def create_calls(result):
    return [p for p in result["posts"] if CREATE_MARK in p["url"]]


def created_data(post):
    body = post.get("body") or {}
    data = body.get("data", body) if isinstance(body, dict) else {}
    return data if isinstance(data, dict) else {}


def created_id(post):
    if (post.get("body") or {}).get("error"):
        return None
    rid = created_data(post).get("id")
    return str(rid) if rid not in (None, "", 0) else None


def error_of(post):
    body = post.get("body") or {}
    err = body.get("error") if isinstance(body, dict) else None
    if err:
        return err.get("error_message") or err.get("message") or str(err)
    if post.get("status", 200) >= 400:
        return f"HTTP {post.get('status')}"
    return ""


async def _search(page, user_id):
    """Lọc danh sách theo "User ID cần thu hồi" (ô lọc trên trang danh sách, KHÔNG phải form tạo).
    Verify sống 05/10 (khớp browser_recovery.search_and_export): ô lọc không nằm trong
    `.ant-form-item` (không có label), tìm theo placeholder "Nhập user id cần thu hồi"; nút là
    "Search" bọc `&nbsp;` nên KHÔNG dùng exact=True; API danh sách GET `.../requests:read`."""
    await brsvc._ensure_logged_in(page)
    box = page.get_by_placeholder("Nhập user id cần thu hồi")
    await box.fill(str(user_id))
    button = page.get_by_role("button", name="Search")
    try:
        async with page.expect_response(
                lambda r: LIST_READ_MARK in r.url and r.request.method == "GET", timeout=20000):
            await button.click()
    except Exception:
        pass  # không bắt được response — vẫn đọc bảng như đang hiện
    await page.wait_for_timeout(800)


async def ticket_count(page, user_id):
    """Tổng số yêu cầu của User ID. Verify sống 05/10: bảng phân trang 10 dòng/trang, tổng nằm ở
    ".ant-pagination" dạng "1-10 of 32 items" — đọc tổng đó, không có thì đếm dòng."""
    await _search(page, user_id)
    pager = page.locator(".ant-pagination")
    if await pager.count():
        found = re.search(r"of\s+(\d+)\s+items", await pager.first.inner_text())
        if found:
            return int(found.group(1))
    return await page.locator(".ant-table-tbody .ant-table-row").count()


async def find_row(page, ticket_id, user_id):
    for _ in range(3):
        await _search(page, user_id)
        row = page.locator(".ant-table-row").filter(
            has=page.locator("td").filter(has_text=re.compile("^" + re.escape(str(ticket_id)) + "$"))).first
        if await row.count():
            header = [t.strip() for t in await page.locator(".ant-table-thead th").all_inner_texts()]
            cells = [t.strip() for t in await row.locator("td").all_inner_texts()]
            return dict(zip(header, cells))
        await page.wait_for_timeout(2000)
    raise LookupError(f"Không thấy ticket {ticket_id} khi lọc User ID {user_id}")


_DETAIL_JS = """root => {
    const out = {};
    for (const strong of root.querySelectorAll('span.ant-typography > strong')) {
        // Nhãn bắt buộc hiển thị kèm " *" (vd "Số tiền thu hồi *") — bỏ để khoá ổn định.
        const key = strong.innerText.trim().replace(/\\s*\\*\\s*$/, '').replace(/:$/, '').trim();
        const box = strong.parentElement.parentElement;
        const input = box.querySelector('input, textarea');
        const sel = box.querySelector('.ant-select-selection-item');
        let value;
        if (sel) value = sel.innerText;
        else if (input) value = input.value;
        else value = box.innerText.replace(strong.innerText, '');
        if (key && !(key in out)) out[key] = (value || '').trim();
    }
    return out;
}"""


async def open_detail(page, ticket_id, user_id):
    """Trang chi tiết ".../request/{id}" mở ở TAB MỚI khi bấm link "Nội dung yêu cầu" (verify 05/10).
    Trả (trang chi tiết, {nhãn: giá trị}); người gọi đóng trang chi tiết khi xong."""
    await find_row(page, ticket_id, user_id)
    # Verify sống 05/10: cột ID là chữ thường; link mở chi tiết là cột "Nội dung yêu cầu"
    # (`<a href="request/{id}" target="_blank">TH-yyMMdd{id} Thu hồi ...</a>`) → TAB MỚI.
    link = page.locator(f'.ant-table-row a[href$="request/{ticket_id}"]').first
    async with page.context.expect_page(timeout=15000) as info:
        await link.click()
    detail = await info.value
    try:
        await detail.wait_for_load_state("domcontentloaded")
        await detail.get_by_text("Chi tiết yêu cầu thu hồi tiền").first.wait_for(timeout=15000)
        # Field chi tiết: `<span class="ant-typography"><strong>Nhãn</strong></span>` + input/textarea
        # readonly cùng 1 div (không phải antd Form/Descriptions) — chờ nhãn đầu tiên rồi chờ API
        # chi tiết điền giá trị.
        await detail.locator("span.ant-typography > strong").first.wait_for(timeout=15000)
        # Giá trị do API chi tiết điền SAU khi nhãn hiện (live 18/11: đọc sau 1,5s thấy "User ID nhận tiền"
        # rỗng dù ticket có 181203000001502) → chờ ô "User ID cần thu hồi", "User ID nhận tiền" và "Mô tả chi tiết giao dịch" có giá trị (TC-MR-060 loại 6).
        try:
            await detail.wait_for_function(
                '''() => ['User ID cần thu hồi', 'User ID nhận tiền', 'Mô tả chi tiết giao dịch'].every(l => {
                    const s = [...document.querySelectorAll('span.ant-typography > strong')]
                        .find(e => e.innerText.replace(/[\\s*:]+$/, '').trim() === l);
                    const i = s && s.parentElement.parentElement.querySelector('input, textarea');
                    return i && i.value.trim() !== '';
                })''', timeout=15000)
        except Exception:
            pass  # ticket thật sự rỗng ô này → để check của case báo
        await detail.wait_for_timeout(500)
        return detail, await detail.locator("body").evaluate(_DETAIL_JS)
    except Exception:
        # Lỗi sau khi tab mới đã mở (timeout chờ tiêu đề/nhãn...) — đóng tab trước khi raise lại,
        # nếu không tab chi tiết bị rò rỉ mãi (review Final findings 2026-10-05).
        await detail.close()
        raise
