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
  - Publish notification event khi có tin nhắn mới (RabbitMQ `base-config`) cho merchant

### `owl-chat-web` (Micro-frontend)

- Quản lý luồng livechat phía client: xếp hàng chờ nhân viên, kết nối **SSE stream** real-time, xem lịch sử phiên chat trước, thu thập **đánh giá NPS** sau khi kết thúc phiên (survey widget).

### Redis — vai trò trong Livechat

| Key pattern | Kiểu | Mục đích |
|---|---|---|
| `live_chat_queue` | List | Hàng đợi user chờ livechat (JSON array `CheckQueueDTO`: userId, idx, startReq) — **không TTL** |
| `live_chat_ongoing:{userId}` | String | Trạng thái conversation đang diễn ra |
| (khác) | — | Cache response config, distributed lock cron job/SSE event, rate limiting per user, PubSub channel push real-time event |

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

### Authentication

- **Zalopay user**: `zlp_token` cookie → gRPC `session-service.GetSession`.
- **Merchant**: `mc_token` cookie → gRPC `merchant-session-service.GetMerchantUserPermission`.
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

QC: <https://socialdev.zalopay.vn/spa/v2/faq>

### A. Vào hàng đợi (Queue)

1. User bấm bắt đầu Livechat (entry point có thể từ Chatbot key/scenario, theo PRD Phase 4.1) → gọi `queue/enter`.
2. Verify user được thêm đúng vào `live_chat_queue` (Redis), `queue/check` trả đúng vị trí hàng đợi.
3. Test nhiều user vào hàng đợi cùng lúc → verify thứ tự xếp hàng đúng (FIFO theo `idx`/`startReq`).
4. Test user rời hàng đợi (`queue/leave`) trước khi tới lượt → verify bị xóa khỏi queue, không được agent gọi nhầm sau đó.

### B. Chuyển từ hàng đợi sang Ongoing

1. Khi có agent sẵn sàng → verify hệ thống **phân phối đúng** user đầu hàng đợi vào `ongoing` (`ongoing/enter`).
2. Verify tạo `conversation` mới trong MySQL, liên kết đúng `fc_conversation_id` từ FreshChat.
3. Test `ongoing/check` trả đúng trạng thái đang chat.
4. Test **auto-resolve khi timeout** (không hoạt động quá lâu) → verify conversation tự đóng, user thoát khỏi ongoing đúng quy tắc.

### C. Gửi/nhận tin nhắn real-time

1. User gửi tin nhắn (text/image/file) qua `conversation/messages` → verify agent phía FreshChat nhận được.
2. Agent trả lời từ FreshChat → verify webhook `/live/webhook` nhận đúng, forward tin nhắn tới user qua **SSE stream**.
3. Test kết nối SSE bị gián đoạn (mất mạng tạm thời) → verify heartbeat 120s hoạt động đúng, reconnect không mất tin nhắn.
4. Test gửi file lớn/nhiều định dạng → verify upload thành công, tải lại đúng qua `/files/{fileId}`.

### D. Webhook FreshChat — bảo mật

1. Test gọi `/live/webhook` **thiếu hoặc sai chữ ký** `X-FreshChat-Signature` → verify bị từ chối, không xử lý message giả mạo.
2. Test webhook hợp lệ từ FreshChat thật → verify xử lý đúng luồng cập nhật conversation/message.

### E. Kết thúc phiên & Khảo sát NPS

1. Kết thúc conversation (`ongoing/leave`) → verify trạng thái đóng đúng.
2. Verify **survey NPS** hiển thị sau khi kết thúc phiên (theo `owl-chat-web` responsibility) — test submit đánh giá, verify ghi nhận đúng.

### Case cần lưu ý khi test

- **Merchant endpoint không rate limit** (`/merchant/live/conversation/messages`) trong khi endpoint user thường có rate limit riêng — verify đúng phân biệt 2 luồng, tránh áp nhầm rate limit cho merchant hoặc bỏ sót rate limit cho user thường.
- Hàng đợi lưu trên **Redis không TTL** (`live_chat_queue`) — test case pod restart/Redis failover, verify hàng đợi không bị mất/kẹt user vĩnh viễn.
- Webhook FreshChat dùng RSA/HMAC nghiêm ngặt hơn các webhook khác trong hệ thống (so với API key tĩnh của inapp-ticket) — test kỹ để tránh false-reject tin nhắn hợp lệ từ FreshChat.
- Đối chiếu dữ liệu conversation giữa `chat-assistant` (nội bộ) và FreshChat (external) khi cần tra soát — 2 nguồn `fc_conversation_id` phải khớp.

# Nguồn tài liệu

- 📄 [[Service] chat-assistant](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524354)
- 📄 [[chat-assistant] API HTTP](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524356)
- 📄 [[chat-assistant] MySQL - ce_chat_assistant](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524358)
- 📄 [[chat-assistant] Redis - zalopay](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524364)
- 📄 [[Service] owl-chat-web](https://confluence.zalopay.vn/pages/viewpage.action?pageId=341457893)
- 📄 [[ZLP Chat][PRD] Phase 4.1: Live Chat - MVP](https://confluence.zalopay.vn/pages/viewpage.action?pageId=141958706)
