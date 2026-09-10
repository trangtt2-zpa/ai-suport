# Tổng quát hoá cơ chế "Update Data" override (thí điểm: TPE - Thông tin giao dịch)

## Problem

Tab "Update Data" hiện tồn tại ở cả 5 feature chính, nhưng thực chất là **2 cơ chế khác nhau**:

1. **user-query (Thông tin tài khoản)**: cơ chế override thật — sửa từng field theo từng TC, lưu
   DB (`service_test_data_override.py`), và **giá trị sửa được dùng thật khi bấm "Run"** (qua
   `_resolve_override_values()` trong các route `/features/user-query/regression/{tc_id}/run`).
2. **4 feature còn lại** (outapp-ticket, freeze-balance, money-recovery, tpe-transaction): chỉ có
   "Test Data Factory" — tạo 1 spec/checklist tham khảo, **không** ảnh hưởng gì tới khi Run thật.

Team muốn cơ chế override thật (như user-query) áp dụng cho các feature còn lại, bắt đầu thí
điểm với **tpe-transaction** trước khi nhân rộng.

## Phạm vi

- Tổng quát hoá phần code hiện đang hard-code riêng cho `"user-query"` trong `app.py` và
  `templates/feature_detail.html` (không đụng `service_test_data_override.py` — file này đã
  hoàn toàn tổng quát sẵn, mọi hàm đều nhận `feature_slug` làm tham số, không có logic riêng
  cho user-query).
- Áp dụng cơ chế đã tổng quát hoá cho **tpe-transaction** (thí điểm).
- Ngoài phạm vi: outapp-ticket, freeze-balance, money-recovery — sẽ làm ở lần sau, theo đúng
  pattern đã verify ở lần thí điểm này.
- Ngoài phạm vi: không đụng "Test Data Factory" (`service_test_data_factory.py`,
  `FEATURE_FIELDS`) — đây là cơ chế khác, vẫn giữ nguyên cho 3 feature chưa làm.

## Kiến trúc

### 1. Config field mới — `TPE_TC_OVERRIDE_FIELDS`

Đặt ngay cạnh `USER_QUERY_TC_OVERRIDE_FIELDS`, cùng shape `{tc_id: [{"key", "label", "default"}]}`:

```python
TPE_TC_OVERRIDE_FIELDS = {
    "TC-01": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
    ],
    "TC-02": [
        {"key": "search_value", "label": "TransID",
         "default": lambda: TPE_TC_CONFIG["TC-02"]["search_value"]},
    ],
    "TC-03": [
        {"key": "search_value", "label": "AppUser",
         "default": lambda: TPE_TC_CONFIG["TC-03"]["search_value"]},
    ],
    "TC-04": [
        {"key": "search_value", "label": "AppTransID",
         "default": lambda: TPE_TC_CONFIG["TC-04"]["search_value"]},
    ],
    "TC-05": [
        {"key": "search_value", "label": "Phone number",
         "default": lambda: TPE_TC_CONFIG["TC-05"]["search_value"]},
    ],
    "TC-06": [
        {"key": "search_value", "label": "RefTransID",
         "default": lambda: TPE_TC_CONFIG["TC-06"]["search_value"]},
    ],
    "TC-09": [
        {"key": "search_value", "label": "Description",
         "default": lambda: TPE_TC_CONFIG["TC-09"]["search_value"]},
    ],
}
```

Không có TC-07/08 (đã bị xoá khỏi `REGRESSION_CASES`/`TPE_TC_CONFIG` — xem lịch sử gần đây).

### 2. Dict điều phối — `TC_OVERRIDE_FIELDS_BY_SLUG`

```python
TC_OVERRIDE_FIELDS_BY_SLUG = {
    "user-query": USER_QUERY_TC_OVERRIDE_FIELDS,
    "tpe-transaction": TPE_TC_OVERRIDE_FIELDS,
}
```

Mọi chỗ hiện đang so sánh `slug == "user-query"` để bật cơ chế override đổi thành
`slug in TC_OVERRIDE_FIELDS_BY_SLUG`. Khi làm thêm feature khác (lần sau), chỉ cần thêm 1 dòng
vào dict này + định nghĩa `<SLUG>_TC_OVERRIDE_FIELDS` tương ứng — không cần sửa lại các hàm/route
đã tổng quát hoá.

