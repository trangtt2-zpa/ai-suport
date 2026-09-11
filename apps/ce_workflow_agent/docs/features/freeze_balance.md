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

**Verify qua browser automation thật (2026-07-30)** — xem `browser_freeze.py`, chạy qua nút
"▶ Run thật" ở tab Regression test: modal thật tên **"Tạo yêu cầu phong toả số dư ví"** (nút mở
modal ở list là **"Tạo yêu cầu"**, không phải "Tạo ticket phong tỏa" như tên gọi trong tài liệu
này). Field UserID/Số dư ví/ZasID đúng như mô tả (2 field sau readonly, tự điền sau khi Tab ra
khỏi UserID). Phát hiện thật: 3 dropdown **Loại yêu cầu / Nguồn tiếp nhận / Lý do** đều load ra
**CÙNG 1 danh sách 5 option** giống nhau ("Lỗi phát sinh từ bên ngoài", "Lỗi phát sinh nội bộ",
"Lỗi phát sinh từ chủ ví", "Giao dịch gian lận", "Yêu cầu của cơ quan có thẩm quyền") — chưa rõ
đây là thiết kế dùng chung 1 bảng tham chiếu hay bug UI QC, tự động hoá chọn theo index vì text
không phân biệt được field nào "nên" mang nghĩa gì. Test thật thành công: request_id
`26073022541809350000`, amount 1.000đ, response `error_dto: null`.

**Mở phong tỏa & Duyệt mở phong tỏa — verify qua browser automation thật (2026-09-04)** — xem
`browser_freeze.py::unfreeze_and_approve()`, chạy qua TC-03 ở tab Regression test. Xác nhận: bấm
"Mở phong toả" (nút riêng từng dòng trong bảng) → điền Lý do → Lưu → nút dòng đó TỰ ĐỘNG đổi
thành "Xử lý" (không cần reload trang) → bấm "Xử lý" → modal xác nhận "Yêu cầu mở phong toả này
cần bạn phê duyệt! Nhập mô tả xử lý" → điền Mô tả → Đồng ý. **Toàn bộ 2 bước dùng CÙNG 1 tài
khoản CS, không cần đổi role** — khác hẳn Money Recovery's approve/reject đa cấp (xem
[[money_recovery]]). Phát hiện thật quan trọng: bấm "Đồng ý" ở bước duyệt CÓ 1 network response
riêng bắt được (`.../freeze-balance/unfreeze:update`), khác response của bước Lưu
(`.../freeze-balance/update-unfreeze:update`) — 2 URL chỉ khác nhau đúng 1 tiền tố "update-", lọc
chung theo substring "unfreeze" sẽ không phân biệt được. Cả 2 response dùng chung 1 envelope
`return_code`/`return_message`/`data`, KHÁC hẳn `error_dto`/`blockade_dto` của bước tạo ticket ở
trên. Test thật thành công (request_id `26090410215701140000`): bước Lưu và bước Đồng ý đều trả
`return_code: 1`, `return_message: SUCCESS`; cột "Trạng thái" đổi thành "Đã mở phong toả" sau khi
modal đóng.

### B. Tạo ticket phong tỏa hàng loạt (bulk)

1. Download **template Excel** mẫu từ CXM Tool.
2. Điền danh sách UID + thông tin phong tỏa theo template (bỏ sheet ENUM, bỏ dòng đầu tiên).
3. Upload file → kỳ vọng: dòng có số tiền sai format vẫn được upload nhưng trả kết quả lỗi vào file result (không chặn cả file).
4. Chọn **loại phong tỏa** áp dụng cho cả batch (phong tỏa số dư ví / phong tỏa âm).
   - Kỳ vọng: nếu số dư ví < số tiền phong tỏa mà chọn "phong tỏa số dư ví" (không phải âm) → báo lỗi dòng đó.
5. Sau khi xử lý xong → popup kết quả tạo yêu cầu hiển thị, đồng thời gửi **file kết quả qua email** (theo format file gốc + cột kết quả: thành công/thất bại + mã lỗi kèm tên service).

**Verify qua browser automation thật (2026-09-04)** — xem `browser_freeze.py::create_bulk()`,
chạy qua TC-04 ở tab Regression test: cách cũ tự tải template thật, đọc cột bằng `openpyxl`, điền
1 dòng test data rồi upload lại — GIỚI HẠN ĐÃ BIẾT (không phải lỗi automation): request thật
`bulk-ticket:create` luôn trả HTTP 500 "Failed to upload file" ở môi trường QC (đã thử cả file
gốc không sửa lẫn file đã điền, có/không đính kèm chứng từ, đều lỗi giống nhau).

**Đính chính 2026-09-11**: người vận hành test thật và xác nhận upload THẲNG 1 file Excel cố định
(không qua bước tải template + tự điền) THÀNH CÔNG. `create_bulk()` đã được sửa để upload thẳng
file cố định này (mặc định `~/Downloads/filetest_Phong toa hang loat.xlsx`, cấu hình qua env
`FREEZE_BULK_TEST_FILE`), bỏ hẳn bước tải template/đọc cột/tự điền dữ liệu qua `openpyxl` — nghi
ngờ nguyên nhân lỗi 500 cũ là do `openpyxl` re-save làm hỏng metadata/format mà backend validate
chặt. **Chưa verify sống lại với cách upload mới** qua tab Regression test — xem docstring
`create_bulk()` cho chi tiết đầy đủ.

