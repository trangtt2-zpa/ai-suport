# Cleanup pass: các minor finding bị parked từ 4 plan trong session này

*(Bản tiếng Việt của [2026-08-21-cleanup-pass-design.md](2026-08-21-cleanup-pass-design.md) — bản tiếng Anh là bản chính thức khi có khác biệt.)*

## Vấn đề

Qua 4 plan implementation trong session này (trace-on-failure, shared-session migration,
locator canary, staleness badge), mỗi lần review tổng cuối cùng đều tìm ra vài Minor finding
được park lại đúng đắn (không chặn merge) thay vì kéo dài thêm vòng fix. Nếu để vậy lâu dài sẽ
tích tụ thành rot nhỏ: boilerplate lặp, 1 comment doc lỗi thời, 1 hằng số timing không còn khớp
đúng lý do sinh ra nó, và vài lỗ hổng correctness hẹp ở 2 tool mới (locator canary, staleness
badge). Không có gì trong đây chặn việc gì cả — đây là 1 lượt cleanup có chủ đích trên phần việc
đã ship và đã review.

Trước khi viết fix, mỗi finding được xác nhận lại với code **hiện tại** (không phải snapshot lúc
review chạy) — 2 finding hoá ra đã lỗi thời:
- Minor #5 của plan tracing ("CLAUDE.md vẫn mô tả mỗi module tự launch browser") — đã được sửa
  từ fix wave của plan locator-canary (commit `d76aefd`).
- Minor #4 của plan tracing / Minor #4 của plan shared-session ("không có `tracing.stop()` ở các
  đường teardown idle-close", ban đầu ghi "4 đường teardown") — sau khi migrate shared-session,
  giờ chỉ còn ĐÚNG 1 `_close_after_idle()` (trong `browser_shared_session.py`), không phải 4.
  Finding vẫn còn thật, chỉ đơn giản hơn để sửa so với mô tả ban đầu.

## Phạm vi

7 fix độc lập, gộp theo khu vực file. Mỗi fix đủ nhỏ để không cần sub-project riêng; 1 spec này
gộp cả 7, và plan implementation cho mỗi fix 1 task riêng để review/revert độc lập nhau được.

## Thiết kế

**1. Gộp boilerplate `_Session` lặp (4/5 module)**

`browser_tpe.py`, `browser_freeze.py`, `browser_recovery.py`, `browser_userquery.py` mỗi file
đều định nghĩa class `_Session` 12 dòng giống hệt nhau (chỉ khác tên tab string và docstring).
`browser_outapp.py` cố tình loại khỏi phạm vi này — `_Session` của nó có thêm attribute
`submit_page` mà 4 module kia không cần, ép nó vào 1 factory chung sẽ tạo ra abstraction xấu hơn
là giữ nguyên.

Thêm vào `browser_shared_session.py`:

```python
def make_session(name):
    """Tạo 1 _Session generic cho module chỉ cần đúng 1 tab riêng trong shared_browser (không
    có tab phụ nào khác như browser_outapp.py's submit_page) — gộp boilerplate đang lặp giống
    hệt nhau ở browser_tpe.py/browser_freeze.py/browser_recovery.py/browser_userquery.py."""

    class _Session:
        def __init__(self):
            self.page = None

        async def ensure_ready(self):
            self.page = await shared_browser.get_page(name)

        @property
        def context(self):
            return shared_browser.context

        async def save_state(self):
            await shared_browser.save_state()

        def schedule_idle_close(self):
            shared_browser.schedule_idle_close()

    return _Session()
```

Mỗi trong 4 module thay toàn bộ khối `class _Session: ...` và dòng `_session = _Session()` bằng
`_session = shared_session.make_session("<name>")`. Không đổi gì khác trong 4 file đó —
`_session.context`, `_session.page`,... vẫn được truy cập giống hệt bởi phần code còn lại của
mỗi module (bao gồm cả các chỗ gọi `browser_trace.traced_action(...)` đã wire sẵn).

**2. Sửa lệch timing idle-close**

`IDLE_CLOSE_SECONDS = 300` trong `browser_shared_session.py`, nhưng timeout hành động của mỗi
module là `300-360` giây (`ACTION_TIMEOUT_S`/`SEARCH_TIMEOUT_S`/`CREATE_TICKET_TIMEOUT_S`/...,
tất cả đều `360`). 1 action chạy lâu có thể bị đóng browser giữa chừng bởi idle timer trước khi
hết đúng 360s budget của nó. Tăng `IDLE_CLOSE_SECONDS` lên `420` — dư an toàn trên mọi ngưỡng
360s của các module.

**3. Thêm đối xứng `tracing.stop()` lúc teardown**

`_close_after_idle()` của `browser_shared_session.py` đóng browser mà không bao giờ gọi
`context.tracing.stop()` trước. Thêm vào (nuốt lỗi trong cùng `try/except` đang bọc
`browser.close()`/`playwright.stop()`) — đây chính là ý định spec thiết kế ban đầu đã ghi
("Không gọi `tracing.stop()` trừ khi context bị teardown") mà plan gốc chưa từng lên step cho.

**4. Sửa số module lỗi thời trong docstring `browser_trace.py`**

