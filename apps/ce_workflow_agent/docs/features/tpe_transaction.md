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
PRD: <https://support.zalopay.vn/ce/master/v4/ce_loopup/tpe>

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

### Case cần lưu ý khi test

- Đảm bảo endpoint public (chat assistant) **chỉ trả về thông tin cần thiết** cho use case chatbot, không leak toàn bộ chi tiết giao dịch nhạy cảm (rủi ro bảo mật vì đây là endpoint không auth).
- Giao dịch Bundle/Multi-Bill dễ gây nhầm lẫn khi CS chưa phân biệt được GD chính vs GD con — test cả 2 chiều tra cứu (từ Bundle ra sub-transactions, và ngược lại từ sub-transaction ra Bundle gốc).
- Đối chiếu dữ liệu giữa TPE Trans Log (`pe-trans`) và Transaction History (TiDB, domain User) khi cả 2 cùng hiển thị 1 giao dịch — kiểm tra tính nhất quán nếu CS/QC có truy cập cả 2 nguồn.

# Regression test

## Checklist regression — TPE - Thông tin giao dịch

Chạy lại khi có thay đổi ở `cxm-transaction` (kể cả thay đổi phục vụ riêng **Thu hồi tiền** hoặc **Phong tỏa số dư**, vì cả 3 dùng chung service này).

- **Tra cứu 4 loại `InfoType`** (TransID/UserID/AppUser/AppTransID) vẫn trả đúng log giao dịch từ `pe-trans`; filter `start_time`/`end_time`/`pmc_id` vẫn đúng phạm vi.
- **Giao dịch Multi-Bill/Bundle**: tra cứu 2 chiều (từ Bundle ra giao dịch con qua `RefTransID`, và ngược lại) vẫn khớp đúng `bundle_trans_id` — không bị lệch sau khi đổi logic phân biệt AppID.
- **Bank Connector & log hoàn tiền**: `bank-connector/trans-log:read` và `refund-log:read` vẫn trả đúng danh mục tham chiếu (mã ngân hàng, loại giao dịch phụ, trạng thái...).
- **Endpoint public cho chatbot** (`/chat-assistant/trans-log/{info_type}/{info_values}/search:read`): vẫn **không yêu cầu Bearer token** như thiết kế, nhưng verify không vô tình trả thêm field nhạy cảm mới khi có thay đổi ở response chung với endpoint có auth.
- **Risk/Fraud**: gửi fraud log lên Helios + ghi note Freshdesk (`fraud-freshdesk:create`) vẫn hoạt động đúng; tra kết quả điều tra (`investigate:read`) vẫn trả đúng trạng thái.
- **Đối chiếu với Transaction History** (domain User, TiDB): dữ liệu vẫn nhất quán giữa 2 nguồn khi cùng hiển thị 1 giao dịch — kiểm tra lại nếu có thay đổi ở tầng đồng bộ dữ liệu.

# Nguồn tài liệu

- 📄 [TPE - Thông tin giao dịch (API reference, space PQE)](https://confluence.zalopay.vn/pages/viewpage.action?pageId=339673311)
- 📄 [[System] Transaction History](https://confluence.zalopay.vn/pages/viewpage.action?pageId=341458098)
- 📄 [[Guidelines] Kiểm tra giao dịch Multi-Bill trên CXM](https://confluence.zalopay.vn/pages/viewpage.action?pageId=278861155)
- 📄 [[Service] cxm-transaction](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524424)
