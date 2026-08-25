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

QC: **<https://qc-support.zalopay.vn/ce/master/v4/apps/ce_user_information>**

Hướng dẫn test thủ công từng chức năng của "Thông tin tài khoản" trên CXM Tool, viết cho người mới chưa từng dùng tool này — làm theo đúng thứ tự bước 1, 2, 3... trong mỗi mục. Không cần biết trước testcase tự động nào đang chạy ở tab Regression test; đây là cách 1 người tự tay bấm và kiểm tra.

### A. Tra cứu thông tin tài khoản

1. Vào module **Thông tin tài khoản**.
2. Chọn "Loại thông tin" (ZALOPAY_ID, Số điện thoại, Số điện thoại Zalo, ZALO_ID, hoặc Số giấy tờ), điền giá trị cần tra, bấm "Tìm kiếm".
3. Nếu chọn 4 loại đầu, kết quả hiện dạng 1 **card** "Thông tin khách hàng" (profile, KYC level, số dư, ngân hàng liên kết...). Nếu chọn "Số giấy tờ", kết quả hiện dạng 1 **bảng** liệt kê mọi user khớp số giấy tờ đó (có thể nhiều hơn 1 người).
4. Kiểm tra field UserID trong kết quả có khớp đúng với giá trị vừa tra không.

### B. Tra cứu 1 user không tồn tại

1. Nhập 1 UserID/SĐT/ZaloID không có thật.
2. Bấm "Tìm kiếm".
3. Kiểm tra tool báo rõ "không tìm thấy kết quả" — không được bị crash hay treo màn hình.

### C. Xem chi tiết định danh (KYC)

1. Trong card kết quả tra cứu (mục A), tìm field "KYC Level".
2. Nếu có tag "Chi tiết" cạnh field này, bấm vào.
3. Kiểm tra modal "Thông tin định danh" mở ra, hiển thị đúng bảng tiêu chí KYC0/KYC1 (số điện thoại, PIN, liên kết bank, định danh CCCD...).
4. Đóng modal lại, kiểm tra modal đóng bình thường.

### D. Xem các thông tin mở rộng dưới kết quả tra cứu

1. Bên dưới card kết quả (mục A) có 9 mục dạng "xổ xuống": Yêu cầu từ người dùng, Thông tin liên kết, Thông tin dịch vụ tài chính, Hạn mức giao dịch, Thông tin giao dịch tính phí tháng, Lịch sử tài khoản v2, Hoạt động, Promotion Abuse - Trạng thái Risk, Thông tin thẻ Tap2pay.
2. Bấm mở lần lượt từng mục một.
3. Kiểm tra mỗi mục mở ra không bị lỗi. "Không có dữ liệu" là kết quả bình thường, không phải lỗi.

### E. Xem lịch sử thẻ Tap2pay

1. Mở mục "Thông tin thẻ Tap2pay" (xem mục D).
2. Bấm vào giá trị ở cột "Card Reference ID".
3. Kiểm tra modal "Lịch sử thẻ" mở ra.
4. Bấm nút "Tìm kiếm" trong modal.
5. Kiểm tra không có lỗi hiện ra — "Không có dữ liệu" là kết quả hợp lệ nếu thẻ chưa có lịch sử.
6. Đóng modal lại.

### F. Xem Device activity log

1. Mở mục "Hoạt động" (xem mục D).
2. Trong bảng, bấm vào 1 giá trị ở cột "Device ID".
3. Kiểm tra 1 tab mới mở ra, hiển thị danh sách hoạt động của thiết bị đó.
4. Lưu ý: danh sách này có thể hiện cả những user khác từng dùng chung thiết bị đó, không chỉ riêng user đang tra.

### G. Tạo yêu cầu Khóa/Mở khóa tài khoản

1. Trên card kết quả tra cứu (mục A), bấm nút "Tạo yêu cầu".
2. Chọn "Khóa tài khoản", chọn 1 lý do, điền Mô tả, xác nhận tạo.
3. Kiểm tra field "Trạng thái" của user đổi ngay sang "bị khóa" — không cần đợi ai duyệt.
4. Lặp lại bước 1-2 với "Mở khóa tài khoản" để trả tài khoản về "Đang hoạt động".

### H. Đánh dấu / bỏ đánh dấu "Nghi ngờ gian lận"

1. Trên card kết quả tra cứu (mục A), bấm nút icon (không có chữ) ở góc phải.
2. Modal "Ghi chú khách hàng" mở ra — tick chọn "Nghi ngờ gian lận", điền Mô tả, bấm "Lưu".
3. Kiểm tra dòng lịch sử ghi chú mới nhất hiện đúng nội dung vừa điền.
4. Bỏ tick lại, điền Mô tả, Lưu lại để trả tài khoản về trạng thái ban đầu.

