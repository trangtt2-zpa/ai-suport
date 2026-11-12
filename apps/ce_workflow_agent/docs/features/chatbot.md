# Chatbot

# Knowledge

## Tổng quan

**Chatbot** là tính năng chat tự động trong ứng dụng Zalopay theo cơ chế **Key/Response** cấu hình sẵn, kết hợp **AI assistant Toro** cho Q&A thông minh (semantic search) và **OCR** ảnh giao dịch. 
Thuộc hệ thống **CS Chatbot / Zalopay Chat** (codename **Owl**), **System: CS Chat**

### Cơ chế Key / Response

- **Key**: nội dung user chọn (trigger). Mỗi key → map sang 1 tập response. Key có thể bật/tắt (Active ON/OFF).
- **Response** có nhiều loại:

| Loại | Mô tả |
|---|---|
| `MESSAGE` | Tin nhắn thuần text — nếu không kèm SUGGESTION thì auto hiện bubble Rating |
| `ANSWER_MESSAGE` | Tin nhắn trả lời trực tiếp |
| `ANSWER_LINK` | Message + CTA button (`Submit_Form`, `Submit_in_help_center`, `Link` deeplink) |
| `IMAGE` | Hình ảnh |
| `SUGGESTION` | Danh sách gợi ý/option tiếp theo, dẫn user sang key khác |

- Hỗ trợ **dynamic message**: điền dữ liệu user runtime vào response (vd tên, số dư...).
- **Quick button**: nút trả lời nhanh hiển thị theo `source` (kênh: app, web...).
- **Category**: nhóm phân loại các response key.

### AI Assistant Toro

- Q&A thông minh bằng **semantic search** (tìm key theo ngữ nghĩa câu hỏi, không chỉ khớp từ khóa).
- Lưu lịch sử hội thoại AI riêng (session, message đã qua NLP: refined text, topic, vector data).
- User có thể **rating (like/dislike)** từng câu trả lời AI.
- Tích hợp **OCR ảnh giao dịch** (qua `toro-vision`): trích xuất thông tin giao dịch và trạng thái giao dịch từ ảnh chụp màn hình user gửi.

## Kiến trúc & Service liên quan

```
End User (ZPI, ZLP session)
  └─ owl-chat-web (micro-frontend React)
       └─ chat-assistant (Go, Gin, gRPC)
            ├─ Config key/response  → MySQL ce_chat_assistant
            ├─ Toro AI Q&A          → toro-assistant (REST), lưu MySQL chat_assistant
            ├─ OCR ảnh giao dịch    → toro-vision (REST)
            └─ Tra cứu giao dịch    → transaction-history-api, cxm-transaction (gRPC)

CS Admin (CXM Tool — Chatbot Config Tool)
  └─ chat-assistant Internal API (CXM Auth) → CRUD key/response/source/quick-button/category
```

### `chat-assistant` (Service chính)

- **Tech stack**: Go 1.23, Gin, GORM, gRPC, go-redis v9, amqp091-go.
- **Trách nhiệm liên quan Chatbot**:
  - Chatbot tự động theo key-response: tra cứu key, trả response phù hợp (text/image/button), dynamic message
  - Tích hợp Toro AI: semantic search, Q&A, lưu lịch sử hội thoại, rating
  - Xử lý file media (OCR ảnh giao dịch qua `toro-vision`, upload/download qua storage service)
  - Công cụ quản lý nội bộ (CXM Tool): CRUD response key, category, source, quick button

### `owl-chat-web` (Micro-frontend)

- **Tech stack**: TypeScript, React 18, Redux Toolkit, Jotai, Axios, SSE (EventSource), react-router-dom v6.
- Hiển thị giao diện chatbot Toro, cá nhân hóa tin nhắn đầu theo profile user, hỗ trợ đánh giá like/dislike câu trả lời AI, hiển thị lịch sử giao dịch + OCR biên lai.

### Dependency chính (`chat-assistant` → upstream)

