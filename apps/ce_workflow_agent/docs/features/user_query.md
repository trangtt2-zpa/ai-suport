# Truy vấn thông tin user


# Knowledge


## Tổng quan


**Thông tin tài khoản** là nhóm tính năng cho phép CS/OP **tra cứu toàn diện thông tin tài khoản người dùng Zalopay** — profile cơ bản, KYC, số dư, thiết bị đăng nhập, risk/blacklist, NFC eKYC, face authentication, Pay by Wallet, lì xì, và tài khoản MMF.


Thuộc **System: CS Tool**
**#1 "Thông tin tài khoản"**: tra cứu user profile, fee, limitation, lock device, history; đánh dấu user gian lận.


## Kiến trúc & Service liên quan


Truy vấn user đi qua **3 tầng service**:


```
CS Agent (CXM Tool)
 └─ CXM Token → cxm-user-profile     (BFF — NFC/face-authen/risk/PayByWallet/lixi/MMF)
      └─ gRPC → owl-user-profile     (tổng hợp snapshot cho CSTool)
           └─ gRPC → user-profile    (core, User Domain — profile/KYC/PIN/bank gốc)
```

Lưu ý: `cxm-user-profile` cũng gọi trực tiếp `user-profile` (core) và một số service khác (`user-life-cycle`, `user-asset-v2`, `cash-loan-service`, `financial-profile`) qua proxy — không phải mọi truy vấn đều đi qua `owl-user-profile` như sơ đồ 3 tầng ngụ ý.


### `user-profile` (Core — User Domain)


- **Vai trò**: internal service cấp thấp nhất, cung cấp gRPC API truy vấn thông tin người dùng gốc (profile cơ bản, KYC, lock status, PIN, ngân hàng liên kết) và xác thực PIN.
- **Squad Owner**: user-management (khác domain CE) — **Tier level: 1** (hệ thống lõi, không phải CE tự quản).
- **Tech stack**: Java 17, Spring Boot 2.7.18, gRPC, Redisson.
- **Trách nhiệm chính**:
 - Truy vấn profile theo `userId`, số điện thoại, hoặc Zalo ID (đơn lẻ và batch)
 - Truy vấn lịch sử thay đổi profile theo userId/phone/zaloId/CMND-CCCD
 - Xác thực PIN — đếm số lần nhập sai (tối đa 5 lần), publish event qua Kafka cluster "10" (`10.30.83.98/99/100:9092`) khi xác thực thành công
 - Cache read-through trên Redis (TTL 30 ngày) giảm tải MySQL cho query hot
 - Enrich profile với thông tin ngân hàng liên kết (gRPC `bank-binding` → `BankBinding/GetBindingBanks`, timeout 1s) và tiền gửi kỳ hạn (gRPC `fd-account` → `Query/GetUserProfile`, timeout 1s)


### `owl-user-profile` (Tổng hợp cho CSTool)


- **Vai trò**: tổng hợp thông tin người dùng phục vụ CS agent — snapshot, tra cứu tài chính, risk, thiết bị đăng nhập.
- **Tech stack**: Java 1.8, Spring Boot 2.5.5, gRPC.
- **Trách nhiệm chính**:
 - Tổng hợp **snapshot** (basic profile, KYC, lock status, PIN status, balance) tại 1 thời điểm cụ thể — phục vụ tra lịch sử tài khoản
 - Tra cứu thông tin tài chính: số dư TKTL (tín dụng), Pay Later, balance, financial profile
 - Kiểm tra risk/blacklist qua Risk service (titan-grpc), cảnh báo fraud user
 - Nhận message RabbitMQ để xử lý snapshot theo lô, lưu vào MySQL phục vụ tra lịch sử
 - API nội bộ: lock/unlock tài khoản tài chính, reset KYC, tra thiết bị đăng nhập gần nhất, hạn mức user


### `cxm-user-profile` (BFF cho CXM Tool)


