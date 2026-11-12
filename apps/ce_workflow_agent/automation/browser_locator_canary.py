"""Locator canary — kiểm tra ĐỘC LẬP xem 5 trang CS Tool chính (mỗi trang 1 module
browser_*.py dùng) còn hiển thị đúng "mỏ neo" (nút/field) mà module đó mong đợi sau khi đăng
nhập hay không. KHÔNG chạy bất kỳ hành động nghiệp vụ thật nào (không tạo ticket, không submit)
— chỉ goto() rồi kiểm tra 1 locator. KHÔNG tự sửa selector — chỉ báo cáo trạng thái
ok/not_logged_in/drift/error cho người bảo trì browser_*.py tự quyết định. Dùng 1 Chromium
headless RIÊNG (không qua browser_shared_session.py) để không tranh chấp cửa sổ/tab đang dùng
cho regression case thật đang chạy dở.

Xem spec: docs/superpowers/specs/2026-08-20-locator-canary-design.md
"""

import time

from playwright.async_api import async_playwright
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from automation import browser_shared_session
from automation import browser_outapp
from automation import browser_userquery
from automation import browser_tpe
from automation import browser_freeze
from automation import browser_recovery

TIMEOUT_MS = 8000

# Mỗi row's `url` import trực tiếp từ constant công khai của module thật (không bao giờ chép
# lại thành literal riêng) để canary không lệch pha khỏi 1 lần đổi URL thật. Mỗi row's
# anchor_description/locate lambda thì KHÔNG import từ _ensure_logged_in() (hàm private, gắn
# chặt với page/session riêng của module đó) — chỉ mirror lại bằng tay qua đọc code. Nếu
# anchor thật của 1 module đổi, bảng này cần cập nhật đúng 1 dòng tương ứng.
MODULES = [
    {
        "name": "outapp",
        "url": browser_outapp.OUTAPP_TICKET_CS_URL,
        "anchor_description": "nút 'Tạo Link'",
        "locate": lambda page: page.get_by_role("button", name="Tạo Link"),
    },
    {
        "name": "userquery",
        "url": browser_userquery.USER_QUERY_CS_URL,
        "anchor_description": "field '#type'",
        "locate": lambda page: page.locator('[id="type"]'),
    },
    {
        "name": "tpe",
        "url": browser_tpe.TPE_CS_URL,
        "anchor_description": "nút 'Tìm kiếm'",
        "locate": lambda page: page.get_by_role("button", name="Tìm kiếm", exact=True),
    },
    {
        "name": "freeze",
        "url": browser_freeze.FREEZE_BALANCE_CS_URL,
        "anchor_description": "nút 'Tạo yêu cầu'",
        "locate": lambda page: page.get_by_role("button", name="Tạo yêu cầu"),
    },
    {
        "name": "recovery",
        "url": browser_recovery.MONEY_RECOVERY_CS_URL,
        "anchor_description": "nút 'Tạo yêu cầu'",
        "locate": lambda page: page.get_by_role("button", name="Tạo yêu cầu", exact=True),
    },
]


def _elapsed_ms(start):
    return int((time.monotonic() - start) * 1000)


async def _classify_module(page, module, timeout_ms=TIMEOUT_MS):
    start = time.monotonic()
    try:
        await page.goto(module["url"], wait_until="domcontentloaded")
    except Exception as e:
        return {
            "name": module["name"], "url": module["url"], "status": "error",
            "detail": f"Lỗi điều hướng: {e}", "elapsed_ms": _elapsed_ms(start),
        }

    try:
        await module["locate"](page).wait_for(state="visible", timeout=timeout_ms)
        return {
            "name": module["name"], "url": module["url"], "status": "ok",
            "detail": "", "elapsed_ms": _elapsed_ms(start),
        }
    except PlaywrightTimeoutError:
        pass
    except Exception as e:
        return {
            "name": module["name"], "url": module["url"], "status": "error",
            "detail": f"Lỗi khi kiểm tra anchor: {e}", "elapsed_ms": _elapsed_ms(start),
        }

    # URL không còn khớp target của module → dấu hiệu mạnh là đã bị redirect sang 1 luồng đăng
    # nhập (SSO login page, CS Tool root, ...), bất kể trang đó hiển thị text gì. Chỉ khi URL
    # vẫn khớp target mới fallback sang probe text "Login" (trường hợp CS Tool hiện login prompt
    # ngay trong trang, không redirect) — probe text là substring không phân biệt hoa/thường nên
    # dễ dính false positive (VD "Last login") nếu áp dụng vô điều kiện.
    not_logged_in = page.url.rstrip("/") != module["url"].rstrip("/")
    if not not_logged_in:
        try:
            not_logged_in = await page.get_by_text("Login", exact=False).count() > 0
        except Exception:
            not_logged_in = False

    if not_logged_in:
        return {
            "name": module["name"], "url": module["url"], "status": "not_logged_in",
            "detail": "Chưa đăng nhập.", "elapsed_ms": _elapsed_ms(start),
        }

    return {
        "name": module["name"], "url": module["url"], "status": "drift",
        "detail": f"Không tìm thấy {module['anchor_description']} — UI có thể đã đổi.",
        "elapsed_ms": _elapsed_ms(start),
    }


def _build_response(results):
    if results and all(r["status"] == "not_logged_in" for r in results):
        return {
            "collapsed": True,
            "message": (
                "Chưa đăng nhập trên session đã lưu — chạy 1 regression case thật trước để "
                "làm mới session, rồi thử lại."
            ),
            "results": results,
        }
    return {"collapsed": False, "message": None, "results": results}


async def run_all_checks():
    """Mở 1 Chromium headless riêng, kiểm tra tuần tự cả 5 module, đóng lại, trả kết quả. KHÔNG
    dùng browser_shared_session.py — tránh tranh chấp cửa sổ/tab với regression case thật đang
    chạy dở."""
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        storage_state = (
            str(browser_shared_session.STATE_PATH)
            if browser_shared_session.STATE_PATH.exists() else None
        )
        # KHÔNG truyền no_viewport=True: option đó chỉ có ý nghĩa khi đi kèm 1 cửa sổ thật có
        # kích thước (browser_shared_session.py dùng headless=False +
        # --start-maximized) — ở đây headless=True nên bỏ no_viewport để dùng viewport mặc định
        # 1280×720 của Playwright, khớp (hoặc rộng hơn) những gì các module thật render, tránh
        # 1 layout responsive antd ẩn mất anchor sau breakpoint và gây false drift.
        context = await browser.new_context(storage_state=storage_state)
        page = await context.new_page()
        results = [await _classify_module(page, module) for module in MODULES]
        await browser.close()

    return _build_response(results)
