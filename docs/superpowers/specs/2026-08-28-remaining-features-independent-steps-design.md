# Tách step độc lập cho freeze-balance/money-recovery/tpe-transaction

## Problem

Cùng lỗi đã tìm và fix cho `user-query` TC-07..11 (xem
`docs/superpowers/specs/2026-08-28-user-query-tc07-11-independent-steps-design.md`): khi bấm
"▶ Run" trên `feature_detail.html`, JS `runSingleAutomatedCase()` gọi
`POST /features/{slug}/regression/{tc_id}/run`. Nếu response có `data.steps` (dict
`key -> {status, actual}`), JS ghi đúng dòng theo key (`setRowsByKey()`). Nếu KHÔNG có
`data.steps`, JS fallback ghi **cùng 1 chuỗi actual giống hệt nhau** vào MỌI dòng có cùng
`data-key`.

Audit lại toàn bộ `REGRESSION_CASES` cho thấy các TC sau cũng dùng chung 1 key `"run"` cho
nhiều step, và route xử lý hiện chỉ trả 1 dict phẳng (không có `"steps"`):

- `freeze-balance`: TC-01 (4 step), TC-02 (3 step)
- `money-recovery`: TC-01 (3 step), TC-02 (2 step)
- `tpe-transaction`: TC-01 (3 step), TC-02 (2 step), TC-05 (2 step)

Phạm vi: **chỉ 7 TC này**. Không đụng `outapp-ticket` (cấu trúc khác hẳn — 14 TC × 3 nút
①②③, cần thiết kế riêng, làm đợt sau) và không đụng `tpe-transaction` TC-06/07/08 (vẫn
"pending", chưa có `search_value` thật để verify — xem `TPE_TC_CONFIG` trong `app.py`).

## Nguyên tắc chung (giống hệt pattern đã dùng cho user-query)

Route trả thêm `"steps": {key: {"status", "actual"}}` dùng data thật ĐÃ CÓ SẴN trong response
hiện tại — không đổi logic gọi `browser_freeze.py`/`browser_recovery.py`/`browser_tpe.py`, chỉ
đổi cách gói kết quả trả JSON. Không đổi `"step"`/`"expected"` (mô tả tĩnh cho người test thủ
công) — chỉ phần `"actual"` ĐỘNG (route trả về sau khi Run thật) hiển thị theo key mới.

