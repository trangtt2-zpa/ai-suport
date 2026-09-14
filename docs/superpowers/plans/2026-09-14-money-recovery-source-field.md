# Money Recovery — "Nguồn tiền cần thu hồi" field Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add support for the new "Nguồn tiền cần thu hồi" field (Ví / MMF) that CS Tool's
single-ticket "Tạo yêu cầu thu hồi tiền" modal now shows, so `browser_recovery.py`'s
`create_request()` (used by TC-01/TC-02) fills it correctly and the CE Agent web app lets an
operator override it.

**Architecture:** `browser_recovery.py` gains a `money_source` parameter selected via whichever
control type live-verification finds (antd Select via the existing `_select_by_text()` helper,
or a custom radio/label pattern if that's what the real DOM shows — see Task 1). `app.py` threads
the value through the existing override-field / regression-run-route / test-data-display pattern
already used for `department`/`type_index`/`amount`. `docs/features/money_recovery.md` is updated
to describe the field and cross-reference the identical field already documented for the bulk
template.

**Tech Stack:** Python 3, FastAPI, Playwright (`async_api`), antd (frontend of CS Tool, out of
our control) — same stack as the rest of `apps/ce_workflow_agent`.

## Global Constraints

- Default value is **"Ví"** — must not change TC-01/TC-02's existing pass/fail behavior when no
  override is given (per spec `docs/superpowers/specs/2026-09-14-money-recovery-source-field-design.md`).
- The field must be overridable via the Update Data tab (`MONEY_RECOVERY_TC_OVERRIDE_FIELDS`),
  consistent with `department`/`type_index`/`amount`.
- No unit tests for browser automation modules in this repo (`browser_recovery.py` has none) —
  verification is a live run against the real QC CS Tool, per repo convention (`CLAUDE.md`).
- Never guess a Playwright selector — every field id / control type used in code must come from
  a live DOM read recorded in this plan's Task 1 output, not from assumption.
- `create_bulk()` and `MONEY_RECOVERY_TC_CONFIG` are out of scope — do not modify them.

---

### Task 1: Discover the real DOM of "Nguồn tiền cần thu hồi" in the single-ticket modal

**Files:**
- Create (temporary, not committed): `/private/tmp/claude-501/-Users-lap15188-Documents-ai-suport/13faef5c-e3b7-4542-a18e-58ea910c7d8a/scratchpad/discover_recovery_money_source.py`

**Interfaces:**
- Consumes: `browser_recovery._session` (module-level `Session` from `browser_shared_session.make_session("recovery")`), `browser_recovery._ensure_logged_in(page)` — both already defined in `apps/ce_workflow_agent/browser_recovery.py`.
- Produces: a recorded list of `{label, id, tag, class}` dicts for every `.ant-form-item` in the
  "Tạo yêu cầu thu hồi tiền" modal — Task 2 reads this list (written into this task's own
  completion notes) to pick the real field id and control type for "Nguồn tiền cần thu hồi".

This is a spike/discovery task — no test-first cycle, no commit (the script is throwaway). Do
not skip it: every existing field selector in `browser_recovery.py` was written this way (see
the file's own docstrings, e.g. `createdByDepartment` turning out to be a Select, not a text
input, after live DOM checking).

- [ ] **Step 1: Write the discovery script**

```python
# scratchpad/discover_recovery_money_source.py
import asyncio
import sys

sys.path.insert(0, "packages/ce_clients")
sys.path.insert(0, "apps/ce_workflow_agent")

import testlink_api  # noqa: F401  (import runs load_env(), populates os.environ from .env)
import browser_recovery as br


async def main():
    await br._session.ensure_ready()
    page = br._session.page
    await br._ensure_logged_in(page)

    await page.get_by_role("button", name="Tạo yêu cầu", exact=True).click()
    await page.wait_for_timeout(1000)

    items = await page.eval_on_selector_all(
        ".ant-modal-content .ant-form-item",
        """els => els.map(el => {
            const label = el.querySelector('.ant-form-item-label label');
            const control = el.querySelector('[id]');
            return {
                label: label ? label.textContent.trim() : null,
                id: control ? control.id : null,
                tag: control ? control.tagName : null,
                cls: control ? control.className : null,
            };
        })"""
    )
    for item in items:
        print(item)

    # If nothing above looks like "Nguồn tiền cần thu hồi" (e.g. it's a custom radio/label
    # component like browser_outapp.py's bank-binding-evidence choice, not a standard antd
    # Select), also dump any label/radio elements mentioning "Nguồn tiền" or "Ví"/"MMF":
    radios = await page.eval_on_selector_all(
        "label",
        """els => els.filter(el => el.textContent.includes('Ví') || el.textContent.includes('MMF'))
              .map(el => ({text: el.textContent.trim(), value: el.getAttribute('value'), outerHTML: el.outerHTML.slice(0, 300)}))"""
    )
    for r in radios:
        print("RADIO CANDIDATE:", r)

    await page.screenshot(path="scratchpad/_discover_recovery_modal.png", full_page=True)


asyncio.run(main())
```

Run from repo root: `mkdir -p scratchpad` first if the scratchpad directory named in the plan
doesn't exist yet, then save the file there.

- [ ] **Step 2: Run the discovery script**

Run: `.venv/bin/python scratchpad/discover_recovery_money_source.py`

This opens the real, visible Chromium window (same shared session used by the web app) and
navigates to the money-recovery "Tạo yêu cầu" modal on the real QC CS Tool. If SSO has expired,
follow the manual login prompt in the visible window (same as any other live-verify run in this
repo) — the script waits up to 5 minutes via `_ensure_logged_in()`.

Expected: a printed Python list of dicts, one per form field in the modal, plus zero or more
`RADIO CANDIDATE:` lines if "Nguồn tiền cần thu hồi" turns out not to be a standard antd Select.
A screenshot is saved to `scratchpad/_discover_recovery_modal.png` for visual cross-check.

- [ ] **Step 3: Record the finding**

From the output, identify:
1. The exact field id (or the radio `value=` attributes) for "Nguồn tiền cần thu hồi".
2. Whether it's an antd Select (`tag: "DIV"` with class containing `ant-select-selector`'s
   parent having `id="<field>"`, same shape as `requestType`/`createdByDepartment` already in
   the file) or a custom radio/label component (same shape as
   `browser_outapp.py::_select_bank_binding_evidence_choice()`).
