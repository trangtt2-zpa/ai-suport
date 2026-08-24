# Editable, persisted test data per testcase — "Thông tin tài khoản" (user-query)

## Problem

Every automated testcase for the "Thông tin tài khoản" feature reads its input values from
hardcoded Python constants (`USER_QUERY_TC_CONFIG` in `app.py`, plus scattered env-var-backed
constants like `USER_QUERY_LOCK_DESCRIPTION`). The web app's existing "🧬 Data Test" tab
(`service_test_data_factory.py`) looks like it should let an operator change these values, but it
doesn't: filling out that form only saves a "spec pack" record to SQLite that documents intent —
no route that actually runs a testcase (`user_query_regression_run()`) ever reads a pack back. The
operator has no way to point a TC at a different value without editing Python source.

The user wants: keep every current hardcoded value as the default (never lose it), but let an
operator change the value a specific TC actually uses, on the Data Test tab, with the change
persisted (not lost on reload/restart) until explicitly reset back to default.

## Non-goals

- **Not the existing Test Data Factory.** `service_test_data_factory.py`'s pack mechanism is
  deliberately `SPEC_ONLY` (its own `disclaimer` field says no real automation reads it) and
  serves a different purpose — documenting prep for scenarios that need real, manual setup. This
  feature does not touch that table, its routes, or its UI. It adds a new, separate mechanism.
- **Not multiple named data sets per TC.** Each TC has exactly one "current value" per overridable
  field — either the code-level default, or the one saved override. No scenario library, no
  picking between several saved sets. (Confirmed with the user during brainstorming.)
- **Not other CSTool features yet.** Scoped to `user-query` only. If it proves useful, the same
  mechanism can be extended to `outapp-ticket`/`freeze-balance`/`money-recovery`/`tpe-transaction`
  as a separate follow-up.
- **Not TC-14/15/16 or TC-17/18/19.** TC-14/15/16 (Hậu kiểm KYC/Face Authen) act on whichever
  row is first/last in a live queue of real customers — there is no "test data" to override.
  TC-17/18/19 deliberately generate a brand-new UserID + phone via gRPC on every single Run
  (a design decided earlier this session specifically to stop depending on any fixed/shared
  value) — adding an override here would contradict that design. Both are explicitly excluded.

## Scope: which TCs, which fields

14 TCs get override support. The default value for each field is *read from*, not duplicated
from, the existing constants — the new field-schema table below stores which existing constant
each field's default comes from, so there is exactly one place each default is written down.

| TC | Overridable fields | Existing default source |
|---|---|---|
| TC-01 | `user_id` | `_require_test_user_id()` |
| TC-02 | `user_id`, `search_value` (Số giấy tờ) | `_require_test_user_id()`, `USER_QUERY_TC_CONFIG["TC-02"]["search_value"]` |
| TC-03 | `user_id` (not-found id) | `USER_QUERY_TC_CONFIG["TC-03"]["search_value"]` |
| TC-04 | `user_id`, `search_value` (Số điện thoại) | `_require_test_user_id()`, `USER_QUERY_TC_CONFIG["TC-04"]["search_value"]` |
| TC-05 | `user_id`, `search_value` (SĐT Zalo) | `_require_test_user_id()`, `USER_QUERY_TC_CONFIG["TC-05"]["search_value"]` |
| TC-06 | `user_id`, `search_value` (ZALO_ID) | `_require_test_user_id()`, `USER_QUERY_TC_CONFIG["TC-06"]["search_value"]` |
| TC-07 | `user_id`, `lock_reason` | `_require_test_user_id()`, `buqsvc.DEFAULT_LOCK_REASON` |
| TC-08 | `user_id`, `fraud_comment` | `_require_test_user_id()`, `USER_QUERY_FRAUD_COMMENT` |
| TC-09 | `user_id`, `toggle_reason` | `_require_test_user_id()`, `USER_QUERY_MMF_TOGGLE_REASON` |
| TC-10 | `user_id` | `_require_test_user_id()` |
| TC-11 | `user_id` | `_require_test_user_id()` |
| TC-12 | `file_path` | `buqsvc.BULK_ACCOUNT_TEST_FILE` |
| TC-13 | `file_path` | `buqsvc.BULK_MMF_TEST_FILE` |
| TC-20 | `user_id` | `_require_test_user_id()` |

