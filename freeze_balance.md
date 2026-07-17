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
CS Agent tạo ticket phong tỏa
 └─ POST /freeze-balance/requests:create   (cxm-transaction HTTP)
        ↓ gRPC CreateRequest
 └─ FreezeBalance.CreateRequest            (cxm-transaction gRPC)
        ↓
 └─ zas-blockade.Blockade / Unblockade     (thực thi phong tỏa/mở phong tỏa thật trên ví)
```

### `owl-freeze-balance` (Service chính)

- **Vai trò**: quản lý toàn bộ nghiệp vụ phong tỏa/mở phong tỏa số dư — tạo ticket (đơn lẻ/hàng loạt), duyệt mở phong tỏa, lưu lịch sử.
- **Trách nhiệm chính**: validate số tiền phong tỏa so với số dư hiện tại (phân loại dương/âm), gọi `zas-blockade` để thực thi phong tỏa/mở phong tỏa thật, gửi ZMS thông báo, xử lý file Excel bulk và trả kết quả qua email.

### `cxm-transaction` (Gateway CXM Tool)

- **Vai trò**: expose REST API cho CXM Tool, forward request xuống `owl-freeze-balance` qua gRPC; đây cũng là service đứng sau nghiệp vụ **Thu hồi tiền** (liên hệ trực tiếp: OP thường phong tỏa cả ticket trước khi thu hồi — xem [[Thu hồi tiền]]).

### Service phụ trợ khác

| Service | Vai trò |
|---|---|
| `zas-blockade` | Thực thi phong tỏa/mở phong tỏa thật trên số dư ví |
| `user-asset` | Lấy số dư ví hiện tại để validate |
| `bim` | Tra cứu ZAS ID theo UserID |
| `owl-notification` | Gửi ZMS khi phong tỏa/mở phong tỏa |
| `owl-storage` | Lưu chứng từ đính kèm |

## API Endpoints

### `cxm-transaction` — Freeze Balance (base path `/v1/cxm/collection/api/cxm-transaction/freeze-balance`, Bearer token)

| Method | Path | Chức năng |
|---|---|---|
| POST | `/requests:create` | Tạo ticket phong tỏa (đơn lẻ) |
| POST | `/bulk-requests:create` | Tạo ticket phong tỏa hàng loạt (upload Excel) |
| GET | `/bulk-requests:template` | Tải file template bulk |
| POST | `/requests:unfreeze` | Mở phong tỏa (case by case / hàng loạt) |
| POST | `/requests:approve-unfreeze` | Duyệt mở phong tỏa |
| GET | `/requests:read` | Lấy danh sách ticket (filter/pageable) |
| POST | `/requests:export` | Export danh sách ticket theo filter |
| GET | `/requests:export-recoverable-users` | Export UserID đang bị phong tỏa và có số dư ví > 0 |

### `owl-freeze-balance` (gRPC nội bộ, gọi qua `cxm-transaction`)

| RPC | Chức năng |
|---|---|
| `CreateRequest` | Tạo yêu cầu phong tỏa mới, validate số dư |
| `CreateBulkRequest` | Xử lý batch từ Excel, trả kết quả từng dòng |
| `UnfreezeRequest` | Mở phong tỏa (đơn lẻ/hàng loạt) |
| `ApproveUnfreeze` | Xác nhận mở phong tỏa thật, gọi `zas-blockade` |

## Database (MySQL — `ce_freezebalance`, owned bởi `owl-freeze-balance`)

| Table | Mô tả |
|---|---|
| `freezeRequest` | Ticket phong tỏa — UserID, ZASID, số tiền, loại (dương/âm), lý do, trạng thái, tùy chọn gửi ZMS |
| `freezeRequestHistory` | Lịch sử thao tác từng ticket (audit trail) |
| `bulkFreezeUpload` | Lịch sử upload file hàng loạt + kết quả xử lý từng dòng |

**Lưu ý bảo mật**: không có encryption ở tầng application.

# Test

## Quy trình test/check qua CXM Tool

QC: **<https://qc-support.zalopay.vn/ce/master/v4/apps/freeze_balance_module/ticket-list>**
PRD: **<https://support.zalopay.vn/ce/master/v4/apps/freeze_balance_module/ticket-list>**

### A. Tạo ticket phong tỏa (đơn lẻ)

1. Vào CXM Tool → module Freeze Balance → **Tạo ticket phong tỏa**.
2. Nhập **UserID** → hệ thống tự động gọi API lấy **số dư ví** và **ZAS ID** hiển thị lên form.
   - Kỳ vọng: UID sai → hiển thị message "UserID không chính xác"; không lấy được ZASID → hiển thị "Không lấy được thông tin ZasID".
3. Nhập **số tiền đóng băng**, thời gian đóng băng (ngày), chọn **loại phong tỏa**.
   - Kỳ vọng: nếu số tiền phong tỏa > số dư hiện có → chỉ cho phép chọn **Phong tỏa âm** (không cho chọn phong tỏa dương).
4. Chọn loại yêu cầu, nguồn tiếp cận, lý do, mô tả chi tiết; đính kèm chứng từ (không bắt buộc).
5. Chọn **Gửi ZMS khi phong tỏa** (mặc định chọn) / **Gửi ZMS khi mở phong tỏa**.
6. Submit → kỳ vọng: ticket được tạo, gọi thành công `zas-blockade`, trạng thái ticket chuyển đúng (Chờ/Đã phong tỏa), user nhận ZMS nếu có chọn.

### B. Tạo ticket phong tỏa hàng loạt (bulk)

1. Download **template Excel** mẫu từ CXM Tool.
2. Điền danh sách UID + thông tin phong tỏa theo template (bỏ sheet ENUM, bỏ dòng đầu tiên).
3. Upload file → kỳ vọng: dòng có số tiền sai format vẫn được upload nhưng trả kết quả lỗi vào file result (không chặn cả file).
4. Chọn **loại phong tỏa** áp dụng cho cả batch (phong tỏa số dư ví / phong tỏa âm).
   - Kỳ vọng: nếu số dư ví < số tiền phong tỏa mà chọn "phong tỏa số dư ví" (không phải âm) → báo lỗi dòng đó.
5. Sau khi xử lý xong → popup kết quả tạo yêu cầu hiển thị, đồng thời gửi **file kết quả qua email** (theo format file gốc + cột kết quả: thành công/thất bại + mã lỗi kèm tên service).

### C. Mở phong tỏa & Duyệt mở phong tỏa

1. Từ ticket đã phong tỏa → chọn **Mở phong tỏa** (case by case) hoặc **Mở phong tỏa hàng loạt** (upload file).
2. Sau khi submit → ticket chuyển status **"Chờ mở phong tỏa"**, mở thêm modal **Duyệt mở phong tỏa**.
3. Người duyệt xác nhận **Đồng ý** → hệ thống thực hiện mở phong tỏa thật (gọi lại API, gửi ZMS, cập nhật status) — tương tự flow tạo mới.
   - Lưu ý: nút **Từ chối** ở bước duyệt hiện chưa hoạt động (theo ghi chú PRD tại thời điểm viết tài liệu — cần verify lại tình trạng thực tế trước khi test).
4. Với mở phong tỏa hàng loạt: file upload có 4 cột bắt buộc — cần kiểm tra lại tính đúng đắn của validate (theo note PRD "đang required cả 4 cột → check lại").

### D. Table Listing / Filter / Export

1. Vào danh sách ticket → filter theo **mã định danh/RequestID**, **trạng thái** (Đã phong tỏa/Chờ phong tỏa/Từ chối phong tỏa/Đã mở phong tỏa), **thời gian tạo**, **lý do** (hiển thị tên lý do, không phải số ID).
2. Test filter theo **mô tả chi tiết** (điều kiện LIKE trên field `description`).
3. **Export** danh sách theo đúng filter đang áp dụng — kiểm tra file export khớp với điều kiện filter trên UI.
4. **Export UserID có thể thu hồi tiền**: danh sách UID đang bị phong tỏa và có số dư ví > 0 tại thời điểm export.

### Case cần lưu ý khi test

- Phong tỏa âm vs phong tỏa dương — validate đúng theo số dư hiện tại của user tại thời điểm tạo ticket.
- Ticket bulk có dòng lỗi (sai format số tiền, UID không tồn tại...) không được làm crash toàn bộ batch — chỉ dòng đó fail, các dòng khác vẫn xử lý.
- ZMS gửi đúng thời điểm đã chọn (khi phong tỏa / khi mở phong tỏa), không gửi trùng/gửi thiếu.
- Trạng thái ticket chuyển đúng thứ tự: Chờ phong tỏa → Đã phong tỏa → (nếu có) Chờ mở phong tỏa → Đã mở phong tỏa / Từ chối.

# Nguồn tài liệu

- 📄 [[Service] owl-freeze-balance](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524667)
- 📄 [[owl-freeze-balance] MySQL - ce_freezebalance](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524671)
- 📄 [Freeze Balance - Phong tỏa số dư (API reference, space PQE)](https://confluence.zalopay.vn/pages/viewpage.action?pageId=339673240)
- 📄 [[CXM] Freeze Balance - Phong toả số dư (PRD)](https://confluence.zalopay.vn/pages/viewpage.action?pageId=285006193)
- 📄 [[Service] cxm-transaction](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524424)
