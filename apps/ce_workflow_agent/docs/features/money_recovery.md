# Thu hồi tiền (Recover Money)


# Knowledge


## Tổng quan


**Thu hồi tiền (Recover Money / Recall)** là nghiệp vụ cho phép CS/OP **thu hồi lại tiền từ ví user** trong các trường hợp giao dịch lỗi, gian lận, chuyển nhầm, hoặc theo yêu cầu pháp lý — có **quy trình phê duyệt đa cấp** trước khi thực thi thật.


Thuộc **System: CS Tool** — 1 trong các tính năng chính của **CXM**.


**Loại thu hồi (`RecallType`):**


| Value | Ý nghĩa |
|---|---|
| `RT_FROM_MERCHANT` (1) | Giao dịch lỗi do Merchant |
| `RT_FROM_USER` (2) | Giao dịch lỗi do user chuyển nhầm |
| `RT_FROM_FINAL_SETTLEMENT` (3) | Tất toán tài khoản |
| `RT_FROM_INTERNAL` (4) | Giao dịch lỗi nội bộ |
| `RT_FROM_CHEAT` (5) | Giao dịch gian lận |
| `RT_FROM_LEGAL` (6) | Yêu cầu từ cơ quan thẩm quyền |
| `RT_FROM_BANK` (7) | Giao dịch lỗi do Bank |
| `RT_FROM_CLEAR_USER_BALANCE` (8) | Tất toán số dư ví cũ → ví mới |
| `RT_FROM_USER_MISTAKE` (9) | Người dùng chuyển nhầm |
| `RT_DIFFERENT` (10) | Yêu cầu khác |


## Kiến trúc & Service liên quan


```
CS Agent tạo yêu cầu
 └─ POST /recover-money/requests:create  (cxm-transaction HTTP)
        ↓ gRPC CreateRequest
 └─ RecoverMoney.CreateRequest           (cxm-transaction gRPC)


Phê duyệt đa cấp
 └─ POST /recover-money/requests:approve (cxm-transaction HTTP)
        ↓ gRPC ApproveRequest (single/multiple/bulk)


Thực thi thu tiền về ví
 └─ POST /regain/create-order            (owl-regain-middleware)
 └─ POST /regain/submit-trans            (owl-regain-middleware → TPE)
```


### `cxm-transaction` (Quản lý quy trình)


- **Vai trò**: service backend CXM Tool xử lý thu hồi tiền, phong tỏa/mở phong tỏa, hoàn tiền, tra cứu lịch sử giao dịch, phát hiện gian lận.
- **Tech stack**: Go 1.19, go-framework/core, cxm-http-server, gRPC-gateway, GORM, Sarama (Kafka), go-redis, amqp091-go.
- **Trách nhiệm với Thu hồi tiền**: quản lý quy trình nhiều bước với **phê duyệt đa cấp** (trưởng bộ phận → trưởng phòng vận hành → kế toán trưởng → CEO), hỗ trợ bulk action qua Excel.
- Publish fraud log lên **Risk Platform (Helios)**, ghi note vào ticket **Freshdesk**.


### `owl-regain-middleware` (Thực thi hoàn tiền qua TPE)


- **Vai trò**: middleware trung gian, giao tiếp với **TPE (Transaction Processing Engine)** để tạo wallet order và submit giao dịch hoàn tiền về ví Zalopay.
- **Tech stack**: Java 8, Spring Boot 2.1.8, Spring WebFlux (Reactor). **Tier level: 3**.
- **Trách nhiệm chính**:
 - Xác thực **HMAC-SHA256 signature** trước khi xử lý request
 - Tạo wallet order (có/không có transID gốc)
 - Submit giao dịch hoàn tiền lên TPE qua kênh Zalopay Wallet (`pmcid=38`)
 - Hỗ trợ luồng **compact**: tạo order + submit FA collect money trong 1 request
 - Truy vấn trạng thái giao dịch theo `appTransID`
 - Ghi log toàn bộ trạng thái xử lý vào bảng `MoneyReverseLog`


### Quy trình phê duyệt đa cấp (`RecallRequestStatus`)


```
INIT → WAITING_FOR_HEAD_CS_APPROVE → WAITING_FOR_HEAD_DEP_APPROVE
    → WAITING_FOR_HEAD_OP_APPROVE → WAITING_FOR_CHIEF_ACCOUNTANT_APPROVE
    → WAITING_FOR_CEO_APPROVE → REGAIN_SUCCESSFUL / CLOSED
```