### 3. Helper tổng quát hoá

```python
def _resolve_override_values(slug, tc_id):
    """Current value (override if saved, else default) cho mọi field override được của tc_id
    thuộc slug. Single source cả route Run lẫn tab Update Data đều đọc qua, tránh lệch nhau."""
    fields = TC_OVERRIDE_FIELDS_BY_SLUG.get(slug, {}).get(tc_id, [])
    return {
        field["key"]: tdovsvc.get_current_value(slug, tc_id, field["key"], field["default"]())
        for field in fields
    }


def _with_current_test_data(slug, tc, overrides):
    """Trả về bản sao tc với test_data phản ánh giá trị override-hoặc-default hiện tại — không
    sửa REGRESSION_CASES gốc (module-level, dùng chung mọi request)."""
    fields = TC_OVERRIDE_FIELDS_BY_SLUG.get(slug, {}).get(tc["id"])
    if not fields:
        return tc
    default_by_key = {f["key"]: f["default"] for f in fields}
    new_test_data = []
    for entry in tc["test_data"]:
        entry = dict(entry)
        key = entry.get("key")
        if key and key in default_by_key:
            override_key = (tc["id"], key)
            if override_key in overrides:
                entry["value"] = overrides[override_key]
            else:
                try:
                    entry["value"] = default_by_key[key]()
                except HTTPException:
                    entry["value"] = "(chưa cấu hình OUTAPP_TICKET_TEST_USER_ID)"
        new_test_data.append(entry)
    return {**tc, "test_data": new_test_data}
```

`_resolve_override_values` đổi signature từ `(tc_id)` sang `(slug, tc_id)` — mọi call site hiện
có trong route Run của user-query (11 chỗ, xem investigation) đổi từ
`_resolve_override_values("TC-07")` sang `_resolve_override_values("user-query", "TC-07")`.

### 4. Route — gộp thành 1 route tham số hoá

Thay 2 route cứng `/features/user-query/test-data-override/save` và `/reset` bằng:

```python
@app.post("/features/{slug}/test-data-override/save")
async def test_data_override_save(slug: str, tc_id: str = Form(...), field_key: str = Form(...),
                                   value: str = Form(...), user: str = Depends(require_login)):
    fields = TC_OVERRIDE_FIELDS_BY_SLUG.get(slug, {}).get(tc_id, [])
    if field_key not in {f["key"] for f in fields}:
        raise HTTPException(status_code=400, detail=f"Field '{field_key}' không hợp lệ cho {tc_id}.")
    try:
        tdovsvc.set_override(slug, tc_id, field_key, value, user)
    except tdovsvc.TestDataOverrideError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"value": tdovsvc.get_current_value(slug, tc_id, field_key, value)}


@app.post("/features/{slug}/test-data-override/reset")
async def test_data_override_reset(slug: str, tc_id: str = Form(...), field_key: str = Form(...),
                                    user: str = Depends(require_login)):
    fields = TC_OVERRIDE_FIELDS_BY_SLUG.get(slug, {}).get(tc_id, [])
    field = next((f for f in fields if f["key"] == field_key), None)
    if field is None:
        raise HTTPException(status_code=400, detail=f"Field '{field_key}' không hợp lệ cho {tc_id}.")
    try:
        tdovsvc.reset_to_default(slug, tc_id, field_key)
    except tdovsvc.TestDataOverrideError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"value": field["default"]()}
```

Route cũ (`/features/user-query/test-data-override/save|reset`) bị xoá hẳn (không giữ song song
để tránh 2 đường dẫn cùng làm 1 việc) — cần đổi luôn URL gọi ở JS (mục 6).

### 5. Wire vào Run thật của tpe-transaction

```python
@app.post("/features/tpe-transaction/regression/{tc_id}/run")
async def tpe_transaction_regression_run(tc_id: str, user: str = Depends(require_login)):
    cfg = TPE_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    values = _resolve_override_values("tpe-transaction", tc_id)
    test_user_id = values.get("user_id") or _require_test_user_id()
    search_value = values.get("search_value", cfg["search_value"])
    try:
        result = await btpesvc.search_transactions(test_user_id, info_type=cfg["info_type"],
                                                     search_value=search_value)
```

