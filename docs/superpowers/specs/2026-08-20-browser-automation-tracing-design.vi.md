# Playwright trace-on-failure cho CS Tool browser automation

*(Bản tiếng Việt của [2026-08-20-browser-automation-tracing-design.md](2026-08-20-browser-automation-tracing-design.md) — bản tiếng Anh là bản chính thức khi có khác biệt.)*

## Vấn đề

Khi 1 hành động automated trong `browser_*.py` bị treo hoặc lỗi giữa chừng,
công cụ chẩn đoán duy nhất hiện có là 1 cặp screenshot + HTML dump
(`_debug_<feature>.png`/`.html`, chỉ là 1 ảnh chụp tĩnh tại đúng thời điểm
lỗi). CLAUDE.md tự ghi lại 1 vụ (luồng Trust Thẻ của `browser_outapp.py`) mà
việc treo do mất focus phải mất ~40 phút mới tìm ra nguyên nhân, vì 1
screenshot tĩnh không cho biết *action nào* đang bị kẹt hay chuyện gì đã xảy
ra trước đó. Playwright Trace Viewer (timeline theo từng action, network,
console, DOM snapshot từng bước) sẽ giúp thấy ngay lập tức — dự án này wire
tính năng đó vào.

## Phạm vi

Thêm khả năng capture trace cho hàm hành động chính của cả 6 module
automated, **chỉ ghi ra đĩa khi action đó raise exception** (timeout hoặc
bất kỳ lỗi nào khác) — khớp với chính sách "chỉ xuất debug artifact khi
fail" đang có, để các lần chạy pass không sinh thêm file nào.

Các module và hàm hành động tương ứng:

- `browser_tpe.py` — `search_transactions()`
- `browser_freeze.py` — `create_ticket()`
- `browser_recovery.py` — `create_request()` (và `approve_until_success()`
  khi hàm đó được thêm sau này — nằm ngoài phạm vi ở đây)
- `browser_userquery.py` — `search_profile()`, cùng các hành động automated
  khác (`create_account_request()`, `toggle_mmf_lock()`,
  `review_kyc_post_check()`, `create_and_process_user_request()`)
- `browser_outapp.py` — `create_ticket()`, `submit_documents()`,
  `approve_ticket()` — 3 chunk riêng biệt, không gộp 1 trace cho cả 3 nút

## Vì sao dùng chunked tracing thay vì start/stop theo từng action

`browser_outapp.py` và `browser_userquery.py` dùng chung 1 `BrowserContext`
qua `browser_shared_session.py` (mỗi module 1 tab riêng, nhưng chung
context). Playwright chỉ cho phép 1 cặp `tracing.start()`/`stop()` toàn-context
sống tại 1 thời điểm — nếu 2 module (hoặc 2 request đồng thời của 2 operator
khác nhau) cùng gọi `start()`/`stop()` quanh action riêng của mình, chúng sẽ
đè lên nhau.

Cơ chế Playwright hỗ trợ đúng cho trường hợp này — nhiều đoạn trace độc lập,
có tên riêng, trên 1 context đang được trace liên tục — là
`tracing.start_chunk(name=...)` / `tracing.stop_chunk(path=...)`. Dự án này
dùng chunking thống nhất cho cả 6 module (kể cả 3 module hiện chưa dùng
chung context), để cơ chế này không phải đổi khi 3 module đó được migrate
sang shared session sau này (1 sub-project riêng, đã được hoãn lại).

## Thiết kế

**1 module helper dùng chung mới**: `apps/ce_workflow_agent/browser_trace.py`

```python
async def start_chunk(context, name):
    await context.tracing.start_chunk(name=name)

async def save_chunk_on_failure(context, path):
    await context.tracing.stop_chunk(path=path)

async def discard_chunk(context):
    await context.tracing.stop_chunk()  # path=None -> discarded
```

