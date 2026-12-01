"""1 browser Chromium THẬT + 1 context DÙNG CHUNG giữa nhiều module browser_*.py.

Trước đây mỗi module (browser_outapp.py, browser_userquery.py, ...) tự launch Chromium + context
RIÊNG cho mình, dù tất cả đã dùng chung 1 file storage_state (`.playwright_outapp_state.json`)
để khỏi đăng nhập lại. Hệ quả: 1 luồng cần phối hợp nhiều module trong CÙNG 1 lần chạy (vd TC-04
ở Quản lý chứng từ — browser_userquery.create_account_request() khoá tài khoản trước, rồi
browser_outapp.create_ticket() mới tạo ticket Out-App) mở ra tới 2 CỬA SỔ Chromium cùng lúc dù
chỉ đang chạy 1 test case — theo yêu cầu người vận hành, gộp về DÙNG CHUNG đúng 1 cửa sổ.

Mỗi module gọi `get_page(name)` với 1 cái tên riêng (vd "outapp", "userquery") để lấy TAB RIÊNG
của mình trong context dùng chung — KHÔNG dùng chung 1 tab giữa các module, vì 2 module có thể
cần điều hướng độc lập (vd module A đang ở trang chi tiết ticket trong khi module B cần vào
trang Thông tin tài khoản) mà không phá luồng của nhau.

idle-close cũng dùng CHUNG 1 timer duy nhất ở đây — nếu để mỗi module tự schedule/cancel riêng
như trước, module A đóng browser trong lúc module B (dùng chung browser đó) đang thao tác dở sẽ
làm gãy action của B giữa chừng."""

import asyncio
import os
import subprocess
from pathlib import Path
from app_paths import APP_DIR

from playwright.async_api import async_playwright

from automation import robot_window

STATE_PATH = APP_DIR / ".playwright_outapp_state.json"
# Tự đóng browser nếu KHÔNG module nào có action mới trong 1 khoảng thời gian — tránh treo cửa
# sổ/tốn RAM khi người vận hành quên đóng sau khi test xong. Login vẫn giữ được nhờ storage_state
# đã lưu. Tăng từ 120s lên 300s (2026-08-13, phát hiện lúc debug TC-07): luồng ①②③ của Out-App
# Ticket cần người vận hành đọc kết quả/quyết định giữa các bước (vd đọc log ①, rồi mới bấm ②) —
# 120s quá ngắn, dễ khiến ② báo lỗi "Target page, context or browser has been closed" dù thao
# tác vẫn đang tiếp tục bình thường, không phải operator bỏ dở. Tăng tiếp từ 300s lên 420s
# (2026-08-21, cleanup pass): mọi module đều có action timeout riêng 300-360s
# (ACTION_TIMEOUT_S/SEARCH_TIMEOUT_S/CREATE_TICKET_TIMEOUT_S/...) — 300s cũ THẤP HƠN mức 360s
# cao nhất, nghĩa là 1 action đang chạy lâu có thể bị đóng browser giữa chừng bởi chính idle
# timer này trước khi hết đúng budget riêng của nó. 420s để dư an toàn trên mọi ngưỡng 360s.
IDLE_CLOSE_SECONDS = 420
# Riêng cho các TC "1-nút" (freeze-balance/money-recovery/user-query/tpe-transaction — mọi module
# dùng make_session() bên dưới, KHÔNG áp dụng cho Out-App Ticket's luồng ①②③ vì lý do 420s ở
# trên vẫn còn nguyên) — theo yêu cầu người vận hành (2026-08-28): các TC này chỉ có 1 lần bấm
# "▶ Run" độc lập, không cần người vận hành đọc/quyết định gì giữa các bước như ①②③, nên đóng
# sớm hơn (120s) sau khi chạy XONG (không phải trong lúc đang chạy — mỗi action vẫn tự
# _cancel_idle_close() ngay khi bắt đầu qua _ensure_ready(), timer chỉ đếm từ lúc action TRƯỚC
# đó kết thúc tới lúc action SAU bắt đầu).
IDLE_CLOSE_SECONDS_SINGLE_TC = 120
# Chrome mới (verify 2026-10-07, Chromium 149) chặn trang công khai gọi vào địa chỉ mạng nội bộ
# (Local Network Access): Zalopay web QC `socialdev.zalopay.vn` gọi API chat ở `qc-support` (IP
# nội bộ qua VPN) → mọi request lỗi CORS "Permission was denied ... address space", màn chat chỉ
# hiện "Hệ thống đang có lỗi". Tắt các kiểm tra đó; không ảnh hưởng CS Tool (cùng origin).
LOCAL_NETWORK_ACCESS_FLAG = (
    "--disable-features=LocalNetworkAccessChecks,PrivateNetworkAccessRespectPreflightResults,"
    "BlockInsecurePrivateNetworkRequests,PrivateNetworkAccessSendPreflights"
)


