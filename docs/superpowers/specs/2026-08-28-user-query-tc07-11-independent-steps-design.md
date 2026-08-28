# Tách step độc lập cho TC-07..11 (user-query)

## Problem

Khi bấm "▶ Run" trên `feature_detail.html`, JS `runSingleAutomatedCase()` gọi
`POST /features/{slug}/regression/{tc_id}/run`. Nếu response có field `data.steps`
(dict `key -> {status, actual}`), JS ghi kết quả vào đúng dòng step khớp `key`
(`setRowsByKey()`). Nếu KHÔNG có `data.steps`, JS fallback ghi **cùng 1 chuỗi
`'Thành công: ' + JSON.stringify(data)`** vào MỌI dòng step có cùng `data-key`.

5 testcase `TC-07`, `TC-08`, `TC-09`, `TC-10`, `TC-11` của feature `user-query`
đều có 2 step trong `test_steps`, nhưng cả 2 đều khai `"key": "run"` giống nhau,
và route xử lý 5 TC này trong `user_query_regression_run()` (`app.py`) hiện trả về
1 dict phẳng, không có `"steps"`. Hệ quả: sau khi Run thật, 2 dòng step của mỗi TC
bị ghi đè thành **cùng 1 chuỗi actual giống hệt nhau**, mất khả năng phân biệt kết
quả riêng của từng step (dù dữ liệu thật của mỗi bước là khác nhau).

Phạm vi: **chỉ 5 TC này của `user-query`** (không đụng tới `outapp-ticket`,
`freeze-balance`, `money-recovery`, `tpe-transaction` — có vấn đề tương tự nhưng
để làm đợt sau).

## Pattern tham chiếu (đã đúng, không cần sửa)

`TC-01/02/04/05/06` dùng `_user_query_lookup_steps()` để build dict `"steps"`
riêng theo key, route trả `{"passed": ..., **_user_query_lookup_steps(...)}`.
JS tự set đúng từng dòng nhờ có `data.steps`. Thiết kế này áp dụng đúng pattern đó
cho 5 TC còn lại.

## Thiết kế

Mỗi TC có 1 hàm helper build dict `"steps"` từ data thật ĐÃ CÓ SẴN trong response
hiện tại của route (không đổi logic gọi `browser_userquery.py`, chỉ đổi cách gói
kết quả trả JSON) — trừ TC-10 cần 1 thay đổi nhỏ ở `browser_userquery.py`.

### TC-07 — Khóa/Mở khóa tài khoản

- Step `lock`: dùng `locked_status` (đã có trong route hiện tại).
- Step `unlock`: dùng `unlocked_status` (đã có).
- Không đổi `browser_userquery.py`.

### TC-08 — Nghi ngờ gian lận

- Step `mark`: dùng `marked["latest_entry"]` + `marked["mark_fraud"]`.
- Step `unmark`: dùng `unmarked["latest_entry"]` + `unmarked["mark_fraud"]`.
- Không đổi `browser_userquery.py`.

### TC-09 — Khóa/mở khóa MMF

- Step `toggle`: dùng `status_before` → `status_toggled`.
- Step `restore`: dùng `status_toggled` → `status_restored`.
- Không đổi `browser_userquery.py`.

### TC-10 — Device activity log

- Step `open`: dùng `url`, `row_count` (đã có trong `open_device_activity_log()`'s
  return value hiện tại).
- Step `verify_userid`: dùng dòng bảng đã khớp `user_id`.
  **Cần sửa `open_device_activity_log()`** (`browser_userquery.py`): hàm hiện tại
  tính `matched = any(str(user_id) in texts for texts in results)` chỉ để raise
  lỗi nội bộ, KHÔNG trả dòng đã khớp ra ngoài. Thêm field `"matched_row"` (texts
  của dòng đầu tiên khớp `user_id`, hoặc `None` nếu — về lý thuyết không xảy ra vì
  đã raise trước đó nếu không khớp) vào dict trả về `{"device_id", "url",
  "row_count", "rows", "matched_row"}`.

### TC-11 — Lọc + Export danh sách Yêu cầu

- Step `filter`: dùng `count` + tóm tắt `rows` (đã có).
- Step `export`: dùng `exports` dict (`{"Xuất pdf": {...}, "Xuất excel": {...}}`,
  đã có sẵn tách biệt trong response của `search_request_list()`).