3. The exact option text shown for each of the two choices (should be "Ví" and "MMF" per the
   task brief, but confirm — CS Tool sometimes truncates/prefixes option labels, as noted
   throughout `browser_recovery.py`'s docstrings for other fields).

Write these three facts at the top of Task 2 below before starting it (replace the
`<FIELD_ID_FROM_TASK_1>` / `<CONTROL_TYPE_FROM_TASK_1>` placeholders with the real values found).

- [ ] **Step 4: Delete the discovery script**

```bash
rm scratchpad/discover_recovery_money_source.py scratchpad/_discover_recovery_modal.png
```

No commit for this task — it produced no production code, only the recorded finding used by
Task 2.

---

### Task 2: Add `money_source` to `browser_recovery.py::create_request()`

**Files:**
- Modify: `apps/ce_workflow_agent/browser_recovery.py`

**Interfaces:**
- Consumes: field id / control type recorded in Task 1's Step 3.
- Produces: `create_request(user_id, amount=..., department=..., request_type_index=...,
  description=..., trans_id=None, money_source=DEFAULT_MONEY_SOURCE)` — the new keyword param
  and module constant `DEFAULT_MONEY_SOURCE` that Task 3 (`app.py`) imports and calls with.
  The returned dict also gains a `"money_source"` key (same convention as `"user_id"`/`"amount"`
  already in the returned dict).

Before writing code, fill in from Task 1:
- Real field id: `<FIELD_ID_FROM_TASK_1>`
- Real control type: `<CONTROL_TYPE_FROM_TASK_1>` (`"antd_select"` or `"radio_label"`)
- Real option text for the two choices: `<VI_OPTION_TEXT>`, `<MMF_OPTION_TEXT>`

There is no unit test for this module (browser automation, no DOM mock in this repo) — the test
cycle is: run `create_request()` live twice (default, then override) against the real QC CS
Tool and confirm both create a ticket successfully (HTTP-ok create response, same check the
function already does for its other fields).

- [ ] **Step 1: Add the constant and parameter**

Add near the other `DEFAULT_*` constants (after `DEFAULT_DESCRIPTION`):

```python
# "Nguồn tiền cần thu hồi" — field mới trên modal "Tạo yêu cầu thu hồi tiền" đơn lẻ (verify DOM
# thật <NGÀY_VERIFY>), cùng ý nghĩa/2 lựa chọn với field cùng tên đã có sẵn ở template bulk
# (xem create_bulk() docstring): "Ví" (gộp các loại thu hồi cũ, hành vi mặc định trước khi field
# này tồn tại) / "MMF" (thu hồi do giao dịch số dư sinh lời).
DEFAULT_MONEY_SOURCE = os.getenv("MONEY_RECOVERY_TEST_MONEY_SOURCE", "Ví")
```

Update the `create_request()` signature:

```python
async def create_request(user_id, amount=DEFAULT_AMOUNT, department=DEFAULT_DEPARTMENT,
                          request_type_index=DEFAULT_REQUEST_TYPE_INDEX, description=DEFAULT_DESCRIPTION,
                          trans_id=None, money_source=DEFAULT_MONEY_SOURCE):
```

- [ ] **Step 2: Select the field inside `_do_create()`**

If Task 1 found an antd Select (same shape as `createdByDepartment`), add this line right after
the existing `_select_by_text(page, _field_id("createdByDepartment"), department)` call:

```python
        await _select_by_text(page, _field_id("<FIELD_ID_FROM_TASK_1>"), money_source)
```

If Task 1 found a custom radio/label component instead (same shape as
`browser_outapp.py::_select_bank_binding_evidence_choice()`), add a small local helper above
`create_request()` and call it in the same place:

```python
async def _select_money_source(page, text):
    """"Nguồn tiền cần thu hồi" là custom radio (không phải antd Select) — verify DOM thật
    <NGÀY_VERIFY>, cùng shape với browser_outapp.py._select_bank_binding_evidence_choice()."""
    value = "<VI_OPTION_VALUE>" if text == "Ví" else "<MMF_OPTION_VALUE>"
    label = page.locator(f'label[value="{value}"]')
    await label.wait_for(state="visible", timeout=8000)
    await label.click(force=True)
    await page.wait_for_timeout(300)
```

and call `await _select_money_source(page, money_source)` in place of the `_select_by_text(...)`
line above. Only one of these two branches should end up in the committed code — delete
whichever doesn't match what Task 1 found.

- [ ] **Step 3: Include the value in the returned dict**

In the `return {...}` at the end of `_do_create()`, add `"money_source": money_source,` next to
the existing `"trans_id": trans_id,` line.

- [ ] **Step 4: Update the module/function docstrings**

In `create_request()`'s docstring, add one sentence documenting the new field next to the
existing field-by-field description (after the `reason` field description), stating the real
field id/control type found in Task 1 and the verification date.

- [ ] **Step 5: Live-verify — default value**

Run (from repo root, with the web app NOT required to be running — this calls the function
directly):

```bash
.venv/bin/python -c "
import asyncio, sys
sys.path.insert(0, 'packages/ce_clients')
sys.path.insert(0, 'apps/ce_workflow_agent')
import testlink_api  # noqa: F401
import browser_recovery as br

async def main():
    result = await br.create_request('<OUTAPP_TICKET_TEST_USER_ID from .env>')
    print(result)

asyncio.run(main())
"
```

Expected: prints a dict with `"money_source": "Ví"` and a non-empty `"response"` (the real
create API response, same shape already returned before this change) — no
`BrowserRecoveryError` raised.

- [ ] **Step 6: Live-verify — override value**

Run the same command but with `br.create_request('<user_id>', money_source="MMF")`.

Expected: same shape, `"money_source": "MMF"`, ticket still created successfully (no
`BrowserRecoveryError`). If CS Tool rejects "MMF" for the currently-selected `RecallType` (index
3, the default — worth checking, since some `RecallType`s may restrict which money source is
valid, similar to how TransID only enables for one specific `RecallType`), record that
constraint in the docstring rather than treating it as a bug.

- [ ] **Step 7: Commit**

```bash
git add apps/ce_workflow_agent/browser_recovery.py
git commit -m "$(cat <<'EOF'
feat: select "Nguồn tiền cần thu hồi" in money-recovery single-ticket create

CS Tool's "Tạo yêu cầu thu hồi tiền" modal added this field (Ví/MMF);
create_request() now selects it, defaulting to Ví to preserve existing
TC-01/TC-02 behavior.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 3: Wire `money_source` through `app.py`

**Files:**
- Modify: `apps/ce_workflow_agent/app.py:1875-1886` (`MONEY_RECOVERY_TC_OVERRIDE_FIELDS`)
- Modify: `apps/ce_workflow_agent/app.py:3585-3592` (`REGRESSION_CASES["money-recovery"][0]["test_data"]`)
- Modify: `apps/ce_workflow_agent/app.py:6866-6873` (route `POST /features/money-recovery/regression/{tc_id}/run`)

**Interfaces:**
- Consumes: `brsvc.DEFAULT_MONEY_SOURCE` and `create_request(..., money_source=...)` from Task 2.
- Produces: the Update Data tab shows an editable "Nguồn tiền cần thu hồi" row for TC-01; the
  regression-run route passes the operator's chosen value through.

No unit test file covers this route today (`test_freeze_money_recovery_test_data_override_route.py`
tests the *display*/override-resolution plumbing for freeze-balance and money-recovery — check
it first to see if it already asserts on `MONEY_RECOVERY_TC_OVERRIDE_FIELDS`'s keys, in which
case this task must keep that test passing, not add a new one).

- [ ] **Step 1: Check the existing override test for assumptions about the field list**

Run: `grep -n "MONEY_RECOVERY_TC_OVERRIDE_FIELDS\|money_source" apps/ce_workflow_agent/test_freeze_money_recovery_test_data_override_route.py`

If it enumerates the exact keys of `MONEY_RECOVERY_TC_OVERRIDE_FIELDS["TC-01"]` (e.g. asserts the
list equals `["user_id", "type_index", "department", "amount"]`), update that assertion in the
same commit as Step 2 below to include `"money_source"`. If it only checks a subset or checks
behavior generically (e.g. "every field has a default"), no test change is needed here — the
existing test will just also cover the new field automatically.

- [ ] **Step 2: Add the override field**

In `apps/ce_workflow_agent/app.py`, in `MONEY_RECOVERY_TC_OVERRIDE_FIELDS["TC-01"]` (~line
1876-1881), add:

```python
        {"key": "money_source", "label": "Nguồn tiền cần thu hồi", "default": lambda: brsvc.DEFAULT_MONEY_SOURCE},
```

as the last entry in the `"TC-01"` list (after the `"amount"` entry).

- [ ] **Step 3: Pass the value through the route**

In the route body (~line 6866-6873), add `money_source=values.get("money_source", brsvc.DEFAULT_MONEY_SOURCE),`
as the last keyword argument to the `brsvc.create_request(...)` call:

```python
        result = await brsvc.create_request(
            test_user_id,
            trans_id=values.get("trans_id", cfg["trans_id"]),
            description=cfg["description"],
            amount=values.get("amount", brsvc.DEFAULT_AMOUNT),
            department=values.get("department", brsvc.DEFAULT_DEPARTMENT),
            request_type_index=values.get("type_index", cfg.get("request_type_index", brsvc.DEFAULT_REQUEST_TYPE_INDEX)),
            money_source=values.get("money_source", brsvc.DEFAULT_MONEY_SOURCE),
        )
```

- [ ] **Step 4: Add the test_data display row**

In `REGRESSION_CASES["money-recovery"][0]["test_data"]` (~line 3585-3592), add a row after the
existing "Số tiền thu hồi" row:

```python
                {"label": "Nguồn tiền cần thu hồi", "value": "MONEY_RECOVERY_TEST_MONEY_SOURCE (mặc định \"Ví\")", "key": "money_source"},
```

- [ ] **Step 5: Run the existing test suite**

Run: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`

Expected: PASS, including `test_freeze_money_recovery_test_data_override_route.py` (with its
assertion updated in Step 1 if that was needed).

- [ ] **Step 6: Compile-check**

Run: `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients`

Expected: no output (success).

- [ ] **Step 7: Live-verify end-to-end through the real UI**

Start the web app:

```bash
cd /Users/lap15188/Documents/ai-suport
.venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent
```

In a browser, log in, open `/features/money-recovery`, open the Update Data tab for TC-01,
confirm "Nguồn tiền cần thu hồi" shows with default "Ví" and can be changed to "MMF", then go to
the Regression tab and click "▶ Run" for TC-01 once with the default and once after overriding
to "MMF". Confirm both runs show a `pass` create step in the UI, and check the server log for
tracebacks.

- [ ] **Step 8: Commit**

```bash
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/test_freeze_money_recovery_test_data_override_route.py
git commit -m "$(cat <<'EOF'
feat: expose money-recovery "Nguồn tiền cần thu hồi" as an overridable TC-01 field

Wires browser_recovery.create_request()'s new money_source param through
the Update Data tab and the regression-run route, consistent with the
existing department/type_index/amount overrides.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
EOF
)"
```

(Drop the test file from `git add` if Step 1 concluded no test change was needed.)

---

### Task 4: Update `docs/features/money_recovery.md`

**Files:**
- Modify: `apps/ce_workflow_agent/docs/features/money_recovery.md`

**Interfaces:**
- Consumes: the real field id/control type/option text recorded in Task 1, and the live-verify
  results from Task 2/Task 3.
- Produces: none (documentation only) — but must stay internally consistent with the "Nguồn tiền
  cần thu hồi" column already documented in mục B (bulk), per `CLAUDE.md`'s rule that every table
  block must be one continuous run of `|...|` lines with no blank line inside it.

- [ ] **Step 1: Add the field to mục A's numbered steps**

In the `### A. Tạo ticket thu hồi (đơn lẻ)` section, after the existing step 5 ("Chọn loại thu
hồi..."), insert a new numbered step:

```markdown
6. Chọn **Nguồn tiền cần thu hồi**: **Ví** (gộp các loại thu hồi cũ đang có — mặc định) hoặc
   **MMF** (thu hồi do giao dịch số dư sinh lời). Field này cùng ý nghĩa với cột "Nguồn tiền cần
   thu hồi" đã có ở template bulk (mục B) — không phải 2 khái niệm khác nhau, chỉ khác chỗ xuất
   hiện (modal đơn lẻ vs Excel).
```

Renumber the old step 6 ("Submit → kỳ vọng...") to step 7.

- [ ] **Step 2: Update the "Verify qua browser automation thật" note in mục A**

Append a new paragraph after the existing "Đính chính 2026-09-10 (TC-02)" paragraph, using the
real values found in Task 1/verified in Task 2:

```markdown
**Đính chính <NGÀY_HÔM_NAY> (field "Nguồn tiền cần thu hồi")**: CS Tool thêm field mới vào modal
"Tạo yêu cầu" đơn lẻ — verify DOM thật cho thấy đây là <CONTROL_TYPE_FROM_TASK_1: "1 antd Select
(field id `<FIELD_ID_FROM_TASK_1>`)" hoặc "1 custom radio/label component (không phải antd),
value thật `<VI_OPTION_VALUE>`/`<MMF_OPTION_VALUE>`">, 2 lựa chọn text hiển thị thật
"<VI_OPTION_TEXT>"/"<MMF_OPTION_TEXT>". `browser_recovery.py::create_request()` mặc định chọn
"Ví" (giữ đúng hành vi TC-01/TC-02 trước khi field này tồn tại), overridable qua Update Data tab
— cả 2 giá trị đã verify tạo ticket thành công qua TC-01.
```

- [ ] **Step 3: Cross-reference from mục B**

In `### B. Tạo ticket thu hồi hàng loạt (bulk)`, in the "Verify qua browser automation thật
(2026-09-04)" paragraph, after the sentence naming the real column `"Nguồn tiền cần thu hồi"`,
add: `"Từ <NGÀY_HÔM_NAY>, field cùng tên/ý nghĩa này cũng xuất hiện ở modal đơn lẻ (xem mục A)."`

- [ ] **Step 4: Update the regression checklist**

In `## Checklist regression — Thu hồi tiền (Recover Money)`, edit the existing bullet:

```markdown
- **Tạo yêu cầu thu hồi đơn lẻ** (TC-01, TC-02 — đã tự động hoá): field bắt buộc/autofill (UserID nhận tiền, Diễn giải theo TransID) không đổi hành vi, ticket vẫn sinh đúng ở status `INIT`.
```

to:

```markdown
- **Tạo yêu cầu thu hồi đơn lẻ** (TC-01, TC-02 — đã tự động hoá): field bắt buộc/autofill (UserID nhận tiền, Diễn giải theo TransID, Nguồn tiền cần thu hồi mặc định "Ví") không đổi hành vi, ticket vẫn sinh đúng ở status `INIT`.
```

- [ ] **Step 5: Verify no table block got a stray blank line**

Run: `git diff --check apps/ce_workflow_agent/docs/features/money_recovery.md`

Expected: no output. This file has no table block near the edited sections, but this is the
project-wide check run before any commit touching these docs (per `CLAUDE.md`'s testing
convention), and it's cheap to run here as a habit check.

- [ ] **Step 6: Commit**

```bash
git add apps/ce_workflow_agent/docs/features/money_recovery.md
git commit -m "$(cat <<'EOF'
docs: document money-recovery "Nguồn tiền cần thu hồi" field on single-ticket modal

Records the real DOM shape found while implementing money_source
support in browser_recovery.py, and cross-references the identical
field already documented for the bulk template.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
EOF
)"
```

---

## Final check (after all 4 tasks)

```bash
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
git diff --check
git log --oneline -4
```

Expected: tests pass, compileall silent, git diff --check silent, and the 4 commits from Tasks
2-4 (Task 1 has no commit) appear in the log.