### Liên hệ với Phong tỏa số dư (Freeze Balance)


- OP thường **phong tỏa toàn bộ ticket** khi thực hiện thu hồi.
- Nếu **số tiền thu hồi thực tế < số tiền đã phong tỏa**: hệ thống tự động **mở toàn bộ phong tỏa → thu hồi đúng số tiền cần → phong tỏa lại phần chênh lệch** (loại "Phong tỏa âm", không gửi ZNS, ghi rõ "Phong tỏa do ticket [ID ticket thu hồi]").
- Nếu recall bị lỗi (kết quả khác `SUCCESS`) → tự động **phong tỏa lại lệnh gỡ phong tỏa trước đó** để tránh mất kiểm soát số dư, đồng thời log lại history.


### Service phụ trợ khác (`cxm-transaction`)


| Service | Vai trò |
|---|---|
| `zas-blockade` | Gọi để mở/phong tỏa lại số dư liên quan tới ticket thu hồi |
| `user-asset` | Lấy số dư ví hiện tại |
| `moneytransfer` (MTOrderCoreService) | Hỗ trợ nghiệp vụ chuyển tiền liên quan |
| `pe-trans` | Tra cứu log giao dịch (PE Trans) |
| `refund-core` | Nghiệp vụ hoàn tiền liên quan |
| `risk-platform-helios` | Gửi fraud log, tra cứu kết quả điều tra gian lận |
| `owl-storage` | Upload/download file bằng chứng (evidence) |
| `ticket-service` | Cập nhật trạng thái outapp ticket liên quan |
| Freshdesk | Ghi note ticket khi có liên quan gian lận |
| MS Teams webhook | Bắn alert khi xử lý bulk approve gặp lỗi |


## API Endpoints


### `cxm-transaction` — Thu hồi tiền (base path `/v1/cxm/collection/api/cxm-transaction/recover-money`, Bearer token)


| Method | Path | Chức năng |
|---|---|---|
| POST | `/requests:create` | Tạo yêu cầu thu hồi tiền |
| POST | `/requests:approve` | Phê duyệt yêu cầu (đơn lẻ/nhiều/bulk) |
| POST | `/requests:reject` | Từ chối yêu cầu |
| GET | `/requests:read` | Lấy danh sách yêu cầu |
| POST | `/bulk-requests:create` | Tạo bulk yêu cầu từ Excel |
| GET | `/bulk-requests:template` | Tải file template bulk (public, không cần auth) |
| POST | `/evidence:upload` | Upload file bằng chứng |
| POST | `/evidence:export` | Tải file bằng chứng |


### `owl-regain-middleware` (base path `/regain`)


| Method | Path | Chức năng | Auth |
|---|---|---|---|
| POST | `/create-order` | Tạo wallet order cho hoàn tiền (cần transID gốc) | HMAC-SHA256 |
| POST | `/compact-submit-regain-no-trans` | Tạo order + submit FA collect trong 1 bước (không cần transID) | HMAC-SHA256 |
| POST | `/submit-trans` | Submit giao dịch hoàn tiền lên TPE | HMAC-SHA256 |
| GET | `/get-transStatus` | Truy vấn trạng thái theo `appTransID` | None |


**HMAC signing**: `sig = SHA256_Base64(data_string + "|" + hashKey)`, kèm `clientid` + `reqDate` trong request.


## Database


### `cstool` (owned bởi `cxm-transaction`)


| Table | Mô tả |
|---|---|
| `recallRequest` | Yêu cầu thu hồi — transID, recallFromUser, recallToUser, recallAmount, userChargeAmount, reason, currentStatus, currentStep, currentApproveByDepartment, errorCode... |
| `recallProgress` | Lịch sử tiến trình phê duyệt từng yêu cầu (approveBy, withRole, step, status, comment) |
| `recallUnfreezeBalance` | Mapping giữa yêu cầu thu hồi và ticket phong tỏa cần mở |
| `recallUserAction` | Hành động bulk (approve/reject hàng loạt) của user |
| `recallUserActionLog` | Log chi tiết từng yêu cầu trong 1 bulk action |
| `recallStep` | Cấu hình các bước trong quy trình |
| `recallUsers` | User + role trong hệ thống thu hồi tiền |
| `processProcedureNew` | Cấu hình bước kế tiếp khi success/fail |
| `TPEBank` | Mapping mã ngân hàng giữa TPE, P123, BC |
| `userUploadHistory` | Lịch sử upload file |


