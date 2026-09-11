# TPE — Xuất PDF/Excel với verify data khớp UI-file

## Problem

`tpe-transaction` (TPE - Thông tin giao dịch) hiện chỉ có các TC tra cứu thuần (TC-01..06, TC-09)
— không có TC nào test tính năng xuất file. `freeze-balance`/`money-recovery` đã có TC
filter+export tương tự (TC-05/TC-04) nhưng cơ chế verify ở đó CHỈ kiểm tra "file tải về, size >
0 byte" — không đọc lại nội dung file để đối chiếu với UI. Yêu cầu lần này cho TPE chặt hơn: xuất
ra PDF và Excel, rồi verify dữ liệu trong file thực sự khớp với dữ liệu đang hiển thị trên UI.

## Phạm vi

- 2 TC mới cho `tpe-transaction`: **TC-10 "Xuất kết quả tra cứu ra PDF"** và **TC-11 "Xuất kết
  quả tra cứu ra Excel"**. Mỗi TC tự search riêng theo UserID (giống TC-01), không phụ thuộc TC
  khác đã chạy trước.
- Verify: **số dòng kết quả** (UI vs file) và **dữ liệu dòng đầu tiên** (UserID/Mã giao dịch/
  Trạng thái — UI vs file), theo đúng 2 tiêu chí người vận hành đã chọn.
- Ngoài phạm vi: không sửa freeze-balance/money-recovery's export hiện có (vẫn giữ mức verify
  "file > 0 byte" như cũ) — đây là 1 mức verify MỚI, chặt hơn, chỉ áp dụng cho 2 TC mới này.
- Ngoài phạm vi: không tự động hoá filter theo khoảng thời gian/kênh thanh toán trước khi export
  — search đơn giản theo UserID là đủ để có ≥1 dòng kết quả làm data verify.

## Giới hạn đã biết trước khi code

Tôi (Claude) không có phiên trình duyệt thật để tự dò DOM — mọi locator dưới đây viết theo quy
ước đã chứng minh đúng ở các module khác (`get_by_role("button", name=..., exact=True)`, tránh
panel dropdown antd ẩn, v.v.) nhưng **CHƯA được xác nhận sống**. Giống mọi module `browser_*.py`
khác trong repo này, code này cần **1 lần chạy thật** (bấm "▶ Run" ở tab Regression, quan sát cửa
sổ Chromium hiện, hoặc dùng `docs/superpowers/skills/automating-antd-apps` để dò DOM sống nếu
locator đoán sai) trước khi coi là đã verify — nếu tên nút/cấu trúc file xuất ra khác giả định
dưới đây, sửa lại `browser_tpe.py` và cập nhật docstring theo đúng pattern "Verify thật ngày X"
đã dùng cho các TC khác.

## Kiến trúc

### 1. `browser_tpe.py` — 2 hàm mới

```python
async def search_and_export_excel(user_id):
    """Tra cứu theo UserID (giống search_transactions), đọc dữ liệu UI (row_count/headers/
    first_row) từ CHÍNH bảng đã dùng ở search_transactions(), bấm 'Xuất Excel', tải file, đọc
    lại bằng openpyxl, trả về cả 2 phía UI và file để app.py đối chiếu."""
    ...
    # Sau bước search (dùng lại đúng logic đọc bảng của search_transactions — info_type cố định
    # "UserID"):
    export_btn = page.get_by_role("button", name="Xuất Excel", exact=True)
    async with page.expect_download() as download_info:
        await export_btn.click()
    download = await download_info.value
    export_path = Path(tempfile.gettempdir()) / f"tpe_export_{os.getpid()}.xlsx"
    await download.save_as(str(export_path))
    export_file_size = export_path.stat().st_size

    wb = openpyxl.load_workbook(str(export_path))
    ws = wb.active
    file_headers = [str(c.value) if c.value is not None else "" for c in ws[1]]
    file_data_rows = list(ws.iter_rows(min_row=2, values_only=True))
    file_first_row = [str(v) if v is not None else "" for v in file_data_rows[0]] if file_data_rows else []

    return {
        "ui_total_rows": ui_total_rows, "ui_headers": ui_headers, "ui_first_row": ui_first_row,
        "file_total_rows": len(file_data_rows), "file_headers": file_headers,
        "file_first_row": file_first_row, "export_file_size": export_file_size,
    }


async def search_and_export_pdf(user_id):
    """Giống search_and_export_excel() nhưng xuất PDF — đọc lại bằng pdfplumber. KHÔNG assume
    PDF có cấu trúc bảng ổn định để trích cell theo vị trí (nhiều tool xuất PDF ở dạng in ấn,
    không phải bảng thật) — chỉ trích TOÀN BỘ text của trang, verify bằng cách kiểm tra các giá
    trị UI đã biết (UserID, Trạng thái) có xuất hiện dưới dạng substring trong text đó không, và
    đếm số dòng qua đếm số lần UserID/pattern dòng xuất hiện KHÔNG khả thi đáng tin cậy — nên
    row_count từ PDF chỉ lấy được nếu pdfplumber trích được ≥1 bảng qua `page.extract_table()`,
    ngược lại trả None và app.py bỏ qua so sánh row_count cho nhánh PDF (chỉ so first_row)."""
    ...
    export_btn = page.get_by_role("button", name="Xuất PDF", exact=True)
    async with page.expect_download() as download_info:
        await export_btn.click()
    download = await download_info.value
    export_path = Path(tempfile.gettempdir()) / f"tpe_export_{os.getpid()}.pdf"
    await download.save_as(str(export_path))
    export_file_size = export_path.stat().st_size

    with pdfplumber.open(str(export_path)) as pdf:
        full_text = "\n".join(page.extract_text() or "" for page in pdf.pages)
        table = pdf.pages[0].extract_table()
    file_total_rows = (len(table) - 1) if table else None  # trừ 1 dòng header nếu trích được bảng

    return {
        "ui_total_rows": ui_total_rows, "ui_headers": ui_headers, "ui_first_row": ui_first_row,
        "file_total_rows": file_total_rows, "file_text": full_text,
        "export_file_size": export_file_size,
    }
```

