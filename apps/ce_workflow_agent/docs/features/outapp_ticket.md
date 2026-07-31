# Outapp Ticket (Out-App Ticket Management)

# Knowledge

## Tổng quan

**Quản lý chứng từ** (**Out-App Ticket**) là luồng tạo và xử lý ticket hỗ trợ khách hàng **ngoài ứng dụng Zalopay** — dành cho user **không đăng nhập được app** (mất quyền truy cập, đổi máy, khóa tài khoản...) nhưng vẫn cần gửi yêu cầu hỗ trợ qua **web, không cần đăng nhập**.

Đây là 1 trong 7 hệ thống con của domain **Customer Experience (CE)**, thuộc **System: CS Ticket**

**Các loại yêu cầu hỗ trợ (request type) được hỗ trợ:**

| Request type | Mô tả |
|---|---|
| `RESET_PIN (9)` | Reset PIN |
| `PHONE_RECYCLING (2)` | Tái sử dụng số điện thoại |
| `ACCOUNT_REGISTER (3)` | Mở khóa tài khoản |
| `LIQUIDATE_BALANCE (6)` | Thanh lý số dư ví |
| `CLOSE_ACCOUNT (7)` | Đóng tài khoản |
| `TRUST_CARD (5)` | Xác thực thẻ |
| `IDENTITY_VERIFICATION (8)` | Xác minh chính chủ |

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

QC: **<https://qc-support.zalopay.vn/ce/master/v4/apps/out_app_ticket>**
PRD: **<https://support.zalopay.vn/ce/master/v4/apps/out_app_ticket>**

### A. Thanh lý số dư (Liquidate Balance)

1. Dùng 1 account đã có sẵn trên ZaloPay cần thanh lý số dư.
2. Vào tool CS → **Tạo link** với yêu cầu **Thanh lý số dư** với userid trên.
3. Copy link → **Submit chứng từ** theo yêu cầu.
4. Chọn 1 trong 3 option thanh lý: **Thanh lý về Bank**, **về Ví**, hoặc **Từ bỏ số dư ví** → Ticket chuyển status **"Chờ xử lý"**.
5. Vào tool CS process: **Chấp nhận / Từ chối**
   - **Chấp nhận** → tiếp bước 6, 7 → Ticket chuyển status **"Chờ Thanh lý số dư"**.
   - **Từ chối** → chọn lý do, tool tự tạo 1 link submit chứng từ mới → quay lại bước 3.
6. Case **Thanh lý về Bank** → Chấp nhận sẽ thực hiện **IBFT trực tiếp về Bank**, đợi ~10s để hệ thống update status giao dịch.
7. Case **Thanh lý về Ví mới / Từ bỏ số dư** → tool tự tạo 1 link **Thu hồi**, kèm hyperlink tới ticket Thu hồi → click link và thực hiện tiếp process Thu hồi.
8. Sau khi thanh lý thành công → Ticket update status về **"Hoàn thành"**.

### B. Xác minh chính chủ

1. Dùng 1 account đã có trên ZaloPay cần xác minh là tài khoản chính chủ (theo yêu cầu Risk).
2. Vào tool CS → **Tạo Link**. Modal có **4 field bắt buộc**: UserId, Loại yêu cầu (= Xác minh
   chính chủ), **Nguồn yêu cầu** (Call/Inapp/Chat), **SĐT nhận ZNS** — 2 field sau dễ bị bỏ sót
   nếu chỉ đọc UI thoáng qua. Bấm Tạo → ticket sinh ra status **"Tạo mới"** (ẩn khỏi filter mặc
   định của danh sách, phải đổi Trạng thái sang **"Tất cả"** mới thấy lại).
3. Copy link (chỉ lấy được qua **icon Copy** trên dòng ticket, không hiện dạng text) → mở link
   (không cần đăng nhập) → **Submit chứng từ**, gồm **2 bước**:
   - **Xác minh nguồn gốc số dư Ví**: chọn 1 trong 3 nguồn (Lịch sử giao dịch ngân hàng / Nhận
     tiền từ người khác-đối tác / Nhận tiền từ chương trình khuyến mãi), upload 2 ảnh.
   - **Cung cấp đầy đủ hình ảnh**: 2 mặt CCCD/VNEID + 1 ảnh chân dung rõ mặt cầm giấy tờ tuỳ thân
     (3 ảnh) — bước này **KHÁC HẲN** mô tả "verify-phone/OTP" trước đây, không có bước OTP nào.