def _screen_size():
    """Kích thước màn hình chính (px) — macOS qua osascript; không đọc được thì 1440x900."""
    try:
        out = subprocess.run(
            ["osascript", "-e", 'tell application "Finder" to get bounds of window of desktop'],
            capture_output=True, text=True, timeout=3,
        ).stdout.split(",")
        return int(out[2]), int(out[3])
    except Exception:
        return 1440, 900


def _window_args():
    """Đối số cửa sổ Chromium. Mặc định phóng to; robot_window sau đó đặt vào góc cửa sổ webapp khi biết toạ độ (BROWSER_WINDOW=webapp; mặc định là max = luôn toàn màn hình).
    BROWSER_WINDOW=corner: thu nhỏ (BROWSER_WINDOW_SIZE=WxH, mặc định 760x560) đặt ở góc PHẢI
    trên của màn hình để vừa xem webapp vừa theo dõi robot chạy; BROWSER_WINDOW_POS=X,Y ghi đè
    vị trí. Không biết được vị trí cửa sổ trình duyệt của webapp nên lấy góc phải màn hình."""
    if os.getenv("BROWSER_WINDOW", "max").strip().lower() != "corner":
        return ["--start-maximized"]
    try:
        w, h = (int(v) for v in os.getenv("BROWSER_WINDOW_SIZE", "760x560").lower().split("x"))
    except ValueError:
        w, h = 760, 560
    pos = os.getenv("BROWSER_WINDOW_POS", "").strip()
    try:
        x, y = (int(v) for v in pos.split(","))
    except ValueError:
        sw, _ = _screen_size()
        x, y = max(0, sw - w - 8), 30
    return [f"--window-size={w},{h}", f"--window-position={x},{y}"]


