# Chatbot Config — kịch bản key và cửa sổ đánh giá (ghi chú nghiên cứu, không hiển thị trên web app)

## Kịch bản key trên CS Tool Chatbot Config (verify sống 2026-10-12)

Menu **CE CONFIG TOOL > Chatbot Config** (`/ce/master/v4/apps/cxm_chatbot_config/config`, "Quản lý kịch bản chatbot"; 162 key, mỗi key có nhiều response). Kịch bản đọc qua `POST /ce/internal/chat-assistant/config` (CXM Auth); chatbot hỏi bằng `POST /customer/chat-assistant/config/message` và trả `data.messages[]` (nội dung ở trường `content`). Chỉ các response **đang bật (active)** được trả, theo thứ tự `order`.

| Key | Kịch bản (response đang bật, theo thứ tự) | Gõ ra được trên chat? |
|---|---|---|
| Hỗ trợ tài khoản | MESSAGE "sfsgrhhgdgfp[ldl;g" | Có |
| Vấn đề thường gặp khác | TRANSACTION_LIST (API `v2/history/transactions`, `page_size=10`) | Có |
| Khuyen mai | MESSAGE "ggavg" (đặt lịch 14:08-15:00) → MESSAGE "test add hình and tex" → IMAGE (ảnh khuyến mãi) → 3 MESSAGE "0919523753" → ANSWER_LINK nút "form" (form `gioi-thieu-ban-be-66368d`) | Không |
| Tính năng mới | MESSAGE "Tài khoản trả sau" → MESSAGE "Tài khoản tích lũy" | Không |
| Tài khoản | ANSWER_LINK "Start live chat" → MESSAGE "test schedule message" (đặt lịch 16:24-18:00) → ANSWER_LINK "survey link" → ANSWER_LINK "Test submit ticket when call live sdt" (gọi 0961232541, tự tạo ticket) → ANSWER_LINK "Test Form upload" | Không (key ẩn khỏi tìm kiếm: `hideInSearch`) |
| Đặt vé máy bay | MESSAGE "Bạn đang gặp vấn đề về Vé máy bay — Hãy tham khảo những vấn đề dưới đây nhé!" → SUGGESTION 6 gợi ý (Thay đổi thông tin chuyến bay · Mua vé nhưng chưa nhận được thông tin mã đặt chỗ · Mua vé máy bay bằng cách cấn trừ vé đã bảo lưu của hãng Vietjet · Mua thêm dịch vụ khác · Xuất hoá đơn vé máy bay · Huỷ vé máy bay). 4 response đầu ("Hế lô!", "Bạn ơi", "Bạn muốn gì?", nút "Mua vé máy bay") đang TẮT | Có |
| Đặt vé tàu hỏa | MESSAGE "Hế lô" → MESSAGE "Mua vé tàu bạn ei" | Có |
| Đặt vé tham quan | MESSAGE "Hế lô!" → MESSAGE "Mua vé tham quan bạn ei" | Có |
| Kiểm tra giao dịch | MESSAGE "Bạn thực hiện giao dịch ở đâu" → SUGGESTION (Ứng dụng Zalopay · Quét QR đa năng · Thanh toán trên website) → ANSWER_LINK "Go livechat" (chuyển live chat) | Không |

Ghi chú khi verify:
- Gợi ý khi gõ lấy từ `GET /customer/chat-assistant/config/keys` (44/162 key hiển thị cho khách): "Khuyen mai", "Tính năng mới", "Tài khoản", "Kiểm tra giao dịch" không có trong danh sách này nên không hiện ở gợi ý và không gõ ra được (Enter đi đường Toro search, không ra key), dù API `config/message` vẫn trả đúng kịch bản.
- Response đặt lịch (`metadata.schedule.cronExpress`, ví dụ "14:08-15:00 1,2,3,4,5,6,7") vẫn được bot trả ngoài khung giờ khi chạy lúc ~23h — chưa rõ có phải lỗi hay do ý nghĩa của cờ `schedule.active`; cần dev xác nhận.
- Danh sách gợi ý của bot chia trang (3 gợi ý/trang, thanh "1/2" với mũi tên), nên key có 6 gợi ý (Đặt vé máy bay) phải lật sang trang 2 mới thấy hết.
- Chatbot TC-02 (`browser_chatbot.run_keys_flow`) đọc kịch bản trực tiếp từ CS Tool lúc chạy rồi chat từng key, đối chiếu loại/thứ tự/nội dung với response đang bật và (với key gõ được) kiểm chat hiện đủ nội dung/nút/gợi ý.
- **Cửa sổ "Đánh giá chất lượng trò chuyện"** (verify sống 2026-10-12): hiện sau khoảng 30 giây không có tin nhắn mới trong chat (không phải khi rời màn). Gồm 5 sao (mặc định "Tuyệt vời"), 5 lựa chọn "Bạn hài lòng vì điều gì" (Dễ tìm kiếm vấn đề cần hỗ trợ · Dễ liên hệ nhân viên Chăm sóc khách hàng · Phản hồi nhanh chóng · Theo dõi kết quả dễ dàng · Giao diện thân thiện), ô góp ý và nút "Gửi đánh giá" → `POST /customer/surveys/submit` (`rate_number`, `extra_infos[features_2]`, `service_name=ce_chat_bot`) trả `return_code 1`, cửa sổ đóng và chat dùng tiếp bình thường.
- Chatbot TC-02 chạy theo thứ tự: Hỗ trợ tài khoản → Vấn đề thường gặp khác (bấm 1 giao dịch) → Đặt vé máy bay (bấm gợi ý đầu, đối chiếu kịch bản của gợi ý đó) → chờ và gửi đánh giá 5 sao + tick 2 lựa chọn đầu → Đặt vé tàu hỏa → Đặt vé tham quan (4 key không gõ ra được không nằm trong TC-02).
