# Submit ticket (In-App Ticket)

# Knowledge

## Tổng quan

**Submit ticket** (In-App Ticket Management) là tính năng cho phép **end user tạo & theo dõi ticket hỗ trợ ngay trong ứng dụng Zalopay** (đã đăng nhập) — khác với **Outapp Ticket** (dành cho user không đăng nhập được, xem tài liệu riêng).

Thuộc **System: CS Ticket**

### Luồng trạng thái ticket (In-App Ticket Status)

```
NEW → Đã tiếp nhận
Có reply đầu tiên từ FD → Đang xử lý (START_PROCESSING)
CS chuyển sang "Chờ kỹ thuật/đối tác/BD/..." → Đang chuyển bộ phận (PENDING)
CS chuyển = Resolved → Đã xử lý
User survey hoặc hết hạn survey → Hoàn thành (DONE)
```

| Status code | Tên hiển thị (user) | Freshdesk status | Ghi chú |
|---|---|---|---|
| `NEW(0)` | Đã tiếp nhận | OPEN | Ticket vừa tạo |
| `START_PROCESSING(7)` / `REOPEN(1)` / `CLOSE(2)` | Đang xử lý | OPEN + có replies | Đã có phản hồi từ CS |
| `PENDING(8)` | Đang chuyển bộ phận | Chờ kỹ thuật/đối tác/... | Kèm tạo Jira issue |
| `RESOLVED(3)` | Đã xử lý | Resolved | Không cho user typing; hiện bubble rating |
| `DONE(4)` | Hoàn thành | Resolved | User đã survey hoặc hết hạn; tắt bubble rating |
| `EXPIRED(5)` / `SPAM(6)` | Hoàn thành | — | Ticket hết hạn / spam |

User có thể **reopen** ticket khi đánh giá chưa được giải quyết → ticket trở về trạng thái *Đang xử lý*.

Mỗi ticket in-app đều có **mirror trên Freshdesk** (contact + ticket), đồng bộ 2 chiều qua service `inapp-ticket`.

## Kiến trúc & Service liên quan

```
End User (ZPI — Zalopay Internal API, đã đăng nhập)
  └─ inapp-ticket        (tiếp nhận ticket, đồng bộ Freshdesk 2 chiều)
       ├─ RabbitMQ (async: tạo ticket, comment, rating) → Freshdesk
       └─ Webhook Freshdesk (update status, comment agent) → inapp-ticket

inapp-support (chạy job định kỳ)
  ├─ Auto-update trạng thái ticket (mỗi 2 giờ): CLOSE→RESOLVED (sau 120h), RESOLVED→DONE (sau 168h)
  ├─ Gửi ZMS/push notification khi có phản hồi/resolve
  └─ Reminder đánh giá (ZMS lúc 8h sáng, cho ticket resolved 6 ngày chưa rating)
```

### `inapp-ticket` (Service chính)

- **Vai trò**: quản lý ticket hỗ trợ trong app — cầu nối giữa **ZPI**, **Freshdesk**, và kênh thông báo **ZMS/push notification**.
- **Tech stack**: Java 8, Spring Boot 2.0.1, Spring Data JPA, Spring Data MongoDB, Redisson, Spring AMQP.
- **Trách nhiệm chính**:
  - Tiếp nhận & lưu ticket từ user (ticket giao dịch thất bại, lỗi mapping ngân hàng, thu hồi SIM)
  - Đồng bộ ticket/comment với Freshdesk qua REST, dùng RabbitMQ xử lý bất đồng bộ (tạo ticket, upload comment, rating)
  - Nhận webhook Freshdesk (update status, comment agent, tạo ticket từ CS) → cập nhật dữ liệu nội bộ
  - Gửi push notification + ZMS khi ticket được tạo/có phản hồi/giải quyết
  - Tích hợp Risk service (kiểm tra blacklist) và User Profile (tra thông tin theo SĐT)

### `inapp-support` (Xử lý vòng đời & thông báo)

