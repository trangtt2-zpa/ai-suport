# Kịch bản demo CE Agent — dành cho Quản lý/Lãnh đạo

**Thời lượng:** ~25 phút (+ Q&A)
**Đối tượng:** Quản lý/Lãnh đạo
**Ngày soạn:** 2026-08-27

## Chuẩn bị trước (làm ẩn, không demo)

- Server đã chạy sẵn ở `:8800`, đăng nhập sẵn 1 tab trình duyệt trước giờ demo.
- Mở sẵn 1 tab CS Tool thật ở background để cửa sổ Chromium automation bung ra không bị lạ lẫm với người xem.
- Chốt trước 1 Jira ticket QC thật + 1 câu hỏi Confluence thật để demo không bị "tìm không ra dữ liệu" giữa chừng.
- Xác nhận session CS Tool (SSO) còn sống bằng 1 lần chạy thử ngay trước giờ demo — session lưu ở `.playwright_outapp_state.json`, hết hạn theo ngày.
- Chuẩn bị sẵn 1-2 ảnh chụp màn hình kết quả chạy thành công làm phương án dự phòng nếu mạng/CS Tool chập chờn đúng lúc demo.
- Tránh chạy song song automation khác (cửa sổ Chromium dùng chung 1 session) trong lúc demo.

## 1. Đặt vấn đề (3 phút)

Trước khi có tool: QC/CS phải tự thao tác tay trên CS Tool, tự tra Confluence, tự viết checklist test, tự đối chiếu tài liệu có lỗi thời hay không — rời rạc, tốn thời gian, dễ sai sót khi thao tác lại nhiều lần cùng 1 kịch bản.

CE Agent gom lại thành 1 web app: tra cứu tri thức, sinh checklist test, và **tự động hoá thật** một phần thao tác trên CS Tool.

## 2. CE Knowledge — hỏi đáp tức thời (4 phút)

- Vào trang CE Knowledge, gõ 1 câu hỏi nghiệp vụ thật.
- Nhấn mạnh: câu trả lời trích dẫn thẳng từ Confluence (nguồn hiển thị rõ, không bịa), không cần người xem tự lục nhiều trang.

## 3. Test Design Assistant — tự sinh checklist từ Jira (5 phút) ⭐ điểm nhấn

- Dán link/ID 1 ticket Jira thật vào `/test-design`.
- Cho xem checklist 2 phần (Feature test / Regression test) được sinh tự động, dựa trên context tri thức của CE Knowledge.
- Bấm "Đăng comment lên Jira" — quay qua tab Jira thật cho thấy comment vừa xuất hiện. Đây là chỗ dễ "wow" nhất vì thấy ngay kết quả ghi thật lên hệ thống khác.

## 4. Automation thật trên CS Tool (7 phút) ⭐⭐ điểm nhấn chính

- Vào feature "Thông tin tài khoản" (hoặc Out-App Ticket nếu muốn cho xem đủ 3 bước ①②③), tab Regression.
- Bấm Run 1 testcase — để cửa sổ Chromium **thật, có thể nhìn thấy** tự thao tác: chọn filter, gõ liệu, bấm tìm kiếm, đọc kết quả — không phải giả lập.
- Nhấn mạnh: mọi bước đều đối chiếu với response API thật của CS Tool, không phải kết quả giả demo suông — TC nào có nhãn "automated" là chạy thật.
- Cho xem nhanh bảng tổng hợp regression của cả 5 module (Out-App Ticket, Phong tỏa, Thu hồi, Thông tin tài khoản, TPE) — số lượng TC đã tự động hoá, ngày verify gần nhất.

## 5. Chất lượng tự giám sát (3 phút)

- Cho xem badge cảnh báo tài liệu lỗi thời (staleness badge) khi Confluence gốc bị sửa mà doc chưa cập nhật.
- Cho xem TC Request Queue — kể câu chuyện thật: có người yêu cầu 1 testcase mới, kiểm tra ra đã có sẵn automation tương đương, đóng request lại ngay — minh hoạ quy trình quản lý backlog automation có vòng lặp phản hồi, không phải "làm rồi bỏ đó".

## 6. Tổng kết & số liệu (3 phút)

- Tóm số liệu: số testcase đã tự động hoá thật trên 5 module CS Tool, thời gian trung bình tiết kiệm mỗi lần regression, giảm phụ thuộc thao tác tay lặp lại.
- Roadmap ngắn: mở rộng thêm module, mở rộng override test data cho các feature còn lại.

## Q&A

Dành thời gian còn lại cho câu hỏi.
