# Money Recovery — tự động hoá TC-16 → TC-25 (theo từng Loại yêu cầu)

## Bối cảnh

`REGRESSION_CASES["money-recovery"]` có 10 case TC-16 → TC-25, mỗi case ứng với 1 giá trị
`RecallType` (1-10, xem bảng enum trong `docs/features/money_recovery.md` mục Tổng quan). Các case
này hiện KHÔNG có key `"automated"` — nút "▶ Run" của chúng chỉ chạy `Math.random() < 0.8` ở
client-side (`feature_detail.html`, luôn hiện nhãn "(giả lập)"), không gọi hệ thống thật, không
lưu gì cả. Đây là hành vi cố ý cho case chưa tự động hoá (xem `CLAUDE.md`).

`browser_recovery.py::create_request()` (đã dùng cho TC-01/TC-02) đã nhận sẵn tham số
`request_type_index` — phần automation cốt lõi để tạo 1 yêu cầu thu hồi với `Loại yêu cầu` bất kỳ
đã có sẵn, không cần code automation mới. Việc còn thiếu thuần là wiring dữ liệu + xác nhận sống.

Phát hiện quan trọng khi rà lại `app.py`/`feature_detail.html`: route
`POST /features/money-recovery/regression/{tc_id}/run` hiện chỉ populate `result["steps"]` (dict
theo `key`, dùng để tô màu từng dòng test_steps) cho đúng `tc_id == "TC-01"` hoặc `"TC-02"`. Nếu
chỉ thêm config cho TC-16..25 mà không sửa route, bấm "▶ Run" sẽ gọi API thành công nhưng KHÔNG
dòng nào được cập nhật kết quả (JS fallback tìm dòng `data-key="run"` không tồn tại trong
test_steps hiện tại của các TC này).

## Quyết định

- **Không thêm code automation mới** trong `browser_recovery.py` — 10 TC này chỉ khác nhau ở
  `request_type_index`, tái dùng nguyên `create_request()`.
- **Không cho override qua Update Data tab** cho 10 TC này — mỗi TC vốn định nghĩa bởi đúng 1
  `request_type_index` cố định (đó chính là điều đang được test); cho override sẽ phá mục đích
  test case.
- **Bắt buộc live-verify 2 bước** trước khi chốt file (đúng convention repo — không suy đoán từ
  enum/text tài liệu):
  1. Đọc thứ tự + text thật của cả 10 option trong dropdown "Loại yêu cầu" (1 lần mở dropdown,
     không cần submit) — xác nhận lại mapping index ↔ RecallType hiện đang ghi trong `test_data`
     (mới có 2/10 đã xác nhận thật: index 3 → RecallType 4 "Xử lý giao dịch lỗi do nội bộ", index
     8 → RecallType 9 "Người dùng chuyển nhầm").
  2. Chạy thật cả 10 `create_request()` (tạo 10 ticket thật trên QC) để xác nhận response trả
     đúng RecallType tương ứng — đây chính là mục đích của TC-16..25, không dừng ở việc tin theo
     thứ tự dropdown.

## Thay đổi cụ thể

### 1. `app.py::MONEY_RECOVERY_TC_CONFIG`

Thêm 10 entry, mỗi entry chỉ set `request_type_index` (giá trị thật xác nhận ở bước live-verify),
`trans_id: None`, `description: brsvc.DEFAULT_DESCRIPTION` (giống TC-01):

```python
"TC-16": {"trans_id": None, "description": brsvc.DEFAULT_DESCRIPTION, "request_type_index": <xác nhận thật>},
...
"TC-25": {"trans_id": None, "description": brsvc.DEFAULT_DESCRIPTION, "request_type_index": <xác nhận thật>},
```

### 2. Route `POST /features/money-recovery/regression/{tc_id}/run`

Tổng quát hoá nhánh hiện tại:

```python
if tc_id == "TC-01":
    result["steps"] = {"login": {...}, "autofill": {...}, "create": create_step}
```

thành:

```python
if tc_id in {"TC-01", "TC-16", "TC-17", "TC-18", "TC-19", "TC-20",
             "TC-21", "TC-22", "TC-23", "TC-24", "TC-25"}:
    result["steps"] = {"login": {...}, "autofill": {...}, "create": create_step}
```

(nội dung `login`/`autofill`/`create_step` giữ nguyên logic đang có — không phụ thuộc tc_id cụ
thể, chỉ phụ thuộc `response`/`result` trả về từ `create_request()`).

### 3. `REGRESSION_CASES["money-recovery"]` TC-16 → TC-25

Mỗi entry:
- Thêm `"automated": "single"`.
- Gắn `"key": "login"` / `"key": "autofill"` / `"key": "create"` vào 3 `test_steps` hiện có
  (giữ nguyên `step`/`expected`, xoá `"status": "pending"` cứng — status sẽ do lần chạy thật quyết
  định, giữ `"pending"` làm giá trị mặc định trước khi chạy lần đầu, đúng pattern TC-01 trước khi
  verify).
- Cập nhật `test_data`'s dòng "Loại yêu cầu" với index/text thật xác nhận được ở bước live-verify
  (bỏ chữ "chưa xác nhận").
- Sau khi live-verify thật, thêm block comment "Verify thật <ngày>" (ticket id thật, RecallType
  trả về thật) ngay trên `test_steps`, theo đúng pattern TC-01/TC-19 hiện có.

### 4. `docs/features/money_recovery.md`

- Mục "Checklist regression — Thu hồi tiền": sửa bullet "Tạo yêu cầu thu hồi đơn lẻ theo từng
  Loại yêu cầu (TC-16 → TC-25 — checklist thủ công, chưa tự động hoá)" thành "đã tự động hoá",
  liệt kê ngắn gọn RecallType nào dễ nhầm (TC-17 vs TC-24, đã có sẵn ghi chú). Bảng enum RecallType
  ở mục Tổng quan giữ nguyên, chỉ dẫn chiếu từ checklist, không lặp lại nội dung.

### Không đổi

- `browser_recovery.py` — không sửa dòng nào.
- Mục "Quy trình test/check qua CXM Tool" (Test Process tab) — theo `CLAUDE.md`, mục này là
  hướng dẫn thao tác thủ công độc lập với TC, không tham chiếu TC id, nên không cần sửa khi TC-16..25
  chuyển trạng thái tự động hoá.

## Verify

1. Discovery: mở modal "Tạo yêu cầu" thật, chọn `sourceType="Ví"`, mở dropdown "Loại yêu cầu",
   đọc toàn bộ 10 option theo đúng thứ tự index — ghi lại text thật cho từng index.
2. Chạy thật cả 10 `create_request(request_type_index=<mỗi index>)`, xác nhận:
   - Ticket tạo thành công (không lỗi validate/timeout).
   - `response` trả đúng RecallType tương ứng 1-10 (không lẫn giữa các loại ý nghĩa gần giống —
     đặc biệt TC-17 (RecallType 2) và TC-24 (RecallType 9)).
3. `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`,
   `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients`,
   `git diff --check` — đều phải sạch.

## Rủi ro / giới hạn

- Nếu thứ tự dropdown KHÔNG khớp ordinal đơn giản (index = RecallType - 1) như 2 điểm dữ liệu đã
  biết gợi ý, phải cập nhật lại đúng mapping thật cho từng TC, không giữ giả định ordinal.
- 10 lần chạy thật sẽ tạo 10 ticket thật trên QC (trạng thái INIT, không tự động duyệt) — đúng
  quy mô một lần tự động hoá case mới, người dùng đã xác nhận chấp nhận việc này.