- **Vai trò**: Backend-for-Frontend, cung cấp unified API layer cho CS staff.
- **Tech stack**: Go 1.19, gRPC-Gateway v2.
- **Trách nhiệm chính**:
 - Quản lý ticket **NFC eKYC**: xem danh sách/chi tiết, phê duyệt/từ chối, export Excel
 - Quản lý ticket **Face Authentication**: xem danh sách, post-check phê duyệt/từ chối, export
 - Tra cứu **risk/net profit** qua titan RPI
 - Xem thẻ **Pay by Wallet** và lịch sử vòng đời thẻ (Elasticsearch)
 - Kiểm tra **lì xì (lixi)**: bundle info, lịch sử mua, lịch sử mở
 - **Bulk toggle tài khoản MMF (SDSL)**: upload Excel, xử lý hàng loạt, gửi kết quả qua email
 - Proxy transparent tới các upstream service (user-profile, user-life-cycle, user-asset-v2, cash-loan-service, financial-profile)


## API Endpoints


### `user-profile` (gRPC, internal — User Domain)


| Method | Mô tả |
|---|---|
| `QueryByUserId` | Truy vấn profile theo Zalopay user ID |
| `QueryByListUserId` | Truy vấn profile theo danh sách user ID (batch) |
| `QueryByPhone` | Truy vấn profile theo số điện thoại |
| `QueryByZaloId` | Truy vấn profile theo Zalo ID |


### `owl-user-profile` (base path `/profile/api` & `/internal/profile/api`)


| Method | Path | Chức năng | Auth |
|---|---|---|---|
| GET | `/profile/api/snapshot` | Snapshot thông tin user tại 1 thời điểm | Session cookie |
| GET | `/profile/api/fraud-user/warning-info` | Cảnh báo fraud user | Session cookie |
| GET | `/profile/api/user-rule-info` | Risk/blacklist của user | Session cookie |
| GET | `/profile/api/internal/financial-info` | Thông tin tài chính (S2S) | HMAC |
| GET | `/profile/api/internal/bank-link-info` | Danh sách liên kết ngân hàng (S2S) | HMAC |
| POST | `/profile/api/bank-link/unlink` | Huỷ liên kết ngân hàng (nút "Huỷ liên kết" ở CS Tool); body: user_id, bank_code, payment_instrument (ACC, ...), first_no, last_no, force_remove | Session cookie |
| POST | `/profile/api/internal/financial-profile` | Financial profile (S2S) | HMAC |
| GET | `/internal/profile/api/financial-profile/{userId}` | Financial profile theo userId | Session cookie |
| POST | `/profile/api/internal/filter-by-userid` / `filter-by-phone` / `filter-conditions` | Tìm kiếm user profile (S2S) | HMAC |
| POST | `/profile/api/internal/user-tier` | Loyalty tier (S2S) | HMAC |
| POST | `/profile/api/internal/remove-kyc` | Reset KYC (S2S) | HMAC |
| POST | `/internal/profile/api/user` | Thông tin user profile (CSTool) | Session cookie |
| GET | `/internal/profile/api/user-asset` / `/finance` / `/pay-later` / `/loyalty` | Số dư, tài chính, Pay Later, loyalty | Session cookie |
| POST | `/internal/profile/api/financial/account-action` | Lock/unlock tài khoản tài chính | Session cookie |
| GET | `/internal/profile/api/device-log/last` | Thiết bị đăng nhập gần nhất | Session cookie |
| GET | `/internal/profile/api/user-limit` | Hạn mức user | Session cookie |


### `cxm-user-profile` (base path `/v1/cxm/collection/api/cxm-user-profile`, CXM Token)


| Nhóm | Endpoint chính |
|---|---|
| NFC eKYC | `get-nfc-info`, `get-nfc-tickets`, `get-nfc-ticket`, `process-nfc-ticket`, `get-list-source`, `get-list-message`, `export` |
| Face Authen | `get-ticket`, `get-tickets`, `process-ticket-post-check`, `get-list-source`, `get-list-message`, `export` |
| Risk | `risk-info/get-net-profit-info` |
| Pay by Wallet | `pay-by-wallet/get-cards`, `get-life-cycle-info` |
| Lì xì | `lixi-checking/info-bundle`, `history-buy`, `history-open` |
| MMF | `financial-mmf/ping`, `bulk-toggle-account/template:read`, `bulk-toggle-account:create` |
| User Profile | `user-profile/querybyzalophone` |


## Authentication & Authorization