`info_type` (which of the 5 lookup types TC-01/02/04/05/06 each test) is **not** overridable —
it's the identity of the TC itself, not test data. Changing which field a TC's search_value must
belong to (e.g. document number vs. phone) only makes sense by running a different TC.

User confirmed explicitly: `user_id` **is** overridable per TC (not pinned to the shared
`OUTAPP_TICKET_TEST_USER_ID` global) — each TC's stored override is independent, so TC-02 can
point at a different test account than TC-07 without affecting it. This needs no special-casing:
every affected function already verifies its result against whichever `user_id` it's given, so
passing a different one is already correct behavior, not a new code path.

## Data model

New service module `apps/ce_workflow_agent/service_test_data_override.py`, same structural
pattern as `service_notes.py`/`service_tc_requests.py` (SQLite-backed, own `.sqlite3` file, own
`DB_PATH` env override — `CE_TEST_DATA_OVERRIDE_DB_PATH`).

Table `test_data_overrides`:

| Column | Type | Notes |
|---|---|---|
| `feature_slug` | TEXT | `user-query` for now |
| `tc_id` | TEXT | e.g. `TC-02` |
| `field_key` | TEXT | e.g. `search_value` |
| `value` | TEXT | the override, as entered |
| `updated_at` | TEXT (ISO) | overwritten in place, no history — same simplicity level as Notes/TC Requests |
| `updated_by` | TEXT | the logged-in `WEB_USER` who last changed it |

Primary key `(feature_slug, tc_id, field_key)`. A row's *absence* means "using default" — deleting
a row (via reset-to-default) is how a field returns to its code-level default; the default itself
never lives in this table.

Three functions:
- `get_current_value(feature_slug, tc_id, field_key, default)` → the stored override, or `default`
  if no row exists. Every call site passes its own existing hardcoded value as `default`, so this
  function can never return `None`/empty unless the caller's own default is that.
- `set_override(feature_slug, tc_id, field_key, value, updated_by)` → upsert.
- `reset_to_default(feature_slug, tc_id, field_key)` → delete the row if present (no-op if absent).
- `list_overrides(feature_slug)` → all current rows for a feature, keyed by `(tc_id, field_key)`,
  used once per page render to avoid N queries when building the Data Test tab / test_data lists.

## Field schema

A new dict in `app.py`, `USER_QUERY_TC_OVERRIDE_FIELDS`, keyed by `tc_id`, each entry a list of
`{"key", "label", "default": <callable returning current default>}`. Using a callable (not a
literal) for `default` matters because several defaults come from env-var-backed constants that
are only stable at call time (`_require_test_user_id()` raises if unset, `USER_QUERY_TC_CONFIG`
values are already module-level constants so a lambda returning them is enough):

```python
USER_QUERY_TC_OVERRIDE_FIELDS = {
    "TC-01": [{"key": "user_id", "label": "UserId", "default": _require_test_user_id}],
    "TC-02": [
        {"key": "user_id", "label": "UserId", "default": _require_test_user_id},
        {"key": "search_value", "label": "Số giấy tờ",
         "default": lambda: USER_QUERY_TC_CONFIG["TC-02"]["search_value"]},
    ],
    # ... one entry per row in the table above ...
}
```

## UI: Data Test tab

New block in `feature_detail.html`'s `datatest-section`, below the existing "Tạo test data pack"
form (untouched) — a plain list, one row per overridable field across the 14 TCs:

```
🔧 Giá trị đang dùng cho từng testcase

TC-01  UserId            250505000000976                          [Sửa]
TC-02  UserId            250505000000976                          [Sửa]
       Số giấy tờ         040300018544                              [Sửa]
TC-07  UserId            250505000000976                          [Sửa]
       Lý do khóa         Khóa theo yêu cầu chủ ví Zalopay...       [Sửa]
...
```

