# Hiển thị giá trị thật cho test_data (outapp-ticket/freeze-balance/money-recovery/tpe-transaction)

## Problem

`REGRESSION_CASES[feature][tc]["test_data"]` là danh sách `{"label", "value", "key"(tuỳ chọn)}`
hiển thị tĩnh trong tab Regression của `feature_detail.html` (dòng 321-329,
`{{ p.value }}` in thẳng string Python, không có logic template nào khác). Chỉ `user-query` có
cơ chế đọc giá trị thật lúc render — `_resolve_override_values()` (app.py:1613-1621) +
`_with_current_test_data()` (app.py:4544-4565), gọi qua `tdovsvc.get_current_value("user-query",
...)` — hardcode tên feature "user-query", chỉ áp dụng khi `slug == "user-query"`
(app.py:4589-4590).

4 feature còn lại (`outapp-ticket`, `freeze-balance`, `money-recovery`, `tpe-transaction`) rơi
vào nhánh `else` (app.py:4572-4573) chỉ thêm `staleness`, không có substitution nào — `test_data`
là literal Python tĩnh, nhiều entry viết dạng mô tả symbolic tham chiếu tên biến `.env` thay vì
giá trị thật, ví dụ:

```python
{"label": "Số tiền thu hồi", "value": "MONEY_RECOVERY_TEST_AMOUNT (mặc định 1.000đ)"},
```

thay vì hiển thị thẳng `"1000"` — giá trị thật đọc được ngay từ `browser_recovery.py:27`
(`DEFAULT_AMOUNT = os.getenv("MONEY_RECOVERY_TEST_AMOUNT", "1000")`).

## Phạm vi

Sửa **4 feature**: `outapp-ticket`, `freeze-balance`, `money-recovery`, `tpe-transaction`.
Không đổi `user-query` (đã đúng cơ chế riêng).

Đã audit đầy đủ (Explore agent) toàn bộ `test_data` của cả 4 feature, phân 3 loại:
- **(a) real-constant** — value mô tả 1 hằng số `os.getenv(...)`-backed hoặc 1 literal trong
  `*_TC_CONFIG` — CẦN sửa, có nguồn thật để thay.
- **(b) no-backing-variable** — mô tả hành vi UI quan sát runtime, không có biến nào giữ giá trị
  (vd "UserId nhận tiền" của money-recovery, "Số dư ví/ZasID"/"Loại phong toả" của freeze-balance)
  — GIỮ NGUYÊN, không sửa (quyết định đã chốt qua AskUserQuestion — không thêm code capture mới).
- **(c) already-literal hoặc đã tự cập nhật động** — value đã là literal thật, hoặc đã interpolate
  từ `*_TC_CONFIG` ngay lúc `REGRESSION_CASES` được build (module-load time) nên không lệch —
  KHÔNG cần sửa.

Danh sách entry (a) cần sửa, theo feature:

### outapp-ticket

| TC | field cần sửa | nguồn thật |
|---|---|---|
| TC-01/02/03/04/07/12/13 | UserId | `_require_test_user_id()` (app.py:5254-5259) |
| TC-01/02/04/07/12 | SĐT nhận ZNS | `bosvc.DEFAULT_ZNS_PHONE` (browser_outapp.py:72) |
| TC-01/02/04/07/12 | Ảnh chứng từ | `str(bosvc.BANK_TEST_IMAGE_PATH)` (browser_outapp.py:75-77) |
| TC-03 | Số điện thoại cần đăng ký Zalopay | `bosvc.DEFAULT_TEST_PHONE_NUMBER` (browser_outapp.py:81) |
| TC-05/06/08/09/10/11 (scaffold) | UserId, SĐT nhận ZNS, Ảnh chứng từ | cùng 3 nguồn trên |
| TC-13/14 | Thiết bị từng giao dịch hoặc đăng nhập | literal cố định trong `OUTAPP_TC_CONFIG[tc]["extra_fields"]` (app.py:1491/1505) — SỬA LUÔN text từ "Text tự do, ví dụ X" thành đúng giá trị cố định thật dùng |

