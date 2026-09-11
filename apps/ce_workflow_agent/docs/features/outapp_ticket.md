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

### A. Thanh lý số dư (Liquidate Balance)

Tách thành 3 test case theo phương án (TC-05 = về Bank, TC-08 = về Ví mới, TC-09 = Từ bỏ số dư —
xem `OUTAPP_TC_CONFIG`/`REGRESSION_CASES` trong `app.py`), vì mỗi phương án có kết quả cuối khác
nhau dù cùng chung request type "Thanh lý số dư" và cùng bị chặn ở cùng 1 chỗ (xem verify bên
dưới).

1. Dùng 1 account đã có sẵn trên ZaloPay cần thanh lý số dư — **điều kiện Confluence**: eKYC ghi
   ngày sinh **DƯỚI 16 TUỔI** + ví Zalopay có **balance > 0**.
2. Vào tool CS → **Tạo link** với yêu cầu **Thanh lý số dư** với userid trên.
3. Copy link → **Submit chứng từ** theo yêu cầu.
4. Chọn 1 trong 3 option thanh lý: **Thanh lý về Bank**, **về Ví**, hoặc **Từ bỏ số dư ví** → Ticket chuyển status **"Chờ xử lý"**.
5. Vào tool CS process: **Chấp nhận / Từ chối**
   - **Chấp nhận** → tiếp bước 6, 7 → Ticket chuyển status **"Chờ Thanh lý số dư"**.
   - **Từ chối** → chọn lý do, tool tự tạo 1 link submit chứng từ mới → quay lại bước 3.
6. Case **Thanh lý về Bank** → Chấp nhận sẽ thực hiện **IBFT trực tiếp về Bank**, đợi ~10s để hệ thống update status giao dịch.
7. Case **Thanh lý về Ví mới / Từ bỏ số dư** → tool tự tạo 1 link **Thu hồi**, kèm hyperlink tới ticket Thu hồi → click link và thực hiện tiếp process Thu hồi.
8. Sau khi thanh lý thành công → Ticket update status về **"Hoàn thành"**.

**Verify thật 2026-08-14 (OUTAPP_TICKET_TEST_USER_ID dùng chung) — CHƯA HOÀN TẤT, bị chặn SỚM
HƠN cả bước 4 (chọn phương án)**: sau khi nộp đủ 2 ảnh "Xác minh nguồn gốc số dư Ví" + 2 CCCD +
1 chân dung, hệ thống gọi API `check-low-balance` và `check-map-bank` — nếu account không đạt
điều kiện (đúng trường hợp account dùng chung, KHÔNG khớp "eKYC dưới 16 tuổi + balance > 0" ở
bước 1), toàn bộ form **RESET VỀ TẬN MÀN "Xác minh nguồn gốc số dư Ví" đầu tiên**, kèm lỗi ẩn
"Vui lòng nhập đầy đủ hình ảnh" dưới từng ô (không phải alert rõ ràng, dễ nhầm là do ảnh test
lỗi). Vòng lặp reset này khiến ban đầu tưởng nhầm là bug automation/DOM lạ — thực chất là đúng
hành vi hệ thống khi account không đạt điều kiện nghiệp vụ đã ghi ở Confluence từ trước. Cần
account test riêng, eKYC dưới 16 tuổi + có balance thật, để verify tiếp được bước 4-8 (bao gồm
tìm đúng UI chọn 3 phương án Bank/Ví/Từ bỏ, mà automation hiện tại vẫn CHƯA xử lý tới).

**"Đóng tài khoản" (CLOSE_ACCOUNT) dùng CHUNG sub-flow này**: verify thật 2026-08-14 xác nhận
mở hash link của 1 ticket "Đóng tài khoản" cho ra ĐÚNG CÙNG màn hình "Xác minh nguồn gốc số dư
Ví" y hệt trên (không phải luồng riêng) — cũng tách thành 3 test case theo phương án (TC-06 =
về Bank, TC-10 = về Ví mới, TC-11 = Từ bỏ số dư). Nghi cùng điều kiện + cùng bị chặn ở
check-low-balance/check-map-bank như trên, nhưng CHƯA verify hết tới cuối (chưa thử account đủ
điều kiện) để xác nhận chắc chắn 100%.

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

