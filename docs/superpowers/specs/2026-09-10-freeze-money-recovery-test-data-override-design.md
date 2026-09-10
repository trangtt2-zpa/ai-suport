# Mở rộng cơ chế "Update Data" override cho freeze-balance và money-recovery (TC-01/TC-02)

## Problem

Cơ chế override thật (persisted, ảnh hưởng tới khi bấm "Run") đã được tổng quát hoá và triển
khai cho `tpe-transaction` (xem `docs/superpowers/specs/2026-09-10-generalize-test-data-override-design.md`).
`freeze-balance` và `money-recovery` vẫn còn ở trạng thái cũ: có resolver hiển thị giá trị thật
(`_FREEZE_TESTDATA_RESOLVERS`, `_MONEY_RECOVERY_TESTDATA_RESOLVERS`) nhưng đó chỉ là **hiển thị
đọc-only** — route Run vẫn luôn đọc thẳng từ config module-level (`FREEZE_TC_CONFIG`,
`MONEY_RECOVERY_TC_CONFIG`) hoặc hardcode default trong `bfsvc`/`brsvc`, bỏ qua hoàn toàn giá trị
đang hiển thị. Đây là đúng lỗ hổng mà toàn bộ nỗ lực tổng quát hoá này nhắm tới khắc phục.

## Phạm vi

- Áp dụng cơ chế override cho **freeze-balance TC-01/TC-02** và **money-recovery TC-01/TC-02**
  — 2 TC "tạo ticket/yêu cầu đơn lẻ" mỗi feature, đã có config dict riêng theo từng TC
  (`FREEZE_TC_CONFIG`, `MONEY_RECOVERY_TC_CONFIG`), dễ nối override vào.
- Ngoài phạm vi: **TC-03/04/05 (freeze-balance) và TC-03/04 (money-recovery)** — nhóm
  bulk-create/filter-export, hiện luôn dùng `test_user_id`/default cứng, không có config dict
  theo từng TC. Giữ nguyên như hiện tại.
- Ngoài phạm vi: **outapp-ticket** — cấu trúc khác hẳn (3 route ①②③ + toggle api/browser,
  field "Ảnh chứng từ" chưa có đường dẫn kwarg để override), sẽ làm ở 1 plan riêng sau.
- Ngoài phạm vi: không đụng `_TESTDATA_RESOLVERS_BY_SLUG`/`_FREEZE_TESTDATA_RESOLVERS`/
  `_MONEY_RECOVERY_TESTDATA_RESOLVERS` — cơ chế resolver-rồi-override đã có sẵn từ TPE
  (`_grouped_regression_cases()`'s `else:` branch chạy resolver trước, override sau) và áp dụng
  y nguyên cho 2 slug mới, không cần sửa.
- Ngoài phạm vi: `service_test_data_override.py`, các route save/reset, template
  `feature_detail.html` — tất cả đã tổng quát hoá xong ở lần làm TPE, chỉ cần thêm slug vào
  `TC_OVERRIDE_FIELDS_BY_SLUG` là tự động hoạt động cho slug mới.

## Kiến trúc

### 1. Config field mới — `FREEZE_BALANCE_TC_OVERRIDE_FIELDS`

```python
FREEZE_BALANCE_TC_OVERRIDE_FIELDS = {
    "TC-01": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
        {"key": "amount", "label": "Số tiền đóng băng", "default": lambda: bfsvc.DEFAULT_AMOUNT},
        {"key": "days", "label": "Đóng băng trong (ngày)", "default": lambda: bfsvc.DEFAULT_FREEZE_DAYS},
        {"key": "option_index", "label": "Loại yêu cầu / Nguồn tiếp nhận / Lý do",
         "default": lambda: bfsvc.DEFAULT_OPTION_INDEX},
    ],
    "TC-02": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
        {"key": "amount_tc02", "label": "Số tiền đóng băng (vượt hạn mức)",
         "default": lambda: FREEZE_TC_CONFIG["TC-02"]["amount"]},
    ],
}
```

### 2. Config field mới — `MONEY_RECOVERY_TC_OVERRIDE_FIELDS`

```python
MONEY_RECOVERY_TC_OVERRIDE_FIELDS = {
    "TC-01": [
        {"key": "user_id", "label": "UserId cần thu hồi", "default": lambda: _require_test_user_id()},
        {"key": "type_index", "label": "Loại yêu cầu", "default": lambda: brsvc.DEFAULT_REQUEST_TYPE_INDEX},
        {"key": "department", "label": "Bộ phận tạo yêu cầu", "default": lambda: brsvc.DEFAULT_DEPARTMENT},
        {"key": "amount", "label": "Số tiền thu hồi", "default": lambda: brsvc.DEFAULT_AMOUNT},
    ],
    "TC-02": [
        {"key": "trans_id", "label": "TransID",
         "default": lambda: MONEY_RECOVERY_TC_CONFIG["TC-02"]["trans_id"]},
    ],
}
```

Money-recovery TC-02's `test_data` entry cho TransID (hiện literal `"123456789"`, không có
`"key"`) cần thêm `"key": "trans_id"` — cùng thao tác đã làm cho 6 TC của TPE ở lần trước.

### 3. Dispatch dict — mở rộng `TC_OVERRIDE_FIELDS_BY_SLUG`

