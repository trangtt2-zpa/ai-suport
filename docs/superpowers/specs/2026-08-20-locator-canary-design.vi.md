# Locator canary cho CS Tool browser automation

*(Bản tiếng Việt của [2026-08-20-locator-canary-design.md](2026-08-20-locator-canary-design.md) — bản tiếng Anh là bản chính thức khi có khác biệt.)*

## Vấn đề

Khi UI của CS Tool đổi (đổi tên nút, đổi vị trí field, redesign trang), automation
`browser_*.py` sẽ bắt đầu lỗi/treo — nhưng hiện tại cách duy nhất để phát hiện là chờ ai đó
chạy 1 regression case thật rồi thấy nó fail. Cách này đắt: 1 lần chạy regression thật có thể
mất vài phút, và khi fail chỉ biết "có gì đó hỏng ở đâu đó trong luồng này", không biết cụ thể
"text nút login đã đổi". Dự án này thêm 1 công cụ kiểm tra nhẹ, đứng riêng — hoàn toàn tách khỏi
kết quả pass/fail của regression thật — định kỳ hoặc theo yêu cầu xác nhận trang CS Tool chính
của mỗi module còn hiển thị đúng "mỏ neo" mà code của module đó đang mong đợi tìm thấy, và báo
sớm drift cho người bảo trì `browser_*.py`.

Rõ ràng đây **không phải** công cụ tự sửa selector hay AI-driven locator-repair (đã bị từ chối ở
phần bàn thiết kế trước đó của dự án này): nếu canary âm thầm chọn 1 element mới khi element cũ
biến mất, nó sẽ che giấu đúng loại regression UI-thay-đổi mà bộ test thật sinh ra để bắt. Công
cụ này chỉ báo cáo; không bao giờ tự thích nghi hay tự sửa gì.

## Phạm vi

1 lần kiểm tra theo yêu cầu, kích hoạt bằng nút bấm trong web app hiện có
(`apps/ce_workflow_agent/`), bao phủ cả 5 module hành động: `browser_outapp.py`,
`browser_userquery.py`, `browser_tpe.py`, `browser_freeze.py`, `browser_recovery.py`.
(`browser_shared_session.py` là nơi giữ browser dùng chung, không phải module hành động có
trang CS Tool riêng — không nằm trong phạm vi kiểm tra này.)

## Thiết kế

**Module backend mới**: `apps/ce_workflow_agent/service_locator_canary.py`

- Tự launch 1 Chromium **riêng, độc lập**, headless — cố tình **không** qua singleton
  `shared_browser` của `browser_shared_session.py`, để việc kiểm tra này không bao giờ tranh
  chấp cửa sổ/tab dùng chung mà 1 luồng regression thật đang chạy dở (vd ①②③ Out-App Ticket) có
  thể đang dùng. Headless ở đây ổn: không có gì trong lần kiểm tra này cần người xem trực tiếp.
- Đọc lại file `.playwright_outapp_state.json` hiện có (file mà mọi module `browser_*.py` đều
  đã đọc) làm `storage_state` cho context dùng-1-lần của riêng nó — chỉ đọc, không bao giờ ghi
  lại.
- 1 bảng nhỏ do canary tự giữ, mỗi module hành động 1 dòng:

  ```python
  MODULES = [
      {"name": "outapp", "url": browser_outapp.OUTAPP_TICKET_CS_URL,
       "anchor_role": "button", "anchor_name": "Tạo Link"},
      {"name": "userquery", "url": browser_userquery.USER_QUERY_CS_URL,
       "anchor_role": "button", "anchor_name": "Tìm kiếm", "anchor_exact": True},
      {"name": "tpe", "url": browser_tpe.TPE_CS_URL,
       "anchor_role": "button", "anchor_name": "Tìm kiếm", "anchor_exact": True},
      {"name": "freeze", "url": browser_freeze.FREEZE_BALANCE_CS_URL,
       "anchor_role": "button", "anchor_name": "Tạo yêu cầu"},
      {"name": "recovery", "url": browser_recovery.MONEY_RECOVERY_CS_URL,
       "anchor_role": "button", "anchor_name": "Tạo yêu cầu", "anchor_exact": True},
  ]
  ```

  `url` của mỗi dòng import thẳng từ constant công khai của chính module thật (không bao giờ
  chép lại thành literal riêng) để canary không thể lệch pha khỏi 1 lần đổi URL thật. Mỗi dòng
  `anchor_role`/`anchor_name`/`anchor_exact` mirror lại — qua việc đọc code, có comment trỏ đúng
  dòng — đúng element mà `_ensure_logged_in()` của module đó đã chờ sau khi login. Đây bắt buộc
  phải là literal nhỏ, độc lập (không import trực tiếp từ hàm private `_ensure_logged_in()`, vì
  các hàm đó gắn chặt với page/session riêng của từng module) — nếu anchor thật của 1 module đổi,
  bảng này cần cập nhật đúng 1 dòng tương ứng, giống rủi ro "tri thức truyền miệng" hiện có với
  bất kỳ selector hardcode nào khác.