### `zalopaycstoolQC` (owned bởi `owl-regain-middleware`)


- `MoneyReverseLog` — log toàn bộ trạng thái xử lý (create order, submit trans, get status).


**Lưu ý bảo mật**: không có encryption ở tầng application cho cả 2 DB.


# Test

## Quy trình test/check qua CXM Tool

**Màn hình:** Phong toả & Thu hồi › Thu hồi · QC: <https://qc-support.zalopay.vn/ce/master/v4/apps/cxm_regain_money_module/requests>
**Cần chuẩn bị:** user test có số dư ví, chưa có phong toả (tạo ở CE Agent › Data Test); 1 file ảnh/pdf bất kỳ làm chứng từ; để duyệt cần thêm 1 tài khoản có quyền duyệt (Trưởng phòng Vận hành/Kế toán trưởng...) — tài khoản CREATOR không tự duyệt được yêu cầu mình tạo.

### A. Tạo yêu cầu thu hồi đơn lẻ (nguồn Ví)

1. Trên danh sách, bấm "Tạo yêu cầu" để mở modal "Tạo yêu cầu thu hồi tiền".
2. Chọn "Nguồn tiền cần thu hồi" = "Ví" trước — "Loại yêu cầu" bị khoá tới khi có giá trị này.
3. Chọn "Loại yêu cầu" đúng tình huống (xem bảng RecallType ở mục Knowledge); một số loại tự khoá thêm "User ID nhận tiền" hoặc bắt buộc thêm "Phòng ban/Merchant/Bank gây lỗi".
4. Chọn "Bộ phận tạo yêu cầu", nhập "User ID cần thu hồi" rồi rời ô để hệ thống hiện tên/SĐT/số dư ví.
5. Nhập "Số tiền thu hồi" (vd 10000), đính kèm "Chứng từ đính kèm" (bắt buộc — chỉ thật sự tải lên khi bấm "Tạo mới").
6. (Tuỳ chọn) nhập "TransID" hợp lệ, rời ô để hệ thống tự điền "Ngày giao dịch" và số tiền giao dịch.
7. Bấm "Tạo mới".

**Kết quả đúng:**
- Ticket mới xuất hiện đầu danh sách, đúng Nguồn tiền/Loại yêu cầu/Số tiền đã chọn, bắt đầu luồng phê duyệt.
- Để trống field bắt buộc (User ID, Số tiền, Chứng từ...) → hiện thông báo tương ứng (vd "Please enter User ID cần thu hồi"), không tạo ticket.
- User ID không tồn tại hoặc TransID sai định dạng/không tồn tại → có thông báo lỗi khi rời ô.

### B. Tạo yêu cầu thu hồi hàng loạt (bulk)

1. Từ danh sách, bấm "Tạo yêu cầu hàng loạt" để mở modal "Tạo thu hồi hàng loạt".
2. Tải file "Template" (bulk_request.xlsx), điền dữ liệu vào sheet đầu tiên theo đúng cột mẫu (các sheet khác bị bỏ qua).
3. Nhập "Bulk Id" (tự sinh sẵn dạng UFB_..., sửa được) và "Lý do" (bắt buộc).
4. Chọn file "Danh sách yêu cầu" vừa điền, đính kèm thêm "Chứng từ" nếu cần (tối đa 5 file, tổng dưới 10MB).
5. Bấm nút gửi.

**Kết quả đúng:**
- Hệ thống báo đã nhận file; kết quả xử lý từng dòng (thành công/thất bại, ticketId nếu có) được gửi qua email — dòng lỗi không chặn các dòng còn lại.
- Thiếu "Bulk Id" hoặc "Lý do" → báo tương ứng ("Vui lòng nhập Bulk Id"/"Vui lòng nhập lý do"), không gửi được.

### C. Xem chi tiết yêu cầu

