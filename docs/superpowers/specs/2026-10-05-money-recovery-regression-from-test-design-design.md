# Thu hồi tiền — regression tự động sinh từ bộ test design đã duyệt

## Bối cảnh

Bộ test design Thu hồi tiền (`apps/ce_workflow_agent/docs/features/test_design/money_recovery.md`,
v2) có 121 testcase. Ngày 2026-10-04 người vận hành chuyển toàn bộ 86 case "Chờ duyệt" sang
"Đã duyệt"; 35 case "Chờ PO/dev" giữ nguyên. Regression hiện tại của Thu hồi tiền có 14 case viết
tay trong `app.py` (`REGRESSION_CASES["money-recovery"]`: TC-01 → 04, TC-16 → 25).

Phong toả số dư đã làm xong mô hình này (spec
`docs/superpowers/specs/2026-10-04-freeze-regression-from-test-design-design.md`, Đợt 1: 29 case,
19 PASS / 10 FAIL do sản phẩm). Thu hồi tiền làm theo cùng mô hình và dùng chung phần lõi.

Yêu cầu: tự động hoá 82 case đã duyệt (86 trừ 4 case test tay), đúng kết quả mong đợi trong file.

## Quyết định

1. **File test design là nguồn duy nhất của nội dung testcase.** Tab Automation Test của
   `money-recovery` dựng case từ các dòng "Đã duyệt" của file (mã, tiêu đề, dữ liệu, các bước, kết
   quả mong đợi, ưu tiên, nhóm theo scenario) qua `service_test_design.approved_testcases()`.
   Không chép text testcase vào code. Case "Đã duyệt" chưa có handler hiện "Chưa tự động hoá".
2. **Tách lõi dùng chung, Phong toả giữ nguyên hành vi.**
   - `regression_core.py` (mới): registry handler theo feature, `Ctx`, `summarize`, `run_case`
     (timeout 300s, trace + ảnh chụp khi lỗi với dump giới hạn 30s, khoá chạy tuần tự, chặn
     `CS_URL` không phải host `qc-`). Lấy nguyên từ phần đầu `regression_freeze.py`.
   - `test_fixture.py` (mới): tạo user test (đăng ký với retry khi trùng SĐT → KYC → NFC → nạp
     tiền, kiểm tra returncode), sinh file chứng từ. Lấy nguyên từ `freeze_fixture.py`; thêm
     `fund_mmf(user_id, amount)` (gửi MMF) và để fixture của từng feature tự thêm bước riêng.
   - `regression_freeze.py`, `freeze_fixture.py` import lại từ lõi; tên công khai cũ
     (`rf.HANDLERS`, `rf.run_case`, `ffix.FreezeFixture`, `ffix.FixtureError`...) vẫn dùng được.
     Toàn bộ test Phong toả hiện có phải PASS không sửa nội dung kiểm tra.
3. **Phần riêng Thu hồi tiền.**
   - `recovery_form.py` (mới): thao tác Playwright trên màn Thu hồi tiền — form tạo đơn lẻ, form
     hàng loạt, danh sách, chi tiết, trang Phê duyệt. Selector dựa trên DOM đã verify trong
     `browser_recovery.py` và lượt khảo sát chỉ đọc 04/10; không đổi hành vi hàm cũ của
     `browser_recovery.py`.
   - `regression_recovery.py` (mới): `HANDLERS` cho `TC-MR-xxx`, helper kiểm tra riêng.
   - `RecoveryFixture` (trong `regression_recovery.py` hoặc file riêng nếu lớn): User A (ví
     100.000đ, mới cho mỗi case ghi), User B (ví nhận cho Loại 8), User M (MMF 50.000đ), User F
     (có phong toả 10.000đ/20.000đ tạo bằng `freeze_form` + form Phong toả).
4. **Nối vào web app giống Phong toả.** `app.py` dựng case TC-MR, lịch sử chạy chung
   `.data/regression_runs.sqlite3`, route Run dispatch mã `TC-MR-` sang `regression_recovery`.
   Template: ô chọn từng case + "Run đã chọn" + "Chọn tất cả", không nút Run nhóm
   (`case_select` áp dụng cho `freeze-balance` và `money-recovery`), nút Run từng case và "Run
   tất cả" giữ nguyên, lần chạy gần nhất lấy từ server.
