# Livechat

# Knowledge

## Tổng quan

**Livechat** là tính năng **chat trực tiếp real-time giữa end user và CS agent** thông qua **FreshChat**, có cơ chế **hàng đợi (queue)** để xếp lượt user chờ agent xử lý. 
Thuộc hệ thống **CS Chatbot / Zalopay Chat** (codename **Owl**), **System: CS Chat**.

Livechat dùng chung service `chat-assistant` với **Chatbot** (xem tài liệu riêng) nhưng vận hành theo nhóm API/luồng khác biệt (`live/*`).

## Kiến trúc & Service liên quan

```
End User (ZPI/MC session)
  └─ owl-chat-web (micro-frontend, SSE client)
       └─ chat-assistant (Go, Gin, gRPC)
            ├─ Queue management  → Redis (live_chat_queue, distributed lock)
            ├─ Conversation      → MySQL ce_chat_assistant (conversation, message)
            ├─ SSE push event    → Redis PubSub → client stream
            └─ FreshChat         → REST (gửi/nhận tin nhắn) + Webhook (nhận reply agent)

FreshChat (external CS agent platform)
  └─ Webhook → chat-assistant (POST /live/webhook, xác thực HMAC-SHA256 + RSA public key)
```

### `chat-assistant` (Service chính — phần Livechat)

- **Tech stack**: Go 1.23, Gin, GORM, gRPC, go-redis v9, amqp091-go.
- **Trách nhiệm liên quan Livechat**:
  - Quản lý conversation real-time giữa user và agent qua FreshChat: khởi tạo, gửi/nhận tin nhắn, push event **SSE**
  - Quản lý **hàng đợi livechat**: xếp hàng, phân phối cuộc hội thoại tới agent sẵn có, **auto-resolve khi timeout**
  - Xử lý file media trong chat (upload ảnh/file, phục vụ download)
  - Publish notification event khi có tin nhắn mới (RabbitMQ `base-config`) cho user khi agent trả lời (theo PRD: title "Trò chuyện với ZaloPay")

### `owl-chat-web` (Micro-frontend)

- Quản lý luồng livechat phía client: xếp hàng chờ nhân viên, kết nối **SSE stream** real-time, xem lịch sử phiên chat trước, thu thập **đánh giá NPS** sau khi kết thúc phiên (survey widget).

### Redis — vai trò trong Livechat

| Key pattern | Kiểu | Mục đích |
|---|---|---|
| `live_chat_queue` | List | Hàng đợi user chờ livechat (JSON array `CheckQueueDTO`: userId, idx, startReq) — **không TTL** |
| `live_chat_ongoing:{userId}` | String | Trạng thái conversation đang diễn ra (JSON `CheckOngoingDTO`) — **TTL 24h** (`redisOngoingTtl`, prod 86400s) |
| `live_chat_auto_resolve_ongoing:{userId}` | String | Đánh dấu conversation sẽ auto-resolve — **TTL 3 phút** |
| (khác) | — | Cache response config, distributed lock cron job/SSE event, rate limiting per user (`rate_limit:{function}:{userId}`, ZSet), PubSub channel push real-time event |

### FreshChat (external)

- Auth: Bearer token, base URL `https://vngzalopay.freshchat.com`.
- Webhook callback (`/live/webhook`) xác thực bằng **HMAC-SHA256** qua header `X-FreshChat-Signature`, dùng **RSA public key** từ config `FreshChat.publishKeyWebhook`.

## API Endpoints

### Customer API — Livechat (`/customer/chat-assistant/live`, ZLP/MC Session)

| Method | Path | Chức năng |
|---|---|---|
| POST | `/conversation` | Khởi tạo / tiếp tục conversation |
| GET | `/conversation` | Lấy thông tin conversation hiện tại |
| POST | `/conversation/messages` | Gửi tin nhắn (text/image/file) |
| GET | `/conversation/messages` | Lấy lịch sử tin nhắn |
| GET | `/merchant/live/conversation/messages` | Lịch sử tin nhắn — **không rate limit**, dành cho merchant |
| GET | `/conversation/stream` | **SSE stream** nhận real-time event (heartbeat 120s) |
| POST | `/webhook` | Webhook callback từ FreshChat — **auth HMAC-SHA256** |
| GET | `/queue/check` | Kiểm tra vị trí trong hàng đợi |
| GET | `/ongoing/check` | Kiểm tra trạng thái ongoing conversation |
| POST | `/queue/enter` | Thêm user vào hàng đợi livechat |
| POST | `/queue/leave` | Xóa user khỏi hàng đợi |
| POST | `/ongoing/enter` | Đưa user vào ongoing |
| POST | `/ongoing/leave` | Kết thúc ongoing conversation |
| GET | `/files/{fileId}` | Tải file media đã gửi trong chat |

