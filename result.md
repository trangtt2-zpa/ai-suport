**2026-07-17 13:36:42**

Đúng — nội dung raw markdown giữ nguyên (không escape thành `&amp;` hay mất định dạng), đọc được đầy đủ để copy.

## Tóm tắt

Đã thêm nút **📋 Copy** ở cạnh tiêu đề "Checklist" trong Test Design Assistant:

- Nội dung copy là **markdown gốc** (`**1/ Feature test**`, `**2/ Regression test**`...) — đúng format sẵn sàng dán thẳng vào comment Jira, không phải HTML đã render.
- Dùng `navigator.clipboard.writeText()` khi có secure context (HTTPS/localhost); tự động fallback sang `document.execCommand('copy')` khi truy cập qua HTTP thường (LAN nội bộ) — vì Clipboard API hiện đại yêu cầu secure context.
- Bấm Copy → nút đổi thành "✅ Đã copy" trong 1.5s rồi quay lại trạng thái ban đầu.

Đã test end-to-end (gọi lại LLM thật ~95s) — nút hiển thị đúng, nội dung textarea giữ nguyên markdown không bị escape sai.