| Service | Auth cơ chế |
|---|---|
| `owl-user-profile` (`/profile/api`, `/internal/profile/api`) | **Session cookie** `user_token`, validate qua `owl-platform.queryJwtUserSession` |
| `owl-user-profile` (`/profile/api/internal/*`) | **HMAC-SHA256 S2S**: `hashKey\|timestamp\|jsonBody`, theo `client_id` |
| `cxm-user-profile` | **CXM Auth** (`cxm-auth`) — token từ cookie/header `user_token`, validate qua `CXMVerifier` tại `support.zalopay.vn` |
| Authorization `owl-user-profile` | RBAC theo permission `read`/`update` trên từng resource (không có `export` — service này không có tính năng export) |
| Authorization `cxm-user-profile` | RBAC theo permission `read`/`update`/`export` trên từng nhóm endpoint (`/nfc`, `/user-face-authen`, `/risk-info`...) |


**Rate limiting**: không có ở application layer, riêng export ticket (NFC/face-authen) dùng **distributed lock Redis** — mỗi user chỉ 1 export job chạy cùng lúc (TTL 15 phút), tránh spam export.


## Database & Cache


| Layer | Nơi lưu | Nội dung |
|---|---|---|
| `user-profile` | MySQL `user-life-cycle` | Toàn bộ profile, mapping, KYC, lock status, lịch sử thay đổi |
| `user-profile` | Redis `user-profile` | Cache read-through (TTL 30 ngày) |
| `user-profile` | Kafka cluster "10" | Publish event khi user xác thực PIN thành công (không phải nơi lưu trữ, ghi vào đây để đủ danh sách hạ tầng phụ thuộc) |
| `owl-user-profile` | MySQL `user-profile` | Snapshot thông tin user theo thời điểm |
| `owl-user-profile` | MySQL `cstool` | Fraud user comment |
| `cxm-user-profile` | Elasticsearch `cxm-user-profile` | Dữ liệu Pay by Wallet onboarding & lifecycle |
| `cxm-user-profile` | Redis `zalopay` | Distributed lock export NFC/face-authen |


# Test

## Quy trình test/check qua CXM Tool

**Màn hình:** TÀI KHOẢN › Thông tin & Yêu cầu, Hậu kiểm › Hậu Kiểm KYC / Hậu kiểm Face Authen · QC: <https://qc-support.zalopay.vn/ce/master/v4/apps/ce_user_information>
**Cần chuẩn bị:** tài khoản CS đủ quyền; user test tạo bằng CE Agent › Data Test cho mọi thao tác ghi

### A. Tra cứu tài khoản

1. Chọn "Loại thông tin" (mặc định Số điện thoại; còn ZALOPAY_ID, ZALO_ID, Số giấy tờ, Số điện thoại Zalo), nhập giá trị, bấm "Tìm kiếm".
2. 4 loại đầu ra 1 card "Thông tin khách hàng" (UserID phải khớp giá trị tra); "Số giấy tờ" ra bảng 7 cột, có thể nhiều dòng.
3. Tra 1 giá trị không tồn tại, kiểm tra có thông báo không tìm thấy.

**Kết quả đúng:** ZALOPAY_ID/Mã định danh sai định dạng báo lỗi ngay, không gọi tìm kiếm; SĐT dạng "0..." hay "84..." ra cùng kết quả.

### B. Xem chi tiết hồ sơ, mục mở rộng, Tap2pay & nhật ký thiết bị

1. Đọc field profile/KYC/số dư trên card; kiểm tra Số dư Ví = Số dư khả dụng + Số dư bị phong toả (Số dư tạm không cộng vào).
2. Nếu KYC Level có tag "Chi tiết", bấm vào, kiểm tra modal "Thông tin định danh" hiện bảng tiêu chí, đóng được.
3. Mở lần lượt 9 mục dưới card: Yêu cầu từ người dùng, Thông tin liên kết, Thông tin dịch vụ tài chính, Hạn mức giao dịch, Thông tin giao dịch tính phí tháng, Lịch sử tài khoản v2, Hoạt động, Promotion Abuse - Trạng thái Risk, Thông tin thẻ Tap2pay.
4. Trong "Thông tin thẻ Tap2pay" bấm "Card Reference ID", mở modal "Lịch sử thẻ", bấm "Tìm kiếm", đóng lại; trong "Hoạt động" bấm 1 "Device ID", kiểm tra mở đúng tab mới hiển thị nhật ký thiết bị đó.