*(Lưu ý: 2 dòng `/merchant/live/conversation/messages` và `/files/{fileId}` không nằm dưới prefix `/live` — full path thực tế là `/customer/chat-assistant/merchant/live/conversation/messages` và `/customer/chat-assistant/files/{fileId}`.)*

*(Chưa có tài liệu xác nhận rate limit riêng cho endpoint gửi/nhận tin nhắn user thường — rate limit hiện chỉ được ghi nhận cho `conversation/extract-trans` bên Chatbot, không phải Livechat. Vế "merchant không rate limit" thì đã xác nhận đúng.)*

### Authentication

- **Zalopay user**: `zlp_token` cookie → gRPC `session-service.GetSession`.
- **Merchant**: `mc_token` cookie → gRPC `merchant-session-service.GetMerchantUserPermission`. Merchant chỉ có quyền xem lịch sử tin nhắn và tải file (`GET conversation/messages`, `GET merchant/live/conversation/messages`, `GET files/{fileId}`) — không được khởi tạo conversation, gửi tin nhắn, dùng SSE stream, hay thao tác queue/ongoing (các thao tác đó chỉ dành cho `zlp_token`).
- **Webhook FreshChat**: middleware `ValidateWebhook` — verify chữ ký RSA/HMAC-SHA256 từ `X-FreshChat-Signature`, **không dùng session user**.

## Database

Dùng chung MySQL `ce_chat_assistant` với Chatbot:

| Table | Mô tả |
|---|---|
| `conversation` | Livechat conversation — liên kết `user_id` (unique) với `fc_conversation_id`/`fc_user_id`/`fc_channel_id` (FreshChat), `user_source` |
| `message` | Tin nhắn livechat — `conversation_id`, `user_message` (bool: user hay agent), `content_type`, `data` |

**Lưu ý bảo mật**: không có encryption ở tầng application.

# Test

## Quy trình test/check

**Màn hình:** App Zalopay (end user) — vào hàng đợi & chat trực tiếp với CS · Agent xử lý tin nhắn trên FreshChat (nền tảng ngoài) · QC: <https://socialdev.zalopay.vn/spa/v2/faq> · STG: <https://socialstg.zalopay.vn/spa/v2/faq>
**Cần chuẩn bị:** Tài khoản Zalopay để vào Livechat; tài khoản merchant (để test giới hạn quyền); 1 agent trực trên FreshChat; file/ảnh để test gửi đính kèm.

### A. Vào hàng đợi & chuyển sang chat trực tiếp

1. Bắt đầu Livechat từ app.
2. Kiểm tra vị trí hàng đợi hiển thị; cho nhiều user vào hàng đợi cùng lúc để kiểm tra thứ tự xếp hàng.
3. Rời hàng đợi trước khi tới lượt.
4. Khi có agent sẵn sàng, kiểm tra user đầu hàng đợi được chuyển vào chat; sau đó không thao tác gì trong hơn 3 phút.

**Kết quả đúng:**

- User được thêm đúng vào hàng đợi, đúng thứ tự vào trước ra trước (FIFO); rời hàng đợi xong không còn được gọi nhầm sau đó.
- Đúng user đầu hàng đợi được phân phối vào chat trước; sau 3 phút không tương tác, phiên chat tự đóng (auto-resolve).

### B. Gửi/nhận tin nhắn thời gian thực

1. Gửi tin nhắn text, ảnh, file từ app; agent trả lời từ FreshChat.
2. Ngắt mạng tạm thời rồi kết nối lại.
3. Gửi file dung lượng lớn/nhiều định dạng khác nhau.

**Kết quả đúng:**

- Agent nhận đúng tin nhắn/file từ user; user nhận phản hồi gần như ngay lập tức. Mất mạng tạm thời rồi kết nối lại không mất tin nhắn; file lớn/đa định dạng gửi và tải lại thành công.