(TC-01 override field là `user_id`, TC-02..09 là `search_value` — `.get(...)` với fallback đúng
cho từng trường hợp, tương tự cách user-query xử lý TC-01..06 fallback ở cuối route của nó.)

### 6. Template — tổng quát hoá Jinja + JS

- Route handler `feature_detail()` truyền thêm biến `tc_override_slugs = set(TC_OVERRIDE_FIELDS_BY_SLUG)`
  vào `render(...)`.
- Mọi `{% if slug == 'user-query' %}` liên quan tới Update Data (dòng 48/58/127/221 theo khảo sát)
  đổi thành `{% if slug in tc_override_slugs %}`.
- Khối xây `test_data_override_rows` trong `feature_detail()` (hiện `if slug == "user-query":`)
  đổi thành `if slug in TC_OVERRIDE_FIELDS_BY_SLUG:`, và bên trong đọc
  `TC_OVERRIDE_FIELDS_BY_SLUG[slug]` thay vì hằng `USER_QUERY_TC_OVERRIDE_FIELDS`.
- JS `submitOverrideValue()`/`resetOverride()` đang hard-code URL
  `/features/user-query/test-data-override/save|reset` — đổi sang dùng biến `SLUG` đã có sẵn ở
  top-level script (đã fix bug `const`→`var` cho biến này trước đó trong cùng file):
  `fetch('/features/' + SLUG + '/test-data-override/save', ...)`.
- `_grouped_regression_cases()`: **đính chính so với bản nháp ban đầu của mục này** — `tpe-transaction`
  đi qua nhánh `else:` (không group) chứ không qua vòng lặp grouped-path (vòng đó chỉ chạy cho
  `user-query`/`outapp-ticket`), nên nhánh `elif slug in _TESTDATA_RESOLVERS_BY_SLUG:` bên trong
  vòng lặp đó thực ra KHÔNG bao giờ chạy cho `tpe-transaction` — sửa nhầm chỗ đó sẽ không có tác
  dụng gì. Chỗ cần sửa thật là nhánh `else:` (đầu hàm) — sau khi áp dụng
  `_TESTDATA_RESOLVERS_BY_SLUG` (giữ nguyên, không xoá) như hiện tại, áp dụng thêm
  `_with_current_test_data(slug, tc, overrides)` cho `slug in TC_OVERRIDE_FIELDS_BY_SLUG`, **theo
  đúng thứ tự resolver trước, override sau** — override chỉ đụng đúng key nó sở hữu (VD TC-01's
  `user_id`) nên không đè lên field hiển thị-only mà resolver phụ trách (VD TC-01's `info_type`,
  TC-02's `user_id` tham chiếu). Đảo thứ tự (override trước, resolver sau) sẽ khiến resolver ghi
  đè mất override vừa lưu — xem chi tiết trong plan implementation.

## Error handling

Giữ nguyên toàn bộ error handling đã có (validate field không hợp lệ → 400; lỗi DB →
`TestDataOverrideError` → 400; giá trị rỗng/quá 500 ký tự → chặn ở `set_override()`). Không thêm
cơ chế lỗi mới.

## Testing

- Test tự động: `apps/ce_workflow_agent` có unittest suite — thêm test cho
  `_resolve_override_values("tpe-transaction", "TC-02")` (mock `tdovsvc`), test route
  `/features/tpe-transaction/test-data-override/save|reset` (field hợp lệ/không hợp lệ), test
  route `/features/user-query/test-data-override/save|reset` VẪN hoạt động đúng qua route mới
  tham số hoá (regression — không được phá cơ chế cũ khi tổng quát hoá).
- Manual verify qua browser: mở tab Update Data của TPE, sửa 1 giá trị (vd TC-02 TransID), lưu,
  quay qua tab Regression xác nhận test_data hiển thị đúng giá trị mới, bấm "Run" TC-02 xác nhận
  search dùng đúng giá trị đã sửa (không phải giá trị mặc định cũ). Xác nhận user-query's Update
  Data tab vẫn hoạt động y hệt trước (không regression).
