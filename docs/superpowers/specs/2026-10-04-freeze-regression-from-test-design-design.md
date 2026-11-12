# Phong toả số dư — regression tự động sinh từ bộ test design đã duyệt

## Bối cảnh

Bộ test design Phong toả số dư (`apps/ce_workflow_agent/docs/features/test_design/freeze_balance.md`,
v2) có 93 testcase, người vận hành đã duyệt 58 case (cột Duyệt = "Đã duyệt") trên Claude Doc và
bản duyệt đã được đồng bộ về file (2026-10-04). Regression hiện tại của Phong toả chỉ có 5 case
(`REGRESSION_CASES["freeze-balance"]` TC-01 → TC-05) viết tay trong `app.py`, dùng account dùng
chung `OUTAPP_TICKET_TEST_USER_ID`, kết quả từng bước khai báo cứng.

Yêu cầu: tự động hoá đủ 58 case đã duyệt, đúng kết quả mong đợi trong file.

## Quyết định

1. **File test design là nguồn duy nhất của nội dung testcase.** Tab Regression test của
   `freeze-balance` dựng danh sách case từ các dòng "Đã duyệt" của bảng Testcase trong file:
   mã, tiêu đề, dữ liệu & tiền điều kiện, các bước, kết quả mong đợi, ưu tiên, nhóm theo scenario.
   Không chép text testcase vào `app.py`. 5 entry cũ TC-01 → TC-05 bị thay thế bởi các mã TC-FB
   tương ứng (cột "Đã có" của file chỉ ra ánh xạ).
2. **Code chỉ chứa phần chạy.** Module mới `regression_freeze.py`:
   - `HANDLERS = {"TC-FB-001": coroutine, ...}` — mỗi handler nhận `ctx` (page, fixture dữ liệu),
     thực hiện các bước, trả về danh sách kiểm tra `[{"check", "expected", "actual", "ok"}]`.
   - Thao tác dùng chung (mở form tạo, điền field, đọc lỗi dưới field, đọc popup thông báo, chọn
     danh mục theo TEXT theo bảng mã live, bắt response tạo ticket, tìm dòng theo Request ID, mở
     và duyệt mở phong toả, export) tách thành hàm nhỏ trong `regression_freeze.py`, tái dùng
     selector đã verify trong `browser_freeze.py` (không sửa hành vi các hàm cũ đang dùng).
   - Một case chỉ có trong UI Regression khi vừa "Đã duyệt" trong file vừa có handler; case "Đã
     duyệt" mà chưa có handler hiển thị nhãn "Chưa tự động hoá" (không có nút Run giả lập).
3. **Kết quả hiển thị 1 dòng step cho mỗi case**: cột Bước = "Các bước", cột Mong đợi = "Kết
   quả mong đợi" lấy nguyên từ file; khi Run, cột Thực tế liệt kê từng kiểm tra kèm ✅/❌, trạng
   thái = PASS chỉ khi mọi kiểm tra đạt. Dùng lại cơ chế `data.steps` + `setRowsByKey()` sẵn có
   (key `"run"`).
4. **Dữ liệu test tự chuẩn bị, không dùng account dùng chung.** `FreezeFixture` (cache theo
   process — sống tới khi restart uvicorn; `FreezeFixture.reset()` có sẵn nhưng chưa nối vào nút
   "Run tất cả", nên shared user chỉ được thay khi `mark_dirty()` báo user đó đã có ticket):
   - User A: tạo user mới (`ulcsvc.register_by_phone`, SĐT sinh ngẫu nhiên như User Query TC-17),
     nạp 100.000đ qua `bkksvc.add_cash`, kiểm tra có ZasID trên form tạo.
   - User B: tạo user mới, không nạp tiền (số dư 0đ).
   - Case làm thay đổi số dư (tạo phong toả dương) tạo user riêng khi cần số dư chính xác
     (TC-FB-003, 005, 007, 009, 066).
   - File chứng từ và file bulk sinh tự động trong `.data/regression_freeze_files/` (pdf kích
     thước chính xác 2,9MB/3,1MB, file đủ 8 định dạng, file bulk từ template thật tải qua UI
     để giữ đúng format backend validate — không re-save bằng openpyxl vì backend từng trả 500).
   - Nếu tạo user/nạp tiền thất bại: case FAIL ở bước chuẩn bị dữ liệu, ghi rõ lý do, không chạy
     tiếp trên dữ liệu sai.
5. **Kiểm chéo số dư** đọc card Thông tin tài khoản qua `browser_userquery` (Số dư khả dụng, Số
   dư bị phong toả) cho TC-FB-009/066.