### I. Khóa/Mở khóa dịch vụ tài chính MMF

1. Mở mục "Thông tin dịch vụ tài chính" (xem mục D).
2. Ở dòng MMF, bấm nút "Khóa tài khoản" hoặc "Mở khóa tài khoản" (tuỳ trạng thái hiện tại đang hiện nút nào).
3. Điền Lý do, xác nhận.
4. Kiểm tra trạng thái MMF đổi đúng.
5. Bấm lại (đổi chiều ngược lại) để trả MMF về trạng thái ban đầu.

### J. Xem và lọc danh sách "Yêu cầu"

1. Vào **TÀI KHOẢN > Yêu cầu**.
2. Lọc theo "Yêu cầu" (loại), "Thông tin" (UserId/SĐT/tên), "Trạng thái" (WAITING/DONE/CLOSED/ALL).
3. Kiểm tra mọi dòng kết quả có khớp đúng cả 3 điều kiện đã chọn không.
4. Thử bấm "Xuất pdf"/"Xuất excel", kiểm tra file mở/tải về đúng, không lỗi.

### K. Khóa/mở tài khoản hàng loạt qua Excel

1. Ở trang "Yêu cầu" (mục J), bấm nút "Mở/Khóa hàng loạt".
2. Chọn 1 file Excel danh sách userID cần xử lý.
3. Kiểm tra hiện bảng xem trước danh sách.
4. Bấm "Xử lý".
5. Kiểm tra mỗi dòng trả về kết quả SUCCESS hoặc FAIL rõ ràng — 1 dòng lỗi không được làm hỏng cả file.

### L. Khóa/mở MMF hàng loạt qua Excel

1. Ở trang "Yêu cầu" (mục J), bấm nút "Tạo Khóa/Mở tài khoản SDSL hàng loạt".
2. Tải file mẫu (Template), điền danh sách, tải file lên.
3. Bấm "Tiếp tục".
4. Kiểm tra hiện thông báo đã nhận yêu cầu thành công.
5. Lưu ý: đây là xử lý ngầm — kết quả từng dòng chỉ biết được qua email sau đó, không hiện ngay trên màn hình.

### M. Hậu kiểm KYC

⚠️ Đây là hồ sơ của KHÁCH HÀNG THẬT đang chờ duyệt, không phải account test — cần xác nhận với người vận hành trước khi làm.

1. Vào **Hậu kiểm > Hậu Kiểm KYC**.
2. Chọn 1 dòng trong danh sách, bấm "Hậu kiểm".
3. Xem thông tin cá nhân trong modal, chọn "Đạt" hoặc "Không đạt".
4. Nếu chọn "Không đạt", phải chọn "Đối tượng" trước rồi mới chọn được "Lý do" (chọn Lý do trước khi có Đối tượng sẽ không ra lựa chọn nào).
5. Điền Mô tả, bấm "Đồng ý".
6. Kiểm tra thông báo xác nhận thành công hiện ra.

### N. Hậu kiểm Face Authen

⚠️ Cùng lưu ý như mục M — đây cũng là hồ sơ khách hàng thật.

1. Vào **Hậu kiểm > Hậu kiểm Face Authen**.
2. Chọn 1 dòng, bấm "Xử lý".
3. Trong modal, bấm "Accept" (đồng ý) hoặc "Cancel" (huỷ).
4. Kiểm tra thông báo xác nhận thành công hiện ra, modal tự đóng.

### O. Tạo & xử lý yêu cầu Reset Mật khẩu thanh toán / Reset Profile Level / Reset KYC

1. Vào **TÀI KHOẢN > Yêu cầu**, bấm "+ Tạo yêu cầu mới".
2. Chọn loại yêu cầu, điền UserID (đủ 15 chữ số) và Mô tả.
3. Bấm "Tạo yêu cầu".
4. Kiểm tra yêu cầu xuất hiện trong danh sách ở trạng thái chờ xử lý.
5. Bấm "Xử lý" trên dòng vừa tạo, điền Mô tả xử lý, xác nhận.
6. Kiểm tra trạng thái chuyển thành "DONE".

### P. Snapshot lịch sử tài khoản

1. Chọn 1 user.
2. Xem lại thông tin (profile, KYC, khóa/mở, PIN, số dư) tại 1 thời điểm quá khứ cụ thể.
3. Kiểm tra dữ liệu snapshot có khớp đúng với trạng thái thực tế của user tại thời điểm đó không.

