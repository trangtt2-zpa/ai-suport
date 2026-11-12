# Phong tỏa số dư (Freeze Balance)

# Knowledge

## Tổng quan

**Phong tỏa số dư (Freeze Balance)** là nghiệp vụ cho phép **CS/OP phong tỏa (khóa tạm) một phần hoặc toàn bộ số dư ví Zalopay** của user — user sẽ không thể sử dụng số dư đã bị phong tỏa trong thời gian phong tỏa.

**Context / mục đích**: hạn chế fundloss & xử lý khiếu nại cho user liên quan đến lừa đảo, tranh chấp.

Thuộc **System: CS Tool** — 1 trong các tính năng chính của **CXM (Customer Experience Management Tool)**.

**CE Feature chính:**

| Tính năng | Chi tiết |
|---|---|
| `Tạo ticket phong tỏa` | Theo UID, số tiền, thời gian, loại (dương/âm), lý do, chứng từ, tùy chọn gửi ZMS |
| `Tạo ticket phong tỏa hàng loạt` | Upload file Excel theo template, xử lý theo nhóm loại phong tỏa |
| `Mở phong tỏa` | Case by case |
| `Duyệt mở phong tỏa` | Duyệt lệnh mở phong tỏa (đơn lẻ hoặc hàng loạt) |
| `Table Listing` | Filter theo mã định danh/RequestID, trạng thái (Đã phong tỏa/Chờ phong tỏa/Từ chối/Đã mở), thời gian |
| `Export list ticket` | Export theo filter ra Excel |
| `Export kết quả phong tỏa hàng loạt` | Trả kết quả + ZASID + Thành công/Mã lỗi |
| `Export UserID có thể thu hồi tiền` | Danh sách UID đang bị phong tỏa và có số dư ví > 0 |

**Loại phong tỏa:**
- **Phong tỏa dương**: phong tỏa trong phạm vi số dư hiện có
- **Phong tỏa âm**: số dư < số tiền phong tỏa (chỉ cho phép khi số tiền phong tỏa vượt số dư)

## Kiến trúc & Service liên quan

```
CS Agent tạo ticket phong tỏa (CXM Tool)
 └─ Bearer token → POST /freeze-balance/ticket:create   (cxm-transaction HTTP)
        ↓ gọi trực tiếp bằng HTTP (session cookie / client-id-key)
 └─ owl-freeze-balance   (REST — không qua gRPC)
        ↓ gRPC BlockadeService/blockadeRecord
 └─ zas-blockade                           (thực thi phong tỏa/mở phong tỏa thật trên ví)
        ↓ ZMS qua RabbitMQ (owl-notification)
```

### `owl-freeze-balance` (Service chính)

- **Vai trò**: quản lý toàn bộ nghiệp vụ phong tỏa/mở phong tỏa số dư — tạo ticket (đơn lẻ/hàng loạt), duyệt mở phong tỏa, lưu lịch sử.
- **Trách nhiệm chính**: validate số tiền phong tỏa so với số dư hiện tại (phân loại dương/âm), gọi `zas-blockade` (gRPC) để thực thi phong tỏa/mở phong tỏa thật, gửi ZMS thông báo, xử lý file Excel bulk và trả kết quả qua email.

### `cxm-transaction` (Gateway CXM Tool)

- **Vai trò**: expose REST API cho CXM Tool, forward request xuống `owl-freeze-balance` qua HTTP (session cookie / client-id-key, **không phải gRPC**); đây cũng là service đứng sau nghiệp vụ **Thu hồi tiền** (liên hệ trực tiếp: OP thường phong tỏa cả ticket trước khi thu hồi — xem [[Thu hồi tiền]]).

### Service phụ trợ khác

