# Migrate browser_tpe.py / browser_freeze.py / browser_recovery.py sang shared browser session

*(Bản tiếng Việt của [2026-08-20-shared-session-migration-design.md](2026-08-20-shared-session-migration-design.md) — bản tiếng Anh là bản chính thức khi có khác biệt.)*

## Vấn đề

`browser_shared_session.py` (`apps/ce_workflow_agent/`) cung cấp 1 `BrowserContext`
Chromium dùng chung mà nhiều module `browser_*.py` có thể dùng đồng thời qua
`get_page(name)` — mỗi module có 1 tab riêng trong cùng 1 cửa sổ thay vì tự launch 1
tiến trình Chromium riêng. `browser_outapp.py` và `browser_userquery.py` đã migrate
sang pattern này (commit `3ab10a2`/`c9970be`). 3 module chưa migrate:
`browser_tpe.py`, `browser_freeze.py`, `browser_recovery.py` — mỗi module vẫn tự
launch `playwright`/`browser`/`context`/`page` riêng qua class `_Session` của mình,
với boilerplate gần như giống hệt nhau (`ensure_ready`, `save_state`,
`schedule_idle_close`, `_close_after_idle`) lặp lại 3 lần. Nếu operator chạy 1 luồng
đụng tới 1 trong 3 module này cùng lúc với `browser_outapp.py`/`browser_userquery.py`
trong cùng 1 session (hiện chưa ghi nhận xảy ra, nhưng mục đích cả việc migrate
shared-session chính là để tránh đúng kiểu bất ngờ "2 cửa sổ Chromium cho 1 test
case"), module chưa migrate sẽ mở thêm 1 cửa sổ thứ hai.

## Phạm vi

Migrate cả 3 module còn lại sang đúng pattern shared-session đã chứng minh đúng ở
`browser_outapp.py`/`browser_userquery.py`. Không đổi hành vi action nghiệp vụ thật
của bất kỳ module nào (`search_transactions`, `create_ticket`, `create_request`) —
chỉ đổi cách lấy/đóng browser/context/page.

## Thiết kế

**Class `_Session` mỗi module**, giống hệt nhau ở cả 3 file (theo đúng khuôn mẫu
`_Session` của `browser_outapp.py`):

```python
class _Session:
    def __init__(self):
        self.page = None

    async def ensure_ready(self):
        self.page = await shared_session.shared_browser.get_page("<tên-tab>")

    @property
    def context(self):
        return shared_session.shared_browser.context

    async def save_state(self):
        await shared_session.shared_browser.save_state()

    def schedule_idle_close(self):
        shared_session.shared_browser.schedule_idle_close()
```

Tên tab (khớp quy ước `"outapp"`/`"userquery"` đã có — ngắn, theo tên feature, chữ
thường): `"tpe"`, `"freeze"`, `"recovery"`.

**Xoá khỏi mỗi trong 3 file** (giờ dư thừa — đã xử lý tập trung đúng 1 chỗ trong
`browser_shared_session.py`):
- Hằng số module `STATE_PATH` và chỗ dùng nó trong `save_state`/`ensure_ready`.
- Hằng số module `IDLE_CLOSE_SECONDS`.
- Hàm `_close_after_idle()` và phần quản lý `idle_close_task`/`_cancel_idle_close`.
- Dòng `await self.context.tracing.start(screenshots=True, snapshots=True, sources=True)`
  hiện có trong `ensure_ready()` của cả 3 file (được thêm bởi plan trace-on-failure
  trước đó, Task 2). **Bắt buộc phải xoá, không được để lại song song với
  `ensure_ready` mới** — `browser_shared_session.py` đã tự gọi `tracing.start()` đúng
  1 lần cho context dùng chung; nếu 1 trong 3 module này vẫn tự gọi lại, Playwright sẽ
  báo lỗi ("tracing has already been started") ngay khi có 2 module chạy trong cùng 1
  tiến trình sau khi context dùng chung đã tồn tại. Đây là rủi ro sắc nhất của lần
  migrate này: sẽ không lộ ra ở `compileall` hay bộ unit test (không có test nào chạy
  Playwright thật), chỉ lộ khi chạy thật — đúng kiểu bug mà Task 7 của plan tracing
  từng gặp và phải sửa (thiếu property `context`, khác lỗi này, nhưng cùng bài học
  "chỉ chạy thật mới bắt được").

**Xoá import**: `from playwright.async_api import async_playwright` (không còn dùng
trực tiếp ở cả 3 file này nữa).

**Thêm import**: `import browser_shared_session as shared_session`.

**Không đổi ở mỗi file**: `_ensure_logged_in()`, hàm hành động nghiệp vụ chính của
module (`search_transactions()` / `create_ticket()` / `create_request()`), mọi hàm
helper (`_select_by_index()`, `_select_by_text()`,...), và phần wiring
`browser_trace.traced_action(_session.context, ...)` đã thêm bởi plan tracing trước
đó — vẫn hoạt động bình thường không đổi vì `_session.context` vẫn trỏ tới 1
`BrowserContext` hợp lệ, chỉ khác là giờ là context dùng chung thay vì context riêng.

## Testing

Assistant không có quyền truy cập CS Tool thật — giống mọi thay đổi browser
automation khác trong repo này, cần chạy thật để xác nhận. Cụ thể:

- `compileall` và bộ `unittest` hiện có chỉ bắt lỗi cú pháp; không chạy Playwright
  thật nên **không thể** bắt được lỗi gọi `tracing.start()` 2 lần hay thiếu property
  `context` (đúng 2 rủi ro nêu ở trên).
- Verify thủ công theo từng module: chạy thử action của mỗi module 1 lần qua web UI
  trong cửa sổ Chromium hiện, xác nhận thành công và dùng lại đúng cửa sổ dùng chung
  (không mở thêm cửa sổ Chromium thứ hai) thay vì tự launch cửa sổ riêng.
- Ngoài ra: chạy ít nhất 2 trong 3 module này liên tiếp (hoặc 1 trong 3 module cùng
  với `browser_outapp.py`/`browser_userquery.py`) trong cùng 1 tiến trình server để
  xác nhận module chạy sau KHÔNG bị lỗi "tracing has already been started" — đây là
  kiểu lỗi duy nhất cần đúng 2 module đã chạy trong cùng 1 tiến trình mới lộ ra, nên
  test riêng lẻ từng module sẽ không bắt được.

## Ngoài phạm vi

- Không đổi logic nghiệp vụ, selector, hay thông báo lỗi của bất kỳ module nào.
- Không đổi bản thân `browser_shared_session.py`.
- Không đổi phần wiring trace-on-failure đã có sẵn ở 3 file này (từ plan trước) ngoài
  việc xoá dòng `tracing.start()` dư thừa khỏi mỗi `ensure_ready()`.
- Locator canary/smoke-check và staleness badge cho regression case vẫn là 2
  sub-project riêng, hoãn lại (theo đúng danh sách 4 ý tưởng cải thiện đã bàn trước
  đó).