### C. Kết thúc phiên & khảo sát

1. Kết thúc chat.
2. Quay lại Livechat sau khi phiên đã kết thúc (resolved), gửi đánh giá khảo sát (NPS).

**Kết quả đúng:**

- Phiên chat đóng đúng trạng thái; khảo sát NPS chỉ hiện đúng 1 lần/phiên, ghi nhận đúng kết quả gửi.

### Lưu ý khi test

- Tài khoản merchant chỉ xem được lịch sử tin nhắn/tải file, không được chat/vào hàng đợi.
- Hàng đợi không có giới hạn thời gian lưu — cần test lại sau khi hệ thống khởi động lại để chắc không mất/kẹt user.
- Livechat dùng chung hệ thống với Chatbot — sau khi đổi Chatbot, nên test nhanh lại luồng của Livechat.
- Chưa xác nhận có giới hạn tần suất gửi tin nhắn cho user thường hay không — cần hỏi dev trước khi dựa vào giả định này.

# Regression test

## Checklist regression — Livechat

Chạy lại khi có thay đổi ở `chat-assistant` (kể cả thay đổi phục vụ riêng **Chatbot**, vì 2 tính năng dùng chung service và chung MySQL `ce_chat_assistant`) hoặc ở tích hợp FreshChat.

- **Hàng đợi (queue)**: thứ tự FIFO theo `idx`/`startReq` vẫn đúng; user rời hàng đợi (`queue/leave`) vẫn bị xóa khỏi `live_chat_queue`, không bị agent gọi nhầm sau đó.
- **Vào Livechat từ chatbot** (TC-01, đã tự động hoá trên Zalopay web QC): Trung tâm hỗ trợ → chat bot → nhập key Honda citi → bấm GO CHAT; `queue/enter` trả `returnCode=1` (có vị trí hàng đợi `idx`), chat hiện "Cuộc hội thoại với nhân viên hỗ trợ đã mở", user ở hàng đợi hoặc đã gặp nhân viên. Sau đó robot chat với nhân viên (chọn "Giao dịch gần đây" → giao dịch bị trừ tiền, hỏi "Tại sao giao dịch bị trừ tiền, cần hỗ trợ"), chờ 10s rồi Kết thúc hội thoại → Xác nhận.
- **Chuyển sang Ongoing**: phân phối đúng user đầu hàng đợi; `conversation` mới vẫn liên kết đúng `fc_conversation_id` từ FreshChat; auto-resolve khi timeout (3 phút không tương tác) vẫn đóng conversation đúng quy tắc.
- **Gửi/nhận tin nhắn real-time**: SSE stream vẫn nhận đúng event, heartbeat 120s vẫn hoạt động, mất kết nối tạm thời vẫn reconnect không mất tin nhắn.
- **Webhook FreshChat**: vẫn yêu cầu đúng chữ ký HMAC-SHA256/RSA — verify không bị nới lỏng auth khi thay đổi middleware `ValidateWebhook`.
- **Không lẫn với Chatbot**: sau khi sửa Chatbot (key/response, Toro AI), test nhanh lại luồng vào hàng đợi/gửi-nhận tin nhắn của Livechat — 2 tính năng dùng chung service nên dễ vô tình ảnh hưởng lẫn nhau.
- **Merchant endpoint** (`/merchant/live/conversation/messages`, không rate limit) vẫn chỉ có quyền xem/tải file, không bị nới lỏng thêm quyền gửi tin nhắn/queue/ongoing.
- **Khảo sát NPS**: vẫn chỉ hiển thị 1 lần/phiên, đúng lúc user quay lại conversation đã resolved, ghi nhận đúng kết quả submit.

# Nguồn tài liệu

- 📄 [[Service] chat-assistant](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524354)
- 📄 [[chat-assistant] API HTTP](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524356)
- 📄 [[chat-assistant] MySQL - ce_chat_assistant](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524358)
- 📄 [[chat-assistant] Redis - zalopay](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524364)
- 📄 [[Service] owl-chat-web](https://confluence.zalopay.vn/pages/viewpage.action?pageId=341457893)
- 📄 [[ZLP Chat][PRD] Phase 4.1: Live Chat - MVP](https://confluence.zalopay.vn/pages/viewpage.action?pageId=141958706)