**Điều kiện "user có bank liên kết" (TC-12, verify 2026-08-18)**: Confluence không ghi rõ điều
kiện KYC/bank cho "Xác minh chính chủ" (khác Thanh lý số dư/Đóng tài khoản, vốn có điều kiện
eKYC/balance rõ ràng). Tra profile `OUTAPP_TICKET_TEST_USER_ID` (dùng chung mọi TC) qua "Thông
tin tài khoản" (read-only) cho thấy mục **"KYC Condition: Đang liên kết ngân hàng"** = **Có** —
nghĩa là TC-01 (chạy cùng account, chọn nguồn "Lịch sử giao dịch ngân hàng") trên thực tế đã
verify đúng path này cho 1 user THẬT SỰ có bank liên kết, dù trước đây không xác nhận rõ. Tách
TC-12 để track riêng precondition này trong regression suite — dùng CHUNG flow/config với TC-01
(xem `OUTAPP_TC_CONFIG["TC-12"]`), chưa tự chạy ①②③ riêng để tránh tạo thêm 1 ticket thật trùng
lặp không cần thiết.

**PCPOP-119250 — rule đếm ảnh chứng từ bank theo số lượng bank liên kết (TC-13/14, verify thật
2026-08-18)**: ticket yêu cầu đổi UI "Xác minh chính chủ" — user có **≤3 bank liên kết** cần
cung cấp tối thiểu **1** ảnh chứng từ bank, user có **>3 bank** cần tối thiểu **3** ảnh, cộng
thêm 1 field mới "Thiết bị từng đăng nhập". Verify live nhiều lần cho thấy **3 phát hiện quan
trọng khác hẳn suy đoán ban đầu từ mô tả ticket**:

1. **Bước "Xác minh nguồn gốc số dư Ví" đã đổi hẳn cho riêng "Xác minh chính chủ"**: màn 3-option
   cũ (Lịch sử giao dịch ngân hàng/Nhận tiền từ người khác/Nhận tiền từ khuyến mãi) **không còn
   xuất hiện nữa** — thay bằng 1 câu hỏi Có/Không MỚI: "Bạn có thể cung cấp tất cả hình ảnh thẻ
   ngân hàng/số tài khoản đang liên kết với tài khoản không". Chọn **"Có"** rồi bấm **"Tiếp tục"
   một lần nữa** (KHÔNG lộ khung upload ngay trên cùng màn — phải rời màn câu hỏi trước) mới vào
   đúng màn đếm ảnh theo rule. Radio này là component custom (không phải antd, khớp qua
   `label[value="YES"/"NO"]`, không phải `.ant-radio`) — đã cập nhật
   `browser_outapp.py::_select_bank_binding_evidence_choice()` để xử lý, tham số
   `bank_binding_evidence_choice` của `submit_documents()` (mặc định "Có").
2. **Số khung upload KHÔNG NHẤT QUÁN giữa các lần chạy**: verify với `OUTAPP_TICKET_TEST_USER_ID`
   (xác nhận có **6 bank liên kết** qua mục "Thông tin liên kết", Thông tin tài khoản) — lần chạy
   ĐẦU TIÊN ra đúng **3 khung** "Chọn hình" (khớp rule >3 bank), nhưng các lần chạy SAU đó (cùng
   account, cách nhau vài phút, đã loại trừ do timing/hydration) chỉ ra **1 khung** — nghi
   `check-map-bank` có cache/rate-limit trả nhầm giá trị mặc định thay vì đếm lại mỗi lần, **CẦN
   dev team xác nhận lại**, chưa kết luận chắc chắn nguyên nhân.
3. **Ảnh test hiện tại KHÔNG đủ để verify hết end-to-end**: khung upload ảnh bank ở đây validate
   CHẶT hơn hẳn Trust Thẻ (mục F) — ảnh không phải thẻ ngân hàng thật (OCR fail) bị chặn CỨNG
   ngay client-side ("Không thể trích xuất thông tin từ ảnh, vui lòng thử lại với ảnh khác"),
   không cho bấm "Tiếp tục" qua — khác Trust Thẻ (OCR fail vẫn cho qua, chỉ `pan=null`). Field
   mới "Thiết bị từng giao dịch hoặc đăng nhập" (placeholder thật: "Nhập thông tin thiết bị (VD:
   Iphone 17, ...)") điền được ngay qua `extra_fields`, xác nhận lưu đúng giá trị trên form.