class _SharedBrowser:
    def __init__(self):
        self.playwright = None
        self.browser = None
        self.context = None
        self.pages = {}
        # name -> page của các context RIÊNG (get_isolated_page) — vd Chatbot cần cookie Zalo
        # và khung mobile riêng, không dùng chung context/storage_state của CS Tool.
        self.isolated_pages = {}
        self.idle_close_task = None
        # 2 module (outapp/userquery) — hoặc 2 request THẬT của 2 người vận hành khác nhau — có
        # thể gọi vào session dùng chung này CÙNG LÚC. Không có lock, verify thật 2026-08-13 gặp
        # đúng race: request A đang relaunch browser (thấy browser cũ chết) trong khi request B
        # cũng đang ensure_ready() cùng lúc — cả 2 cùng launch, ghi đè self.browser/self.context
        # của nhau, request thua cuộc kết thúc với reference vào browser ĐÃ BỊ THAY THẾ/ĐÓNG →
        # "Target page, context or browser has been closed" dù vẫn đang chạy bình thường. Lock
        # này serialize MỌI thao tác thay đổi vòng đời browser (launch/relaunch/đóng do idle) để
        # tại 1 thời điểm chỉ 1 request được thắng.
        self._lock = asyncio.Lock()

    async def _ensure_ready(self):
        async with self._lock:
            self._cancel_idle_close()
            if self.browser is not None:
                # `browser is not None` không có nghĩa là còn dùng được — cửa sổ có thể đã bị
                # đóng (user tự tắt, crash, hết bộ nhớ...) giữa các lần gọi — tự relaunch nếu phát
                # hiện đã chết thay vì kẹt cứng (cùng lý do đã verify thật ở từng module riêng
                # trước đây).
                try:
                    if self.browser.is_connected():
                        return
                except Exception:
                    pass
                self.playwright = None
                self.browser = None
                self.context = None
                self.pages = {}
                self.isolated_pages = {}

            self.playwright = await async_playwright().start()
            # slow_mo: thêm 1 khoảng dừng nhỏ sau MỖI thao tác Playwright (click/fill/...) — theo
            # yêu cầu người vận hành, để mắt thường theo dõi kịp từng action trên cửa sổ visible,
            # không chỉ thấy kết quả cuối cùng đã xong. Chỉnh qua BROWSER_SLOW_MO_MS nếu cần
            # nhanh/chậm hơn.
            slow_mo_ms = int(os.getenv("BROWSER_SLOW_MO_MS", "300"))
            self.browser = await self.playwright.chromium.launch(
                headless=False, args=[*_window_args(), LOCAL_NETWORK_ACCESS_FLAG],
                slow_mo=slow_mo_ms,
            )
            storage_state = str(STATE_PATH) if STATE_PATH.exists() else None
            # accept_downloads=True cho MỌI module dùng chung (chỉ browser_userquery.py cần cho
            # nút "Xuất pdf"/"Xuất excel", nhưng bật sẵn ở context dùng chung không hại gì các
            # module khác không dùng tới).
            self.context = await self.browser.new_context(
                storage_state=storage_state, no_viewport=True, accept_downloads=True,
            )
            await self.context.tracing.start(screenshots=True, snapshots=True, sources=True)
            self.pages = {}
            self.isolated_pages = {}

    async def get_page(self, name):
        """Trả về tab riêng đặt tên `name` của 1 module trong browser dùng chung — tạo mới nếu
        chưa có, hoặc nếu tab cũ đã bị đóng (user tự tắt tab, không phải cả cửa sổ)."""
        await self._ensure_ready()
        async with self._lock:
            page = self.pages.get(name)
            try:
                if page is not None and not page.is_closed():
                    await robot_window.apply(page)
                    return page
            except Exception:
                pass
            page = await self.context.new_page()
            self.pages[name] = page
            await robot_window.apply(page)
            return page

    async def get_isolated_page(self, name, state_path, **context_kwargs):
        """Tab của 1 CONTEXT RIÊNG đặt tên `name` (cookie/storage_state riêng ở `state_path`) trong
        cùng browser dùng chung — tạo context mới nếu chưa có hoặc tab cũ đã đóng. Context riêng
        cũng bật tracing để browser_trace.traced_action() dùng được như context chung."""
        await self._ensure_ready()
        async with self._lock:
            page = self.isolated_pages.get(name)
            try:
                if page is not None and not page.is_closed():
                    await robot_window.apply(page)
                    return page
            except Exception:
                pass
            if page is not None:
                try:
                    await page.context.close()
                except Exception:
                    pass
            storage_state = str(state_path) if Path(state_path).exists() else None
            context = await self.browser.new_context(storage_state=storage_state, **context_kwargs)
            await context.tracing.start(screenshots=True, snapshots=True, sources=True)
            page = await context.new_page()
            self.isolated_pages[name] = page
            await robot_window.apply(page)
            return page

    async def new_untitled_page(self):
        """Mở thêm 1 tab KHÔNG đặt tên/không track trong `pages` (vd tab hash link do
        create_ticket() mở song song với tab CS Tool chính) — vẫn trong browser dùng chung."""
        await self._ensure_ready()
        async with self._lock:
            page = await self.context.new_page()
            await robot_window.apply(page)
            return page

    async def reapply_window(self):
        """Web app vừa gửi vị trí cửa sổ mới — đặt lại mọi cửa sổ robot đang mở."""
        pages = list(self.pages.values()) + list(self.isolated_pages.values())
        await robot_window.apply_all(pages)

    async def save_state(self):
        if self.context:
            await self.context.storage_state(path=str(STATE_PATH))

    def _cancel_idle_close(self):
        if self.idle_close_task and not self.idle_close_task.done():
            self.idle_close_task.cancel()
        self.idle_close_task = None

    def schedule_idle_close(self, seconds=IDLE_CLOSE_SECONDS):
        self._cancel_idle_close()
        self.idle_close_task = asyncio.create_task(self._close_after_idle(seconds))

    async def close_now(self):
        """Đóng ngay, không chờ hết idle timer — dùng khi biết chắc 1 lần chạy (Run tất cả/Run
        nhóm) đã xong, không cần giữ cửa sổ mở thêm vô ích."""
        self._cancel_idle_close()
        await self._do_close()

    async def _close_after_idle(self, seconds):
        try:
            await asyncio.sleep(seconds)
        except asyncio.CancelledError:
            return
        await self._do_close()

    async def _do_close(self):
        async with self._lock:
            # tracing.stop() lỗi (context đã bị đóng do user tự tắt cửa sổ trước khi idle timer
            # chạy, hoặc tracing.start() ở _ensure_ready() lỡ không chạy được nhưng self.context
            # vẫn được gán) KHÔNG được phép chặn browser.close()/playwright.stop() phía dưới —
            # nếu không, self.browser/self.playwright vẫn bị set None ngay sau block này dù tiến
            # trình Playwright driver THẬT (OS-level) chưa hề được đóng, mồ côi vĩnh viễn. Tách
            # try/except riêng + bọc timeout 30s (giống _TRACING_CALL_TIMEOUT_SECONDS ở
            # browser_trace.py) vì tracing.stop() trên 1 cửa sổ Chromium đã mất focus/đã chết có
            # thể treo vô thời hạn không raise gì — mà lệnh này đang giữ self._lock, treo ở đây sẽ
            # làm nghẽn MỌI module dùng chung session này.
            for ctx in [self.context] + [p.context for p in self.isolated_pages.values()]:
                if ctx:
                    try:
                        await asyncio.wait_for(ctx.tracing.stop(), timeout=30)
                    except Exception:
                        pass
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
            self.pages = {}
            self.isolated_pages = {}
            self.idle_close_task = None