| Service | Vai trò |
|---|---|
| `toro-assistant` | AI answer, semantic search key (`/api/answer`, `/api/keys/search`, `/api/keys`) |
| `toro-vision` | OCR trích xuất giao dịch từ ảnh (`/api/extract`, `/api/trans-status`) |
| `transaction-history-api`, `cxm-transaction` | Tra cứu lịch sử/log giao dịch phục vụ context trả lời |
| `session-service` (ZPI) | Validate session Zalopay user (`zlp_token`) |
| `user-profile` | Lấy thông tin user để cá nhân hóa |
| `ce-personalized-recommendation` | Gợi ý hành động cá nhân hóa theo label |
| `owl-message-processor` | Gửi ZMS |
| `storage-service` | Upload/download file media |

## API Endpoints

### Customer API — Config & Toro AI (`/customer/chat-assistant`, ZLP/MC Session)

| Method | Path | Chức năng |
|---|---|---|
| POST | `/config/message` | Lấy response config theo key |
| GET | `/config/search` | Tìm key theo query text |
| GET | `/config/keys` | Danh sách tất cả key active |
| GET | `/config/personalize` | Response config cá nhân hóa |
| POST | `/config/keys-by-tags` | Lấy key theo danh sách tags |
| GET | `/config/dynamic-message` | Dynamic message (điền dữ liệu user runtime) |
| GET | `/config/quick-buttons` | Quick button config theo source |
| POST | `/conversation/extract-trans` | Trích xuất thông tin giao dịch từ ảnh/file (OCR) — **rate limit 3 req/60s/user** |
| POST | `/conversation/trans-status` | Lấy trạng thái giao dịch từ ảnh |
| GET | `/toro-assistant/generate-conversation` | Khởi tạo AI conversation session |
| POST | `/toro-assistant/answer-question` | Gửi câu hỏi đến AI assistant |
| POST | `/toro-assistant/rating-answer` | Đánh giá câu trả lời AI |
| GET | `/toro-assistant/search-keys-by-query` | Semantic search key |
| GET | `/toro-assistant/export-chat-data` | Xuất dữ liệu chat (JSON) — ⚠️ chưa xác nhận được endpoint này trong tài liệu API/dependency của `owl-chat-web`, cần verify với source code trước khi coi là chính xác |

### Internal API — Chatbot Config Tool (`/internal/chat-assistant`, CXM Auth)

| Method | Path | Chức năng |
|---|---|---|
| POST | `/config` | Tìm kiếm config key với filter |
| GET | `/config/keys` | Lấy tất cả key kèm response config |
| POST / PUT | `/config/key` | Tạo / cập nhật key |
| POST | `/config/key/delete` | Xóa key |
| POST | `/config/key/duplicate` | Nhân bản key |
| POST / PUT | `/config/response` | Tạo / cập nhật response config |
| POST | `/config/response/delete` | Xóa response config |
| GET / POST / PUT | `/config/source` | Lấy / tạo / cập nhật source (kèm quick buttons) |
| POST / PUT / DELETE | `/config/quick-buttons` | Tạo / cập nhật / xóa quick button |
| POST | `/config/dynamic-message/dry-run` | Dry-run thử template dynamic message |
| GET / POST / PATCH / DELETE | `/config/category` | Quản lý category |
| GET | `/files/{fileId}` | Tải file media nội bộ |

### Authentication & Authorization

- **Customer API**: 2 cơ chế — Zalopay user qua `zlp_token` cookie (gRPC `session-service.GetSession`), merchant qua `mc_token` cookie (gRPC `merchant-session-service`).
- **Internal API** (Chatbot Config Tool): `cxm_middleware.GinAuthenRequired` — authen qua CXM platform, phân quyền theo `[cxm.privileges]` (`read`/`create`/`update`).
- **Rate limiting**: `extract-trans` giới hạn **3 request/60s/user** — chặn spam OCR.

## Database

### MySQL `ce_chat_assistant` (config + chat chung)