| Service | Vai trò |
|---|---|
| `zas-blockade` | Thực thi phong tỏa/mở phong tỏa thật trên số dư ví |
| `user-asset` | Lấy số dư ví hiện tại để validate |
| `um-zas` | Tra cứu ZAS Account ID theo UserID |
| `owl-notification` | Gửi ZMS khi phong tỏa/mở phong tỏa |
| `owl-storage` | Lưu chứng từ đính kèm |
| `owl-platform` | Validate session, kiểm tra quyền (RBAC) cho action create/read |
| `user-profile` | Lấy thông tin user bổ sung |

## API Endpoints

### `cxm-transaction` — Freeze Balance (base path `/v1/cxm/collection/api/cxm-transaction/freeze-balance`, Bearer token)

| Method | Path | Chức năng |
|---|---|---|
| POST | `/ticket:create` | Tạo ticket phong tỏa (đơn lẻ) |
| POST | `/bulk-ticket:create` | Tạo ticket phong tỏa hàng loạt (upload Excel) |
| POST | `/bulk-unfreeze:create` | Tạo yêu cầu mở phong tỏa hàng loạt (upload Excel) |
| POST | `/unfreeze:update` | Mở phong tỏa theo ticket |
| POST | `/update-unfreeze:update` | Duyệt (approve/reject) yêu cầu mở phong tỏa |
| GET | `/tickets:read` | Lấy danh sách ticket phong tỏa |
| GET | `/bulks:read` | Lấy danh sách bulk ticket |
| GET | `/users-can-be-refunded:export` | Export UserID đang bị phong tỏa và có số dư ví > 0 |
| POST | `/upload-file:create` | Upload file đính kèm (chứng từ) |

*(Chưa xác nhận được endpoint export danh sách ticket theo filter chung và endpoint tải file template bulk trong tài liệu API hiện tại — cần verify lại với dev nếu 2 thao tác này vẫn tồn tại.)*

### `owl-freeze-balance` (REST/HTTP, gọi trực tiếp bởi `cxm-transaction` — session cookie hoặc client-id/key, **không qua gRPC**)

| Method | Path | Chức năng |
|---|---|---|
| POST | `/freeze-balance/create-freeze-balance-ticket` | Tạo ticket phong tỏa (đơn lẻ), validate số dư |
| POST | `/freeze-balance/create-freeze-bulk-ticket` | Xử lý batch từ Excel, trả kết quả từng dòng |
| POST | `/freeze-balance/unfreeze-balance` | Mở phong tỏa theo ticket |
| POST | `/freeze-balance/update-unfreeze-request` | Approve/reject yêu cầu mở phong tỏa, gọi `zas-blockade` |
| — | `/freeze-balance/internal/unfreeze-balance*` | [Internal, client-id/key] mở phong tỏa theo ticketId / lấy ticket chờ |

## Database (MySQL — `ce_freezebalance`, owned bởi `owl-freeze-balance`)

| Table | Mô tả |
|---|---|
| `ticket` | Ticket phong tỏa/mở phong tỏa — bản ghi chính (UserID, ZASID, số tiền, `blockade_type` dương/âm, lý do, trạng thái, cờ gửi ZMS; lịch sử unfreeze nằm ngay trong bảng này qua các cột `unfreeze_reason`/`handle_unfreeze_desc`/`update_person`, không có bảng lịch sử riêng) |
| `Department` / `Type` / `Reason` | Reference data phòng ban / loại ticket / lý do phong tỏa |
| `attachment` | Metadata file đính kèm (file thật lưu ở `owl-storage`) |
| `error_ticket_info` | Log lỗi khi xử lý bulk ticket (theo `request_id`) — không có bảng lưu lịch sử upload riêng |

**Lưu ý bảo mật**: không có encryption ở tầng application.

# Test

## Quy trình test/check qua CXM Tool

**Màn hình:** Phong toả & Thu hồi › Đóng băng số dư · QC: <https://qc-support.zalopay.vn/ce/master/v4/apps/freeze_balance_module/ticket-list>
**Cần chuẩn bị:** user test có ZasID, số dư ví từ 100.000đ (tạo ở CE Agent › Data Test: Quick full setup rồi nạp tiền); tài khoản CS đủ quyền tạo/mở/duyệt phong toả

