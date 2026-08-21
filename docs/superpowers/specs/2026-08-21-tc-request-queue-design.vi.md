# Hàng đợi đề xuất TC: 1 backlog chung để đề xuất testcase automation mới

*(Bản tiếng Việt của [2026-08-21-tc-request-queue-design.md](2026-08-21-tc-request-queue-design.md) — bản tiếng Anh là bản chính thức khi có khác biệt.)*

## Vấn đề

Người dùng hỏi liệu mô tả 1 testcase automation mới ngay trên web app có thể để Claude "tự lấy về
làm ngầm" rồi trả kết quả lên web được không. Phần thảo luận trước đó trong session này đã xác
định 1 pipeline tự sinh-code-và-tự-chạy hoàn toàn tự động là không an toàn: các lệnh `claude -p`
app này đang dùng (cho KB Q&A và sinh checklist test, xem `llm.py`) chỉ là gọi hoàn thành text 1
lần, không có quyền dùng Bash/Edit/điều khiển browser — không dò được DOM CS Tool thật, không lặp
vòng sửa selector (như mọi docstring của `browser_*.py` hiện có đều ghi lại việc này xảy ra thật
trong thực tế), và không có bước người review trước khi code chạm vào dữ liệu CS Tool thật của
user Zalopay thật. Xây 1 cơ chế chạy không giám sát lên CS Tool thật sẽ lặp lại đúng rủi ro người
dùng đã từ chối khi ta đánh giá và bác 2 ý tưởng AI-locator trước đó trong session này
(self-healing locators, ZeroStep/Midscene.js) — 1 kết quả automation tự tin nhưng sai còn tệ hơn
không có automation.

Spec này chỉ làm 1 phần nhỏ hơn, an toàn: 1 **hàng đợi đề xuất (request queue)** nơi operator mô
tả 1 TC mong muốn ngay trên web, rồi sau đó có người mở 1 session Claude Code thật (có đầy đủ
quyền tool, có người dùng review trước khi chạy gì lên CS Tool thật) để thực sự viết + verify —
theo đúng quy trình thủ công đã ghi trong `CLAUDE.md` ở mục "When adding a 6th module". Việc duy
nhất của web app là giữ backlog này và cho phép báo lại kết quả ở nơi operator xem được.

## Không làm (non-goal)

- **Không tự sinh code.** Feature này không viết/chạy/wiring bất kỳ code `browser_<feature>.py` /
  `REGRESSION_CASES` nào. Việc đó vẫn làm bằng tay trong 1 session Claude Code thật, đúng như hiện
  tại.
- **Không tự động lấy về xử lý.** Repo này/môi trường này không có daemon/cron/worker nào chạy
  nền. "Lấy về xử lý" nghĩa là có người mở 1 session Claude Code và bảo Claude check hàng đợi —
  không có gì tự chạy.
- **Không lưu lịch sử thay đổi.** 1 request chỉ giữ trạng thái/kết quả **hiện tại** — cùng mức đơn
  giản với feature Notes hiện có (`service_notes.py`), vốn ghi đè `updated_at` tại chỗ, không giữ
  log thay đổi.

## Data model

Service module mới `apps/ce_workflow_agent/service_tc_requests.py`, theo đúng pattern cấu trúc của
`service_notes.py`: dùng SQLite, file `.sqlite3` riêng, cùng quy ước `DB_PATH` / override qua env
(`CE_NOTES_DB_PATH` → `CE_TC_REQUESTS_DB_PATH`).

Bảng `tc_requests`:

| Cột | Kiểu | Ghi chú |
|---|---|---|
| `id` | INTEGER PK AUTOINCREMENT | |
| `feature` | TEXT | 1 trong `outapp-ticket`/`freeze-balance`/`money-recovery`/`user-query`/`tpe-transaction`/`khac` |
| `title` | TEXT | tiêu đề ngắn hiện trong danh sách |
| `description` | TEXT | mô tả tự do: các bước mong muốn + kết quả mong đợi, do operator viết |
| `status` | TEXT | `new` / `in_progress` / `done` / `rejected` |
| `result_note` | TEXT, nullable | điền khi `done` (vd "Đã thêm TC-09 vào freeze-balance, xem commit abc123") hoặc `rejected` (lý do) |
| `created_at` | TEXT (ISO) | |
| `updated_at` | TEXT (ISO) | ghi đè tại chỗ, không giữ lịch sử |