5. **Case cũ bị thay** (`RECOVERY_LEGACY_REPLACED_BY`, cùng quy tắc với Phong toả: ẩn khi mọi
   TC-MR thay thế vừa "Đã duyệt" vừa có handler), theo cột "Đã có" của file:
   TC-01 ← TC-MR-001; TC-16 ← 005; TC-18 ← 007; TC-19 ← 008; TC-20 ← 009; TC-21 ← 010, 023, 060;
   TC-22 ← 011; TC-23 ← 012; TC-24 ← 013; TC-25 ← 014; TC-03 ← 069; TC-04 ← 102, 114.
   TC-02 và TC-17 ở lại (case thay thế 006, 051, 056 đang Chờ dev).
6. **Dữ liệu test.**
   - Case ghi dùng user robot tự tạo; số tiền thu hồi ≤ 10.000đ.
   - User dùng chung 250505000000976 chỉ để tra cứu/lọc, không tạo yêu cầu trên user này.
   - Dữ liệu cố định: UserID 999999999999999; TransID 123456789 và "abc"; TransID thật không thu
     hồi được 260818000001295.
   - Case cần xem chi tiết/lịch sử tự tạo ticket của chính nó trước, không dựa vào ticket có sẵn.
   - File chứng từ dưới 1MB (QC chặn khoảng 1MB, phát hiện ở Phong toả TC-FB-031).
   - File hàng loạt: tải template trên modal, điền bằng cách sửa XML của sheet trong file xlsx,
     không lưu lại bằng openpyxl (file do openpyxl lưu từng làm backend trả HTTP 500).
7. **An toàn cho thao tác duyệt/xử lý (Đợt 4)** — người vận hành cho phép (2026-10-04):
   - Robot chỉ bấm Duyệt / Chấp thuận / Từ chối / Xử lý trên yêu cầu do chính case đó vừa tạo,
     xác định bằng Request ID.
   - Trước mỗi lần bấm, hàm chặn đọc lại UserID của ticket trên màn hình; không phải user robot
     tạo trong lần chạy → case FAIL "từ chối thao tác trên dữ liệu không phải của robot".
   - Xử lý hàng loạt chỉ tick đúng các dòng có Request ID của robot, không dùng chọn tất cả.
   - Thiếu vai trong chuỗi duyệt → FAIL ở bước chuẩn bị "thiếu quyền duyệt bước X"; robot không
     đổi tài khoản. Đầu Đợt 4 có khảo sát chỉ đọc chuỗi duyệt và vai của tài khoản hiện tại.
8. **Bug không bị che.** Kết quả mong đợi theo nghiệp vụ trong file; case lệch FAIL và ghi mã
   BUG-MR nếu file có. Lỗi đã biết của QC có thể làm FAIL: không lưu file đính kèm (TC-MR-118),
   giới hạn upload khoảng 1MB.
9. **Phân loại FAIL:** lỗi chuẩn bị dữ liệu (FAIL ở bước chuẩn bị, ghi lý do) / lệch sản phẩm
   so với test design / lỗi automation (phải sửa) / lỗi môi trường (mạng, VPN — chạy lại, không
   tính là kết quả sản phẩm).

## Phân kỳ triển khai (mỗi đợt có plan riêng, verify live trên QC trước khi sang đợt sau)

| Đợt | Phạm vi | Case |
|---|---|---|
| 1 | Tách lõi; khung tab TC-MR, legacy, route; fixture User A/B/M/F; form tạo đơn lẻ Ví/MMF, validate, TransID, mở phong toả khi thu hồi (UC-MR-01 → 04) | TC-MR-001, 002, 003, 005, 007 → 017, 019 → 030, 032, 033, 035, 039, 041 → 044, 047, 050, 052 → 055, 058 → 064, 068 (49 case) |
| 2 | Danh sách: lọc, sắp xếp, phân trang, xuất Excel/PDF, chi tiết (UC-MR-09 → 11) | TC-MR-102 → 110, 112 → 118 (16 case) |
| 3 | Thu hồi hàng loạt (UC-MR-05) | TC-MR-069, 071, 072, 073, 075, 076, 077, 079, 080, 081 (10 case) |
| 4 | Phê duyệt theo chuỗi, xử lý hàng loạt, thực thi thu hồi và số dư (UC-MR-06 → 08) | TC-MR-083, 087, 090, 091, 092, 093, 097 (7 case) |

