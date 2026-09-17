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

QC: **<https://qc-support.zalopay.vn/ce/master/v4/apps/cxm_regain_money_module/requests>**
PRD: **<https://support.zalopay.vn/ce/master/v4/apps/cxm_regain_money_module/requests>**

### A. Tạo ticket thu hồi (đơn lẻ)


1. Vào CXM Tool → module Thu hồi tiền → **Tạo yêu cầu**.
2. Nhập **mã giao dịch (transID)** (có thể để trống → không hiện diễn giải mặc định).
3. Trường **Diễn giải** mặc định điền "Thu hồi cho giao dịch {transid}" (chỉ khi transid ≠ 0), cho phép edit, **bắt buộc** — field này truyền vào `description` khi tạo order qua PE và hiển thị trên Trans History.
4. Tick **"Loại thu hồi không hoàn trả"** (mặc định tick sẵn) nếu áp dụng.
5. Chọn **Nguồn tiền cần thu hồi**: **Ví** (mặc định) hoặc **MMF** — **phải chọn field này
   TRƯỚC khi chọn Loại yêu cầu ở bước 6** (xem lý do ở đoạn "Đính chính 2026-09-14" bên dưới).
6. Chọn **loại thu hồi** (`RecallType`) đúng theo tình huống thực tế (xem bảng enum ở phần
   Knowledge) — chỉ chọn được sau khi Nguồn tiền cần thu hồi ở bước 5 đã có giá trị.
7. Submit → kỳ vọng: ticket ở status `INIT`, bắt đầu luồng phê duyệt đa cấp.

**Verify qua browser automation thật (2026-07-31)** — xem `browser_recovery.py`, chạy qua nút
"▶ Run thật" ở tab Regression test, **pass ngay lần đầu tiên**. Modal thật tên "Tạo yêu cầu thu
hồi tiền" có nhiều field hơn mô tả ở đây: **Loại yêu cầu** (10 option thật, text khác chút so
với tên enum ngắn ở bảng trên), **Bộ phận tạo yêu cầu** (bắt buộc), **User ID cần thu hồi**,
**User ID nhận tiền** (tool tự điền sẵn giá trị cố định `181203000001502`, field **disabled** —
không phải điền tay), **Số tiền thu hồi**, **Chứng từ đính kèm** (**bắt buộc**, khác mô tả ở
trên không nhắc tới field này), **Mô tả chi tiết giao dịch**. Không có checkbox "Loại thu hồi
không hoàn trả" trên UI thật. Chỉ tự động hoá được bước TẠO yêu cầu (status "Khởi tạo yêu cầu",
`current_approve_by: "CREATOR"`) — quy trình phê duyệt đa cấp cần nhiều role khác nhau nên
không tự động hoá được từ 1 test account.