6. **Lịch sử chạy** lưu SQLite `.data/regression_runs.sqlite3` (tc_id, bắt đầu, thời gian chạy,
   PASS/FAIL, tóm tắt) — nền cho đo impact; regression tab hiển thị "Lần chạy gần nhất" từ đây.
7. **Bug đã biết không bị che**: kết quả mong đợi theo nghiệp vụ; case dính BUG-FB-xx sẽ FAIL và
   phần Thực tế hiển thị mã bug ghi trong file.
8. **An toàn**: chỉ chạy trên QC; mọi thao tác ghi chỉ trên user test tự tạo; mỗi handler có
   timeout tổng (`asyncio.wait_for`) và để lại trace/screenshot khi lỗi như các module hiện có.

## Phân kỳ triển khai (mỗi đợt verify live trên QC trước khi sang đợt sau)

| Đợt | Phạm vi | Case |
|---|---|---|
| 1 | Khung (parser case từ file, registry, route, UI, lịch sử chạy), fixture dữ liệu, form tạo đơn lẻ và validate | TC-FB-001 → 033, 036 (29 case đã duyệt) |
| 2 | Phong toả hàng loạt và 2 template | TC-FB-037, 038, 039, 042, 043, 046, 047, 061 |
| 3 | Mở phong toả, duyệt, số dư sau khi mở | TC-FB-056, 060, 065, 066, 068 |
| 4 | Tìm kiếm, lọc, phân trang, export, chi tiết, lịch sử | TC-FB-070 → 085 |

## Kiểm thử

- Unit test: dựng case từ file (chỉ lấy "Đã duyệt", đúng cột, nhóm theo scenario); registry chỉ
  chứa mã có trong file; kết quả kiểm tra → status/actual; lịch sử chạy ghi và đọc lại; route trả
  404 cho mã không có handler.
- Live: mỗi đợt chạy toàn bộ case của đợt trên QC, ghi kết quả thật vào phần "Verify" của spec
  này; case FAIL phải phân biệt được lỗi automation hay bug sản phẩm trước khi đóng đợt.

## Ngoài phạm vi

- 27 case "Chờ duyệt" và 8 case "Chờ PO": thêm khi được duyệt.
- Case phải test tay (ZMS, email, giả lập lỗi ZAS) và test phân quyền.

## Verify Đợt 1 (2026-10-04) — dò DOM sống (Task 6)

- Cột danh sách (bảng ticket đơn lẻ, `freeze_form.find_row`): `Tác vụ`, `Request ID`, `Zas ID`, `User ID`, `Số dư ví`, `Số tiền yêu cầu`, `Số tiền phong toả`, `Thời hạn phong toả`, `Loại phong toả`, `Thời gian tạo`, `Người tạo`, `Thời gian cập nhật`, `Người cập nhật`, `Lý do`, `Trạng thái`, `Mô tả chi tiết`, `Mã lỗi`. Dưới bảng này có bảng bulk (FBT_/UFB_) cũng lọc theo UserID — chỉ đọc/đếm bảng đơn lẻ (`ticket_count`).
- Nhãn chi tiết (`freeze_form.open_detail`): `UserId`, `Trạng thái`, `Số điện thoại`, `Ngày tạo`, `Số tiền yêu cầu phong toả`, `Số tiền phong toả`, `Loại phong toả`, `Người tạo`, `Thời hạn phong toả`, `Ngày xử lý`, `Lý do`, `Người xử lý`, `Mô tả chi tiết`, `Nội dung xử lý`, `Nguồn yêu cầu`, `Gửi zms khi mở phong toả`, `Chứng từ đính kèm`. Không có nhãn `Mô tả` (dùng `Mô tả chi tiết`).
- Chi tiết mở thành trang riêng CÙNG tab (`.../freeze_balance_module/ticket-detail/<Request ID>`), không phải modal/drawer/tab mới; mở bằng link Request ID (nút "Xem chi tiết" chỉ có ở ticket đã đóng, ticket đang phong toả hiện "Mở phong toả").
- Số tiền ở danh sách không định dạng ("1000"), ở chi tiết có định dạng ("1,000"). Thời gian dạng `HH:MM:SS - dd/mm/YYYY`.
- `CREATE_CALL_MARK = "ticket:create"` đúng — URL thật `POST https://qc-support.zalopay.vn/v1/cxm/collection/api/cxm-transaction/freeze-balance/ticket:create`.
- User tạo mới (KYC + NFC + nạp 100.000đ) có ZasID; Số dư ví hiển thị "100,000".
- Bug sản phẩm quan sát được:
  - Số tiền 0 không bị FE chặn, không có lỗi dưới ô; response HTTP 200 với `{"error": {"code": 2, "error_message": "blockade record failed: INVALID_ARGUMENT - Invalid amount must greater then 0"}}`, thông báo "Tạo ticket thất bại" — nhưng VẪN lưu 1 ticket hỏng (số tiền 0, Trạng thái/Tác vụ "Tất cả", trang chi tiết trống). Response không có request_id → kết luận "không tạo ticket" phải đếm danh sách (`ticket_count`), không dựa vào response.
  - Xoá trắng ô Số tiền tự thành "0".
  - Ô "Đóng băng trong (ngày)" nhận chữ/ký tự khi gõ, để trống hoặc 0 không báo lỗi.
  - Ô Số tiền mất focus sau mỗi phím (input render lại).