Do (3), TC-13 (>3 bank) **CHƯA pass được end-to-end** với `BANK_TEST_IMAGE_PATH` hiện tại — cần
1 ảnh trông giống thẻ ngân hàng thật hơn để verify tiếp các bước CCCD/chân dung/duyệt. TC-14
(≤3 bank) còn "pending" vì chưa có account test nào xác nhận điều kiện ≤3 bank liên kết.

**Rule Low balance (TC-15, mô tả từ người vận hành, verify thật 2026-09-11, ticket
`8501789119990184`)**: user đã eKYC và có tổng balance (ví + MMF) **< 200.000đ** thì form bỏ hẳn
màn "Xác minh nguồn gốc số dư Ví" (không câu hỏi Có/Không PCPOP-119250 ở trên, không 3-option
nguồn cũ) — **CHỈ CÒN ĐÚNG 1 giai đoạn** "Cung cấp đầy đủ hình ảnh", nhưng giai đoạn đó vẫn cần
**đủ 3 ảnh** (2 mặt CCCD/VNEID + 1 ảnh chân dung) như mô tả chuẩn ở mục B — **KHÔNG giảm xuống
còn 2 ảnh** như giả định ban đầu. Điểm khác biệt thật sự của Low balance là **bỏ hẳn giai đoạn
xác minh nguồn gốc số dư** (giai đoạn 2-5 ảnh bank tuỳ TC), không phải giảm số ảnh CCCD/chân
dung. Không cần sửa `browser_outapp.py`: `submit_documents()`/`_select_bank_binding_evidence_choice()`
đã tự bỏ qua an toàn nếu bước tương ứng không xuất hiện trên form, và `_run_document_stages()` tự
đếm đúng số khung thật thay vì giả định cố định — chạy trọn ①②③ qua ticket trên PASS hoàn toàn,
lên đúng status "Hoàn thành". Verify lại lần 2 (ticket `8351789122212671`) riêng cho field "Thiết
bị từng giao dịch hoặc đăng nhập" bằng snapshot chụp NGAY TRƯỚC lúc upload
(`_debug_outapp_before_upload.html`/`.png` trong `browser_outapp.py::submit_documents()`, khác
`_debug_outapp.html` cũ vốn chụp SAU khi hết giai đoạn — dễ đọc nhầm màn xác nhận cuối thành màn
upload, xem TC-16 bên dưới): field này **KHÔNG** xuất hiện cho account đã eKYC.

**Chuẩn bị account (2026-09-11)** — KHÁC với ghi chú ban đầu ("ngoài phạm vi automation"): repo
này thực ra CÓ automation thật cho việc này, qua trang **`/data-test`** (gRPC `UserLifeCycle`/
`UserEkycNfc` + HTTP `bookkeeping-proxy`, xem `service_grpc_user_life_cycle.py`/
`service_grpc_user_ekyc_nfc.py`/`service_http_bookkeeping.py`). Đã tạo qua trang này: UserID
`260911000000012` (SĐT `84317073730`) — `RegisterByPhone` + Set KYC (`SetIdentityProfile`, số
giấy tờ `107241865224`) + Set NFC (`SetUserNFC`) + nạp ví 2.000đ (`/data-test/push-money`) đều
**THÀNH CÔNG THẬT** (response cuối: `returncode: 1, returnmessage: Successful`,
`currentBalance: 2000` trên ledger ví `USER:260911000000012`) — account này giờ đủ điều kiện Low
balance để chạy TC-15 thật.

Bước nạp ví ban đầu bị chặn bởi **2 lỗi cùng lúc**, cả 2 đều đã sửa: (1) `BOOKKEEPING_HASH_KEY`
trong `.env` vẫn là giá trị `sig` mẫu cũ (`c7fcc2...`) thay vì secret thật — người vận hành đã
cập nhật; (2) bug trong `add_cash()`/`_compute_sig()`: ký nhầm bằng `data["appTransID"]` (có tiền
tố `ceagent_`) thay vì `data["transID"]` (timestamp thô) — phát hiện được nhờ đối chiếu đúng
script JS/k6 gốc do người vận hành cung cấp (biến local `appTransID` dùng để ký là timestamp thô,
`data.appTransID` với tiền tố `k6_` chỉ dùng để log/hiển thị, không tham gia tính `sig`). Xem
docstring `service_http_bookkeeping.py` mục "Bug tìm ra 2026-09-11" cho chi tiết đầy đủ.

