"""Playwright chunked-trace helper dùng chung cho mọi module browser_*.py. Lưu 1 đoạn trace
(`tracing.start_chunk`/`stop_chunk`) CHỈ khi action thất bại — khớp chính sách debug dump
_debug_*.png/html hiện có (không tốn disk cho các lần chạy pass). Dùng chunk thay vì
tracing.start()/stop() toàn context vì browser_outapp.py/browser_userquery.py dùng CHUNG 1
BrowserContext qua browser_shared_session.py — 2 module không thể mỗi bên tự start()/stop()
toàn context mà không đè lên nhau. Xem spec:
docs/superpowers/specs/2026-08-20-browser-automation-tracing-design.md.

`context.tracing.start(...)` (khởi động tracing tổng, chỉ gọi 1 lần khi tạo context) là trách
nhiệm của từng module/browser_shared_session.py, KHÔNG nằm trong helper này.
"""

import contextlib


async def start_chunk(context, name):
    """Khởi động chunk tracing mới. Không bao giờ raise — tracing chỉ là công cụ chẩn đoán phụ
    trợ, lỗi ở đây không được che lấp action thật."""
    try:
        await context.tracing.start_chunk(name=name)
    except Exception:
        pass


async def discard_chunk(context):
    """Kết thúc chunk hiện tại, KHÔNG ghi file (dùng khi action thành công)."""
    try:
        await context.tracing.stop_chunk()
    except Exception:
        pass


async def save_chunk_on_failure(context, path):
    """Kết thúc chunk hiện tại, ghi ra `path` (dùng khi action raise). Không bao giờ raise —
    tracing chỉ là công cụ chẩn đoán phụ trợ, lỗi ở đây không được che lấp lỗi thật của action."""
    try:
        await context.tracing.stop_chunk(path=str(path))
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
