# Quản lý chứng từ (Out-App Ticket)

# Knowledge

## Tổng quan

**Quản lý chứng từ** (**Out-App Ticket**) là luồng tạo và xử lý ticket hỗ trợ khách hàng **ngoài ứng dụng Zalopay** — dành cho user **không đăng nhập được app** (mất quyền truy cập, đổi máy, khóa tài khoản...) nhưng vẫn cần gửi yêu cầu hỗ trợ qua **web, không cần đăng nhập**.

Đây là 1 trong 7 hệ thống con của domain **Customer Experience (CE)**, thuộc **System: CS Ticket**

**Các loại yêu cầu hỗ trợ (request type) được hỗ trợ:**

| Request type | Mô tả |
|---|---|
| `RESET_PIN (9)` | Reset PIN |
| `PHONE_RECYCLING (2)` | Tái sử dụng số điện thoại |
| `UNLOCK_ACCOUNT (10)` | Mở khóa tài khoản |
| `LIQUIDATE_BALANCE (6)` | Thanh lý số dư ví |
| `CLOSE_ACCOUNT (7)` | Đóng tài khoản |
| `TRUST_CARD (5)` | Xác thực thẻ |
| `VERIFY_IDENTITY (8)` | Xác minh chính chủ |

## Kiến trúc & Service liên quan

```
User (không đăng nhập app)
 └─ Web page (hash link)
      └─ owl-out-app-ticket        (BFF)
           └─ owl-out-app-ticket-core   (Service lõi)
                ├─ gRPC  → bank-configuration, up (User Profile), userprofile, userasset, ticket-service
                ├─ REST  → cstool (CXM Tool), bim, master-tool, owl-storage (MinIO)
                └─ RabbitMQ owl-notification → ZNS
```

### `owl-out-app-ticket` (BFF)

- **Vai trò**: tiếp nhận request từ web page, validate hash link, điều hướng gRPC tới `owl-out-app-ticket-core`.
- **Trách nhiệm chính**: xác định loại yêu cầu + trạng thái theo hash link, redirect đúng trang xử lý; **gửi/xác thực OTP xác minh SĐT user**; nhận upload file/ảnh và stream tới core service; proxy nội dung SPA từ Web Index.

### `owl-out-app-ticket-core` (Service lõi)

- **Vai trò**: quản lý toàn bộ vòng đời ticket — tạo, xác minh danh tính, thu thập tài liệu, phê duyệt/từ chối, gửi ZNS.
- **Trách nhiệm chính**: lưu file vào **MinIO** (bucket `owl/`), ghi bảng `document`; tạo/cập nhật `ticket` với metadata user (KYC level, profile level, số dư, ngân hàng liên kết); expose REST cho CS Tool (CXM), gRPC cho service khác.

### Service phụ trợ khác

| Service | Vai trò |
|---|---|
| `ticket-service` | Quản lý vòng đời ticket Out-App ở tầng data platform |
| `bank-configuration` | Tra cứu cấu hình ngân hàng (mTLS gRPC) |
| `up` (User Profile core) | `authenphone`, `resetprofilelevel` |
| `userprofile` | Query thông tin user theo user_id |
| `userasset` | Thông tin tài sản/số dư user |
| `cstool` (CXM Tool) | CS Agent tạo/xử lý/xem chi tiết ticket qua REST |
| `bim` | Danh sách thẻ/tài khoản ngân hàng liên kết |
| `master-tool` | Xác thực session + phân quyền CS |
| `owl-storage` | Lưu trữ file trung gian |
| `Kafka paylater` | Publish sự kiện đổi SĐT cho Paylater khi xử lý Tái sử dụng điện thoại |

Ngoài ra còn Redis (cache/lock OTP, ticket), RabbitMQ `activity-log` (audit), MinIO `ekycv3` (bucket ảnh eKYC riêng, khác bucket `owl/`), và bên thứ ba Infobip ZNS.

## Luồng xử lý