1. Từ danh sách, bấm vào link ở cột "Nội dung yêu cầu" của ticket cần xem → mở tab mới "Chi tiết yêu cầu thu hồi tiền".
2. Đối chiếu các field hiển thị với dữ liệu đã nhập lúc tạo (field "Mô tả" lúc tạo hiển thị với nhãn "Ghi chú" ở trang này).
3. Kiểm tra bảng "Lịch sử - Quy trình xử lý" (ID, Date, Actor, Role, Action, Comment) ghi đủ các bước đã qua.

**Kết quả đúng:**
- Dữ liệu field khớp đúng dữ liệu đã nhập lúc tạo.
- Lịch sử hiển thị đủ từng bước, đúng người/role/hành động/thời điểm.

### D. Duyệt / Từ chối yêu cầu (đơn lẻ) — liên hệ Phong toả số dư

1. Vào trang Phê duyệt (tab "Danh sách cần phê duyệt"), tìm ticket đang chờ đúng cấp phê duyệt của tài khoản đang dùng.
2. Bấm "Xử lý" để mở trang chi tiết (tab mới), đối chiếu lại field/chứng từ.
3. Bấm "Chấp nhận" hoặc "Từ chối".
4. Case số dư khả dụng không đủ số tiền cần thu hồi: xác nhận hệ thống hiện bước confirm trước khi phong toả lại phần chênh lệch — bấm xác nhận để hoàn tất.
5. Kiểm tra bảng Lịch sử ghi thêm đúng bước vừa duyệt.

**Kết quả đúng:**
- Đủ số dư khả dụng: thu hồi thẳng, không mở phong toả.
- Thiếu số dư: mở toàn bộ phong toả liên quan → thu đúng số tiền yêu cầu → phong toả lại phần chênh lệch (loại "Phong toả âm", không gửi ZNS).
- Thu hồi lỗi (kết quả khác SUCCESS): hệ thống tự phong toả lại lệnh gỡ phong toả trước đó, ticket chuyển sang chờ xử lý của Trưởng phòng Chăm sóc khách hàng.

### E. Duyệt hàng loạt

1. Vào trang Phê duyệt, tick chọn từ 2 ticket trở lên cần xử lý cùng lúc (có thể lọc trước theo "Bulk ID").
2. Bấm "Xử lý hàng loạt".
3. Xác nhận xử lý.
4. Nếu 1 ticket trong lô gặp lỗi (vd không mở/phong toả lại được) → kiểm tra các ticket phía sau trong cùng lô dừng xử lý và có cảnh báo qua MS Teams.

**Kết quả đúng:**
- Chỉ đúng các ticket đã tick được xử lý.
- Gặp lỗi giữa chừng → dừng đúng lúc, không âm thầm xử lý tiếp các ticket còn lại.

### F. Tìm kiếm, lọc và xuất báo cáo

1. Vào danh sách yêu cầu, nhập điều kiện lọc cần dùng: TicketID, "User ID cần thu hồi" (ô "Nhập user id cần thu hồi"), TransID, Số điện thoại cần thu hồi, Người tạo đề nghị, hoặc khoảng Ngày tạo đề nghị.
2. Bấm "Search".
3. Bấm "DOWNLOAD REPORT" → mở dropdown chọn định dạng, bấm "Excel" hoặc "PDF".

**Kết quả đúng:**
- Danh sách lọc đúng điều kiện, sắp xếp được theo các cột hỗ trợ, phân trang đúng số dòng đã chọn (10/20/50/100).
- File tải về (Excel/PDF) khớp đúng dữ liệu đang lọc.

### Lưu ý khi test

- Phải chọn "Nguồn tiền cần thu hồi" trước mới chọn được "Loại yêu cầu"; chọn sai Loại yêu cầu ảnh hưởng luồng duyệt và báo cáo.
- Ô "Số tiền thu hồi" chặn ký tự "." và "-" ở FE, chỉ giữ chữ số (gõ "1000.5" ra 10,005, gõ "-1000" ra 1,000 là đúng thiết kế) — luôn kiểm tra lại giá trị hiển thị sau khi nhập.
- Đổi sang "User ID cần thu hồi" không tồn tại có thể không báo lỗi rõ mà vẫn giữ tên/SĐT/số dư của user nhập trước đó (BUG-MR-04) — verify đúng user trước khi submit.
- TransID không thu hồi được vẫn báo lỗi đúng nhưng có thể làm mất/đổi một số field khác mà không tự khôi phục (BUG-MR-05, BUG-MR-06) — kiểm tra lại toàn bộ form trước khi bấm "Tạo mới".
- Luồng "thu hồi thiếu tiền" và rollback khi thu hồi lỗi là luồng rủi ro cao nhất — luôn verify kỹ cả phần mở phong toả lẫn phong toả lại phần chênh lệch.
- File tải từ template bulk có thể có lỗi chính tả cột/dữ liệu mẫu chưa đúng (BUG-MR-09) — kiểm tra kỹ trước khi dùng làm dữ liệu test.