TC-14's UserId: giữ nguyên (loại b — chưa có account nào xác nhận đủ điều kiện ≤3 bank).

### freeze-balance

| TC | field | nguồn thật |
|---|---|---|
| TC-01/02 | UserId | `_require_test_user_id()` |
| TC-01 | Số tiền đóng băng | `bfsvc.DEFAULT_AMOUNT` (browser_freeze.py:30) |
| TC-01 | Đóng băng trong (ngày) | `bfsvc.DEFAULT_FREEZE_DAYS` (browser_freeze.py:31) |
| TC-01 | Loại yêu cầu/Nguồn tiếp nhận/Lý do (index) | `bfsvc.DEFAULT_OPTION_INDEX` (browser_freeze.py:38) |
| TC-02 | Số tiền đóng băng | `FREEZE_TC_CONFIG["TC-02"]["amount"]` (app.py:1518, literal `"999999999999"`) |

TC-01's "Số dư ví/ZasID", TC-02's "Loại phong toả": giữ nguyên (loại b).

### money-recovery

| TC | field | nguồn thật |
|---|---|---|
| TC-01 | UserId cần thu hồi | `_require_test_user_id()` |
| TC-01 | Loại yêu cầu (index) | `brsvc.DEFAULT_REQUEST_TYPE_INDEX` (browser_recovery.py:34) |
| TC-01 | Bộ phận tạo yêu cầu | `brsvc.DEFAULT_DEPARTMENT` (browser_recovery.py:28) |
| TC-01 | Số tiền thu hồi | `brsvc.DEFAULT_AMOUNT` (browser_recovery.py:27) |
| TC-01 | Chứng từ đính kèm | `str(brsvc.ATTACHMENT_PATH)` (browser_recovery.py:40-42) |

TC-01's "UserId nhận tiền" (loại b), TC-02 (cả 2 field đã literal/loại c): giữ nguyên.

### tpe-transaction

| TC | field | nguồn thật |
|---|---|---|
| TC-01 | UserId | `_require_test_user_id()` |
| TC-01 | Loại thông tin | `btpesvc.DEFAULT_INFO_TYPE` (browser_tpe.py:23) |

TC-02/03/04/05/09 đã là literal thật (loại c). TC-06/07/08 (scaffold, `search_value` còn `None`):
giữ nguyên (loại b — chưa có giá trị thật để tra).

## Thiết kế cơ chế

**1. Thêm `"key"` vào đúng các entry (a) ở trên** trong `REGRESSION_CASES` — không đổi
`"label"`/`"expected"` gì khác, chỉ thêm field `"key"` mới (entry loại b/c không có `"key"`,
hoặc nếu đã có key khác cho mục đích riêng thì giữ nguyên, không đụng).

**2. Mỗi feature có 1 dict resolver nhỏ, đặt gần `*_TC_CONFIG` tương ứng:**

```python
_OUTAPP_TESTDATA_RESOLVERS = {
    "user_id": lambda: _require_test_user_id(),
    "zns_phone": lambda: bosvc.DEFAULT_ZNS_PHONE,
    "image_path": lambda: str(bosvc.BANK_TEST_IMAGE_PATH),
    "new_phone": lambda: bosvc.DEFAULT_TEST_PHONE_NUMBER,
    "device_text": lambda: "iPhone 15 Pro Max (test)",
}
_FREEZE_TESTDATA_RESOLVERS = {
    "user_id": lambda: _require_test_user_id(),
    "amount": lambda: bfsvc.DEFAULT_AMOUNT,
    "days": lambda: bfsvc.DEFAULT_FREEZE_DAYS,
    "option_index": lambda: bfsvc.DEFAULT_OPTION_INDEX,
    "amount_tc02": lambda: FREEZE_TC_CONFIG["TC-02"]["amount"],
}
_MONEY_RECOVERY_TESTDATA_RESOLVERS = {
    "user_id": lambda: _require_test_user_id(),
    "type_index": lambda: brsvc.DEFAULT_REQUEST_TYPE_INDEX,
    "department": lambda: brsvc.DEFAULT_DEPARTMENT,
    "amount": lambda: brsvc.DEFAULT_AMOUNT,
    "attachment_path": lambda: str(brsvc.ATTACHMENT_PATH),
}
_TPE_TESTDATA_RESOLVERS = {
    "user_id": lambda: _require_test_user_id(),
    "info_type": lambda: btpesvc.DEFAULT_INFO_TYPE,
}
```

