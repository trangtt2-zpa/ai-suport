# Money Recovery — thêm field "Nguồn tiền cần thu hồi" vào modal tạo ticket đơn lẻ

## Bối cảnh

CS Tool thật đã thay đổi modal "Tạo yêu cầu thu hồi tiền" (đơn lẻ), thêm field mới **"Nguồn
tiền cần thu hồi"** với 2 lựa chọn:

- **Ví** — gộp các loại thu hồi cũ đang có (hành vi trước đây, không có lựa chọn nguồn tiền).
- **MMF** — thu hồi do giao dịch số dư sinh lời.

Field cùng tên/ý nghĩa này đã tồn tại từ trước ở template bulk (`create_bulk()`, cột "Nguồn tiền
cần thu hồi", giá trị mẫu sẵn "MMF" — xem `docs/features/money_recovery.md` mục B và docstring
`browser_recovery.py::create_bulk()`). Đây là lần đầu field này xuất hiện ở modal đơn lẻ, dùng
bởi TC-01/TC-02 (`browser_recovery.py::create_request()`).

Field id thật, DOM thật (antd Select hay dạng khác), text lựa chọn thật chưa được verify — theo
convention repo (xem `CLAUDE.md`, nhiều bài học "không suy đoán, verify DOM thật" ở
`browser_recovery.py`/`browser_freeze.py`/...), phải verify sống trước khi chốt code, không đoán
field id.

## Quyết định

- **Default**: "Ví" — giữ đúng hành vi TC-01/TC-02 hiện tại (không có field này trước đây =
  tương đương "Ví"), không đổi luồng nào khác. MMF chỉ set khi operator override.
- **Overridable**: có, thêm vào Update Data tab (`MONEY_RECOVERY_TC_OVERRIDE_FIELDS`) — nhất
  quán với `department`/`type_index`/`amount` đã overridable, cho operator test được cả 2 giá
  trị Ví/MMF không cần sửa code.

## Thay đổi cụ thể

### 1. `browser_recovery.py`

- Thêm hằng `DEFAULT_MONEY_SOURCE = os.getenv("MONEY_RECOVERY_TEST_MONEY_SOURCE", "Ví")` (cùng
  pattern `DEFAULT_DEPARTMENT`).
- Thêm param `money_source=DEFAULT_MONEY_SOURCE` vào `create_request()`.
- Trong `_do_create()`, sau khi verify DOM thật xác định được field id, chọn field bằng
  `_select_by_text(page, _field_id("<field_id_thật>"), money_source)` — cùng hàm đã dùng cho
  `createdByDepartment`. Field id thật + có phải antd Select hay không sẽ được xác nhận khi
  live-verify (implementation), cập nhật lại docstring hàm với kết quả thật (ngày verify).
- Trả `money_source` trong dict kết quả trả về của `create_request()` (giống các field khác) để
  route/log có thể hiển thị giá trị đã chọn.

### 2. `app.py`

- `MONEY_RECOVERY_TC_OVERRIDE_FIELDS["TC-01"]` (~dòng 1876-1881): thêm entry
  `{"key": "money_source", "label": "Nguồn tiền cần thu hồi", "default": lambda: brsvc.DEFAULT_MONEY_SOURCE}`.
- Route `POST /features/money-recovery/regression/{tc_id}/run` (~dòng 6866-6873): thêm
  `money_source=values.get("money_source", brsvc.DEFAULT_MONEY_SOURCE)` vào lệnh gọi
  `brsvc.create_request(...)`.
- `REGRESSION_CASES["money-recovery"][0]["test_data"]` (TC-01, ~dòng 3585-3592): thêm 1 dòng
  `{"label": "Nguồn tiền cần thu hồi", "value": "MONEY_RECOVERY_TEST_MONEY_SOURCE (mặc định \"Ví\")", "key": "money_source"}`.

### 3. `docs/features/money_recovery.md`

- Mục A ("Tạo ticket thu hồi (đơn lẻ)"): thêm bước mô tả field mới + 2 lựa chọn, đúng ý nghĩa
  nghiệp vụ (Ví = gộp loại cũ, MMF = giao dịch số dư sinh lời).
- Đoạn "Verify qua browser automation thật" ở mục A: thêm ghi chú xác nhận field id/DOM thật +
  ngày verify (implementation sẽ điền số liệu thật, không đoán trước trong spec này).
- Nhắc liên hệ với field cùng tên đã biết ở mục B (bulk) — không phải 2 field độc lập, cùng ý
  nghĩa nghiệp vụ, chỉ khác chỗ xuất hiện (modal đơn lẻ vs template Excel).
- Checklist regression (mục "Checklist regression — Thu hồi tiền"): cập nhật câu về TC-01/TC-02
  để nhắc field mới không đổi hành vi mặc định (Ví) khi không override.

### Không đổi

- `create_bulk()` — field đã hoạt động đúng ở bulk từ trước, không cần sửa.
- `MONEY_RECOVERY_TC_CONFIG` — field không phải theo-từng-TC (không giống `trans_id`/
  `request_type_index` chỉ áp dụng TC-02), dùng chung 1 default qua override field.

## Verify

Chạy `POST /features/money-recovery/regression/TC-01/run` qua UI thật (nút "▶ Run") trên web app
đang chạy, cửa sổ Chromium thật, để:

1. Xác định field id/DOM thật của "Nguồn tiền cần thu hồi" trước khi viết code chọn field.
2. Verify chọn "Ví" (default) tạo ticket thành công như trước.
3. Override qua Update Data tab, chọn "MMF", verify vẫn tạo ticket thành công, response phản ánh
   đúng lựa chọn.

Không có unit test cho phần browser automation (theo convention repo — browser automation live
chỉ verify bằng chạy thật, không mock DOM). Sau khi sửa, chạy lại:

```
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
git diff --check
```

## Rủi ro / giới hạn

- Nếu field thật là dropdown antd với text khác "Ví"/"MMF" (vd có prefix/suffix khác), phải
  verify đúng text hiển thị thật rồi mới chọn bằng `_select_by_text()` — không dùng đúng 2 chuỗi
  trong spec này nếu DOM thật khác.
- Nếu field bắt buộc nhưng không có default nào được chọn sẵn trên UI (khác với field khác đều
  có sẵn giá trị/placeholder), cần luôn chọn tường minh field này trong `_do_create()`, không thể
  bỏ qua như optional field.