# Regression test

## Checklist regression — Thu hồi tiền (Recover Money)

Chạy lại khi có thay đổi ở `cxm-transaction`, `owl-regain-middleware` (kể cả thay đổi phục vụ riêng **Phong tỏa số dư** hoặc **TPE - Thông tin giao dịch**, vì cả 3 dùng chung `cxm-transaction`).

- **Case TC-MR (Đợt 1: 49 case, tạo yêu cầu đơn lẻ)**: nội dung từng case (dữ liệu, bước, kết quả mong đợi) đọc thẳng từ `docs/features/test_design/money_recovery.md` (chỉ case "Đã duyệt"), không chép vào code; chạy ở tab **Automation Test** — mỗi case có ô chọn, thanh công cụ có "▶ Run đã chọn" + "Chọn tất cả", vẫn có ▶ Run từng case và "Run tất cả". Case nào cần ghi dữ liệu thì tự tạo user test mới trên QC (dòng "User test tạo mới: …" trong kết quả); case chỉ đọc dùng user chung 250505000000976. Không bao giờ bấm Xử lý/Duyệt/Chấp thuận/Từ chối/Mở phong toả. Kết quả verify 3 lần chạy trọn (2 lần đầu + 1 lần sau khi sửa 2 lỗi automation): mục "Verify Đợt 1" trong `docs/superpowers/specs/2026-10-05-money-recovery-regression-from-test-design-design.md`.
  - TC-MR-001, 002, 003: tạo yêu cầu Ví với field bắt buộc tối thiểu (dòng mới ở đầu danh sách, trạng thái chờ duyệt), giá trị mặc định khi mở form, thông tin user hiện dưới ô User ID.
  - TC-MR-005, 007–014: tạo yêu cầu theo từng Loại yêu cầu (loại 1, 3–10), kiểm `request_type` trả về, Mô tả chi tiết mặc định, Phòng ban gây lỗi "CS" ở loại 6.
  - TC-MR-015, 016, 017: Loại yêu cầu khoá tới khi chọn Nguồn tiền; danh mục Nguồn tiền, Bộ phận tạo yêu cầu, Phòng ban / Merchant / Bank gây lỗi.
  - TC-MR-019–025: thiếu field bắt buộc (form trống, Bộ phận, Chứng từ, Phòng ban gây lỗi ở loại 6) hoặc User ID không tồn tại/chứa chữ — kiểm báo lỗi và không có ticket nào được tạo.
  - TC-MR-026–030, 032, 033, 035: Số tiền chữ/thập phân/âm/0/1đ/có khoảng trắng hoặc dấu phẩy/bỏ trống, Số tiền còn lại tính lại khi sửa.
  - TC-MR-039, 041: Số eform và Mô tả lưu đúng ở trang chi tiết (nhãn "Ghi chú"); Mô tả chi tiết giao dịch bị khoá.
  - TC-MR-042, 043, 044: Huỷ, Reset, bấm Tạo mới 3 lần liên tiếp chỉ ra 1 ticket.
  - TC-MR-047, 050: nguồn MMF (1 loại yêu cầu, thông tin số dư MMF), đổi qua lại Ví/MMF reset Loại yêu cầu và Mô tả chi tiết.
  - TC-MR-052–055, 058–063: TransID (link xem chi tiết giao dịch, số tiền khác giao dịch, không tồn tại, chứa chữ), Mô tả chi tiết mặc định theo 10 loại có/không TransID và giá trị lưu sau khi tạo loại 6/10, xoá TransID, đổi loại sau khi nhập TransID, Ngày giao dịch nhập tay.
  - TC-MR-064, 068: tick "Mở phong tỏa khi thu hồi" — user có 2 phong toả (tự tạo, không mở) hiện đúng danh sách; user không phong toả thì danh sách trống và vẫn tạo được.
  - **Chi phí vận hành**: "Run tất cả" tạo 16 ticket thu hồi THẬT trên QC (đều dừng ở bước chờ duyệt) và khoảng 24 user test mới mỗi lượt (verify 2026-10-05). Tab Automation Test không có nút "Run tất cả" riêng theo nhóm — cùng 1 nút này chạy luôn cả nhóm "Regression cũ (chờ chuyển sang TC-MR)" còn hiển thị song song (TC-02, TC-17, TC-03, TC-04 — xem mục bên dưới), các case đó tạo ticket thật trên chính `OUTAPP_TICKET_TEST_USER_ID` dùng chung chứ không dùng user test tự tạo.