### Q. Tra cứu Risk / Fraud / Blacklist

1. Tra cứu thông tin risk/net profit của 1 user.
2. Kiểm tra hiển thị đúng thông tin risk, loại vi phạm (nếu có), ngày vào blacklist (nếu có).
3. Nếu user đã bị đánh dấu gian lận (xem mục H), kiểm tra cảnh báo fraud hiển thị đúng khi tra cứu lại.

### R. NFC eKYC Ticket

1. Xem danh sách ticket NFC eKYC, lọc theo nguồn/trạng thái.
2. Xem chi tiết 1 ticket.
3. Phê duyệt hoặc từ chối ticket, kiểm tra trạng thái cập nhật đúng.
4. Bấm "Export" để xuất danh sách ra Excel, kiểm tra nhận được file qua email đúng dữ liệu đã lọc.
5. Thử export 2 lần liên tiếp của cùng 1 user, kiểm tra lần thứ 2 bị chặn (chỉ 1 export/user tại 1 thời điểm).

### S. Pay by Wallet & Lì xì

1. Tra cứu danh sách thẻ Pay by Wallet của 1 user, xem lịch sử vòng đời thẻ.
2. Tra cứu thông tin lì xì: bundle, lịch sử mua, lịch sử mở.
3. Kiểm tra dữ liệu hiển thị có đúng với thực tế của user không.

### Lưu ý chung khi test

- Dữ liệu đi qua **3 tầng service** (`user-profile` → `owl-user-profile` → `cxm-user-profile`) phải nhất quán — chú ý **TTL cache Redis 30 ngày** ở tầng core có thể gây lệch dữ liệu tạm thời, kiểm tra rõ đây là hành vi chấp nhận được hay lỗi thật.
- Cảnh báo fraud/risk phải đồng bộ đúng với Risk Platform (titan-grpc/titan-rpi) — thử lại tốc độ cập nhật khi user vừa bị đánh dấu gian lận.
- Phân quyền theo nhóm endpoint (`read`/`update`/`export`): user thiếu quyền phải bị chặn đúng chỗ, không lộ thao tác ngoài quyền khi có endpoint mới thêm vào.
- Tab **🧬 Data Test** cho chọn 1 testcase (dropdown) để đổi UserID/giá trị tra cứu/lý do/đường dẫn file mà TC-01→13, TC-20 sẽ dùng khi bấm Run ở tab Regression, không cần sửa code. Giá trị mặc định (hardcode) luôn còn nguyên; mỗi field có dropdown "Đã dùng trước đây…" liệt kê các giá trị đã từng lưu + option "(mặc định)" để quay về bất cứ lúc nào. Không áp dụng cho TC-14/15/16 (hồ sơ khách hàng thật) hay TC-17/18/19 (tự tạo UserID mới mỗi lần Run).


# Regression test

## Checklist regression — Truy vấn thông tin user

Chạy lại khi có thay đổi ở bất kỳ tầng nào trong 3 tầng service (`user-profile` → `owl-user-profile` → `cxm-user-profile`), vì rất nhiều feature CS Tool khác (Freeze Balance, Thu hồi tiền, TPE...) đọc số dư/thông tin user qua chuỗi này. 20 testcase (TC-01 → TC-20) đã tự động hoá qua `browser_userquery.py`, chạy được trực tiếp ở tab Regression test — danh sách dưới đây map từng nhóm nghiệp vụ với đúng TC tương ứng, kèm phần còn lại vẫn phải test tay.

