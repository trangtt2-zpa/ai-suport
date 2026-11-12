"""Trang công cụ phụ (/tools)."""
from fastapi import APIRouter
from fastapi import Request, Depends, HTTPException
from automation import browser_locator_canary as canary
from services import service_smoke_history as smoke_history
from web_core import (
    render,
    require_login,
)
router = APIRouter()


@router.get("/tools/locator-canary")
async def locator_canary_page(request: Request, user: str = Depends(require_login)):
    """Trang Locator Canary (nhóm Tools) — kiểm tra độc lập xem 5 trang CS Tool chính còn hiển
    thị đúng anchor mà mỗi module browser_*.py mong đợi hay không. Không ảnh hưởng tới bất kỳ
    regression case thật nào, không tự sửa selector — chỉ báo cáo. Xem
    docs/superpowers/specs/2026-08-20-locator-canary-design.md."""
    return render(request, "locator_canary.html", section="locator-canary")

@router.post("/tools/locator-canary/run")
async def locator_canary_run(user: str = Depends(require_login)):
    try:
        response = await canary.run_all_checks()
        smoke_history.record(response, source="web")
        return response
    except Exception as e:
        # run_all_checks() không raise 1 typed error riêng cho lỗi hạ tầng (VD Chromium chưa
        # install/launch fail) như các module browser_* khác — bắt Exception rộng ở đây để
        # trả về 1 JSON lỗi tử tế thay vì để lộ 1 trang 500 plaintext mặc định của Starlette.
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/tools/locator-canary/history")
async def locator_canary_history(limit: int = 30, user: str = Depends(require_login)):
    """Lịch sử các lần chạy canary (mới nhất trước) — từ web, CLI và job chạy lịch."""
    return {"runs": smoke_history.recent(max(1, min(limit, 200)))}