Cố tình tách thành module riêng, độc lập với `browser_shared_session.py` —
3 module có `_Session` riêng cũng cần đúng 2 lời gọi này mà không phải phụ
thuộc vào việc refactor shared-session.

**Thiết lập theo từng session** (mỗi `_Session.ensure_ready()` /
`_SharedBrowser._ensure_ready()`): sau khi tạo `BrowserContext`, gọi
`context.tracing.start(screenshots=True, snapshots=True, sources=True)`
đúng 1 lần. Không gọi `tracing.stop()` trên nó trừ khi chính context bị tear
down (idle-close), để đối xứng — chunk mới là thứ được lưu hoặc discard theo
từng action.

**Wiring theo từng action** (mọi hàm liệt kê ở trên): bọc quanh try/except
hiện có (đang chụp screenshot + HTML dump):

1. Trước khi chạy action: `await start_chunk(context, name="<feature>-<action>")`.
2. Khi thành công: `await discard_chunk(context)` — không ghi file nào.
3. Trong các nhánh except timeout/exception hiện có (đúng nhánh đang gọi
   screenshot + HTML dump): `await save_chunk_on_failure(context, path=debug_dir / "_debug_<feature>_trace.zip")`.

Tên file khớp đúng pattern `_debug_<feature>.png`/`.html` hiện có — 1 tên
file cố định mỗi module (hoặc mỗi hành động của outapp-ticket:
`_debug_outapp_create_trace.zip`, `_debug_outapp_submit_trace.zip`,
`_debug_outapp_approve_trace.zip`), ghi đè mỗi lần fail. Không có lịch sử
theo timestamp, không cần logic retention/dọn dẹp.

**Cách xem trace**: `playwright show-trace apps/ce_workflow_agent/_debug_<feature>_trace.zip`
(có sẵn cùng `playwright install chromium`, không upload lên bất kỳ dịch vụ
ngoài nào — nhất quán với việc giữ dữ liệu CS Tool không ra khỏi hạ tầng nội
bộ, theo đúng tinh thần đã bàn ở phần đánh giá công cụ AI-locator trước đó).

## Xử lý lỗi

Nếu chính `start_chunk`/`stop_chunk` bị lỗi (lỗi ở tầng tracing), bắt và bỏ
qua bên trong helper — tracing chỉ là công cụ chẩn đoán phụ trợ, không bao
giờ được phép làm fail hoặc che lấp kết quả thật của action. Screenshot/HTML
dump hiện có vẫn giữ nguyên làm fallback không phụ thuộc vào việc tracing có
chạy đúng hay không.

## Testing

Assistant không có quyền truy cập CS Tool thật, nên — giống mọi thay đổi
browser automation khác trong repo này — cần chạy thật để xác nhận:

- Xác nhận `start_chunk`/`stop_chunk` hoạt động đúng với phiên bản Playwright
  đã cài (kiểm tra `apps/ce_workflow_agent/requirements.txt` có pin bản đủ
  mới để hỗ trợ chunked tracing — đã kiểm tra: đang cài `1.61.0`, hỗ trợ
  tốt).
- Cố tình kích hoạt 1 lỗi thật (vd sai selector có chủ đích hoặc ép timeout)
  cho mỗi module, xác nhận file trace được ghi ra và mở đúng bằng
  `playwright show-trace`.
- Xác nhận 1 lần chạy thành công không để lại file `_trace.zip` nào.

`python -m compileall` và bộ `unittest` hiện có chỉ kiểm tra cú pháp/import
đúng — không exercise hành vi browser thật, khớp với testing convention hiện
tại của repo.

## Ngoài phạm vi

- Không đổi trạng thái migrate của `browser_shared_session.py` (sub-project
  riêng, đã hoãn lại).
- Không làm locator canary/smoke-check, không làm staleness badge —
  các sub-project riêng.
- Không capture trace khi thành công, không có lịch sử/retention theo
  timestamp (theo các lựa chọn đã chốt lúc brainstorming).