Ngoài ra, outapp-ticket **CHƯA có cơ chế override UserID theo từng TC** (khác freeze-balance/
money-recovery/tpe-transaction) — mọi TC (TC-01..16) đều dùng chung `OUTAPP_TICKET_TEST_USER_ID`
trong `.env`. Để chạy TC-15 thật với đúng account Low balance này, cần **tạm đổi**
`OUTAPP_TICKET_TEST_USER_ID` sang `260911000000012` trước khi bấm ①②③, rồi đổi lại giá trị cũ
sau khi xong.

**TC-16 (biến thể của TC-15, mô tả từ người vận hành, verify thật 2026-09-11, ticket
`8211789120938417`)**: user Low balance (ví + MMF < 200.000đ) nhưng **CHƯA eKYC** (khác TC-15) —
vẫn chỉ 1 giai đoạn "Cung cấp đầy đủ hình ảnh" với đúng 3 ảnh (CCCD 2 mặt + chân dung) như TC-15,
nhưng màn hình đó **CÓ THÊM** field "Thiết bị từng giao dịch hoặc đăng nhập" (xác nhận qua quan
sát trực tiếp cửa sổ Chromium lúc chạy, ĐÚNG như giả thuyết ban đầu), điền thành công `Iphone 18`
qua `extra_fields`. (Kết luận trước đó ghi ở đây — "field không xuất hiện" — là SAI, dựa nhầm vào
`_debug_outapp.html` chụp SAU KHI hết giai đoạn upload, tức màn xác nhận cuối "Bổ sung thông tin
thành công", không phải màn upload lúc field này còn hiện; `slots_found`/`slots_set` cũng chỉ đếm
`input[type=file]`, không phản ánh field text này.) Verify lại TC-15 (đã eKYC) bằng snapshot đúng
thời điểm xác nhận field này **KHÔNG** xuất hiện ở đó (xem mục trên) — **kết luận cuối**: field
"Thiết bị từng giao dịch hoặc đăng nhập" gắn với điều kiện **eKYC** (chưa eKYC → có field, đã
eKYC → không có), không phải Low balance hay nhánh PCPOP-119250 (bank liên kết) như 2 giả thuyết
trước đó.

Cũng đã sửa 1 bug liên quan trong `_run_document_stages()`: routing cũ coi HỄ trang có section
"Hình ảnh thẻ/tài khoản ngân hàng đang liên kết" là rẽ sang luồng 2-bước riêng của Trust Thẻ
(`_run_trust_card_document_flow`) — sai với "Xác minh chính chủ" vì section này giờ đứng RIÊNG 1
mình (không co-located cùng CCCD/chân dung như Trust Thẻ thật). Đã sửa để chỉ rẽ sang luồng Trust
Thẻ khi CCCD_SECTION_LABEL cũng xuất hiện ĐỒNG THỜI, nếu không thì xử lý như 1 giai đoạn bình
thường của vòng lặp chung (dùng được `extra_fields` để điền field Thiết bị mới).

### C. Reset PIN

1. Dùng 1 account đã có trên Zalopay cần Reset PIN.
2. Vào tool CS → **Tạo link** với yêu cầu **Reset PIN**, kèm userid trên.
3. Copy link → **Submit chứng từ** theo yêu cầu.
4. Vào tool CS process: **Chấp nhận / Từ chối**.
5. Thành công → Ticket update status về **"Hoàn thành"** (không gọi API).
6. Gửi **ZMS** cho user qua SĐT.

### D. Mở khóa tài khoản (Unlock Account)