| Table | Mô tả |
|---|---|
| `key` | Chatbot response key (nhận dạng intent), unique theo `non_accent_value`, có FULLTEXT index |
| `response_config` | Nội dung response theo từng key (text/image/button), có `order` hiển thị |
| `source` | Kênh chat (app, web...) |
| `quick_button_config` | Quick reply button theo source |
| `category` | Nhóm phân loại response key |

### MySQL `chat_assistant` (riêng cho Toro AI)

| Table | Mô tả |
|---|---|
| `conversations` | AI conversation session theo `user_id` |
| `messages` | Tin nhắn AI — nội dung gốc, `refined_message_text`, `topic`, `vector_data` (semantic search) |
| `ratings` | Reaction (like/dislike) của user cho từng message AI |

**Lưu ý bảo mật**: không có encryption ở tầng application cho cả 2 DB.

# Test

## Quy trình test/check

**Màn hình:** App Zalopay (end user) — chat tự động · CXM Tool › Chatbot Config Tool (CS Admin cấu hình key/response) · QC: <https://socialdev.zalopay.vn/spa/v2/faq> · STG: <https://socialstg.zalopay.vn/spa/v2/faq>
**Cần chuẩn bị:** Tài khoản CS Admin có quyền vào Chatbot Config Tool; tài khoản Zalopay (end user) để test phía app; vài ảnh chụp màn hình giao dịch để test OCR.

### A. Cấu hình & dùng Key/Response

1. Trong Chatbot Config Tool: tạo Key mới kèm nội dung trigger, tạo Response thử đủ loại (tin nhắn thường, tin nhắn kèm nút CTA, hình ảnh, gợi ý dẫn sang key khác).
2. Nhân bản (duplicate) 1 key có sẵn, xóa 1 key/response khác.
3. Mở chat trong app, chọn key vừa tạo; gõ tìm lại bằng từ khóa.

**Kết quả đúng:**

- Response hiển thị đúng loại/nội dung, đúng thứ tự; tin nhắn thường không kèm gợi ý tự động hiện khung đánh giá (Rating).
- Key nhân bản tạo bản riêng, không ghi đè key gốc; key/response xóa chỉ ẩn phía user, không mất lịch sử.
- Chọn key và tìm bằng từ khóa đều ra đúng key/response; quick button đúng bộ theo kênh (app/web).

### B. AI Assistant Toro — hỏi đáp thông minh

1. Gõ câu hỏi tự nhiên, không trùng từ khóa cứng với key có sẵn.
2. Đánh giá (like/dislike) câu trả lời AI.

**Kết quả đúng:**

- AI trả lời đúng ngữ cảnh dù không khớp từ khóa chính xác (semantic search); đánh giá like/dislike ghi đúng, không lẫn với khung đánh giá (Rating) của tin nhắn thường.

### C. Gửi ảnh giao dịch để AI đọc (OCR)

1. Gửi ảnh chụp màn hình giao dịch vào chat.
2. Gửi liên tiếp hơn 3 ảnh trong vòng 1 phút.
3. Gửi 1 ảnh không liên quan giao dịch.

**Kết quả đúng:**

- Ảnh hợp lệ: AI trích xuất đúng thông tin/trạng thái giao dịch. Ảnh thứ 4 trở đi trong 1 phút bị từ chối (giới hạn tần suất). Ảnh không hợp lệ: báo lỗi rõ ràng, không treo/crash.

### D. Lịch sử yêu cầu và gửi ticket từ chatbot