Case test tay, không tự động hoá: TC-MR-089, 096, 099 (cần dev giả lập lỗi), TC-MR-120 (kiểm tra
hộp thư email).

## Kiểm thử

- Unit test: lõi sau khi tách (Phong toả PASS nguyên vẹn); dựng case TC-MR từ file; registry chỉ
  chứa mã "Đã duyệt"; legacy ẩn đúng quy tắc; route dispatch TC-MR; fixture (MMF, phong toả,
  lỗi chuẩn bị); hàm chặn thao tác duyệt trên dữ liệu không phải của robot.
- Live: mỗi đợt chạy toàn bộ case của đợt trên QC 2 lần liên tiếp; case đổi PASS/FAIL giữa 2 lần
  mà không có thay đổi sản phẩm phải sửa handler. Kết quả, BUG và Request ID/UserID ghi vào mục
  "Verify Đợt N" của spec này.
- Docs: `money_recovery.md` (mục `## Checklist regression — ...`, không đổi mục Quy trình) và
  `CLAUDE.md`.

## Ngoài phạm vi

- 35 case "Chờ PO/dev": thêm khi được duyệt.
- 4 case test tay ở trên và test phân quyền.
- Commit: chỉ khi người vận hành đồng ý.

## Verify Đợt 1 — dò DOM sống (Task 3, 2026-10-05)

- API (gốc `https://qc-support.zalopay.vn/v1/cxm/collection/api/cxm-transaction/recover-money/`):
  tạo `POST requests:create` (trước đó `POST evidence:upload` khi bấm Tạo mới), danh sách
  `GET requests:read`, `GET users:read?user_id=…` (gọi cả cho User ID nhận tiền 181203000001502),
  `GET trans-info:read?trans_id=…&info_type=4`, `GET unfreeze-balance-tickets:read?user_id=…`,
  `GET request-types:read`. `users:read` trả `{"data": {user_id, name, domain, phone_number,
  balance, frozen_balance}}` (số dạng chuỗi) — cả khi nguồn MMF (form tự hiện "Số dư MMF: 0",
  "Trạng thái MMF: Blocked" từ API khác).
- Cột danh sách thật: ID, Nội dung yêu cầu, Nguồn tiền, Ngày tạo yêu cầu, Trạng thái, Người tạo,
  Người phê duyệt. Phân trang "1-10 of 32 items". Link chi tiết ở cột Nội dung yêu cầu
  (`a[href="request/{id}"]`, target _blank), cột ID là chữ thường.
- Nhãn trang chi tiết thật (`<span class="ant-typography"><strong>Nhãn</strong></span>` + input/
  textarea readonly; nhãn bắt buộc có " *"): Người tạo yêu cầu, Ngày yêu cầu, Nguồn tiền cần thu
  hồi, Loại yêu cầu, Bộ phận tạo yêu cầu (giá trị "CS - Phòng CSKH"), Phòng ban / Merchant / Bank
  gây lỗi (giá trị là mã, vd "CS"), TransID, Ngày giao dịch, User ID cần thu hồi, User ID nhận
  tiền, Số tiền thu hồi, Số tiền đã thu hồi, Số tiền còn lại, Số eform, Chứng từ đính kèm, Mô tả
  chi tiết giao dịch, Ghi chú (form tạo gọi là "Mô tả"). Bảng lịch sử: ID, Date, Actor, Role,
  Action, Comment. Nút: Xử lý, Tải file.