4. Vào tool CS → dòng ticket bấm **Xử lý** (mở tab chi tiết riêng `/out_app_ticket/{ticketId}`)
   → bấm **Chấp thuận** (không phải "Chấp nhận") / **Từ chối** → dialog xác nhận bấm **Đồng ý**
   (không phải "Xác nhận").
5. Xác minh thành công → Ticket update status về **"Hoàn thành"** (không gọi API).
6. Gửi **ZMS** cho user qua SĐT.

**Verify qua test thật (2026-07-29) — toàn bộ luồng đã chạy thành công end-to-end**: cả 2 bước
submit chứng từ (3.1 xác minh nguồn gốc số dư, 3.2 CCCD + chân dung) đều verify được — API
`upload-file` nhận và trả SUCCESS kể cả với ảnh test không phải chứng từ thật, miễn dùng đúng
ảnh JPEG thật (không phải ảnh rỗng/placeholder) và đợi tới lúc bấm "Tiếp tục" của cả mục thay vì
đợi ngay sau mỗi ảnh (API chỉ gửi request tại thời điểm đó). Bước 4 verify được với nút **Chấp
thuận**/dialog **Đồng ý** — ticket lên đúng "Hoàn thành". Chưa verify riêng phần gửi ZMS (không
có quyền truy cập SMS thật của SĐT test) — xem `browser_outapp.py` để biết chi tiết implementation.

### C. Reset PIN

1. Dùng 1 account đã có trên Zalopay cần Reset PIN.
2. Vào tool CS → **Tạo link** với yêu cầu **Reset PIN**, kèm userid trên.
3. Copy link → **Submit chứng từ** theo yêu cầu.
4. Vào tool CS process: **Chấp nhận / Từ chối**.
5. Thành công → Ticket update status về **"Hoàn thành"** (không gọi API).
6. Gửi **ZMS** cho user qua SĐT.

### D. Mở khóa tài khoản (Unlock Account)

1. Dùng 1 account đã có trên Zalopay, cần đang ở trạng thái **BỊ KHOÁ** để mở khoá — xem tab
   **Data Test**, hiện chưa có hướng dẫn tự khoá 1 account test.
2. Vào tool CS → **Tạo Link** với yêu cầu **Mở khóa tài khoản**, kèm userid trên — modal + 4
   field giống mọi loại khác.
3. Mở hash link → **Submit chứng từ**: CÙNG cấu trúc 2 bước như Xác minh chính chủ — **Xác minh
   nguồn gốc số dư Ví** (2 ảnh) → **Cung cấp đầy đủ hình ảnh** (CCCD 2 mặt + chân dung, 3 ảnh).
4. Vào tool CS → **Xử lý** → verify Loại yêu cầu/Trạng thái/Chứng từ → bấm **Chấp thuận** →
   **Đồng ý**.
