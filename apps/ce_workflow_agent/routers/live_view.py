"""Xem trực tiếp cửa sổ robot ngay trong web app (SSE, mỗi sự kiện là 1 frame JPEG base64)."""
import asyncio

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from automation.live_view import live_view
from web_core import require_login

router = APIRouter()


@router.get("/live-view/stream")
async def live_view_stream(request: Request, user: str = Depends(require_login)):
    async def events():
        seq = -1
        if live_view.frame:  # gửi ngay frame cuối để khung không trống
            seq, frame = live_view.seq, live_view.frame
            yield f"data: {frame}\n\n"
        while not await request.is_disconnected():
            seq, frame = await live_view.next_frame(seq)
            if frame is None:
                yield ": keepalive\n\n"
                continue
            yield f"data: {frame}\n\n"
            await asyncio.sleep(0.12)  # ~8 khung/giây là đủ để theo dõi

    return StreamingResponse(
        events(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
