# Bổ sung testcase cho Freeze Balance & Money Recovery

## Problem

`REGRESSION_CASES["freeze-balance"]` và `REGRESSION_CASES["money-recovery"]` hiện chỉ có 2 TC
mỗi feature, cả 4 TC đều thuộc mục **A. Tạo đơn lẻ** trong `docs/features/freeze_balance.md` /
`docs/features/money_recovery.md`. 3 mục còn lại của Test Process (B. Bulk, C. Mở phong
tỏa/Duyệt hoặc Approve/Reject, D. Filter/Export) chưa có testcase nào — tự động hoá lẫn thủ
công.

## Phạm vi

Bổ sung testcase cho **6 luồng**, ưu tiên theo thứ tự đã chốt (Approve/Reject → Mở phong
tỏa/Duyệt → Bulk → Filter/Export):

1. Money-recovery Approve/Reject — **chỉ docs** (không tự động hoá được)
2. Freeze-balance Mở phong tỏa & Duyệt mở phong tỏa — tự động hoá + docs
3. Freeze-balance Bulk tạo — tự động hoá (cần `openpyxl`) + docs
4. Money-recovery Bulk tạo — tự động hoá (cần `openpyxl`) + docs
5. Freeze-balance Filter/Export — tự động hoá + docs
6. Money-recovery Filter/Export — tự động hoá + docs

Mỗi luồng là 1 task độc lập, làm code (nếu khả thi) và docs CÙNG LÚC trong 1 task — không tách
"viết checklist thủ công trước, tự động hoá sau" (tránh viết doc 2 lần cho cùng 1 luồng).

## Điều tra sống đã thực hiện (2026-09-03, trước khi viết spec này)

Dùng chính tài khoản test hiện tại (`trangtt2@vng.com.vn`, cùng SSO/session với các module khác)
qua `browser_freeze.py`/`browser_recovery.py` thật:

- **Freeze-balance "Mở phong toả" → "Xử lý"**: bấm nút "Mở phong toả" (orange) trên 1 dòng trong
  bảng → modal "Yêu cầu mở phong toả" (form id `unfreezeTicketForm`, field `Lý do` bắt buộc,
  `Chứng từ` tuỳ chọn) → Lưu → API trả `return_code=1, SUCCESS` thật (request_id
  `26090323102801140000`) → nút dòng đó **tự đổi thành "Xử lý"** (cùng tài khoản, cùng phiên,
  không logout/đổi role) → bấm "Xử lý" → modal "Mở phong toả" thật hiện text **"Yêu cầu mở phong
  toả này cần bạn phê duyệt! Nhập mô tả xử lý"** (form id `confirmUnfreezeTicketForm`, field `Mô
  tả` bắt buộc, nút `Từ chối`/`Đồng ý`) — xác nhận **tự động hoá được với 1 tài khoản CS**, không
  cần role khác.
- **Money-recovery "Danh sách cần phê duyệt"**: sau khi `create_request()` tạo 1 yêu cầu mới
  (status "Khởi tạo yêu cầu", `current_approve_by: CREATOR`), vào tab "Phê duyệt" → "Danh sách
  cần phê duyệt" trả về **"No data"** — tài khoản test hiện tại **không có quyền phê duyệt** yêu
  cầu do chính nó tạo (role CREATOR không đồng thời là role phê duyệt cấp 1). Xác nhận **KHÔNG
  tự động hoá được** với tài khoản hiện có.
- **Bulk (cả 2 feature)**: modal "Tạo yêu cầu phong toả hàng loạt" (freeze) có `Bulk Id` tự sinh
  (`FBT_...`), nút "Chọn để tải về" (template) + "Chọn để tải lên" (danh sách), dropdown "Loại
  phong toả", `Chứng từ` tuỳ chọn. Modal "Tạo thu hồi hàng loạt" (money-recovery) có `Bulk Id`,
  template, upload danh sách, `Lý do`, `Chứng từ`. Cả 2 đều cần tải template Excel thật rồi điền
  lại đúng cột — repo **chưa có** thư viện đọc/ghi `.xlsx` (`openpyxl` không có trong
  `requirements.txt`).

## Thiết kế cơ chế từng luồng

### 1. Money-recovery Approve/Reject — chỉ docs

Mở rộng mục **C. Approve/Reject (đơn lẻ)** và **D. Approve Bulk** trong
`docs/features/money_recovery.md` thành checklist thủ công chi tiết hơn (theo đúng convention
lettered manual guide đã áp dụng cho `user_query.md`) — liệt kê từng bước CS agent cần làm thật
trên CXM Tool, không tham chiếu TC id (đúng nguyên tắc "Test Process" đã có trong CLAUDE.md).
Thêm 1 đoạn ghi chú xác nhận thật:

> Đã xác nhận qua live-verify (2026-09-03): tài khoản test hiện tại (`trangtt2`, role CREATOR
> khi tạo yêu cầu) **không có quyền phê duyệt** — trang "Danh sách cần phê duyệt" trả về rỗng dù
> vừa tạo yêu cầu mới. Cần 1 tài khoản có role phê duyệt (trưởng bộ phận trở lên) để tự động hoá
> luồng này — hiện chưa có, KHÔNG tự động hoá ở đợt này.

Không thêm entry `REGRESSION_CASES` mới cho luồng này (không có action thật nào gọi được).

### 2. Freeze-balance Mở phong tỏa & Duyệt mở phong tỏa

Thêm hàm mới trong `browser_freeze.py`:

```python
async def unfreeze_and_approve(request_id, reason="Test tự động - CE Agent regression"):
    """Tìm dòng có Request ID khớp trong bảng, bấm 'Mở phong toả' → điền Lý do → Lưu (bắt response
    thật POST chứa "unfreeze") → chờ nút dòng đó đổi thành 'Xử lý' → bấm → điền Mô tả → 'Đồng ý'
    (bắt response thật). KHÔNG cần đổi tài khoản/role — verify sống 2026-09-03."""
