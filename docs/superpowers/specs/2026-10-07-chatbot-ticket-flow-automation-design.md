# Chatbot TC-01 — Lịch sử yêu cầu → giao dịch → Submit ticket → Xem chi tiết

Ngày: 2026-10-07 · Trạng thái: đã duyệt (người vận hành xác nhận trong phiên)

## Mục tiêu

Thay case giả lập `TC-01` của tính năng Chatbot (`REGRESSION_CASES["chatbot"]`, đang chạy
`Math.random()`) bằng 1 case chạy thật trên Zalopay web QC (`https://socialdev.zalopay.vn/spa/v2/`),
nút "▶ Run" như các case `"automated": "single"` của CS Tool. TC-02/TC-03 vẫn giả lập.

## Luồng và điểm kiểm tra

| key | Thao tác | Kiểm tra |
|---|---|---|
| `open_chat` | Trang chủ → Tài khoản → Hỗ trợ → Trò chuyện ngay | Vào `/spa/v2/chat`; `config/message` lời chào `returnCode=1` có ≥1 message; có quick button "Lịch sử yêu cầu" và "Form Submit Ticket" |
| `history` | Bấm "Lịch sử yêu cầu" | Bot trả message `contentType=TRANSACTION_LIST`; API `v2/history/transactions?page_size=10` có ≥1 giao dịch; UI hiện tên giao dịch đầu và "Xem tất cả" |
| `transaction` | Bấm giao dịch đầu tiên | `v2/history/transactions/{id}` trả đúng số tiền/thời gian của dòng đã bấm; bot trả lời (`config/message` `returnCode=1`, ≥1 message) |
| `submit` | Bấm "Form Submit Ticket", điền mọi ô chữ `[Auto] CE Agent chatbot regression <thời điểm> (bỏ qua)` (không có `:`/`-`, server cắt tại 2 ký tự này), chọn 2 ảnh `~/Downloads/bank_test.jpg`, "Gửi thông tin" | `verify-ticket-quantity` `can_create=true`; `form-submit-ticket` `return_code=1` có mã ticket; chat hiện thẻ `#<mã>` |
| `detail` | Bấm "Xem chi tiết" trên thẻ `#<mã>` | Sang `/spa/v2/faq/web/submit-ticket/ticket-detail/<mã>`; tiêu đề `#<mã> - Form Submit Ticket`, trạng thái "Đã tiếp nhận"; API `ticket-detail` đúng mã, title, `status=0`, mọi giá trị trong `moreInfo` = nội dung đã điền, 2 ảnh khác `"null"`; sheet "Chi tiết yêu cầu" hiện "Đính kèm ảnh (2/4)" và 2 ảnh tải được |

Bước lỗi thao tác (không thấy phần tử, timeout) ghi `Lỗi automation: …`; sai nghiệp vụ ghi
`❌ … (mong đợi: …)` (khớp `classifyFailure()`); các bước sau bước lỗi ghi "Không chạy — bước trước
thất bại".

## Thiết kế

- `browser_chatbot.py`, cùng khuôn `browser_freeze.py` (lỗi riêng `BrowserChatbotError`,
  `asyncio.wait_for` 360s, `traced_action` + `_debug_chatbot.png/html/_trace.zip` khi lỗi).
- Dùng chung Chromium của `browser_shared_session.py` nhưng **context riêng** (`get_isolated_page`),
  viewport mobile 430×900, `storage_state` riêng `.playwright_chatbot_state.json` (gitignored) —
  cookie Zalo (`zlp_token`… trên `.zalopay.vn`, hạn 7 ngày) không lẫn với SSO CS Tool.
- Chromium khởi động thêm `--disable-features=LocalNetworkAccessChecks,…`: Chrome mới chặn trang
  công khai `socialdev` gọi API nội bộ `qc-support` (mọi API chat lỗi CORS "address space"),
  màn chat chỉ hiện "Hệ thống đang có lỗi".
- Ẩn `#eruda` (console debug của bản dev phủ lên trang, chặn mọi click).
- Mở trang chủ luôn đi vòng OAuth Zalo; trang callback chập chờn "Đã có lỗi xảy ra" → mở lại tối
  đa 5 lần. Bị đưa sang `id.zalo.me` (phiên hết hạn) → chờ người vận hành quét QR tối đa 5 phút
  trong cửa sổ đang mở rồi lưu lại phiên.
- `app.py`: `POST /features/chatbot/regression/{tc_id}/run` qua `_recorded_run` (ghi lịch sử chạy).

## Side effect

Mỗi lần Run tạo **1 ticket thật trên QC** cho tài khoản 0388838362 (userId 250505000000976) và
ghi tin nhắn vào lịch sử chat của user đó.