1. User (không đăng nhập app) truy cập **link web** (hash link) →  service `owl-out-app-ticket` kiểm tra hash link, xác định loại yêu cầu + trạng thái, redirect tới đúng trang xử lý.
2. **Thu thập tài liệu**: user upload CMND, selfie, ảnh tài khoản ngân hàng... → file được stream qua gRPC tới service `owl-out-app-ticket-core` → lưu vào **MinIO** (bucket `owl/`), record vào bảng `document`.
3. Ticket được tạo trong bảng `ticket` (MariaDB) với đầy đủ metadata user (KYC level, profile level, số dư, thông tin ngân hàng liên kết...).
4. **CS Agent xử lý** qua CS Tool (CXM): xem chi tiết ticket, audit tài liệu đã nộp, approve/reject.
   - CS có thể tạo **link_update** yêu cầu user bổ sung/cập nhật tài liệu nếu thiếu.
   - Mọi thao tác được ghi vào `ticket_history` (audit trail).
5. Sau khi xử lý xong (approve/reject), hệ thống gửi **ZNS** thông báo kết quả cho user (qua RabbitMQ `owl-notification`).

## API Endpoints

Base path: `/out-app-ticket-core` (Session cookie trừ khi ghi chú `None`)

| Method | Path | Mô tả | Auth |
|---|---|---|---|
| GET | `/api/public-url` | Lấy public URL của service | None |
| POST | `/public/zns/report` | Webhook nhận ZNS delivery report từ Infobip | None |
| GET | `/api/request-type` | Danh sách loại yêu cầu hỗ trợ | Session |
| GET | `/api/status` | Danh sách trạng thái ticket | Session |
| POST | `/api/ticket/create` | Tạo ticket hỗ trợ mới | Session + `create` |
| POST | `/api/ticket/search` / `/pageable-search` | Tìm ticket (2 endpoint: search không phân trang, pageable-search có phân trang) | Session + `read` |
| POST | `/api/ticket/search/status` | Tìm ticket theo ID và trạng thái | Session |
| POST | `/api/ticket/export` | Xuất danh sách ticket ra Excel | Session + `export` |
| GET | `/api/ticket/detail` | Chi tiết ticket | Session + `read` |
| GET | `/api/ticket/detail/bank-binding` | Ngân hàng liên kết của ticket | Session + `read` |
| GET | `/api/ticket/detail/submit-document` | Tài liệu đã nộp | Session + `read` |
| GET | `/api/ticket/detail/history` | Lịch sử thao tác ticket | Session + `read` |
| POST | `/api/ticket/update` | Cập nhật trạng thái (approve/reject/pending) | Session + `update` |
| POST | `/api/ticket/link-update` | Tạo link yêu cầu cập nhật tài liệu | Session + `update` |
| GET | `/api/ticket/{ticketId}/link-update` | Danh sách link update của ticket | Session + `read` |
| GET | `/api/link-update/{hashLink}` | Thông tin link update theo hash | Session |
| POST | `/api/ticket/comment` | Thêm bình luận vào ticket | Session + `update` |
| POST | `/api/ticket/message-queue` | Trigger gửi ZNS theo batch | Session + `create` |
| POST | `/api/document/audit` | Audit (duyệt/từ chối) tài liệu đã nộp | Session + `update` |
| POST | `/api/user-balance/liquidate` | Thanh lý số dư ví | Session + `update` |
| GET | `/api/file/submit-image/{fileId}` | Tải file tài liệu đã nộp | Session + `read` |

**Authentication**: session cookie (`user_token` PRD / `qc_user_token` QC), validate qua `master-tool.queryJwtUserSession`; authorization qua `master-tool.authorityFilter` theo resource path + permission type. Validate thất bại → HTTP 403 (bypass path: `/metrics`, `/health`, `/info`). gRPC nội bộ giữa `owl-out-app-ticket` và `owl-out-app-ticket-core` dùng HMAC-MAC (`clientKey` + `reqDate` + `hashLink`...), chống replay với ngưỡng `reqDate` không vượt quá 600 giây.

## Database (MariaDB — `owl-out-app-ticket-core`)