**Step không có tín hiệu thật** (đăng nhập; freeze-balance TC-01's autofill vốn có nhắc "số dư
ví" nhưng code chưa từng đọc lại giá trị này; money-recovery TC-01's autofill có nhắc "User ID
nhận tiền tự điền" nhưng code chưa từng đọc lại field đó): dùng text chung kiểu "không lỗi tới
đây nghĩa là bước này đã qua", đúng pattern đã dùng cho `login` key của user-query TC-01 — không
thêm locator/code đọc DOM mới vào `browser_freeze.py`/`browser_recovery.py` (quyết định đã chốt
qua AskUserQuestion).

Field trong `response`/`data` (dict JSON thô từ API) được truy cập qua `.get(...)` an toàn (never
raise nếu thiếu key) — tên field (`request_id`, `blockade_dto`, `error_dto`, `id`,
`current_status`, `current_step`, `current_approve_by`) chỉ được xác nhận qua quan sát thật 1
lần trước đây (ghi trong comment), chưa từng được code parse/assert.

## Thiết kế theo từng TC

### freeze-balance

Route: `freeze_balance_regression_run()` (`app.py`) gọi `bfsvc.create_ticket()`, trả về
`{"user_id", "zas_id", "amount", "blockade_type", "response"}`.

**TC-01** (4 step, key mới: `login`/`autofill`/`create`/`verify`):
```python
"steps": {
    "login": {
        "status": "pass",
        "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tạo yêu cầu)",
    },
    "autofill": {
        "status": "pass" if result["zas_id"] else "fail",
        "actual": f"Tự lấy đúng ZasID {result['zas_id']}",
    },
    "create": {
        "status": "pass" if not (result["response"] or {}).get("error_dto") else "fail",
        "actual": f"Gọi API thành công — error_dto={(result['response'] or {}).get('error_dto')}, "
                  f"blockade_dto.amount={((result['response'] or {}).get('blockade_dto') or {}).get('amount')}",
    },
    "verify": {
        "status": "pass" if (result["response"] or {}).get("request_id") else "fail",
        "actual": f"Request ID: {(result['response'] or {}).get('request_id')}",
    },
},
```

**TC-02** (3 step, key mới: `login`/`blockade_type`/`create`):
```python
"steps": {
    "login": {"status": "pass", "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tạo yêu cầu)"},
    "blockade_type": {
        "status": "pass" if result["blockade_type"] == "Phong toả âm" else "fail",
        "actual": f"Loại phong toả đọc lại: {result['blockade_type']}",
    },
    "create": {
        "status": "pass" if not (result["response"] or {}).get("error_dto") else "fail",
        "actual": f"Gọi API thành công — error_dto={(result['response'] or {}).get('error_dto')}, "
                  f"request_id={(result['response'] or {}).get('request_id')}",
    },
},
```

### money-recovery

Route: `money_recovery_regression_run()` (`app.py`) gọi `brsvc.create_request()`, trả về
`{"user_id", "amount", "trans_id", "trans_id_field_disabled", "auto_filled_reason", "response"}`.

**TC-01** (3 step, key mới: `login`/`autofill`/`create`):
```python
"steps": {
    "login": {"status": "pass", "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tạo yêu cầu)"},
    "autofill": {
        "status": "pass",
        "actual": "Điền đủ field bắt buộc, không báo lỗi validate trước khi tạo yêu cầu",
    },
    "create": {
        "status": "pass" if (result["response"] or {}).get("id") else "fail",
        "actual": f"Ticket id {(result['response'] or {}).get('id')} tạo thành công — "
                  f"current_status={(result['response'] or {}).get('current_status')}, "
                  f"current_step={(result['response'] or {}).get('current_step')}, "
                  f"current_approve_by={(result['response'] or {}).get('current_approve_by')}",
    },
},
```

**TC-02** (2 step, key mới: `field_check`/`create`):
```python
"steps": {
    "field_check": {
        "status": "fail" if result["trans_id_field_disabled"] else "pass",
        "actual": (
            "Field TransID DISABLED trong modal — khác mô tả docs"
            if result["trans_id_field_disabled"]
            else "Field TransID ENABLED trong modal — khớp mô tả docs"
        ),
    },
    "create": {
        "status": "pass" if (result["response"] or {}).get("id") else "fail",
        "actual": f"Ticket id {(result['response'] or {}).get('id')} tạo thành công",
    },
},
```
(`status: "fail"` khi field bị disable là ĐÚNG Ý ĐỊNH — TC-02 vốn dùng để phát hiện hành vi khác
mô tả Confluence, xem `REGRESSION_CASES["money-recovery"]` TC-02's step 1 hiện tại đã ghi
`"status": "fail"` sẵn.)

### tpe-transaction

Route: `tpe_transaction_regression_run()` (`app.py`) gọi `btpesvc.search_transactions()`, trả về
`{"user_id", "info_type", "search_value", "total_rows", "headers", "first_row"}` — `headers`/
`first_row` là 2 mảng song song (tên cột / giá trị cell theo đúng thứ tự).

Helper chung `_tpe_lookup_steps(result, include_login)`:
```python
def _tpe_find_cell(headers, first_row, needle):
    for i, h in enumerate(headers):
        if needle.lower() in h.lower():
            return first_row[i] if i < len(first_row) else None
    return None

def _tpe_lookup_steps(result, include_login):
    steps = {}
    if include_login:
        steps["login"] = {"status": "pass", "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tra cứu)"}
    steps["search"] = {
        "status": "pass" if result["total_rows"] > 0 else "fail",
        "actual": f"Trả về {result['total_rows']} dòng giao dịch",
    }
    userid_val = _tpe_find_cell(result["headers"], result["first_row"], "userid")
    status_val = _tpe_find_cell(result["headers"], result["first_row"], "trạng thái")
    steps["verify_row"] = {
        "status": "pass" if result["total_rows"] > 0 else "fail",
        "actual": f"Dòng đầu — UserID: {userid_val}, Trạng thái: {status_val}",
    }
    return steps
```

**TC-01**: `"steps": _tpe_lookup_steps(result, include_login=True)` (3 key: `login`/`search`/
`verify_row`).
**TC-02**, **TC-05**: `"steps": _tpe_lookup_steps(result, include_login=False)` (2 key: `search`/
`verify_row` — không có login vì các TC này giả định chạy nối tiếp TC-01 trong cùng session,
đúng thực tế test_steps hiện tại của chúng không có bước đăng nhập riêng).

**Lưu ý cho implementer**: tên cột thật trong `headers` (vd có đúng chứa "UserID" hay ghi khác
như "User ID"/"Mã người dùng") CHƯA được xác nhận từ code — `_tpe_find_cell()` dùng substring
match không phân biệt hoa/thường để giảm rủi ro lệch tên, nhưng vẫn PHẢI live-verify qua route
thật (`POST /features/tpe-transaction/regression/TC-01/run`) và kiểm tra `verify_row.actual`
không phải `"UserID: None, Trạng thái: None"` trước khi coi là xong — nếu `None`, phải đọc
`headers` thật trả về trong response để sửa lại từ khoá tìm kiếm cho khớp.

## `test_steps` key changes trong `REGRESSION_CASES`

Đổi `"key": "run"` (lặp lại) thành đúng key mới theo bảng trên, cho cả 7 TC — KHÔNG đổi
`"step"`/`"expected"`/`"actual"`/`"status"` nào khác.

## Error handling

Giữ nguyên hoàn toàn logic raise `HTTPException` hiện có ở mọi route — không đổi. Áp dụng lại
NGUYÊN VĂN thiết kế `setAllRows()` đã có sẵn từ đợt trước (`feature_detail.html`, đã merge) cho
3 trường hợp "chưa có breakdown theo step" (pending trước khi chạy, mode api chưa triển khai,
catch lỗi toàn bộ request) — KHÔNG cần sửa gì thêm ở JS, `setAllRows()` đã tồn tại và áp dụng
chung cho MỌI TC `"single"`, không chỉ user-query.

## Testing

Không có unit test cho browser automation (theo convention repo — xem CLAUDE.md). Verify bằng
cách chạy sống qua route thật cho cả 7 TC, xác nhận sau khi Run:

- Mỗi TC: N dòng step hiển thị N Actual Result RIÊNG BIỆT, đúng nội dung tương ứng data thật.
- tpe-transaction: đặc biệt xác nhận `verify_row.actual` không phải "None" cho cả 3 TC (xem lưu ý
  ở trên).

Chạy `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'` +
`compileall` + `git diff --check` sau mỗi thay đổi, theo đúng convention.