1. Dùng 1 account đã có trên Zalopay, cần đang ở trạng thái **BỊ KHOÁ** để mở khoá. Từ
   2026-08-11, bước automation ① tự động lo việc này: trước khi tạo ticket, nó tự tạo 1 "Yêu
   cầu" **Khóa tài khoản** qua **TÀI KHOẢN → Thông tin** (tìm user → nút "Tạo yêu cầu" ở góc trên
   phải kết quả → trang `ce_user_request2/create-request`, field `type`="Khóa tài khoản",
   `desc`=mô tả bắt buộc, `detailDesc`=1 trong 10 lý do cụ thể) — xem
   `browser_userquery.create_account_request()`. Deep-link thẳng vào URL trang tạo yêu cầu
   (`?zalopay_id=...`) **không dùng được** (trang trắng, SPA cần state từ bước tìm kiếm trước đó).
2. Vào tool CS → **Tạo Link** với yêu cầu **Mở khóa tài khoản**, kèm userid trên — modal + 4
   field giống mọi loại khác.
3. Mở hash link → **Submit chứng từ**: CÙNG cấu trúc 2 bước như Xác minh chính chủ — **Xác minh
   nguồn gốc số dư Ví** (2 ảnh) → **Cung cấp đầy đủ hình ảnh** (CCCD 2 mặt + chân dung, 3 ảnh).
4. Vào tool CS → **Xử lý** → verify Loại yêu cầu/Trạng thái/Chứng từ → bấm **Chấp thuận** →
   **Đồng ý**.
5. Khác Reset PIN/Xác minh chính chủ: bước Chấp thuận **GỌI API thật** xuống backend để unlock
   account — nếu account không thực sự bị khoá, backend trả lỗi (toast "Thất bại — Unlock
   account fail"), ticket **KHÔNG** chuyển sang "Hoàn thành" mà vẫn kẹt ở "Chờ xử lý".
6. SAU bước 4 (bất kể pass/fail), automation tự tạo lại 1 "Yêu cầu" **Mở khóa tài khoản** qua
   CHÍNH trang Thông tin tài khoản ở bước 1 — vì `OUTAPP_TICKET_TEST_USER_ID` dùng CHUNG cho mọi
   TC khác (Freeze Balance, Money Recovery, TPE...), phải trả account về trạng thái hoạt động
   bình thường ngay sau khi chạy xong TC-04, không để account này kẹt ở trạng thái bị khoá làm
   fail các TC khác chạy sau.

**Verify qua test thật (2026-08-12, ticket 10891786530422999)**: toàn bộ ①②③ pass thật
END-TO-END lần đầu tiên — tự khoá tài khoản thật ở ①, tạo ticket, submit 3 ảnh SUCCESS (số
giai đoạn/ô KHÔNG cố định, tự dò theo form thật), ③ verify đúng cả 3 điều kiện, bình luận "Oke",
Chấp thuận/Đồng ý thành công, ticket chuyển đúng "Hoàn thành" — KHÔNG còn lỗi "Unlock account
fail" (lần chạy 2026-07-30 trước đó fail đúng chỗ này vì account chưa thật sự bị khoá, TRƯỚC khi
có bước tự khoá ở ① tại 2026-08-11). Automation tự mở khoá lại thành công sau khi duyệt, không
có cảnh báo `restore_warning`.

**Kiến trúc "1 browser dùng chung" (2026-08-12)**: bước tự khoá (`browser_userquery.py`) và luồng
Out-App Ticket (`browser_outapp.py`) trước đây mỗi module tự launch 1 Chromium RIÊNG — khiến 1
lần chạy TC-04 mở ra 2 CỬA SỔ cùng lúc dù chỉ chạy 1 test case, dù cả 2 đã dùng chung 1 file
session đăng nhập (`storage_state`). Theo yêu cầu người vận hành, gộp về dùng chung ĐÚNG 1 browser
và 1 context qua `browser_shared_session.py` — mỗi module vẫn giữ 1 TAB riêng trong browser đó
(không dùng chung tab, tránh 2 module điều hướng đụng nhau). idle-close (tự đóng sau 2 phút không
hoạt động) cũng chuyển về dùng chung 1 timer duy nhất ở đây — nếu để mỗi module tự đóng riêng như
trước, module A đóng cả browser trong lúc module B (dùng chung) đang thao tác dở sẽ làm gãy giữa
chừng (gặp đúng lỗi này khi test thủ công: dừng quá 2 phút giữa bước ① và ② khiến ② báo lỗi
"Target page, context or browser has been closed" — chạy lại liền mạch thì không sao, đây là
hành vi idle-close ĐÚNG như thiết kế, không phải bug).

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
4. Bấm "Kiểm tra & Duyệt" → "Chấp thuận" → status chuyển "Hoàn thành".