### A. Tạo yêu cầu phong toả đơn lẻ

1. Bấm "Tạo yêu cầu".
2. Nhập UserID, Tab ra để hệ thống tự điền Số dư ví và ZasID.
3. Nhập Số tiền (vd "1000") và Số ngày (vd "30"); chọn Loại phong toả.
4. Chọn lần lượt Loại yêu cầu → Nguồn tiếp nhận → Lý do theo cascade.
5. Đính kèm chứng từ và nhập Mô tả nếu cần (cả hai không bắt buộc).
6. Giữ 2 checkbox "Gửi zms khi phong toả"/"Gửi zms khi mở phong toả" (mặc định tick), bấm "Tạo".

**Kết quả đúng:**

- Ticket mới ở trạng thái "Đã phong toả", cột Tác vụ có "Mở phong toả" và "Xem chi tiết".
- Số tiền vượt Số dư ví → dropdown Loại phong toả chỉ còn "Phong toả âm".
- UserID sai/trống → báo lỗi ngay dưới ô, không tạo được ticket.

### B. Tạo yêu cầu phong toả hàng loạt

1. Bấm "Tạo hàng loạt", tải template nếu chưa có file mẫu.
2. Điền danh sách UserID + thông tin phong toả đúng cột template (giữ nguyên sheet ENUM).
3. Chọn file, chọn Loại phong toả áp dụng chung cho cả batch.
4. Bấm "Tạo".

**Kết quả đúng:**

- Khối "Danh sách yêu cầu hàng loạt" hiện Bulk ID mới cùng Tổng số dòng/Thành công/Thất bại.
- Dòng lỗi (UserID không tồn tại, số tiền sai định dạng...) chỉ fail riêng dòng đó, không chặn cả file; File kết quả và email đính kèm có thêm cột kết quả/mã lỗi.

### C. Mở phong toả & Duyệt mở phong toả

1. Từ ticket "Đã phong toả", bấm "Mở phong toả" (từng ticket) hoặc "Mở phong toả hàng loạt" (upload file).
2. Nhập Lý do, bấm "Lưu" (hoặc "Tiếp tục" với hàng loạt).
3. Ticket chuyển "Chờ mở phong toả"; nút Tác vụ của dòng đó tự đổi thành "Xử lý" (không cần tải lại trang).
4. Bấm "Xử lý", nhập Mô tả xử lý, bấm "Đồng ý".

**Kết quả đúng:**

- Ticket chuyển "Đã mở phong toả"; Số dư bị phong toả giảm và Số dư khả dụng tăng đúng số tiền (xem ở Tra cứu thông tin user).
- Bỏ trống Lý do hoặc Mô tả xử lý → báo lỗi bắt buộc, trạng thái giữ nguyên.

### D. Tìm kiếm, xem chi tiết và export

1. Chọn Loại thông tin (Mã định danh/Request ID/Lý do/Mô tả chi tiết), nhập giá trị, bấm "Tìm kiếm".
2. Lọc thêm theo Trạng thái và khoảng Thời gian tạo, có thể kết hợp nhiều điều kiện.
3. Bấm "Xem chi tiết" một ticket để xem đầy đủ thông tin và bảng "Lịch sử - Quá trình xử lý".
4. Bấm "Export" để xuất danh sách đúng theo filter đang áp dụng.
5. Bấm "Export UserID có thể thu hồi", chọn Thời gian tạo ticket (bắt buộc, tối đa 90 ngày), bấm "Export".

**Kết quả đúng:**

- Kết quả tìm/lọc chỉ gồm dòng khớp điều kiện; cột Lý do hiển thị tên, không hiển thị mã.
- File export khớp đúng dữ liệu và điều kiện filter đang áp dụng trên UI.

### Lưu ý khi test