Docstring hiện vẫn ghi tracing tồn tại vì "browser_outapp.py/browser_userquery.py dùng CHUNG 1
BrowserContext" — đúng lúc viết, giờ đã lỗi thời vì cả 5 module đều dùng chung. Cập nhật phản ánh
đúng 5 module, thêm 1 câu ghi nhận giới hạn đã biết mà review cuối của plan shared-session từng
nêu: chunking giảm nhưng không loại bỏ hoàn toàn 1 va chạm thật nếu 2 request cùng lúc chạm
context dùng chung (trace lưu có thể lẫn event của action khác) — không ảnh hưởng tới đúng/sai
của action, chỉ ảnh hưởng độ tin cậy của trace.

**5. Document field `"verified"` và trace artifact trong `CLAUDE.md`**

2 phần thêm, đều là tài liệu:
- Gần đoạn mô tả pattern `"automated": "single"`: document `"verified": "YYYY-MM-DD"` là nguồn
  xác thực, có cấu trúc, máy đọc được, ghi lại lần cuối 1 regression case được xác nhận đúng
  trên CS Tool thật — còn các đoạn "Verify qua browser automation thật (ngày)" trong
  `docs/features/*.md` vẫn chỉ là tường thuật/lịch sử, không phải nguồn thứ 2 cần giữ đồng bộ
  (khớp với ưu tiên đã có của repo về 1 nguồn sự thật duy nhất).
- 1 ghi chú ngắn: lỗi ở `browser_*.py` giờ để lại thêm file `_debug_<feature>_trace.zip` cạnh
  screenshot/HTML dump hiện có, mở bằng `playwright show-trace <path>`.

**6. Locator canary: 3 fix nhỏ**

- **Timeout vs lỗi thật, hiện đang lẫn vào nhau**: `except Exception: pass` quanh
  `wait_for()` của anchor trong `_classify_module()` nuốt MỌI exception, không chỉ timeout,
  trước khi rơi xuống logic kiểm tra login/`drift`. 1 lỗi không phải timeout (vd trang crash) nên
  báo `status: "error"`, không phải `"drift"`. Fix: bắt riêng
  `playwright.async_api.TimeoutError` cho nhánh "tiếp tục kiểm tra"; để exception khác rơi vào
  `except Exception as e` bọc ngoài, trả `status: "error"`.
- **State nút chết**: `id="locator-canary-run-btn"` không được JS nào tham chiếu. Wire vào để
  disable lúc đang chạy, enable lại ở `finally` — tránh operator bấm 2 lần chạy chồng nhau.
- **Hygiene interpolation chưa escape**: bảng kết quả render `r.url`/`r.detail` thẳng vào
  `innerHTML`. Không phải lỗ hổng thật hôm nay (bảng `MODULES` cố định, route không nhận input
  user), nhưng thêm 1 hàm escape HTML nhỏ trước khi interpolate, đề phòng sau này 1 message lỗi
  Playwright chứa markup.

**7. Staleness badge: chuẩn hoá ngày hiển thị**

`_regression_case_staleness()` hiện trả nguyên string `"verified"` thô. `date.fromisoformat()`
của Python chấp nhận vài dạng hợp lệ nhưng không chuẩn (vd `"20260801"` không có gạch ngang) rồi
render thẳng không chuẩn hoá lên UI. Trả `verified_date.isoformat()` thay cho string thô, để
ngày hiển thị luôn đúng dạng chuẩn `YYYY-MM-DD` bất kể gõ kiểu gì.

## Cố tình không làm

- **`alert()` thô trong `locator_canary.html`**: đã ghi nhận là polish ưu tiên thấp ở review
  cuối, chính review đó cũng ghi không có sẵn UI thay thế (`CEDialog` là helper mở/đóng
  `<dialog>`, không phải component banner lỗi) — sửa đúng cách cần thiết kế UI mới, ngoài phạm
  vi 1 lượt cleanup.
- **`"verified"` ngày tương lai cho `days_since` âm**: review cuối đã đánh giá rõ là benign
  (typo năm tương lai là hướng lỗi an toàn) và chỉ ghi nhận cho đủ, không yêu cầu sửa.

## Testing

- Task 1 (factory `make_session`): test hiện có của 4 module bị ảnh hưởng không đổi (không đổi
  interface công khai) — bộ suite pass là tín hiệu đúng; không cần test mới cho 1 refactor thuần
  không có logic nhánh mới.
- Task 2 (`IDLE_CLOSE_SECONDS`): đổi 1 hằng số, không test riêng được ngoài bộ suite vẫn pass.
- Task 3 (`tracing.stop()` lúc teardown): tương tự — không có unit test nào trong repo này chạy
  teardown Playwright thật; bộ suite pass là đủ.
- Task 4-5 (docstring/CLAUDE.md): không test — đây là đổi văn bản.
- Task 6 (fix locator canary): phân biệt timeout-vs-lỗi thật unit test được với đúng pattern
  fake-Playwright-double hiện có (`test_browser_locator_canary.py`) — thêm case fake locator's
  `wait_for()` raise lỗi không phải timeout, assert `status == "error"`. Fix disable nút và
  escape HTML là đổi template/JS, kiểm tra theo đúng cách repo này đang kiểm tra nội dung
  template khác (test assertion trên string).
- Task 7 (chuẩn hoá ngày staleness): unit test được — thêm case `"verified"` là string ISO hợp
  lệ nhưng không chuẩn, assert `"verified"` trả về đúng dạng chuẩn.