Không có bảng lịch sử riêng — khớp mức đơn giản của feature Notes, không cần trả lời "ai đổi gì
lúc nào", chỉ cần "trạng thái hiện tại là gì".

## Routes & trang web

Theo đúng hình dạng route của feature Notes (`app.py`'s `/notes` + `/notes/save`):

- `GET /tc-requests` — liệt kê toàn bộ request. Filter qua query string `?feature=`/`?status=`
  (cùng pattern với `?q=` của Notes). Mỗi dòng hiện tiêu đề, feature, badge trạng thái, ngày cập
  nhật. Có form "Gửi request mới" ngay đầu trang: Tiêu đề (text ngắn), Mô tả (textarea), Feature
  (dropdown 6 giá trị trên).
- `POST /tc-requests/save` — 1 route xử lý cả tạo mới (form không có `request_id`) và cập nhật
  (có `request_id`) — cùng pattern 2-trong-1 như `notes_save()`. Tạo mới nhận title/description/
  feature; cập nhật nhận status/result_note (title/description giữ nguyên không sửa được sau khi
  gửi — 1 request mô tả đúng cái đã hỏi ban đầu, sửa lại sau sẽ làm sai lịch sử).
- `GET /tc-requests/{id}` — trang chi tiết: mô tả đầy đủ, status/result_note hiện tại, và form
  "Cập nhật" (dropdown status + textarea result_note) submit vào `/tc-requests/save` với id này.

Mọi route đều nằm sau `require_login` chung như mọi route khác của app — app này không có identity
riêng theo người (chỉ 1 `WEB_USER`/`WEB_PASSWORD` chung), nên hàng đợi này vốn đã chia sẻ chung cho
cả team, khớp với cách phần còn lại của app đang hoạt động.

Nav: thêm "TC Requests" vào sidebar của `base.html`, ngay dưới "Notes" (cùng nhóm Tools).

## 1 request được xử lý thật như thế nào

1. Operator gửi request trên `/tc-requests` — status bắt đầu là `new`.
2. Có người mở 1 session Claude Code, bảo Claude check `/tc-requests` (hoặc đọc trực tiếp file
   SQLite). Claude đổi status thành `in_progress` qua form cập nhật ở trang chi tiết (hoặc tương
   đương: gọi trực tiếp `service_tc_requests.update_status()` qua 1 đoạn Python ngắn — form web và
   gọi hàm trực tiếp là 2 cửa vào cùng 1 chỗ cập nhật, không bắt buộc phải qua HTTP).
3. Claude làm việc thật đúng như mục "When adding a 6th module" của `CLAUDE.md`: dò DOM thật (qua
   1 script Playwright tạm nếu session SSO còn hạn, hoặc sau khi có người login lại 1 lần), viết/
   mở rộng `browser_<feature>.py`, thêm entry `REGRESSION_CASES`, viết unit test, và có người dùng
   review trước khi chạy gì lên CS Tool thật.
4. Khi đã verify xong, Claude đổi status thành `done` và điền `result_note` (TC id đã thêm, tham
   chiếu commit). Nếu request không khả thi hoặc trùng, status thành `rejected` kèm lý do trong
   `result_note`.
5. Operator vào lại `/tc-requests` (hoặc trang chi tiết đúng request đó) để xem kết quả.

## Testing

Theo đúng quy ước hiện có của repo (plain `unittest`, không cần browser cho feature này vì chỉ là
CRUD thuần trên SQLite + render Jinja):

- `service_tc_requests.py`: unit test cho `create_request()`/`list_requests()`/`update_status()`,
  bao gồm validate (title/description rỗng bị chặn, giá trị `feature`/`status` không hợp lệ bị
  chặn, filter theo feature/status) — cùng hình dạng với `test_service_notes.py`.
- Test route: tạo request qua `POST /tc-requests/save` rồi đọc lại qua `GET /tc-requests`/
  `GET /tc-requests/{id}`, và cập nhật status/result_note qua cùng route save — cùng hình dạng với
  `test_notes_route.py`.
