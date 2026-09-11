# TPE - Thông tin giao dịch

# Knowledge

## Tổng quan

**TPE - Thông tin giao dịch** là tính năng cho phép CS/OP **tra cứu chi tiết log giao dịch** từ **TPE (Transaction Processing Engine)** — nguồn dữ liệu giao dịch gốc của ZaloPay (PE Trans), phục vụ tra soát, hỗ trợ khách hàng, và điều tra gian lận.

Thuộc **System: CS Tool**
- Mục **#9 "Lịch sử giao dịch"**: giao dịch ngân hàng, thẻ, lỗi -16/-17, hoàn tiền, pending, **TPE**
- Mục **#11 "BC Thông tin giao dịch"**: tra cứu, update BC status

**TPE** = Transaction Processing Engine.

**Lưu ý phân biệt**: TPE Trans Log (qua `cxm-transaction`/`pe-trans`) là nguồn **dữ liệu giao dịch gốc cấp thấp** dùng cho CS tra soát chi tiết — khác với hệ thống **Transaction History** (domain User, hợp nhất lịch sử giao dịch Zalopay ↔ Zalo, phục vụ cả end-user xem trên app lẫn CSTool tra cứu nội bộ). Cả 2 đều liên quan tới "thông tin giao dịch" nhưng phục vụ mục đích và tầng dữ liệu khác nhau; `cxm-transaction` cũng có kết nối trực tiếp tới `transaction-history-api` nên 2 nguồn không hoàn toàn tách biệt ở tầng hạ tầng.

## Kiến trúc & Service liên quan

```
CS Agent / Chatbot
 └─ GET /trans-logs/search                  (cxm-transaction HTTP)
        ↓ gRPC SearchTransLogs (CXM Auth) / SearchTransactionDetail (public, cho chat-assistant)
 └─ cxm-transaction  ──────────────────────→ pe-trans (TPE — nguồn dữ liệu gốc)
                     ──────────────────────→ transaction-history-api (gRPC, lấy lịch sử giao dịch từ core)

 └─ POST /bank-connector/trans-log:read     → zasmigrator-logproxy (ZAS log proxy) — Bank Connector log
 └─ POST /bank-connector/refund-log:read    → log hoàn tiền

 └─ POST /risk/fraud:create                  → Risk Platform (Helios)
 └─ POST /risk/fraud-freshdesk:create        → ghi private note Freshdesk
 └─ GET  /risk/investigate:read              → kết quả điều tra (Helios)

 └─ GET /chat-assistant/trans-log/{info_type}/{info_values}/search:read   (public, không auth)
 └─ GET /cxm-transaction-chat-assistant/trans-log/{info_type}/{info_values}/search:read   (alias path cũ, cũng public)
```

### `cxm-transaction` (Service chính)

- **Vai trò**: gateway tra cứu thông tin giao dịch cho CXM Tool — cùng service backend với **Thu hồi tiền** và **Phong tỏa số dư** (xem [[money_recovery]]).
- **Trách nhiệm chính**: forward query xuống `pe-trans` (TPE) theo 4 loại `InfoType` (TransID/UserID/AppUser/AppTransID), tra cứu log Bank Connector + hoàn tiền, gửi/tra fraud log qua Risk Platform (Helios) + Freshdesk, expose endpoint public cho chatbot tra cứu hộ user. Cũng có kết nối upstream trực tiếp tới `transaction-history-api` (gRPC) để lấy lịch sử giao dịch từ core — nên nguồn dữ liệu này không hoàn toàn tách biệt với TPE Trans Log ở tầng hạ tầng dù mục đích sử dụng khác nhau (xem phần Tổng quan).

### Service phụ trợ khác

