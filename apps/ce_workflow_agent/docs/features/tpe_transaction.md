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

**Màn hình:** Thông tin giao dịch › TPE - Thông tin giao dịch · QC: <https://qc-support.zalopay.vn/ce/master/v4/ce_loopup/tpe>
**Cần chuẩn bị:** Tài khoản CS có quyền xem TPE và đánh dấu gian lận (vd trangtt2); dùng user/giao dịch có sẵn trên QC, đổi qua tab "Update Data" nếu cần giá trị khác.

### A. Tra cứu giao dịch theo loại thông tin

1. Chọn "Loại thông tin" (mặc định "TransID", có 9 lựa chọn: TransID, UserID, AppUser, AppTransID, Phone number, RefTransID, Phone (Cổng), Email (Cổng), Description).
2. Nhập giá trị cần tra vào ô "Thông tin" (vd TransID "260730000001405").
3. Với UserID/AppUser/Phone number/RefTransID/Description, chỉnh lại "Từ ngày"/"Đến ngày" cho đúng khoảng có giao dịch — mặc định chỉ lọc ~30 ngày gần nhất; riêng TransID/AppTransID không bị lọc theo ngày.
4. Bấm "Tìm kiếm".
5. Để trống ô "Thông tin" rồi bấm "Tìm kiếm" để kiểm tra validate bắt buộc.

**Kết quả đúng:**

- Bảng kết quả đúng giao dịch đã tra; đối chiếu đúng cột: TransID → cột "Mã giao dịch", AppTransID → "Mã đơn hàng", Description → "Ghi chú", AppUser → "App User".
- Bỏ trống ô "Thông tin": hiện cảnh báo "Vui lòng nhập thông tin", không gửi tra cứu.

### B. Lọc theo thời gian và bộ lọc phụ

1. Với loại thông tin có bộ lọc thêm (UserID/AppUser/Phone number/RefTransID/Description), chọn "AppId" và "Kênh thanh toán" (multi-select, mặc định "Tất cả").
2. Chọn "Trạng thái" nếu cần thu hẹp kết quả (vd "Giao dịch thành công").
3. Chọn lại "Từ ngày"/"Đến ngày" đúng khoảng cần xem (không nên chọn khoảng quá rộng, xem Lưu ý).
4. Bấm "Tìm kiếm".

**Kết quả đúng:**

- Kết quả chỉ còn giao dịch khớp đúng AppId/Kênh thanh toán/Trạng thái/khoảng ngày đã chọn.

### C. Xem chi tiết giao dịch

1. Từ bảng kết quả, bấm "Detail" ở cột cần xem (RefTransId, Trạng thái đối tác, Embed data, Auth Info, hoặc Trạng thái hệ thống).
2. Đọc các field hiện trong modal.
3. Đóng modal bằng icon "X" (nút OK trong modal bị ẩn, không dùng được).

**Kết quả đúng:**

- Modal hiện đúng field và giá trị khớp dữ liệu của giao dịch đang xem.

### D. Tra cứu giao dịch Multi-Bill/Bundle

1. Có TransID giao dịch Bundle: chọn "TransID", nhập TransID Bundle, bấm "Tìm kiếm".
2. Để xem các giao dịch con: chọn "RefTransID", nhập lại TransID Bundle vừa tra, bấm "Tìm kiếm".
3. Bấm "Detail" ở cột RefTransId của 1 dòng con, verify field tương ứng trong modal khớp đúng TransID Bundle.
4. Chiều ngược lại: có TransID giao dịch con, chọn "TransID", nhập giá trị, bấm "Detail" ở cột RefTransId để verify trỏ đúng về Bundle gốc.

**Kết quả đúng:**

- Các giao dịch con hiện đúng Kênh thanh toán "55-Multi Bill".
- Modal RefTransId khớp đúng 2 chiều giữa giao dịch Bundle và giao dịch con.

### E. Đánh dấu giao dịch gian lận

1. Tra cứu theo TransID, UserID hoặc Phone number (nút "Đánh dấu giao dịch gian lận" chỉ hiện với 3 loại này).
2. Tick chọn dòng giao dịch cần đánh dấu (dòng TransID tick sẵn; UserID/Phone number phải tick tay).
3. Bấm "Đánh dấu giao dịch gian lận", điền các field bắt buộc trong modal: "Khách hàng", lựa chọn thừa nhận/mất tiền tương ứng, "Tình huống gian lận", "Scheme", "Ticket ID".
4. Kiểm tra "Label" tự suy ra đúng theo lựa chọn ở trên (field này không sửa được).
5. Bấm "Tạo thông tin".

**Kết quả đúng:**

- Tạo thành công: ghi được private note vào Freshdesk và gửi thông tin sang Risk (Helios); nếu Freshdesk lỗi thì hiện lỗi và giữ nguyên dữ liệu đã nhập trong modal.
- Thiếu field bắt buộc: không tạo được, có cảnh báo tương ứng.

### F. Xuất kết quả ra PDF/Excel

1. Tra cứu ra ít nhất 1 kết quả (vd theo UserID).
2. Bấm "Xuất PDF" hoặc "Xuất Excel" (chỉ bấm được sau khi có kết quả).
3. Với "Xuất PDF": verify mở tab mới để xem trước, không tải file trực tiếp.
4. Với "Xuất Excel": verify tải file về máy.
5. Mở file, verify có dữ liệu, khớp loại tra cứu đã chọn.

**Kết quả đúng:**