- Loại phong toả (dương/âm) luôn tự xác định theo số dư hiện có tại thời điểm tạo, không tự chọn tay được khi số tiền vượt số dư.
- Dòng lỗi trong file hàng loạt (phong toả lẫn mở phong toả) không được làm hỏng cả batch.
- ZMS gửi đúng thời điểm đã chọn (khi phong toả/khi mở), không trùng/thiếu; riêng nhóm "Yêu cầu của cơ quan có thẩm quyền" không gửi ZMS dù có tick — chưa xác nhận lại với PO.
- Trạng thái ticket phải đi đúng thứ tự: Chờ phong toả → Đã phong toả → (Chờ mở phong toả) → Đã mở phong toả/Từ chối.
- Tạo phong toả hàng loạt nên upload thẳng 1 file Excel đã điền sẵn — cách tải template rồi tự điền lại từng bị lỗi upload trên QC.
- Tab "Update Data" (CE Agent) cho đổi nhanh UserId/Số tiền/Số ngày/Loại yêu cầu dùng khi chạy lại test, không cần sửa code.

# Regression test

## Checklist regression — Phong tỏa số dư (Freeze Balance)

Chạy lại khi có thay đổi ở `owl-freeze-balance`, `cxm-transaction`, hoặc `zas-blockade` (kể cả thay đổi phục vụ **Thu hồi tiền**, vì 2 nghiệp vụ dùng chung `cxm-transaction` và liên hệ trực tiếp với nhau).

Các case **TC-FB-xxx** trên tab Automation Test được dựng từ các dòng "Đã duyệt" của bảng Testcase trong `docs/features/test_design/freeze_balance.md` (tiêu đề, dữ liệu, các bước, kết quả mong đợi đọc thẳng từ file đó, code chỉ có phần chạy). Mỗi lần chạy tự tạo user test mới trên QC (KYC, NFC, nạp 100.000đ) và tạo phong toả trên chính user đó. Case dính bug sản phẩm sẽ FAIL, cột Thực tế ghi mã BUG-FB-xx của file test design. Đợt 1 (29 case, tạo phong toả đơn lẻ) đã tự động hoá:

- **Tạo phong toả dương** (TC-FB-001, 002, 003, 004, 005): giá trị mặc định của form (1,000 / 30 ngày / số dư và ZasID tự điền), số tiền bằng đúng số dư, thời hạn = ngày tạo + số ngày, ticket thứ 2 phân loại theo số dư khả dụng còn lại. TC-FB-001 đang FAIL vì ticket "Đã phong toả" chỉ có "Mở phong toả" ở cột Tác vụ, không có "Xem chi tiết" như test design.
- **Tạo phong toả âm** (TC-FB-006, 007, 008): số tiền vượt số dư chỉ cho chọn "Phong toả âm"; sửa số tiền về nhỏ thì Loại phong toả cập nhật lại.
- **Số dư sau phong toả** (TC-FB-009): Số dư khả dụng giảm và Số dư bị phong toả tăng đúng số tiền, Số dư Ví không đổi (đọc ở Tra cứu thông tin user).
- **UserID sai/trống** (TC-FB-010, 012): bấm Tạo bị chặn, không gọi tạo ticket. TC-FB-010 FAIL do BUG-FB-05 (không hiện "UserID không chính xác"; form chỉ báo "Không lấy được thông tin số dư" dưới Số dư ví).
- **Số tiền không hợp lệ/biên** (TC-FB-013, 014, 015, 016, 017, 019): TC-FB-014 kiểm FE chặn ký tự "." ("1000.5" ra 10,005 là đúng thiết kế). TC-FB-016 và 019 FAIL: số tiền 0 (hoặc xoá trắng, ô tự về 0) không bị chặn, báo "Tạo ticket thất bại" nhưng vẫn lưu 1 ticket hỏng. TC-FB-015 kiểm FE chặn ký tự "-" (gõ hoặc dán "-1000" đều ra 1,000, đúng thiết kế).
- **Số ngày không hợp lệ** (TC-FB-020, 024): FAIL. TC-FB-020 do BUG-FB-04 — không có lỗi dưới Số ngày; " 500 " được nhận là 500 ngày và tạo ticket thật. TC-FB-024 là lỗi riêng (chưa có mã BUG trong test design): để trống Số ngày vẫn tạo ticket phong toả không có thời hạn.
- **Danh mục 3 cấp** (TC-FB-025, 026, 027): nội dung option đúng bảng mã, đổi Loại thì xoá Nguồn/Lý do, bỏ trống dropdown bị chặn. TC-FB-025 FAIL vì thứ tự Lý do của Merchant, FA, CS khác bảng mã.
- **Chứng từ và mô tả** (TC-FB-028, 029, 030, 031, 032, 033): không chứng từ/không mô tả, chặn định dạng sai, tối đa 5 file, mô tả tối đa 300 ký tự. TC-FB-029 FAIL vì QC không lưu chứng từ (upload trả `data: null`, ticket lưu `","`, trang chi tiết không có file). TC-FB-031 FAIL vì QC từ chối file trên ~1MB (HTTP 413, thông báo chung "Tải lên thất bại"), trong khi hint ghi "dưới 3MB".
- **Bấm Tạo liên tiếp** (TC-FB-036): chỉ tạo 1 ticket, nút bị khoá/loading khi đang chờ.

