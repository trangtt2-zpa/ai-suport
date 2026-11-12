"""Lõi chạy regression sinh từ bộ test design đã duyệt — dùng chung cho Phong toả số dư
(regression_freeze.py, TC-FB) và Thu hồi tiền (regression_recovery.py, TC-MR). Xem spec
docs/superpowers/specs/2026-10-05-money-recovery-regression-from-test-design-design.md.

Mỗi feature giữ registry HANDLERS + hàm mở trang riêng, rồi gọi run_case() ở đây: timeout tổng,
trace + screenshot khi lỗi, chặn chạy ngoài QC, và 1 khoá chung để mọi case TC-FB/TC-MR chạy tuần
tự trên cửa sổ Chromium dùng chung. Không bao gồm các TC cũ viết tay vẫn còn hiển thị song song
(Phong toả TC-01..05, Thu hồi TC-02/17/03/04) — nhóm đó chạy ngoài khoá này (review Final findings
2026-10-05)."""

import asyncio
import time
import weakref
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from automation import browser_trace
from automation import test_fixture as tfix

CASE_TIMEOUT_S = 300
# Chặn trên cho screenshot/HTML dump sau lỗi: chạy sống Phong toả Task 10 (mất mạng nội bộ giữa
# chừng), page.content() treo ~11 phút SAU khi case đã timeout, giữ cả request "Run" tới 986s.
DEBUG_DUMP_TIMEOUT_S = 30


class CaseAbort(Exception):
    """Không kiểm tra tiếp được (vd không tạo được ticket) — các kiểm tra trước đó vẫn giữ."""


class Ctx:
    def __init__(self, page, fixture, tc_id):
        self.page = page
        self.fixture = fixture
        self.tc_id = tc_id
        self.description = f"Test tự động - CE Agent regression {tc_id}"
        self.checks = []
        self._lines = []

    def check(self, name, expected, actual, ok=None):
        passed = bool(expected == actual) if ok is None else bool(ok)
        item = {"check": name, "expected": str(expected), "actual": str(actual), "ok": passed}
        self.checks.append(item)
        line = f"{'✅' if passed else '❌'} {name}: {actual}"
        self._lines.append(line if passed else f"{line} (mong đợi: {expected})")

    def note(self, text):
        self._lines.append(f"ℹ️ {text}")

    def fail_line(self, text):
        self._lines.append(f"❌ {text}")

    async def fresh_user(self, amount=100_000):
        user_id = await asyncio.to_thread(self.fixture.fresh_user, amount)
        # Mọi user test tạo trong case phải hiện ở kết quả chạy để dọn / truy vết sau này.
        self.note(f"User test tạo mới: {user_id}")
        return user_id

    async def shared_user(self):
        return await asyncio.to_thread(self.fixture.shared_user)


def summarize(ctx, error=None):
    if error:
        ctx.fail_line(error)
    ok = bool(ctx.checks) and all(c["ok"] for c in ctx.checks) and not error
    if not ctx.checks and not error:
        ctx.fail_line("Handler không ghi kiểm tra nào")
    return {"status": "pass" if ok else "fail", "actual": "\n".join(ctx._lines)}


# Mỗi lần chỉ 1 case TC-FB/TC-MR chạy: 2 feature này dùng chung 1 cửa sổ Chromium, 2 người bấm
# Run cùng lúc sẽ cùng điều khiển trình duyệt. Lock tạo theo từng event loop (asyncio.Lock gắn
# với loop ở lần chờ đầu tiên; test chạy nhiều loop khác nhau). Các TC cũ viết tay còn hiển thị
# song song (Phong toả: TC-01..05; Thu hồi: TC-02, 17, 03, 04) không qua run_case() này nên
# KHÔNG nằm trong khoá này.
_RUN_LOCKS = weakref.WeakKeyDictionary()


def run_lock():
    loop = asyncio.get_running_loop()
    lock = _RUN_LOCKS.get(loop)
    if lock is None:
        lock = _RUN_LOCKS[loop] = asyncio.Lock()
    return lock


def non_qc_reason(url, label):
    """Chỉ chạy trên CS Tool QC: host của CS_URL phải bắt đầu bằng "qc-". Trả về lý do từ chối,
    hoặc None nếu được chạy."""
    host = urlparse(url).hostname or ""
    if host.startswith("qc-"):
        return None
    return (f"Từ chối chạy: regression {label} chỉ chạy trên QC (host CS_URL phải bắt đầu bằng "
            f"\"qc-\"), CS_URL hiện là {url}")


async def dump_debug(page, debug_prefix, timeout_s):
    async def dump():
        await page.screenshot(path=f"{debug_prefix}.png", full_page=True)
        with open(f"{debug_prefix}.html", "w", encoding="utf-8") as f:
            f.write(await page.content())
    try:
        await asyncio.wait_for(dump(), timeout=timeout_s)
    except Exception:
        pass


async def run_case(tc_id, handlers, *, fixture, open_page, cs_url, label, trace_name, debug_prefix,
                   timeout_s=CASE_TIMEOUT_S, dump_timeout_s=DEBUG_DUMP_TIMEOUT_S, on_finish=None):
    fn = handlers[tc_id]
    refused = non_qc_reason(cs_url, label)
    if refused:
        ctx = Ctx(None, fixture, tc_id)
        return {**summarize(ctx, refused), "checks": ctx.checks,
                "started_at": datetime.now().isoformat(timespec="seconds"), "duration_s": 0.0}
    async with run_lock():
        return await _run_locked(tc_id, fn, fixture, open_page, trace_name, debug_prefix,
                                 timeout_s, dump_timeout_s, on_finish)


async def _run_locked(tc_id, fn, fixture, open_page, trace_name, debug_prefix, timeout_s,
                      dump_timeout_s, on_finish):
    started = datetime.now()
    t0 = time.monotonic()
    ctx = Ctx(None, fixture, tc_id)
    error = None
    # Gắn tc_id vào tên file debug: debug_prefix cố định 1 path/feature nên "Run tất cả" (nhiều
    # case liên tiếp) sẽ để case lỗi sau đè screenshot/HTML/trace của case lỗi trước (review Final
    # findings 2026-10-05).
    debug_prefix_tc = f"{debug_prefix}_{tc_id}"
    try:
        try:
            ctx.page = page = await open_page()
        except Exception as e:
            # Lỗi mở Chromium / đăng nhập: vẫn trả kết quả FAIL (route ghi được lịch sử) thay vì
            # để exception lọt ra thành HTTP 500 dạng text.
            error = f"Lỗi mở trình duyệt / đăng nhập CS Tool: {e}"
        else:
            try:
                async with browser_trace.traced_action(
                    page.context, name=f"{trace_name}-{tc_id}",
                    debug_path=Path(f"{debug_prefix_tc}_trace.zip"),
                ):
                    await asyncio.wait_for(fn(ctx), timeout=timeout_s)
            except CaseAbort as e:
                error = f"Dừng: {e}"
            except tfix.FixtureError as e:
                error = str(e)
            except asyncio.TimeoutError:
                error = f"Timeout sau {timeout_s}s — cửa sổ Chromium có thể bị che/mất focus"
                await dump_debug(page, debug_prefix_tc, dump_timeout_s)
            except Exception as e:
                error = f"Lỗi automation (không phải kết quả nghiệp vụ): {e}"
                await dump_debug(page, debug_prefix_tc, dump_timeout_s)
    finally:
        if on_finish:
            on_finish()
    return {**summarize(ctx, error), "checks": ctx.checks,
            "started_at": started.isoformat(timespec="seconds"),
            "duration_s": round(time.monotonic() - t0, 1)}