5. Khác Reset PIN/Xác minh chính chủ: bước Chấp thuận **GỌI API thật** xuống backend để unlock
   account — nếu account không thực sự bị khoá, backend trả lỗi (toast "Thất bại — Unlock
   account fail"), ticket **KHÔNG** chuyển sang "Hoàn thành" mà vẫn kẹt ở "Chờ xử lý".

**Verify qua test thật (2026-07-30)**: ①② chạy đúng, cấu trúc giống Xác minh chính chủ (upload
2+3 ảnh SUCCESS, ticket chuyển "Chờ xử lý"). ③ verify đúng cả 3 điều kiện trước duyệt, bình
luận "Oke" lưu thành công, bấm Chấp thuận/Đồng ý không lỗi phía UI — nhưng backend từ chối
"Unlock account fail" do account test dùng chung không ở trạng thái bị khoá thật. **Chưa verify
được case account THẬT bị khoá** (chưa có test user phù hợp) — xem tab Data Test.

### E. Tái sử dụng số điện thoại (Phone Recycling)

1. Dùng 1 account đã có trên Zalopay cần tái sử dụng lại số điện thoại đã đổi.
2. Vào tool CS → **Tạo Link** với yêu cầu **Tái sử dụng số điện thoại**, kèm userid.
3. Mở hash link → **Submit chứng từ**: **KHÁC** cấu trúc Xác minh chính chủ — **KHÔNG** có bước
   "Xác minh nguồn gốc số dư Ví", vào thẳng **Cung cấp đầy đủ các hình ảnh** gồm: field text
   **"Số điện thoại cần đăng ký Zalopay"** (bắt buộc) + 4 ảnh (2 mặt CCCD/VNEID, 1 chân dung, 1
   ảnh SIM/thuê bao nhà mạng).
4. Vào tool CS → **Xử lý** → **Chấp thuận** → **Đồng ý** → Ticket lên **"Hoàn thành"** (không gọi
   API, giống Reset PIN/Xác minh chính chủ).

**Verify qua test thật (2026-07-30)**: toàn bộ luồng chạy thành công end-to-end. 4/4 ảnh upload
SUCCESS (chỉ **1 giai đoạn**, không phải 2 như Xác minh chính chủ), ticket chuyển đúng "Chờ xử
lý" rồi "Hoàn thành" sau khi duyệt. Field "Số điện thoại cần đăng ký Zalopay" là field **RIÊNG**
của loại này — thiếu field này thì nút "Tiếp tục" bị validate chặn, không gửi request upload
nào (dễ nhầm là lỗi API).

### F. Trust thẻ (Trust Card)

1. Dùng 1 account đã có trên Zalopay cần xác thực thẻ.
2. Vào tool CS → **Tạo Link** — LƯU Ý: option trong dropdown ghi đúng là **"Trust Thẻ"**, không
   phải "Xác thực thẻ" như tên tiếng Việt có thể khiến đoán nhầm.
3. Mở hash link → **Submit chứng từ**: vào **Cung cấp đầy đủ các hình ảnh** gồm ít nhất 5 ô: 2
   mặt CCCD/VNEID, 1 chân dung, và mục riêng **"Hình ảnh thẻ/tài khoản ngân hàng đang liên kết"**
   (thêm ≥2 ô nữa) — nhiều ô hơn hẳn các loại khác.
4. *(Chưa verify được bước 4-5 — xem ghi chú verify dưới.)*

**Verify qua test thật (2026-07-30) — CHƯA HOÀN TẤT**: ① tạo ticket thành công, option "Trust
Thẻ" khớp đúng dropdown. ② submit chứng từ **CHƯA verify được**: lần chạy thật bị treo (không
có network response `upload-file` nào trả về, kể cả sau 40+ phút) và phải huỷ/restart server —
nghi ngờ mục "Hình ảnh thẻ/tài khoản ngân hàng đang liên kết" có cấu trúc DOM khác (nhiều ô
hơn, hoặc cần thao tác khác trước khi ô upload thật xuất hiện) mà `_upload_stage()` trong
`browser_outapp.py` chưa xử lý đúng. Cần điều tra lại DOM thật của mục này trước khi verify
tiếp ③.

### Luồng chưa có test data chi tiết

- Outapp - Lock Account

### Case cần lưu ý khi test

- Luồng hoàn toàn **không cần đăng nhập** — chỉ xác thực bằng **hash link** → cần test kỹ bảo mật của link: không đoán/brute-force được, hết hạn đúng thời điểm, không dùng lại được sau khi ticket đã xử lý xong (Hoàn thành/Từ chối).
- Case **Thanh lý về Ví mới / Từ bỏ số dư** tự tạo 1 link nối tiếp sang ticket **Thu hồi (Recall)** — test kỹ luồng bàn giao giữa 2 ticket, đảm bảo UserID/số tiền khớp đúng giữa Quản lý chứng từ và Thu hồi tiền (xem [[Thu hồi tiền]]).
- Case **Thanh lý về Bank (IBFT)** có độ trễ **~10s** để hệ thống cập nhật trạng thái giao dịch — test race condition nếu CS thao tác lại hoặc user F5/thoát trang trong lúc đang chờ.
- **Reset PIN** và **Xác minh chính chủ** hiện **không gọi API** khi chuyển status "Hoàn thành" (theo mô tả hiện tại) — cần verify đây có đúng là hành vi thiết kế hay thiếu sót, vì dễ khiến CS tưởng đã xử lý xong nhưng hệ thống backend chưa ghi nhận đồng bộ.
- **link_update** (CS yêu cầu bổ sung chứng từ) — test case user không submit lại đúng hạn, submit sai định dạng, hoặc submit nhiều lần liên tiếp; verify chỉ lần submit hợp lệ gần nhất được ghi nhận.
- Mọi thao tác approve/reject/link_update phải được ghi đầy đủ vào `ticket_history` — test để đảm bảo audit trail không bị thiếu khi tra soát sau này.
- Ticket từ chối phải tự tạo đúng 1 link submit chứng từ mới — test không tạo trùng nhiều link cho cùng 1 ticket gây nhầm lẫn cho user.