shared_browser = _SharedBrowser()



def on_cs_host(page, root_url):
    """True nếu trang đang ở đúng host CS Tool (root_url). Vòng chờ đăng nhập chỉ nên `goto(root)` lại
    khi đang ở host CS Tool; nếu cửa sổ đang ở trang đăng nhập SSO (host khác) thì điều hướng đi sẽ
    làm trang tải lại liên tục (nháy) và cắt ngang bước Face/PIN của người vận hành."""
    from urllib.parse import urlparse
    try:
        return urlparse(page.url).netloc == urlparse(root_url).netloc
    except Exception:
        return True


def make_session(name):
    """Tạo 1 _Session generic cho module chỉ cần đúng 1 tab riêng trong shared_browser (không
    có tab phụ nào khác như browser_outapp.py's submit_page) — gộp boilerplate đang lặp giống
    hệt nhau ở browser_tpe.py/browser_freeze.py/browser_recovery.py/browser_userquery.py."""

    class _Session:
        def __init__(self):
            self.page = None

        async def ensure_ready(self):
            self.page = await shared_browser.get_page(name)

        @property
        def context(self):
            return shared_browser.context

        async def save_state(self):
            await shared_browser.save_state()

        def schedule_idle_close(self):
            # Mọi module dựng qua make_session() (freeze/recovery/userquery/tpe) đều là TC
            # "1-nút" (không phải luồng nhiều bước cần người vận hành đọc/quyết định giữa chừng
            # như Out-App Ticket's ①②③, module đó có _Session riêng, không qua đây) — dùng
            # ngưỡng ngắn hơn IDLE_CLOSE_SECONDS_SINGLE_TC.
            shared_browser.schedule_idle_close(IDLE_CLOSE_SECONDS_SINGLE_TC)

    return _Session()
