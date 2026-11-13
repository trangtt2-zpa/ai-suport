"""Nhận vị trí cửa sổ trình duyệt của web app để đặt cửa sổ robot vào góc phải của nó."""
from fastapi import APIRouter, Depends, Request

from automation import robot_window
from automation.browser_shared_session import shared_browser
from web_core import require_login

router = APIRouter()


@router.post("/robot-window")
async def robot_window_geometry(request: Request, user: str = Depends(require_login)):
    try:
        data = await request.json()
        robot_window.set_geometry(data["x"], data["y"], data["w"], data["h"])
    except Exception:
        return {"ok": False}
    await shared_browser.reapply_window()
    return {"ok": True, "bounds": robot_window.target_bounds()}