Cả 2 hàm dùng chung cách lấy dữ liệu UI (search theo `info_type="UserID"`, đọc
`.ant-table-tbody tr.ant-table-row` — y hệt `search_transactions()`), bọc trong
`asyncio.wait_for(..., timeout=SEARCH_TIMEOUT_S)` + `browser_trace.traced_action(...)` +
screenshot/HTML dump khi lỗi, đúng pattern mọi hàm khác trong file này.

### 2. Dependency mới

Thêm `pdfplumber>=0.10` vào `apps/ce_workflow_agent/requirements.txt` (đọc PDF — chưa có lib
đọc PDF nào trong repo). `openpyxl` đã có sẵn, không cần thêm.

### 3. Config + REGRESSION_CASES trong app.py

```python
TPE_EXPORT_TC_CONFIG = {"TC-10": "pdf", "TC-11": "excel"}
```

`TPE_TC_OVERRIDE_FIELDS` (đã có, generic theo slug) — thêm 2 entry mới, cùng shape TC-01 (chỉ
`user_id`, KHÔNG có field export-format vì đó là thứ định danh TC, giống lý do `info_type` không
overridable):

```python
"TC-10": [{"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()}],
"TC-11": [{"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()}],
```

`REGRESSION_CASES["tpe-transaction"]` thêm 2 entry:

```python
{
    "id": "TC-10",
    "summary": "Xuất kết quả tra cứu ra PDF — verify data khớp giữa UI và file",
    "highlight": "PDF",
    "test_data": [
        {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
    ],
    "test_steps": _tpe_export_scaffold_test_steps("PDF"),
    "automated": "single",
},
{
    "id": "TC-11",
    "summary": "Xuất kết quả tra cứu ra Excel — verify data khớp giữa UI và file",
    "highlight": "Excel",
    "test_data": [
        {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
    ],
    "test_steps": _tpe_export_scaffold_test_steps("Excel"),
    "automated": "single",
},
```

`_tpe_export_scaffold_test_steps(fmt)` là hàm scaffold nhỏ MỚI (khác `_tpe_scaffold_test_steps`
hiện có — hàm cũ trả về step keys `search`/`verify_row`, không khớp step keys mới `search`/
`export`/`verify_match` mà route TC-10/TC-11 thực sự trả về), `status: "pending"`, không bịa
`actual`, theo đúng convention đã dùng cho TC-06 trước khi verify sống:

```python
def _tpe_export_scaffold_test_steps(fmt):
    """test_steps cho TC-10/TC-11 (xuất PDF/Excel, chưa verify thật) — 3 step khớp đúng step
    keys mà _tpe_excel_export_steps()/_tpe_pdf_export_steps() thực sự trả về khi Run."""
    return [
        {
            "step": f"Tra cứu theo UserID, bấm 'Xuất {fmt}'",
            "expected": f"Tải về file {fmt} chứa đúng kết quả đang hiển thị trên UI",
            "status": "pending",
            "key": "search",
        },
        {
            "step": f"Kiểm tra file {fmt} đã tải về, có nội dung (không rỗng)",
            "expected": "File > 0 byte",
            "status": "pending",
            "key": "export",
        },
        {
            "step": "Đối chiếu số dòng và dữ liệu dòng đầu (UserID, Trạng thái) giữa UI và file",
            "expected": "Khớp hoàn toàn giữa UI và file",
            "status": "pending",
            "key": "verify_match",
        },
    ]
```

### 4. Route wiring — `tpe_transaction_regression_run()`

Thêm nhánh MỚI **trước** nhánh fallback `TPE_TC_CONFIG` hiện có (giống cách freeze-balance/
money-recovery tách nhánh bulk/filter trước nhánh create-đơn-lẻ):