- **Vai trò**: tự động cập nhật trạng thái ticket theo lịch, gửi ZMS/push, quản lý reminder đánh giá.
- **Tech stack**: Java 11, Spring Boot 2.7.10, Spring AMQP, Redisson, gRPC.
- **Trách nhiệm chính**:
  - Job định kỳ mỗi 2 giờ: tự động chuyển **CLOSE → RESOLVED** (sau 120 giờ), **RESOLVED → DONE** (sau 168 giờ)
  - Gửi ZMS qua gRPC khi ticket resolve/có phản hồi mới
  - Gửi push notification qua RabbitMQ khi trạng thái thay đổi
  - Luồng reminder: đưa delay message vào dead-letter queue sau resolve, consume và forward tới notification service
  - Gửi ZMS nhắc đánh giá hàng ngày lúc 8h sáng (cho ticket resolved 6 ngày chưa có rating)

### Service phụ trợ

| Service | Vai trò |
|---|---|
| `user-profile` | Tra thông tin user theo điều kiện (SĐT...) |
| `um-verify` | Xác thực liên quan UM |
| `bc` (Bank Connector) | Tra status/trans log ngân hàng cho ticket lỗi mapping |
| `data-synthesis` | Tổng hợp dữ liệu giao dịch cho ticket |
| `push-notification` | Gửi push notification (gRPC) |
| `owl-message-processor` (cezms) | Gửi ZMS (gRPC) |
| `risk` | Kiểm tra blacklist (gRPC) |
| Freshdesk | Nền tảng ticketing chính — mirror mọi ticket in-app |

## API Endpoints

### `inapp-ticket` (base path `/ticket`)

| Method | Path | Chức năng |
|---|---|---|
| GET | `/support/existed` | Kiểm tra ticket đang mở theo transId |
| GET | `/support/issues` | Danh sách loại vấn đề hỗ trợ |
| GET | `/support/promotions` | Danh sách sự kiện khuyến mãi |
| GET | `/support/tickets` | Danh sách ticket của user |
| GET | `/support/tickets-by-source` | Danh sách ticket theo userId + source |
| GET | `/support/tickets/{ticketId}` | Chi tiết ticket |
| POST | `/support/create-support-ticket` | Tạo support ticket mới từ ZPI |
| POST | `/create-failed-bank-mapping-ticket` | Tạo ticket lỗi mapping ngân hàng |
| POST | `/support/{ticketId}/comments` | Gửi comment lên ticket |
| POST | `/support/{ticketId}/rates` | Đánh giá ticket |
| POST | `/support/images` / `/support/files` | Upload ảnh/file đính kèm |
| GET | `/support/images/{imageID}/{userID}` / `/support/files/{fileId}` | Lấy ảnh/file theo ID |
| GET | `/support/comment/count` | Đếm comment trong ngày |
| GET | `/support/verify-ticket-quantity` | Kiểm tra quota tạo ticket |
| GET | `/support/comment/notification` | Kiểm tra ticket có phản hồi chưa đọc |
| GET | `/support/get-article-list` | Danh sách bài viết FAQ theo bankCode |
| POST | `/support/submit-sim-recycle-ticket` | Tạo ticket thu hồi SIM |
| GET | `/support/verify-existing-sim-recycle-ticket` | Kiểm tra ticket thu hồi SIM đang mở |
| POST | `/support/add-campaign-event` | Thêm sự kiện campaign |
| GET | `/support/delete-campaign-event` | Xóa sự kiện campaign |
| POST | `/support/update-prioritize-event` | Cập nhật độ ưu tiên sự kiện campaign |
| POST | `/support/update-event/{eventId}` | Cập nhật thông tin sự kiện campaign |
| GET | `/support/update-ticket` | Tự động cập nhật trạng thái ticket (internal, riêng trên `inapp-ticket` — cần làm rõ quan hệ với job auto-update của `inapp-support` bên dưới) |
| GET | `/support/re-commit-failed-ticket` | Retry các ticket submit thất bại (`FailedSubmitTicket`) |
| GET | `/support/get-failed-ticket` | Lấy danh sách ticket submit thất bại |
| POST | `/freshdesk/{ticketID}/update` | **Webhook**: Freshdesk cập nhật trạng thái ticket |
| POST | `/freshdesk/{ticketID}/comments` | **Webhook**: Freshdesk thêm comment từ agent |
| POST | `/freshdesk/create-ticket` | **Webhook**: Freshdesk tạo ticket trên hệ thống ZaloPay |

### `inapp-support` (base path `/inapp-support`)