"Sửa" swaps the value cell for a text input + "Lưu"/"Hủy" (same interaction shape as Test
Design's "Chỉnh sửa"/"Lưu chỉnh sửa", but this one actually persists server-side via
`POST /features/user-query/test-data-override/save`). A field whose current value differs from
its default shows a small "(đã đổi)" badge and a "Dùng lại mặc định" button that calls
`POST /features/user-query/test-data-override/reset`.

Both routes re-render just this block (small HTML fragment response, swapped in via `fetch()`),
not a full page reload — consistent with this app's existing `data-loading-*` / fragment-update
patterns elsewhere.

## Keeping the Regression tab honest

The Regression tab's per-TC `test_data` list (the one showing labels like "Zalopay_id (Userid):
250505000000976") is **display only** today, built from the static strings in `REGRESSION_CASES`.
Left alone, it would show the stale default forever even after an override is saved elsewhere —
confusing, since Run would silently use a different value than what's displayed.

Fix: when building `regression_cases` for the template (`_grouped_regression_cases()` or the
route that renders `feature_detail.html`), for every TC in `USER_QUERY_TC_OVERRIDE_FIELDS`,
resolve each overridable field's current value via `get_current_value()` and splice it into that
TC's already-existing `test_data` entries in place of the hardcoded default substring, keyed by
a `"key"` field added to those `test_data` dicts (the same `key` mechanism already used for
`saveTestDataValue`/`loadTestData`'s post-run display — this reuses that existing convention for
a different purpose: pre-run display of the *current* input, not a post-run *result*).

## Run flow

`user_query_regression_run()`, for every one of the 14 TCs, resolves each overridable field via
`get_current_value(...)` before calling into `browser_userquery`, in place of reading
`USER_QUERY_TC_CONFIG`/the env-var constant directly. To avoid declaring each field's default in
two places (once in `USER_QUERY_TC_OVERRIDE_FIELDS` for the UI, once again inline in the route),
the route resolves through the same schema dict — a small helper does the lookup for whichever
TC is running:

```python
def _resolve_override_values(tc_id):
    return {
        f["key"]: tdovsvc.get_current_value("user-query", tc_id, f["key"], f["default"]())
        for f in USER_QUERY_TC_OVERRIDE_FIELDS.get(tc_id, [])
    }

# TC-02:
if tc_id == "TC-02":
    values = _resolve_override_values("TC-02")
    result = await buqsvc.search_profile(
        values["user_id"], info_type="Số giấy tờ", search_value=values["search_value"],
    )
    ...
```

`USER_QUERY_TC_OVERRIDE_FIELDS`'s `default` callables are therefore the single source of truth for
"what does TC-02's `search_value` default to" — both the Data Test tab listing and the Run route
call through them, never duplicating the literal.

No change to `browser_userquery.py` itself — every function there already accepts these as plain
parameters. The override layer sits entirely in `app.py`, between the route and the existing
automation functions.

## What happens with a bad override

If an operator overrides `search_value` for TC-02 to a document number that doesn't belong to the
overridden (or default) `user_id`, the TC's own existing verification (`found UserID != user_id` →
`BrowserUserQueryError`) fails exactly as it would today for any mismatched real-world value — this
is correct behavior, not a bug this feature needs to guard against. No new validation is added
beyond what `_clean_params`-style length/type checks the existing Data Test Factory already does
for its own form (reused at the same light level here — non-empty, reasonable max length).

## Testing

Following this repo's convention (plain `unittest`, no browser needed for the storage/routing
layer):

- `service_test_data_override.py`: unit tests for `get_current_value()` (falls back correctly when
  absent), `set_override()`/`reset_to_default()` round-trip, `list_overrides()`.
- Route tests: saving an override via the new POST route and confirming
  `GET /features/user-query?tab=datatest` reflects it; confirming `GET
  /features/user-query?tab=regression` reflects the same current value in `test_data`; confirming
  `reset` removes it and both tabs revert to showing the original default.
- No new browser-automation test needed — `user_query_regression_run()`'s resolution of
  overridden-vs-default values is exercised by the existing route tests plus the 149 tests already
  covering `browser_userquery.py`'s functions, which don't change.
