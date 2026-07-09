# Release Readiness — [EA][2025] Preauth Capture & Payment Integration (Visa)

## 📚 Document Map

1. [\[EA\]\[2025\] Preauth Capture & Payment Integration](https://confluence.zalopay.vn/pages/viewpage.action?pageId=305018952) (page gốc, Space ZTM, status **DRAFT**, v11) — High-level design cho 7 flow chính (Authorize, Incremental Authorize, Capture, Reversal, Payment, Refund, Bank Reconciliation) + logic buffer amount theo MCC + rounding rule + field spec + dependencies + risk analysis (bảng trống) + Q&A (trống).
2. [\[EA\]\[2025\] Pismo Payment API](https://confluence.zalopay.vn/pages/viewpage.action?pageId=278863112) (trang con, v76) — Bảng mapping MTI/Processing Code chi tiết theo từng scenario (P1–P6), transaction data mẫu, Q&A nội bộ giữa BC/PBW/Payment Core.
3. [\[EA\]\[2025\] Bank Reconciliation & Resubmit](https://confluence.zalopay.vn/pages/viewpage.action?pageId=322294222) (trang con, v28) — Logic đối soát giữa BC log và Visa TC33 report, action matrix theo trạng thái, resubmit payload spec.
4. [\[EA\]\[2025\]\[PBW\] Handle transaction recovery (attempt) and prevent duplicate requests](https://confluence.zalopay.vn/pages/viewpage.action?pageId=335579107) (trang con, v10) — Idempotency requirement, cách xác định giao dịch duy nhất từ Visa theo loại MTI, sequence diagram xử lý dedup/retry giữa Pismo → BC → PBW → Payment Core.
5. [Testing Knowledge PBW](https://confluence.zalopay.vn/pages/viewpage.action?pageId=309997983) (Space Ngan123, v2) — **Tài liệu kiến thức nền cho tester** (không phải requirement doc): giải thích thuật ngữ thẻ Visa/EMV (Track1/2, CVV/iCVV/dCVV, CAM, tokenization/HCE, ODA, LUK Replenishment, STIP, AAM Velocity Limit, CDCVM), cấu trúc ISO 8583, và 2 khái niệm mới **chưa từng xuất hiện ở 4 trang trên**: Zero Balance Integration/Webhook và Authorization Webhook tổng quan.

**Ghi chú về mức độ hoàn thiện tài liệu:** Trang gốc đang ở status DRAFT, nhiều trường metadata (Stakeholders, Owner, SA, Jira) và bảng Risk Analysis (mục 8), Q&A (mục 10) đang **để trống**. Mục 3.8 (Fund Reconciliation) và 3.9 (Bundle Reconciliation) chỉ có tiêu đề, **không có nội dung**. Đây là gap tài liệu quan trọng, được liệt kê ở phần Open Questions bên dưới. Sau khi đọc thêm trang Testing Knowledge PBW, phát hiện thêm 1 gap mới: **Zero Balance / Token Verification** — cơ chế kiểm tra token 0 đồng trước khi thanh toán thật — được ngầm xác nhận là có tồn tại trong hệ thống thật (qua ảnh Slack thread đính kèm ở trang gốc, thảo luận về "zero-balance validation webhook payload" và field F95), nhưng **không có bất kỳ trang nào trong 4 trang requirement mô tả nó như 1 flow chính thức** → xem OQ-8.

---

## 1. Flow nghiệp vụ

### 1.1 Actors / Stakeholders

| Actor/System | Vai trò |
|---|---|
| Cardholder (User) | Chủ thẻ Visa, thực hiện thanh toán qua Digital Wallet/POS/online (Apple Wallet, tap NFC) |
| Merchant / Terminal / Payment Gateway | Nơi phát sinh giao dịch: authorize, capture, refund, reversal |
| Acquiring Bank | Ngân hàng thu hộ, nhận request từ merchant, forward qua mạng Visa |
| Visa Network | Chuyển tiếp message ISO 8583 (MTI 0100/0120/0200/0220/0400/0420) giữa Acquiring Bank và Pismo |
| Pismo | Core xử lý thẻ (issuing processor), sinh authorization_code, nhận webhook từ Visa, forward cho Bank Connector |
| Bank Connector (BC) | Chuẩn hoá message Pismo → nội bộ ZaloPay, xử lý idempotency, mapping field, forward Pay By Wallet |
| Pay By Wallet (PBW) Product | Nhận request từ BC, áp dụng business logic buffer/incremental/refund..., gọi Acquiring Core/Payment Engine |
| Acquiring Core / Payment Engine | Ghi nhận transaction, thực hiện bút toán (User_Fund/User_Restricted/Transit/Bank_Payable) |
| Checkout Product (Agreement Pay) | UI chọn source of fund, xác nhận payment/incremental authorize |
| Refund Core | Xử lý riêng luồng refund |
| ZAS | Hệ thống sổ cái cuối (ledger) |
| Reconciliation System | Chạy đối soát T+n giữa BC log và Visa clearing report (TC33), trigger resubmit khi mismatch |
| Sponsor Bank | Nhận dữ liệu clearing & settlement (chỉ xuất hiện ở luồng Incremental Authorize) |

### 1.2 Luồng chính theo từng loại giao dịch

> Nguồn: mục 3.1–3.7 của [trang gốc](https://confluence.zalopay.vn/pages/viewpage.action?pageId=305018952) (diagram) + mục 2.2 của [Pismo Payment API](https://confluence.zalopay.vn/pages/viewpage.action?pageId=278863112) (business rule theo MTI).

**a) Authorize (MTI 0100, processing_code 00/10/11, reason ≠ 3900)**
1. User tap/thanh toán online → Terminal gửi authorize request → Acquiring Bank → Visa (MTI 0100/0120) → Pismo.
2. Pismo gửi webhook (MTI 0100/0120) → Bank Connector → Pay By Wallet.
3. PBW áp dụng **buffer amount theo MCC** (mục 4.1, lên tới 15–30% tuỳ MCC) → gọi Acquiring Core tạo order + submit authorize transaction.
4. Acquiring Core hạch toán `User_Fund → Transit`, `Transit → User_Restricted` (tạm giữ).
5. Kết quả trả ngược qua IPN → PBW → BC → Pismo → hiển thị cho user.
- Điều kiện approve/decline theo network response + đã tồn tại giao dịch authorize/payment trùng F62.2 hay chưa (nếu trùng → decline để tránh double-hold).

**b) Incremental Authorize (MTI 0100, reason = 3900)**
1. Dùng khi phát sinh thêm chi phí sau authorize ban đầu (vd: thêm ngày ở khách sạn).
2. Flow kỹ thuật tương tự Authorize, có thêm nhánh gửi dữ liệu clearing & settlement sang **Sponsor Bank**.
3. **⚠️ Mâu thuẫn tài liệu quan trọng:** Trang gốc mô tả đây là 1 trong 7 flow chính đầy đủ (có sequence diagram, buffer logic). Nhưng bảng mapping chi tiết ở [Pismo Payment API §2.2](https://confluence.zalopay.vn/pages/viewpage.action?pageId=278863112) ghi rõ **Priority P6 — "Phase đầu do giới hạn của BC nên chưa hỗ trợ tính năng này" → luôn trả decline cho Pismo ở Phase 1.** → Xem Open Question OQ-1.

**c) Authorize Advice (MTI 0120)**
- Do timeout giữa Visa–Issuer, Visa tự quyết theo STIP rule rồi gọi advice để thông báo lại.
- **Advice approve nhưng authorize gốc thất bại/không tồn tại** → phải retry authorize (tạo hold mới) để tránh mismatch với Visa.
- **Advice decline nhưng authorize gốc đã thành công** → phải revert (chỉ áp dụng nếu số tiền revert = full amount ở phase 1; nếu partial → chờ hết thời hạn authorize).

**d) Capture (MTI 0220, processing_code 00/10/11)**
1. T+n ngày sau authorize, merchant gọi capture theo số tiền thực tế (có thể full/over/under so với hold).
2. PBW capture theo amount yêu cầu; nếu vượt quá `accumulate_authorize_amount` → thu thêm phần chênh lệch (mismatch).
3. Trường hợp không tìm thấy authorize gốc (case ODA — Offline Data Authentication) → vẫn phải support authorize + capture ngay để tránh **fund loss**.
4. Hạch toán: `User_Restricted → Transit`, `Transit → Bank_Payable`.

**e) Payment (MTI 0200, processing_code 00/10/11 — thanh toán trực tiếp, không qua preauth)**
1. Tương tự Authorize nhưng trừ tiền ngay (`User_Fund → Transit → Bank_Payable`), không tạm giữ.
2. Payment Advice (0220) force approve/decline nếu timeout; **Payment Adjust** (processing_code 02 = undercharge, 22 = overcharge) cho phép merchant chỉnh số tiền sau khi giao dịch gốc đã chạy — **chỉ được điều chỉnh 1 lần / giao dịch gốc** (guard rail quan trọng, xem R9/R10).

**f) Refund / Manual Cash Disbursement (MTI 0200/0220, processing_code = 20)**
1. Merchant chủ động hoàn tiền cho giao dịch payment đã thành công.
2. **Khác biệt quan trọng:** Refund **không hoàn tiền ngay trên luồng online** — hệ thống trả `approve` cho Pismo ngay, nhưng tiền chỉ thực sự hoàn khi **Reconciliation (T+n)** xác nhận khớp giữa BC và Visa report. Đây là điểm rủi ro cao (xem RK trong Risk Register) vì user có thể thấy "refund approved" nhưng tiền chưa về ví thực sự cho tới khi đối soát chạy xong.
3. Nếu không tìm thấy giao dịch payment gốc → decline, chưa hỗ trợ topup thẳng vào ví (để dành phase sau).

**g) Reversal (MTI 0400/0420 — huỷ authorize/payment/refund)**
1. Dùng khi hệ thống merchant/acquiring lỗi giữa chừng, cần huỷ giao dịch đã gửi.
2. Amount tính theo **F95.1 (replacement amount, vị trí 1–12)** và **F61.3** (vị trí 25–36) chứ không dùng F4/F6 gốc — nếu F95.1 rỗng → coi là full reversal (F95.1 = 0).
3. Công thức PBW: `reversal_amount = remaining_hold_amount + total_captured_amount − F61.3` (hoặc `total_authorize_amount − F61.3`).
4. **Partial reversal hiện KHÔNG được Payment Core hỗ trợ** ở phase hiện tại (dù BC/PBW có logic tính toán) — mọi request partial reversal cần bị reject rõ ràng, tránh tính sai số dư tạm giữ.
5. Reversal Refund (0400, code=20) hiện được thiết kế là **luôn decline / không xử lý** (do case 0200-20 + 0400-20 theo tài liệu "thực tế không xảy ra").

