# Real-Value Test Data Display Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the regression tab's `test_data` table show the real current value for each field
(e.g. `1000`, `250505000000976`) instead of symbolic text describing an `.env` variable name
(e.g. `"MONEY_RECOVERY_TEST_AMOUNT (mặc định 1.000đ)"`), for 4 features:
`outapp-ticket`/`freeze-balance`/`money-recovery`/`tpe-transaction`.

**Architecture:** Generalize the existing `user-query`-only pattern
(`_resolve_override_values()`/`_with_current_test_data()`) into a small per-feature "resolver
dict" (`key -> callable returning the real current value`) plus one shared helper
`_with_real_test_data_values(tc, resolvers)` that substitutes `test_data` entries' `"value"` at
render time, wired into `_grouped_regression_cases()`. No template changes — `feature_detail.html`
already just prints whatever `p.value` is.

**Tech Stack:** Plain Python dict/function additions in `app.py`. No new dependencies.

## Global Constraints

- Scope is EXACTLY these 4 features. Do NOT touch `user-query` (already has its own correct
  mechanism, untouched by this plan).
- Only add `"key"` to `test_data` entries that have a REAL backing constant (a value that some
  `os.getenv(...)`-backed module constant or `*_TC_CONFIG` literal already holds). Entries
  describing UI-observed runtime behavior with NO backing variable (e.g. money-recovery TC-01's
  "UserId nhận tiền", freeze-balance TC-01's "Số dư ví / ZasID", freeze-balance TC-02's "Loại
  phong toả") are explicitly OUT OF SCOPE — leave their text exactly as-is. Do NOT add new
  capture/instrumentation code to any `browser_*.py` module to manufacture a value for these.
- Do NOT change any `"step"`/`"expected"`/`"actual"`/`"status"` text in `REGRESSION_CASES` —
  this plan only touches `test_data` entries' `"value"`/adds `"key"`.
- Every resolver call must be wrapped so a failure (e.g. `_require_test_user_id()` raising
  `HTTPException` if `.env` is unset) falls back to the ORIGINAL symbolic text rather than
  crashing the whole regression-tab page render.
- No unit tests exist for this Jinja-rendered GET route (repo convention). Verify every task by
  curling the real `/features/{slug}?tab=regression` page and confirming the real value appears
  in the rendered HTML.
- Repo has many unrelated pre-existing uncommitted files (backlog from other work). Every task's
  `git add` must name only `apps/ce_workflow_agent/app.py` — never `git add -A` or `git add .`.
  Before every commit, run `git status --short` and `git diff --cached --stat` to confirm only
  that one file is staged.
- Full spec: `docs/superpowers/specs/2026-09-03-real-value-test-data-design.md`.

---

### Task 1: Shared infrastructure + outapp-ticket

**Files:**
- Modify: `apps/ce_workflow_agent/app.py` — add `_with_real_test_data_values()` helper,
  `_OUTAPP_TESTDATA_RESOLVERS` + `_TESTDATA_RESOLVERS_BY_SLUG` dicts, wire into
  `_grouped_regression_cases()` (currently at app.py:4569-4597), add `"key"` to
  `REGRESSION_CASES["outapp-ticket"]`'s TC-01/02/03/04/07/12/13 `test_data`, and modify
  `_outapp_scaffold_test_data()` (app.py:2125-2140, shared by TC-05/06/08/09/10/11).

**Interfaces:**
- Produces: `_with_real_test_data_values(tc: dict, resolvers: dict) -> dict` — returns a new `tc`
  dict (never mutates the original) whose `test_data` entries get `"value"` replaced by
  `str(resolvers[key]())` for every entry whose `"key"` is a key in `resolvers`; entries with no
  `"key"` or an unrecognized `"key"` are left untouched; if the resolver call raises, the entry
  is also left untouched (falls back to the original symbolic text). Tasks 2-4 reuse this exact
  function unchanged.
- Produces: `_TESTDATA_RESOLVERS_BY_SLUG: dict` — module-level dict, initially
  `{"outapp-ticket": _OUTAPP_TESTDATA_RESOLVERS}`. Tasks 2-4 each add one more `slug: resolvers`
  entry to this same dict — do not redeclare it, only add a line.

- [ ] **Step 1: Add the shared helper `_with_real_test_data_values()`**

Find this exact block in `app.py` (the function immediately before `_grouped_regression_cases`):

```python
def _with_current_test_data(tc: dict, overrides: dict) -> dict:
    """Returns a NEW tc dict whose test_data entries reflect the current override-or-default
    value for every field the Data Test tab can edit — never mutates the original REGRESSION_CASES
    entry, since that's shared, module-level state read by every request."""
    fields = USER_QUERY_TC_OVERRIDE_FIELDS.get(tc["id"])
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


def _grouped_regression_cases(slug: str) -> list:
```

Replace with:

```python
def _with_current_test_data(tc: dict, overrides: dict) -> dict:
    """Returns a NEW tc dict whose test_data entries reflect the current override-or-default
    value for every field the Data Test tab can edit — never mutates the original REGRESSION_CASES
    entry, since that's shared, module-level state read by every request."""
    fields = USER_QUERY_TC_OVERRIDE_FIELDS.get(tc["id"])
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


def _with_real_test_data_values(tc: dict, resolvers: dict) -> dict:
    """Returns a NEW tc dict whose test_data entries show the REAL current value (from an
    os.getenv()-backed constant or *_TC_CONFIG literal) instead of symbolic ".env variable name"
    text, for every entry whose "key" matches `resolvers` — never mutates the original
    REGRESSION_CASES entry (shared, module-level state read by every request). Entries with no
    "key", or whose resolver call raises (e.g. .env not configured), keep their original value —
    this must never crash the regression-tab page render."""
    new_test_data = []
    for entry in tc.get("test_data", []):
        entry = dict(entry)
        resolver = resolvers.get(entry.get("key"))
        if resolver is not None:
            try:
                entry["value"] = str(resolver())
            except Exception:
                pass
        new_test_data.append(entry)
    return {**tc, "test_data": new_test_data}


def _grouped_regression_cases(slug: str) -> list:
```

- [ ] **Step 2: Add `_OUTAPP_TESTDATA_RESOLVERS` and `_TESTDATA_RESOLVERS_BY_SLUG`**

Find this exact line in `app.py` (immediately after `_outapp_scaffold_test_data()`'s closing,
before `_outapp_scaffold_test_steps()`):

```python
def _outapp_scaffold_test_steps(cfg):
```

Add these 2 dicts immediately BEFORE it:

```python
_OUTAPP_TESTDATA_RESOLVERS = {
    "user_id": lambda: _require_test_user_id(),
    "zns_phone": lambda: bosvc.DEFAULT_ZNS_PHONE,
    "image_path": lambda: str(bosvc.BANK_TEST_IMAGE_PATH),
    "new_phone": lambda: bosvc.DEFAULT_TEST_PHONE_NUMBER,
    "device_text": lambda: "iPhone 15 Pro Max (test)",
}
_TESTDATA_RESOLVERS_BY_SLUG = {
    "outapp-ticket": _OUTAPP_TESTDATA_RESOLVERS,
}


def _outapp_scaffold_test_steps(cfg):
```

- [ ] **Step 3: Wire the resolvers into `_grouped_regression_cases()`**

Find this exact block in `app.py`:

```python
def _grouped_regression_cases(slug: str) -> list:
    cases = REGRESSION_CASES.get(slug, [])
    if slug == "user-query":
        cases = [tc for tc in cases if tc["id"] not in USER_QUERY_HIDDEN_TCS]
        tc_groups, group_order, group_keys = USER_QUERY_TC_GROUPS, USER_QUERY_GROUP_ORDER, USER_QUERY_GROUP_KEYS
    elif slug == "outapp-ticket":
        tc_groups = {tc_id: cfg["request_type_label"] for tc_id, cfg in OUTAPP_TC_CONFIG.items()}
        group_order, group_keys = OUTAPP_TICKET_GROUP_ORDER, OUTAPP_TICKET_GROUP_KEYS
    else:
        return [{**tc, "staleness": _regression_case_staleness(tc)} for tc in cases]

    def _sort_key(indexed_tc):
        original_index, tc = indexed_tc
        group = tc_groups.get(tc["id"])
        group_rank = group_order.index(group) if group in group_order else len(group_order)
        return (group_rank, original_index)

    overrides = tdovsvc.list_overrides(slug) if slug == "user-query" else {}
    ordered = sorted(enumerate(cases), key=_sort_key)
    result = []
    for _, tc in ordered:
        if slug == "user-query":
            tc = _with_current_test_data(tc, overrides)
        group = tc_groups.get(tc["id"])
        result.append({
            **tc, "group": group, "group_key": group_keys.get(group),
            "staleness": _regression_case_staleness(tc),
        })
    return result
```

Replace with:

```python
def _grouped_regression_cases(slug: str) -> list:
    cases = REGRESSION_CASES.get(slug, [])
    if slug == "user-query":
        cases = [tc for tc in cases if tc["id"] not in USER_QUERY_HIDDEN_TCS]
        tc_groups, group_order, group_keys = USER_QUERY_TC_GROUPS, USER_QUERY_GROUP_ORDER, USER_QUERY_GROUP_KEYS
    elif slug == "outapp-ticket":
        tc_groups = {tc_id: cfg["request_type_label"] for tc_id, cfg in OUTAPP_TC_CONFIG.items()}
        group_order, group_keys = OUTAPP_TICKET_GROUP_ORDER, OUTAPP_TICKET_GROUP_KEYS
    else:
        resolvers = _TESTDATA_RESOLVERS_BY_SLUG.get(slug)
        if resolvers:
            cases = [_with_real_test_data_values(tc, resolvers) for tc in cases]
        return [{**tc, "staleness": _regression_case_staleness(tc)} for tc in cases]

    def _sort_key(indexed_tc):
        original_index, tc = indexed_tc
        group = tc_groups.get(tc["id"])
        group_rank = group_order.index(group) if group in group_order else len(group_order)
        return (group_rank, original_index)

    overrides = tdovsvc.list_overrides(slug) if slug == "user-query" else {}
    ordered = sorted(enumerate(cases), key=_sort_key)
    result = []
    for _, tc in ordered:
        if slug == "user-query":
            tc = _with_current_test_data(tc, overrides)
        elif slug in _TESTDATA_RESOLVERS_BY_SLUG:
            tc = _with_real_test_data_values(tc, _TESTDATA_RESOLVERS_BY_SLUG[slug])
        group = tc_groups.get(tc["id"])
        result.append({
            **tc, "group": group, "group_key": group_keys.get(group),
            "staleness": _regression_case_staleness(tc),
        })
    return result
```

- [ ] **Step 4: Add `"key"` to outapp-ticket TC-01's `test_data`**

Find this exact block in `app.py`:

```python
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (cấu hình trong .env)"},
                {"label": "Loại yêu cầu", "value": "Xác minh chính chủ"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)"},
                {"label": "Ảnh chứng từ (mọi ô upload)", "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)"},
            ],
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (SSO Microsoft — lần đầu/hết hạn session cần tự xác "
```

Replace with (only 3 `"key"` lines added, everything else — labels, "Loại yêu cầu"/"Nguồn yêu
cầu" values — unchanged):

```python
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (cấu hình trong .env)", "key": "user_id"},
                {"label": "Loại yêu cầu", "value": "Xác minh chính chủ"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)", "key": "zns_phone"},
                {"label": "Ảnh chứng từ (mọi ô upload)", "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)", "key": "image_path"},
            ],
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (SSO Microsoft — lần đầu/hết hạn session cần tự xác "
```

- [ ] **Step 5: Add `"key"` to outapp-ticket TC-02's `test_data`**

Find this exact block:

```python
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (cấu hình trong .env)"},
                {"label": "Loại yêu cầu", "value": "Reset PIN"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)"},
                {"label": "Ảnh chứng từ (mọi ô upload)", "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)"},
            ],
```

Replace with:

```python
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (cấu hình trong .env)", "key": "user_id"},
                {"label": "Loại yêu cầu", "value": "Reset PIN"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)", "key": "zns_phone"},
                {"label": "Ảnh chứng từ (mọi ô upload)", "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)", "key": "image_path"},
            ],
```

- [ ] **Step 6: Add `"key"` to outapp-ticket TC-03's `test_data`**

Find this exact block:

```python
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (cấu hình trong .env)"},
                {"label": "Loại yêu cầu", "value": "Tái sử dụng số điện thoại"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)"},
                {"label": "Số điện thoại cần đăng ký Zalopay", "value": "OUTAPP_TICKET_TEST_NEW_PHONE (mặc định 0909000111 nếu chưa set trong .env)"},
                {"label": "Ảnh chứng từ (4 ô: CCCD 2 mặt + chân dung + SIM/thuê bao)", "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)"},
            ],
```

Replace with:

```python
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (cấu hình trong .env)", "key": "user_id"},
                {"label": "Loại yêu cầu", "value": "Tái sử dụng số điện thoại"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)", "key": "zns_phone"},
                {"label": "Số điện thoại cần đăng ký Zalopay", "value": "OUTAPP_TICKET_TEST_NEW_PHONE (mặc định 0909000111 nếu chưa set trong .env)", "key": "new_phone"},
                {"label": "Ảnh chứng từ (4 ô: CCCD 2 mặt + chân dung + SIM/thuê bao)", "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)", "key": "image_path"},
            ],
```

- [ ] **Step 7: Add `"key"` to outapp-ticket TC-04's `test_data`**

Find this exact block:

```python
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (cấu hình trong .env) — cần đang bị khoá để ③ pass thật"},
                {"label": "Loại yêu cầu", "value": "Mở khóa tài khoản"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)"},
                {"label": "Ảnh chứng từ (2+3 ô, giống TC-01/02)", "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)"},
            ],
```

Replace with:

```python
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (cấu hình trong .env) — cần đang bị khoá để ③ pass thật", "key": "user_id"},
                {"label": "Loại yêu cầu", "value": "Mở khóa tài khoản"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)", "key": "zns_phone"},
                {"label": "Ảnh chứng từ (2+3 ô, giống TC-01/02)", "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)", "key": "image_path"},
            ],
```

- [ ] **Step 8: Add `"key"` to outapp-ticket TC-07's `test_data`**

Find this exact block:

```python
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (cấu hình trong .env)"},
                {"label": "Loại yêu cầu", "value": "Trust Thẻ"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE"},
                {"label": "Ảnh chứng từ (5 ô: 2 thẻ ngân hàng + 2 CCCD + 1 chân dung)",
                 "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH) — dùng chung "
                          "cho cả 5 ô, kể cả phần OCR thẻ (không phải ảnh thẻ thật nên OCR "
                          "thường trả pan=null, xem ghi chú actual bên dưới)"},
            ],
```

Replace with:

```python
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (cấu hình trong .env)", "key": "user_id"},
                {"label": "Loại yêu cầu", "value": "Trust Thẻ"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE", "key": "zns_phone"},
                {"label": "Ảnh chứng từ (5 ô: 2 thẻ ngân hàng + 2 CCCD + 1 chân dung)",
                 "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH) — dùng chung "
                          "cho cả 5 ô, kể cả phần OCR thẻ (không phải ảnh thẻ thật nên OCR "
                          "thường trả pan=null, xem ghi chú actual bên dưới)",
                 "key": "image_path"},
            ],
```

- [ ] **Step 9: Add `"key"` to outapp-ticket TC-12's `test_data`**

Find this exact block:

```python
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (cấu hình trong .env) — đã xác nhận có bank liên kết (KYC Condition)"},
                {"label": "Loại yêu cầu", "value": "Xác minh chính chủ"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)"},
                {"label": "Ảnh chứng từ (2+3 ô, giống TC-01)", "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)"},
            ],
```

Replace with:

```python
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (cấu hình trong .env) — đã xác nhận có bank liên kết (KYC Condition)", "key": "user_id"},
                {"label": "Loại yêu cầu", "value": "Xác minh chính chủ"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)", "key": "zns_phone"},
                {"label": "Ảnh chứng từ (2+3 ô, giống TC-01)", "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)", "key": "image_path"},
            ],
```

- [ ] **Step 10: Add `"key"` to outapp-ticket TC-13's `test_data`, and fix the "Thiết bị..." text**

Find this exact block:

```python
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (6 bank liên kết)"},
                {"label": "Loại yêu cầu", "value": "Xác minh chính chủ"},
                {"label": "Câu hỏi Có/Không (mới)", "value": "Chọn 'Có' — cung cấp được ảnh thẻ ngân hàng"},
                {"label": "Ảnh chứng từ bank (tối thiểu 3 ô theo rule)", "value": "CẦN ảnh trông giống thẻ ngân hàng thật để qua được OCR validate — ~/Downloads/bank_64.jpg hiện KHÔNG đủ"},
                {"label": "Thiết bị từng giao dịch hoặc đăng nhập", "value": "Text tự do, vd 'iPhone 15 Pro Max (test)'"},
            ],
```

Replace with (UserId gets a key; the last field's `"value"` text changes from "example of free
text" framing to stating the actual fixed value the automation always uses, plus a key):

```python
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (6 bank liên kết)", "key": "user_id"},
                {"label": "Loại yêu cầu", "value": "Xác minh chính chủ"},
                {"label": "Câu hỏi Có/Không (mới)", "value": "Chọn 'Có' — cung cấp được ảnh thẻ ngân hàng"},
                {"label": "Ảnh chứng từ bank (tối thiểu 3 ô theo rule)", "value": "CẦN ảnh trông giống thẻ ngân hàng thật để qua được OCR validate — ~/Downloads/bank_64.jpg hiện KHÔNG đủ"},
                {"label": "Thiết bị từng giao dịch hoặc đăng nhập", "value": "iPhone 15 Pro Max (test)", "key": "device_text"},
            ],
```

- [ ] **Step 11: Add `"key"` to `_outapp_scaffold_test_data()` — fixes TC-05/06/08/09/10/11 in one place**

Find this exact block in `app.py`:

```python
def _outapp_scaffold_test_data(cfg):
    """test_data cho TC-02..06/08/09 — CHƯA verify thật (khác TC-01, xem REGRESSION_CASES bên
    dưới)."""
    data = [
        {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (cấu hình trong .env)"},
        {"label": "Loại yêu cầu", "value": cfg["request_type_label"]},
        {"label": "Nguồn yêu cầu", "value": "Call"},
        {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)"},
        {"label": "Ảnh chứng từ (nếu form có ô upload)",
         "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH) — chưa rõ loại này có "
                  "cần upload ảnh hay không, cần verify live"},
    ]
    if "liquidate_option" in cfg:
        data.append({"label": "Phương án thanh lý (chọn ở bước xử lý, chưa tự động hoá)",
                     "value": cfg["liquidate_option"]})
    return data
```

Replace with (only 3 `"key"` additions, nothing else changes):

```python
def _outapp_scaffold_test_data(cfg):
    """test_data cho TC-02..06/08/09 — CHƯA verify thật (khác TC-01, xem REGRESSION_CASES bên
    dưới)."""
    data = [
        {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (cấu hình trong .env)", "key": "user_id"},
        {"label": "Loại yêu cầu", "value": cfg["request_type_label"]},
        {"label": "Nguồn yêu cầu", "value": "Call"},
        {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)", "key": "zns_phone"},
        {"label": "Ảnh chứng từ (nếu form có ô upload)",
         "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH) — chưa rõ loại này có "
                  "cần upload ảnh hay không, cần verify live",
         "key": "image_path"},
    ]
    if "liquidate_option" in cfg:
        data.append({"label": "Phương án thanh lý (chọn ở bước xử lý, chưa tự động hoá)",
                     "value": cfg["liquidate_option"]})
    return data
```

- [ ] **Step 12: Run the automated checks**

Run: `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients && .venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py' && git diff --check`
Expected: compileall silent, `Ran 196 tests ... OK` (or however many currently pass — no
failures/errors), `git diff --check` silent.

- [ ] **Step 13: Live-verify via the real regression-tab page**

```bash
lsof -ti:8800 | xargs -r kill; sleep 1
cd /Users/lap15188/Documents/ai-suport
nohup .venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent > /tmp/uvicorn_testdata.log 2>&1 &
disown
sleep 3
WEB_USER=$(grep '^WEB_USER=' .env | cut -d= -f2-)
WEB_PASSWORD=$(grep '^WEB_PASSWORD=' .env | cut -d= -f2-)
curl -s -c /tmp/cookies_td.txt -X POST http://127.0.0.1:8800/login -d "username=$WEB_USER" -d "password=$WEB_PASSWORD" -o /dev/null -w "login: %{http_code}\n"
curl -s -b /tmp/cookies_td.txt "http://127.0.0.1:8800/features/outapp-ticket?tab=regression" -o /tmp/outapp_regression.html -w "page: %{http_code}\n"
grep -c "OUTAPP_TICKET_TEST_USER_ID (cấu hình trong .env)" /tmp/outapp_regression.html
grep -c "250505000000976" /tmp/outapp_regression.html
grep -c "OUTAPP_TICKET_TEST_ZNS_PHONE" /tmp/outapp_regression.html
grep -c "84388838362" /tmp/outapp_regression.html
grep -c "text tự do" /tmp/outapp_regression.html
```

Expected: `page: 200`. `_with_real_test_data_values()` REPLACES the entire `"value"` string for
every matched `"key"` (not just a fragment inside it), so after the fix the old symbolic text
must be completely gone: the 1st/3rd `grep -c` calls (old symbolic strings
`"OUTAPP_TICKET_TEST_USER_ID (cấu hình trong .env)"`/`"OUTAPP_TICKET_TEST_ZNS_PHONE"`) must be
**0**, and the 2nd/4th `grep -c` calls (real values `250505000000976`/`84388838362`) must be
**greater than 0**. The last `grep -c` (`"text tự do"`) for TC-13's device field should also be
**0** (old "example" framing gone, per Step 10).

- [ ] **Step 14: Commit**

```bash
git add apps/ce_workflow_agent/app.py
git status --short
git diff --cached --stat
```

Confirm the stat shows exactly this 1 file, then:

```bash
git commit -m "$(cat <<'EOF'
outapp-ticket: show real test_data values instead of .env variable names

Generalizes user-query's existing _with_current_test_data() pattern:
new _with_real_test_data_values() helper substitutes a test_data
entry's "value" with the real current value from a resolver dict,
whenever the entry has a matching "key" — falls back to the original
symbolic text if the resolver raises (e.g. .env unset), never crashes
the page render. _TESTDATA_RESOLVERS_BY_SLUG is the extension point
future features register into; this commit only populates
"outapp-ticket". _outapp_scaffold_test_data() (shared by TC-05/06/08/
09/10/11) also updated once, covering all 6 of those TCs together.

TC-13's "Thiết bị từng giao dịch hoặc đăng nhập" field text also
corrected from "Text tự do, vd 'X'" (implying free text) to show the
actual fixed value automation always injects — it was never really
free text.

Live-verified: GET /features/outapp-ticket?tab=regression now shows
the real UserId/ZNS phone/image path values in the rendered HTML.
EOF
)"
```

---

### Task 2: freeze-balance

**Files:**
- Modify: `apps/ce_workflow_agent/app.py` — add `_FREEZE_TESTDATA_RESOLVERS`, add 1 line to
  `_TESTDATA_RESOLVERS_BY_SLUG`, add `"key"` to `REGRESSION_CASES["freeze-balance"]`'s TC-01/02
  `test_data`.

**Interfaces:**
- Consumes: `_with_real_test_data_values()` and `_TESTDATA_RESOLVERS_BY_SLUG` from Task 1
  (already wired into `_grouped_regression_cases()` — this task does NOT touch that function
  again, only adds a dict entry).

- [ ] **Step 1: Add `_FREEZE_TESTDATA_RESOLVERS` and register it**

Find this exact block in `app.py` (written by Task 1):

```python
_OUTAPP_TESTDATA_RESOLVERS = {
    "user_id": lambda: _require_test_user_id(),
    "zns_phone": lambda: bosvc.DEFAULT_ZNS_PHONE,
    "image_path": lambda: str(bosvc.BANK_TEST_IMAGE_PATH),
    "new_phone": lambda: bosvc.DEFAULT_TEST_PHONE_NUMBER,
    "device_text": lambda: "iPhone 15 Pro Max (test)",
}
_TESTDATA_RESOLVERS_BY_SLUG = {
    "outapp-ticket": _OUTAPP_TESTDATA_RESOLVERS,
}
```

Replace with:

```python
_OUTAPP_TESTDATA_RESOLVERS = {
    "user_id": lambda: _require_test_user_id(),
    "zns_phone": lambda: bosvc.DEFAULT_ZNS_PHONE,
    "image_path": lambda: str(bosvc.BANK_TEST_IMAGE_PATH),
    "new_phone": lambda: bosvc.DEFAULT_TEST_PHONE_NUMBER,
    "device_text": lambda: "iPhone 15 Pro Max (test)",
}
# freeze-balance TC-02 dùng số tiền CỐ ĐỊNH khác TC-01 (không qua bfsvc.DEFAULT_AMOUNT) — đọc
# thẳng từ FREEZE_TC_CONFIG để không lặp lại literal ở 2 nơi.
_FREEZE_TESTDATA_RESOLVERS = {
    "user_id": lambda: _require_test_user_id(),
    "amount": lambda: bfsvc.DEFAULT_AMOUNT,
    "days": lambda: bfsvc.DEFAULT_FREEZE_DAYS,
    "option_index": lambda: bfsvc.DEFAULT_OPTION_INDEX,
    "amount_tc02": lambda: FREEZE_TC_CONFIG["TC-02"]["amount"],
}
_TESTDATA_RESOLVERS_BY_SLUG = {
    "outapp-ticket": _OUTAPP_TESTDATA_RESOLVERS,
    "freeze-balance": _FREEZE_TESTDATA_RESOLVERS,
}
```

- [ ] **Step 2: Add `"key"` to freeze-balance TC-01's `test_data`**

Find this exact block in `app.py`:

```python
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)"},
                {"label": "Số dư ví / ZasID", "value": "Tool tự động lấy sau khi điền UserId (readonly)"},
                {"label": "Số tiền đóng băng", "value": "FREEZE_BALANCE_TEST_AMOUNT (mặc định 1.000đ)"},
                {"label": "Đóng băng trong (ngày)", "value": "FREEZE_BALANCE_TEST_DAYS (mặc định 30)"},
                {"label": "Loại phong toả", "value": "Tool tự chọn theo balance vs số tiền (không tự chọn tay)"},
                {"label": "Loại yêu cầu / Nguồn tiếp nhận / Lý do", "value": "Chọn theo index (mặc định index 1) — 3 field verify thật đều load cùng 1 danh sách option"},
            ],
```

Replace with (only 4 `"key"` additions — "Số dư ví / ZasID" and "Loại phong toả" are OUT OF
SCOPE, left exactly as-is with no key added):

```python
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "Số dư ví / ZasID", "value": "Tool tự động lấy sau khi điền UserId (readonly)"},
                {"label": "Số tiền đóng băng", "value": "FREEZE_BALANCE_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Đóng băng trong (ngày)", "value": "FREEZE_BALANCE_TEST_DAYS (mặc định 30)", "key": "days"},
                {"label": "Loại phong toả", "value": "Tool tự chọn theo balance vs số tiền (không tự chọn tay)"},
                {"label": "Loại yêu cầu / Nguồn tiếp nhận / Lý do", "value": "Chọn theo index (mặc định index 1) — 3 field verify thật đều load cùng 1 danh sách option", "key": "option_index"},
            ],
```

- [ ] **Step 3: Add `"key"` to freeze-balance TC-02's `test_data`**

Find this exact block:

```python
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)"},
                {"label": "Số tiền đóng băng", "value": "999,999,999,999đ (cố định trong FREEZE_TC_CONFIG, vượt xa balance thật)"},
                {"label": "Loại phong toả", "value": "Kỳ vọng tool tự chuyển sang \"Phong toả âm\" (khác TC-01 là \"Chỉ phong toả số dư ví\")"},
            ],
```

Replace with (only 2 `"key"` additions — "Loại phong toả" is out of scope):

```python
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "Số tiền đóng băng", "value": "999,999,999,999đ (cố định trong FREEZE_TC_CONFIG, vượt xa balance thật)", "key": "amount_tc02"},
                {"label": "Loại phong toả", "value": "Kỳ vọng tool tự chuyển sang \"Phong toả âm\" (khác TC-01 là \"Chỉ phong toả số dư ví\")"},
            ],
```

- [ ] **Step 4: Run the automated checks**

Run: `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients && .venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py' && git diff --check`
Expected: all silent/passing.

- [ ] **Step 5: Live-verify**

```bash
lsof -ti:8800 | xargs -r kill; sleep 1
cd /Users/lap15188/Documents/ai-suport
nohup .venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent > /tmp/uvicorn_testdata.log 2>&1 &
disown
sleep 3
WEB_USER=$(grep '^WEB_USER=' .env | cut -d= -f2-)
WEB_PASSWORD=$(grep '^WEB_PASSWORD=' .env | cut -d= -f2-)
curl -s -c /tmp/cookies_td.txt -X POST http://127.0.0.1:8800/login -d "username=$WEB_USER" -d "password=$WEB_PASSWORD" -o /dev/null -w "login: %{http_code}\n"
curl -s -b /tmp/cookies_td.txt "http://127.0.0.1:8800/features/freeze-balance?tab=regression" -o /tmp/freeze_regression.html -w "page: %{http_code}\n"
grep -o '<li data-key="amount"[^<]*<[^>]*>[^<]*<[^>]*>[^<]*' /tmp/freeze_regression.html
grep -o '<li data-key="days"[^<]*<[^>]*>[^<]*<[^>]*>[^<]*' /tmp/freeze_regression.html
grep -o '<li data-key="amount_tc02"[^<]*<[^>]*>[^<]*<[^>]*>[^<]*' /tmp/freeze_regression.html
```

Expected: `page: 200`, and the 3 snippets show real numbers (`1000`, `30`, `999999999999`) inside
the `<span class="tc-testdata-value">` text, not the old symbolic strings.

- [ ] **Step 6: Commit**

```bash
git add apps/ce_workflow_agent/app.py
git status --short
git diff --cached --stat
```

Confirm the stat shows exactly this 1 file, then:

```bash
git commit -m "$(cat <<'EOF'
freeze-balance: show real test_data values instead of .env variable names

Adds _FREEZE_TESTDATA_RESOLVERS (user_id/amount/days/option_index/
amount_tc02) and registers it in _TESTDATA_RESOLVERS_BY_SLUG (built
by the previous commit). TC-01's "Số dư ví / ZasID" and TC-02's
"Loại phong toả" are left untouched — no backing variable exists for
either, per the design spec.

Live-verified: GET /features/freeze-balance?tab=regression now shows
1000/30/999999999999 for amount/days/amount_tc02 instead of the old
".env variable name" text.
EOF
)"
```

---

### Task 3: money-recovery

**Files:**
- Modify: `apps/ce_workflow_agent/app.py` — add `_MONEY_RECOVERY_TESTDATA_RESOLVERS`, add 1 line
  to `_TESTDATA_RESOLVERS_BY_SLUG`, add `"key"` to
  `REGRESSION_CASES["money-recovery"]`'s TC-01 `test_data`.

**Interfaces:**
- Consumes: `_with_real_test_data_values()`/`_TESTDATA_RESOLVERS_BY_SLUG` from Task 1 (unchanged).

- [ ] **Step 1: Add `_MONEY_RECOVERY_TESTDATA_RESOLVERS` and register it**

Find this exact block in `app.py` (as left by Task 2):

```python
_TESTDATA_RESOLVERS_BY_SLUG = {
    "outapp-ticket": _OUTAPP_TESTDATA_RESOLVERS,
    "freeze-balance": _FREEZE_TESTDATA_RESOLVERS,
}
```

Replace with:

```python
_MONEY_RECOVERY_TESTDATA_RESOLVERS = {
    "user_id": lambda: _require_test_user_id(),
    "type_index": lambda: brsvc.DEFAULT_REQUEST_TYPE_INDEX,
    "department": lambda: brsvc.DEFAULT_DEPARTMENT,
    "amount": lambda: brsvc.DEFAULT_AMOUNT,
    "attachment_path": lambda: str(brsvc.ATTACHMENT_PATH),
}
_TESTDATA_RESOLVERS_BY_SLUG = {
    "outapp-ticket": _OUTAPP_TESTDATA_RESOLVERS,
    "freeze-balance": _FREEZE_TESTDATA_RESOLVERS,
    "money-recovery": _MONEY_RECOVERY_TESTDATA_RESOLVERS,
}
```

- [ ] **Step 2: Add `"key"` to money-recovery TC-01's `test_data`**

Find this exact block in `app.py`:

```python
            "test_data": [
                {"label": "UserId cần thu hồi", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)"},
                {"label": "UserId nhận tiền", "value": "Tool tự điền sẵn, field bị disable (không cần/không thể điền tay)"},
                {"label": "Loại yêu cầu", "value": "Chọn theo index (mặc định index 3 = \"Xử lý giao dịch lỗi do nội bộ\")"},
                {"label": "Bộ phận tạo yêu cầu", "value": "MONEY_RECOVERY_TEST_DEPARTMENT (mặc định \"CS\")"},
                {"label": "Số tiền thu hồi", "value": "MONEY_RECOVERY_TEST_AMOUNT (mặc định 1.000đ)"},
                {"label": "Chứng từ đính kèm", "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH, dùng chung ảnh test) — field bắt buộc"},
            ],
```

Replace with (only 4 `"key"` additions — "UserId nhận tiền" is out of scope, left unchanged):

```python
            "test_data": [
                {"label": "UserId cần thu hồi", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "UserId nhận tiền", "value": "Tool tự điền sẵn, field bị disable (không cần/không thể điền tay)"},
                {"label": "Loại yêu cầu", "value": "Chọn theo index (mặc định index 3 = \"Xử lý giao dịch lỗi do nội bộ\")", "key": "type_index"},
                {"label": "Bộ phận tạo yêu cầu", "value": "MONEY_RECOVERY_TEST_DEPARTMENT (mặc định \"CS\")", "key": "department"},
                {"label": "Số tiền thu hồi", "value": "MONEY_RECOVERY_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Chứng từ đính kèm", "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH, dùng chung ảnh test) — field bắt buộc", "key": "attachment_path"},
            ],
```

TC-02's `test_data` (TransID / Mô tả chi tiết giao dịch) is already literal — do not touch it.

- [ ] **Step 3: Run the automated checks**

Run: `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients && .venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py' && git diff --check`
Expected: all silent/passing.

- [ ] **Step 4: Live-verify**

```bash
lsof -ti:8800 | xargs -r kill; sleep 1
cd /Users/lap15188/Documents/ai-suport
nohup .venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent > /tmp/uvicorn_testdata.log 2>&1 &
disown
sleep 3
WEB_USER=$(grep '^WEB_USER=' .env | cut -d= -f2-)
WEB_PASSWORD=$(grep '^WEB_PASSWORD=' .env | cut -d= -f2-)
curl -s -c /tmp/cookies_td.txt -X POST http://127.0.0.1:8800/login -d "username=$WEB_USER" -d "password=$WEB_PASSWORD" -o /dev/null -w "login: %{http_code}\n"
curl -s -b /tmp/cookies_td.txt "http://127.0.0.1:8800/features/money-recovery?tab=regression" -o /tmp/moneyrecovery_regression.html -w "page: %{http_code}\n"
grep -o '<li data-key="department"[^<]*<[^>]*>[^<]*<[^>]*>[^<]*' /tmp/moneyrecovery_regression.html
grep -o '<li data-key="amount"[^<]*<[^>]*>[^<]*<[^>]*>[^<]*' /tmp/moneyrecovery_regression.html
grep -o '<li data-key="type_index"[^<]*<[^>]*>[^<]*<[^>]*>[^<]*' /tmp/moneyrecovery_regression.html
```

Expected: `page: 200`; department shows `CS`, amount shows `1000`, type_index shows `3` — none of
the old `MONEY_RECOVERY_TEST_*` symbolic text remains for these 3 fields.

- [ ] **Step 5: Commit**

```bash
git add apps/ce_workflow_agent/app.py
git status --short
git diff --cached --stat
```

Confirm the stat shows exactly this 1 file, then:

```bash
git commit -m "$(cat <<'EOF'
money-recovery: show real test_data values instead of .env variable names

Adds _MONEY_RECOVERY_TESTDATA_RESOLVERS (user_id/type_index/
department/amount/attachment_path) and registers it in
_TESTDATA_RESOLVERS_BY_SLUG. TC-01's "UserId nhận tiền" is left
untouched — no backing variable exists for it (autofilled/disabled
UI field, never read back by code), per the design spec. TC-02 needed
no change (already literal).

Live-verified: GET /features/money-recovery?tab=regression now shows
CS/1000/3 for department/amount/type_index instead of the old ".env
variable name" text.
EOF
)"
```

---

### Task 4: tpe-transaction

**Files:**
- Modify: `apps/ce_workflow_agent/app.py` — add `_TPE_TESTDATA_RESOLVERS`, add 1 line to
  `_TESTDATA_RESOLVERS_BY_SLUG`, add `"key"` to `REGRESSION_CASES["tpe-transaction"]`'s TC-01
  `test_data`.

**Interfaces:**
- Consumes: `_with_real_test_data_values()`/`_TESTDATA_RESOLVERS_BY_SLUG` from Task 1 (unchanged).

- [ ] **Step 1: Add `_TPE_TESTDATA_RESOLVERS` and register it**

Find this exact block in `app.py` (as left by Task 3):

```python
_TESTDATA_RESOLVERS_BY_SLUG = {
    "outapp-ticket": _OUTAPP_TESTDATA_RESOLVERS,
    "freeze-balance": _FREEZE_TESTDATA_RESOLVERS,
    "money-recovery": _MONEY_RECOVERY_TESTDATA_RESOLVERS,
}
```

Replace with:

```python
_TPE_TESTDATA_RESOLVERS = {
    "user_id": lambda: _require_test_user_id(),
    "info_type": lambda: btpesvc.DEFAULT_INFO_TYPE,
}
_TESTDATA_RESOLVERS_BY_SLUG = {
    "outapp-ticket": _OUTAPP_TESTDATA_RESOLVERS,
    "freeze-balance": _FREEZE_TESTDATA_RESOLVERS,
    "money-recovery": _MONEY_RECOVERY_TESTDATA_RESOLVERS,
    "tpe-transaction": _TPE_TESTDATA_RESOLVERS,
}
```

- [ ] **Step 2: Add `"key"` to tpe-transaction TC-01's `test_data`**

Find this exact block in `app.py`:

```python
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)"},
                {"label": "Loại thông tin", "value": "UserID (TPE_TEST_INFO_TYPE, 1 trong 9 option thật: TransID/UserID/AppUser/AppTransID/Phone number/RefTransID/Phone (Cổng)/Email (Cổng)/Description)"},
            ],
```

Replace with:

```python
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "Loại thông tin", "value": "UserID (TPE_TEST_INFO_TYPE, 1 trong 9 option thật: TransID/UserID/AppUser/AppTransID/Phone number/RefTransID/Phone (Cổng)/Email (Cổng)/Description)", "key": "info_type"},
            ],
```

TC-02/03/04/05/09's `test_data` are already literal — do not touch them. TC-06/07/08 (scaffold,
`search_value` still `None`) are out of scope — do not touch `_tpe_scaffold_test_data()`.

- [ ] **Step 3: Run the automated checks**

Run: `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients && .venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py' && git diff --check`
Expected: all silent/passing.

- [ ] **Step 4: Live-verify**

```bash
lsof -ti:8800 | xargs -r kill; sleep 1
cd /Users/lap15188/Documents/ai-suport
nohup .venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent > /tmp/uvicorn_testdata.log 2>&1 &
disown
sleep 3
WEB_USER=$(grep '^WEB_USER=' .env | cut -d= -f2-)
WEB_PASSWORD=$(grep '^WEB_PASSWORD=' .env | cut -d= -f2-)
curl -s -c /tmp/cookies_td.txt -X POST http://127.0.0.1:8800/login -d "username=$WEB_USER" -d "password=$WEB_PASSWORD" -o /dev/null -w "login: %{http_code}\n"
curl -s -b /tmp/cookies_td.txt "http://127.0.0.1:8800/features/tpe-transaction?tab=regression" -o /tmp/tpe_regression.html -w "page: %{http_code}\n"
grep -o '<li data-key="info_type"[^<]*<[^>]*>[^<]*<[^>]*>[^<]*' /tmp/tpe_regression.html
grep -o '<li data-key="user_id"[^<]*<[^>]*>[^<]*<[^>]*>[^<]*' /tmp/tpe_regression.html
```

Expected: `page: 200`; info_type shows `UserID`, user_id shows `250505000000976`.

- [ ] **Step 5: Commit**

```bash
git add apps/ce_workflow_agent/app.py
git status --short
git diff --cached --stat
```

Confirm the stat shows exactly this 1 file, then:

```bash
git commit -m "$(cat <<'EOF'
tpe-transaction: show real test_data values instead of .env variable names

Adds _TPE_TESTDATA_RESOLVERS (user_id/info_type) and registers it in
_TESTDATA_RESOLVERS_BY_SLUG (now populated for all 4 in-scope
features). Only TC-01 needed a change — TC-02/03/04/05/09 were
already literal, and TC-06/07/08 (scaffold, search_value still None)
are out of scope per the design spec.

Live-verified: GET /features/tpe-transaction?tab=regression now
shows UserID/250505000000976 for info_type/user_id instead of the
old ".env variable name" text.
EOF
)"
```

---

## Final check (after all 4 tasks)

- [ ] Run the full suite one more time: `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients && .venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py' && git diff --check`
- [ ] Confirm `_TESTDATA_RESOLVERS_BY_SLUG` in `app.py` has all 4 keys:
  `outapp-ticket`/`freeze-balance`/`money-recovery`/`tpe-transaction` (run
  `grep -A6 '_TESTDATA_RESOLVERS_BY_SLUG = {' apps/ce_workflow_agent/app.py`).
- [ ] Open each of `/features/outapp-ticket?tab=regression`,
  `/features/freeze-balance?tab=regression`, `/features/money-recovery?tab=regression`,
  `/features/tpe-transaction?tab=regression` in a real browser, expand a few TCs' "Test Data"
  section, and visually confirm real values show up (not `.env` variable names) for every field
  this plan touched, while the explicitly out-of-scope fields (UserId nhận tiền, Số dư ví/ZasID,
  Loại phong toả) still show their original descriptive text unchanged.