- Ticket tạo ngoài ý muốn (do submit số tiền 0) trên user test 261004000000001: `26100411522605910000`, `26100411565205910000`.
- Helper chưa verify sống ở thời điểm dò DOM Task 6 (`download_attachment`, nhánh upload hợp lệ của `upload`/`upload_count`, `submit` nhiều lần bấm / `button_busy=True`) đã được verify sống ở Task 9–10: TC-FB-030, TC-FB-032, TC-FB-036 PASS; `download_attachment` tải lại chứng từ của 1 ticket cũ cho đúng kích thước file.

## Verify Đợt 1 (2026-10-04)

- Tên cột danh sách / nhãn chi tiết thật: như mục "dò DOM sống (Task 6)" ngay trên (17 cột danh sách từ `Tác vụ` tới `Mã lỗi`; nhãn chi tiết dùng `Mô tả chi tiết`, `Chứng từ đính kèm`; chi tiết mở cùng tab qua link Request ID).
- Kết quả 2 lần chạy: 19/29 PASS ở cả 2 lần chạy trọn 29 case liên tiếp qua route Run (lần 1 20:38–20:50, lần 2 21:25–21:41), không case nào đổi PASS/FAIL giữa 2 lần. Mọi case FAIL cho cùng các kiểm tra ❌ ở cả 2 lần (trừ 2 case ở mục automation bên dưới, đã chạy lại 2 lần sau khi sửa: ra đúng FAIL sản phẩm như lần 1).
- FAIL do bug sản phẩm (hoặc lệch so với test design):
  - TC-FB-001 — ticket "Đã phong toả" chỉ có "Mở phong toả" ở cột Tác vụ; "Xem chi tiết" chỉ có ở ticket đã đóng. Lệch giữa sản phẩm và test design, cần PO chốt.
  - TC-FB-010 — BUG-FB-05 — không hiện "UserID không chính xác"; form chỉ báo "Không lấy được thông tin số dư" dưới Số dư ví. Các kiểm tra còn lại đạt (chặn tại ZasID, không gọi ticket:create).
  - TC-FB-014 — BUG-FB-01 — gõ "1000.5" thành 10,005.
  - TC-FB-016 — số tiền 0 không bị chặn, không có lỗi dưới Số tiền; báo "Tạo ticket thất bại" (response `INVALID_ARGUMENT … amount must greater then 0`, không có request_id) nhưng vẫn lưu 1 ticket hỏng trên danh sách.
  - TC-FB-019 — xoá trắng Số tiền tự về "0", bấm Tạo cũng lưu 1 ticket hỏng như TC-FB-016, không có lỗi dưới ô.
  - TC-FB-020 — BUG-FB-04 — "abc", "1000.5", " 500 " đều không có lỗi dưới Số ngày; "abc" và "1000.5" không tạo ticket, " 500 " được nhận là 500 ngày và tạo ticket thật.
  - TC-FB-024 — lỗi riêng, chưa có mã BUG trong test design — để trống Số ngày không báo lỗi, tạo ticket "Đã phong toả" không có thời hạn (không tự hết hạn).
  - TC-FB-025 — thứ tự Lý do khác bảng mã ở 3 nhánh (Merchant, FA, CS); nội dung option đúng ở cả 10 nhánh.
  - TC-FB-029 — QC không lưu chứng từ: 8/8 file upload thành công (200, `return_code 1`) nhưng `upload-file` trả `data: null`, ticket lưu `attachment ","`, trang chi tiết không có file nào để tải lại. Theo dữ liệu QC, lỗi bắt đầu khoảng 2026-09-04.
  - TC-FB-031 — QC từ chối file trên ~1MB (nginx HTTP 413, thông báo chung "Tải lên thất bại", file kẹt ở trạng thái uploading); FE không chặn file 3,1MB. Hint ghi "dưới 3MB".
  - Ghi thêm (không thành case FAIL riêng): TC-FB-015 PASS khi gõ phím, nhưng dán "-1000" vẫn bị bỏ dấu thành 1,000 (BUG-FB-02, ghi ở dòng ℹ️).