1. Trên Zalopay web (QC: <https://socialdev.zalopay.vn/spa/v2/>, đăng nhập Zalo bằng mã QR): vào **Tài khoản** → **Hỗ trợ** → **Trò chuyện ngay**.
2. Bấm quick button **Lịch sử yêu cầu**.
3. Bấm 1 giao dịch trong danh sách.
4. Bấm **Form Submit Ticket**, điền các ô, chọn 2 ảnh vào ô **Image**, bấm **Gửi thông tin**.
5. Bấm **Xem chi tiết** trên thẻ ticket vừa hiện trong chat.

**Kết quả đúng:**

- Vào chat là bot chào ngay; Lịch sử yêu cầu hiện danh sách giao dịch của user (trạng thái, số tiền, giờ) kèm "Xem tất cả".
- Bấm giao dịch: hiện thẻ giao dịch đúng số tiền, bot gợi ý các vấn đề liên quan.
- Gửi form: chat hiện thẻ "#<mã ticket> Xem chi tiết"; trang chi tiết ghi "#<mã> - Form Submit Ticket", trạng thái "Đã tiếp nhận"; bấm "Xem chi tiết" ở đầu trang thấy nội dung đúng như đã điền và "Đính kèm ảnh (2/4)" xem được cả 2 ảnh.

### Lưu ý khi test

- Nội dung cá nhân hóa (tên, số dư...) phụ thuộc hồ sơ từng user — test với nhiều user khác nhau để thấy đúng khác biệt.
- Key bỏ dấu giống nhau sẽ bị chặn tạo trùng dù gõ dấu khác nhau — test thử case này.
- Chất lượng ảnh gửi để AI đọc ảnh hưởng độ chính xác — nên test với nhiều kiểu ảnh (rõ, mờ, cắt thiếu khung hình).
- Chatbot dùng chung hệ thống với Livechat — sau khi đổi cấu hình Chatbot, nên test nhanh lại Livechat để chắc không bị ảnh hưởng.
- Nội dung ticket có dấu `:` hoặc `-` bị lưu thiếu (cắt tại ký tự đó), ảnh đính kèm bị vỡ sau khi gửi — xem ghi chú verify bên dưới.

# Regression test

## Checklist regression — Chatbot

Chạy lại khi có thay đổi ở `chat-assistant` (kể cả thay đổi phục vụ riêng **Livechat**, vì 2 tính năng dùng chung service) hoặc ở cấu hình key/response.

- **Key/Response cơ bản**: key đã publish từ trước vẫn trả đúng response (đúng loại, đúng nội dung, đúng `order`) — không bị lệch/mất do thay đổi ở CXM Tool hoặc migration dữ liệu.
- **Dynamic message**: các response đang dùng dynamic message (tên, số dư...) vẫn điền đúng dữ liệu runtime, không bị lỗi template sau khi sửa response khác.
- **AI Assistant Toro**: luồng hỏi tự nhiên (semantic search) vẫn trả lời đúng ngữ cảnh; rating like/dislike vẫn ghi đúng bảng `ratings` (không lẫn với bảng rating của key/response `MESSAGE`).
- **OCR ảnh giao dịch**: `extract-trans`/`trans-status` vẫn trích xuất đúng; **rate limit 3 req/60s/user** vẫn chặn đúng, không bị nới lỏng ngoài ý muốn sau khi refactor API.
- **Cá nhân hóa** (`config/personalize`): vẫn trả đúng nội dung theo từng label user, không bị vỡ khi thêm label/user profile mới.
- **Không phá luồng Livechat**: vì dùng chung `chat-assistant` — sau khi sửa Chatbot, test nhanh lại luồng vào hàng đợi/ongoing của Livechat để chắc chắn không đổi hành vi ngoài ý muốn.
- Xóa/vô hiệu 1 key/response cũ → verify chỉ ẩn phía user (soft-delete), không xóa mất lịch sử hội thoại/rating đã ghi nhận trước đó.
- **TC-01 (tự động, chạy thật trên Zalopay web QC)**: Tài khoản → Hỗ trợ → Trò chuyện ngay → Lịch sử yêu cầu → bấm giao dịch đầu → Form Submit Ticket (điền mọi ô + 2 ảnh `bank_test.jpg`) → Xem chi tiết; kiểm tra cả giao diện lẫn API (`config/message`, `v2/history/transactions`, `upload-image`, `form-submit-ticket`, `ticket-detail`), kể cả 2 ảnh đính kèm hiển thị được. Mỗi lần chạy tạo 1 ticket thật trên QC.
- **TC-04 (tự động, chạy thật trên Zalopay web QC)**: vào màn chat → gõ chậm `Honda Citi` rồi chọn gợi ý → bot trả 8 tin có nút `Submit in-app` → bấm nút mở form "Đánh giá nội dung hỗ trợ" (`danh-gia-noi-dung-ho-tro-89cb5e`: test text*, test dropdown*, test single choice*, test multi choices*, ô ảnh/tệp, check box không có lựa chọn) → điền + `Gửi thông tin` → thẻ `#<mã>` → Xem chi tiết. Mỗi lần chạy tạo 1 ticket thật trên QC.

**Verify qua browser automation thật (2026-10-07)** — `browser_chatbot.py`, tài khoản 0388838362: chạy pass cả 5 bước (ticket #5792, #5793). Khác với tài liệu/giả định ban đầu: (1) đây là web cho người dùng cuối, đăng nhập Zalo bằng QR (phiên 7 ngày), không phải CXM Tool; (2) Chrome mới chặn trang `socialdev` gọi API `qc-support` (Local Network Access) — phải tắt kiểm tra này khi khởi động Chromium, nếu không màn chat chỉ hiện "Hệ thống đang có lỗi"; (3) mỗi lần mở trang đều đi lại OAuth Zalo, trang callback thỉnh thoảng báo "Đã có lỗi xảy ra" — mở lại là qua; (4) khung debug `eruda` của bản dev phủ trang, chặn click; (5) **nghi lỗi**: giá trị các ô form ticket bị cắt tại dấu `:` hoặc `-` khi lưu (#5790 "... 16:59:37 - bỏ qua" lưu "... 16"; #5791 mất " - bỏ qua") — TC-01 điền nội dung không có 2 ký tự này; (5b) **nghi lỗi**: ảnh đính kèm không được lưu — `upload-image` trả `return_code=1` nhưng `data` rỗng, ticket lưu `images=["null","null"]`, trang chi tiết hiện "Đính kèm ảnh (2/4)" với 2 ảnh vỡ (#5795, #5796) — TC-01 hiện FAIL ở bước Xem chi tiết vì lỗi này; (6) API `faq/api/get-tags-list?transId=` được gọi với `transId` rỗng khi bấm giao dịch, trả "Vui lòng đăng nhập lại" (không chặn luồng).

**Verify qua browser automation thật (2026-10-08)** — TC-04 (`run_inapp_flow`), ticket #5798/#5799: 4 bước đầu pass. (1) Phải gõ chậm rồi **chọn gợi ý typeahead** — bấm Enter đi đường Toro search, không ra key; (2) bot thỉnh thoảng trả "Hệ thống đang có lỗi"/403 thoáng qua — chọn lại gợi ý là qua (robot thử tối đa 4 lần); (3) bấm `Submit in-app` gọi `verify-ticket-quantity`, `customer/form/api/info/<form_id>`, `redirect-link` rồi mở form dạng bottom sheet; (4) **nghi lỗi**: ô "test multi choices" đã chọn (payload gửi `+ option 2`) nhưng `ticket-detail.moreInfo` không có ô này, trong khi 3 ô còn lại lưu đúng — TC-04 FAIL ở bước Xem chi tiết vì lỗi này; (5) giá trị vẫn bị cắt tại `-` ("submit in-app" lưu "submit in") nên robot điền "submit in app"; (6) title ticket = key chatbot `Honda Citi`, không phải tên form.

# Nguồn tài liệu

- 📄 [[Service] chat-assistant](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524354)
- 📄 [[chat-assistant] API HTTP](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524356)
- 📄 [[chat-assistant] MySQL - ce_chat_assistant](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524358)
- 📄 [[chat-assistant] MySQL - chat_assistant](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524360)
- 📄 [[Service] owl-chat-web](https://confluence.zalopay.vn/pages/viewpage.action?pageId=341457893)