- Nút xuất bị khoá lại nếu lần tra tiếp theo không có kết quả.
- File xuất không rỗng; có thể nhiều dòng hơn bảng trên UI vì file chứa toàn bộ kết quả, không phân trang.

### Lưu ý khi test

- Khoảng ngày mặc định chỉ ~30 ngày gần nhất; các loại thông tin có bộ lọc ngày (trừ TransID/AppTransID) cần tự chỉnh đúng khoảng, nếu không sẽ ra kết quả rỗng mà không có cảnh báo rõ ràng.
- Chọn khoảng ngày quá rộng (trên khoảng 90 ngày) có thể âm thầm trả về rỗng dù trong khoảng đó thực sự có giao dịch — không vội kết luận user không có giao dịch.
- Giá trị không tồn tại hoặc đúng nhưng sai khoảng ngày: hiện tại không có thông báo rõ ràng, màn hình chỉ quay về form trống — dễ nhầm với lỗi hệ thống.
- AppUser là định danh phía merchant dùng chung cho nhiều user — tra theo AppUser có thể trả về nhiều user khác nhau, không phải lỗi.
- Nút "Đánh dấu giao dịch gian lận" chỉ hiện với 3 loại thông tin: TransID, UserID, Phone number.
- Đối chiếu dữ liệu với Transaction History (domain User) khi cả 2 cùng hiển thị 1 giao dịch, nếu có truy cập cả 2 nguồn.

# Regression test

## Checklist regression — TPE - Thông tin giao dịch

Chạy lại khi có thay đổi ở `cxm-transaction` (kể cả thay đổi phục vụ riêng **Thu hồi tiền** hoặc **Phong tỏa số dư**, vì cả 3 dùng chung service này).

- **Tra cứu 4 loại `InfoType`** (TransID/UserID/AppUser/AppTransID) vẫn trả đúng log giao dịch từ `pe-trans`; filter `start_time`/`end_time`/`pmc_id` vẫn đúng phạm vi.
- **Giao dịch Multi-Bill/Bundle**: tra cứu 2 chiều (từ Bundle ra giao dịch con qua `RefTransID`, và ngược lại) vẫn khớp đúng `bundle_trans_id` — không bị lệch sau khi đổi logic phân biệt AppID.
- **Bank Connector & log hoàn tiền**: `bank-connector/trans-log:read` và `refund-log:read` vẫn trả đúng danh mục tham chiếu (mã ngân hàng, loại giao dịch phụ, trạng thái...).
- **Endpoint public cho chatbot** (`/chat-assistant/trans-log/{info_type}/{info_values}/search:read`): vẫn **không yêu cầu Bearer token** như thiết kế, nhưng verify không vô tình trả thêm field nhạy cảm mới khi có thay đổi ở response chung với endpoint có auth.
- **Risk/Fraud**: gửi fraud log lên Helios + ghi note Freshdesk (`fraud-freshdesk:create`) vẫn hoạt động đúng; tra kết quả điều tra (`investigate:read`) vẫn trả đúng trạng thái.
- **Đối chiếu với Transaction History** (domain User, TiDB): dữ liệu vẫn nhất quán giữa 2 nguồn khi cùng hiển thị 1 giao dịch — kiểm tra lại nếu có thay đổi ở tầng đồng bộ dữ liệu.
- **Xuất file (TC-10/TC-11)**: TC-10 xuất PDF, TC-11 xuất Excel — tra cứu theo UserID rồi bấm nút
  xuất tương ứng, chỉ verify search có kết quả và file xuất ra không rỗng (cùng mức verify đơn
  giản đã dùng cho freeze-balance/money-recovery's export TC). Nút "Xuất PDF"/"Xuất Excel" nằm
  cạnh nút "Tìm kiếm", bị disable cho tới khi có kết quả search. Bấm "Xuất PDF" mở 1 tab mới để
  preview (không tải file trực tiếp như Excel) — automation tự tải lại file từ URL của tab đó.
  Không đối chiếu nội dung file với UI (đã thử và bỏ — dữ liệu trong PDF/Excel dùng cụm tiếng
  Việt khác hẳn label UI, có nhiều dòng hơn UI, và PDF có thêm text phụ ở đầu bảng khiến so khớp
  không ổn định; xem lịch sử các lần sửa trong commit message của `browser_tpe.py`/`app.py` nếu
  cần chi tiết).
- **Khoảng Thời gian của data test (TC-01/03/05/09/10/11)**: ô "Thời gian" chỉ có với UserID, AppUser,
  Phone number, RefTransID, Description, Phone/Email (Cổng) — mặc định trang chỉ lọc 1 tháng gần nhất,
  nên các TC này chạy với 01/07/2026 – 31/07/2026 (nơi có data test), sửa được qua biến "Từ ngày" /
  "Đến ngày" trong Dữ liệu test. TC-02/04 (TransID/AppTransID) không có ô Thời gian; TC-06 dùng ngày
  riêng của giao dịch RefTransID. TC-09 tra Description "Nhận tiền tự động vào Số dư sinh lời".

# Nguồn tài liệu

- 📄 [TPE - Thông tin giao dịch (API reference, space PQE)](https://confluence.zalopay.vn/pages/viewpage.action?pageId=339673311)
- 📄 [[System] Transaction History](https://confluence.zalopay.vn/pages/viewpage.action?pageId=341458098)
- 📄 [[Guidelines] Kiểm tra giao dịch Multi-Bill trên CXM](https://confluence.zalopay.vn/pages/viewpage.action?pageId=278861155)
- 📄 [[Service] cxm-transaction](https://confluence.zalopay.vn/pages/viewpage.action?pageId=333524424)