```python
TC_OVERRIDE_FIELDS_BY_SLUG = {
    "user-query": USER_QUERY_TC_OVERRIDE_FIELDS,
    "tpe-transaction": TPE_TC_OVERRIDE_FIELDS,
    "freeze-balance": FREEZE_BALANCE_TC_OVERRIDE_FIELDS,
    "money-recovery": MONEY_RECOVERY_TC_OVERRIDE_FIELDS,
}
```

Không cần sửa `_resolve_override_values()`, `_with_current_test_data()`,
`_build_test_data_override_rows()`, 2 route save/reset, hay `feature_detail.html` — tất cả đã đọc
qua `TC_OVERRIDE_FIELDS_BY_SLUG` một cách tổng quát từ lần làm TPE.

### 4. Wire vào Run thật

**freeze-balance** (`freeze_balance_regression_run()`, nhánh fallback cuối hàm — nơi xử lý
TC-01/TC-02 qua `FREEZE_TC_CONFIG`):

```python
cfg = FREEZE_TC_CONFIG.get(tc_id)
if cfg is None:
    raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
values = _resolve_override_values("freeze-balance", tc_id)
test_user_id = values.get("user_id") or _require_test_user_id()
amount = values.get("amount") or values.get("amount_tc02") or cfg["amount"]
try:
    result = await bfsvc.create_ticket(
        test_user_id, amount=amount,
        freeze_days=values.get("days", bfsvc.DEFAULT_FREEZE_DAYS),
        option_index=values.get("option_index", bfsvc.DEFAULT_OPTION_INDEX),
    )
```

(TC-01 và TC-02 dùng 2 field key khác nhau cho amount — `amount`/`amount_tc02` — vì đây là 2
scenario khác nhau [amount hợp lệ vs. amount vượt hạn mức], không nên gộp chung 1 key kẻo sửa
nhầm TC này lại ảnh hưởng TC kia; route đọc cả 2, TC nào cũng chỉ có đúng 1 trong 2 key khớp.
`test_user_id` đọc từ `values.get("user_id") or _require_test_user_id()` thay vì luôn gọi
`_require_test_user_id()` thẳng — theo đúng pattern TPE TC-01. Route hiện tại gọi
`test_user_id = _require_test_user_id()` **một lần duy nhất ở đầu hàm**, dùng chung cho mọi
nhánh tc_id [bulk/unfreeze/filter/TC-01/TC-02] — khi sửa nhánh fallback TC-01/TC-02 phải shadow
lại biến `test_user_id` cục bộ trong nhánh đó bằng dòng trên, không sửa dòng gọi
`_require_test_user_id()` ở đầu hàm [nhánh bulk/unfreeze/filter vẫn phải giữ nguyên hành vi cũ].)

**money-recovery** (`money_recovery_regression_run()`, nhánh fallback cuối hàm — nơi xử lý
TC-01/TC-02 qua `MONEY_RECOVERY_TC_CONFIG`):

```python
cfg = MONEY_RECOVERY_TC_CONFIG.get(tc_id)
if cfg is None:
    raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
values = _resolve_override_values("money-recovery", tc_id)
test_user_id = values.get("user_id") or _require_test_user_id()
try:
    result = await brsvc.create_request(
        test_user_id,
        trans_id=values.get("trans_id", cfg["trans_id"]),
        description=cfg["description"],
        amount=values.get("amount", brsvc.DEFAULT_AMOUNT),
        department=values.get("department", brsvc.DEFAULT_DEPARTMENT),
        request_type_index=values.get("type_index", brsvc.DEFAULT_REQUEST_TYPE_INDEX),
    )
```

(TC-01 không có field `trans_id` trong `MONEY_RECOVERY_TC_OVERRIDE_FIELDS`, nên
`values.get("trans_id", cfg["trans_id"])` luôn fallback đúng về `cfg["trans_id"]` = `None` cho
TC-01. TC-02 không có field `amount`/`department`/`type_index`, nên các `.get(...)` đó fallback
đúng về default của `brsvc` cho TC-02 — TC-02 chỉ test tra `trans_id`, các field khác giữ nguyên
default không đổi. Cùng lưu ý như freeze-balance: route hiện gọi `test_user_id =
_require_test_user_id()` một lần ở đầu hàm dùng chung cho mọi nhánh [bulk/filter/TC-01/TC-02] —
dòng `test_user_id = values.get(...)` ở trên chỉ shadow lại biến cục bộ trong nhánh fallback
TC-01/TC-02, không sửa dòng đầu hàm, không ảnh hưởng nhánh bulk/filter.)

## Error handling

Giữ nguyên toàn bộ error handling đã có (`TestDataOverrideError` → 400 ở route save/reset;
`BrowserFreezeError`/`BrowserRecoveryError` → 400 ở route Run). Không thêm cơ chế lỗi mới.

## Testing

- Test tự động (mirror cấu trúc `test_tpe_test_data_override_route.py`): 1 file test mới
  `test_freeze_money_recovery_test_data_override_route.py` — cấu hình field shape, override
  hiển thị đúng ở tab Regression (test_data), `_build_test_data_override_rows` build đúng, save/
  reset route hoạt động cho 2 slug mới, và Run route thật sự dùng giá trị đã override (mock
  `bfsvc.create_ticket`/`brsvc.create_request`, assert kwargs nhận đúng giá trị override).
- Manual verify qua browser (như đã làm cho TPE): mở tab Update Data của freeze-balance và
  money-recovery, sửa 1 giá trị, lưu, xác nhận tab Regression phản ánh đúng, bấm Run xác nhận
  automation dùng đúng giá trị đã sửa (quan sát cửa sổ Chromium thật).