**Verify qua test thật (2026-08-14) — HOÀN TẤT, PASS trọn vẹn (ticket 5961786698296761)**. Mục
"Hình ảnh thẻ/tài khoản ngân hàng đang liên kết" xử lý qua **luồng 2 BƯỚC RIÊNG BIỆT**, khác hẳn
mọi loại yêu cầu khác (giải thích cho lần treo chưa verify được trước đó, 2026-07-30):

- **Bước 1**: set 2 ảnh vào section thẻ ngân hàng → bấm "Tiếp tục" → gọi API
  `.../api/outapp-ticket/extract-bank-card` (OCR đọc số thẻ) cho từng ảnh — trang KHÔNG chuyển
  bước, ảnh vẫn giữ nguyên, nút "Tiếp tục" vẫn còn.
- **Bước 2**: set tiếp 2 ảnh CCCD + 1 ảnh chân dung → bấm "Tiếp tục" LẦN 2 → gọi API
  `upload-file` cho từng ảnh + `submit-document` cuối cùng → status chuyển "Chờ xử lý".

**QUAN TRỌNG**: nếu set đủ cả 5 ô CÙNG LÚC rồi bấm "Tiếp tục" 1 LẦN (như cách làm đúng cho mọi
loại khác) — 3 ảnh CCCD/chân dung bị **RESET về trống**, kèm lỗi ẩn "Vui lòng nhập đầy đủ hình
ảnh" hiện dưới từng section (không phải alert rõ ràng, dễ bỏ sót). Đây là nguyên nhân thật của
lần treo/fail trước đó — không phải do DOM khác cấu trúc, mà do gọi "Tiếp tục" sai thứ tự
(nhầm tưởng model 1-bước như các loại khác).

**Phát hiện thêm — không nhất quán giữa các lần chạy**: đôi khi sau bước 2, server gọi thêm API
`check-bank-binding` (kiểm tra thẻ vừa OCR có khớp 1 tài khoản ngân hàng ĐÃ LIÊN KẾT thật của
user hay không, trả `{"number_of_binding_bank": N}`) — nếu N=0 (account test không có thẻ liên
kết), form bị reset và Trust Thẻ **không thể pass được** dù ảnh gì đi nữa (giới hạn DATA của
account test). Nhưng có lần chạy KHÁC lại bỏ qua hẳn nhánh này, pass thẳng qua `upload-file` —
nghi do ảnh test (`OUTAPP_TICKET_TEST_IMAGE_PATH`, không phải ảnh thẻ ngân hàng thật) khiến OCR
cho kết quả không nhất quán giữa các lần (`extract-bank-card` cũng thường trả `pan: null` — không
đọc được số thẻ từ ảnh test, nhưng bản thân điều đó KHÔNG chặn submit). Code
(`browser_outapp.py::_run_trust_card_document_flow()`) đã xử lý đúng cả 2 nhánh, không raise lỗi
sai khi gặp nhánh bị chặn — chỉ báo rõ nguyên nhân nghiệp vụ.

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
- **Số chứng từ cần submit theo điều kiện user (Xác minh chính chủ, TC-01/12/13/14/15/16)**: đúng số khung ảnh hiển thị theo điều kiện thật — có bank liên kết ≤3/>3 (PCPOP-119250) vẫn cần thêm ảnh bank; Low balance (ví + MMF < 200.000đ, TC-15 đã eKYC và TC-16 chưa eKYC, cả 2 verify thật 2026-09-11) đều bỏ hẳn giai đoạn xác minh nguồn gốc số dư nhưng vẫn cần đủ 3 ảnh CCCD/chân dung như bình thường; field "Thiết bị từng giao dịch hoặc đăng nhập" gắn với điều kiện eKYC (chưa eKYC → có field — TC-16; đã eKYC → không có — TC-15), không liên quan tới Low balance hay bank liên kết.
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