| Method | Path | Chức năng |
|---|---|---|
| GET | `/ticket/auto-update` | Trigger thủ công job tự động cập nhật trạng thái (bình thường chạy mỗi 2h) |
| GET | `/ticket/reminder-rating-zms` | Trigger thủ công job gửi ZMS nhắc đánh giá (bình thường chạy 8h sáng) |
| GET | `/ticket/message-test` | Endpoint test gửi delay reminder (hardcode ticketId, chỉ dùng dev) |

### Authentication & Authorization

- **Endpoint ZPI-facing** (`/ticket/support/*`, `/ticket/create-failed-bank-mapping-ticket`, `/ticket/metrics`, `/ticket/tickets`): **miễn xác thực** ở tầng application — bảo mật dựa vào network (chỉ gọi được từ ZPI internal gateway).
- **Webhook Freshdesk** (`/freshdesk/*`): yêu cầu header `apiKey` tĩnh khớp `access.info.apiKeys`.
- **Không có RBAC/HMAC/replay protection** ở tầng application — an ninh phụ thuộc hoàn toàn vào network boundary + API key tĩnh.

## Database

### MySQL `zalopayticket` (owned bởi `inapp-ticket`)

| Table | Mô tả |
|---|---|
| `Ticket` | Ticket hỗ trợ — ticketCode, userID, transID, description, status, freshDeskTicketId, tpeTransStatus, bcTransStatus, resolveDate, closeDate... |
| `Comment` | Comment (từ user hoặc agent) |
| `Rating` | Đánh giá sau khi resolved |
| `File` | File đính kèm |
| `FailFreshDeskLog` | Log đồng bộ Freshdesk thất bại |
| `FailedSubmitTicket` | Ticket submit thất bại, chờ retry |
| `PromotionEvent` | Sự kiện khuyến mãi để phân loại ticket |
| `Problem` | Danh mục vấn đề hỗ trợ |

### Khác

- MySQL `configs` — danh mục app, PMC (payment method code)
- MySQL `refundlog` — đọc log hoàn tiền/giao dịch từ BC
- MongoDB `inapp-ticket` — ảnh đính kèm ticket/comment dạng binary
- MinIO `statics-supportcenter` / `um` — lưu ảnh đính kèm & đọc ảnh profile user
- Redis `zalopay` — distributed lock, tránh xử lý trùng ticket giữa các pod (`inapp-ticket`) và tránh chạy trùng scheduled job (`inapp-support`)

**Lưu ý**: `inapp-support` cũng truy cập trực tiếp (SQL) vào các bảng `Ticket`/`Comment`/`Rating` để thực hiện job auto-update trạng thái, không thông qua API của `inapp-ticket` — thay đổi schema cần đánh giá tác động cả 2 service.

**Lưu ý bảo mật**: không có encryption ở tầng application.

# Test

## Quy trình test/check

**Màn hình:** App Zalopay (end user, đã đăng nhập) — gửi & theo dõi ticket hỗ trợ · CS xử lý song song trên Freshdesk (ticket mirror) · QC: <https://socialdev.zalopay.vn/spa/v2/faq> · STG: <https://socialstg.zalopay.vn/spa/v2/faq>
**Cần chuẩn bị:** Tài khoản Zalopay đã đăng nhập, có ít nhất 1 giao dịch để gắn ticket; quyền xem ticket trên Freshdesk để đối chiếu.

### A. Tạo ticket hỗ trợ từ app

1. Mở app Zalopay, chọn giao dịch/loại vấn đề cần hỗ trợ và gửi yêu cầu.
2. Gửi riêng 1 yêu cầu lỗi mapping ngân hàng và 1 yêu cầu thu hồi SIM.
3. Khi đang có yêu cầu thu hồi SIM mở, gửi thêm 1 yêu cầu thu hồi SIM khác.
4. Tạo ticket liên tục tới khi vượt số lượng cho phép trong ngày.

**Kết quả đúng:**

- Mỗi ticket tạo xong ở trạng thái "Đã tiếp nhận" và được đồng bộ (mirror) sang Freshdesk.
- Yêu cầu thu hồi SIM thứ 2 bị chặn khi yêu cầu trước chưa xử lý xong.
- Ticket vượt hạn mức trong ngày bị từ chối tạo, có thông báo rõ cho user.

### B. Comment & đánh giá (Rating)

