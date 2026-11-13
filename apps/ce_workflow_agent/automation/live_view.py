"""Phát hình tab robot đang chạy về web app (xem trực tiếp như video).

Dùng CDP `Page.startScreencast` trên tab đang hoạt động của browser dùng chung; mỗi frame JPEG
được giữ lại, route `/live-view/stream` (SSE) đẩy về trang. Chỉ là chế độ XEM: mọi lỗi ở đây bị
nuốt, không bao giờ làm hỏng lần chạy test. Cửa sổ Chromium thật vẫn mở song song."""

import asyncio


class LiveView:
    def __init__(self):
        self.page = None
        self.cdp = None
        self.frame = None  # bytes JPEG mới nhất, dạng base64 (str)
        self.seq = 0
        self._changed = asyncio.Event()

    async def watch(self, page):
        """Chuyển phát hình sang `page` (bỏ qua nếu đang phát đúng tab này)."""
        if page is self.page:
            return
        await self.stop()
        try:
            cdp = await page.context.new_cdp_session(page)

            async def on_frame(params):
                self.frame = params["data"]
                self.seq += 1
                self._changed.set()
                try:
                    await cdp.send("Page.screencastFrameAck", {"sessionId": params["sessionId"]})
                except Exception:
                    pass

            cdp.on("Page.screencastFrame", on_frame)
            await cdp.send("Page.startScreencast", {
                "format": "jpeg", "quality": 55, "maxWidth": 1280, "maxHeight": 800,
                "everyNthFrame": 1,
            })
            self.page, self.cdp = page, cdp
        except Exception:
            self.page = self.cdp = None

    async def stop(self):
        cdp, self.page, self.cdp = self.cdp, None, None
        if cdp is not None:
            try:
                await cdp.send("Page.stopScreencast")
                await cdp.detach()
            except Exception:
                pass

    async def next_frame(self, last_seq, timeout=15):
        """Chờ frame mới hơn `last_seq`; trả (seq, base64|None). Hết timeout trả (last_seq, None)."""
        if self.seq == last_seq:
            self._changed.clear()
            try:
                await asyncio.wait_for(self._changed.wait(), timeout)
            except asyncio.TimeoutError:
                return last_seq, None
        return self.seq, self.frame


live_view = LiveView()