| Service | Vai trò trong luồng TPE |
|---|---|
| `pe-trans` (TPE) | Nguồn dữ liệu giao dịch gốc — trans status, thời gian, số tiền, kênh thanh toán |
| `zasmigrator-logproxy` (ZAS log proxy) | Backend thực sự đứng sau endpoint `/bank-connector/*` — log giao dịch/hoàn tiền qua kênh ngân hàng (không phải service riêng tên "bank-connector") |
| `risk-platform-helios` | Nhận fraud log, trả kết quả điều tra gian lận |
| Freshdesk | Ghi note ticket khi gửi fraud log |
| `chat-assistant` | Gọi endpoint public để tra cứu hộ user trong luồng chatbot |
| `transaction-history-api` | Lịch sử giao dịch từ core, gọi trực tiếp bởi `cxm-transaction` (gRPC) |

## API Endpoints

### `cxm-transaction` — TPE (base path `/v1/cxm/collection/api/cxm-transaction`, Bearer token trừ khi ghi chú khác)

| Method | Path | Chức năng | Auth |
|---|---|---|---|
| GET | `/trans-logs/search` | Tra cứu log giao dịch theo `InfoType` (TransID/UserID/AppUser/AppTransID), filter `start_time`/`end_time`/`pmc_id` | Bearer |
| POST | `/bank-connector/trans-log:read` | Tra cứu log giao dịch Bank Connector | Bearer |
| POST | `/bank-connector/refund-log:read` | Tra cứu log hoàn tiền | Bearer |
| POST | `/risk/fraud:create` | Gửi fraud log lên Risk Platform (Helios) | Bearer |
| POST | `/risk/fraud-freshdesk:create` | Ghi private note vào ticket Freshdesk | Bearer |
| GET | `/risk/investigate:read` | Tra cứu kết quả điều tra gian lận từ Helios | Bearer |
| GET | `/chat-assistant/trans-log/{info_type}/{info_values}/search:read` | Tra cứu giao dịch phục vụ chatbot | **None (public)** |
| GET | `/cxm-transaction-chat-assistant/trans-log/{info_type}/{info_values}/search:read` | Alias path cũ của endpoint trên | **None (public)** |

Ngoài ra còn 8 endpoint `GET .../bank-connector/{bank-code,bank-connector-code,sub-trans-type,trans-status,status,app-name,refund-status,payment-channel}:read` (Bearer) — trả danh mục tham chiếu dùng cho hiển thị.

**Lưu ý bảo mật**: endpoint chatbot (và alias path cũ) là các endpoint duy nhất trong nhóm không yêu cầu Bearer token — cần giới hạn đúng field trả về để tránh lộ thông tin nhạy cảm ngoài phạm vi cần thiết.

# Test

## Quy trình test/check qua CXM Tool

QC: <https://qc-support.zalopay.vn/ce/master/v4/ce_loopup/tpe>
STG: <https://stg-support.zalopay.vn/ce/master/v4/ce_loopup/tpe>

### A. Tra cứu giao dịch cơ bản

1. Vào tool TPE → search theo 1 trong 4 loại (`InfoType`): **TransID**, **UserID**, **AppUser**, **AppTransID**.
2. Verify trả về đúng log giao dịch từ PE Trans (trans status, thời gian, số tiền...).
3. Test filter theo khoảng thời gian (`start_time`/`end_time`) và `pmc_id` (kênh thanh toán) — verify kết quả đúng phạm vi lọc.

**Verify qua browser automation thật (2026-07-31)** — xem `browser_tpe.py`, chạy qua nút
"▶ Run thật" ở tab Regression test, **pass ngay lần đầu tiên**. Dropdown "Loại thông tin" thật
có **9 option** (nhiều hơn 4 `InfoType` ghi ở trên): TransID, UserID, AppUser, AppTransID,
Phone number, RefTransID, Phone (Cổng), Email (Cổng), Description. Bug thật gặp lúc dò DOM
(không phải lúc chạy): dropdown này KHÔNG có id ổn định — antd tự sinh `rc_select_N` (N đổi
theo số Select đã mount trước đó trên trang), phải click qua `.ant-form-item-row` chứa đúng
label "Loại thông tin" rồi tìm `.ant-select-selector` bên trong, không dùng id trực tiếp như
Freeze Balance/Money Recovery. Hành động ĐỌC thuần, không có side effect.

