"""Playwright chunked-trace helper dùng chung cho mọi module browser_*.py. Lưu 1 đoạn trace
(`tracing.start_chunk`/`stop_chunk`) CHỈ khi action thất bại — khớp chính sách debug dump
_debug_*.png/html hiện có (không tốn disk cho các lần chạy pass). Dùng chunk thay vì
tracing.start()/stop() toàn context vì cả 5 module browser_*.py dùng CHUNG 1 BrowserContext qua
browser_shared_session.py — nhiều module không thể mỗi bên tự start()/stop() toàn context mà
không đè lên nhau. Xem spec:
docs/superpowers/specs/2026-08-20-browser-automation-tracing-design.md.

`context.tracing.start(...)` (khởi động tracing tổng, chỉ gọi 1 lần khi tạo context) là trách
nhiệm của từng module/browser_shared_session.py, KHÔNG nằm trong helper này.

GIỚI HẠN ĐÃ BIẾT: chunking giảm nhưng không loại bỏ hoàn toàn rủi ro va chạm nếu 2 request thật
cùng lúc chạm context dùng chung — 1 trace lưu ra có thể lẫn event của action khác đang chạy
song song. Không ảnh hưởng tới đúng/sai của action (mọi lỗi tracing đều bị nuốt), chỉ ảnh hưởng
độ tin cậy của trace lúc debug.
"""

import asyncio
import contextlib

# Bound every underlying Playwright tracing call so a headed Chromium that has lost OS focus
# (the documented hang-forever-with-no-exception failure mode this whole tracing feature exists
# to help diagnose) can't make these "never raise" helpers block the caller's own
# asyncio.wait_for(...) guard forever. asyncio.TimeoutError is an Exception subclass, so it is
# still swallowed by the existing except Exception blocks below.
_TRACING_CALL_TIMEOUT_SECONDS = 30


async def start_chunk(context, name):
    """Khởi động chunk tracing mới. Không bao giờ raise — tracing chỉ là công cụ chẩn đoán phụ
    trợ, lỗi ở đây không được che lấp action thật."""
    try:
        # `title=` is what Playwright actually shows in the Trace Viewer; `name=` only sets an
        # intermediate trace-file prefix and is never displayed. Passing both is harmless — keep
        # `name=` for the file-prefix side effect, but `title=` is the one operators need to see
        # which of several chunks (e.g. all 11 browser_userquery.py actions share one trace file)
        # produced a given trace.
        await asyncio.wait_for(
            context.tracing.start_chunk(name=name, title=name),
            timeout=_TRACING_CALL_TIMEOUT_SECONDS,
        )
    except Exception:
        pass


async def discard_chunk(context):
    """Kết thúc chunk hiện tại, KHÔNG ghi file (dùng khi action thành công)."""
    try:
        await asyncio.wait_for(context.tracing.stop_chunk(), timeout=_TRACING_CALL_TIMEOUT_SECONDS)
    except Exception:
        pass


async def save_chunk_on_failure(context, path):
    """Kết thúc chunk hiện tại, ghi ra `path` (dùng khi action raise). Không bao giờ raise —
    tracing chỉ là công cụ chẩn đoán phụ trợ, lỗi ở đây không được che lấp lỗi thật của action."""
    try:
        await asyncio.wait_for(
            context.tracing.stop_chunk(path=str(path)),
            timeout=_TRACING_CALL_TIMEOUT_SECONDS,
        )
    except Exception:
        pass


@contextlib.asynccontextmanager
async def traced_action(context, name, debug_path):
    """Bọc 1 action bằng 1 chunk trace riêng trên `context`: lưu ra `debug_path` nếu action bên
    trong `async with` raise, discard (không ghi file) nếu thành công. Luôn re-raise exception
    gốc — không nuốt lỗi của action, chỉ thêm side effect lưu trace trước khi lỗi tiếp tục lan
    lên except block của caller (nơi vẫn chụp screenshot/HTML như cũ)."""
    await start_chunk(context, name)
    try:
        yield
    except BaseException:
        await save_chunk_on_failure(context, debug_path)
        raise
    else:
        await discard_chunk(context)