**Kết quả đúng:** 9 mục đều mở được, không lỗi ("Không có dữ liệu" là bình thường); user chưa định danh không có tag "Chi tiết"; nhật ký thiết bị có thể gồm cả user khác dùng chung thiết bị.

### C. Tạo yêu cầu Khóa/Mở khóa tài khoản

1. Bấm "Tạo yêu cầu" trên card, chọn "Khóa tài khoản", chọn 1 Mô tả trong 15 lý do có sẵn, điền Chi tiết, xác nhận.
2. Kiểm tra Trạng thái đổi ngay "Tài khoản bị khóa (lý do; chi tiết)" — không cần duyệt.
3. Lặp lại với "Mở khóa tài khoản" (Mô tả tự do) để trả về "Đang hoạt động".

**Kết quả đúng:** bỏ trống Mô tả báo lỗi bắt buộc; mỗi lần đổi trạng thái ghi thêm sự kiện Lock/UnlockUser vào "Lịch sử tài khoản v2".

### D. Đánh dấu / bỏ đánh dấu "Nghi ngờ gian lận"

1. Bấm icon (không chữ) góc phải tiêu đề card để mở modal "Ghi chú khách hàng".
2. Tick "Nghi ngờ gian lận", điền nội dung, bấm "Lưu".
3. Mở lại modal, kiểm tra checkbox vẫn tick và dòng lịch sử mới nhất đúng nội dung.
4. Bỏ tick, Lưu lại để trả về ban đầu.

**Kết quả đúng:** modal không tự đóng sau khi Lưu; mỗi lần Lưu thêm 1 dòng mới, không ghi đè dòng cũ.

### E. Khóa/mở MMF & huỷ liên kết ngân hàng

1. MMF: mở mục "Thông tin dịch vụ tài chính" (mục B), ở dòng MMF bấm nút khoá/mở tuỳ trạng thái đang hiện, điền Lý do, xác nhận; lặp lại chiều ngược để trả về ban đầu.
2. Huỷ liên kết: mở mục "Thông tin liên kết" (mục B), bấm "Huỷ liên kết" ở dòng cần gỡ, xác nhận nếu có hộp thoại.

**Kết quả đúng:** bỏ trống Lý do MMF báo lỗi bắt buộc, MMF giữ nguyên trạng thái; chỉ huỷ liên kết sandbox của user test, không huỷ liên kết user thật.

### F. Xem, lọc và export danh sách "Yêu cầu"

1. Vào TÀI KHOẢN › Yêu cầu, lọc theo Yêu cầu (loại), Thông tin (Id/UserId/SĐT/tên), Trạng thái (mặc định ALL; còn WAITING/DONE/CLOSED), Thời gian.
2. Kiểm tra kết quả khớp đúng điều kiện đã chọn.
3. Bấm "Xuất pdf" hoặc "Xuất excel".

**Kết quả đúng:** file xuất khớp đúng tập dữ liệu đang lọc; lọc không ra kết quả thì bảng trống, không lỗi.

### G. Tạo & xử lý yêu cầu Reset / Đóng tài khoản

1. Ở trang Yêu cầu (mục F), bấm "Tạo yêu cầu mới", nhập "Mã định danh ZaloPay" (15 chữ số) rồi rời ô — các field thông tin user phải tự điền đúng.
2. Chọn 1 trong 6 loại yêu cầu (Khóa/Mở khóa, Reset Mật khẩu thanh toán/Profile Level/KYC, Đóng tài khoản), điền Mô tả, bấm "Tạo yêu cầu".
3. Bấm "Xử lý" trên dòng WAITING, bấm nút xử lý đúng tên loại yêu cầu ở cuối trang, điền Mô tả xử lý, xác nhận.
4. Kiểm tra trạng thái chuyển "DONE".

**Kết quả đúng:** Mã định danh sai báo "Mã định danh gồm 15 chữ số"; không tồn tại báo "Không tìm thấy thông tin user"; Reset Mật khẩu thanh toán ghi sự kiện ResetPin; Reset KYC đưa KYC Level về chưa định danh.

### H. Xử lý hàng loạt qua Excel (khoá/mở tài khoản, MMF)