**h) Bank Reconciliation** (nguồn: mục 3.7 trang gốc + toàn bộ [Bank Reconciliation & Resubmit](https://confluence.zalopay.vn/pages/viewpage.action?pageId=322294222))
1. T-day: Acquiring Bank clearing → Visa network → Pismo → forward report → BC lấy qua FTPS, decrypt, convert CSV.
2. Chạy đối soát giữa Visa TC33 report và BC log theo bộ key (MTI, processing_code, TID, RRN, authorization_code, token...).
3. Action theo ma trận trạng thái BC×Visa (Success/Failed/Pending/NotFound) — có case **"Fund loss, Report to tech"** khi BC=Success nhưng Visa=Failed cho nhóm Reversal/Refund/Adjust Overcharge.
4. Resubmit request về BC theo payload chuẩn hoá (48 field, bao gồm chữ ký số SHA256).
5. Mismatch "Bank exists, ZaloPay not exists" → trigger request bổ sung ngược từ Bank Reconciliation → Bank Connector.

**i) Idempotency & Duplicate Prevention** (nguồn: [Handle transaction recovery](https://confluence.zalopay.vn/pages/viewpage.action?pageId=335579107))
1. MTI 0x00 (request gốc): BC phải đảm bảo chỉ xử lý 1 lần — gọi lại phải trả cached result theo `pismo.id`. Nếu `pismo.id` trùng nhưng checksum lệch → trả HTTP 409.
2. MTI 0x20 (advice): BC retry nếu network decision = approved và status ∈ {Failed, Pending, Processing}, luôn dùng lại cùng `bcTransID`.
3. PBW chỉ retry khi Payment Engine trả **failed tường minh**; nếu pending/processing → trả lỗi "chờ xử lý", không tự ý retry (tránh double-processing khi trạng thái chưa chắc chắn).
4. Mỗi loại giao dịch (Multiple Authorize/Capture/Reversal/Refund) có bộ field riêng để xác định "duy nhất" (vd Reversal cần thêm F95_replacement_amounts + transmission_date_time vì có thể có nhiều lần reversal một phần).

### 1.3 Business rules & validation rules chính
- **Buffer theo MCC** (mục 4.1): taxi/nhà hàng/spa... buffer tới 20–30%; cruise/lodging tới 15%; vehicle rental = max(15%, 75 USD). Chỉ hoàn buffer đầy đủ khi reversal **full** amount (gồm cả incremental).
- **Rounding rule** (mục 4.2): `round_amount = ROUND(amount × 10^minor)` theo ISO 4217, quy tắc >=5 làm tròn lên, <5 giữ nguyên.
- **1 giao dịch gốc chỉ được advice/adjust 1 lần** (Payment Advice, Payment Adjust, Refund Advice) — nếu vi phạm có thể double-charge/double-refund.
- **Idempotency là bắt buộc** cho toàn bộ chuỗi Pismo→BC→PBW→Core.
- **Lookback window xác định giao dịch gốc:** theo Q&A #4 của Pismo API doc, chốt **12 tháng** — ảnh hưởng trực tiếp tới khả năng match Reversal/Refund/Adjust với giao dịch gốc.

### 1.4 Thuật ngữ nghiệp vụ dành cho người mới (Glossary)

> Nguồn: [Testing Knowledge PBW](https://confluence.zalopay.vn/pages/viewpage.action?pageId=309997983) — bổ sung để người chưa từng làm project thẻ Visa hiểu được các thuật ngữ xuất hiện trong PRD/Risk/Test Case bên dưới.

| Thuật ngữ | Giải thích ngắn |
|---|---|
| PAN | Số thẻ 16 số (Primary Account Number) — bị thay bằng Token khi giao dịch qua ví điện tử/HCE |
| Token / Tokenization | Chuỗi thay thế cho PAN thật, dùng khi thanh toán qua Digital Wallet để tránh lộ số thẻ gốc |
| HCE (Host Card Emulation) | Cơ chế điện thoại "giả lập" thẻ vật lý bằng token, không cần chip vật lý |
| CVV / iCVV / dCVV | CVV: mã tĩnh in sau thẻ, dùng online. iCVV: mã trong chip, dùng giao dịch EMV. dCVV: mã động, đổi mỗi giao dịch contactless để chống giả mạo |
| CAM (SDA/DDA/CDA) | Cơ chế POS xác thực thẻ là thật, không phải thẻ clone |
| CDCVM | Xác thực chủ thẻ ngay trên thiết bị (FaceID/vân tay/PIN máy) thay cho PIN thẻ/ký tay — cho phép vượt hạn mức tap thông thường |
| ODA (Offline Data Authentication) | Cơ chế POS xác thực thẻ chip khi **không có mạng**, cho phép "Offline Approved" — lý do khiến 1 giao dịch có thể tồn tại ở merchant mà hệ thống ZaloPay chưa từng nhận webhook authorize tương ứng (liên quan tới case ODA đã nêu ở R6) |
| LUK (Limited Use Key) + Replenishment | Khoá mã hoá dùng giới hạn số lần cho giao dịch HCE; khi gần hết, thiết bị tự "nạp lại" (replenish) khoá mới từ server — nếu replenish fail do mất mạng, thiết bị không tạo được giao dịch mới |
| STIP (Stand-In Processing) | Khi issuer (Pismo/ZaloPay) không phản hồi kịp, Visa tự "đứng ra" approve/decline tạm theo rule riêng, rồi gửi lại **STIP Advice** khi issuer online lại. STIP có **giới hạn (STIP Limit Reached)** — xem OQ-9 |
| AAM Velocity Limit | Lớp chặn gian lận riêng của Visa dựa trên tần suất/giá trị giao dịch, có thể decline **trước khi** request tới issuer — xem OQ-9 |
| Zero Balance | Giao dịch 0 đồng để kiểm tra token/thẻ còn hợp lệ trước khi thanh toán thật — xem OQ-8 |
| ISO 8583 | Chuẩn message chung cho mọi giao dịch thẻ (MTI + Bitmap + Data field như F2-PAN, F3-Processing Code, F4-Amount, F22-Entry Mode, F35-Track2, F52-PIN, F55-EMV, F61-Token); các field F95, F61.3, F18, F123... trong PRD đều là field ISO 8583 |

### 1.5 Data flow & integration point
Acquiring Bank ⇄ Visa Network ⇄ Pismo → (webhook MTI) → Bank Connector → Pay By Wallet → Acquiring Core/Refund Core/Payment Engine → ZAS (ledger). Song song: Bank Connector ⇄ FTPS (clearing report) ⇄ Reconciliation System ⇄ Bank Connector (resubmit loop).

### 1.6 Open Questions (không tự suy diễn, cần confirm)
- **OQ-1 [Nghiêm trọng]:** Incremental Authorize được vẽ đầy đủ trong trang gốc (mục 3.2) nhưng bị đánh P6 "chưa hỗ trợ" trong Pismo API mapping (luôn decline ở Phase 1). Cần xác nhận: **Phase release lần này có bật Incremental Authorize thật không**, hay chỉ decline như thiết kế P6? Ảnh hưởng trực tiếp scope test.
- **OQ-2:** Mục 3.8 (Fund Reconciliation) và 3.9 (Bundle Reconciliation) trong trang gốc không có nội dung. Cần bổ sung tài liệu hoặc xác nhận 2 phần này nằm ngoài scope release lần này.
- **OQ-3:** Mục 8 "Risk Analysis" (Fund Lost, Security, KYC, PII/Sensitive) trong trang gốc đang để trống Owner/Solution/Note. Risk Register ở tài liệu này (Bước 4) tự đánh giá độc lập, cần đối chiếu lại với risk analysis chính thức của team khi được điền.
- **OQ-4:** Stakeholders/Owner/SA/Jira ticket của epic chưa được điền trong trang gốc — không xác định được ai sign-off requirement, không có Jira để trace theo chuẩn `[jira-ce]`.
- **OQ-5:** "Refund/Manual Cash Disbursement" chỉ thực sự hoàn tiền sau khi đối soát T+n xác nhận khớp — nhưng tài liệu không nói rõ **SLA tối đa** (T+mấy ngày) user sẽ thực nhận tiền, và **thông báo nào** hiển thị cho user trong lúc chờ (tránh khiếu nại "đã thấy approved nhưng chưa nhận tiền").
- **OQ-6:** Case "Reversal Refund" (0400/0420, processing_code=20) được tài liệu Pismo API đánh dấu "thực tế không xảy ra" nhưng vẫn liệt kê handling — cần xác nhận Visa/Acquiring Bank có thực sự không bao giờ gửi case này, hay đây là gap chưa được test bởi Visa/bank thật.
- **OQ-7:** Dependencies mục 5 (Bank Connector, Agreement Pay, Pay By Wallet) không có cột PIC/Document — không rõ ai chịu trách nhiệm từng phần khi có issue.
- **OQ-8 [Mới — từ Testing Knowledge PBW]:** Zero Balance Integration/Webhook (giao dịch kiểm tra token 0 đồng, MTI 0100 nhưng processing_code riêng cho "token verification") được nhắc tới gián tiếp qua ảnh Slack thread đính kèm trang gốc (thảo luận field F95 cho "zero-balance validation webhook payload"), và được giải thích khái niệm ở [Testing Knowledge PBW §III.1](https://confluence.zalopay.vn/pages/viewpage.action?pageId=309997983) — nhưng **không có trong danh sách 7 flow chính của trang gốc, không có bảng mapping MTI/processing_code riêng trong Pismo Payment API**. Cần confirm: Zero Balance có nằm trong scope release lần này không? Nếu có → cần bổ sung hẳn 1 flow + risk + test case riêng (xem R24).
- **OQ-9 [Mới — từ Testing Knowledge PBW]:** Tài liệu gốc mô tả Advice (0120/0220/0420) chỉ theo 2 nhánh network decision là Approve/Decline do STIP quyết định khi issuer timeout. Nhưng [Testing Knowledge PBW §I.5](https://confluence.zalopay.vn/pages/viewpage.action?pageId=309997983) cho biết STIP có **giới hạn riêng (STIP Limit Reached)** và Visa còn có lớp chặn gian lận **AAM Velocity Limit Reached** xảy ra *trước khi* tới issuer — 2 loại decline này có thể trả về response code khác với decline thông thường của issuer. Cần confirm: hệ thống (BC/Pismo webhook) có phân biệt được các mã lỗi này với decline bình thường không, và có cần xử lý khác đi không (vd không tự động retry nếu là do velocity limit vì retry sẽ càng bị chặn)?

---

## 2. PRD — Preauth Capture & Payment Integration (Visa)

### 2.1 Overview & Context
ZaloPay tích hợp trực tiếp với mạng Visa (qua Pismo làm issuing processor) để hỗ trợ đầy đủ vòng đời giao dịch thẻ quốc tế: authorize (tạm giữ), incremental authorize, capture, payment (thanh toán trực tiếp), refund, reversal (huỷ), và đối soát ngân hàng (bank reconciliation). Mục tiêu là hỗ trợ các merchant cần mô hình preauth-capture (khách sạn, thuê xe, nhà hàng...) đúng chuẩn Visa, đồng thời đảm bảo không thất thoát quỹ (fund loss) qua các luồng đối soát/resubmit.
Nguồn: [Trang gốc](https://confluence.zalopay.vn/pages/viewpage.action?pageId=305018952) mục 1–3.

### 2.2 Goals / Non-goals
- **Goals:**
  - Hỗ trợ đầy đủ 7 loại giao dịch Visa: Authorize, Incremental Authorize (theo OQ-1), Capture, Payment, Refund, Reversal, Bank Reconciliation.
  - Đảm bảo idempotency toàn chuỗi Pismo→BC→PBW→Core, không double-charge/double-refund.
  - Tự động đối soát và resubmit khi phát hiện lệch giữa BC log và Visa clearing report, hạn chế tối đa case "Fund loss, Report to tech".
- **Non-goals (ngoài phạm vi lần này — theo tài liệu hiện có):**
  - Fund Reconciliation, Bundle Reconciliation (mục 3.8/3.9 — chưa có thiết kế, xem OQ-2).
  - Partial reversal thật sự (Payment Core hiện chặn, chỉ full reversal).
  - Topup thẳng vào ví khi refund không match giao dịch gốc (để dành phase sau).

### 2.3 Actors & User Flow
Xem chi tiết ở mục 1.1–1.2 phía trên.

### 2.4 Requirements

| ID | Requirement | Mô tả chi tiết | Nguồn |
|----|---|---|---|
| R1 | Authorize | Tạm giữ tiền khi merchant gửi authorize (MTI 0100, code 00/10/11, reason≠3900); áp dụng buffer theo MCC; decline nếu đã tồn tại authorize/payment trùng F62.2 | [Trang gốc §3.1](https://confluence.zalopay.vn/pages/viewpage.action?pageId=305018952), [Pismo API §2.2 P1](https://confluence.zalopay.vn/pages/viewpage.action?pageId=278863112) |
| R2 | Authorize Refund (xác thực trước refund) | MTI 0100 code=20: xác thực tài khoản đủ điều kiện hoàn tiền trước khi refund thật sự chạy | [Pismo API §2.2 P3](https://confluence.zalopay.vn/pages/viewpage.action?pageId=278863112) |
| R3 | Incremental Authorize | Tạm giữ thêm tiền khi phát sinh chi phí bổ sung (reason=3900) `[Giả định — cần confirm theo OQ-1: có bật thật trong phase này hay luôn decline]` | [Trang gốc §3.2](https://confluence.zalopay.vn/pages/viewpage.action?pageId=305018952), [Pismo API §2.2 P6](https://confluence.zalopay.vn/pages/viewpage.action?pageId=278863112) |
| R4 | Authorize Advice (0120) | Xử lý force approve (retry authorize nếu gốc fail) / force decline (revert nếu gốc success, chỉ full amount) khi Visa timeout-STIP | [Pismo API §2.2 P4/P1] |
| R5 | Incremental Authorize Advice (0120, reason=3900) | Tương tự R4 nhưng cho incremental — `[Giả định — cần confirm theo OQ-1]` | [Pismo API §2.2 P6] |
| R6 | Capture (Full/Over/Under) | Capture số tiền thực tế T+n sau authorize; xử lý fallback authorize+capture nếu không tìm thấy giao dịch gốc (case ODA) để tránh fund loss | [Trang gốc §3.3](https://confluence.zalopay.vn/pages/viewpage.action?pageId=305018952), [Pismo API §2.2 P1] |
| R7 | Payment (thanh toán trực tiếp) | Trừ tiền ngay khi không qua preauth (MTI 0200); decline nếu đã tồn tại giao dịch trùng F62.2 | [Trang gốc §3.5], [Pismo API §2.2 P1] |
| R8 | Payment Advice (force approve/decline) | Timeout-STIP cho Payment; approve→retry payment nếu gốc fail; decline→refund nếu gốc success | [Pismo API §2.2 P4/P1] |
| R9 | Payment Adjust — Undercharge | MTI 0220 code=02: thu thêm phần chênh lệch, chỉ 1 lần/giao dịch gốc | [Trang gốc §4.3], [Pismo API §2.2 P1, §2.3.3] |
| R10 | Payment Adjust — Overcharge | MTI 0220 code=22: hoàn phần chênh lệch, chỉ 1 lần/giao dịch gốc | [Pismo API §2.2 P1, §2.3.4] |
| R11 | Refund / Manual Cash Disbursement | Approve ngay cho Pismo nhưng hoàn tiền thật chỉ sau khi đối soát T+n xác nhận khớp; decline nếu không match giao dịch gốc | [Trang gốc §3.6](https://confluence.zalopay.vn/pages/viewpage.action?pageId=305018952), [Pismo API §2.2 P2] |
| R12 | Refund Advice (force/decline) | Xử lý timeout-STIP cho refund; case force-approve theo tài liệu "sẽ không xảy ra" — cần xử lý phòng thủ | [Pismo API §2.2 P2] |
| R13 | Reversal Authorize/Payment | Huỷ authorize/payment dùng F95.1/F61.3 làm amount chuẩn; công thức tính reversal_amount; chỉ hỗ trợ full reversal ở phase hiện tại | [Trang gốc §3.4 + §4.1](https://confluence.zalopay.vn/pages/viewpage.action?pageId=305018952), [Pismo API §2.2 P3] |
| R14 | Reversal Advice (0420) | Tương tự R13 khi có timeout; decline advice → không xử lý, chờ đối soát | [Pismo API §2.2 P3] |
| R15 | Reversal Refund | MTI 0400 code=20: theo thiết kế hiện tại luôn decline `[cần confirm OQ-6]` | [Pismo API §2.2 P3] |
| R16 | Reversal Refund Advice | Tương tự R15 cho advice (0420) | [Pismo API §2.2 P3/P4] |
| R17 | Buffer amount theo MCC | Buffer 15–30% tuỳ nhóm MCC cho giao dịch authorize; chỉ hoàn full buffer khi reversal full (gồm cả incremental) | [Trang gốc §4.1](https://confluence.zalopay.vn/pages/viewpage.action?pageId=305018952) |
| R18 | Rounding rule | `round_amount = ROUND(amount × 10^minor)` theo ISO 4217, làm tròn kế toán (>=5 lên, <5 giữ) | [Trang gốc §4.2] |
| R19 | Field mapping bắt buộc | 20+ field required (transaction_code, mti, response_code, F95 replacement amount, verification_data...) đúng path/nguồn hệ thống theo bảng §4.3 | [Trang gốc §4.3] |
| R20 | Bank Reconciliation | Đối soát T-day giữa BC log và Visa TC33 report theo bộ key chuẩn; action theo ma trận trạng thái; case Fund loss phải report to tech | [Trang gốc §3.7](https://confluence.zalopay.vn/pages/viewpage.action?pageId=305018952), [Bank Reconciliation & Resubmit — toàn bài](https://confluence.zalopay.vn/pages/viewpage.action?pageId=322294222) |
| R21 | Resubmit sau đối soát | Khi mismatch, resubmit request về BC theo payload chuẩn 48 field (bao gồm chữ ký số), map lại MTI theo bảng resubmit | [Bank Reconciliation & Resubmit §Step 5](https://confluence.zalopay.vn/pages/viewpage.action?pageId=322294222) |
| R22 | Idempotency & Duplicate Prevention | BC không xử lý trùng theo `pismo.id`+checksum (409 nếu lệch); PBW chỉ retry khi Payment Engine failed tường minh, không retry khi pending | [Handle transaction recovery — toàn bài](https://confluence.zalopay.vn/pages/viewpage.action?pageId=335579107) |
| R23 | Unique transaction identification theo loại | Mỗi loại giao dịch (Multi Authorize/Capture/Reversal/Refund) dùng bộ field riêng để xác định duy nhất, đặc biệt Reversal cần thêm F95+transmission_date_time để phân biệt nhiều lần reversal 1 phần | [Handle transaction recovery §2] |
| R24 | Zero Balance / Token Verification check | Giao dịch 0 đồng để verify token/thẻ còn hợp lệ trước khi cho phép thanh toán thật `[Giả định — cần confirm theo OQ-8: có nằm trong scope release lần này không, và mapping MTI/processing_code cụ thể là gì]` | [Testing Knowledge PBW §III.1](https://confluence.zalopay.vn/pages/viewpage.action?pageId=309997983) + ảnh Slack đính kèm trang gốc (field F95 cho "zero-balance validation webhook") |

### 2.5 Data & API Touchpoints
- Webhook Pismo → Bank Connector (MTI 0100/0120/0200/0220/0400/0420).
- BC → Pay By Wallet (submit authorize/capture/reversal/refund/payment request).
- PBW → Acquiring Core / Refund Core / Payment Engine (IPN 2 chiều, xem sequence trong các flow diagram).
- BC ⇄ FTPS (clearing report Visa, decrypt + convert CSV).
- Field trọng yếu: `original_network_data.f95_replacement_amounts` (12 ký tự đầu), `network_scheme_metadata.*`, `message_reason` (phân biệt authorize thường vs incremental).

### 2.6 Edge Cases & Error Handling
- Giao dịch trùng F62.2 (transaction_identifier) → decline theo từng flow tương ứng.
- F95.1 rỗng → coi là full reversal (gán = 0).
- Authorize/Payment gốc không tồn tại nhưng có capture/reversal gửi tới (case ODA hoặc lệch lookback window 12 tháng) → fallback tạo mới để tránh fund loss, nhưng cần ghi nhận rõ ràng để audit.
- Timeout Visa–Issuer (STIP auto approve/decline) → advice (0120/0220/0420) phải đồng bộ lại đúng trạng thái, tối đa 1 lần điều chỉnh/giao dịch gốc.
- Đối soát lệch (BC vs Visa) theo ma trận 8 trạng thái ở [Bank Reconciliation §Step 4](https://confluence.zalopay.vn/pages/viewpage.action?pageId=322294222) — case nghiêm trọng nhất: BC=Success, Visa=Failed cho nhóm Reversal/Refund/Overcharge → "Fund loss, Report to tech".
- Retry/pending: PBW không tự retry khi Payment Engine đang pending/processing — trả lỗi "chờ xử lý" thay vì âm thầm resolve sai trạng thái.
- **[Mới]** STIP Limit Reached / AAM Velocity Limit Reached (xem OQ-9): decline do Visa tự chặn (trước khi tới issuer) — cần xử lý khác với decline thông thường từ issuer, đặc biệt không nên tự động retry ngay vì có thể càng bị chặn thêm.
- **[Mới]** ODA (ví dụ POS offline khi mất mạng — xem Glossary §1.4): không chỉ là "không tìm thấy do lệch lookback window" như đã ghi ở R6, mà còn có nguyên nhân kỹ thuật là giao dịch được approve **offline tại POS**, hệ thống ZaloPay chưa từng nhận webhook authorize nào trước đó.

### 2.7 Out of Scope
- Fund Reconciliation, Bundle Reconciliation (không có thiết kế — OQ-2).
- Partial reversal thực sự trong Payment Core (chỉ full reversal ở phase này).
- Topup thẳng ví khi refund không match giao dịch gốc.
- Incremental Authorize thực thi thật nếu OQ-1 xác nhận vẫn ở P6 (decline toàn bộ).

### 2.8 Open Questions
Xem mục 1.5.

### 2.9 Nguồn tham khảo
1. [\[EA\]\[2025\] Preauth Capture & Payment Integration](https://confluence.zalopay.vn/pages/viewpage.action?pageId=305018952)
2. [\[EA\]\[2025\] Pismo Payment API](https://confluence.zalopay.vn/pages/viewpage.action?pageId=278863112)
3. [\[EA\]\[2025\] Bank Reconciliation & Resubmit](https://confluence.zalopay.vn/pages/viewpage.action?pageId=322294222)
4. [\[EA\]\[2025\]\[PBW\] Handle transaction recovery (attempt) and prevent duplicate requests](https://confluence.zalopay.vn/pages/viewpage.action?pageId=335579107)
5. [Testing Knowledge PBW](https://confluence.zalopay.vn/pages/viewpage.action?pageId=309997983)

---

## 3. Risk Register

| Risk ID | Requirement | Mô tả rủi ro | Impact | Likelihood | Risk Level | Đề xuất giảm thiểu |
|---|---|---|---|---|---|---|
| RK1 | R11 | Refund approve ngay cho Pismo/user thấy "thành công" nhưng tiền thật chỉ về sau khi đối soát T+n → user khiếu nại, có thể bị double-refund nếu đối soát chạy sai | 🔴 High | 🔴 High | 🔴 High | Test kỹ toàn bộ nhánh đối soát refund; thêm log/alert khi refund "approved" quá X ngày chưa đối soát xong; SLA rõ ràng cho user (OQ-5) |
| RK2 | R13, R17 | Tính sai reversal_amount do buffer/F95.1/F61.3 (nhiều phép quy đổi tiền tệ, làm tròn) → hoàn thiếu/thừa tiền cho user hoặc merchant | 🔴 High | 🔴 High | 🔴 High | Test boundary cho công thức F61.3 = F95.1×(F6/F4) với nhiều tỷ giá; test buffer theo từng nhóm MCC; đối chiếu với rounding rule §4.2 |
| RK3 | R20, R21 | Đối soát lệch nhóm Reversal/Refund/Overcharge (BC=Success, Visa=Failed) dẫn tới "Fund loss" thật sự | 🔴 High | 🟡 Medium | 🔴 High | Test đầy đủ ma trận 8 trạng thái đối soát; alert real-time khi rơi vào nhánh "Report to tech"; kiểm tra resubmit payload đúng chữ ký số |
| RK4 | R22, R23 | Sai idempotency/dedup → double-charge hoặc double-refund khi Visa/Pismo gửi trùng webhook hoặc retry | 🔴 High | 🟡 Medium | 🔴 High | Test riêng case checksum lệch (409), case pismo.id trùng nhưng business key khác; test concurrency (2 webhook đến gần như đồng thời) |
| RK5 | R9, R10 | Payment Adjust (under/over charge) bị gọi >1 lần cho cùng giao dịch gốc → thu/hoàn sai nhiều lần | 🔴 High | 🟡 Medium | 🔴 High | Test guard "chỉ 1 lần/giao dịch gốc"; test gọi adjust liên tiếp nhanh (race condition) |
| RK6 | R3, R5 | Incremental Authorize: mâu thuẫn tài liệu (OQ-1) — nếu code thực tế cho phép chạy nhưng test lại theo giả định "luôn decline" (hoặc ngược lại) → miss toàn bộ luồng | 🔴 High | 🔴 High | 🔴 High | Bắt buộc confirm OQ-1 với dev/PO trước khi chốt test scope; không release nếu chưa rõ |
| RK7 | R6 | Case ODA (không tìm thấy authorize gốc nhưng vẫn phải capture) xử lý sai → double fund hoặc fail giao dịch hợp lệ của merchant lớn | 🟡 Medium | 🟡 Medium | 🟡 Medium | Test case capture không có authorize gốc; test lookback window 12 tháng biên (11 tháng 29 ngày vs 12 tháng 1 ngày) |
| RK8 | R4, R8, R14 | Advice (STIP timeout) approve/decline sai lệch so với trạng thái gốc → mismatch kéo dài tới khi đối soát mới phát hiện | 🟡 Medium | 🟡 Medium | 🟡 Medium | Test đủ 2×2 tổ hợp (advice approve/decline × gốc success/fail/không tồn tại) cho từng flow |
| RK9 | R19 | Sai field mapping (vd F95 parse sai 12 ký tự, verification_data subfield) → sai amount hoặc mất dữ liệu risk/chargeback | 🟡 Medium | 🟡 Medium | 🟡 Medium | Test parse field với dữ liệu biên (chuỗi toàn số 0, thiếu subfield SF do Pismo không hỗ trợ như đã confirm trong ảnh Slack) |
| RK10 | R2 | Authorize Refund (xác thực trước refund) đánh giá sai điều kiện tài khoản → block refund hợp lệ hoặc cho refund vào tài khoản không đủ điều kiện | 🟡 Medium | 🟢 Low | 🟡 Medium | Test happy path + case tài khoản bị khoá/KYC chưa đủ |
| RK11 | R1, R7 | Trùng F62.2 detection sai (false positive/negative) → decline nhầm giao dịch hợp lệ hoặc cho phép double-authorize/double-payment | 🟡 Medium | 🟡 Medium | 🟡 Medium | Test 2 giao dịch khác nhau nhưng gần giống field; test đúng giao dịch trùng thật |
| RK12 | (OQ-2) Fund/Bundle Reconciliation | Không có thiết kế nhưng có thể vẫn phát sinh giao dịch cần 2 loại đối soát này trong thực tế → lọt hoàn toàn không test | 🔴 High | — (chưa rõ do thiếu tài liệu) | 🔴 High (do thiếu thông tin) | Block: phải làm rõ với team trước khi kết luận sẵn sàng release (xem Summary) |
| RK13 | R24 (OQ-8) | Zero Balance/Token Verification tồn tại trong hệ thống thật (theo evidence Slack) nhưng không có requirement/mapping chính thức → có thể đang chạy logic tuỳ biến không được review/test bài bản, rủi ro verify sai token dẫn tới cho phép giao dịch với token đã revoke/hết hạn | 🔴 High | — (chưa rõ do thiếu tài liệu) | 🔴 High (do thiếu thông tin) | Confirm với dev/PO xem Zero Balance đã code chưa, ở đâu; nếu có → bổ sung ngay 1 bộ requirement + risk + test case riêng trước khi release |
| RK14 | R4, R8, R14 (OQ-9) | STIP Limit Reached / AAM Velocity Limit Reached bị xử lý lẫn với decline thông thường → hệ thống có thể tự động retry giao dịch bị Visa chặn do velocity, làm tăng khả năng bị chặn thêm hoặc bị Visa đánh dấu risk cao cho merchant/BIN | 🟡 Medium | 🟡 Medium | 🟡 Medium | Test riêng response code của 2 case này (nếu Pismo/Visa trả riêng biệt); kiểm tra logic retry ở R4/R8/R14 có loại trừ 2 case này không |

---

## 4. Test Strategy theo Phase

### Phase 1: Functional/Feature Test
- **Mục tiêu:** Verify từng requirement R1–R23 hoạt động đúng theo happy path và các nhánh network-decision/precondition đã liệt kê trong Pismo API mapping.
- **Entry criteria:** Code merge xong cho các flow ưu tiên P1–P3 theo bảng Pismo API; môi trường có Pismo sandbox + Visa test cert; OQ-1 đã được confirm.
- **Exit criteria:** 0 bug Critical/High mở trên các flow Risk High (RK1–RK6); toàn bộ P1 scenario trong Pismo API pass.
- **Phạm vi:** R1, R2, R4, R6, R7, R8, R9, R10, R11, R13, R14 (risk cao/trung bình) + R3/R5 tuỳ kết quả OQ-1.

### Phase 2: Integration Test
- **Mục tiêu:** Verify luồng end-to-end qua toàn bộ chuỗi hệ thống: Visa (giả lập) → Pismo → BC → PBW → Core → ZAS, và chiều ngược lại IPN.
- **Entry criteria:** Phase 1 pass ở mức component; có mock/sandbox cho Visa network và Pismo webhook.
- **Exit criteria:** Toàn bộ 7 flow trong Document Map chạy end-to-end đúng amount, đúng trạng thái ledger (User_Fund/Transit/Restricted/Bank_Payable).
- **Phạm vi:** R1, R6, R7, R11, R13, R17, R18, R19.

### Phase 3: Regression Test
- **Mục tiêu:** Đảm bảo các luồng thanh toán/nạp/rút hiện hữu của ZaloPay (không qua Visa preauth) không bị ảnh hưởng bởi thay đổi ở Acquiring Core/Payment Engine/Pay By Wallet dùng chung.
- **Phạm vi:** Luồng payment thường (non-Visa-preauth) qua Pay By Wallet/Payment Engine, các luồng refund/reversal hiện hữu khác đang dùng chung Acquiring Core.

### Phase 4: Risk-based / Exploratory Test
- **Mục tiêu:** Đào sâu Risk High (RK1–RK6): refund T+n, tính toán reversal amount, đối soát fund loss, idempotency/dedup, incremental authorize (OQ-1), payment adjust guard 1 lần.
- **Phạm vi:** Không giới hạn theo script — thử các tổ hợp race condition, retry đồng thời, network response bất thường, dữ liệu biên tiền tệ.

### Phase 5: UAT / Production Smoke Test
- **Mục tiêu:** Verify trên môi trường thật (hoặc pre-prod với Visa cert thật) ít nhất 1 giao dịch mỗi loại (Authorize→Capture, Payment, Refund, Reversal) và xác nhận đối soát T+1 chạy đúng.
- **Exit criteria:** Đối chiếu số dư ví thực tế của tài khoản test khớp 100% với kỳ vọng sau mỗi bước.

---

## 5. Checklist (Feature test & Regression test)

**1/ Feature test**
- 🔴 R1 — Authorize tạm giữ đúng số tiền + buffer theo MCC, decline khi trùng F62.2
- 🔴 R3/R5 — Incremental Authorize theo đúng quyết định đã confirm ở OQ-1 (decline toàn bộ hoặc chạy thật)
- R2 — Authorize Refund xác thực điều kiện tài khoản trước khi cho refund chạy
- R4 — Authorize Advice xử lý đúng 3 nhánh (gốc success/fail/không tồn tại) khi timeout-STIP
- R6 — Capture full/over/under đúng số tiền, xử lý đúng case không có authorize gốc (ODA)
- R7 — Payment trừ tiền ngay đúng số tiền, decline khi trùng F62.2
- R8 — Payment Advice force approve/decline đúng theo trạng thái gốc
- 🔴 R9/R10 — Payment Adjust (under/over charge) chỉ cho phép điều chỉnh đúng 1 lần/giao dịch gốc
- 🔴 R11 — Refund: approve ngay cho Pismo nhưng chỉ thực hoàn sau đối soát T+n khớp
- R12 — Refund Advice xử lý đúng case force/decline
- 🔴 R13/R14 — Reversal tính đúng amount theo F95.1/F61.3, reject partial reversal
- R15/R16 — Reversal Refund luôn decline theo thiết kế hiện tại (cần re-check khi OQ-6 có câu trả lời)
- R17 — Buffer amount đúng % theo từng nhóm MCC, hoàn full buffer chỉ khi reversal full
- R18 — Rounding đúng chuẩn kế toán theo ISO 4217
- R19 — Field mapping đầy đủ, đặc biệt F95 parse đúng 12 ký tự đầu
- 🔴 R20/R21 — Bank Reconciliation match đúng ma trận trạng thái, resubmit đúng payload/chữ ký số
- 🔴 R22/R23 — Idempotency: không double-charge khi Pismo gửi trùng webhook hoặc retry advice
- 🔴 R24 — Zero Balance/Token Verification: xác nhận có/không nằm trong scope (OQ-8) trước khi bỏ qua hẳn khỏi test scope
- R4/R8/R14 — Advice: phân biệt đúng STIP Limit Reached / AAM Velocity Limit Reached với decline thông thường, không tự động retry 2 case này (OQ-9)

**2/ Regression test**

- Luồng payment/nạp/rút hiện hữu (không qua Visa preauth) trên Pay By Wallet/Payment Engine không bị ảnh hưởng
- Các luồng refund/reversal hiện hữu khác dùng chung Acquiring Core vẫn hoạt động đúng
- Đối soát ngân hàng (bank reconciliation) hiện có cho các kênh khác (nếu dùng chung engine) không bị ảnh hưởng bởi bộ key mới thêm cho Visa

---

## 6. Test Case chi tiết (tập trung vùng Risk High: RK1–RK6)

| Test Case ID | Requirement ID | Tên | Precondition | Steps | Expected Result | Priority | Risk liên quan |
|---|---|---|---|---|---|---|---|
| TC-01 | R11 | Refund happy path — đối soát khớp T+1 | Có giao dịch payment thành công trước đó | 1. Merchant gửi refund request (0200, code=20) cho giao dịch payment thành công<br>2. Hệ thống trả approve cho Pismo<br>3. Chạy batch đối soát T+1 với Visa TC33 report khớp | Pismo nhận approve ngay; sau đối soát T+1, tiền thực sự hoàn vào ví user, trạng thái refund chuyển "hoàn tất" | High | RK1 |
| TC-02 | R11 | Refund — đối soát KHÔNG khớp (Visa=Failed sau khi BC đã approve) | Giao dịch refund đã approve ở BC nhưng Visa report báo failed | 1. Chạy batch đối soát<br>2. Hệ thống phát hiện BC=Success, Visa=Failed | Hệ thống flag "Fund loss, Report to tech", KHÔNG tự động hoàn tiền cho user, có alert gửi tới team vận hành | High | RK1, RK3 |
| TC-03 | R11 | Refund — không tìm thấy giao dịch payment gốc | Gửi refund request với transaction_identifier không tồn tại trong 12 tháng gần nhất | 1. Gửi refund request cho F62.2 không match | Hệ thống decline ngay cho Pismo, không tạo giao dịch refund treo | Medium | RK1 |
| TC-04 | R13 | Reversal full amount — hoàn đúng cả phần buffer | Giao dịch authorize có buffer 20% (MCC nhà hàng), chưa capture | 1. Gửi reversal full (F95.1 rỗng → =0)<br>2. Verify PBW tính reversal_amount = total_authorize_amount | User được hoàn đúng 100% số tiền tạm giữ gồm cả phần buffer 20% | High | RK2 |
| TC-05 | R13 | Reversal một phần — hệ thống phải reject | Giao dịch authorize đã capture một phần | 1. Gửi reversal với F95.1 chỉ bằng 50% amount gốc | Hệ thống reject request partial reversal (theo giới hạn hiện tại của Payment Core), trả lỗi rõ ràng, KHÔNG hoàn sai số tiền | High | RK2 |
| TC-06 | R13, R18 | Reversal — tính F61.3 với tỷ giá lẻ | Giao dịch có transaction_currency ≠ settlement_currency (vd USD vs VND) | 1. Gửi reversal với F95.1 cụ thể<br>2. Verify F61.3 = F95.1 × (F6/F4) làm tròn theo §4.2 | Số tiền hoàn khớp chính xác theo công thức và quy tắc làm tròn kế toán, không lệch do sai số float | High | RK2, RK9 |
| TC-07 | R20, R21 | Đối soát — case "Bank exists, ZaloPay not exists" | BC log không có record nhưng Visa TC33 report có | 1. Chạy batch đối soát | Hệ thống trigger request bổ sung ngược lại Bank Connector, KHÔNG bỏ sót giao dịch | High | RK3 |
| TC-08 | R21 | Resubmit — payload sai chữ ký số | Resubmit request với `sig` không khớp SHA256(plainText) | 1. Gửi resubmit với sig sai | BC reject request, không xử lý giao dịch với payload không hợp lệ | High | RK3 |
| TC-09 | R22 | Idempotency — Pismo gửi trùng webhook (pismo.id giống, checksum khớp) | Đã xử lý 1 webhook thành công | 1. Gửi lại đúng webhook đó lần 2 | BC trả về cached result, KHÔNG tạo giao dịch mới, KHÔNG double-charge | High | RK4 |
| TC-10 | R22 | Idempotency — pismo.id trùng nhưng checksum lệch | Đã xử lý 1 webhook | 1. Gửi webhook có cùng pismo.id nhưng nội dung khác | BC trả HTTP 409, không xử lý | High | RK4 |
| TC-11 | R22 | PBW không tự retry khi Payment Engine đang pending | Payment Engine trả trạng thái pending cho 1 transaction | 1. BC gửi advice retry<br>2. PBW kiểm tra trạng thái | PBW trả lỗi "chờ xử lý", KHÔNG tự ý resubmit gây double-processing | High | RK4 |
| TC-12 | R9 | Payment Adjust Undercharge — chặn gọi lần 2 | Giao dịch payment gốc đã bị adjust undercharge 1 lần thành công | 1. Gửi thêm 1 request adjust undercharge (0220, code=02) cho cùng giao dịch gốc | Hệ thống decline lần adjust thứ 2, không thu tiền thêm lần nữa | High | RK5 |
| TC-13 | R10 | Payment Adjust Overcharge — chặn gọi lần 2 | Giao dịch payment gốc đã bị adjust overcharge 1 lần thành công (đã refund phần chênh) | 1. Gửi thêm 1 request adjust overcharge (0220, code=22) cho cùng giao dịch gốc | Hệ thống decline lần adjust thứ 2, không hoàn tiền thêm lần nữa | High | RK5 |
| TC-14 | R3/R5 | Incremental Authorize — theo quyết định OQ-1 | Đã confirm với team câu trả lời OQ-1 | 1. Gửi incremental authorize request (reason=3900) | Nếu OQ-1 xác nhận vẫn P6: hệ thống decline 100% request loại này. Nếu đã bật: tạm giữ đúng thêm số tiền yêu cầu, cộng dồn buffer đúng | High | RK6 |
| TC-15 | R6 | Capture — không tìm thấy authorize gốc (case ODA) | Gửi capture request không có authorize/payment gốc trong hệ thống | 1. Gửi capture request | Hệ thống tự tạo order + authorize + capture ngay (fallback), ghi log rõ ràng để audit, không bị mất giao dịch (fund loss cho merchant) | Medium | RK7 |
| TC-16 | R1, R7 | Boundary — 2 giao dịch khác nhau có field gần giống nhau | 2 giao dịch cùng merchant, cùng amount, khác transaction_identifier (F62.2) | 1. Gửi 2 authorize request liên tiếp | Cả 2 đều được xử lý độc lập, KHÔNG bị hệ thống nhận nhầm là trùng (false positive decline) | Medium | RK11 |
| TC-17 | R19 | Boundary — F95 replacement amount toàn số 0 | Payload có `f95_replacement_amounts = "000000000000..."` | 1. Gửi reversal với field này | Hệ thống parse 12 ký tự đầu, ra amount = 0, xử lý như full reversal, không lỗi parse | Medium | RK9 |
| TC-18 | R24 | Zero Balance — theo quyết định OQ-8 | Đã confirm với team câu trả lời OQ-8 | 1. Gửi zero balance/token verification request (amount = 0) | Nếu OQ-8 xác nhận nằm trong scope: hệ thống verify token đúng trạng thái (hợp lệ/hết hạn/đã revoke), KHÔNG tạo bút toán tiền nào. Nếu ngoài scope: ghi nhận rõ ràng lý do loại khỏi test scope | High | RK13 |
| TC-19 | R4/R8/R14 | Advice — decline do STIP Limit Reached, không tự động retry | Giao dịch authorize/payment bị Visa decline do STIP đã chạm giới hạn (STIP Limit Reached), không phải decline thông thường từ issuer | 1. Gửi advice với response code tương ứng STIP Limit Reached | Hệ thống nhận diện đúng đây không phải decline issuer thông thường, KHÔNG tự động gọi lại authorize/payment ngay lập tức | Medium | RK14 |

---

## 7. Traceability Matrix

| Requirement ID | Mô tả | Risk Level | Test Case(s) covering | Coverage status |
|---|---|---|---|---|
| R1 | Authorize | 🟡 Medium | TC-16 | ⚠️ Partial (chưa có happy path riêng, chỉ có boundary) |
| R2 | Authorize Refund | 🟡 Medium | — | ❌ Chưa có |
| R3/R5 | Incremental Authorize (+ Advice) | 🔴 High | TC-14 | ⚠️ Partial (phụ thuộc OQ-1 confirm, chưa có negative case chi tiết) |
| R4 | Authorize Advice | 🟡 Medium | — | ❌ Chưa có |
| R6 | Capture | 🟡 Medium | TC-15 | ⚠️ Partial (chỉ có case ODA, thiếu happy path full/over/under) |
| R7 | Payment | 🟡 Medium | TC-16 | ⚠️ Partial |
| R8 | Payment Advice | 🟡 Medium | — | ❌ Chưa có |
| R9 | Payment Adjust Undercharge | 🔴 High | TC-12 | ✅ Covered (negative). Thiếu happy path — bổ sung khi viết đủ bộ test case |
| R10 | Payment Adjust Overcharge | 🔴 High | TC-13 | ✅ Covered (negative). Thiếu happy path |
| R11 | Refund | 🔴 High | TC-01, TC-02, TC-03 | ✅ Covered (happy + negative + boundary) |
| R12 | Refund Advice | 🟡 Medium | — | ❌ Chưa có |
| R13 | Reversal Authorize/Payment | 🔴 High | TC-04, TC-05, TC-06 | ✅ Covered (happy + negative + boundary) |
| R14 | Reversal Advice | 🟡 Medium | — | ❌ Chưa có |
| R15/R16 | Reversal Refund (+Advice) | 🟡 Medium | — | ❌ Chưa có (cần chờ OQ-6) |
| R17 | Buffer theo MCC | 🔴 High | TC-04 (gián tiếp) | ⚠️ Partial — cần thêm test riêng cho từng mốc % (15/20/30) |
| R18 | Rounding rule | 🟡 Medium | TC-06 (gián tiếp) | ⚠️ Partial |
| R19 | Field mapping | 🟡 Medium | TC-17 | ⚠️ Partial |
| R20 | Bank Reconciliation | 🔴 High | TC-07 | ⚠️ Partial — thiếu test cho toàn bộ 8 trạng thái trong ma trận action |
| R21 | Resubmit | 🔴 High | TC-07, TC-08 | ✅ Covered |
| R22 | Idempotency & Dedup | 🔴 High | TC-09, TC-10, TC-11 | ✅ Covered |
| R23 | Unique transaction identification | 🔴 High | — | ❌ Chưa có (cần test riêng bộ field theo từng loại: Multi Authorize/Capture/Reversal/Refund) |
| R24 | Zero Balance / Token Verification | 🔴 High (do thiếu thông tin — OQ-8) | TC-18 | ⚠️ Partial — chỉ có 1 test case điều kiện theo OQ-8, chưa xác định được mapping MTI/processing_code thật để viết negative/boundary case |

**🔴 Cảnh báo — Requirement Risk High còn gap:**
- **R3/R5 (Incremental Authorize)** — ⚠️ Partial, phụ thuộc OQ-1 chưa được confirm.
- **R17 (Buffer theo MCC)** — ⚠️ Partial, chưa test đủ từng mốc %.
- **R20 (Bank Reconciliation)** — ⚠️ Partial, chưa cover đủ 8 trạng thái đối soát.
- **R23 (Unique transaction identification)** — ❌ Chưa có test case nào.
- **R24 (Zero Balance/Token Verification)** — ⚠️ Partial, **mới phát hiện qua trang Testing Knowledge PBW**, chưa có requirement chính thức nên chưa thể viết đủ test case (phụ thuộc OQ-8).

→ **Chưa đủ điều kiện release** cho tới khi 5 gap trên được bổ sung test case đầy đủ (xem Bước 7, cần viết thêm ~15-20 test case nữa cho các nhánh còn thiếu, đặc biệt R20 với 8 tổ hợp trạng thái, R17 với từng mốc buffer %, và R24 sau khi OQ-8 được confirm).

---

## 8. Summary — Release Readiness

```
📊 Release Readiness Summary — [EA][2025] Preauth Capture & Payment Integration
- Đã đọc: 5 trang Confluence (1 trang gốc + 3 trang con requirement + 1 trang glossary/testing knowledge), 0 ticket Jira (Jira của epic này chưa được điền — OQ-4)
- Requirement: 24 (🔴 High: 11 | 🟡 Medium: 12 | (R15/R16 gộp 1 dòng); R24 mới thêm sau khi đọc Testing Knowledge PBW)
- Test case: 19 (mới cover phần lõi Risk High; còn thiếu ~15-20 test case cho R1,R2,R4,R6,R7,R8,R12,R14,R15/16,R17,R19,R20,R23,R24 đầy đủ happy+negative+boundary)
- Coverage Risk High: 6/11 requirement High đã Covered đầy đủ (R9,R10,R11,R13,R21,R22); 4/11 mới Partial (R3/R5, R17, R20, R24); 1/11 (R23) chưa có test case nào
- Kết luận: ❌ CHƯA sẵn sàng release
  Lý do:
  1. OQ-1 (Incremental Authorize có bật thật hay không) chưa được confirm — đây là risk cao nhất vì có thể miss toàn bộ 1 flow hoặc test sai kịch bản.
  2. OQ-2 (Fund/Bundle Reconciliation) hoàn toàn chưa có thiết kế — không thể đánh giá risk lẫn viết test case.
  3. OQ-8 [mới]: Zero Balance/Token Verification có dấu hiệu tồn tại thật trong hệ thống (qua evidence Slack) nhưng không có requirement/mapping chính thức nào — cần confirm gấp trước khi coi là "đã cover" hay "ngoài scope".
  4. Traceability Matrix còn 5 requirement Risk High ở trạng thái ⚠️ Partial hoặc ❌ chưa có test case (R3/R5, R17, R20, R23, R24).
  5. Risk Analysis chính thức (mục 8 trang gốc) và Jira/Owner (OQ-3, OQ-4) đang trống — không có ai sign-off chính thức về rủi ro Fund Lost/Security/KYC/PII.
```

**Việc cần làm trước khi có thể kết luận "sẵn sàng release":**
1. Confirm OQ-1 → OQ-9 với team/PO (đặc biệt OQ-1, OQ-2, OQ-5, OQ-8 — ảnh hưởng trực tiếp scope & fund risk).
2. Bổ sung test case cho 5 requirement Risk High còn gap (R3/R5, R17, R20, R23, R24) — ước tính thêm 15-20 test case.
3. Điền đầy đủ mục Risk Analysis (mục 8) và Stakeholders/Owner/Jira ở trang gốc để có sign-off chính thức.
4. Nếu Zero Balance (R24) xác nhận có trong scope → làm rõ với dev bảng mapping MTI/processing_code chính thức, viết bổ sung PRD/risk/test case đầy đủ như các flow khác (không chỉ 1 test case điều kiện như hiện tại).