- FAIL do automation đã sửa trong lúc verify:
  - Lần 2 bị mạng nội bộ (VPN) rớt giữa chừng, cả trong lúc chạy lại (ERR_INTERNET_DISCONNECTED, ERR_NETWORK_CHANGED, gRPC "Network is unreachable"); lần 2 được chạy lại trọn 29 case sau khi mạng có lại. Đây là lỗi môi trường, không phải case không ổn định, nhưng lộ ra 2 điểm yếu đã sửa:
  - TC-FB-020 (lần 2 trước khi chạy lại) — case timeout 300s rồi `_dump_debug` (screenshot + `page.content()`) treo thêm ~11 phút, giữ request Run tới 986s — bọc dump bằng `asyncio.wait_for(..., DEBUG_DUMP_TIMEOUT_S=30)` trong `regression_freeze.py`.
  - TC-FB-024 (lần 2) — `RegisterByPhone` trả `ALREADY_EXISTS` cho SĐT ngẫu nhiên (trùng user QC có sẵn), case FAIL ở bước chuẩn bị dữ liệu — `freeze_fixture.fresh_user()` thử lại tối đa 3 lần (`REGISTER_ATTEMPTS`) với SĐT mới, chỉ cho lỗi ALREADY_EXISTS. Sau khi sửa, chạy lại TC-FB-024 2 lần: FAIL đúng lỗi Số ngày để trống như lần 1.
  - TC-FB-031 (lần 2) — `Page.goto` timeout do ERR_NETWORK_CHANGED; chạy lại 2 lần: FAIL đúng HTTP 413 như lần 1. Không sửa code.
- Ticket test đã tạo (mọi phong toả còn hiệu lực, không duyệt/mở phong toả; không dùng OUTAPP_TICKET_TEST_USER_ID):
  - Lần 1: 26100420384905910000 — 261004000000033; 26100420391505910000 — 261004000000034; 26100420393405910000 — 261004000000035; 26100420395505910000, 26100420401005910000 — 261004000000036; 26100420403105910000 — 261004000000037; 26100420405205910000 — 261004000000038; 26100420414605910000 — 261004000000040; 26100420434305910000 — 261004000000041; 26100420452405910000 — 261004000000043 (Số ngày " 500 "); 26100420454705910000 — 261004000000044 (Số ngày trống, không thời hạn); 26100420475205910000 — 261004000000046; 26100420481505910000 — 261004000000047; 26100420483705910000 — 261004000000048; 26100420494505910000 — 261004000000049; 26100420502705910000 — 261004000000050.
  - Lần 2: 26100421250005910000 — 261004000000061; 26100421252605910000 — 261004000000062; 26100421254405910000 — 261004000000063; 26100421260605910000, 26100421262005910000 — 261004000000064; 26100421264305910000 — 261004000000065; 26100421270305910000 — 261004000000066; 26100421281105910000 — 261004000000068; 26100421300405910000 — 261004000000069; 26100421314605910000 — 261004000000071 (Số ngày " 500 "); 26100421335905910000 — 261004000000073; 26100421342205910000 — 261004000000074; 26100421344505910000 — 261004000000075; 26100421395705910000 — 261004000000076; 26100421404005910000 — 261004000000077.
  - Chạy lại TC-FB-024: 26100421415405910000 — 261004000000078; 26100421424405910000 — 261004000000079 (đều không thời hạn).
  - Lần 2 bị gián đoạn (trước khi chạy lại): 26100420510805910000 — 261004000000051; 26100420513305910000 — 261004000000052; 26100420515105910000 — 261004000000053; 26100420521405910000, 26100420522905910000 — 261004000000054; 26100420525005910000 — 261004000000055; 26100420531205910000 — 261004000000056; 26100420540505910000 — 261004000000057; 26100420555905910000 — 261004000000058.
  - Ticket hỏng số tiền 0 (TC-FB-016/019; response không có Request ID nên chỉ biết qua danh sách của user): lần 1 trên 261004000000039, 261004000000042; lần 2 bị gián đoạn trên 261004000000045, 261004000000059; lần 2 trên 261004000000067, 261004000000070.
