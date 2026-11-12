"""Browser automation cho regression test "Chatbot" — điều khiển Zalopay web QC THẬT
(`socialdev.zalopay.vn/spa/v2/`, giao diện người dùng cuối, không phải CS Tool) như 1 user:
Tài khoản → Hỗ trợ → Trò chuyện ngay → Lịch sử yêu cầu → bấm 1 giao dịch → Form Submit Ticket →
Xem chi tiết ticket. Xem spec docs/superpowers/specs/2026-10-07-chatbot-ticket-flow-automation-design.md.

Dùng chung browser Chromium của browser_shared_session.py nhưng CONTEXT RIÊNG ("chatbot",
get_isolated_page): đăng nhập ở đây là Zalo OAuth (quét QR bằng app Zalo), cookie `zlp_token`,
`zalopay_id`... trên `.zalopay.vn` hạn 7 ngày, lưu ở `.playwright_chatbot_state.json` — tách khỏi
storage_state SSO của CS Tool. Khung mobile 430×900 vì đây là web app thiết kế cho điện thoại.

Verify sống 2026-10-07 (tài khoản 0388838362 / userId 250505000000976):
- Mở bất kỳ trang /spa/v2/... đều đi vòng login-gateway → OAuth Zalo → callback. Trang callback
  chập chờn hiện "Đã có lỗi xảy ra" (lần 1 lỗi, lần 2 vào được) — mở lại là qua (_open_home()).
- `#eruda` (console debug của bản dev) phủ toàn trang, chặn mọi click → ẩn bằng CSS.
- API chat ở `qc-support.zalopay.vn` (IP nội bộ) bị Chrome mới chặn nếu thiếu cờ
  LOCAL_NETWORK_ACCESS_FLAG (browser_shared_session.py).
- "Lịch sử yêu cầu" là quick button kiểu KEY, bot trả message `TRANSACTION_LIST` rồi frontend tự gọi
  `v2/history/transactions?page_size=10`. Bấm 1 giao dịch → `v2/history/transactions/{id}` + bot trả
  lời theo key `transaction_default_faq`. "Form Submit Ticket" mở form `[Test] Thu hồi IBFT`
  (Mô tả, Image, Test test*, textarea); gửi xong chat hiện thẻ "#<mã> Xem chi tiết", bấm mở
  `/spa/v2/faq/web/submit-ticket/ticket-detail/<mã>` ngay trên tab đó.
"""

import asyncio
import json
import re
import os
from datetime import datetime
from pathlib import Path
from app_paths import APP_DIR

from automation import browser_shared_session as shared_session
from automation import browser_trace

CHATBOT_HOME_URL = os.getenv("CHATBOT_URL", "https://socialdev.zalopay.vn/spa/v2/")
STATE_PATH = APP_DIR / ".playwright_chatbot_state.json"
VIEWPORT = {"width": 430, "height": 900}
LOGIN_WAIT_TIMEOUT_S = 5 * 60
HOME_OPEN_RETRIES = 5
# 360s như các module CS Tool: đủ cho cả lúc phiên hết hạn phải chờ quét QR (tối đa 5 phút).
RUN_TIMEOUT_S = 360
CHAT_INPUT_PLACEHOLDER = "Đặt câu hỏi của bạn tại đây nhé"
QUICK_HISTORY = "Lịch sử yêu cầu"
QUICK_SUBMIT_TICKET = "Form Submit Ticket"
TICKET_STATUS_RECEIVED = "Đã tiếp nhận"
HIDE_ERUDA_JS = (
    "document.addEventListener('DOMContentLoaded',()=>{const s=document.createElement('style');"
    "s.textContent='#eruda{display:none!important;pointer-events:none!important}';"
    "document.head.appendChild(s);});"
)
# Ảnh đính kèm form ticket — cùng file test với Quản lý chứng từ (OUTAPP_TICKET_TEST_IMAGE_PATH).
# expanduser(): .env ghi dạng "~/Downloads/bank_64.jpg" — thiếu bước này Path coi "~" là thư mục thật nên báo
# "Không thấy ảnh test" dù file có thật (cùng lỗi từng gặp ở test_fixture.JPEG_SOURCE).
TICKET_IMAGE_PATH = str(Path(os.getenv(
    "CHATBOT_TEST_IMAGE_PATH",
    os.getenv("OUTAPP_TICKET_TEST_IMAGE_PATH", str(Path.home() / "Downloads" / "bank_test.jpg")),
)).expanduser())
TICKET_IMAGE_COUNT = 2
SKIPPED = "Không chạy — bước trước thất bại"
STEP_KEYS = ["open_chat", "history", "transaction", "submit", "detail"]
# TC-04 — nhập key "Honda Citi" → Submit in-app (form tự cấu hình "Đánh giá nội dung hỗ trợ").
HONDA_KEY = "Honda Citi"
INAPP_BUTTON = "Submit in-app"
INAPP_FORM_TITLE = "Đánh giá nội dung hỗ trợ"
INAPP_FORM_ID = "danh-gia-noi-dung-ho-tro-89cb5e"
INAPP_DROPDOWN_LABEL = "test dropdown"
INAPP_DROPDOWN_CHOICE = "test 2"
INAPP_SINGLE_CHOICE = "option 1"
INAPP_MULTI_CHOICE = "option 2"
ASK_RETRIES = 4  # bot chập chờn "Hệ thống đang có lỗi" / 403 thoáng qua — chọn lại gợi ý
HONDA_STEP_KEYS = ["open_chat", "ask_key", "open_form", "submit_form", "detail"]


class BrowserChatbotError(Exception):
    pass


class _StepFailed(Exception):
    """Bước hiện tại sai nghiệp vụ hoặc không thao tác được — message đã đúng định dạng hiển thị."""


class _Session:
    def __init__(self):
        self.page = None

    async def ensure_ready(self):
        page = await shared_session.shared_browser.get_isolated_page(
            "chatbot", STATE_PATH, viewport=VIEWPORT,
        )
        if page is not self.page:
            await page.context.add_init_script(HIDE_ERUDA_JS)
        self.page = page

    @property
    def context(self):
        return self.page.context if self.page else None

    async def save_state(self):
        if self.page:
            await self.page.context.storage_state(path=str(STATE_PATH))

    def schedule_idle_close(self):
        shared_session.shared_browser.schedule_idle_close(shared_session.IDLE_CLOSE_SECONDS_SINGLE_TC)


_session = _Session()


class _Responses:
    """Gom JSON của các response XHR/fetch trong 1 lần chạy để kiểm tra API thật sau mỗi thao tác."""

    def __init__(self):
        self.items = []

    async def on_response(self, response):
        if response.request.resource_type not in ("xhr", "fetch"):
            return
        url = response.url
        if not any(k in url for k in ("chat-assistant/config/message", "history/transactions",
                                       "submit-ticket/api/", "customer/form/api/", "upload",
                                       "customer/surveys/submit", "conversation/extract-trans",
                                       "live/queue/enter", "live/ongoing/enter", "live/conversation/messages")):
            return
        try:
            data = json.loads(await response.text())
        except Exception:
            data = None
        self.items.append((url, response.status, data))

    def mark(self):
        return len(self.items)

    async def wait_for(self, start, url_part, predicate=lambda data: True, timeout_s=20):
        """Response đầu tiên (từ vị trí `start`) có URL chứa `url_part` và thoả `predicate`."""
        for _ in range(int(timeout_s * 4)):
            for url, status, data in self.items[start:]:
                if url_part in url and data is not None and predicate(data):
                    return url, status, data
            await asyncio.sleep(0.25)
        return None


# ── Livechat TC-01 — Trung tâm hỗ trợ → chat bot → key Honda Citi → GO CHAT → vào hàng đợi / gặp nhân viên.
# Verify sống 2026-10-13: bấm GO CHAT gửi tin "Chat với mình nhé", chat hiện "Cuộc hội thoại với nhân viên
# hỗ trợ đã mở", app gọi POST /customer/chat-assistant/live/queue/enter (data.idx = vị trí hàng đợi, 0 = đầu
# hàng) rồi POST .../live/ongoing/enter (data.status "new" = chờ nhân viên, id/fcConversationId = hội thoại).
# Mỗi lần chạy vào hàng đợi Livechat thật trên QC bằng user đăng nhập Zalo của phiên Chatbot.
LIVECHAT_BUTTON = "GO CHAT"
LIVECHAT_OPEN_TEXT = "Cuộc hội thoại với nhân viên hỗ trợ đã mở"
LIVECHAT_STEP_KEYS = ["open_chat", "ask_key", "go_chat", "queue", "pick_txn", "send_msg", "end_chat"]
SKIP_QUEUED = "Bỏ qua — user mới ở hàng đợi, chưa gặp nhân viên (không phải lỗi)"
LIVECHAT_MESSAGE = "Tại sao giao dịch bị trừ tiền, cần hỗ trợ (QE test)"
LIVECHAT_END_WAIT_S = 10
RECENT_TXN_BUTTON = "Giao dịch gần đây"


def _bot_messages(data):
    return ((data or {}).get("data") or {}).get("messages") or []


def _money(txn):
    amount = int(txn.get("trans_amount") or 0) * (-1 if txn.get("sign") == -1 else 1)
    return f"{amount:,}đ".replace(",", ".")


def _bot_ok(data):
    return data.get("returnCode") == 1 and bool(_bot_messages(data))