```

Trả về `{"unfreeze_response": ..., "approve_response": ..., "final_status": ...}`. Field id thật
đã xác nhận: `#unfreezeTicketForm_updateUnfreezeReason` (Lý do bước 1),
`#confirmUnfreezeTicketForm_confirmUnfreezeReason` (Mô tả bước 2), nút "Đồng ý"/"Từ chối".

`REGRESSION_CASES["freeze-balance"]` thêm **TC-03**: gọi `create_ticket()` trước để có
`request_id` thật (dùng TC-01's amount nhỏ, tránh động tới case phong tỏa âm), rồi gọi
`unfreeze_and_approve(request_id)` ngay trên ticket đó. Route `freeze_balance_regression_run`
thêm nhánh dispatch theo tc_id (TC-03 gọi `bfsvc.create_ticket()` + `bfsvc.unfreeze_and_approve()`
nối tiếp, khác TC-01/02 chỉ gọi `create_ticket()`) — không đổi behavior TC-01/02 cũ.

Thêm đoạn "Verify qua browser automation thật (ngày thực hiện live-verify)..." vào mục A của
`docs/features/freeze_balance.md`, mở rộng mục C thành checklist đã tự động hoá + tham chiếu TC.

### 3 & 4. Bulk tạo (freeze-balance, money-recovery)

Thêm `openpyxl` vào `apps/ce_workflow_agent/requirements.txt` (thư viện đọc/ghi `.xlsx` thuần
Python, không có dependency hệ thống, phổ biến, không rủi ro bảo mật).

Mỗi module thêm hàm `create_bulk(rows: list[dict])`:
1. Bấm nút mở modal bulk ("Tạo hàng loạt" / "Tạo yêu cầu hàng loạt").
2. Tải template thật qua `page.expect_download()` (context đã có `accept_downloads=True`), lưu
   vào `tempfile.NamedTemporaryFile`.
3. Mở bằng `openpyxl.load_workbook(path)` để đọc ĐÚNG tên cột/thứ tự sheet đầu tiên (không đoán
   theo docs — docs mô tả cột nhưng field id/tên cột thật cần dò trực tiếp từ file tải về).
4. Ghi 1 dòng test data (UserID/Số tiền/Loại.../Lý do... tương ứng theo feature) bằng
   `openpyxl`, lưu ra 1 file tạm khác.
5. `set_input_files()` file vừa ghi vào input "Chọn để tải lên".
6. Bấm nút submit ("Tạo" / "Tạo hàng loạt"), bắt response thật hoặc popup kết quả.

`REGRESSION_CASES` mỗi feature thêm 1 TC bulk mới (freeze: TC-04, money-recovery: TC-03), verify
theo đúng field response/popup quan sát được lúc live-verify (implementer phải dò DOM thật, spec
này không đoán trước nội dung popup kết quả).

Thêm đoạn "Verify qua browser automation thật (ngày thực hiện live-verify)..." vào mục B của cả 2
file docs.

### 5 & 6. Filter/Export (freeze-balance, money-recovery)

Mỗi module thêm hàm `search_and_export(filters: dict)`:
1. Điền field filter tương ứng (freeze: Trạng thái/Thông tin cần tìm/Thời gian tạo;
   money-recovery: Người tạo đề nghị/TicketID/UserID/TransID/Ngày tạo).
2. Bấm "Tìm kiếm"/"Search".
3. Đọc bảng kết quả, verify số dòng > 0 hoặc khớp điều kiện filter cơ bản (không cần assert từng
   cell — chỉ verify luồng search chạy đúng, không lỗi).
4. Bấm "Export" / "DOWNLOAD REPORT", bắt file tải về qua `page.expect_download()`, verify file
   tồn tại và `path().stat().st_size > 0`. Không mở file kiểm tra nội dung chi tiết (ngoài phạm
   vi đợt này).

`REGRESSION_CASES` mỗi feature thêm 1 TC filter/export mới (freeze: TC-05, money-recovery:
TC-04).

Thêm đoạn "Verify qua browser automation thật (ngày thực hiện live-verify)..." vào mục D của cả 2
file docs.

## Error handling

Mọi hàm mới theo đúng pattern hiện có trong `browser_freeze.py`/`browser_recovery.py`: raise
`BrowserFreezeError`/`BrowserRecoveryError` riêng của module, bọc toàn bộ trong
`asyncio.wait_for(..., timeout=...)` (chống treo vô hạn khi cửa sổ mất focus — bug đã gặp thật
nhiều lần trong session trước), lưu debug screenshot+HTML+trace khi lỗi
(`browser_trace.traced_action`), gọi `_session.schedule_idle_close()` ở `finally`. Route mới
trong `app.py` bắt đúng exception class của module tương ứng, raise `HTTPException(400, ...)`.

## Testing

Không có unit test cho browser automation (convention repo) — verify BẮT BUỘC chạy sống qua CS
Tool thật cho từng TC mới, ghi lại kết quả thật (request_id/response thật, không suy đoán) vào cả
`test_steps`/`test_data` (REGRESSION_CASES) và đoạn "Verify qua browser automation thật (ngày)"
trong docs tương ứng. Sau mỗi task vẫn chạy:

```bash
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
git diff --check
```

Mỗi task CHỈ `git add` đúng (các) file đã sửa của task đó (`browser_freeze.py` hoặc
`browser_recovery.py`, `app.py`, `requirements.txt`, đúng 1 file docs/features/*.md) — tuyệt đối
không dùng `git add -A`/`git add .` (repo có rất nhiều file backlog không liên quan đang
uncommitted).
