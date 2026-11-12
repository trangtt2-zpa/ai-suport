# Nút "🐞 Xác nhận lỗi" — case regression FAIL → Bug Jira

Ngày: 2026-10-06. Đã duyệt với người vận hành.

## Hành vi

- Tab Automation Test: case chạy thật (`automated` = `True` hoặc `"single"`) có trạng thái **Fail**
  (lần chạy gần nhất đã lưu hoặc vừa bấm Run) hiện nút **"🐞 Xác nhận lỗi"**. Case giả lập
  (Math.random) không có nút.
- Bấm nút → hộp thoại điền sẵn, QE sửa được:
  - Summary: `[CXM][Regression][<tên tính năng>] <TC-id>: <tiêu đề case>`
  - Description (Jira wiki markup): testcase, test data, từng bước (step / expected / actual /
    kết quả), lần chạy gần nhất, người xác nhận, môi trường QC, link trang CE Agent.
- "Xác nhận & tạo bug" → `service_jira.report_bug()` (có sẵn): Bug trong project của story, link
  **Relates** tới story, Epic Link = epic của story; Priority `P3 (Medium)`, Severity `Medium`,
  Environment `Sandbox_QC`, **không assignee**.
- Story mặc định `PCPOP-163623`, epic `PCPOP-163332` — đổi được qua `.env`
  (`REGRESSION_BUG_STORY`, `REGRESSION_BUG_EPIC`).

## Chỉ hiện nút khi FAIL có thể là lỗi sản phẩm

`classifyFailure()` (JS trong `feature_detail.html`, đọc chữ robot ghi ở cột Actual) phân loại mỗi
lần Fail, hiện nhãn cạnh trạng thái:

| Chữ robot ghi | Nhãn | Nút |
|---|---|---|
| ≥1 dòng `❌ ... (mong đợi: X)` (không phải dòng automation/dữ liệu) | 🐞 Nghi lỗi sản phẩm (· lỗi đã biết BUG-xx) | có |
| `Lỗi automation`, `Lỗi: ...`, `net::ERR_`, `Timeout NNNms`, `TimeoutError`, `Failed to fetch` | ⚙️ Lỗi automation · chạy lại | không |
| `Chuẩn bị dữ liệu thất bại` | ⚙️ Lỗi dữ liệu test · chạy lại | không |
| không khớp mẫu nào (case kiểu cũ) | 🐞 Cần QE xem | có |

Dùng quy tắc chữ, không dùng LLM: tức thì, ổn định, không tốn quota. Description bug ghi "Phân loại
tự động". Test: `test_failure_classifier.py` chạy hàm qua Node với mẫu từ lịch sử chạy thật.

## Chống tạo trùng — theo trạng thái bug trên Jira

`service_regression_bugs.py` (SQLite `.data/regression_bugs.sqlite3`, 1 bảng) lưu (slug, tc_id,
bug_key, created_at, user). Khi mở trang, JS gọi `GET /features/{slug}/regression/bug-status`
(`service_jira.issue_statuses()`: `done` = statusCategory "done" hoặc đã có resolution;
`validateQuery=false` để key bị xoá không làm lỗi cả câu JQL):

| Case Fail, bug mới nhất của case | Hiển thị |
|---|---|
| chưa có bug | nút "🐞 Xác nhận lỗi" |
| bug còn mở (Open, In Progress, Reopened...) | chỉ link "🐞 KEY · trạng thái", **không có nút** |
| bug đã Resolved/Closed | link (màu xám) + nút "🐞 Tạo bug mới" |
| không lấy được trạng thái | chỉ link, không có nút |

Server kiểm tra lại lúc tạo: bug cũ còn mở → 409; không kiểm tra được (Jira lỗi / bug không còn)
→ 503; chỉ tạo khi bug cũ đã xong.

## Lỗi

- Tạo bug lỗi → hộp thoại báo lỗi, không lưu gì.
- Tạo được bug nhưng link story lỗi → vẫn lưu bug, trả `warning` để QE link tay.

## Ngoài phạm vi

Đính kèm screenshot `_debug_<feature>.png` vào bug (cần API upload Jira) — làm sau.

## Kiểm tra

Unit test route + service với Jira giả lập. Không tự tạo bug thật khi test.