async def _wait_for_qr_login(page):
    """Phiên Zalo hết hạn → cửa sổ đang ở id.zalo.me với mã QR. Chờ người vận hành quét bằng app
    Zalo (tài khoản test) tới khi quay lại socialdev, rồi lưu phiên mới."""
    for _ in range(LOGIN_WAIT_TIMEOUT_S // 2):
        await page.wait_for_timeout(2000)
        if "socialdev.zalopay.vn/spa/" in page.url:
            await page.wait_for_timeout(3000)
            await _session.save_state()
            return
    raise BrowserChatbotError(
        "Phiên đăng nhập Zalo đã hết hạn và không ai quét mã QR trong 5 phút — mở lại Run, quét "
        "mã QR trong cửa sổ Chromium bằng app Zalo của tài khoản test."
    )


async def _open_home(page):
    """Mở trang chủ Zalopay web, vượt vòng OAuth Zalo (callback chập chờn → mở lại; hết phiên →
    chờ quét QR). Trả về khi thấy thanh điều hướng dưới (nút "Tài khoản")."""
    account_tab = page.get_by_text("Tài khoản", exact=True).last
    for _ in range(HOME_OPEN_RETRIES):
        await page.goto(CHATBOT_HOME_URL, wait_until="domcontentloaded")
        for _ in range(40):  # ~20s cho chuỗi redirect + render trang chủ
            if "id.zalo.me" in page.url:
                await _wait_for_qr_login(page)
                break
            try:
                if await account_tab.is_visible():
                    return
                if await page.get_by_text("Đã có lỗi xảy ra", exact=False).first.is_visible():
                    break
            except Exception:
                pass
            await page.wait_for_timeout(500)
    raise BrowserChatbotError(
        f"Không vào được trang chủ Zalopay web sau {HOME_OPEN_RETRIES} lần mở (đang ở {page.url})."
    )


def _fail(what, expected):
    return _StepFailed(f"❌ {what} (mong đợi: {expected})")


def _automation_error(e):
    return _StepFailed(f"Lỗi automation: {str(e).splitlines()[0][:300]}")


END_LIVE_BUTTON = "Kết thúc hội thoại"


async def _end_live_chat(page):
    """Đóng hội thoại Livechat đang mở (nút "Kết thúc hội thoại" → dialog "Xác nhận" → POST live/ongoing/leave).
    Verify sống 2026-10-13: user còn trong hội thoại với nhân viên thì chat KHÔNG còn ở chế độ bot (không có
    lời chào, mọi case Chatbot fail ở open_chat), nên phải đóng trước khi chạy và sau khi Livechat TC-01 vào hàng đợi."""
    await page.get_by_text(END_LIVE_BUTTON, exact=False).last.click()
    await page.get_by_role("button", name="Xác nhận", exact=True).click(timeout=10000)
    await page.get_by_text("Cuộc hội thoại với nhân viên hỗ trợ đã đóng", exact=False).first.wait_for(timeout=15000)


LEAVE_QUEUE_BUTTON = "Thoát khỏi hàng chờ"


async def _in_queue(page):
    """Chat đang hiện dải "Bạn đang ở ... hàng chờ" kèm nút "Thoát khỏi hàng chờ" (verify sống 2026-10-13)."""
    try:
        return await page.get_by_text(LEAVE_QUEUE_BUTTON, exact=False).first.is_visible()
    except Exception:
        return False


async def _leave_queue(page):
    await page.get_by_text(LEAVE_QUEUE_BUTTON, exact=False).first.click()
    await page.get_by_role("button", name="Xác nhận", exact=True).click(timeout=10000)
    await page.get_by_text(LEAVE_QUEUE_BUTTON, exact=False).first.wait_for(state="hidden", timeout=15000)


async def _step_open_chat(page, resp, ctx):
    start = resp.mark()
    await _open_home(page)
    await page.get_by_text("Tài khoản", exact=True).last.click()
    await page.get_by_text("Hỗ trợ", exact=True).first.click(timeout=15000)
    await page.get_by_text("Trò chuyện ngay", exact=True).click(timeout=20000)
    await page.get_by_placeholder(CHAT_INPUT_PLACEHOLDER).wait_for(timeout=20000)
    if "/spa/v2/chat" not in page.url:
        raise _fail(f"Bấm 'Trò chuyện ngay' mở {page.url}", "/spa/v2/chat")
    try:
        await page.get_by_text(END_LIVE_BUTTON, exact=False).last.wait_for(timeout=3000)
        in_live = True
    except Exception:
        in_live = False
    if in_live:  # còn hội thoại Livechat từ lần chạy trước → đóng để quay về chế độ bot
        await _end_live_chat(page)
    if await _in_queue(page):  # còn đứng trong hàng chờ từ lần chạy trước → thoát để GO CHAT vào hàng đợi mới
        await _leave_queue(page)
    greet = await resp.wait_for(start, "config/message", _bot_ok)
    if greet is None:
        raise _fail("Bot không gửi lời chào (config/message không có message nào)",
                    "returnCode=1 và ≥1 message")
    missing = []
    for name in (QUICK_HISTORY, QUICK_SUBMIT_TICKET):
        try:
            await page.get_by_role("button", name=name, exact=True).wait_for(timeout=10000)
        except Exception:
            missing.append(name)
    if missing:
        raise _fail(f"Thiếu quick button {', '.join(missing)}", f"có '{QUICK_HISTORY}' và '{QUICK_SUBMIT_TICKET}'")
    key = (greet[2].get("data") or {}).get("key", "")
    return (f"Vào màn chat qua Tài khoản → Hỗ trợ → Trò chuyện ngay; bot chào {len(_bot_messages(greet[2]))} "
            f"tin (key '{key}'), có quick button '{QUICK_HISTORY}', '{QUICK_SUBMIT_TICKET}'")


async def _step_history(page, resp, ctx):
    start = resp.mark()
    await page.get_by_role("button", name=QUICK_HISTORY, exact=True).click()
    bot = await resp.wait_for(start, "config/message", lambda d: any(
        m.get("contentType") == "TRANSACTION_LIST" for m in _bot_messages(d)))
    if bot is None:
        raise _fail("Bot không trả danh sách giao dịch", "message contentType=TRANSACTION_LIST")
    listing = await resp.wait_for(start, "history/transactions?", lambda d: "data" in d)
    txns = ((listing or (None, None, {}))[2].get("data") or {}).get("transactions") or []
    if not txns:
        raise _fail("API lịch sử giao dịch trả 0 giao dịch", "≥1 giao dịch")
    first = txns[0]
    try:
        await page.get_by_text(first["title"], exact=True).first.wait_for(timeout=10000)
        await page.get_by_text("Xem tất cả", exact=True).last.wait_for(timeout=5000)
    except Exception:
        raise _fail(f"Giao diện không hiện giao dịch '{first['title']}' / nút 'Xem tất cả'",
                    "list giao dịch hiện trong chat")
    ctx["txn"] = first
    return (f"Bot trả TRANSACTION_LIST, hiện {len(txns)} giao dịch; dòng đầu '{first['title']}' "
            f"{_money(first)} ({first.get('status_info', {}).get('title', '')}), có 'Xem tất cả'")


async def _step_transaction(page, resp, ctx):
    txn = ctx["txn"]
    start = resp.mark()
    await page.get_by_text(txn["title"], exact=True).first.click()
    detail = await resp.wait_for(start, "history/transactions/", lambda d: "data" in d)
    if detail is None:
        raise _fail("Không lấy được chi tiết giao dịch vừa bấm", "API history/transactions/{id} trả dữ liệu")
    t = (detail[2].get("data") or {}).get("transaction") or {}
    if str(t.get("trans_amount")) != str(txn.get("trans_amount")):
        raise _fail(f"Chi tiết giao dịch số tiền {t.get('trans_amount')}",
                    f"{txn.get('trans_amount')} như dòng đã bấm")
    bot = await resp.wait_for(start, "config/message", _bot_ok)
    if bot is None:
        raise _fail("Bot không phản hồi sau khi chọn giao dịch", "returnCode=1 và ≥1 message")
    key = (bot[2].get("data") or {}).get("key", "")
    return (f"Bấm '{txn['title']}' → thẻ giao dịch '{t.get('title', '')}' {_money(t)} "
            f"({(t.get('status_info') or {}).get('title', '')}); bot trả {len(_bot_messages(bot[2]))} "
            f"tin (key '{key}')")


async def _step_submit(page, resp, ctx):
    # KHÔNG có dấu ":" hay "-" — verify sống 2026-10-07: server cắt mọi giá trị trong moreInfo tại
    # ký tự đó (#5790 "... 16:59:37 - bỏ qua" lưu "... 16"; #5789/#5791 "... - bỏ qua" mất đoạn
    # " - bỏ qua"), nghi lỗi sản phẩm riêng; TC-01 kiểm tra luồng chính nên tránh 2 ký tự này.
    text = f"[Auto] CE Agent chatbot regression {datetime.now():%d/%m %Hh%Mm%Ss} (bỏ qua)"
    start = resp.mark()
    await page.get_by_role("button", name=QUICK_SUBMIT_TICKET, exact=True).click()
    quota = await resp.wait_for(start, "verify-ticket-quantity", lambda d: "data" in d)
    if quota is not None and not (quota[2].get("data") or {}).get("can_create"):
        raise _fail("User hết lượt tạo ticket (can_create=false)", "can_create=true")
    submit_btn = page.get_by_role("button", name="Gửi thông tin", exact=True)
    await submit_btn.wait_for(timeout=15000)
    fields = page.locator("input[type=text], input:not([type]), textarea")
    filled = 0
    for i in range(await fields.count()):
        field = fields.nth(i)
        if not await field.is_visible():
            continue
        if (await field.get_attribute("placeholder") or "") == CHAT_INPUT_PLACEHOLDER:
            continue
        await field.fill(text)
        filled += 1
    if not filled:
        raise _fail("Form không có ô chữ nào để điền", "≥1 ô (Mô tả, Test test*, ...)")
    # Ô "Image (0/4)" là 1 input file ẩn KHÔNG multiple (verify 2026-10-07) — chọn từng ảnh một;
    # chọn xong chưa upload, ảnh gửi cùng lúc bấm "Gửi thông tin".
    if not Path(TICKET_IMAGE_PATH).is_file():
        raise BrowserChatbotError(f"Không thấy ảnh test {TICKET_IMAGE_PATH} (CHATBOT_TEST_IMAGE_PATH)")
    for _ in range(TICKET_IMAGE_COUNT):
        await page.locator("input[type=file]").first.set_input_files(TICKET_IMAGE_PATH)
        await page.wait_for_timeout(1000)
    try:
        await page.get_by_text(f"Image ({TICKET_IMAGE_COUNT}/", exact=False).first.wait_for(timeout=10000)
    except Exception:
        raise _fail("Form không nhận đủ ảnh đã chọn", f"nhãn 'Image ({TICKET_IMAGE_COUNT}/4)'")
    start = resp.mark()
    await submit_btn.click()
    sent = await resp.wait_for(start, "form-submit-ticket", lambda d: "return_code" in d)
    if sent is None or sent[2].get("return_code") != 1:
        got = sent[2].get("return_message") if sent else "không có response"
        raise _fail(f"Gửi ticket thất bại: {got}", "return_code=1")
    ticket_id = str((sent[2].get("data") or {}).get("id") or "")
    try:
        await page.get_by_text(f"#{ticket_id}", exact=True).last.wait_for(timeout=15000)
    except Exception:
        raise _fail(f"Chat không hiện thẻ ticket #{ticket_id}", "thẻ '#<mã> Xem chi tiết'")
    ctx.update(ticket_id=ticket_id, ticket_text=text)
    return (f"Điền {filled} ô '{text}', đính kèm {TICKET_IMAGE_COUNT} ảnh {Path(TICKET_IMAGE_PATH).name}, "
            f"gửi thành công ticket #{ticket_id}; chat hiện thẻ #{ticket_id}")


async def _step_detail(page, resp, ctx):
    ticket_id, text = ctx["ticket_id"], ctx["ticket_text"]
    start = resp.mark()
    await page.get_by_text("Xem chi tiết", exact=True).last.click()
    await page.wait_for_url(f"**/ticket-detail/{ticket_id}**", timeout=20000)
    got = await resp.wait_for(start, f"ticket-detail?ticketId={ticket_id}", lambda d: "data" in d)
    if got is None:
        raise _fail("Không lấy được chi tiết ticket", f"API ticket-detail trả ticket #{ticket_id}")
    d = got[2].get("data") or {}
    problems = []
    if str(d.get("id")) != ticket_id:
        problems.append(_fail(f"ticket-detail id {d.get('id')}", ticket_id))
    if d.get("title") != QUICK_SUBMIT_TICKET:
        problems.append(_fail(f"Tiêu đề ticket '{d.get('title')}'", QUICK_SUBMIT_TICKET))
    if d.get("status") != 0:
        problems.append(_fail(f"Trạng thái ticket status={d.get('status')}", f"0 ({TICKET_STATUS_RECEIVED})"))
    try:
        more = json.loads(d.get("moreInfo") or "{}")
    except ValueError:
        more = {}
    wrong = {k: v for k, v in more.items() if k != "sub_source" and str(v).strip() != text}
    if not more or wrong:
        problems.append(_fail(f"Nội dung ticket lưu {wrong or 'rỗng'}", f"mọi ô = '{text}'"))
    # Verify sống 2026-10-07 (#5795): upload-image trả return_code=1 nhưng data rỗng, ticket lưu
    # images=["null","null"] — chuỗi "null" KHÔNG phải ảnh, không được tính.
    images = [i for i in (d.get("images") or []) if i and str(i).strip().lower() != "null"]
    if len(images) != TICKET_IMAGE_COUNT:
        problems.append(_fail(f"Ticket lưu {len(images)} ảnh", f"{TICKET_IMAGE_COUNT} ảnh đã đính kèm"))
    for label in (f"#{ticket_id} - {QUICK_SUBMIT_TICKET}", TICKET_STATUS_RECEIVED):
        try:
            await page.get_by_text(label, exact=True).first.wait_for(timeout=10000)
        except Exception:
            problems.append(_fail(f"Trang chi tiết không hiện '{label}'", label))
    # Ảnh nằm trong sheet "Chi tiết yêu cầu" (bấm "Xem chi tiết" ở đầu trang ticket): mỗi ảnh là
    # <img alt="image-N">; verify sống 2026-10-07 (#5795) 2 ô ảnh hiện nhưng vỡ (naturalWidth=0).
    shown = loaded = 0
    try:
        await page.get_by_text("Xem chi tiết", exact=True).first.click()
        await page.get_by_text(f"Đính kèm ảnh ({TICKET_IMAGE_COUNT}/", exact=False).first.wait_for(timeout=10000)
        thumbs = page.locator("img[alt^='image-']")
        await page.wait_for_timeout(3000)  # chờ ảnh tải xong mới đo naturalWidth
        sizes = await thumbs.evaluate_all("els => els.map(e => e.naturalWidth)")
        shown, loaded = len(sizes), sum(1 for w in sizes if w > 0)
    except Exception:
        pass
    if shown != TICKET_IMAGE_COUNT or loaded != TICKET_IMAGE_COUNT:
        problems.append(_fail(f"Chi tiết yêu cầu hiện {shown} ô ảnh, {loaded} ảnh xem được",
                              f"{TICKET_IMAGE_COUNT} ảnh hiển thị được"))
    if problems:
        raise _StepFailed("\n".join(str(p) for p in problems))
    ctx["detail_url"] = page.url
    return (f"Mở chi tiết #{ticket_id}: '{QUICK_SUBMIT_TICKET}', trạng thái '{TICKET_STATUS_RECEIVED}', "
            f"nội dung {len(more) - ('sub_source' in more)} ô khớp đúng đã điền, {loaded} ảnh đính kèm hiển thị được")


async def _step_ask_key(page, resp, ctx):
    return await _ask_honda_key(page, resp, INAPP_BUTTON)


async def _ask_honda_key(page, resp, button):
    """Gõ "Honda Citi" CHẬM rồi bấm gợi ý (typeahead) — Enter đi đường Toro search nên không ra key.
    Kỳ vọng bot trả về nút `button` (Submit in-app cho TC-04, GO CHAT cho Livechat TC-01)."""
    box = page.get_by_placeholder(CHAT_INPUT_PLACEHOLDER)
    last = "không có response"
    for _ in range(ASK_RETRIES):
        start = resp.mark()
        await box.click()
        await box.fill("")
        await box.press_sequentially(HONDA_KEY, delay=100)
        try:
            await page.get_by_text(HONDA_KEY, exact=True).last.wait_for(timeout=10000)
            await page.get_by_text(HONDA_KEY, exact=True).last.click()
        except Exception:
            last = f"không thấy gợi ý '{HONDA_KEY}'"
            continue
        bot = await resp.wait_for(start, "config/message", lambda d: d.get("returnCode") is not None, timeout_s=15)
        if bot is None:
            last = "config/message không trả response"
            continue
        if not _bot_ok(bot[2]) or button not in json.dumps(bot[2], ensure_ascii=False):
            last = f"returnCode={bot[2].get('returnCode')}, {len(_bot_messages(bot[2]))} tin, chưa có nút '{button}'"
            await page.wait_for_timeout(2000)
            continue
        try:
            await page.get_by_text(button, exact=True).last.wait_for(timeout=10000)
        except Exception:
            last = f"UI không hiện nút '{button}'"
            continue
        n = await page.get_by_text(button, exact=True).count()
        return f"Gõ '{HONDA_KEY}', chọn gợi ý → bot trả {len(_bot_messages(bot[2]))} tin, chat hiện {n} nút '{button}'"
    raise _fail(f"Bot không phản hồi key '{HONDA_KEY}' đúng ({last})", f"có nút '{button}'")


async def _step_open_form(page, resp, ctx):
    start = resp.mark()
    await page.get_by_text(INAPP_BUTTON, exact=True).last.click()
    quota = await resp.wait_for(start, "verify-ticket-quantity", lambda d: "data" in d)
    if quota is not None and not (quota[2].get("data") or {}).get("can_create"):
        raise _fail("User hết lượt tạo ticket (can_create=false)", "can_create=true")
    info = await resp.wait_for(start, f"customer/form/api/info/{INAPP_FORM_ID}", lambda d: "return_code" in d)
    if info is None or info[2].get("return_code") != 1:
        got = info[2].get("return_message") if info else "không có response"
        raise _fail(f"Không lấy được cấu hình form {INAPP_FORM_ID}: {got}", "return_code=1")
    redirect = await resp.wait_for(start, "redirect-link", lambda d: "return_code" in d)
    if redirect is None or redirect[2].get("return_code") != 1 or not redirect[2].get("data"):
        raise _fail("redirect-link không trả hashKey", "return_code=1 kèm link có hashKey")
    try:
        await page.get_by_text(INAPP_FORM_TITLE, exact=True).first.wait_for(timeout=15000)
        await page.get_by_role("button", name="Gửi thông tin", exact=True).wait_for(timeout=10000)
    except Exception:
        raise _fail(f"Bấm '{INAPP_BUTTON}' không mở form '{INAPP_FORM_TITLE}'", f"form '{INAPP_FORM_TITLE}' + nút 'Gửi thông tin'")
    ctx["form_title"] = (info[2].get("data") or {}).get("title") or INAPP_FORM_TITLE
    return f"Bấm '{INAPP_BUTTON}' → mở form '{ctx['form_title']}' ({INAPP_FORM_ID}), can_create=true, redirect-link có hashKey"


async def _step_submit_form(page, resp, ctx):
    # Không dùng ":" "-" (server cắt giá trị tại đây — xem _step_submit) nên "in app", không "in-app".
    text = f"[Auto] CE Agent Honda Citi submit in app {datetime.now():%d/%m %Hh%Mm%Ss}"
    await page.get_by_placeholder("nhap text").fill(text)
    dropdown = page.locator(f"xpath=//div[starts-with(normalize-space(.),'{INAPP_DROPDOWN_LABEL}')]/following-sibling::div[1]").first
    await dropdown.click()
    await page.get_by_text(INAPP_DROPDOWN_CHOICE, exact=True).click(timeout=10000)
    await page.get_by_text(INAPP_SINGLE_CHOICE, exact=True).first.click()  # nhóm single choice đứng trước multi
    await page.get_by_text(INAPP_MULTI_CHOICE, exact=True).last.click()
    start = resp.mark()
    await page.get_by_role("button", name="Gửi thông tin", exact=True).click()
    sent = await resp.wait_for(start, "form-submit-ticket", lambda d: "return_code" in d)
    if sent is None or sent[2].get("return_code") != 1:
        got = sent[2].get("return_message") if sent else "không có response"
        raise _fail(f"Gửi ticket thất bại: {got}", "return_code=1")
    ticket_id = str((sent[2].get("data") or {}).get("id") or "")
    try:
        await page.get_by_text(f"#{ticket_id}", exact=True).last.wait_for(timeout=15000)
    except Exception:
        raise _fail(f"Chat không hiện thẻ ticket #{ticket_id}", "thẻ '#<mã> Xem chi tiết'")
    ctx.update(ticket_id=ticket_id, ticket_text=text)
    return (f"Điền '{text}', dropdown '{INAPP_DROPDOWN_CHOICE}', single '{INAPP_SINGLE_CHOICE}', multi "
            f"'{INAPP_MULTI_CHOICE}', gửi thành công ticket #{ticket_id}; chat hiện thẻ #{ticket_id}")


async def _step_inapp_detail(page, resp, ctx):
    ticket_id, text = ctx["ticket_id"], ctx["ticket_text"]
    start = resp.mark()
    await page.get_by_text("Xem chi tiết", exact=True).last.click()
    await page.wait_for_url(f"**/ticket-detail/{ticket_id}**", timeout=20000)
    got = await resp.wait_for(start, f"ticket-detail?ticketId={ticket_id}", lambda d: "data" in d)
    if got is None:
        raise _fail("Không lấy được chi tiết ticket", f"API ticket-detail trả ticket #{ticket_id}")
    d = got[2].get("data") or {}
    problems = []
    if str(d.get("id")) != ticket_id:
        problems.append(_fail(f"ticket-detail id {d.get('id')}", ticket_id))
    if d.get("title") != HONDA_KEY:
        problems.append(_fail(f"Tiêu đề ticket '{d.get('title')}'", HONDA_KEY))
    if d.get("formId") != INAPP_FORM_ID:
        problems.append(_fail(f"formId '{d.get('formId')}'", INAPP_FORM_ID))
    if d.get("status") != 0:
        problems.append(_fail(f"Trạng thái ticket status={d.get('status')}", f"0 ({TICKET_STATUS_RECEIVED})"))
    try:
        more = {k: str(v).strip() for k, v in json.loads(d.get("moreInfo") or "{}").items()}
    except ValueError:
        more = {}
    # Verify sống 2026-10-12 (#5801): "test multi choices" KHÔNG nằm trong moreInfo nhưng CÓ lưu
    # trong formData (khoá theo mã ô: test_multi_choices_f03 = "<br/>&nbsp + option 2", nhiều lựa
    # chọn nối bằng "<br/>&nbsp + ") và trang chi tiết hiện đúng ô đã tick — kết luận "không lưu"
    # trước đây (2026-10-08) là robot chỉ đọc moreInfo. Giá trị lưu kèm tiền tố HTML là đặc thù
    # của ô chọn nhiều nên chỉ kiểm "chứa lựa chọn đã chọn".
    try:
        form_data = {k: str(v).strip() for k, v in json.loads(d.get("formData") or "{}").items()}
    except ValueError:
        form_data = {}
    expected = {"test text": text, "test dropdown": INAPP_DROPDOWN_CHOICE,
                "test single choice": INAPP_SINGLE_CHOICE}
    for label, want in expected.items():
        got_value = more.get(label)
        if got_value is None:
            problems.append(_fail(f"Ticket không lưu ô '{label}'", f"'{label}' = '{want}'"))
        elif want not in got_value:
            problems.append(_fail(f"Ô '{label}' lưu '{got_value}'", want))
    multi_key = next((k for k in form_data if k.startswith("test_multi_choices")), None)
    multi_value = form_data.get(multi_key) if multi_key else None
    if multi_value is None:
        problems.append(_fail("Ticket không lưu ô 'test multi choices' (formData không có khoá test_multi_choices_*)",
                              f"'test multi choices' = '{INAPP_MULTI_CHOICE}'"))
    elif INAPP_MULTI_CHOICE not in multi_value:
        problems.append(_fail(f"Ô 'test multi choices' lưu '{multi_value}'", INAPP_MULTI_CHOICE))
    for label in (f"#{ticket_id} - {HONDA_KEY}", TICKET_STATUS_RECEIVED):
        try:
            await page.get_by_text(label, exact=True).first.wait_for(timeout=10000)
        except Exception:
            problems.append(_fail(f"Trang chi tiết không hiện '{label}'", label))
    if problems:
        raise _StepFailed("\n".join(str(p) for p in problems))
    ctx["detail_url"] = page.url
    return (f"Mở chi tiết #{ticket_id}: '{HONDA_KEY}', form {INAPP_FORM_ID}, trạng thái "
            f"'{TICKET_STATUS_RECEIVED}', 4 ô đã điền lưu đúng")


STEPS = [
    ("open_chat", _step_open_chat),
    ("history", _step_history),
    ("transaction", _step_transaction),
    ("submit", _step_submit),
    ("detail", _step_detail),
]
HONDA_STEPS = [
    ("open_chat", _step_open_chat),
    ("ask_key", _step_ask_key),
    ("open_form", _step_open_form),
    ("submit_form", _step_submit_form),
    ("detail", _step_inapp_detail),
]


async def _step_livechat_ask_key(page, resp, ctx):
    return await _ask_honda_key(page, resp, LIVECHAT_BUTTON)


async def _step_go_chat(page, resp, ctx):
    """Bấm GO CHAT rồi chờ 1 trong 2 kết quả hợp lệ: (1) chat hiện "Cuộc hội thoại với nhân viên hỗ trợ đã mở" →
    chat tiếp với nhân viên; (2) user vào hàng đợi (live/queue/enter returnCode=1) chưa gặp nhân viên → dừng, không fail."""
    start = resp.mark()
    await page.get_by_text(LIVECHAT_BUTTON, exact=True).last.click()
    ctx["queue_start"] = start
    opened = page.get_by_text(LIVECHAT_OPEN_TEXT, exact=False).first
    queued = None
    for _ in range(60):  # tối đa ~15s
        try:
            if await opened.is_visible():
                ctx["with_agent"] = True
                return f"Bấm '{LIVECHAT_BUTTON}' → chat hiện '{LIVECHAT_OPEN_TEXT}'"
        except Exception:
            pass
        queued = next((d for u, _, d in resp.items[start:]
                       if "live/queue/enter" in u and d and d.get("returnCode") == 1), None)
        if queued is None and await _in_queue(page):
            queued = {}  # UI đã hiện hàng chờ dù không bắt được response queue/enter
        if queued is not None:
            await page.wait_for_timeout(3000)  # chờ thêm chút xem có được nhân viên nhận ngay không
            if await opened.is_visible():
                ctx["with_agent"] = True
                return f"Bấm '{LIVECHAT_BUTTON}' → chat hiện '{LIVECHAT_OPEN_TEXT}'"
            ctx["with_agent"] = False
            return (f"Bấm '{LIVECHAT_BUTTON}' → user vào hàng đợi Livechat (chat hiện 'Bạn đang ở ... hàng chờ'), "
                    f"chưa có nhân viên nhận nên dừng ở đây")
        await page.wait_for_timeout(250)
    raise _fail(f"Bấm '{LIVECHAT_BUTTON}' không thấy '{LIVECHAT_OPEN_TEXT}' và cũng không vào hàng đợi (không có queue/enter, chat không hiện hàng chờ)",
                f"chat hiện '{LIVECHAT_OPEN_TEXT}' hoặc user vào hàng đợi")


async def _step_queue(page, resp, ctx):
    """Xác nhận user đang ở hàng đợi hoặc đã gặp nhân viên. Chỉ ở hàng đợi (chưa có nhân viên) → ghi PASS, dừng
    luồng (các bước chat bỏ qua, không fail) và thoát hàng chờ để lần chạy sau vào lại được chế độ bot."""
    start = ctx.get("queue_start", 0)
    queue = await resp.wait_for(start, "live/queue/enter", lambda d: "returnCode" in d, timeout_s=5)
    idx = None
    if queue is not None:
        if queue[2].get("returnCode") != 1:
            raise _fail(f"live/queue/enter không thành công: {queue[2].get('returnMessage')}",
                        "returnCode=1 (user vào hàng đợi Livechat)")
        idx = (queue[2].get("data") or {}).get("idx")
    elif ctx.get("with_agent") is not False and not ctx.get("with_agent"):
        raise _fail("Không có response live/queue/enter", "returnCode=1 (user vào hàng đợi Livechat)")
    ongoing = await resp.wait_for(start, "live/ongoing/enter", lambda d: "returnCode" in d, timeout_s=5)
    conv = (ongoing[2].get("data") or {}) if ongoing and ongoing[2].get("returnCode") == 1 else {}
    if ctx.get("with_agent"):
        state = "đã vào hội thoại với nhân viên hỗ trợ"
    else:
        state = "đang ở hàng đợi chờ nhân viên"
    where = f"vị trí hàng đợi idx={idx}" if idx is not None else "chat hiện 'Bạn đang ở ... hàng chờ'"
    detail = f", hội thoại #{conv.get('id')} (status {conv.get('status')})" if conv else ""
    if ctx.get("with_agent") is False:
        ctx["stop"] = True
        try:
            await _leave_queue(page)
            detail += "; đã thoát hàng chờ sau khi kiểm tra"
        except Exception:
            detail += "; chưa thoát được hàng chờ, lần chạy sau sẽ tự thoát"
    return f"User {state}: {where}{detail}"


async def _step_pick_txn(page, resp, ctx):
    """Chat với nhân viên: "Giao dịch gần đây" → chọn 1 giao dịch bị trừ tiền (ưu tiên "Chuyển tiền tới",
    không có thì giao dịch đầu danh sách) → app gửi tin loại TRANSACTION (POST live/conversation/messages)."""
    if ctx.get("stop"):
        return SKIP_QUEUED
    start = resp.mark()
    await page.get_by_text(RECENT_TXN_BUTTON, exact=True).last.click()
    deducted = page.get_by_text("Chuyển tiền tới", exact=False)
    try:
        await deducted.first.wait_for(timeout=10000)
        row, kind = deducted.first, "giao dịch bị trừ tiền"
    except Exception:
        row, kind = page.get_by_text("Thành công", exact=False).first, "giao dịch đầu danh sách"
        await row.wait_for(timeout=5000)
    label = " ".join((await row.inner_text()).split())[:60]
    await row.click()
    sent = await resp.wait_for(start, "live/conversation/messages", lambda d: d.get("returnCode") == 1)
    if sent is None:
        raise _fail(f"Chọn giao dịch '{label}' nhưng API gửi tin không trả returnCode=1",
                    "live/conversation/messages returnCode=1")
    return f"Bấm '{RECENT_TXN_BUTTON}', chọn {kind} '{label}' → gửi vào hội thoại thành công (returnCode=1)"


async def _step_send_msg(page, resp, ctx):
    if ctx.get("stop"):
        return SKIP_QUEUED
    start = resp.mark()
    box = page.get_by_placeholder(CHAT_INPUT_PLACEHOLDER)
    await box.click()
    await box.fill(LIVECHAT_MESSAGE)
    await box.press("Enter")
    sent = await resp.wait_for(start, "live/conversation/messages", lambda d: d.get("returnCode") == 1)
    if sent is None:
        raise _fail("Gửi tin nhắn cho nhân viên không thành công", "live/conversation/messages returnCode=1")
    try:
        await page.get_by_text(LIVECHAT_MESSAGE, exact=True).last.wait_for(timeout=8000)
    except Exception:
        raise _fail("Tin nhắn đã gửi nhưng không hiện trong khung chat", f"chat hiện '{LIVECHAT_MESSAGE}'")
    return f"Gửi '{LIVECHAT_MESSAGE}' → API returnCode=1, tin hiện trong khung chat"


async def _step_end_chat(page, resp, ctx):
    if ctx.get("stop"):
        return SKIP_QUEUED
    await page.wait_for_timeout(LIVECHAT_END_WAIT_S * 1000)
    start = resp.mark()
    try:
        await _end_live_chat(page)
    except Exception as e:
        raise _fail(f"Không kết thúc được hội thoại: {str(e).splitlines()[0][:200]}",
                    "Kết thúc hội thoại → Xác nhận → chat hiện 'Cuộc hội thoại với nhân viên hỗ trợ đã đóng'")
    return f"Chờ {LIVECHAT_END_WAIT_S}s → Kết thúc hội thoại → Xác nhận → chat hiện 'Cuộc hội thoại với nhân viên hỗ trợ đã đóng'"


LIVECHAT_STEPS = [
    ("open_chat", _step_open_chat),
    ("ask_key", _step_livechat_ask_key),
    ("go_chat", _step_go_chat),
    ("queue", _step_queue),
    ("pick_txn", _step_pick_txn),
    ("send_msg", _step_send_msg),
    ("end_chat", _step_end_chat),
]


async def run_livechat_flow():
    """Livechat TC-01: nhập 'Honda Citi' → GO CHAT → xác nhận vào hàng đợi/gặp nhân viên → chat với nhân viên → kết thúc hội thoại."""
    return await _run_flow(LIVECHAT_STEPS, LIVECHAT_STEP_KEYS, "run_livechat_flow")


# ── Submit ticket TC-01 — Hỗ trợ → Chủ đề Thanh toán → Thương mại điện tử → bài đầu tiên (Lazada huỷ đơn chưa
# hoàn tiền) → Gửi yêu cầu hỗ trợ → mô tả → Gửi thông tin → trang cảm ơn kèm mã ticket.
# Không đính kèm hình (theo yêu cầu: chọn ảnh làm nút "Gửi thông tin" quay loading, không gửi được). Verify sống 2026-10-13: gửi xong sang /faq/web/submit-ticket/thank-you
# với "Cảm ơn bạn! Yêu cầu hỗ trợ của Quý khách đã được Zalopay tiếp nhận" và thẻ "#<mã ticket>". Mỗi lần chạy tạo 1 ticket thật.
SUBMIT_TOPIC = "Thanh toán"
SUBMIT_SUBTOPIC = "Thương mại điện tử"
SUBMIT_ISSUE = "Đơn hàng của tôi ở Lazada đã bị huỷ nhưng Zalopay chưa hoàn tiền"
SUBMIT_REQUEST_BUTTON = "Gửi yêu cầu hỗ trợ"
SUBMIT_DESCRIBE_PLACEHOLDER = "Nhập mô tả về vấn đề gặp phải"
SUBMIT_THANKS = "Yêu cầu hỗ trợ của Quý khách đã được Zalopay tiếp nhận"
SUBMIT_STEP_KEYS = ["open_support", "topic", "issue", "fill", "submit"]


async def _step_support_open(page, resp, ctx):
    await _open_home(page)
    await page.get_by_text("Tài khoản", exact=True).last.click()
    await page.get_by_text("Hỗ trợ", exact=True).first.click(timeout=15000)
    try:
        await page.get_by_text("Tìm hiểu theo chủ đề", exact=False).first.wait_for(timeout=15000)
    except Exception:
        raise _fail(f"Bấm Hỗ trợ mở {page.url}, không thấy 'Tìm hiểu theo chủ đề'", "trang Hỗ trợ có danh sách chủ đề")
    return "Vào Tài khoản → Hỗ trợ, trang hiện danh sách 'Tìm hiểu theo chủ đề'"


async def _step_support_topic(page, resp, ctx):
    await page.get_by_text(SUBMIT_TOPIC, exact=True).last.click()
    await page.get_by_text(SUBMIT_SUBTOPIC, exact=True).first.click(timeout=15000)
    try:
        await page.get_by_text(SUBMIT_ISSUE, exact=True).first.wait_for(timeout=10000)
    except Exception:
        raise _fail(f"Chủ đề {SUBMIT_TOPIC} > {SUBMIT_SUBTOPIC} không hiện '{SUBMIT_ISSUE}'", "bài đầu tiên của chủ đề")
    return f"Chọn chủ đề '{SUBMIT_TOPIC}' → '{SUBMIT_SUBTOPIC}', danh sách có bài '{SUBMIT_ISSUE}'"


async def _step_support_issue(page, resp, ctx):
    await page.get_by_text(SUBMIT_ISSUE, exact=True).first.click()
    await page.get_by_text(SUBMIT_REQUEST_BUTTON, exact=True).last.click(timeout=15000)
    try:
        await page.get_by_placeholder(SUBMIT_DESCRIBE_PLACEHOLDER).wait_for(timeout=15000)
        await page.get_by_text("Đính kèm màn hình", exact=False).first.wait_for(timeout=5000)
    except Exception:
        raise _fail(f"Bấm '{SUBMIT_REQUEST_BUTTON}' không mở form mô tả ticket", "form có ô mô tả và Đính kèm màn hình")
    return f"Mở bài '{SUBMIT_ISSUE}' → bấm '{SUBMIT_REQUEST_BUTTON}' → form mô tả + đính kèm hình hiện ra"


async def _step_support_fill(page, resp, ctx):
    # Không dùng ":" "-" trong mô tả (server cắt giá trị tại đây — xem _step_submit).
    text = f"[Auto] CE Agent submit ticket Lazada huỷ đơn chưa hoàn tiền {datetime.now():%d/%m %Hh%Mm%Ss} (QE test)"
    await page.get_by_placeholder(SUBMIT_DESCRIBE_PLACEHOLDER).fill(text)
    ctx["submit_text"] = text
    return f"Nhập mô tả '{text}' (không đính kèm hình)"


async def _step_support_submit(page, resp, ctx):
    submit_btn = page.get_by_role("button", name="Gửi thông tin", exact=True)
    try:
        await submit_btn.wait_for(timeout=15000)
    except Exception:
        raise _fail("Nút 'Gửi thông tin' không sẵn sàng", "nút 'Gửi thông tin' bấm được")
    await submit_btn.click()
    try:
        await page.get_by_text(SUBMIT_THANKS, exact=False).first.wait_for(timeout=30000)
    except Exception:
        raise _fail("Bấm 'Gửi thông tin' không thấy trang cảm ơn", f"trang hiện '{SUBMIT_THANKS}'")
    card = await page.get_by_text(re.compile(r"^#\d+$")).first.inner_text()
    ctx["ticket_id"] = card.lstrip("#")
    return f"Gửi thông tin thành công: trang cảm ơn '{SUBMIT_THANKS}', ticket {card}"


SUBMIT_STEPS = [
    ("open_support", _step_support_open),
    ("topic", _step_support_topic),
    ("issue", _step_support_issue),
    ("fill", _step_support_fill),
    ("submit", _step_support_submit),
]


async def run_submit_ticket_flow():
    """Submit ticket TC-01: Hỗ trợ → Thanh toán → Thương mại điện tử → bài Lazada → Gửi yêu cầu hỗ trợ → Gửi thông tin."""
    return await _run_flow(SUBMIT_STEPS, SUBMIT_STEP_KEYS, "run_submit_ticket_flow")


async def run_ticket_flow():
    return await _run_flow(STEPS, STEP_KEYS, "run_ticket_flow")


# ── TC-03 — key "AM - Vietqr" → bấm nút gửi hình ảnh → chọn ảnh VietQR → OCR đọc đúng thông tin giao dịch.
# Verify sống 2026-10-12: key id 190 có response UPLOAD_MESSAGE {button_title "Upload hình ảnh giao dịch nha",
# message "Hãy chọn hình ảnh VietQR", type "OCR_VIETQR"}; bấm nút mở file chooser, chọn ảnh → frontend gọi
# POST /customer/chat-assistant/conversation/extract-trans, chat hiện "Giao dịch bạn muốn kiểm tra là: Tài
# khoản nhận ... Số tiền ..." kèm nút "Xác nhận" / "Sai thông tin".
VIETQR_KEY = "AM - Vietqr"
VIETQR_IMAGE_PATH = str(Path(os.getenv("CHATBOT_VIETQR_IMAGE_PATH", str(Path.home() / "Downloads" / "testVietQR.jpg"))).expanduser())
# Giá trị đúng của ảnh testVietQR.jpg (VCB Digibank 09:59 09/06/2026): tài khoản nhận (OCR đọc "O" chữ cái), 424.000đ
VIETQR_EXPECTED = {"receiver_acc": "99ZP26159O45403870", "amount": 424000, "trans_type": "vietqr"}
VIETQR_STEP_KEYS = ["open_chat", "ask_key", "upload", "result", "confirm"]


async def _step_vietqr_ask_key(page, resp, ctx):
    scenarios = await _fetch_scenarios([VIETQR_KEY])
    cfg = scenarios.get(VIETQR_KEY)
    if cfg is None:
        raise _fail(f"Chatbot Config không có key '{VIETQR_KEY}'", "key có trong CS Tool > Chatbot Config")
    expected = expected_responses(cfg)
    data, _ = await _ask_key_via_ui(page, resp, VIETQR_KEY)
    if not data or data.get("returnCode") != 1:
        raise _fail(f"Bot không phản hồi key '{VIETQR_KEY}' (returnCode={None if not data else data.get('returnCode')})",
                    "returnCode=1")
    messages = ((data or {}).get("data") or {}).get("messages") or []
    problems = compare_scenario(expected, messages)
    upload = next((e for e in expected if e.get("contentType") == "UPLOAD_MESSAGE"), None)
    if upload is None:
        problems.append("kịch bản không có response UPLOAD_MESSAGE đang bật")
    else:
        button = (upload.get("data") or {}).get("button_title")
        ctx["upload_button"] = button
        prompt = _plain((upload.get("data") or {}).get("message"))
        try:
            await page.get_by_text(button, exact=False).last.wait_for(timeout=15000)
            await page.get_by_text(prompt, exact=False).last.wait_for(timeout=10000)
        except Exception:
            problems.append(f"chat không hiện '{prompt}' và nút '{button}'")
    if problems:
        raise _StepFailed("\n".join(f"❌ {p}" for p in problems))
    return (f"Gõ '{VIETQR_KEY}', chọn gợi ý → bot trả {len(messages)} tin [UPLOAD_MESSAGE, type "
            f"{(upload.get('data') or {}).get('type')}] khớp kịch bản; chat hiện '{prompt}' và nút '{ctx['upload_button']}'")


async def _step_vietqr_upload(page, resp, ctx):
    if not Path(VIETQR_IMAGE_PATH).is_file():
        raise BrowserChatbotError(f"Không thấy ảnh VietQR {VIETQR_IMAGE_PATH} (CHATBOT_VIETQR_IMAGE_PATH)")
    start = resp.mark()
    async with page.expect_file_chooser(timeout=15000) as chooser_info:
        await page.get_by_text(ctx["upload_button"], exact=False).last.click()
    await (await chooser_info.value).set_files(VIETQR_IMAGE_PATH)
    got = await resp.wait_for(start, "conversation/extract-trans", lambda d: "returnCode" in d, timeout_s=40)
    if got is None:
        raise _fail("Không có response extract-trans sau khi chọn ảnh", "POST conversation/extract-trans trả kết quả")
    body = got[2]
    d = body.get("data") or {}
    problems = []
    if body.get("returnCode") != 1:
        problems.append(_fail(f"extract-trans returnCode={body.get('returnCode')} ({body.get('returnMessage')})", "returnCode=1"))
    if not d.get("receiver_acc") or not d.get("amount"):
        problems.append(_fail("extract-trans không đọc được tài khoản nhận/số tiền", "có tài khoản nhận và số tiền"))
    if problems:
        raise _StepFailed("\n".join(str(p) for p in problems))
    ctx["ocr"] = d
    # OCR đọc khác giá trị đúng của ảnh → bước sau bấm "Sai thông tin" thay vì "Xác nhận" (không coi là lỗi ở đây)
    ctx["ocr_wrong"] = [f"{f}='{d.get(f)}' (đúng '{w}')" for f, w in VIETQR_EXPECTED.items() if d.get(f) != w]
    note = "" if not ctx["ocr_wrong"] else " — ⚠️ OCR đọc khác ảnh: " + "; ".join(ctx["ocr_wrong"])
    return (f"Chọn {Path(VIETQR_IMAGE_PATH).name} → extract-trans returnCode=1: tài khoản nhận {d.get('receiver_acc')}, "
            f"số tiền {d.get('amount'):,}, loại {d.get('trans_type')}/{d.get('qr_type')}{note}")


async def _step_vietqr_result(page, resp, ctx):
    d = ctx["ocr"]
    amount_text = f"{d['amount']:,}".replace(",", ".") + "VND"
    problems = []
    try:
        await page.get_by_text("Giao dịch bạn muốn kiểm tra là", exact=False).last.wait_for(timeout=15000)
    except Exception:
        problems.append(_fail("Chat không hiện 'Giao dịch bạn muốn kiểm tra là'", "thẻ xác nhận giao dịch OCR"))
    body = " ".join((await page.locator("body").inner_text()).split())
    for needle in (d["receiver_acc"], amount_text):
        if needle not in body:
            problems.append(_fail(f"Chat không hiện '{needle}'", f"'{needle}' trong thẻ xác nhận"))
    for name in ("Xác nhận", "Sai thông tin"):
        if not await page.get_by_text(name, exact=True).count():
            problems.append(_fail(f"Thiếu nút '{name}'", f"nút '{name}'"))
    if problems:
        raise _StepFailed("\n".join(str(p) for p in problems))
    return (f"Chat hiện 'Giao dịch bạn muốn kiểm tra là: Tài khoản nhận: {d['receiver_acc']}, Số tiền: {amount_text}' "
            "kèm nút 'Xác nhận', 'Sai thông tin'")


async def _step_vietqr_confirm(page, resp, ctx):
    """Thông tin OCR đúng với ảnh → bấm "Xác nhận" (bot trả lại nội dung kiểm tra giao dịch của extract-trans);
    sai → bấm "Sai thông tin" (mở khung "Cập nhật thông tin" để sửa Tài khoản nhận). Verify sống 2026-10-12."""
    d = ctx["ocr"]
    wrong = ctx.get("ocr_wrong") or []
    problems = []
    if not wrong:
        await page.get_by_text("Xác nhận", exact=True).last.click()
        lines = [ln.strip() for ln in str(d.get("message") or "").splitlines() if ln.strip()]
        needles = [ln for ln in lines if ln.startswith(("STK người nhận", "Số tiền"))]
        await page.wait_for_timeout(2000)
        body = ""
        for _ in range(10):
            body = " ".join((await page.locator("body").inner_text()).split())
            if all(n in body for n in needles) and needles:
                break
            await page.wait_for_timeout(1000)
        for n in needles or ["STK người nhận"]:
            if n not in body:
                problems.append(_fail(f"Sau 'Xác nhận' chat không hiện '{n}'", "nội dung kiểm tra giao dịch do bot trả"))
        if problems:
            raise _StepFailed("\n".join(str(p) for p in problems))
        return ("Thông tin OCR đúng với ảnh → bấm 'Xác nhận': bot trả " + "; ".join(needles) + " (kèm kết quả tra cứu giao dịch)")
    await page.get_by_text("Sai thông tin", exact=True).last.click()
    try:
        await page.get_by_text("Cập nhật thông tin", exact=True).last.wait_for(timeout=10000)
        await page.get_by_text("Tài khoản nhận", exact=False).last.wait_for(timeout=5000)
        await page.get_by_text("Cập nhật", exact=True).last.wait_for(timeout=5000)
    except Exception:
        problems.append(_fail("Bấm 'Sai thông tin' không mở khung 'Cập nhật thông tin' (ô Tài khoản nhận, nút Cập nhật)",
                              "khung cập nhật thông tin giao dịch VietQR"))
    if problems:
        raise _StepFailed("\n".join(str(p) for p in problems))
    return ("OCR đọc sai (" + "; ".join(wrong) + ") → bấm 'Sai thông tin': mở khung 'Cập nhật thông tin' "
            "(Thông tin giao dịch VietQR, ô 'Tài khoản nhận', nút 'Cập nhật')")


VIETQR_STEPS = [
    ("open_chat", _step_open_chat),
    ("ask_key", _step_vietqr_ask_key),
    ("upload", _step_vietqr_upload),
    ("result", _step_vietqr_result),
    ("confirm", _step_vietqr_confirm),
]


async def run_vietqr_flow():
    """TC-03: chat key 'AM - Vietqr' → bấm nút upload → chọn testVietQR.jpg → OCR đọc đúng thông tin giao dịch."""
    return await _run_flow(VIETQR_STEPS, VIETQR_STEP_KEYS, "run_vietqr_flow")


async def run_inapp_flow():
    """TC-04: nhập 'Honda Citi' → Submit in-app → điền form → gửi → Xem chi tiết."""
    return await _run_flow(HONDA_STEPS, HONDA_STEP_KEYS, "run_inapp_flow")


# ── TC-02 — chat với chatbot bằng nhiều key, đối chiếu phản hồi với kịch bản cấu hình ở CS Tool
# "Chatbot Config" (menu CE CONFIG TOOL, /ce/master/v4/apps/cxm_chatbot_config/config).
# Verify sống 2026-10-12: kịch bản lấy qua POST /ce/internal/chat-assistant/config (CXM Auth) —
# mỗi key có `responses` (order, contentType MESSAGE/IMAGE/SUGGESTION/ANSWER_LINK/TRANSACTION_LIST,
# data, active, metadata.schedule); chatbot hỏi bằng POST /customer/chat-assistant/config/message
# và trả `data.messages[]` (nội dung ở trường `content`). Gợi ý khi gõ lấy từ
# GET /customer/chat-assistant/config/keys (danh sách key hiển thị cho khách, 44/162 key) — key
# không nằm trong danh sách này (vd "Khuyen mai", "Tính năng mới", "Tài khoản", "Kiểm tra giao
# dịch") không hiện ở gợi ý nên KHÔNG chat tới được bằng cách gõ, dù API config/message vẫn trả
# đúng kịch bản.
KEY_CASES = [
    # Key gõ ra được trên chat (có trong danh sách key khách) — chat thật, bấm 1 mục ở câu trả lời
    ("support_account", "Hỗ trợ tài khoản"),
    ("other_issues", "Vấn đề thường gặp khác"),
    ("flight", "Đặt vé máy bay"),
    ("rating", None),  # cửa sổ "Đánh giá chất lượng trò chuyện" (hiện sau ~30s không nhắn) → 5 sao + 2 lựa chọn đầu → Gửi
    ("train", "Đặt vé tàu hỏa"),
    ("tour", "Đặt vé tham quan"),
]
KEYS_STEP_KEYS = ["scenarios", "open_chat"] + [k for k, _ in KEY_CASES]
RATING_TITLE = "Đánh giá chất lượng trò chuyện"
RATING_SUBMIT = "Gửi đánh giá"
RATING_WAIT_S = 75  # dialog hiện sau ~30s không có tin nhắn mới (verify sống 2026-10-12)
RATING_OPTIONS_TO_CHECK = 2
CONFIG_SEARCH_PATH = "/ce/internal/chat-assistant/config"


def _plain(value):
    """Nội dung so sánh: chuỗi → bỏ thẻ HTML + gộp khoảng trắng; dict/list → JSON sắp khoá."""
    import html
    import re
    if value is None:
        return ""
    if not isinstance(value, str):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    text = re.sub(r"<br\s*/?>|</p>|</li>", "\n", value)
    text = re.sub(r"<[^>]+>", "", text)
    return re.sub(r"\s+", " ", html.unescape(text).replace("\xa0", " ")).strip()


def expected_responses(key_config):
    """Các response ĐANG BẬT (active) của 1 key, theo thứ tự (order, id) — kịch bản chatbot phải trả."""
    return [r for r in sorted(key_config.get("responses") or [], key=lambda r: (r["order"], r["id"]))
            if r.get("active")]


def compare_scenario(expected, messages):
    """Đối chiếu danh sách response cấu hình với messages bot trả. Trả list lỗi (rỗng = khớp)."""
    problems = []
    if len(messages) != len(expected):
        problems.append(f"bot trả {len(messages)} tin, kịch bản có {len(expected)} response đang bật")
    for i, (exp, msg) in enumerate(zip(expected, messages), 1):
        if msg.get("contentType") != exp.get("contentType"):
            problems.append(f"tin {i}: loại {msg.get('contentType')} ≠ kịch bản {exp.get('contentType')}")
            continue
        if _plain(msg.get("content")) != _plain(exp.get("data")):
            problems.append(f"tin {i} ({exp.get('contentType')}): nội dung '{_plain(msg.get('content'))[:80]}'"
                            f" ≠ kịch bản '{_plain(exp.get('data'))[:80]}'")
    return problems


def _schedule_note(expected):
    windows = [(r.get("metadata") or {}).get("schedule") or {} for r in expected]
    cron = [w.get("cronExpress") for w in windows if w.get("active") and w.get("cronExpress")]
    return f" (có {len(cron)} response đặt lịch {', '.join(sorted(set(cron)))} — bot vẫn trả ngoài khung giờ)" if cron else ""


async def _navigate_to_chatbot_config(page):
    """Vào thẳng CE CONFIG TOOL > Chatbot Config qua ô tìm kiếm của CS Tool (cùng cách vào menu của các
    module khác) — không đi vòng qua Quản lý chứng từ."""
    await page.locator("header button.ant-btn-icon-only").nth(1).click(timeout=5000)
    await page.wait_for_timeout(500)
    await page.locator(".ant-modal input:visible").first.fill("chatbot")
    await page.wait_for_timeout(800)
    await page.get_by_text("Chatbot Config", exact=True).first.click(timeout=5000)
    await page.wait_for_url("**/cxm_chatbot_config/**", timeout=20000)


async def _chatbot_config_ready(page, timeout_ms):
    await page.get_by_text("Quản lý kịch bản chatbot", exact=False).first.wait_for(timeout=timeout_ms)


async def _fetch_scenarios(keys):
    """Lấy kịch bản của `keys` từ CS Tool Chatbot Config bằng phiên CS Tool (dùng chung với Quản lý chứng từ)."""
    from automation import browser_outapp as outapp
    await outapp._session.ensure_ready()
    cs_page = outapp._session.page
    await outapp._ensure_logged_in(cs_page, navigate=_navigate_to_chatbot_config, ready=_chatbot_config_ready)
    found = {}
    for key in keys:
        res = await cs_page.evaluate(
            """async ([path, key]) => { const r = await fetch(path, {method: 'POST', credentials: 'include',
                 headers: {'Content-Type': 'application/json'}, body: JSON.stringify({page: 1, size: 200, key})});
                 return await r.json(); }""", [CONFIG_SEARCH_PATH, key])
        exact = [k for k in ((res.get("data") or {}).get("keys") or []) if k.get("key") == key]
        found[key] = exact[0] if exact else None
    return found


async def _customer_key_names(page):
    res = await page.evaluate(
        """async () => { const r = await fetch('https://qc-support.zalopay.vn/customer/chat-assistant/config/keys',
              {credentials: 'include'}); return await r.json(); }""")
    return {k.get("key") for k in (res.get("data") or [])}


async def _ask_key_via_api(page, key):
    res = await page.evaluate(
        """async (key) => { const r = await fetch('https://qc-support.zalopay.vn/customer/chat-assistant/config/message',
              {method: 'POST', credentials: 'include', headers: {'Content-Type': 'application/json'},
               body: JSON.stringify({content: key, key, contentType: 'MESSAGE', userMessage: true})});
              return await r.json(); }""", key)
    return res


async def _ask_key_via_ui(page, resp, key):
    """Gõ `key` CHẬM rồi bấm gợi ý trùng tên (Enter đi đường Toro search, không ra key).
    Trả (response config/message, vị trí mark trước khi hỏi)."""
    box = page.get_by_placeholder(CHAT_INPUT_PLACEHOLDER)
    start = resp.mark()
    await box.click()
    await box.fill("")
    await box.press_sequentially(key, delay=90)
    suggestion = page.get_by_text(key, exact=True).last
    await suggestion.wait_for(timeout=10000)
    await suggestion.click()
    bot = await resp.wait_for(start, "config/message", lambda d: d.get("returnCode") is not None, timeout_s=15)
    return (bot[2] if bot else None), start


async def _suggestions_first_page(page):
    """Đưa danh sách gợi ý (có thanh "1/2" + mũi tên ‹ ›) về trang 1."""
    import re as _re
    pager = page.get_by_text(_re.compile(r"^\d+/\d+$")).last
    for _ in range(5):
        if not await pager.count() or (await pager.inner_text()).strip().startswith("1/"):
            return
        try:
            await pager.locator("xpath=following-sibling::*[1]").click(timeout=3000)  # mũi tên ‹
        except Exception:
            return
        await page.wait_for_timeout(400)


async def _suggestions_missing(page, items):
    """Danh sách gợi ý của bot chia trang (3 gợi ý/trang, thanh "1/2" + mũi tên — verify sống
    2026-10-12 với key "Đặt vé máy bay" 6 gợi ý): chưa thấy hết thì lật sang trang kế (tối đa 5 lần)."""
    import re as _re

    remaining = list(items)
    await _suggestions_first_page(page)  # gọi lặp có thể đang ở trang 2 từ lần trước

    async def refresh():
        nonlocal remaining
        # mỗi trang chỉ hiện 3 gợi ý: gợi ý đã thấy ở trang trước vẫn tính là ĐÃ THẤY
        remaining = [i for i in remaining if not await page.get_by_text(i, exact=True).count()]

    await refresh()
    for _ in range(5):
        if not remaining:
            return []
        pager = page.get_by_text(_re.compile(r"^\d+/\d+$")).last
        if not await pager.count():
            break
        nxt = pager.locator("xpath=following-sibling::*[last()]")  # sau "1/2" là 2 mũi tên ‹ ›, lấy › (cuối)
        try:
            await nxt.click(timeout=3000)
        except Exception:
            break
        await page.wait_for_timeout(600)
        await refresh()
    return remaining


async def _ui_shows(page, expected):
    """Những gì kịch bản bảo phải HIỆN trên khung chat nhưng không thấy (rỗng = đủ)."""
    missing = []
    for exp in expected:
        kind, data = exp.get("contentType"), exp.get("data")
        if kind == "MESSAGE":
            needle = _plain(data)[:30]
            if needle and not await page.get_by_text(needle, exact=False).count():
                missing.append(f"MESSAGE '{needle}'")
        elif kind == "SUGGESTION":
            missing += [f"gợi ý '{item}'" for item in await _suggestions_missing(page, data or [])]
        elif kind == "ANSWER_LINK":
            title = (data or {}).get("button_title")
            if title and not await page.get_by_text(title, exact=True).count():
                missing.append(f"nút '{title}'")
        elif kind == "IMAGE":
            name = str(data).rsplit("/", 1)[-1]
            if not await page.locator(f"img[src*='{name}']").count():
                missing.append(f"ảnh {name}")
    return missing


async def _click_first_transaction(page, resp, start):
    """Câu trả lời là TRANSACTION_LIST: bấm giao dịch đầu tiên → API chi tiết giao dịch + bot phản hồi."""
    listing = await resp.wait_for(start, "history/transactions?", lambda d: "data" in d)
    txns = ((listing or (None, None, {}))[2].get("data") or {}).get("transactions") or []
    if not txns:
        return None, ["API lịch sử giao dịch trả 0 giao dịch, không có gì để bấm"]
    first = txns[0]
    mark = resp.mark()
    await page.get_by_text(first["title"], exact=True).first.click()
    detail = await resp.wait_for(mark, "history/transactions/", lambda d: "data" in d)
    problems = []
    t = ((detail[2] if detail else {}).get("data") or {}).get("transaction") or {}
    if detail is None:
        problems.append(f"bấm '{first['title']}' không có API chi tiết giao dịch")
    elif str(t.get("trans_amount")) != str(first.get("trans_amount")):
        problems.append(f"chi tiết giao dịch số tiền {t.get('trans_amount')} ≠ {first.get('trans_amount')}")
    bot = await resp.wait_for(mark, "config/message", _bot_ok)
    if bot is None:
        problems.append("bot không phản hồi sau khi bấm giao dịch")
    return f"bấm giao dịch '{first['title']}' {_money(first)} → bot phản hồi key '{((bot or (0, 0, {}))[2].get('data') or {}).get('key', '')}'", problems


async def _click_first_suggestion(page, resp, expected, extra_scenarios):
    """Câu trả lời có SUGGESTION: bấm gợi ý đầu tiên → bot phản hồi, đối chiếu với kịch bản của key đó."""
    item = next((r["data"][0] for r in expected if r.get("contentType") == "SUGGESTION" and r.get("data")), None)
    if item is None:
        return None, []
    mark = resp.mark()
    await _suggestions_first_page(page)  # bước kiểm trước có thể để danh sách ở trang 2
    await page.get_by_text(item, exact=True).last.click()
    bot = await resp.wait_for(mark, "config/message", lambda d: d.get("returnCode") is not None, timeout_s=15)
    problems = []
    messages = ((bot[2] if bot else {}).get("data") or {}).get("messages") or []
    if bot is None or bot[2].get("returnCode") != 1:
        problems.append(f"bấm gợi ý '{item}': bot không phản hồi đúng (returnCode={None if not bot else bot[2].get('returnCode')})")
        return None, problems
    sub_cfg = extra_scenarios.get(item)
    if sub_cfg is not None:
        sub_expected = expected_responses(sub_cfg)
        problems += [f"gợi ý '{item}': {p}" for p in compare_scenario(sub_expected, messages)]
        shown_missing = await _ui_shows(page, sub_expected)
        for _ in range(10):
            if not shown_missing:
                break
            await page.wait_for_timeout(1000)
            shown_missing = await _ui_shows(page, sub_expected)
        problems += [f"gợi ý '{item}': chat không hiện {m}" for m in shown_missing]
        return f"bấm gợi ý '{item}' → bot trả {len(messages)} tin khớp kịch bản của key này", problems
    return f"bấm gợi ý '{item}' → bot trả {len(messages)} tin (chưa có kịch bản để đối chiếu)", problems


async def _rate_chat(page, resp, wait_s):
    """Cửa sổ "Đánh giá chất lượng trò chuyện" (hiện sau ~30s không nhắn tin): chọn 5 sao, tick 2 lựa chọn
    đầu, "Gửi đánh giá" → POST customer/surveys/submit return_code 1 và cửa sổ đóng. Trả (note, problems);
    note=None nếu cửa sổ không hiện trong `wait_s`."""
    title = page.get_by_text(RATING_TITLE, exact=True)
    for _ in range(int(wait_s) + 1):
        if await title.count():
            break
        await page.wait_for_timeout(1000)
    if not await title.count():
        return None, []
    problems = []
    sheet = page.locator("[class*='bottom-sheet-module_content']").last
    stars = sheet.locator("form button[type=button]")
    if await stars.count() != 5:
        problems.append(f"cửa sổ có {await stars.count()} ngôi sao (mong đợi 5)")
    else:
        await stars.nth(4).click()
    label = " ".join((await sheet.inner_text()).split())
    if "Tuyệt vời" not in label:
        problems.append("chọn 5 sao nhưng không hiện nhãn 'Tuyệt vời'")
    boxes = sheet.locator("input[type=checkbox]")
    total = await boxes.count()
    if total < RATING_OPTIONS_TO_CHECK:
        problems.append(f"cửa sổ chỉ có {total} lựa chọn")
        return "cửa sổ đánh giá hiện nhưng thiếu lựa chọn", problems
    chosen = []
    for i in range(RATING_OPTIONS_TO_CHECK):
        row = boxes.nth(i).locator("xpath=ancestor::label[1]")
        await row.click()
        chosen.append((await row.inner_text()).strip())
        if not await boxes.nth(i).is_checked():
            problems.append(f"lựa chọn '{chosen[-1]}' chưa được tick")
    mark = resp.mark()
    await page.get_by_text(RATING_SUBMIT, exact=True).click()
    sent = await resp.wait_for(mark, "customer/surveys/submit", lambda d: "return_code" in d, timeout_s=15)
    if sent is None or sent[2].get("return_code") != 1:
        problems.append(f"gửi đánh giá thất bại ({None if not sent else sent[2].get('return_message')})")
    for _ in range(10):
        if not await title.count():
            break
        await page.wait_for_timeout(500)
    if await title.count():
        problems.append("gửi xong nhưng cửa sổ đánh giá vẫn còn")
    return f"5 sao, tick {RATING_OPTIONS_TO_CHECK} lựa chọn đầu ({'; '.join(chosen)}), gửi đánh giá thành công", problems


async def run_keys_flow():
    """TC-02: lấy kịch bản các key ở CS Tool Chatbot Config → chat với chatbot từng key → đối chiếu
    phản hồi với kịch bản; ở câu trả lời có mục bấm được (gợi ý / giao dịch) thì bấm 1 mục rồi sang key
    tiếp theo; khi hiện cửa sổ "Đánh giá chất lượng trò chuyện" thì gửi đánh giá 5 sao + 2 lựa chọn đầu
    rồi tiếp tục trò chuyện. Mỗi bước độc lập (1 bước sai không chặn các bước còn lại)."""
    keys = [k for _, k in KEY_CASES if k]
    steps = {}
    try:
        scenarios = await asyncio.wait_for(_fetch_scenarios(keys), timeout=RUN_TIMEOUT_S)
        # Kịch bản của gợi ý sẽ được bấm (gợi ý đầu của mỗi key có SUGGESTION) — để đối chiếu phản hồi sau khi bấm
        extra_names = []
        for cfg in scenarios.values():
            for r in expected_responses(cfg or {}):
                if r.get("contentType") == "SUGGESTION" and r.get("data"):
                    extra_names.append(r["data"][0])
        extra = await asyncio.wait_for(_fetch_scenarios(extra_names), timeout=RUN_TIMEOUT_S) if extra_names else {}
    except Exception as e:  # không lấy được kịch bản = không có gì để đối chiếu
        raise BrowserChatbotError(f"Không lấy được kịch bản từ CS Tool Chatbot Config: {e}") from e
    missing_cfg = [k for k, v in scenarios.items() if v is None]
    steps["scenarios"] = (
        {"status": "fail", "actual": f"❌ Chatbot Config không có key: {', '.join(missing_cfg)}"} if missing_cfg else
        {"status": "pass", "actual": "Lấy kịch bản từ CS Tool > Chatbot Config: " + "; ".join(
            f"'{k}' {len(expected_responses(v))} response" for k, v in scenarios.items())})

    await _session.ensure_ready()
    page = _session.page
    resp = _Responses()
    page.on("response", resp.on_response)
    ctx = {}

    async def _guard(slug, coro):
        try:
            steps[slug] = await coro
        except BrowserChatbotError:
            raise
        except _StepFailed as e:
            steps[slug] = {"status": "fail", "actual": str(e)}
        except Exception as e:
            steps[slug] = {"status": "fail", "actual": str(_automation_error(e))}

    async def _open():
        return {"status": "pass", "actual": await _step_open_chat(page, resp, ctx)}

    async def _rating_step():
        if "rating" in ctx:  # cửa sổ đã hiện giữa chừng và được xử lý
            note, problems = ctx["rating"]
        else:
            note, problems = await _rate_chat(page, resp, RATING_WAIT_S)
        if note is None:
            return {"status": "fail", "actual": f"❌ Không thấy cửa sổ '{RATING_TITLE}' sau {RATING_WAIT_S}s không nhắn tin"}
        if problems:
            return {"status": "fail", "actual": "❌ " + "; ".join(problems)}
        return {"status": "pass", "actual": f"Cửa sổ '{RATING_TITLE}' hiện: {note}"}

    async def _key_step(slug, key, visible):
        cfg = scenarios.get(key)
        if cfg is None:
            return {"status": "fail", "actual": f"❌ Kịch bản của key '{key}' không có trong Chatbot Config"}
        expected = expected_responses(cfg)
        via_ui = key in visible
        if via_ui and "rating" not in ctx:  # cửa sổ đánh giá có thể hiện bất cứ lúc nào giữa các bước
            note, problems = await _rate_chat(page, resp, 0)
            if note is not None:
                ctx["rating"] = (note, problems)
        start = None
        if via_ui:
            data, start = await _ask_key_via_ui(page, resp, key)
        else:
            data = await _ask_key_via_api(page, key)
        messages = ((data or {}).get("data") or {}).get("messages") or []
        problems = []
        if not data or data.get("returnCode") != 1:
            problems.append(f"config/message returnCode={None if not data else data.get('returnCode')}")
        else:
            problems += compare_scenario(expected, messages)
            if via_ui:
                shown_missing = await _ui_shows(page, expected)
                for _ in range(15):  # bot hiện từng tin cách nhau vài giây → chờ tới khi đủ
                    if not shown_missing:
                        break
                    await page.wait_for_timeout(1000)
                    shown_missing = await _ui_shows(page, expected)
                problems += [f"chat không hiện {m}" for m in shown_missing]
        click_note = ""
        if via_ui and not problems:
            kinds = {e["contentType"] for e in expected}
            if "TRANSACTION_LIST" in kinds:
                note, click_problems = await _click_first_transaction(page, resp, start)
            elif "SUGGESTION" in kinds:
                note, click_problems = await _click_first_suggestion(page, resp, expected, extra)
            else:
                note, click_problems = None, []
            problems += click_problems
            click_note = f"; {note}" if note else "; câu trả lời không có mục nào bấm được"
        kinds_text = ", ".join(e["contentType"] for e in expected)
        if problems:
            return {"status": "fail", "actual": f"❌ Key '{key}': " + "; ".join(problems)}
        how = ("gõ key + chọn gợi ý trên chat" if via_ui else
               "⚠️ key KHÔNG có trong danh sách gợi ý của khách (config/keys) nên không gõ ra được trên chat — "
               "đã kiểm qua API config/message")
        return {"status": "pass", "actual": f"Key '{key}' ({how}): bot trả {len(messages)} tin [{kinds_text}] khớp kịch bản"
                                            f"{_schedule_note(expected)}{click_note}"}

    async def _do_run():
        await _guard("open_chat", _open())
        if steps["open_chat"]["status"] == "fail":
            for slug, _ in KEY_CASES:
                steps[slug] = {"status": "fail", "actual": SKIPPED}
            return
        visible = await _customer_key_names(page)
        for slug, key in KEY_CASES:
            if slug == "rating":
                await _guard(slug, _rating_step())
            else:
                await _guard(slug, _key_step(slug, key, visible))

    debug_dir = APP_DIR
    try:
        await asyncio.wait_for(_do_run(), timeout=RUN_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        await _dump_debug(page, debug_dir)
        raise BrowserChatbotError(f"Timeout sau {RUN_TIMEOUT_S}s khi chạy Chatbot TC-02") from e
    except BrowserChatbotError:
        await _dump_debug(page, debug_dir)
        raise
    finally:
        page.remove_listener("response", resp.on_response)
        _session.schedule_idle_close()
    try:
        await _session.save_state()
    except Exception:
        pass
    return {"passed": all(steps.get(k, {}).get("status") == "pass" for k in KEYS_STEP_KEYS),
            "steps": steps, "ticket_id": None, "detail_url": None}


async def _run_flow(steps_def, step_keys, flow_name):
    """Chạy 1 luồng Chatbot. Trả {"passed", "steps": {key: {status, actual}}, "ticket_id",
    "detail_url"}. Bước sai nghiệp vụ/không thao tác được ghi fail và dừng (các bước sau ghi
    SKIPPED); chỉ raise BrowserChatbotError khi lỗi hạ tầng (timeout toàn luồng, không vào được
    trang chủ/đăng nhập)."""
    await _session.ensure_ready()
    page = _session.page
    resp = _Responses()
    page.on("response", resp.on_response)
    ctx, steps = {}, {}

    async def _do_run():
        for i, (key, fn) in enumerate(steps_def):
            try:
                steps[key] = {"status": "pass", "actual": await fn(page, resp, ctx)}
            except BrowserChatbotError:
                raise
            except _StepFailed as e:
                steps[key] = {"status": "fail", "actual": str(e)}
            except Exception as e:
                steps[key] = {"status": "fail", "actual": str(_automation_error(e))}
            if steps[key]["status"] == "fail":
                for later, _ in steps_def[i + 1:]:
                    steps[later] = {"status": "fail", "actual": SKIPPED}
                break

    debug_dir = APP_DIR
    try:
        async with browser_trace.traced_action(
            _session.context, name=f"chatbot-{flow_name}",
            debug_path=debug_dir / "_debug_chatbot_trace.zip",
        ):
            await asyncio.wait_for(_do_run(), timeout=RUN_TIMEOUT_S)
            if any(s["status"] == "fail" for s in steps.values()):
                raise _StepFailed("có bước fail")  # để traced_action lưu trace cho lần chạy lỗi
    except _StepFailed:
        await _dump_debug(page, debug_dir)
    except asyncio.TimeoutError as e:
        await _dump_debug(page, debug_dir)
        raise BrowserChatbotError(
            f"Timeout sau {RUN_TIMEOUT_S}s khi chạy Chatbot — cửa sổ Chromium có thể đang bị che/"
            "mất focus, hoặc đang chờ quét mã QR đăng nhập Zalo."
        ) from e
    except BrowserChatbotError:
        await _dump_debug(page, debug_dir)
        raise
    finally:
        page.remove_listener("response", resp.on_response)
        _session.schedule_idle_close()
    try:
        await _session.save_state()  # gia hạn cookie Zalo vừa được làm mới trong lần chạy
    except Exception:
        pass
    return {
        "passed": all(steps.get(k, {}).get("status") == "pass" for k in step_keys),
        "steps": steps,
        "ticket_id": ctx.get("ticket_id"),
        "detail_url": ctx.get("detail_url"),
    }


async def _dump_debug(page, debug_dir):
    try:
        await page.screenshot(path=str(debug_dir / "_debug_chatbot.png"), full_page=True)
        (debug_dir / "_debug_chatbot.html").write_text(await page.content(), encoding="utf-8")
    except Exception:
        pass