1. Tải "Template Mở/Khóa hàng loạt", điền danh sách userID, bấm "Mở/Khóa hàng loạt" rồi chọn file đó, kiểm tra bảng xem trước, bấm "Xử lý".
2. Với MMF: bấm "Tạo Khóa/Mở tài khoản SDSL hàng loạt", tải Template, điền rồi chọn lại file, bấm "Tiếp tục".

**Kết quả đúng:** khoá/mở tài khoản — mỗi dòng trả SUCCESS/FAIL riêng, 1 dòng lỗi không hỏng cả file. SDSL MMF — chỉ báo đã nhận yêu cầu, kết quả trả qua email.

### I. Hậu kiểm KYC

⚠️ Đa phần hồ sơ ở đây là khách hàng thật đang chờ duyệt — xác nhận người vận hành trước khi xử lý.

1. Vào Hậu kiểm › Hậu Kiểm KYC, lọc đúng hồ sơ cần xử lý, bấm "Hậu kiểm" ở dòng đó.
2. Chọn "Đạt" hoặc "Không đạt"; nếu "Không đạt" phải chọn "Đối tượng" trước mới chọn được "Lý do".
3. Điền Mô tả, bấm "Đồng ý".

**Kết quả đúng:** hiện thông báo thành công; dòng vừa xử lý đổi sang hiện kết quả thay nút "Hậu kiểm"; đổi "Đối tượng" sau khi đã chọn Lý do sẽ xoá Lý do đã chọn.

### J. Hậu kiểm Face Authen

⚠️ Cùng lưu ý như mục I.

1. Vào Hậu kiểm › Hậu kiểm Face Authen, lọc theo UserID (mặc định hiện "Chưa hậu kiểm"), bấm "Xử lý" ở dòng cần duyệt.
2. Trong modal, bấm "Accept" hoặc chọn Đối tượng + điền Mô tả rồi bấm "Reject".

**Kết quả đúng:** hiện thông báo thành công, modal tự đóng, trạng thái hậu kiểm đổi đúng.

### K. Tra cứu Yêu cầu KYC (Yêu cầu định danh)

1. Vào Yêu cầu từ người dùng › Yêu cầu định danh › Yêu cầu KYC (trang "Quản lý yêu cầu định danh").
2. Chọn Trạng thái (mặc định PROCESSING, chọn ALL để xem tất cả), Ngày tạo (tối đa 60 ngày), có thể chọn thêm Kyc Source, rồi bấm "Tìm kiếm".
3. Chọn Thông tin = UserID, Số điện thoại hoặc Số giấy tờ, nhập giá trị của 1 hồ sơ đang có trong danh sách, bấm "Tìm kiếm".
4. Bấm "Xem" ở 1 dòng để mở chi tiết hồ sơ.
5. Bấm "Xuất EXCEL" và "Xuất EXCEL (cập nhật)".

**Kết quả đúng:** kết quả ở cả 2 bảng ("Yêu cầu định danh", "Cập nhật định danh") khớp bộ lọc; chọn Ngày tạo quá 60 ngày báo "Thời gian tìm kiếm không thể vượt quá 60 ngày"; lọc không có hồ sơ hiện "Không tìm thấy dữ liệu phù hợp"; modal "Chi tiết yêu cầu định danh - <Mã yêu cầu>" có đúng thông tin KYC/NFC của dòng đã chọn. Không bấm duyệt/từ chối hồ sơ khi chỉ kiểm tra tra cứu.

### Lưu ý khi test

- TTL cache Redis 30 ngày ở core có thể gây lệch dữ liệu tạm thời giữa 3 tầng service, không phải luôn là lỗi.
- Thao tác ghi (C, D, E, G, H) dùng user tạo bằng Data Test, không dùng user/hồ sơ thật.
- Chưa xác nhận (kiểm tra khi gặp): ZALOPAY_ID/ZALO_ID không tồn tại có thể chỉ trống màn hình; huỷ liên kết ngân hàng xác nhận/ghi sự kiện gì; khoá tổng có kéo khoá MMF; kết quả đúng Reset Profile Level/Đóng tài khoản.
- Trang Yêu cầu KYC chỉ ghi nhận giá trị bộ lọc khi rời ô — gõ xong bấm ra ngoài rồi mới bấm "Tìm kiếm". Đã thấy (chờ dev xác nhận): tìm theo Số điện thoại gửi đi giá trị cũ, Số giấy tờ bị đổi sang dạng số điện thoại; Xuất EXCEL không tải file về trình duyệt (API chỉ trả SUCCESS).
- Upload Excel hàng loạt có thể hiện toast "Upload file thất bại" dù xử lý thật thành công — tin kết quả ở bảng, không tin toast.
- NFC eKYC ticket riêng, Pay by Wallet, Lì xì, Snapshot lịch sử tài khoản cũng tồn tại nhưng chưa khảo sát kỹ trên live.
- Phân quyền theo nhóm endpoint không nằm trong phạm vi hướng dẫn này.