- Khác so với bản đầu recovery_form.py:
  - `dropdown_opens`/`dropdown_options`: Escape khi không có dropdown mở (bấm select đang khoá)
    ĐÓNG modal → thêm `_close_dropdown()` (bấm tiêu đề modal, Escape chỉ khi dropdown còn mở).
  - Bộ phận tạo yêu cầu và Phòng ban gây lỗi là antd AutoComplete (không phải Select): giá trị nằm
    trong input và là MÃ ("CS", "BC", "WALLET"), option bị lọc theo chữ trong ô, Escape xoá chữ →
    thêm `AUTOCOMPLETES`; `value()` đọc input; `select_text()` xoá ô trước khi mở list.
  - `dropdown_options`/`select_text`: cuộn list ảo về đầu trước khi đọc (list mở lại ở vị trí
    option đang chọn). Phòng ban gây lỗi: 24 option (23 phòng ban + "Vui lòng chọn" sau MEP).
  - `modal_buttons`: chỉ `.ant-modal-footer button` (bỏ "Click to Upload") → Huỷ, Reset, Tạo mới.
  - `help_lines`: dòng thông tin user không nằm trong `.ant-form-item` mà ở `.ant-row` kế tiếp
    cùng cột → viết lại bằng JS; "Số dư ví: 213,456" (gộp `&nbsp;`); bỏ dòng checkbox.
  - `fill_user`: lọc response `users:read` theo đúng `user_id=` (form gọi thêm cho ví nhận).
  - `freeze_ticket_options`: đọc `.ant-checkbox-group .ant-checkbox-wrapper` ("{Request ID} -
    {số tiền}"); thêm `set_freeze_ticket(page, request_id, checked)`.
  - `field_error`: lỗi TransID là `<span style="color: red">` trong control, không phải
    `.ant-form-item-explain-error` → thêm selector `FIELD_ERROR`.
  - `value("attachment")`: đọc tên file trong danh sách antd Upload.
  - `_search`: ô lọc tìm theo placeholder "Nhập user id cần thu hồi", nút "Search" (không exact,
    bọc `&nbsp;`); `API_MARK = "recover-money"`, `LIST_READ_MARK = "recover-money/requests:read"`.
  - `ticket_count`: đọc tổng ở phân trang ("of N items"), không chỉ đếm dòng trang 1.
  - `open_detail`: bấm link `a[href$="request/{id}"]` ở cột Nội dung yêu cầu; `_DETAIL_JS` đọc
    cặp `strong`/input readonly, bỏ " *" cuối nhãn.
- Yêu cầu tạo khi dò: 10079 — UserID 261005000000002 (user test mới, Ví 100.000đ, loại 4 "Xử lý
  giao dịch lỗi do nội bộ", Bộ phận CS, 1.000đ, bank_test.jpg; trạng thái
  WAITING_FOR_OP_APPROVEMENT, không bấm Xử lý/Duyệt).

## Verify Đợt 1 (2026-10-05)

- Kết quả 2 lần chạy: 33/49 PASS (lần 1) — 34/49 PASS (lần 2, sau khi
  chạy lại TC-MR-044 bị lỗi chuẩn bị dữ liệu tạm thời). Sau khi sửa 2 lỗi automation bên dưới, chạy
  trọn lần 3: 34/49 PASS, đúng 15 FAIL như lần 2 với cùng nội dung lỗi. 15 FAIL đều
  ổn định qua cả 3 lần.
- FAIL do sản phẩm lệch test design (14):
  - TC-MR-017 — BUG-MR-08 — danh sách Phòng ban gây lỗi có option rác "Vui lòng chọn".
  - TC-MR-019 — BUG-MR-16 — lỗi bắt buộc là "Please enter User ID cần thu hồi" (tiếng Anh).
  - TC-MR-024 — BUG-MR-04 — nhập User ID không tồn tại: thông tin user cũ (Trang Trang) vẫn hiện,
    không báo lỗi, và form gửi requests:create với User ID 250505000000976 của user trước (automation
    chặn request ở trình duyệt nên không có ticket nào được tạo).
  - TC-MR-025 — BUG-MR-16 — "abc" ở User ID không báo sai định dạng khi rời ô.
  - TC-MR-027 — BUG-MR-01 — "1000.5" thành 10,005.
  - TC-MR-028 — BUG-MR-02 — "-1000" âm thầm thành 1,000, không có thông báo.
  - TC-MR-029 — chưa có mã BUG — Số tiền 0 không có lỗi dưới ô; backend trả lỗi chung
    "FailedPrecondition:Nhập thông tin sai định dạng, vui lòng nhập lại." (không tạo ticket).
  - TC-MR-035 — BUG-MR-07 — sửa Số tiền thành 0 thì Số tiền còn lại vẫn 1,000.
  - TC-MR-042 — BUG-MR-07 — Huỷ rồi mở lại, Số tiền thu hồi vẫn giữ 5,000.
  - TC-MR-043 — BUG-MR-07 (Số tiền còn lại -9,000 sau Reset) + chưa có mã BUG (Ngày yêu cầu đổi
    sang giờ mới khi bấm Reset).
  - TC-MR-010, TC-MR-060 — chưa có mã BUG — Mô tả chi tiết giao dịch của loại 6 và 10 lưu nguyên chữ
    "Thu hồi từ yêu cầu {{ticket_id}}", không thay bằng ID ticket (ticket cũ 10069 ngày 16/09 vẫn thay
    đúng).
  - TC-MR-061 — BUG-MR-06 — xoá TransID sau khi tra cứu: Ngày giao dịch, User ID nhận tiền
    (250505000000976), Số tiền đã thu hồi (10000) không trả về mặc định; Ngày giao dịch vẫn khoá.
  - TC-MR-063 — chưa có mã BUG — đã gõ vào Ngày giao dịch thì "Tạo mới" không làm gì (không gọi
    evidence:upload/requests:create, không thông báo); "abc" không báo sai định dạng. Phần hiển thị
    01/09/2026 (BUG-MR-13) vì vậy chưa kiểm được.
- FAIL do chuẩn bị dữ liệu (1): TC-MR-053 — nạp tiền cho user test không trả TransID thu hồi được;
  cần TransID thật chưa thu hồi (câu hỏi Q8 của test design).
- Lỗi automation đã sửa trong lúc verify:
  - TC-MR-059 (FAIL lần 1, PASS lần 2) — khi chọn Loại 3 sau Loại 2, modal "Tạo yêu cầu thu hồi
    tiền" bị đóng im lặng, đọc Mô tả chi tiết timeout 30s. Nguyên nhân: `recovery_form.select_text()`
    bấm option bằng `click(force=True)` (bấm toạ độ, không chờ option ổn định) nên cú bấm có lúc rơi
    xuống mask ngoài modal. Sửa: bấm thường trước (Playwright chờ option ổn định và nhận click), chỉ
    force khi bấm thường timeout; sau khi chọn, nếu modal đã đóng thì báo lỗi rõ ngay. Chạy lại
    TC-MR-059 3 lần và cả lượt 3: PASS.
  - TC-MR-044 (PASS lần 1, lỗi chuẩn bị dữ liệu lần 2) — nạp tiền ngay sau khi tạo user trả
    returncode 0 "MapDirectoryException ... ZasId not found" (user mới chưa có ZasId ở bookkeeping).
    Sửa trong `test_fixture.py`: chỉ lỗi "ZasId not found" được nạp lại, tối đa 3 lần, cách 3 giây
    (kèm 3 unit test trong `test_freeze_regression.py`). Chạy lại TC-MR-044 và cả lượt 3: PASS.
- Ticket và user test đã tạo (mọi ticket dừng ở bước chờ duyệt WAITING_FOR_OP_APPROVEMENT, không
  bấm Xử lý/Duyệt/Chấp thuận/Từ chối/Mở phong toả):
  - Lần 1: 10098 — 261005000000031 (TC-MR-001), 10099 — 032, 10100 — 033, 10101 — 034,
    10102 — 035, 10103 — 036, 10104 — 037, 10105 — 038, 10106 — 039, 10107 — 040, 10108 — 045,
    10109 — 049, 10110 — 050, 10111 — 054, 10112 — 055, 10113 — 059. User không có ticket: 041,
    042, 043, 044, 047, 051, 057 và User F 058.
  - Lần 2: 10114 — 261005000000060, 10115 — 073, 10116 — 077, 10117 — 078, 10118 — 079,
    10119 — 080, 10120 — 081, 10121 — 082, 10122 — 083, 10123 — 084, 10124 — 089, 10125 — 091,
    10126 — 094, 10127 — 095, 10128 — 098. User không có ticket: 085, 086, 087, 088, 090, 093, 096
    và User F 097. User của TC-MR-044 lỗi nạp tiền không được ghi ra (tạo xong mới lỗi). Chạy lại
    TC-MR-044: 10129 — 099.
  - Lần 3: 10130 — 261005000000100, 10131 — 101, 10132 — 102, 10133 — 103, 10134 — 104,
    10135 — 106, 10136 — 107, 10137 — 108, 10138 — 109, 10139 — 110, 10140 — 115, 10141 — 117,
    10142 — 118, 10143 — 120, 10144 — 121, 10145 — 124. User không có ticket: 111, 112, 113, 114,
    116, 119, 122 và User F 123.
  - (Các số rút gọn là 3 chữ số cuối của 261005000000xxx.)
  - Phong toả của User F (TC-MR-064, không mở): 26100510440405910000, 26100510441805910000 —
    261005000000058; 26100511021905910000, 26100511023305910000 — 261005000000097;
    26100511254005910000, 26100511255605910000 — 261005000000123.
