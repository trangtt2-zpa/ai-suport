# TPE - Thông tin giao dịch

# Knowledge

## Tổng quan

**TPE - Thông tin giao dịch** là tính năng cho phép CS/OP **tra cứu chi tiết log giao dịch** từ **TPE (Transaction Processing Engine)** — nguồn dữ liệu giao dịch gốc của ZaloPay (PE Trans), phục vụ tra soát, hỗ trợ khách hàng, và điều tra gian lận.

Thuộc **System: CS Tool**
- Mục **#9 "Lịch sử giao dịch"**: giao dịch ngân hàng, thẻ, lỗi -16/-17, hoàn tiền, pending, **TPE**
- Mục **#11 "BC Thông tin giao dịch"**: tra cứu, update BC status

**TPE** = Transaction Processing Engine.

**Lưu ý phân biệt**: TPE Trans Log (qua `cxm-transaction`/`pe-trans`) là nguồn **dữ liệu giao dịch gốc cấp thấp** dùng cho CS tra soát chi tiết — khác với hệ thống **Transaction History** (domain User, hợp nhất lịch sử giao dịch Zalopay ↔ Zalo cho end user xem trên app). Cả 2 đều liên quan tới "thông tin giao dịch" nhưng phục vụ mục đích và tầng dữ liệu khác nhau.

## Kiến trúc & Service liên quan

```
CS Agent / Chatbot
 └─ GET /tpe/trans-log:read                 (cxm-transaction HTTP)
        ↓ gRPC QueryTransLog
 └─ cxm-transaction  ──────────────────────→ pe-trans (TPE — nguồn dữ liệu gốc)

 └─ GET /bank-connector/trans-log:read      → Bank Connector log
 └─ GET /refund-log:read                    → log hoàn tiền

 └─ POST /risk/fraud-freshdesk:create        → Risk Platform (Helios) + Freshdesk
 └─ GET  /risk/investigate:read              → kết quả điều tra (Helios)

 └─ GET /chat-assistant/trans-log/{info_type}/{info_values}/search:read   (public, không auth)
```

### `cxm-transaction` (Service chính)

- **Vai trò**: gateway tra cứu thông tin giao dịch cho CXM Tool — cùng service backend với **Thu hồi tiền** và **Phong tỏa số dư** (xem [[money_recovery]]).
- **Trách nhiệm chính**: forward query xuống `pe-trans` (TPE) theo 4 loại `InfoType` (TransID/UserID/AppUser/AppTransID), tra cứu log Bank Connector + hoàn tiền, gửi/tra fraud log qua Risk Platform (Helios) + Freshdesk, expose endpoint public cho chatbot tra cứu hộ user.

### Service phụ trợ khác

| Service | Vai trò trong luồng TPE |
|---|---|
| `pe-trans` (TPE) | Nguồn dữ liệu giao dịch gốc — trans status, thời gian, số tiền, kênh thanh toán |
| `bank-connector` | Log giao dịch/hoàn tiền qua kênh ngân hàng |
| `risk-platform-helios` | Nhận fraud log, trả kết quả điều tra gian lận |
| Freshdesk | Ghi note ticket khi gửi fraud log |
| `chat-assistant` | Gọi endpoint public để tra cứu hộ user trong luồng chatbot |

## API Endpoints

### `cxm-transaction` — TPE (base path `/v1/cxm/collection/api/cxm-transaction/tpe`, Bearer token trừ khi ghi chú khác)

| Method | Path | Chức năng | Auth |
|---|---|---|---|
| GET | `/trans-log:read` | Tra cứu log giao dịch theo `InfoType` (TransID/UserID/AppUser/AppTransID), filter `start_time`/`end_time`/`pmc_id` | Bearer |
| GET | `/bank-connector/trans-log:read` | Tra cứu log giao dịch Bank Connector | Bearer |
| GET | `/refund-log:read` | Tra cứu log hoàn tiền | Bearer |
| POST | `/risk/fraud-freshdesk:create` | Gửi fraud log lên Risk Platform (Helios) + ghi note Freshdesk | Bearer |
| GET | `/risk/investigate:read` | Tra cứu kết quả điều tra gian lận từ Helios | Bearer |
| GET | `/chat-assistant/trans-log/{info_type}/{info_values}/search:read` | Tra cứu giao dịch phục vụ chatbot | **None (public)** |

**Lưu ý bảo mật**: endpoint chatbot là endpoint duy nhất trong nhóm không yêu cầu Bearer token — cần giới hạn đúng field trả về để tránh lộ thông tin nhạy cảm ngoài phạm vi cần thiết.

# Test

## Quy trình test/check qua CXM Tool

QC: <https://qc-support.zalopay.vn/ce/master/v4/ce_loopup/tpe>
STG: <https://stg-support.zalopay.vn/ce/master/v4/ce_loopup/tpe>
PRD: <https://support.zalopay.vn/ce/master/v4/ce_loopup/tpe>

### A. Tra cứu giao dịch cơ bản

1. Vào tool TPE → search theo 1 trong 4 loại (`InfoType`): **TransID**, **UserID**, **AppUser**, **AppTransID**.
2. Verify trả về đúng log giao dịch từ PE Trans (trans status, thời gian, số tiền...).
3. Test filter theo khoảng thời gian (`start_time`/`end_time`) và `pmc_id` (kênh thanh toán) — verify kết quả đúng phạm vi lọc.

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

# Nguồn tài liệu

- 📄 [TPE - Thông tin giao dịch (API reference, space PQE)](https://confluence.zalopay.vn/pages/viewpage.action?pageId=339673311)
- 📄 [[System] Transaction History](https://confluence.zalopay.vn/pages/viewpage.action?pageId=341458098)
- 📄 [[Guidelines] Kiểm tra giao dịch Multi-Bill trên CXM](https://confluence.zalopay.vn/pages/viewpage.action?pageId=278861155)
- 📄 [[Service] cxm-transaction](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524424)
