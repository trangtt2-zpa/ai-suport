# Trang "🏠 Tổng quan" (`/overview`) — design

Ngày: 2026-10-05. Đã duyệt bố cục với người vận hành (khách tham quan triển lãm là người xem chính).

## Mục tiêu

Người xem mở CE Agent là hiểu ngay giá trị: AI thiết kế test, robot chạy regression trên CS Tool,
robot bắt được lỗi thật. Thay cho việc đăng nhập xong rơi vào CE Knowledge / bảng TestLink.

## Bố cục

1. **Hero**: 1 câu giới thiệu + 3 nút lớn: 💬 Hỏi CE Knowledge (`/kb`), ▶ Xem robot chạy test
   (`/features/money-recovery?tab=regression`), 🔮 Phân tích rủi ro (`/quality-time-machine`).
2. **4 thẻ số**: testcase thiết kế · case đã tự động · lỗi phát hiện · số lần robot đã chạy + thời
   gian trung bình mỗi case.
3. **Bảng theo tính năng**: 5 tính năng CS Tool (thiết kế / tự động / lần chạy gần nhất dạng thanh
   ✅ PASS · 🐞 phát hiện lỗi) + 1 dòng In-app "chưa automation".
4. **Hành trình 1 ticket**: Jira → Design Checklist (AI) → Test Design → Robot chạy → Phát hiện lỗi,
   mỗi bước là link tới đúng trang.

## Nguồn số liệu — tính trực tiếp mỗi lần mở trang, không gõ cứng

| Số | Nguồn |
|---|---|
| Testcase thiết kế | số dòng bảng Testcase trong `docs/features/test_design/<feature>.md` |
| Lỗi phát hiện | số mã `BUG-<X>-<n>` khác nhau trong các file test design |
| Case đã tự động | TC-FB/TC-MR: case "Đã duyệt" có handler + TC cũ chưa bị thay; tính năng khác: case `REGRESSION_CASES` có khoá `automated` (trừ case ẩn của Thông tin tài khoản) |
| Lần chạy | `service_regression_runs` (tổng số lần, thời gian TB, PASS/FAIL của lần chạy gần nhất mỗi case) |

- FAIL hiển thị là "🐞 phát hiện lỗi" (phần lớn FAIL là BUG thật robot bắt được).
- Tính năng chưa ghi lịch sử chạy (Quản lý chứng từ, Thông tin tài khoản, TPE) hiện "—", không bịa số.
- Mỗi số lỗi riêng → hiện "—", không làm hỏng trang. Không gọi mạng (không Confluence/CS Tool).

## Điều hướng

- Đăng nhập xong mặc định vào `/overview`; logo CE Agent trỏ về `/overview`.
- Sidebar: "🏠 Tổng quan" đứng đầu, trên nhóm 🤖 Trợ lý AI. TestLink vẫn ở `/`.

## Code

- `service_overview.py`: hàm thuần đếm testcase/bug từ file test design, gộp lịch sử chạy.
- `service_regression_runs.totals()`: tổng số lần chạy + thời gian trung bình.
- `app.py`: route `GET /overview`, `_automated_case_count(slug)`; template `overview.html`.
- Test: `test_overview.py`.
