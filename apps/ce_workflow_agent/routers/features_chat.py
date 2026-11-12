"""Submit ticket, Livechat, Chatbot: chạy regression trên web end-user."""
from fastapi import APIRouter
from fastapi import Depends, HTTPException
from automation import browser_chatbot as bchatsvc
from web_core import require_login
from routers.features import (
    _recorded_run,
)
router = APIRouter()


# ── TPE - Thông tin giao dịch — cùng pattern "run" 1 hành động, hành động ĐỌC thuần như User Query.
@router.post("/features/submit-ticket/regression/{tc_id}/run")
async def submit_ticket_regression_run(tc_id: str, user: str = Depends(require_login)):
    async def _impl():
        if tc_id != "TC-01":
            raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
        try:
            return await bchatsvc.run_submit_ticket_flow()
        except bchatsvc.BrowserChatbotError as e:
            raise HTTPException(status_code=400, detail=str(e))
    return await _recorded_run("submit-ticket", tc_id, user, _impl)

@router.post("/features/livechat/regression/{tc_id}/run")
async def livechat_regression_run(tc_id: str, user: str = Depends(require_login)):
    async def _impl():
        if tc_id != "TC-01":
            raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
        try:
            return await bchatsvc.run_livechat_flow()
        except bchatsvc.BrowserChatbotError as e:
            raise HTTPException(status_code=400, detail=str(e))
    return await _recorded_run("livechat", tc_id, user, _impl)

@router.post("/features/chatbot/regression/{tc_id}/run")
async def chatbot_regression_run(tc_id: str, user: str = Depends(require_login)):
    return await _recorded_run("chatbot", tc_id, user, lambda: _chatbot_run_impl(tc_id))

async def _chatbot_run_impl(tc_id: str):
    runners = {"TC-01": bchatsvc.run_ticket_flow, "TC-04": bchatsvc.run_inapp_flow,
               "TC-02": bchatsvc.run_keys_flow, "TC-03": bchatsvc.run_vietqr_flow}
    if tc_id not in runners:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    try:
        return await runners[tc_id]()
    except bchatsvc.BrowserChatbotError as e:
        raise HTTPException(status_code=400, detail=str(e))