- **Kiểm tra từng module** (tuần tự, dùng chung 1 page, lặp qua cả 5 — không cần 5 tab riêng):
  1. `page.goto(url, wait_until="domcontentloaded")`.
  2. Thử tìm anchor của dòng đó với timeout ngắn (~8s — đủ dài cho 1 lần load trang thật, đủ
     ngắn để cả 5 module xong trong chưa tới 1 phút).
  3. Nếu tìm thấy: `status = "ok"`.
  4. Nếu không tìm thấy: kiểm tra dấu hiệu chưa đăng nhập (cùng kiểu text "Login"/account-picker
     SSO mà `_ensure_logged_in()` của mỗi module đã kiểm tra). Nếu có: `status = "not_logged_in"`.
     Ngược lại: `status = "drift"` (anchor thật sự biến mất — đây mới là tín hiệu đáng điều tra).
  5. Ghi lại `{name, url, status, elapsed_ms, detail}` — `detail` là 1 câu ngắn dễ hiểu, vd
     "không tìm thấy nút 'Tạo Link'" cho drift, hoặc message exception bắt được cho bất kỳ lỗi
     bất thường nào (ngoài timeout, 1 lỗi navigate thật cũng cần bắt và báo `status = "error"`,
     không được làm sập cả lượt chạy — 1 module lỗi không được chặn việc kiểm tra 4 module còn
     lại).
- Đóng browser sau khi xong cả 5 lần kiểm tra — công cụ này KHÔNG giữ session lâu dài hay
  idle-close timer như `browser_shared_session.py`; đây là 1 vòng kiểm tra-và-báo-cáo chớp
  nhoáng, không phải tài nguyên đứng lâu dài.
- Nếu **cả 5** module đều trả về `not_logged_in`, gộp các dòng lại thành 1 thông báo tổng thay
  vì 5 cảnh báo riêng: "Chưa đăng nhập trên session đã lưu — chạy 1 regression case thật trước
  để làm mới session, rồi thử lại." (Trường hợp trộn lẫn — vài `not_logged_in`, vài `ok`/`drift`
  — khó xảy ra vì tất cả dùng chung 1 login, nhưng nếu xảy ra thì cứ hiển thị từng dòng như
  bình thường — không cần over-engineer logic gộp cho 1 case lẽ ra không nên xảy ra.)

**Route + template mới**:
- `GET /tools/locator-canary` (`app.py`) — render trang có nút "Chạy kiểm tra", chỗ trống cho
  bảng 5 dòng, không load sẵn dữ liệu gì (đây là công cụ "kiểm tra ngay" theo yêu cầu, không
  phải dashboard có lịch sử — không lưu vào file/DB; chỉ hiển thị kết quả lần chạy gần nhất, và
  chỉ trong lúc trang còn mở).
- `POST /tools/locator-canary/run` — gọi `service_locator_canary.run_all_checks()`, trả về 5
  dòng kết quả (hoặc ít hơn nếu gộp như trên) cho JS của trang render.
- Template mới `templates/locator_canary.html`, theo đúng quy ước loading UI hiện có
  (`CELoading`, `data-loading-container-id`) và quy ước badge pass/fail đã dùng ở tab regression
  của `feature_detail.html` (⏳/✅/❌, thêm ⚠️ mới cho `not_logged_in`).
- Thêm mục nav mới trong nhóm "Tools" hiện có ở sidenav `base.html` (cạnh Jira, Test Design,
  Data Test, Notes) — app này không có phân quyền admin/engineer riêng (mọi route dùng chung 1
  login `WEB_USER`/`WEB_PASSWORD`), nên ai đã đăng nhập cũng thấy được, giống mọi tool khác.

## Testing

Assistant không có quyền truy cập CS Tool thật — giống mọi thay đổi browser automation khác
trong repo này, cần chạy thật để xác nhận:

- Logic phân loại từng module của `service_locator_canary.py` (ok / not_logged_in / drift /
  error, và việc gộp khi cả 5 đều not_logged_in) có thể unit test được bằng 1 fake Playwright
  page/locator double (không cần browser thật) — phần này THỰC SỰ unit-test được, khác với phần
  thao tác DOM của chính các module `browser_*.py`.
- Verify thủ công: chạy kiểm tra 1 lần với CS Tool đã login thật, xác nhận cả 5 module báo `ok`;
  sau đó cố tình đổi sai text anchor mong đợi trong bảng của chính canary (không đụng module
  thật) và xác nhận đúng module đó báo `drift` trong khi 4 module còn lại vẫn báo `ok` — chứng
  minh 1 dòng lỗi không làm gãy các dòng khác.
- Verify thủ công: chạy kiểm tra với `storage_state` đã hết hạn/xoá, xác nhận báo đúng thông
  điệp gộp "chưa đăng nhập" thay vì 5 cảnh báo drift riêng lẻ.

## Ngoài phạm vi

- Không tự sửa, không AI-driven locator repair, không ảnh hưởng đến pass/fail của bất kỳ
  regression case thật nào.
- Không lên lịch/cron — kích hoạt theo yêu cầu qua nút bấm, theo đúng lựa chọn của user lúc
  thiết kế.
- Không lưu lịch sử các lần chạy trước — chỉ hiển thị kết quả lần chạy gần nhất.
- Không đổi `browser_shared_session.py` hay code của bất kỳ module hành động nào trong 5 module.