(Key `amount_tc02` tách riêng vì TC-02 freeze-balance dùng giá trị KHÁC TC-01, không qua
`bfsvc.DEFAULT_AMOUNT`.)

**3. 1 hàm dùng chung thay thế nhánh hardcode `user-query`:**

```python
_TESTDATA_RESOLVERS_BY_SLUG = {
    "user-query": None,  # đã có cơ chế riêng _resolve_override_values(), không đụng
    "outapp-ticket": _OUTAPP_TESTDATA_RESOLVERS,
    "freeze-balance": _FREEZE_TESTDATA_RESOLVERS,
    "money-recovery": _MONEY_RECOVERY_TESTDATA_RESOLVERS,
    "tpe-transaction": _TPE_TESTDATA_RESOLVERS,
}

def _with_real_test_data_values(tc: dict, resolvers: dict) -> dict:
    """Trả về bản copy của tc với mọi test_data entry có "key" khớp resolvers được thay "value"
    bằng giá trị thật hiện tại — không mutate REGRESSION_CASES gốc (module-level, dùng chung mọi
    request)."""
    new_test_data = [
        {**item, "value": str(resolvers[item["key"]]())} if item.get("key") in resolvers else item
        for item in tc.get("test_data", [])
    ]
    return {**tc, "test_data": new_test_data}
```

Gọi trong `_grouped_regression_cases()`, thay nhánh `else` hiện tại
(app.py:4572-4573) bằng:

```python
resolvers = _TESTDATA_RESOLVERS_BY_SLUG.get(slug)
if resolvers:
    return [
        {**_with_real_test_data_values(tc, resolvers), "staleness": _regression_case_staleness(tc)}
        for tc in cases
    ]
return [{**tc, "staleness": _regression_case_staleness(tc)} for tc in cases]
```

`user-query` giữ nguyên nhánh riêng đã có (không đụng).

## Error handling

Nếu resolver gọi `_require_test_user_id()` và biến `.env` chưa cấu hình, hàm này tự raise
`HTTPException` — nhưng đây là RENDER TIME của trang regression (GET, không phải POST /run), nên
không nên để lỗi 1 field làm sập cả trang. Bọc mỗi lần gọi resolver bằng try/except, nếu lỗi thì
GIỮ NGUYÊN text symbolic cũ (an toàn, không mất thông tin, không sập trang):

```python
def _with_real_test_data_values(tc: dict, resolvers: dict) -> dict:
    new_test_data = []
    for item in tc.get("test_data", []):
        resolver = resolvers.get(item.get("key"))
        if resolver is None:
            new_test_data.append(item)
            continue
        try:
            new_test_data.append({**item, "value": str(resolver())})
        except Exception:
            new_test_data.append(item)
    return {**tc, "test_data": new_test_data}
```

## Testing

Không có unit test cho phần render Jinja này (route GET đơn giản, đã có test khác không liên
quan). Verify bằng cách chạy sống: mở `/features/outapp-ticket?tab=regression`,
`/features/freeze-balance?tab=regression`, `/features/money-recovery?tab=regression`,
`/features/tpe-transaction?tab=regression` qua curl (đọc HTML thật, `grep` đúng giá trị thật
xuất hiện thay vì tên biến `.env`) cho từng TC đã liệt kê ở trên. Chạy
`.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'` +
`compileall` + `git diff --check` sau mỗi thay đổi.