**Đính chính 2026-09-16 (TC-16..25)**: live-verify trực tiếp 10 case TC-16→TC-25 (10 ticket thật,
id 10047-10054, re-confirmable với TC-01 — xem `REGRESSION_CASES["money-recovery"]` trong
`app.py`) phát hiện response thật của `create_request()` hiện trả về `current_status:
"WAITING_FOR_OP_APPROVEMENT"` và `current_step: 4` — KHÔNG khớp bức tranh "Khởi tạo yêu cầu" /
step 1 đã ghi nhận ở lần verify 2026-07-31 phía trên (và nhắc lại ở mục "Verify qua live-check
thật (2026-09-03)"/mục Checklist regression bên dưới). `current_approve_by` vẫn đọc là
`"CREATOR"` — 1 kết hợp có vẻ nội tại mâu thuẫn (step 4, tức đã ở giữa luồng phê duyệt, nhưng
approve_by vẫn là CREATOR) chưa được lý giải, để lại cho lần re-check sau. CHƯA XÁC ĐỊNH đây là
thay đổi luồng backend thật kể từ lần verify cũ, hay chỉ là thay đổi ý nghĩa field/enum — ghi
nhận đây là điểm CHƯA GIẢI THÍCH ĐƯỢC, không kết luận đúng/sai.

**Đính chính 2026-09-10 (TC-02)**: field **TransID** trong modal "Tạo yêu cầu" ĐƠN LẺ (khác bulk)
KHÔNG phải luôn disabled như ghi nhận trước đó (2026-07-31) — nó chỉ **enable khi Loại yêu cầu =
"9 - Người dùng chuyển nhầm"** (`RT_FROM_USER_MISTAKE`, xem bảng RecallType ở mục Tổng quan). Lần
verify 2026-07-31 dùng Loại yêu cầu mặc định ("4 - Giao dịch lỗi nội bộ") nên thấy field disabled
— không phải bug, chỉ sai loại yêu cầu khi test. Hành vi "Diễn giải mặc định điền 'Thu hồi cho
giao dịch {transid}'" mô tả ở mục A2 phía trên **vẫn chưa được verify lại** với đúng Loại yêu cầu
— cần chạy lại TC-02 (đã sửa code để tự chọn đúng loại) và cập nhật mục A2 theo kết quả thật.

**Đính chính 2026-09-15 (SUPERSEDES đoạn 2026-09-10 ở trên)**: theo Confluence PRD "[CXM][Recall]
Phase 2" (pageId 316882385) — "Able field Transid ở tất cả các yêu cầu + ko required" — field
**TransID** ĐÃ được mở rộng, không còn giới hạn ở riêng "9 - Người dùng chuyển nhầm" nữa. Live-
verify sống 2026-09-15 xác nhận đúng PRD: field TransID **ENABLED ở MỌI Loại yêu cầu** đã thử
(index dropdown 0, 3 — mặc định module, và 8 — loại cũ từng nghĩ là duy nhất được enable), và
**không bắt buộc** — bỏ trống vẫn tạo ticket thành công. `MONEY_RECOVERY_TC_CONFIG["TC-02"]`
trong `app.py` đã bỏ việc cố định `request_type_index=8`, để TC-02 chạy với Loại yêu cầu mặc
định của module (index 3) — tự chứng minh field hoạt động ngoài trường hợp đặc biệt cũ. Đoạn
2026-09-10 ở trên giờ chỉ còn giá trị lịch sử (không xoá theo convention của repo), đoạn này là
đoạn ĐÚNG hiện tại. PRD còn mô tả 1 bảng mapping "Loại yêu cầu → Mô tả chi tiết giao dịch mặc
định" (7 dòng) khi TransID để trống — **chưa** được phản ánh ở tài liệu này, ngoài phạm vi của
lần sửa này (chỉ xử lý hành vi enable/required của TransID).

**Đính chính 2026-09-16 (TransID THẬT — TC-02 VẪN CHƯA pass được)**: đoạn 2026-09-15 ở trên verify
đúng hành vi enable/required nhưng dùng TransID **giả** nên chưa từng submit thành công thật.
Người vận hành cung cấp 1 TransID **thật** (260818000001295, source_type=Ví) để verify đầy đủ —
lộ ra 2 phát hiện mới, không liên quan tới ES validate: (1) khi TransID thật được CS Tool nhận
diện (hiện link "Xem chi tiết giao dịch"), field **"User ID cần thu hồi"** (`userFrom`) bị RESET
về rỗng — đã sửa `create_request()` để điền lại field này sau bước TransID; (2) dù đã sửa #1 và
mọi field đều đúng (xác nhận bằng screenshot), bấm "Tạo mới" vẫn đóng modal ngay lập tức mà
KHÔNG gửi request nào, KHÔNG tạo được ticket — nguyên nhân gốc **CHƯA XÁC ĐỊNH ĐƯỢC**. TC-02 vẫn
ở trạng thái fail thật, chưa tự động hoá hoàn chỉnh được với TransID thật (khác hẳn ES-validate
fail mô tả ở đoạn 2026-09-15). Xem docstring `browser_recovery.py::create_request()` ("HAI PHÁT
HIỆN THẬT KHÁC") và `REGRESSION_CASES["money-recovery"]` TC-02 trong `app.py` cho chi tiết đầy đủ.

**Đính chính 2026-09-14 (field "Nguồn tiền cần thu hồi")**: CS Tool thêm field mới vào modal
"Tạo yêu cầu" đơn lẻ — verify DOM thật cho thấy đây là 1 antd Select (field id
`Tạo yêu cầu_sourceType`), 2 lựa chọn text hiển thị thật "Ví"/"MMF". `browser_recovery.py::create_request()`
mặc định chọn "Ví" (giữ đúng hành vi TC-01/TC-02 trước khi field này tồn tại), overridable qua
Update Data tab — cả 2 giá trị đã verify tạo ticket thành công qua TC-01. **Ràng buộc thật phát
hiện khi live-verify**: phải chọn Nguồn tiền cần thu hồi TRƯỚC Loại yêu cầu — DOM thật
disable/thu hẹp option Loại yêu cầu tới khi Nguồn tiền cần thu hồi có giá trị, và chọn "MMF" thu
hẹp Loại yêu cầu xuống còn đúng 1 option (index 0, "Thu hồi do lỗi giao dịch Số dư sinh lời")
thay vì 10 option như bình thường; `create_request()` không tự validate/tự đổi
`request_type_index` cho khớp — chọn sai kết hợp (VD giữ index mặc định 3 cùng "MMF") sẽ timeout
khi automation thật, người vận hành phải tự chọn tổ hợp tương thích (VD `money_source="MMF"` +
`request_type_index=0`).


### B. Tạo ticket thu hồi hàng loạt (bulk)


1. Từ Table Listing → bấm **"Tạo yêu cầu hàng loạt"** → mở modal upload file.
2. Download **template**, `Bulk ID` tự generate theo format `RECALL_{timestamp}`.
3. Điền danh sách theo template — chỉ đọc **sheet đầu tiên**. Các cột: Loại yêu cầu, Bộ phận yêu cầu, Mã giao dịch (không bắt buộc); **UserID cần thu hồi**, **UserID nhận tiền**, **Số tiền thu hồi**, **Loại thu hồi**, **Mô tả chi tiết giao dịch** (map field `reason`) — **bắt buộc**; Chứng từ đi kèm, Ghi chú, Phòng ban/Merchant gây lỗi, Ngày giao dịch — không bắt buộc.
4. Submit → kỳ vọng: hệ thống báo đã gửi file, **kết quả phản hồi qua email** (danh sách upload + trạng thái thành công/thất bại + `ticketId` nếu thành công hoặc trạng thái xử lý nếu thất bại, verify thực tế field trả về là trạng thái hay mã lỗi cụ thể) — **dòng lỗi không chặn các dòng còn lại xử lý tiếp**. *(PRD từng ghi nhận cột "Loại thu hồi" trong file bulk chưa được implement ở sprint 12B — cần verify hiện tại field này đã hoạt động đúng hay chưa.)*

**Verify qua browser automation thật (2026-09-04)** — xem `browser_recovery.py::create_bulk()`,
chạy qua TC-03 ở tab Regression test: tool tự tải template thật, đọc đúng cột bằng `openpyxl`,
điền 1 dòng test data, upload lại — không cần chuẩn bị file mẫu tay. Cột template thật đọc được:
`Loại yêu cầu`, `Bộ phần tạo yêu cầu`, `Mã giao dịch`, `UserID cần thu hồi`, `UserID nhận tiền`,
`Số tiền thu hồi`, `Nguồn tiền cần thu hồi`, `Mô tả chi tiết giao dịch`, `Chứng từ đính kèm`,
`Ghi chú`, `Phòng ban/Merchant/Bank gây lỗi`, `Ngày giao dịch` — cột thứ 7 tên thật là **"Nguồn
tiền cần thu hồi"** (đã có sẵn giá trị mẫu "MMF"), KHÁC tên **"Loại thu hồi"** ghi ở mục B phía
trên (drift đã biết giữa doc và UI thật, chưa sửa lại tên cột ở đây vì ngoài phạm vi task). Từ
2026-09-14, field cùng tên/ý nghĩa này cũng xuất hiện ở modal đơn lẻ (xem mục A). Phần
tải template/đọc cột/điền/upload file đều xác nhận hoạt động đúng; giới hạn đã biết (không phải
lỗi automation): request thật `bulk-requests:create` luôn trả HTTP 500 "Failed to upload evidence
files" ở môi trường QC tại thời điểm verify (đã thử cả file gốc không sửa, file đã điền test data,
có/không đính kèm "Chứng từ đính kèm" ở modal — cả 3 biến thể đều lỗi giống nhau) — xem docstring
`create_bulk()` cho chi tiết.

**Đính chính 2026-09-15** (theo yêu cầu người vận hành, cùng cách đã áp dụng cho Freeze Balance
ngày 2026-09-11): thay vì tải template thật + tự điền qua `openpyxl` (luôn gặp giới hạn HTTP 500
"Failed to upload evidence files" ở trên), `create_bulk()` giờ upload THẲNG 1 file Excel cố định
(mặc định `~/Downloads/filetest_Thu hồi hàng loạt.xlsx`, cấu hình qua env
`MONEY_RECOVERY_BULK_TEST_FILE`, người vận hành tự chuẩn bị sẵn data trong file) — bỏ hẳn bước
tải template/đọc cột/tự điền dữ liệu. Nghi ngờ cùng nguyên nhân đã xác nhận ở freeze-balance:
`openpyxl` re-save làm hỏng metadata/format nội bộ mà backend validate chặt. **Chưa verify sống
lại với cách upload mới** qua tab Regression test — xem docstring `create_bulk()` cho chi tiết
đầy đủ.

### C. Approve / Reject (đơn lẻ) — liên hệ với Freeze Balance


1. Chọn ticket đang chờ duyệt (theo đúng cấp phê duyệt hiện tại của user) → **Chấp nhận/Từ chối**.
2. Case **số tiền có thể thu hồi thực tế ≥ số tiền cần thu hồi**: hệ thống **thu hồi luôn**, không cần mở phong tỏa.
3. Case **số tiền có thể thu hồi thực tế < số tiền cần thu hồi**:
  - Hệ thống **mở toàn bộ phong tỏa** liên quan
  - **Thu hồi** đúng số tiền yêu cầu
  - Trước khi phong tỏa lại phần chênh lệch, hệ thống yêu cầu **confirm** (xác nhận) — verify bước confirm hiển thị đúng trước khi submit
  - **Phong tỏa lại phần chênh lệch** (Số dư ví − Số tiền thu hồi), loại **Phong tỏa âm**, **không gửi ZNS**, mô tả "Phong tỏa do ticket [ID ticket thu hồi]"
4. Case **recall thất bại** (kết quả ≠ `SUCCESS`): kỳ vọng hệ thống **tự động phong tỏa lại** lệnh gỡ phong tỏa trước đó (rollback an toàn) và ghi log history — cần verify kỹ đây là điểm rủi ro cao nếu rollback không đúng.
5. Sau mỗi bước duyệt → verify `recallProgress` được ghi đúng (approveBy, step, status, comment).

**Verify qua live-check thật (2026-09-03)** — dùng tài khoản test hiện tại (`trangtt2`, cùng SSO
CS Tool với các module khác), sau khi `create_request()` tạo 1 yêu cầu mới (status "Khởi tạo yêu
cầu", `current_approve_by: CREATOR`), vào tab **Phê duyệt → Danh sách cần phê duyệt** (URL
`.../cxm_regain_money_module/request-pending`) — trả về **"No data"** dù tài khoản vừa tạo yêu
cầu đó. Xác nhận: tài khoản test hiện tại chỉ có role CREATOR, KHÔNG có quyền phê duyệt yêu cầu
do chính nó tạo — cần 1 tài khoản có role phê duyệt (trưởng bộ phận trở lên) mới tự động hoá
được luồng này. Hiện KHÔNG có tài khoản như vậy — luồng Approve/Reject/Approve Bulk **chỉ có
checklist thủ công dưới đây, chưa tự động hoá**.


### D. Approve Bulk (danh sách cần phê duyệt hàng loạt)

1. Vào trang **"Danh sách cần phê duyệt"** (Phong toả & Thu hồi → Thu hồi → tab Phê duyệt) — gồm
   2 tab: "Danh sách cần phê duyệt" / "Danh sách đề nghị đóng yêu cầu thu hồi".
2. Filter theo **Mô tả chi tiết** (điều kiện LIKE), **Người tạo đề nghị**, **TicketID**, **User
   ID cần thu hồi**, **TransID**, **Ngày tạo đề nghị** (khoảng ngày) nếu cần thu hẹp danh sách.
3. Tick chọn các ticket cần xử lý → nút **"Xử lý"** chỉ enable khi có **≥ 2 ticket** được tick.
4. Test case **chọn toàn bộ trang** → hệ thống bắt buộc yêu cầu nhập **Bulk ID** trước khi xử lý
   — verify chỉ những ticket đúng Bulk ID đó được xử lý.
5. Test case xử lý gặp lỗi (ví dụ không mở/phong tỏa lại được) → kỳ vọng: **dừng xử lý các ticket
   tiếp theo trong batch** + bắn alert qua **MS Teams**.
6. Verify phân quyền: chỉ user đúng role/department mới thấy & xử lý được ticket ở đúng bước phê
   duyệt tương ứng — **verify thật (2026-09-03)**: tài khoản CREATOR không thấy ticket nào ở đây
   dù vừa tạo (xem ghi chú ở mục C).

**Chưa tự động hoá** — cần tài khoản có role phê duyệt phù hợp (xem ghi chú mục C).


### E. Filter / Export danh sách

1. Vào danh sách yêu cầu thu hồi → filter theo **Người tạo đề nghị**, **TicketID**, **User ID
   cần thu hồi**, **TransID**, **Số điện thoại cần thu hồi**, **Ngày tạo đề nghị** (khoảng ngày).
2. Bấm **Search** → verify kết quả khớp điều kiện filter.
3. Bấm **DOWNLOAD REPORT** → chọn định dạng (**Excel** hoặc **PDF**) trong dropdown mở ra →
   verify file tải về khớp đúng filter đang áp dụng.

**Verify qua browser automation thật (2026-09-04)** — xem
`browser_recovery.py::search_and_export()`, chạy qua TC-04 ở tab Regression test: filter theo
UserID, export file thật, verify file tải về không rỗng. Phát hiện thật khác giả định ban đầu:
nút **DOWNLOAD REPORT** không tải file ngay khi bấm — nó chỉ mở 1 dropdown chọn định dạng
(Excel/PDF), phải chọn tiếp "Excel" thì file mới thật sự tải về.


### Case cần lưu ý khi test


- Chọn đúng `RecallType` theo tình huống — nhầm loại có thể ảnh hưởng tới workflow phê duyệt và báo cáo.
- Luồng "thu hồi thiếu tiền" (số tiền thực tế < số tiền cần thu hồi) là luồng phức tạp nhất — cần test kỹ cả 2 nhánh (mở toàn bộ + phong tỏa lại phần chênh lệch).
- Rollback khi recall fail — đảm bảo không để user vừa mất tiền vừa không có phong tỏa bảo vệ.
- Approve bulk dừng đúng lúc khi gặp lỗi, không tiếp tục xử lý "âm thầm" các ticket sau khi đã có lỗi.
- Toàn bộ giao dịch hoàn tiền thực thi qua `owl-regain-middleware` cần chữ ký HMAC-SHA256 hợp lệ — test case chữ ký sai/hết hạn `reqDate` phải bị từ chối.
- Tab **Update Data** (2026-09-10, cùng cơ chế đã có trước đó cho "Thông tin tài khoản"/TPE) cho
  chọn TC-01 hoặc TC-02 (dropdown) để đổi UserId/Loại yêu cầu/Bộ phận/Số tiền thu hồi/**Nguồn
  tiền cần thu hồi** (TC-01) hoặc TransID (TC-02) mà tab Regression sẽ dùng khi bấm Run, không
  cần sửa code. Giá trị mặc định (hardcode) luôn còn nguyên; mỗi field có dropdown "Đã dùng
  trước đây…" để quay về bất cứ lúc nào. **Lưu ý khi đổi "Nguồn tiền cần thu hồi" sang "MMF"**:
  phải đồng thời đổi luôn "Loại yêu cầu" sang index 0 — 2 field override độc lập nhau ở tab này,
  không tự kiểm tra/tự đồng bộ cặp giá trị, chọn sai kết hợp sẽ treo/timeout khi Run thật (xem
  "Đính chính 2026-09-14" ở mục A). "Chứng từ đính kèm" KHÔNG có trong tab này — chưa có cách
  truyền đường dẫn file tuỳ chỉnh vào automation, vẫn chỉ hiển thị giá trị hiện tại (read-only).
  Không áp dụng cho TC-03/04 (bulk/filter) — các TC này vẫn dùng giá trị mặc định cứng như trước.


# Regression test

## Checklist regression — Thu hồi tiền (Recover Money)

Chạy lại khi có thay đổi ở `cxm-transaction`, `owl-regain-middleware` (kể cả thay đổi phục vụ riêng **Phong tỏa số dư** hoặc **TPE - Thông tin giao dịch**, vì cả 3 dùng chung `cxm-transaction`).

- **Tạo yêu cầu thu hồi đơn lẻ** (TC-01 — đã tự động hoá, pass thật): field bắt buộc/autofill (UserID nhận tiền, Nguồn tiền cần thu hồi mặc định "Ví") không đổi hành vi, ticket vẫn sinh đúng. **TC-02 (test hành vi TransID) — đã tự động hoá nhưng VẪN FAIL THẬT với TransID thật** (verify 2026-09-16): field "Diễn giải" auto-fill đúng và `userFrom` reset đã được sửa, nhưng submit vẫn bị chặn ở 1 lỗi khác chưa xác định được nguyên nhân (xem mục A, đoạn "Đính chính 2026-09-16").
- **Tạo yêu cầu thu hồi đơn lẻ theo từng Loại yêu cầu** (TC-16 → TC-25 — đã tự động hoá 2026-09-16): mỗi TC tạo 1 ticket thật ứng với 1 giá trị `RecallType` (1-10, xem bảng enum ở mục Tổng quan), verify ticket sinh đúng `RecallType` tương ứng qua `browser_recovery.py::create_request()`. Index dropdown thật đã xác nhận sống cho cả 10 loại — xem `MONEY_RECOVERY_TC_CONFIG` trong `app.py`. **9/10 pass thật** (TC-16/18/19/20/21/22/23/24/25 — response trả đúng `request_type` = `RecallType` kỳ vọng, không lẫn giữa TC-17 `RT_FROM_USER`=2 và TC-24 `RT_FROM_USER_MISTAKE`=9 dù text dropdown gần giống; TC-21 cần thêm tham số `issue_by` cho field "Phòng ban / Merchant / Bank gây lỗi" — đã sửa 2026-09-16, xem `create_request()` docstring). **1/10 fail thật, do hạn chế chưa xử lý của `create_request()`**: TC-17 (index 1) — field "User ID cần thu hồi" (`userFrom`) hiện DISABLED trên DOM thật cho riêng loại yêu cầu này, automation timeout khi cố điền. Đã thử live 2026-09-17 với 3 TransID thật khác nhau (260916000001645, 260819000000391, 260917000000253) để kiểm chứng giả thuyết "userFrom tự suy ra từ tra cứu TransID" — cả 3 đều bị CS Tool báo cùng 1 lỗi "Đây không phải giao dịch chuyển tiền. Không thu hồi được.", `userFrom` vẫn không được enable — nghi ngờ giới hạn/bug thật của CS Tool riêng cho RecallType này, chưa xác định được nguyên nhân gốc hay TransID hợp lệ nào cho lookup này. Xem comment "Verify thật"/"Đính chính 2026-09-16"/"Đính chính 2026-09-17" tại TC-17 trong `app.py` để biết chi tiết. **Lưu ý chi phí vận hành**: bấm "Run all" trên tab Regression test của feature này giờ tạo tới 9 ticket thu hồi tiền THẬT trên QC mỗi lần bấm (TC-16/18/19/20/21/22/23/24/25 tạo ticket thành công, cộng TC-01/TC-02 nếu cũng nằm trong lượt chạy) — riêng TC-17 sẽ luôn timeout (~30s) thay vì tạo được ticket, không phải lỗi tạm thời.
- **Luồng phê duyệt đa cấp**: thứ tự bước `INIT → ... → REGAIN_SUCCESSFUL/CLOSED` vẫn đúng; `recallProgress` vẫn ghi đủ `approveBy`/`step`/`status`/`comment` sau mỗi bước duyệt.
- **Case thu hồi thiếu tiền** (số tiền thực tế < số tiền cần thu hồi): vẫn mở toàn bộ phong tỏa → thu hồi đúng số tiền → phong tỏa lại phần chênh lệch (Phong tỏa âm, không gửi ZNS) — đây là luồng liên hệ trực tiếp với [[freeze_balance]], dễ vỡ nhất khi 1 trong 2 phía đổi logic.
- **Rollback khi recall fail**: kết quả ≠ `SUCCESS` vẫn tự động phong tỏa lại lệnh gỡ phong tỏa trước đó, không để user vừa mất tiền vừa không có phong tỏa bảo vệ.
- **Bulk approve**: gặp lỗi vẫn dừng đúng các ticket tiếp theo trong cùng batch + bắn alert MS Teams, không âm thầm tiếp tục xử lý sau lỗi.
- **Tạo yêu cầu hàng loạt (bulk)** (TC-03 — đã tự động hoá, hiện đang fail do bug backend HTTP 500 "Failed to upload evidence files" ở `bulk-requests:create`, không phải lỗi automation).
- **HMAC-SHA256** cho `owl-regain-middleware` (`create-order`, `submit-trans`...) vẫn bị từ chối đúng khi chữ ký sai/`reqDate` hết hạn — verify không bị nới lỏng khi thêm luồng gọi mới (ví dụ `compact-submit-regain-no-trans`).
- **Phân quyền theo cấp phê duyệt** (trưởng bộ phận → ... → CEO): user vẫn chỉ thấy/xử lý được đúng ticket ở bước phê duyệt tương ứng với role của mình.
- **Fraud log lên Risk Platform (Helios) + Freshdesk**: vẫn ghi note đúng ticket khi recall liên quan gian lận, không bị bỏ sót sau khi refactor.
- **Filter/Export** (TC-04 — đã tự động hoá): filter theo Người tạo đề nghị/TicketID/UserID/TransID/SĐT/ngày tạo và export (Excel/PDF) vẫn khớp đúng dữ liệu đang áp dụng.

# Nguồn tài liệu

- 📄 [Thu hồi tiền - Recover Money (API reference, space PQE)](https://confluence.zalopay.vn/pages/viewpage.action?pageId=339673156)
- 📄 [[Service] cxm-transaction](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524424)
- 📄 [[cxm-transaction] MySQL - cstool](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524436)
- 📄 [[Service] owl-regain-middleware](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333525005)
- 📄 [[CXM] Recall - Thu hồi (PRD)](https://confluence.zalopay.vn/pages/viewpage.action?pageId=285006196)