- **Tính nhất quán 3 tầng**: đổi dữ liệu ở core `user-profile` phải phản ánh đúng lên `owl-user-profile`/`cxm-user-profile` — chú ý **TTL cache Redis 30 ngày** ở tầng core có thể gây lệch dữ liệu tạm thời, verify rõ đây là hành vi chấp nhận được hay lỗi thật. Mọi TC-01→20 đều đọc qua chuỗi này nên là nơi phát hiện lệch dữ liệu đầu tiên.
- **Tra cứu profile cơ bản theo 5 loại thông tin** (TC-01 ZALOPAY_ID, TC-02 Số giấy tờ, TC-04 Số điện thoại, TC-05 Số điện thoại Zalo, TC-06 ZALO_ID): vẫn trả đúng, không lẫn dữ liệu giữa các user; UserID trong kết quả phải khớp đúng giá trị đã tra. **User không tồn tại** (TC-03): tool phải báo đúng "không tìm thấy", không crash.
- **Modal "Thông tin định danh" (KYC detail)** mở từ tag "Chi tiết" ở field KYC Level trong card kết quả (verify trong TC-01): hiển thị đúng bảng tiêu chí KYC0/KYC1/KYC Condition, đóng modal lại bình thường.
- **9 section mở rộng dưới card kết quả** (Yêu cầu từ người dùng/Thông tin liên kết/Thông tin dịch vụ tài chính/Hạn mức giao dịch/Thông tin giao dịch tính phí tháng/Lịch sử tài khoản v2/Hoạt động/Promotion Abuse - Trạng thái Risk/Thông tin thẻ Tap2pay): cả 9 vẫn mở được, không lỗi/crash, "Không có dữ liệu" là trạng thái hợp lệ (verify trong TC-01). Riêng **Tap2pay** có thêm TC-20 verify sâu hơn: bấm giá trị cột "Card Reference ID" mở đúng modal "Lịch sử thẻ", bấm "Tìm kiếm" không phát sinh lỗi kể cả khi account chưa gắn thẻ thật (Card Reference ID = "-").
- **Khóa/Mở khóa tài khoản** (TC-07) và **Khóa/mở khóa dịch vụ tài chính MMF** (TC-09): đổi đúng trạng thái, TỰ khôi phục lại trạng thái ban đầu trong cùng 1 lần chạy (gọi hành động 2 lần liên tiếp) — nếu lần khôi phục fail, TC báo lỗi rõ ràng yêu cầu vào CS Tool đổi tay trước khi chạy TC khác.
- **Đánh dấu/bỏ đánh dấu "Nghi ngờ gian lận"** (TC-08): cảnh báo fraud vẫn đồng bộ đúng với Risk Platform (titan-grpc/titan-rpi), tự khôi phục lại trạng thái ban đầu cùng pattern với TC-07/09.
- **Device activity log** (TC-10, đọc thuần): bấm Device ID trong "Hoạt động" vẫn mở đúng tab mới hiển thị danh sách hoạt động của đúng device đó.
- **Danh sách "Yêu cầu"** (TC-11): lọc theo Yêu cầu/UserId/Trạng thái vẫn trả đúng kết quả; export Excel vẫn bị chặn đúng bởi distributed lock (TTL 15 phút) khi export chồng lấn.
- **Bulk hàng loạt qua upload Excel**: khóa/mở tài khoản (TC-12) và khóa/mở MMF (TC-13, xử lý bất đồng bộ, kết quả trả qua email) — dòng lỗi trong file không được chặn cả file, kết quả cuối vẫn phải đúng qua email.
- **Hậu kiểm KYC** (TC-14 "Đạt" ở "Yêu cầu định danh", TC-15 "Không đạt" ở "Cập nhật định danh") và **Hậu kiểm Face Authen** (TC-16 "Accept"): GHI THẬT trên hồ sơ khách hàng thật đang chờ hậu kiểm (không phải account test) — verify trạng thái cập nhật đúng bằng cách lọc lại theo đúng verdict + tra theo UserID/Số giấy tờ vừa xử lý. Danh sách "Chưa hậu kiểm" có thể trống thật (không phải bug) — TC phải báo rõ "không có dòng nào để xử lý" thay vì timeout mơ hồ.
- **Reset Mật khẩu thanh toán / Reset Profile Level / Reset KYC** qua menu "Yêu cầu" (TC-17/18/19): mỗi lần Run tự tạo UserID + số điện thoại HOÀN TOÀN MỚI qua gRPC (`register_by_phone`, không tái sử dụng/chia sẻ giữa 3 TC hay với form thủ công) → tạo yêu cầu → query lại xác nhận đúng dòng → bấm "Xử lý" → verify status chuyển "DONE".
- **Phân quyền theo nhóm endpoint** (`read`/`update`/`export` riêng cho từng resource): user thiếu quyền vẫn bị chặn đúng chỗ, không lộ thao tác ngoài quyền khi có endpoint mới thêm vào — **chưa tự động hoá**, vẫn cần test tay.
- **Còn lại chưa có TC tự động** (test tay khi có thay đổi liên quan): Snapshot lịch sử tài khoản theo thời điểm quá khứ, danh sách/export NFC eKYC Ticket riêng biệt với Hậu kiểm KYC ở trên, Pay by Wallet & Lì xì — xem cách test tay chi tiết ở mục P/R/S trong phần "Quy trình test/check qua CXM Tool" phía trên.

# Nguồn tài liệu

- 📄 [[Service] user-profile](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333521122)
- 📄 [[Service] owl-user-profile](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524764)
- 📄 [[owl-user-profile] API HTTP](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524769)
- 📄 [[Service] cxm-user-profile](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524412)
- 📄 [[cxm-user-profile] API HTTP](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524416)