**Phát hiện thật khác doc (2026-07-31, TC-02)**: tra theo **TransID** (khác UserID ở TC-01) vẫn
trả về đúng bảng kết quả, nhưng cột tương ứng trong bảng có tên hiển thị **"Mã giao dịch"**
(không phải nhãn "TransID" như trên dropdown chọn `InfoType`) — verify TransID lấy từ cột này
của kết quả TC-01, tra lại đúng ra 1 dòng khớp cùng giao dịch.

**Verify thật thêm 4 loại (2026-08-18, TC-03/04/05/09)** — chiến lược: tra theo **Phone number**
trước (SĐT `0332154460`, KHÔNG phải SĐT của `OUTAPP_TICKET_TEST_USER_ID` — ra đúng 1 account
THẬT khác, userID `220413788002541`), rồi lấy các cột của chính giao dịch đó làm giá trị tra
cứu cho các Loại thông tin còn lại (đối chiếu ngược, giống cách TC-02 lấy TransID từ TC-01):

- **AppTransID** ↔ cột **"Mã đơn hàng"** (bảng kết quả KHÔNG có cột riêng tên "AppTransID") — tra
  lại đúng ra 1 dòng khớp.
- **Description** ↔ cột **"Ghi chú"** — tra lại đúng ra 1 dòng khớp.
- **AppUser** ↔ cột **"App User"** — search hoạt động đúng, nhưng giá trị `"demo"` lấy từ cột
  này là giá trị **DÙNG CHUNG** cho rất nhiều giao dịch merchant demo của **nhiều account khác
  nhau** (trả về 20 dòng thay vì 1) — không phải bug, chỉ là giá trị mẫu này không định danh
  duy nhất 1 giao dịch cụ thể.

**RefTransID có giá trị thật (2026-09-10)**: `260907000000662`, lấy từ cột "RefTransID" của giao
dịch TC-05 — đính chính: ghi chú trước đó nói giao dịch SĐT test (TC-05) không có RefTransID hợp
lệ là **SAI**, đã xác nhận lại giao dịch này CÓ RefTransID hợp lệ. Cùng nguồn dữ liệu với
AppTransID/AppUser/Description (đối chiếu cột tương ứng của giao dịch TC-05, giống cách TC-02
lấy TransID từ TC-01).

**TC-06 cần chọn đúng khoảng thời gian filter (2026-09-11)**: giao dịch RefTransID `260907000000662`
thực hiện đúng ngày **07/09/2026** — filter thời gian mặc định của trang KHÔNG phủ đúng ngày này,
search sẽ ra "không tìm thấy giao dịch" nếu bỏ qua bước chọn ngày filter = 07/09/2026 - 07/09/2026
(dù `search_value` đúng). Automation (`search_transactions()`'s `date_from`/`date_to` params,
xem `browser_tpe.py`) đã được sửa để tự chọn đúng khoảng thời gian này khi chạy TC-06 — **CHƯA
verify sống** cách chọn ngày trên picker thật, cần chạy thật 1 lần để xác nhận. Ngày này giờ có
thể sửa qua tab Update Data (field "date") nếu RefTransID mặc định đổi sang giao dịch khác trong
tương lai.