# Regression test

## Checklist regression — Outapp Ticket (Out-App Ticket Management)

Chạy lại khi có thay đổi ở `owl-out-app-ticket`, `owl-out-app-ticket-core`, hoặc bất kỳ request type nào (vì cả 7 loại dùng chung service lõi).

- **Tạo ticket (link submit chứng từ) thành công cho từng loại trong 7 request type**: `RESET_PIN`, `PHONE_RECYCLING`, `ACCOUNT_REGISTER`, `LIQUIDATE_BALANCE`, `CLOSE_ACCOUNT`, `TRUST_CARD`, `IDENTITY_VERIFICATION` — mỗi loại tạo link qua CS Tool thành công, ticket khởi tạo đúng status **"Tạo mới"**, đúng metadata request type.
- **User cung cấp chứng từ thành công cho từng loại trong 7 request type**: submit chứng từ qua hash link thành công cho cả 7 loại → ticket chuyển từ "Tạo mới" sang **"Chờ xử lý"**; riêng Thanh lý số dư sau đó CS chấp nhận sẽ chuyển tiếp sang "Chờ Thanh lý số dư", còn Reset PIN/Xác minh chính chủ đi thẳng lên "Hoàn thành" khi CS xử lý xong (không gọi API).
- **Kiểm tra trạng thái ticket**: ticket chuyển qua trạng thái chờ xử lý đúng cho cả 7 loại, không bị kẹt hoặc nhảy sai bước.
- **Bàn giao sang Thu hồi tiền**: case "Thanh lý về Ví mới / Từ bỏ số dư" vẫn tự tạo đúng 1 link Thu hồi, UserID/số tiền vẫn khớp đúng giữa 2 ticket — đây là điểm nối trực tiếp với [[money_recovery]], cần test lại cả 2 chiều nếu 1 trong 2 đổi luồng.
- **Race condition Thanh lý về Bank (IBFT)**: độ trễ ~10s chờ update status vẫn được xử lý đúng nếu CS thao tác lại hoặc user F5/thoát trang giữa chừng.
- **link_update**: user không submit đúng hạn, submit sai định dạng, hoặc submit nhiều lần — vẫn chỉ ghi nhận đúng 1 lần submit hợp lệ gần nhất.
- **Audit trail**: mọi thao tác approve/reject/link_update vẫn được ghi đầy đủ vào `ticket_history`, không bị thiếu sau khi thêm field/luồng mới.
- **Không tạo trùng link**: ticket bị từ chối vẫn chỉ tạo đúng 1 link submit chứng từ mới cho mỗi lần từ chối.

# Nguồn tài liệu

- 📄 [[CE] Out-App Ticket Management](https://confluence.zalopay.vn/display/PD/%5BCE%5D+Out-App+Ticket+Management)
- 📄 [[Service] owl-out-app-ticket-core](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524188)
- 📄 [[Service] owl-out-app-ticket](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524111)
- 📄 [[owl-out-app-ticket-core] API HTTP](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524195)
- 📄 [[owl-out-app-ticket-core] MariaDB](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524199)
- 📄 [Test Data Centralization > Customer Experience](https://confluence.zalopay.vn/display/PQE/Test+Data+Centralization#TestDataCentralization-CustomerExperience)