| Table | Mô tả |
|---|---|
| `ticket` | Bảng chính — thông tin ticket + metadata user (phone, zalo_id, KYC level, profile level, số dư, ngân hàng, ảnh CMND/selfie...) |
| `document` | Tài liệu user đã nộp |
| `link_update` | Link yêu cầu cập nhật tài liệu do CS tạo |
| `ticket_history` | Lịch sử thao tác — audit trail |
| `bank_binding` | Ngân hàng liên kết của user tại thời điểm tạo ticket |

**Lưu ý bảo mật**: không có encryption ở tầng application — ảnh lưu URL trỏ MinIO/S3.

# Test

## Quy trình test/check qua CS Tool

**Màn hình:** không có mục trên sidebar — bấm icon tìm kiếm trên header CS Tool, gõ "chứng từ", chọn "Outapp - Quản lý chứng từ" · QC: **<https://qc-support.zalopay.vn/ce/master/v4/apps/out_app_ticket>**
**Cần chuẩn bị:** user test thường (sẵn có) cho Reset PIN/Mở khóa/Tái sử dụng SĐT/Trust Thẻ/Xác minh chính chủ; riêng Thanh lý số dư và Đóng tài khoản cần user eKYC dưới 16 tuổi + số dư ví > 0 (tạo ở CE Agent › Data Test hoặc nhờ UM/dev cấp); Low balance cần user có tổng số dư ví + MMF dưới 200.000đ (Data Test); ảnh JPEG thật cho mọi ô upload, riêng ảnh thẻ ngân hàng ở "Xác minh chính chủ" cần ảnh thẻ thật (ảnh thường bị OCR từ chối).

### A. Tạo link yêu cầu cung cấp chứng từ

1. Bấm "Tạo Link".
2. Nhập "UserId" của user cần xử lý.
3. Chọn "Loại yêu cầu" (1 trong 7: Reset PIN, Tái sử dụng số điện thoại, Mở khóa tài khoản, Thanh lý số dư, Đóng tài khoản, Trust Thẻ, Xác minh chính chủ).
4. Chọn "Nguồn yêu cầu" (Call/Inapp/Chat) và nhập "SĐT nhận ZNS".
5. Bấm "Tạo".

**Kết quả đúng:**
- Ticket mới ở trạng thái "Tạo mới" — bị ẩn khỏi bộ lọc Trạng thái mặc định, phải đổi sang "Tất cả" mới thấy lại.
- Link submit chỉ lấy được qua icon Copy trên dòng ticket (không hiện dạng text để copy tay).
- Thiếu 1 trong 4 field bắt buộc thì không tạo được (lưu ý: thông báo lỗi hiện đang bằng tiếng Anh dù UI tiếng Việt, và hệ thống chưa validate định dạng UserId/SĐT — ghi nhận hiện trạng, chưa xác nhận có phải lỗi cần sửa).

### B. Tìm kiếm & lọc danh sách ticket

1. Nhập "Ticket Id" để tìm đúng 1 ticket (chỉ nhận chữ số; khi đã nhập thì các bộ lọc khác bị bỏ qua).
2. Hoặc lọc theo "Ngày tạo"/"Ngày xử lý" (khoảng tối đa 90 ngày), "Loại yêu cầu", "Trạng thái", "Nguồn yêu cầu", "User ID / SĐT", "SĐT nhận ZNS", "KYC level", "Người tạo".
3. Sắp xếp theo 1 trong các cột Loại yêu cầu/Ngày tạo/Ngày xử lý/Người xử lý/Trạng thái nếu cần.

**Kết quả đúng:**
- Danh sách khớp đúng điều kiện lọc; chọn khoảng ngày quá 90 ngày thì báo lỗi, không trả kết quả.
- Cột "Tác vụ" hiện "Xử lý" (ticket còn đang xử lý) hoặc "Xem" (ticket đã kết thúc), bấm vào mở tab chi tiết mới.

### C. Nộp chứng từ — Xác minh chính chủ