```python
if tc_id in TPE_EXPORT_TC_CONFIG:
    values = _resolve_override_values("tpe-transaction", tc_id)
    test_user_id = values.get("user_id") or _require_test_user_id()
    export_format = TPE_EXPORT_TC_CONFIG[tc_id]
    try:
        if export_format == "pdf":
            result = await btpesvc.search_and_export_pdf(test_user_id)
            result["steps"] = _tpe_pdf_export_steps(result)
        else:
            result = await btpesvc.search_and_export_excel(test_user_id)
            result["steps"] = _tpe_excel_export_steps(result)
    except btpesvc.BrowserTpeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return result

cfg = TPE_TC_CONFIG.get(tc_id)
... (giữ nguyên toàn bộ phần còn lại của hàm — TC-10/TC-11 không đụng tới TPE_TC_CONFIG)
```

### 5. 2 step-builder mới trong app.py

```python
def _tpe_excel_export_steps(result):
    ui_rows = result.get("ui_total_rows") or 0
    file_rows = result.get("file_total_rows")
    file_size = result.get("export_file_size") or 0
    ui_userid = _tpe_find_cell(result.get("ui_headers") or [], result.get("ui_first_row") or [], "userid")
    file_userid = _tpe_find_cell(result.get("file_headers") or [], result.get("file_first_row") or [], "userid")
    ui_status = _tpe_find_cell(result.get("ui_headers") or [], result.get("ui_first_row") or [], "trạng thái")
    file_status = _tpe_find_cell(result.get("file_headers") or [], result.get("file_first_row") or [], "trạng thái")
    row_match = file_rows == ui_rows
    row_match = row_match and str(ui_userid) == str(file_userid) and str(ui_status) == str(file_status)
    return {
        "search": {"status": "pass" if ui_rows > 0 else "fail", "actual": f"UI trả về {ui_rows} dòng giao dịch"},
        "export": {"status": "pass" if file_size > 0 else "fail", "actual": f"File Excel tải về {file_size} bytes"},
        "verify_match": {
            "status": "pass" if row_match else "fail",
            "actual": f"Số dòng UI={ui_rows}/file={file_rows}, UserID UI={ui_userid}/file={file_userid}, "
                      f"Trạng thái UI={ui_status}/file={file_status}",
        },
    }


def _tpe_pdf_export_steps(result):
    ui_rows = result.get("ui_total_rows") or 0
    file_size = result.get("export_file_size") or 0
    file_text = result.get("file_text") or ""
    ui_userid = _tpe_find_cell(result.get("ui_headers") or [], result.get("ui_first_row") or [], "userid")
    ui_status = _tpe_find_cell(result.get("ui_headers") or [], result.get("ui_first_row") or [], "trạng thái")
    userid_found = str(ui_userid) in file_text if ui_userid else False
    status_found = str(ui_status) in file_text if ui_status else False
    file_rows = result.get("file_total_rows")
    row_note = f"{file_rows}" if file_rows is not None else "không trích được bảng, bỏ qua so sánh số dòng"
    return {
        "search": {"status": "pass" if ui_rows > 0 else "fail", "actual": f"UI trả về {ui_rows} dòng giao dịch"},
        "export": {"status": "pass" if file_size > 0 else "fail", "actual": f"File PDF tải về {file_size} bytes"},
        "verify_match": {
            "status": "pass" if (userid_found and status_found) else "fail",
            "actual": f"Số dòng UI={ui_rows}/file={row_note}; UserID '{ui_userid}' "
                      f"{'có' if userid_found else 'KHÔNG'} xuất hiện trong PDF; Trạng thái '{ui_status}' "
                      f"{'có' if status_found else 'KHÔNG'} xuất hiện trong PDF",
        },
    }
```

Excel dùng so sánh cell-chính-xác (openpyxl đọc cấu trúc bảng thật, đáng tin cậy). PDF dùng so
sánh substring trên toàn bộ text trích được — chủ động KHÔNG đòi hỏi khớp vị trí cột/dòng chính
xác, vì PDF export có thể không phải bảng thật (dạng in ấn) nên trích theo vị trí dễ sai lệch do
khoảng trắng/format — chọn cách kiểm tra khoan dung hơn nhưng vẫn có ý nghĩa (chứng minh giá trị
UI thật sự xuất hiện trong file, không phải file rỗng/sai).

## Testing

- Test tự động: file test mới `test_tpe_export_route.py` — mock `btpesvc.search_and_export_excel`/
  `search_and_export_pdf` để test 2 step-builder (`_tpe_excel_export_steps`/`_tpe_pdf_export_steps`)
  với các case khớp/lệch, test route dispatch đúng theo `TPE_EXPORT_TC_CONFIG`, test override
  `user_id` cho TC-10/TC-11 hoạt động qua `_resolve_override_values`.
- Manual verify: bấm "▶ Run" thật cho TC-10/TC-11 trong cửa sổ Chromium hiện, xác nhận nút thật
  tên đúng "Xuất PDF"/"Xuất Excel", file thật tải về đúng định dạng, và output steps hiển thị
  đúng — sửa lại locator/logic đọc file nếu thực tế khác giả định, cập nhật docstring theo
  pattern "Verify thật ngày X" (giống mọi TC khác trong file này).
