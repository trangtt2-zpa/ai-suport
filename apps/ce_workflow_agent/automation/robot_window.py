"""Đặt cửa sổ Chromium THẬT của robot ở góc phải (dưới) cửa sổ trình duyệt đang mở web app.

Trang web gửi vị trí/kích thước cửa sổ của nó (screenX/Y, outerWidth/Height) khi bấm ▶ Run;
`apply()` dùng CDP `Browser.setWindowBounds` thu nhỏ và đặt cửa sổ robot đè lên góc đó.
Mặc định (BROWSER_WINDOW=max từ 2026-12-01) cửa sổ robot phóng to, không thu nhỏ: cửa sổ nhỏ làm CS Tool đổi layout
mobile nên locator (modal, ô tìm kiếm) timeout. Chỉ khi đặt BROWSER_WINDOW=webapp mới thu nhỏ vào góc cửa sổ web app;
chưa có toạ độ (chưa bấm Run từ web app) thì giữ cách phóng to / BROWSER_WINDOW=corner.
Mọi lỗi bị nuốt — đặt vị trí chỉ để tiện xem, không được làm hỏng lần chạy."""

import os

geometry = None  # {"x","y","w","h"} của cửa sổ webapp (đơn vị điểm màn hình)


def set_geometry(x, y, w, h):
    global geometry
    geometry = {"x": int(x), "y": int(y), "w": int(w), "h": int(h)}


def enabled():
    return os.getenv("BROWSER_WINDOW", "max").strip().lower() == "webapp"


def target_bounds():
    """Hình chữ nhật cửa sổ robot: góc phải-dưới của cửa sổ webapp, trừ lề 12px."""
    if not geometry or not enabled():
        return None
    try:
        w, h = (int(v) for v in os.getenv("BROWSER_WINDOW_SIZE", "760x520").lower().split("x"))
    except ValueError:
        w, h = 760, 520
    w = min(w, max(400, geometry["w"] - 24))
    h = min(h, max(300, geometry["h"] - 24))
    corner = os.getenv("BROWSER_WINDOW_CORNER", "bottom-right").strip().lower()
    left = geometry["x"] + geometry["w"] - w - 12
    top = geometry["y"] + (geometry["h"] - h - 12 if corner == "bottom-right" else 60)
    return {"left": max(0, left), "top": max(0, top), "width": w, "height": h}


async def apply(page):
    bounds = target_bounds()
    if bounds is None:
        return
    try:
        cdp = await page.context.new_cdp_session(page)
        try:
            win = await cdp.send("Browser.getWindowForTarget")
            await cdp.send("Browser.setWindowBounds", {
                "windowId": win["windowId"], "bounds": {"windowState": "normal"},
            })
            await cdp.send("Browser.setWindowBounds", {
                "windowId": win["windowId"], "bounds": bounds,
            })
        finally:
            await cdp.detach()
    except Exception:
        pass


async def apply_all(pages):
    for page in pages:
        try:
            if not page.is_closed():
                await apply(page)
        except Exception:
            pass