1. Mở hash link (không cần đăng nhập).
2. Trả lời câu hỏi "Bạn có thể cung cấp tất cả hình ảnh thẻ ngân hàng/số tài khoản đang liên kết với tài khoản không" rồi bấm "Tiếp tục".
3. Chọn "Có": bấm "Tiếp tục" thêm 1 lần nữa để vào màn upload ảnh thẻ/tài khoản ngân hàng (tối thiểu 1 ô nếu user có tối đa 3 ngân hàng liên kết, tối thiểu 3 ô nếu hơn 3 ngân hàng). Chọn "Không": khai 1 nguồn gốc số dư và upload 2 ảnh.
4. Upload 2 mặt CCCD/VNEID + 1 ảnh chân dung cầm giấy tờ tuỳ thân, bấm "Tiếp tục".
5. Nếu user chưa eKYC: điền thêm field "Thiết bị từng giao dịch hoặc đăng nhập".

**Kết quả đúng:**
- Nộp đủ chứng từ theo đúng điều kiện user → ticket chuyển "Chờ xử lý".
- User thuộc diện Low balance (ví + MMF dưới 200.000đ) không thấy câu hỏi/upload ảnh bank ở bước 2-3, vào thẳng bước 4 nhưng vẫn cần đủ 3 ảnh CCCD/chân dung.
- Ảnh thẻ lộ nguyên số (không che 6 đầu 4 cuối) hoặc không trích xuất được thông tin bị chặn ngay kèm thông báo lỗi tương ứng, không qua được bước tiếp theo.

### D. Nộp chứng từ — Reset PIN / Mở khóa tài khoản / Tái sử dụng SĐT / Trust Thẻ

1. Mở hash link của loại tương ứng.
2. Reset PIN, Mở khóa tài khoản: nộp theo đúng 2 bước như mục C (nguồn gốc số dư, rồi CCCD + chân dung).
3. Tái sử dụng SĐT: không có bước nguồn gốc số dư — nhập field "Số điện thoại cần đăng ký Zalopay" và upload 4 ảnh (2 mặt CCCD/VNEID, chân dung, ảnh chủ thuê bao nhà mạng), bấm "Tiếp tục".
4. Trust Thẻ: trước tiên upload ≥2 ảnh vào mục "Hình ảnh thẻ/tài khoản ngân hàng đang liên kết" và bấm "Tiếp tục" (trang chưa chuyển bước ngay); sau đó mới upload 2 mặt CCCD + chân dung và bấm "Tiếp tục" lần 2.

**Kết quả đúng:**
- Mỗi loại nộp đủ đúng bộ chứng từ của mình → ticket chuyển "Chờ xử lý".
- Riêng Tái sử dụng SĐT: thiếu field "Số điện thoại cần đăng ký Zalopay" thì nút "Tiếp tục" bị chặn, không gửi request upload nào.
- Riêng Trust Thẻ: nếu gộp cả 5 ô ảnh rồi chỉ bấm "Tiếp tục" 1 lần (sai thứ tự 2 bước) → 3 ảnh CCCD/chân dung bị xoá về trống kèm lỗi ẩn dưới từng ô.

### E. Nộp chứng từ — Thanh lý số dư / Đóng tài khoản

1. Mở hash link (chỉ test được với user eKYC dưới 16 tuổi, số dư ví > 0).
2. Nộp nguồn gốc số dư rồi CCCD 2 mặt + chân dung (cùng cấu trúc mục C).
3. Chọn 1 trong 3 phương án: "Thanh lý về Bank", "Thanh lý về Ví mới", hoặc "Từ bỏ số dư ví".

**Kết quả đúng:**
- Ticket chuyển "Chờ xử lý" sau khi chọn xong phương án.
- User không đạt điều kiện (chưa đủ tuổi hoặc không có số dư) thì form bị reset về lại màn nộp nguồn gốc số dư đầu tiên, không cho vào được bước chọn phương án.

### F. Xem chi tiết, bình luận & lịch sử

1. Từ danh sách, bấm "Xử lý"/"Xem" trên dòng ticket để mở tab "Chi tiết yêu cầu #{Ticket Id}".
2. Kiểm tra khối Thông tin ticket, Thông tin tài khoản (số dư ví lúc tạo link so với hiện tại), bảng Ngân hàng/Số thẻ/TK (số thẻ che giữa), bảng Chứng từ đã nộp, Lịch sử thao tác.
3. Nhập bình luận (tối đa 300 ký tự) rồi gửi.