- Không đổi `browser_userquery.py`.

## Thay đổi code

1. **`app.py`**: với mỗi TC trong 5 TC trên, sửa nhánh `if tc_id == "TC-0X":` trong
   `user_query_regression_run()` để trả thêm `"steps"` dict (2 entry `{status,
   actual}`) bên cạnh các field hiện có (giữ nguyên các field cũ để không phá vỡ
   gì khác đang đọc response này — chỉ set THÊM `"steps"`).
2. **`app.py` `REGRESSION_CASES["user-query"]`**: đổi `"key": "run"` (lặp lại) của
   2 `test_steps` mỗi TC thành đúng 2 key mới theo bảng trên (`lock`/`unlock`,
   `mark`/`unmark`, `toggle`/`restore`, `open`/`verify_userid`, `filter`/`export`).
3. **`browser_userquery.py`**: `open_device_activity_log()` trả thêm
   `"matched_row"` (chỉ TC-10 cần).

## Error handling

Giữ nguyên hoàn toàn logic raise `HTTPException` hiện có ở mọi route (vd TC-07
lock được nhưng unlock lỗi vẫn báo rõ "đã khóa thành công NHƯNG mở khóa lại thất
bại").

**Vấn đề JS phát hiện lúc thiết kế:** `runSingleAutomatedCase()` (`feature_detail.html`)
có 3 chỗ hardcode `setRowsByKey(id, 'run', ...)`:

1. Trạng thái "pending" ngay khi bấm Run (trước khi có response).
2. Nhánh `mode === 'api'` (placeholder "chưa triển khai" — không áp dụng cho
   `user-query`'s TC "single", chỉ còn liên quan Out-App Ticket, nhưng vẫn dùng
   chung hàm này).
3. Nhánh `catch (e)` khi cả request lỗi (network/HTTP lỗi, hoặc route raise
   `HTTPException`).

Sau khi đổi `test_steps`'s `"key"` của TC-07..11 từ `"run"` (chung) sang key riêng
theo TC, cả 3 chỗ trên sẽ **không khớp dòng nào nữa** (`querySelectorAll('tr[data-key="run"]')`
trả rỗng) — nghĩa là khi bấm Run, dòng "Đang chạy..." không hiện, và khi lỗi,
không dòng nào chuyển "fail" — im lặng, dễ hiểu nhầm là bấm không có phản ứng.

**Giải pháp:** thêm 1 hàm JS mới `setAllRows(id, status, actualText)` — set MỌI
dòng trong bảng step của TC đó (`table.querySelectorAll('tr[data-key]')`, mọi
`<tr>` luôn có attribute `data-key` dù rỗng hay không) về cùng 1 status/actual,
dùng cho đúng 3 trường hợp "chưa có breakdown theo step" ở trên (pending trước
khi chạy, mode api chưa triển khai, và lỗi toàn bộ request) — thay thế
`setRowsByKey(id, 'run', ...)` bằng `setAllRows(id, ...)` ở cả 3 chỗ. Không đổi
`setRowsByKey()` (vẫn dùng khi có `data.steps` breakdown thật). Thay đổi này áp
dụng chung cho MỌI TC "single" (không riêng 5 TC lần này) nhưng an toàn ngược —
với TC nào các step vẫn dùng chung 1 key (chưa tách), `setAllRows` cho kết quả
giống hệt `setRowsByKey(id, đúng-key-đó, ...)` vì nó set mọi dòng trong bảng.

## Testing

Không có unit test cho browser automation (theo convention repo — xem
`CLAUDE.md`). Verify bằng cách chạy sống qua route thật
`/features/user-query/regression/{tc_id}/run` cho cả 5 TC, xác nhận sau khi Run:

- Case thành công: 2 dòng step hiển thị 2 Actual Result RIÊNG BIỆT, đúng nội dung
  tương ứng data thật.
- Case lỗi giữa chừng (nếu tạo được, vd tạm không khả thi để test thật — ít nhất
  đọc code JS xác nhận không bị vỡ khi lỗi xảy ra).

Chạy `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
+ `compileall` + `git diff --check` sau mỗi thay đổi, theo đúng convention.