### C. Mở phong tỏa & Duyệt mở phong tỏa

**Đã tự động hoá (TC-03, xem mục A phía trên)** — checklist thủ công dưới đây vẫn áp dụng đầy đủ
cho phần chưa tự động hoá (mở phong tỏa hàng loạt, các case validate lỗi).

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

**Verify qua browser automation thật (2026-09-04)** — xem `browser_freeze.py::search_and_export()`,
chạy qua TC-05 ở tab Regression test: filter theo UserID, export file thật, verify file tải về
không rỗng.

### Case cần lưu ý khi test

- Phong tỏa âm vs phong tỏa dương — validate đúng theo số dư hiện tại của user tại thời điểm tạo ticket.
- Ticket bulk có dòng lỗi (sai format số tiền, UID không tồn tại...) không được làm crash toàn bộ batch — chỉ dòng đó fail, các dòng khác vẫn xử lý.
- ZMS gửi đúng thời điểm đã chọn (khi phong tỏa / khi mở phong tỏa), không gửi trùng/gửi thiếu.
- Trạng thái ticket chuyển đúng thứ tự: Chờ phong tỏa → Đã phong tỏa → (nếu có) Chờ mở phong tỏa → Đã mở phong tỏa / Từ chối.
- Tab **Update Data** (2026-09-10, cùng cơ chế đã có trước đó cho "Thông tin tài khoản"/TPE) cho
  chọn TC-01 hoặc TC-02 (dropdown) để đổi UserId/Số tiền đóng băng/Số ngày/Loại yêu cầu (TC-01)
  hoặc UserId/Số tiền vượt hạn mức (TC-02) mà tab Regression sẽ dùng khi bấm Run, không cần sửa
  code. Giá trị mặc định (hardcode) luôn còn nguyên; mỗi field có dropdown "Đã dùng trước đây…"
  để quay về bất cứ lúc nào. TC-01 dùng field `amount` riêng, TC-02 dùng field `amount_tc02`
  riêng — không chung 1 field, vì đây là 2 kịch bản khác nhau (số tiền hợp lệ vs. vượt hạn mức).
  Không áp dụng cho TC-03/04/05 (mở phong toả/bulk/filter) — các TC này vẫn dùng giá trị mặc
  định cứng như trước.

# Regression test

## Checklist regression — Phong tỏa số dư (Freeze Balance)

Chạy lại khi có thay đổi ở `owl-freeze-balance`, `cxm-transaction`, hoặc `zas-blockade` (kể cả thay đổi phục vụ **Thu hồi tiền**, vì 2 nghiệp vụ dùng chung `cxm-transaction` và liên hệ trực tiếp với nhau).

- **Tạo/mở phong tỏa đơn lẻ** (TC-01 tạo dương, TC-02 tạo âm, TC-03 mở & duyệt — đã tự động hoá): validate phong tỏa dương/âm theo đúng số dư hiện tại — không bị lệch ngưỡng sau khi sửa logic tính số dư hoặc gọi `user-asset`.
- **Bulk phong tỏa/mở phong tỏa** (TC-04 — đã tự động hoá, kể từ 2026-09-11 upload thẳng 1 file Excel cố định thay vì tải template + tự điền qua `openpyxl`, xem mục B phía trên): 1 dòng lỗi (sai format, UID không tồn tại) vẫn không làm crash cả batch; file kết quả qua email vẫn đúng format (thành công/mã lỗi kèm tên service).
- **Duyệt mở phong tỏa**: trạng thái ticket vẫn chuyển đúng thứ tự Chờ phong tỏa → Đã phong tỏa → Chờ mở phong tỏa → Đã mở/Từ chối.
- **ZMS thông báo**: vẫn gửi đúng thời điểm đã chọn (khi phong tỏa/khi mở phong tỏa), không gửi trùng/thiếu sau khi refactor `owl-notification`.
- **Liên hệ với Thu hồi tiền**: khi ticket phong tỏa đang bị 1 ticket thu hồi tham chiếu (`recallUnfreezeBalance`) — verify sửa Freeze Balance không làm sai luồng "mở toàn bộ → thu hồi đúng số tiền → phong tỏa lại phần chênh lệch" phía Thu hồi tiền (xem [[money_recovery]]).
- **Filter/Export** (TC-05 — đã tự động hoá): filter theo mã định danh/RequestID/trạng thái/thời gian và export vẫn khớp đúng dữ liệu như trước, không bị lệch khi thêm cột/field mới vào bảng `freezeRequest`.

# Nguồn tài liệu

- 📄 [[Service] owl-freeze-balance](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524667)
- 📄 [[owl-freeze-balance] MySQL - ce_freezebalance](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524671)
- 📄 [Freeze Balance - Phong tỏa số dư (API reference, space PQE)](https://confluence.zalopay.vn/pages/viewpage.action?pageId=339673240)
- 📄 [[CXM] Freeze Balance - Phong toả số dư (PRD)](https://confluence.zalopay.vn/pages/viewpage.action?pageId=285006193)
- 📄 [[Service] cxm-transaction](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524424)