1. Gửi comment lên 1 ticket đang mở.
2. CS trả lời từ Freshdesk.
3. Khi ticket chuyển "Đã xử lý", thử gửi thêm comment.
4. Gửi đánh giá ở khung đánh giá.

**Kết quả đúng:**

- Comment đồng bộ 2 chiều giữa app và Freshdesk; user nhận thông báo khi CS trả lời.
- Ticket "Đã xử lý" không cho gửi thêm comment, chỉ còn khung đánh giá; khung này biến mất sau khi user đánh giá.

### C. Tự động chuyển trạng thái & nhắc đánh giá

1. Theo dõi ticket "Đang xử lý" quá 120 giờ không hoạt động.
2. Theo dõi ticket "Đã xử lý" quá 168 giờ chưa đánh giá.
3. Ở bước đánh giá chọn "chưa giải quyết".
4. Theo dõi ticket "Đã xử lý" đủ 6 ngày chưa đánh giá.

**Kết quả đúng:**

- Tự chuyển đúng mốc thời gian: "Đang xử lý" → "Đã xử lý" (120h), "Đã xử lý" → "Hoàn thành" (168h).
- Chọn "chưa giải quyết" đưa ticket quay lại "Đang xử lý" (reopen), không bị kẹt.
- Chỉ ticket đủ 6 ngày, chưa đánh giá mới nhận thông báo nhắc, không gửi trùng.

### Lưu ý khi test

- Ticket lỗi mapping ngân hàng và thu hồi SIM là 2 luồng tạo riêng, tách khỏi luồng ticket thường.
- Chuyển trạng thái tự động & nhắc đánh giá chạy theo lịch định kỳ — cần thấy kết quả ngay thì nhờ dev trigger thủ công.
- Webhook Freshdesk dùng khóa xác thực cố định, chưa có cơ chế chống giả mạo nâng cao — phần bảo mật sâu cần phối hợp dev.

# Regression test

## Checklist regression — Submit ticket (In-App Ticket)

Chạy lại khi có thay đổi ở `inapp-ticket`, `inapp-support`, hoặc luồng đồng bộ Freshdesk (kể cả thay đổi ở service khác có ghi field Freshdesk dùng chung, ví dụ hook AI set `cf_cs_manual`).

- **Tạo ticket cơ bản**: `create-support-ticket`, ticket lỗi mapping ngân hàng, ticket thu hồi SIM vẫn tạo đúng status `NEW(0)` và mirror sang Freshdesk thành công như trước.
- **Đồng bộ 2 chiều Freshdesk ↔ inapp-ticket**: webhook `/freshdesk/{ticketID}/update` và `/freshdesk/{ticketID}/comments` vẫn cập nhật đúng trạng thái/comment nội bộ sau khi có thay đổi liên quan đến field/luồng khác trên cùng ticket Freshdesk.
- **Job tự động chuyển trạng thái** (`inapp-support`, mỗi 2h): `CLOSE → RESOLVED` (120h), `RESOLVED → DONE` (168h) vẫn chạy đúng lịch, không bị ảnh hưởng bởi các trường mới thêm vào bản ghi ticket.
- **Reopen** sau khi rating "chưa giải quyết" vẫn đưa ticket về đúng `START_PROCESSING`, không bị kẹt ở `RESOLVED`/`DONE`.
- **Quota tạo ticket & rate limit comment/ngày** vẫn áp dụng đúng như trước, không bị nới/lỏng do thay đổi không liên quan.
- Nếu có service khác (ví dụ AI hook) ghi thêm field custom lên cùng ticket Freshdesk (`cf_cs_manual`...): verify việc ghi field đó **không đè/mất** dữ liệu ticket hiện có (status, comment, chứng từ) và không làm gãy webhook đồng bộ ngược lại `inapp-ticket`.
- **Webhook Freshdesk** vẫn yêu cầu đúng header `apiKey` tĩnh — verify không bị nới lỏng auth khi thêm luồng cập nhật mới vào Freshdesk.

# Nguồn tài liệu

- 📄 [[Service] inapp-ticket](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524095)
- 📄 [[inapp-ticket] API HTTP](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524097)
- 📄 [[inapp-ticket] MySQL - zalopayticket](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524105)
- 📄 [[Service] inapp-support](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524060)
- 📄 [[inapp-support] API HTTP](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524062)
