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

QC: <https://socialdev.zalopay.vn/spa/v2/faq>
STG: <https://socialstg.zalopay.vn/spa/v2/faq>
PRD: <https://social.zalopay.vn/spa/v2/faq> 

### A. Key/Response cơ bản (Chatbot Config Tool)

1. Vào CXM Tool → Chatbot Config → tạo **Key** mới với nội dung trigger.
2. Tạo **Response** cho key vừa tạo — test đủ các loại: `MESSAGE`, `ANSWER_MESSAGE`, `ANSWER_LINK` (kèm CTA), `IMAGE`, `SUGGESTION` (dẫn sang key khác).
3. Verify: `MESSAGE` không kèm `SUGGESTION` → tự động hiện bubble Rating sau khi trả lời.
4. Test **dynamic message**: dry-run template (`dynamic-message/dry-run`) → verify điền đúng dữ liệu user runtime (tên, số dư...) trước khi publish thật.
5. Test **duplicate key** → verify tạo bản sao đúng, không ghi đè key gốc.
6. Test **quick button** theo từng `source` (app/web) → verify hiển thị đúng bộ nút cho đúng kênh.
7. Xóa key/response → verify không còn hiển thị phía user (soft-delete qua `deleted_at`, không mất dữ liệu lịch sử).

### B. Chatbot phía user (app)

1. User chọn 1 key có sẵn → verify trả đúng response đã cấu hình (đúng loại, đúng nội dung, đúng thứ tự `order`).
2. Test tìm key bằng `config/search` (text thường) — verify khớp đúng key liên quan.
3. Test key có `tags` — verify `keys-by-tags` trả đúng nhóm.

### C. AI Assistant Toro — Q&A

1. Khởi tạo conversation (`generate-conversation`) → gửi câu hỏi tự nhiên (không khớp key cứng) tới `answer-question`.
2. Verify AI trả lời đúng ngữ cảnh (semantic search qua `search-keys-by-query`), không chỉ khớp từ khóa chính xác.
3. Test **rating** câu trả lời (like/dislike) → verify ghi đúng vào bảng `ratings`.
4. Test **export-chat-data** → verify xuất đúng lịch sử hội thoại dạng JSON.

### D. OCR ảnh giao dịch (Toro Vision)

1. Gửi ảnh giao dịch (screenshot) qua `conversation/extract-trans` → verify trích xuất đúng thông tin giao dịch.
2. Test `trans-status` từ ảnh → verify trả đúng trạng thái giao dịch tương ứng.
3. **Test rate limit**: gửi > 3 request `extract-trans` trong 60 giây từ cùng 1 user → verify request thứ 4 trở đi bị chặn (429 hoặc tương đương).
4. Test ảnh không rõ/không phải giao dịch → verify xử lý lỗi rõ ràng, không crash.

### Case cần lưu ý khi test

- Cá nhân hóa (`config/personalize`) phụ thuộc dữ liệu profile/label user — test với nhiều user có label khác nhau để verify nội dung cá nhân hóa đúng.
- Key trùng lặp gần giống nhau (unique theo `non_accent_value` — bỏ dấu) — test tạo key có dấu khác nhau nhưng cùng không dấu, verify bị chặn trùng đúng như thiết kế.
- OCR/Toro Vision phụ thuộc chất lượng ảnh đầu vào — cần bộ ảnh test đa dạng (mờ, cắt thiếu, đúng định dạng khác) để đánh giá độ chính xác thực tế.
- Rating AI và Rating chatbot key-response là **2 cơ chế khác nhau** (bảng `ratings` riêng cho Toro vs bubble Rating chung cho `MESSAGE`) — không nhầm lẫn khi test.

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

# Nguồn tài liệu

- 📄 [[Service] chat-assistant](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524354)
- 📄 [[chat-assistant] API HTTP](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524356)
- 📄 [[chat-assistant] MySQL - ce_chat_assistant](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524358)
- 📄 [[chat-assistant] MySQL - chat_assistant](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524360)
- 📄 [[Service] owl-chat-web](https://confluence.zalopay.vn/pages/viewpage.action?pageId=341457893)