**TC-06 verify thêm bước 'Detail' ở cột RefTransID (2026-09-11)**: sau khi search ra kết quả, tự
động bấm "Detail" ở cột RefTransID của dòng đầu, đọc field "TransID" trong modal hiện ra, đối
chiếu với chính RefTransID đã search (`260907000000662`) — 2 giá trị này phải khớp nhau
(`search_transactions()`'s `verify_ref_detail` param, `browser_tpe.py`).

**Đính chính sau 2 lần verify sống (2026-09-11)**: giả định lần 1 (antd Descriptions, đọc theo
class `ant-descriptions-item-container`) và giả định lần 2 ("1 `<td>` gộp chung label+value dạng
'TransID: 260907000000662'") đều **SAI** — cả 2 lần đều trả về `detail_trans_id=None`. Đã đọc
`outerHTML` thật của cả modal (`.ant-modal-content`) để xác nhận cấu trúc chính xác: modal LÀ
antd Descriptions, nhưng label/value là 2 ô SIBLING `<th class="ant-descriptions-item-label">`/
`<td class="ant-descriptions-item-content">` ngay trong cùng 1 `<tr class="ant-descriptions-row">`
— không có div bọc `.ant-descriptions-item-container`, và label/value KHÔNG gộp chung 1 ô. Cũng
phát hiện thêm: nút "OK" của modal tồn tại trong DOM nhưng bị ẩn (`style="display:none"`), phải
đóng modal bằng icon "X" (`.ant-modal-close`) thay vì tìm nút OK/Cancel theo text. Modal có thêm
1 nút toggle "JSON" (chưa dùng — automation chỉ đọc view Descriptions mặc định). Đã sửa
`search_transactions()` theo đúng cấu trúc này — **vẫn cần chạy lại thật 1 lần nữa để xác nhận.**

**Phone (Cổng)/Email (Cổng) đã bỏ khỏi checklist tự động** (2026-09-10, không cần dùng) — 2 loại
thông tin này không khớp cột nào có sẵn trong bảng kết quả đã thấy, chưa tìm được cách lấy giá
trị test. Vẫn là 2 option thật trên dropdown "Loại thông tin", QC có thể tự test tay nếu cần.

### B. Kiểm tra giao dịch Multi-Bill (guideline có sẵn)

**Trường hợp 1 — Có thông tin giao dịch Bundle (giao dịch chính):**

1. Dùng **TransID của giao dịch Bundle** → search theo loại **TransID** như giao dịch bình thường.
2. Phân biệt GD Bundle qua **List AppID** riêng (không phải AppID giao dịch thường).
3. Để xem các **giao dịch con**: dùng TransID của GD Bundle → search theo loại **RefTransID**.
   - GD con có **Kênh thanh toán = 55 (Multi Bill)**.
   - Bấm **Detail ở cột RefTransID** → hiển thị `bundle_trans_id` (TransID của giao dịch gốc) để đối chiếu ngược lại.

**Trường hợp 2 — Có thông tin giao dịch con:**

1. Dùng **TransID của giao dịch con** → search theo loại **TransID** như giao dịch bình thường.
2. Bấm **Detail ở cột RefTransID** → hiển thị `bundle_trans_id` → verify đúng trỏ về giao dịch Bundle gốc.

### C. Bank Connector

1. Tra cứu log giao dịch Bank Connector (`/bank-connector/trans-log:read`) và log hoàn tiền (`/refund-log:read`).
2. Verify danh mục tham chiếu hiển thị đúng: mã ngân hàng, mã BC, loại giao dịch phụ, trạng thái giao dịch, tên ứng dụng, trạng thái hoàn tiền, kênh thanh toán.

### D. Risk / Điều tra gian lận

1. Gửi fraud log lên Risk Platform (Helios) từ 1 giao dịch nghi ngờ.
2. Verify note được ghi vào ticket Freshdesk tương ứng (`/risk/fraud-freshdesk:create`).
3. Tra cứu **kết quả điều tra** (`/risk/investigate:read`) → verify trả đúng trạng thái điều tra từ Helios.

### E. Chat assistant (không cần auth)

1. Gọi endpoint public `/chat-assistant/trans-log/{info_type}/{info_values}/search:read` (mô phỏng chatbot tra cứu hộ user).
2. Verify trả đúng chi tiết giao dịch mà **không cần Bearer token** — đây là endpoint public duy nhất trong nhóm, cần test kỹ để đảm bảo **không lộ thông tin nhạy cảm** ngoài phạm vi cần thiết cho chatbot.

### F. Xuất kết quả tra cứu ra PDF/Excel

1. Tra cứu giao dịch theo UserID như mục A (chọn Loại thông tin = UserID, điền UserID, bấm "Tìm kiếm").
2. Trên bảng kết quả, bấm nút **"Xuất PDF"** hoặc **"Xuất Excel"** để tải file kết quả tra cứu về.
3. Mở file vừa tải, so sánh với bảng kết quả đang hiển thị trên UI: số dòng dữ liệu, cột UserID, và cột Trạng thái của dòng đầu tiên phải khớp nhau.
4. Lưu ý: nếu tổng số giao dịch của account nhiều hơn số dòng hiển thị trên 1 trang UI, file xuất ra có thể có **nhiều dòng hơn** UI (file chứa toàn bộ kết quả, không phân trang) — đây là hành vi đúng, không phải lỗi.

### Case cần lưu ý khi test

- Đảm bảo endpoint public (chat assistant) **chỉ trả về thông tin cần thiết** cho use case chatbot, không leak toàn bộ chi tiết giao dịch nhạy cảm (rủi ro bảo mật vì đây là endpoint không auth).
- Giao dịch Bundle/Multi-Bill dễ gây nhầm lẫn khi CS chưa phân biệt được GD chính vs GD con — test cả 2 chiều tra cứu (từ Bundle ra sub-transactions, và ngược lại từ sub-transaction ra Bundle gốc).
- Đối chiếu dữ liệu giữa TPE Trans Log (`pe-trans`) và Transaction History (TiDB, domain User) khi cả 2 cùng hiển thị 1 giao dịch — kiểm tra tính nhất quán nếu CS/QC có truy cập cả 2 nguồn.
- Tab **Update Data** (2026-09-10, cùng cơ chế đã có trước đó cho "Thông tin tài khoản") cho chọn 1 testcase (dropdown) để đổi UserId (TC-01) hoặc giá trị tra cứu (TC-02/03/04/05/06/09) mà tab Regression sẽ dùng khi bấm Run, không cần sửa code. Giá trị mặc định (hardcode) luôn còn nguyên; mỗi field có dropdown "Đã dùng trước đây…" liệt kê các giá trị đã từng lưu + option "(mặc định)" để quay về bất cứ lúc nào. "Loại thông tin" (InfoType) không nằm trong tab này — giá trị đó cố định theo từng TC (là thứ xác định TC đó test gì), không phải data vận hành có thể đổi.

# Regression test

## Checklist regression — TPE - Thông tin giao dịch

Chạy lại khi có thay đổi ở `cxm-transaction` (kể cả thay đổi phục vụ riêng **Thu hồi tiền** hoặc **Phong tỏa số dư**, vì cả 3 dùng chung service này).

- **Tra cứu 4 loại `InfoType`** (TransID/UserID/AppUser/AppTransID) vẫn trả đúng log giao dịch từ `pe-trans`; filter `start_time`/`end_time`/`pmc_id` vẫn đúng phạm vi.
- **Giao dịch Multi-Bill/Bundle**: tra cứu 2 chiều (từ Bundle ra giao dịch con qua `RefTransID`, và ngược lại) vẫn khớp đúng `bundle_trans_id` — không bị lệch sau khi đổi logic phân biệt AppID.
- **Bank Connector & log hoàn tiền**: `bank-connector/trans-log:read` và `refund-log:read` vẫn trả đúng danh mục tham chiếu (mã ngân hàng, loại giao dịch phụ, trạng thái...).
- **Endpoint public cho chatbot** (`/chat-assistant/trans-log/{info_type}/{info_values}/search:read`): vẫn **không yêu cầu Bearer token** như thiết kế, nhưng verify không vô tình trả thêm field nhạy cảm mới khi có thay đổi ở response chung với endpoint có auth.
- **Risk/Fraud**: gửi fraud log lên Helios + ghi note Freshdesk (`fraud-freshdesk:create`) vẫn hoạt động đúng; tra kết quả điều tra (`investigate:read`) vẫn trả đúng trạng thái.
- **Đối chiếu với Transaction History** (domain User, TiDB): dữ liệu vẫn nhất quán giữa 2 nguồn khi cùng hiển thị 1 giao dịch — kiểm tra lại nếu có thay đổi ở tầng đồng bộ dữ liệu.
- **Xuất file (TC-10/TC-11)**: TC-10 xuất PDF, TC-11 xuất Excel — verify số dòng và dữ liệu dòng
  đầu (UserID, Trạng thái) khớp giữa UI và file đã xuất. So sánh Excel là exact-match (đọc cấu
  trúc bảng thật qua openpyxl); so sánh PDF là substring-match (kiểm tra giá trị UI có xuất hiện
  trong text trích từ PDF hay không, khoan dung hơn vì PDF có thể không phải bảng thật).

  **Đính chính sau lần verify sống đầu tiên (2026-09-11)**: 2 phát hiện thật khác giả định ban
  đầu. (1) Nút "Xuất PDF"/"Xuất Excel" nằm cạnh nút "Tìm kiếm", có icon + chữ, bị **disable** cho
  tới khi có kết quả search — locator ban đầu `get_by_role("button", name=..., exact=True)`
  timeout 30s (0 phần tử khớp) dù nút tồn tại (nghi do icon ảnh hưởng cách tính accessible name),
  đã đổi sang `page.locator("button", has_text=...)` + chờ tường minh nút enabled trước khi
  click. (2) Bấm "Xuất PDF" **KHÔNG tải file trực tiếp** — mở 1 TAB MỚI để preview PDF (khác hẳn
  Excel, vẫn tải file bình thường) — đã sửa để chờ tab mới mở, lấy URL PDF từ tab đó, rồi tải lại
  bằng request có cùng session thay vì chờ `expect_download()` (sẽ không bao giờ xảy ra với PDF).
  **Đính chính lần 2 (2026-09-11)**: sau khi sửa 2 điểm trên, cả TC-10 lẫn TC-11 vẫn fail ở step
  3 (verify_match) — nguyên nhân: bảng kết quả search vẫn đang load thêm dòng ngay sau khi dòng
  đầu hiện ra (chờ cố định 500ms là chưa đủ), nên `total_rows`/dữ liệu dòng đầu đọc từ UI bị lệch
  so với file export (phía server, luôn đầy đủ, không bị giới hạn UI) — người vận hành mô tả là
  "loading hơi chậm, cần chờ chạy cho xong rồi mới đối chiếu". Đã sửa `_tpe_search_ui_data()` để
  poll số dòng tới khi ổn định (2 lần đọc liên tiếp giống nhau) thay vì chờ cố định. Riêng PDF
  còn thêm: file có thể vẫn đang được server sinh ra ngay khi tab preview vừa load xong — đã sửa
  để thử tải lại tối đa 5 lần nếu response chưa phải PDF thật (kiểm tra magic bytes `%PDF`).

  **Đính chính lần 3 (2026-09-11)**: sau khi sửa lần 2, số dòng và UserID đã khớp cho cả 2 TC,
  nhưng verify_match vẫn fail — 2 vấn đề khác nhau. **TC-10 (PDF)**: UI hiển thị Trạng thái dạng
  "1 - SUCCESS" (ghép code + label), nhưng PDF chỉ chứa "SUCCESS" (không có phần code) — so
  khớp nguyên văn chuỗi ghép luôn fail dù ý nghĩa giống nhau. **TC-11 (Excel)**: header cột UserID
  thật là "Mã Định Danh(UserID)" (không phải "UserID" trơn — vẫn khớp được vì có chứa "UserID"
  dạng substring), nhưng file có NHIỀU dòng hơn UI (xem đính chính lần 1) nên **dòng đầu tiên
  trong file KHÔNG chắc là cùng giao dịch với dòng đầu UI** — so sánh cứng theo vị trí dòng đầu
  là sai cách tiếp cận. Đã sửa: (1) thêm `_tpe_status_label()` tách phần "label" khỏi chuỗi
  "code - label" để so khớp khoan dung hơn (áp dụng cho cả PDF và Excel); (2)
  `search_and_export_excel()` giờ trả về TOÀN BỘ các dòng data (`file_rows`, không chỉ dòng đầu),
  `_tpe_excel_export_steps()` tự tìm đúng dòng có UserID khớp trong toàn bộ file thay vì giả định
  dòng đầu.

  **Đính chính lần 4 (2026-09-11)**: sau lần sửa 3, số dòng + UserID đã khớp cho cả 2 TC, nhưng
  Trạng thái vẫn fail — hoá ra `_tpe_status_label()` (tách "SUCCESS" khỏi "1 - SUCCESS") vẫn
  không đủ, vì file export **KHÔNG dùng lại label tiếng Anh "SUCCESS" của UI** — dùng hẳn cụm
  tiếng Việt riêng ("Giao dịch thành công"/"Giao dịch thất bại"/"Mã lỗi khác", theo mô tả người
  vận hành). Đã thêm `_TPE_STATUS_PDF_TRANSLATIONS` (map label tiếng Anh phổ biến →
  cụm tiếng Việt tương ứng, dùng `_tpe_status_match_variants()` để so khớp với CẢ 2 dạng — label
  gốc lẫn bản dịch) cho cả PDF và Excel. **GIẢ ĐỊNH dựa trên duy nhất 1 ví dụ quan sát được** —
  có thể còn thiếu case khác (VD "PENDING"), cần bổ sung nếu gặp khi verify sống tiếp.

  **Đính chính lần 5 (2026-09-11), người vận hành xác nhận thêm**: bảng PDF trích qua
  `extract_table()` có **3 dòng đầu là header/text phụ** (VD chú thích liệt kê các giá trị
  Trạng thái có thể có, "Giao dịch thành công / Giao dịch thất bại / Mã lỗi khác") — data thật
  bắt đầu từ dòng thứ 4 trở đi. So khớp bằng substring trên TOÀN BỘ text PDF (cách cũ) có nguy cơ
  khớp nhầm với đúng những cụm trong phần text phụ này dù không thuộc dòng giao dịch đang verify.
  Đã sửa `search_and_export_pdf()` để bỏ 3 dòng đầu, trả về `file_rows` (data thật, dạng list các
  dòng) — `_tpe_pdf_export_steps()` giờ ưu tiên so khớp THEO TỪNG DÒNG (tìm đúng dòng có UserID
  khớp, giống hệt cách Excel đã làm), chỉ fallback về substring toàn text khi không trích được
  bảng nào. **Vẫn cần chạy lại thật 1 lần nữa để xác nhận các sửa này hoạt động đúng** (xem ghi
  chú trong `browser_tpe.py`'s `search_and_export_pdf()`/`search_and_export_excel()`/
  `_tpe_search_ui_data()` và `app.py`'s `_tpe_status_label()`/`_tpe_status_match_variants()`/
  `_tpe_pdf_export_steps()`/`_tpe_excel_export_steps()`).

# Nguồn tài liệu

- 📄 [TPE - Thông tin giao dịch (API reference, space PQE)](https://confluence.zalopay.vn/pages/viewpage.action?pageId=339673311)
- 📄 [[System] Transaction History](https://confluence.zalopay.vn/pages/viewpage.action?pageId=341458098)
- 📄 [[Guidelines] Kiểm tra giao dịch Multi-Bill trên CXM](https://confluence.zalopay.vn/pages/viewpage.action?pageId=278861155)
- 📄 [[Service] cxm-transaction](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524424)
