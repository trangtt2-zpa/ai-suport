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


### `user-profile` (Core — User Domain)


- **Vai trò**: internal service cấp thấp nhất, cung cấp gRPC API truy vấn thông tin người dùng gốc (profile cơ bản, KYC, lock status, PIN, ngân hàng liên kết) và xác thực PIN.
- **Squad Owner**: user-management (khác domain CE) — **Tier level: 1** (hệ thống lõi, không phải CE tự quản).
- **Tech stack**: Java 17, Spring Boot 2.7.18, gRPC, Redisson.
- **Trách nhiệm chính**:
 - Truy vấn profile theo `userId`, số điện thoại, hoặc Zalo ID (đơn lẻ và batch)
 - Truy vấn lịch sử thay đổi profile theo userId/phone/zaloId/CMND-CCCD
 - Xác thực PIN — đếm số lần nhập sai (tối đa 5 lần), publish event khi xác thực thành công
 - Cache read-through trên Redis (TTL 30 ngày) giảm tải MySQL cho query hot
 - Enrich profile với thông tin ngân hàng liên kết (`bank-binding`) và tiền gửi kỳ hạn (`fd-account`)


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
| Authorization (cả 2) | RBAC theo permission `read`/`update`/`export` trên từng resource/feature |


**Rate limiting**: không có ở application layer, riêng export ticket (NFC/face-authen) dùng **distributed lock Redis** — mỗi user chỉ 1 export job chạy cùng lúc (TTL 15 phút), tránh spam export.


## Database & Cache


| Layer | Nơi lưu | Nội dung |
|---|---|---|
| `user-profile` | MySQL `user-life-cycle` | Toàn bộ profile, mapping, KYC, lock status, lịch sử thay đổi |
| `user-profile` | Redis `user-profile` | Cache read-through (TTL 30 ngày) |
| `owl-user-profile` | MySQL `user-profile` | Snapshot thông tin user theo thời điểm |
| `owl-user-profile` | MySQL `cstool` | Fraud user comment |
| `cxm-user-profile` | Elasticsearch `cxm-user-profile` | Dữ liệu Pay by Wallet onboarding & lifecycle |
| `cxm-user-profile` | Redis `zalopay` | Distributed lock export NFC/face-authen |


# Test


## Quy trình test/check qua CXM Tool

QC: **<https://qc-support.zalopay.vn/ce/master/v4/apps/ce_user_information>**
PRD: **<https://support.zalopay.vn/ce/master/v4/apps/ce_user_information>**

### A. Tra cứu profile cơ bản


1. Vào CXM Tool → module Thông tin tài khoản → nhập **userID / SĐT / ZaloID**.
2. Verify trả về đúng: profile cơ bản (phone, zaloId, display name), KYC level, lock status, PIN status, thông tin ngân hàng liên kết.
3. Test batch query (nếu UI hỗ trợ nhiều userID cùng lúc) — verify trả đúng list, không lẫn dữ liệu giữa các user.
4. Test case **user không tồn tại** → verify thông báo lỗi rõ ràng, không crash.


### B. Snapshot lịch sử tài khoản


1. Chọn user → xem **snapshot tại 1 thời điểm cụ thể** (quá khứ).
2. Verify dữ liệu snapshot khớp với trạng thái thực tế tại thời điểm đó (basic profile, KYC, lock, PIN status, balance).
3. Verify snapshot batch (nếu có xử lý theo lô qua RabbitMQ) — check thời gian xử lý và tính đầy đủ dữ liệu.


### C. Risk / Fraud / Blacklist


1. Tra cứu **risk/net profit** của 1 user → verify hiển thị đúng risk info, abuser type, blacklist date (nếu có).
2. Kiểm tra **cảnh báo fraud user** hiển thị đúng khi user đã được đánh dấu gian lận.
3. Test đánh dấu user gian lận (nếu CXM Tool hỗ trợ) → verify ghi nhận đúng, hiển thị lại khi tra cứu sau.


### D. NFC eKYC Ticket


1. Xem danh sách NFC ticket, filter theo nguồn/trạng thái.
2. Xem chi tiết 1 ticket → verify đầy đủ thông tin NFC.
3. **Phê duyệt/từ chối** ticket → verify trạng thái cập nhật đúng.
4. **Export** danh sách ra Excel → verify nhận file qua email đúng định dạng, đúng dữ liệu filter.
5. Test 2 export cùng lúc của cùng 1 user → verify bị chặn bởi distributed lock (TTL 15 phút), không cho spam export.


### E. Face Authentication Ticket


1. Xem danh sách/chi tiết ticket face authen.
2. Thực hiện **post-check phê duyệt/từ chối** → verify trạng thái đúng.
3. Export ra Excel — tương tự case D.


### F. Pay by Wallet & Lì xì


1. Tra cứu danh sách **thẻ Pay by Wallet** của user + lịch sử vòng đời thẻ.
2. Tra cứu **lì xì**: thông tin bundle, lịch sử mua, lịch sử mở — verify đúng dữ liệu thực tế của user.


### G. Bulk toggle tài khoản MMF (SDSL)


1. Tải **template Excel** mẫu.
2. Điền danh sách userID cần khóa/mở tài khoản MMF hàng loạt → upload.
3. Verify xử lý bất đồng bộ, kết quả trả về qua email (tương tự pattern bulk của Freeze Balance/Thu hồi tiền — dòng lỗi không chặn cả file).


### H. Lock/Unlock tài khoản tài chính & Reset KYC


1. Thực hiện **lock/unlock tài khoản tài chính** của 1 user → verify trạng thái cập nhật đúng, có ghi log.
2. Test **reset KYC** (endpoint S2S `remove-kyc`) → verify KYC level về đúng trạng thái ban đầu, user cần xác minh lại.


### Case cần lưu ý khi test


- Phân quyền: mỗi nhóm endpoint (`/nfc`, `/user-face-authen`, `/risk-info`...) có permission riêng (`read`/`update`/`export`) — test user thiếu quyền phải bị chặn đúng chỗ, không lộ thao tác `update`/`export` khi chỉ có `read`.
- Dữ liệu **3 tầng service** (`user-profile` → `owl-user-profile` → `cxm-user-profile`) phải nhất quán — nếu core `user-profile` đổi dữ liệu, `owl-user-profile`/`cxm-user-profile` phải phản ánh đúng (chú ý TTL cache Redis 30 ngày ở tầng core có thể gây lệch dữ liệu tạm thời).
- Cảnh báo fraud/risk phải đồng bộ đúng với Risk Platform (titan-grpc/titan-rpi) — test case user vừa bị đánh dấu gian lận, tra cứu ngay có cập nhật kịp không.
- Export bị giới hạn 1 job/user (TTL 15 phút) — verify đúng hành vi khi export chồng lấn.


# Nguồn tài liệu

- 📄 [[Service] user-profile](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333521122)
- 📄 [[Service] owl-user-profile](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524764)
- 📄 [[owl-user-profile] API HTTP](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524769)
- 📄 [[Service] cxm-user-profile](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524412)
- 📄 [[cxm-user-profile] API HTTP](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524416)