**Kết quả đúng:**
- Bình luận mới hiện ngay trong tab Bình luận.
- Mọi thao tác tạo/chấp thuận/từ chối/tạo link cập nhật đều có dòng tương ứng trong Lịch sử.

### G. Duyệt (Chấp thuận) / Từ chối ticket

1. Ở trang chi tiết ticket đang "Chờ xử lý", đối chiếu Loại yêu cầu/Trạng thái/Chứng từ đã nộp.
2. Bấm "Chấp thuận" rồi xác nhận "Đồng ý"; hoặc bấm "Từ chối" rồi chọn lý do.

**Kết quả đúng:**
- Xác minh chính chủ, Trust Thẻ, Reset PIN, Tái sử dụng SĐT: Chấp thuận xong lên thẳng "Hoàn thành" (không gọi API hậu xử lý xuống backend).
- Mở khóa tài khoản: Chấp thuận gọi API unlock thật — lỗi thì hiện toast "Unlock account fail" và ticket vẫn ở "Chờ xử lý", không lên "Hoàn thành".
- Thanh lý về Bank: chuyển "Chờ thanh lý số dư" (nút Từ chối/Chấp thuận bị khoá ở trạng thái này), đợi khoảng 10 giây để hệ thống cập nhật kết quả giao dịch. Thanh lý về Ví mới/Từ bỏ số dư: tự tạo thêm 1 ticket Thu hồi liên kết.
- Từ chối: tự tạo đúng 1 link nộp chứng từ mới và gửi ZNS, không tạo trùng nhiều link cho cùng ticket.

### H. Xuất báo cáo

1. Ở màn danh sách, thiết lập bộ lọc cần xuất.
2. Bấm nút xuất báo cáo.

**Kết quả đúng:**
- File Excel tải về đúng theo điều kiện lọc hiện tại trên danh sách.

### Lưu ý khi test

- Luồng không cần đăng nhập, chỉ xác thực bằng hash link (hết hạn sau 1 giờ; link cập nhật nộp bổ sung hết hạn sau 72 giờ) — test kỹ: link hết hạn, dùng lại sau khi ticket đã Hoàn thành/Từ chối, không đoán được hash của ticket khác.
- Số ô ảnh bank cần nộp ở "Xác minh chính chủ" phụ thuộc số ngân hàng liên kết thật của user — từng ghi nhận có lần không nhất quán giữa 2 lần chạy liên tiếp cùng 1 account, cần theo dõi thêm nếu gặp lại.
- Case Thanh lý về Ví mới/Từ bỏ số dư tạo ticket Thu hồi nối tiếp — kiểm tra UserID và số tiền khớp đúng giữa 2 ticket.
- Case Thanh lý về Bank có độ trễ ~10 giây cập nhật trạng thái giao dịch — thử thao tác lại hoặc F5 trong lúc đang chờ để kiểm tra race condition.
- "Tạo link cập nhật" (chỉ xuất hiện ở trạng thái "Chờ khách hàng"): test nộp sai hạn, sai định dạng, nộp nhiều lần liên tiếp — chỉ bản nộp hợp lệ gần nhất được ghi nhận.
- Ở "Chờ xử lý" còn có các nút chuyển trạng thái chờ phối hợp: "Chờ Risk", "Chờ Lead", "Chờ bộ phận khác", "Chờ khách hàng", "Đóng yêu cầu" — test chuyển qua rồi quay lại "Chờ xử lý" đúng luồng, không bị kẹt trạng thái.

# Regression test

## Checklist regression — Outapp Ticket (Out-App Ticket Management)

Chạy lại khi có thay đổi ở `owl-out-app-ticket`, `owl-out-app-ticket-core`, hoặc bất kỳ request type nào (vì cả 7 loại dùng chung service lõi).