TC cũ viết tay chỉ còn hiển thị (nhóm "Regression cũ") tới khi mọi TC-FB thay thế có handler: TC-01, TC-02 đã ẩn (thay bằng TC-FB-001, 028, 006); TC-03 còn tới Đợt 3, TC-04 tới Đợt 2, TC-05 tới Đợt 4.

- **Mở phong tỏa & duyệt** (TC-03 cũ — đã tự động hoá; Đợt 3 TC-FB thay thế): mở phong toả và duyệt chuyển trạng thái đúng, số dư trả lại đúng.
- **Bulk phong tỏa/mở phong tỏa** (TC-04 cũ — đã tự động hoá; Đợt 2 TC-FB thay thế, kể từ 2026-09-11 upload thẳng 1 file Excel cố định thay vì tải template + tự điền qua `openpyxl`, xem mục B phía trên): 1 dòng lỗi (sai format, UID không tồn tại) vẫn không làm crash cả batch; file kết quả qua email vẫn đúng format (thành công/mã lỗi kèm tên service).
- **Duyệt mở phong tỏa**: trạng thái ticket vẫn chuyển đúng thứ tự Chờ phong tỏa → Đã phong tỏa → Chờ mở phong tỏa → Đã mở/Từ chối.
- **ZMS thông báo**: vẫn gửi đúng thời điểm đã chọn (khi phong tỏa/khi mở phong tỏa), không gửi trùng/thiếu sau khi refactor `owl-notification`.
- **Liên hệ với Thu hồi tiền**: khi ticket phong tỏa đang bị 1 ticket thu hồi tham chiếu (`recallUnfreezeBalance`) — verify sửa Freeze Balance không làm sai luồng "mở toàn bộ → thu hồi đúng số tiền → phong tỏa lại phần chênh lệch" phía Thu hồi tiền (xem [[money_recovery]]).
- **Filter/Export** (TC-05 cũ — đã tự động hoá; Đợt 4 TC-FB thay thế): filter theo mã định danh/RequestID/trạng thái/thời gian và export vẫn khớp đúng dữ liệu như trước, không bị lệch khi thêm cột/field mới vào bảng `freezeRequest`.

# Nguồn tài liệu

- 📄 [[Service] owl-freeze-balance](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524667)
- 📄 [[owl-freeze-balance] MySQL - ce_freezebalance](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524671)
- 📄 [Freeze Balance - Phong tỏa số dư (API reference, space PQE)](https://confluence.zalopay.vn/pages/viewpage.action?pageId=339673240)
- 📄 [[CXM] Freeze Balance - Phong toả số dư (PRD)](https://confluence.zalopay.vn/pages/viewpage.action?pageId=285006193)
- 📄 [[Service] cxm-transaction](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524424)