- **TC cũ còn hiển thị** (nhóm "Regression cũ (chờ chuyển sang TC-MR)"; TC cũ nào đã có đủ case TC-MR thay thế được tự động hoá thì bị ẩn — `RECOVERY_LEGACY_REPLACED_BY` trong `app.py`): **TC-02** (TransID — VẪN FAIL THẬT với TransID thật, verify 2026-09-16, xem mục A đoạn "Đính chính 2026-09-16") và **TC-17** (loại 2: "User ID cần thu hồi" bị khoá, 3 TransID thật đều báo "Đây không phải giao dịch chuyển tiền. Không thu hồi được.") — cả 2 chờ case TC-MR thay thế được duyệt; **TC-03** (bulk) giữ tới Đợt 3; **TC-04** (filter/export) giữ tới Đợt 2.
- **Luồng phê duyệt đa cấp**: thứ tự bước `INIT → ... → REGAIN_SUCCESSFUL/CLOSED` vẫn đúng; `recallProgress` vẫn ghi đủ `approveBy`/`step`/`status`/`comment` sau mỗi bước duyệt.
- **Case thu hồi thiếu tiền** (số tiền thực tế < số tiền cần thu hồi): vẫn mở toàn bộ phong tỏa → thu hồi đúng số tiền → phong tỏa lại phần chênh lệch (Phong tỏa âm, không gửi ZNS) — đây là luồng liên hệ trực tiếp với [[freeze_balance]], dễ vỡ nhất khi 1 trong 2 phía đổi logic.
- **Rollback khi recall fail**: kết quả ≠ `SUCCESS` vẫn tự động phong tỏa lại lệnh gỡ phong tỏa trước đó, không để user vừa mất tiền vừa không có phong tỏa bảo vệ.
- **Bulk approve**: gặp lỗi vẫn dừng đúng các ticket tiếp theo trong cùng batch + bắn alert MS Teams, không âm thầm tiếp tục xử lý sau lỗi.
- **Tạo yêu cầu hàng loạt (bulk)** (TC-03 — đã tự động hoá, giữ tới Đợt 3, hiện đang fail do bug backend HTTP 500 "Failed to upload evidence files" ở `bulk-requests:create`, không phải lỗi automation).
- **HMAC-SHA256** cho `owl-regain-middleware` (`create-order`, `submit-trans`...) vẫn bị từ chối đúng khi chữ ký sai/`reqDate` hết hạn — verify không bị nới lỏng khi thêm luồng gọi mới (ví dụ `compact-submit-regain-no-trans`).
- **Phân quyền theo cấp phê duyệt** (trưởng bộ phận → ... → CEO): user vẫn chỉ thấy/xử lý được đúng ticket ở bước phê duyệt tương ứng với role của mình.
- **Fraud log lên Risk Platform (Helios) + Freshdesk**: vẫn ghi note đúng ticket khi recall liên quan gian lận, không bị bỏ sót sau khi refactor.
- **Filter/Export** (TC-04 — đã tự động hoá, giữ tới Đợt 2): filter theo Người tạo đề nghị/TicketID/UserID/TransID/SĐT/ngày tạo và export (Excel/PDF) vẫn khớp đúng dữ liệu đang áp dụng.

# Nguồn tài liệu

- 📄 [Thu hồi tiền - Recover Money (API reference, space PQE)](https://confluence.zalopay.vn/pages/viewpage.action?pageId=339673156)
- 📄 [[Service] cxm-transaction](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524424)
- 📄 [[cxm-transaction] MySQL - cstool](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524436)
- 📄 [[Service] owl-regain-middleware](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333525005)
- 📄 [[CXM] Recall - Thu hồi (PRD)](https://confluence.zalopay.vn/pages/viewpage.action?pageId=285006196)