- **Tạo ticket (link submit chứng từ) thành công cho từng loại trong 7 request type**: `RESET_PIN`, `PHONE_RECYCLING`, `UNLOCK_ACCOUNT`, `LIQUIDATE_BALANCE`, `CLOSE_ACCOUNT`, `TRUST_CARD`, `VERIFY_IDENTITY` — mỗi loại tạo link qua CS Tool thành công, ticket khởi tạo đúng status **"Tạo mới"**, đúng metadata request type.
- **User cung cấp chứng từ thành công cho từng loại trong 7 request type**: submit chứng từ qua hash link thành công cho cả 7 loại → ticket chuyển từ "Tạo mới" sang **"Chờ xử lý"**; riêng Thanh lý số dư sau đó CS chấp nhận sẽ chuyển tiếp sang "Chờ Thanh lý số dư", còn Reset PIN/Xác minh chính chủ đi thẳng lên "Hoàn thành" khi CS xử lý xong (không gọi API).
- **Số chứng từ cần submit theo điều kiện user (Xác minh chính chủ, TC-01/12/13/14/15/16)**: đúng số khung ảnh hiển thị theo điều kiện thật — có bank liên kết ≤3/>3 (PCPOP-119250) vẫn cần thêm ảnh bank; Low balance (ví + MMF < 200.000đ, TC-15 đã eKYC và TC-16 chưa eKYC, cả 2 verify thật 2026-09-11) đều bỏ hẳn giai đoạn xác minh nguồn gốc số dư nhưng vẫn cần đủ 3 ảnh CCCD/chân dung như bình thường; field "Thiết bị từng giao dịch hoặc đăng nhập" gắn với điều kiện eKYC (chưa eKYC → có field — TC-16; đã eKYC → không có — TC-15), không liên quan tới Low balance hay bank liên kết.
- **Kiểm tra trạng thái ticket**: ticket chuyển qua trạng thái chờ xử lý đúng cho cả 7 loại, không bị kẹt hoặc nhảy sai bước.
- **Bàn giao sang Thu hồi tiền**: case "Thanh lý về Ví mới / Từ bỏ số dư" vẫn tự tạo đúng 1 link Thu hồi, UserID/số tiền vẫn khớp đúng giữa 2 ticket — đây là điểm nối trực tiếp với [[money_recovery]], cần test lại cả 2 chiều nếu 1 trong 2 đổi luồng.
- **Race condition Thanh lý về Bank (IBFT)**: độ trễ ~10s chờ update status vẫn được xử lý đúng nếu CS thao tác lại hoặc user F5/thoát trang giữa chừng.
- **link_update**: user không submit đúng hạn, submit sai định dạng, hoặc submit nhiều lần — vẫn chỉ ghi nhận đúng 1 lần submit hợp lệ gần nhất.
- **Audit trail**: mọi thao tác approve/reject/link_update vẫn được ghi đầy đủ vào `ticket_history`, không bị thiếu sau khi thêm field/luồng mới.
- **Không tạo trùng link**: ticket bị từ chối vẫn chỉ tạo đúng 1 link submit chứng từ mới cho mỗi lần từ chối.
- **Tra cứu danh sách ticket** (TC-17, TC-18, chỉ đọc): lọc theo User ID + Ngày tạo + Trạng thái "Tất cả" chỉ trả ticket của đúng user và đúng khoảng ngày (duyệt hết các trang, có đủ ticket mong đợi); tìm riêng theo Ticket Id (sau "Đặt lại") bỏ qua mọi điều kiện lọc khác, trả đúng 1 dòng, Trạng thái "Hoàn thành", cột Tác vụ chỉ có nút "Xem".

# Nguồn tài liệu

- 📄 [[CE] Out-App Ticket Management](https://confluence.zalopay.vn/display/PD/%5BCE%5D+Out-App+Ticket+Management)
- 📄 [[Service] owl-out-app-ticket-core](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524188)
- 📄 [[Service] owl-out-app-ticket](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524111)
- 📄 [[owl-out-app-ticket-core] API HTTP](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524195)
- 📄 [[owl-out-app-ticket-core] MariaDB](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524199)
- 📄 [Test Data Centralization > Customer Experience](https://confluence.zalopay.vn/display/PQE/Test+Data+Centralization#TestDataCentralization-CustomerExperience)