# Regression test

## Checklist regression — Truy vấn thông tin user

Chạy lại khi có thay đổi ở bất kỳ tầng nào trong 3 tầng service (`user-profile` → `owl-user-profile` → `cxm-user-profile`), vì rất nhiều feature CS Tool khác (Freeze Balance, Thu hồi tiền, TPE...) đọc số dư/thông tin user qua chuỗi này. 31 testcase (TC-01 → TC-31) đã tự động hoá — TC-01 → TC-20 và TC-31 qua `browser_userquery.py`, TC-21 → TC-30 (trang Yêu cầu KYC) qua `browser_ekyc_request.py`, chạy được trực tiếp ở tab Regression test — danh sách dưới đây map từng nhóm nghiệp vụ với đúng TC tương ứng, kèm phần còn lại vẫn phải test tay.

- **Tính nhất quán 3 tầng**: đổi dữ liệu ở core `user-profile` phải phản ánh đúng lên `owl-user-profile`/`cxm-user-profile` — chú ý **TTL cache Redis 30 ngày** ở tầng core có thể gây lệch dữ liệu tạm thời, verify rõ đây là hành vi chấp nhận được hay lỗi thật. Mọi TC-01→20 đều đọc qua chuỗi này nên là nơi phát hiện lệch dữ liệu đầu tiên.
- **Tra cứu profile cơ bản theo 5 loại thông tin** (TC-01 ZALOPAY_ID, TC-02 Số giấy tờ, TC-04 Số điện thoại, TC-05 Số điện thoại Zalo, TC-06 ZALO_ID): vẫn trả đúng, không lẫn dữ liệu giữa các user; UserID trong kết quả phải khớp đúng giá trị đã tra. **User không tồn tại** (TC-03): tool phải báo đúng "không tìm thấy", không crash.
- **Modal "Thông tin định danh" (KYC detail)** mở từ tag "Chi tiết" ở field KYC Level trong card kết quả (verify trong TC-01): hiển thị đúng bảng tiêu chí KYC0/KYC1/KYC Condition, đóng modal lại bình thường.
- **9 section mở rộng dưới card kết quả** (Yêu cầu từ người dùng/Thông tin liên kết/Thông tin dịch vụ tài chính/Hạn mức giao dịch/Thông tin giao dịch tính phí tháng/Lịch sử tài khoản v2/Hoạt động/Promotion Abuse - Trạng thái Risk/Thông tin thẻ Tap2pay): cả 9 vẫn mở được, không lỗi/crash, "Không có dữ liệu" là trạng thái hợp lệ (verify trong TC-01). Riêng **Tap2pay** có thêm TC-20 verify sâu hơn: bấm giá trị cột "Card Reference ID" mở đúng modal "Lịch sử thẻ", bấm "Tìm kiếm" không phát sinh lỗi kể cả khi account chưa gắn thẻ thật (Card Reference ID = "-").
- **Số dư Ví khớp Sao kê tài khoản** (TC-31, chỉ đọc): bấm số dư Ví mở tab Sao kê của đúng user; số dư của giao dịch cuối cùng (trang cuối) và `closing_balance` đều bằng Số dư Ví trên Thông tin tài khoản.
- **Khóa/Mở khóa tài khoản** (TC-07) và **Khóa/mở khóa dịch vụ tài chính MMF** (TC-09): đổi đúng trạng thái, TỰ khôi phục lại trạng thái ban đầu trong cùng 1 lần chạy (gọi hành động 2 lần liên tiếp) — nếu lần khôi phục fail, TC báo lỗi rõ ràng yêu cầu vào CS Tool đổi tay trước khi chạy TC khác.
- **Đánh dấu/bỏ đánh dấu "Nghi ngờ gian lận"** (TC-08): cảnh báo fraud vẫn đồng bộ đúng với Risk Platform (titan-grpc/titan-rpi), tự khôi phục lại trạng thái ban đầu cùng pattern với TC-07/09.
- **Device activity log** (TC-10, đọc thuần): bấm Device ID trong "Hoạt động" vẫn mở đúng tab mới hiển thị danh sách hoạt động của đúng device đó.
- **Danh sách "Yêu cầu"** (TC-11): lọc theo Yêu cầu/UserId/Trạng thái vẫn trả đúng kết quả; export Excel vẫn bị chặn đúng bởi distributed lock (TTL 15 phút) khi export chồng lấn.
- **Bulk hàng loạt qua upload Excel**: khóa/mở tài khoản (TC-12) và khóa/mở MMF (TC-13, xử lý bất đồng bộ, kết quả trả qua email) — dòng lỗi trong file không được chặn cả file, kết quả cuối vẫn phải đúng qua email.
- **Hậu kiểm KYC** (TC-14 "Đạt" ở "Yêu cầu định danh", TC-15 "Không đạt" ở "Cập nhật định danh") và **Hậu kiểm Face Authen** (TC-16 "Accept"): GHI THẬT trên hồ sơ khách hàng thật đang chờ hậu kiểm (không phải account test) — verify trạng thái cập nhật đúng bằng cách lọc lại theo đúng verdict + tra theo UserID/Số giấy tờ vừa xử lý. Danh sách "Chưa hậu kiểm" có thể trống thật (không phải bug) — TC phải báo rõ "không có dòng nào để xử lý" thay vì timeout mơ hồ.
- **Reset Mật khẩu thanh toán / Reset Profile Level / Reset KYC** qua menu "Yêu cầu" (TC-17/18/19): mỗi lần Run tự tạo UserID + số điện thoại HOÀN TOÀN MỚI qua gRPC (`register_by_phone`, không tái sử dụng/chia sẻ giữa 3 TC hay với form thủ công) → tạo yêu cầu → query lại xác nhận đúng dòng → bấm "Xử lý" → verify status chuyển "DONE".
- **Yêu cầu KYC — Yêu cầu từ người dùng › Yêu cầu định danh** (TC-21 → TC-30, chỉ đọc, khoảng Ngày tạo mặc định 08/06–06/08/2026 sửa được trong Dữ liệu test): TC-21 vào trang qua menu + bộ lọc mặc định, TC-22 danh sách lựa chọn bộ lọc, TC-23 tìm ALL trong khoảng ngày, TC-24 lọc Trạng thái, TC-25 lọc Kyc Source, TC-26 tìm theo UserID/SĐT/Số giấy tờ (đang FAIL — SĐT gửi giá trị cũ, Số giấy tờ bị đổi dạng SĐT), TC-27 chặn khoảng > 60 ngày, TC-28 bộ lọc không có hồ sơ, TC-29 xem chi tiết, TC-30 Xuất EXCEL (API trả SUCCESS nhưng không tải file — chờ PO xác nhận nơi nhận file). Duyệt/từ chối hồ sơ chưa tự động hoá.
- **Phân quyền theo nhóm endpoint** (`read`/`update`/`export` riêng cho từng resource): user thiếu quyền vẫn bị chặn đúng chỗ, không lộ thao tác ngoài quyền khi có endpoint mới thêm vào — **chưa tự động hoá**, vẫn cần test tay.
- **Còn lại chưa có TC tự động** (test tay khi có thay đổi liên quan): Snapshot lịch sử tài khoản theo thời điểm quá khứ, danh sách/export NFC eKYC Ticket riêng biệt với Hậu kiểm KYC ở trên, Pay by Wallet & Lì xì — các màn này chưa có hướng dẫn test tay riêng trong phần "Quy trình test/check qua CXM Tool" (chưa đối chiếu với CS Tool QC thật), xem mục "Lưu ý khi test" ở đó.

# Nguồn tài liệu

- 📄 [[Service] user-profile](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333521122)
- 📄 [[Service] owl-user-profile](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524764)
- 📄 [[owl-user-profile] API HTTP](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524769)
- 📄 [[Service] cxm-user-profile](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524412)
- 📄 [[cxm-user-profile] API HTTP](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524416)
