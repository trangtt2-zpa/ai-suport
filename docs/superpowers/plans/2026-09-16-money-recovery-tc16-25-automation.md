# Money Recovery TC-16..25 Automation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn TC-16 → TC-25 (money-recovery's "1 case per RecallType" checklist) from
client-side-simulated ("giả lập") into real automation that creates a real ticket on the QC CS
Tool per RecallType and verifies the response.

**Architecture:** Zero new browser automation code. `browser_recovery.py::create_request()`
already takes `request_type_index`; the fix is entirely data + route wiring in `app.py`: 10 new
`MONEY_RECOVERY_TC_CONFIG` entries (one `request_type_index` each), the existing TC-01 route
branch generalized to also cover TC-16..25 (identical step shape: login/autofill/create), and the
10 `REGRESSION_CASES` entries gaining `"automated": "single"` + `"key"`-tagged `test_steps` so the
UI actually renders real results instead of falling through to the random-simulation path.

**Tech Stack:** Python 3, FastAPI, Playwright (`async_api`) — same stack as the rest of
`apps/ce_workflow_agent`.

## Global Constraints

- Do not modify `browser_recovery.py` — `create_request()` already supports everything needed.
- Do not add Update Data tab overrides for TC-16..25 — each case is defined by exactly one fixed
  `request_type_index`; making it overridable would defeat the case's purpose.
- Never guess a dropdown index/RecallType mapping — every `request_type_index` used in committed
  code must come from a live DOM read (Task 1) or a live-verified ticket response (Task 3), not
  from the enum table in `docs/features/money_recovery.md` alone (that table's numbering is a
  business-logic `RecallType`, not necessarily the dropdown's visual order).
- No unit tests exist for `browser_recovery.py` (browser automation) — verification of the live
  behavior is a real run against the QC CS Tool, recorded in this plan's task reports. `app.py`
  route/config wiring, by contrast, IS covered by existing unit tests in
  `test_freeze_money_recovery_test_data_override_route.py` — new wiring needs a matching test.
- `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`,
  `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients`, and
  `git diff --check` must all be clean before any commit in this plan.
- Before any `git add`/commit, check `git status` for pre-existing unrelated uncommitted changes
  in the files you're about to touch — do not let a commit silently bundle in someone else's WIP
  (this exact mistake happened twice earlier this session and cost full fix-and-split cycles).

---

### Task 1: Discover the real dropdown order/text for all 10 "Loại yêu cầu" options

**Files:**
- Create (temporary, not committed): a script in your scratchpad directory, e.g.
  `discover_recall_type_options.py`

**Interfaces:**
- Consumes: `browser_recovery._session`, `browser_recovery._ensure_logged_in(page)`,
  `browser_recovery._select_by_text(page, field_id, text)`, `browser_recovery._field_id(field)` —
  all already defined in `apps/ce_workflow_agent/browser_recovery.py`.
- Produces: a recorded, ordered list of the 10 real option texts for the "Loại yêu cầu" dropdown
  (index 0-9) — Task 2 reads this list (written into this task's own completion notes) to fill in
  each TC-16..25 config entry's `request_type_index` and `test_data` text.

This is a spike/discovery task — no test-first cycle, no commit (the script is throwaway). Every
existing `request_type_index` value in `browser_recovery.py`/`app.py` was determined this way —
see `DEFAULT_REQUEST_TYPE_INDEX`'s comment (index 3 confirmed = "Xử lý giao dịch lỗi do nội bộ")
and the `create_request()` docstring's "HAI RÀNG BUỘC THẬT" section for precedent.

- [ ] **Step 1: Write the discovery script**

```python
# scratchpad/discover_recall_type_options.py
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

    # sourceType phải chọn trước requestType (ràng buộc đã biết, xem create_request() docstring)
    # — nếu không, requestType vẫn disabled và dropdown không mở được.
    await br._select_by_text(page, br._field_id("sourceType"), "Ví")

    await page.locator(f'[id="{br._field_id("requestType")}"]').click(force=True)
    await page.wait_for_timeout(400)

    options = page.locator(
        ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content"
    )
    await options.first.wait_for(state="visible", timeout=10000)
    count = await options.count()
    for i in range(count):
        text = (await options.nth(i).text_content() or "").strip()
        print(f"index {i}: {text!r}")


asyncio.run(main())
```

Save it under your scratchpad directory (create the directory first if it doesn't exist yet).

- [ ] **Step 2: Run the discovery script**

Run: `.venv/bin/python scratchpad/discover_recall_type_options.py`

This opens the real, visible Chromium window (the shared session used by the web app) and
navigates to the real QC CS Tool money-recovery "Tạo yêu cầu" modal. If SSO has expired, follow
the manual login prompt in the visible window (`_ensure_logged_in()` waits up to 5 minutes).

Expected: 10 lines printed, `index 0: '...'` through `index 9: '...'`, one real option text each.

- [ ] **Step 3: Record the finding and map it to RecallType**

Cross-reference the 10 printed texts against the RecallType enum table in
`docs/features/money_recovery.md`'s "Tổng quan" section (`RT_FROM_MERCHANT` (1) through
`RT_DIFFERENT` (10)) using the two ALREADY-CONFIRMED anchors as sanity checks:
- index 3 must read as "Xử lý giao dịch lỗi do nội bộ" (RecallType 4, `RT_FROM_INTERNAL`) — this
  was confirmed live on 2026-07-30/2026-09-15 (see `browser_recovery.py`'s
  `DEFAULT_REQUEST_TYPE_INDEX` comment).
- index 8 must be the option that live-verify already confirmed enables/relates to RecallType 9
  `RT_FROM_USER_MISTAKE` ("Người dùng chuyển nhầm").

If either anchor doesn't match what you printed, STOP and re-run Step 2 — something is wrong with
the script or the environment, not with your mapping logic. Once both anchors check out, write
down all 10 `(index, real text, RecallType number)` tuples — this is what Task 2 needs. Note
explicitly if the order turns out to NOT be strictly ordinal (RecallType N ≠ index N-1) — don't
assume it stays ordinal past the two confirmed anchors.

- [ ] **Step 4: Delete the discovery script**

```bash
rm scratchpad/discover_recall_type_options.py
```

No commit for this task — it produced no production code, only the recorded finding used by
Task 2.

---

### Task 2: Wire TC-16..25 into `MONEY_RECOVERY_TC_CONFIG`, the route, and `REGRESSION_CASES`

**Files:**
- Modify: `apps/ce_workflow_agent/app.py:1643-1654` (`MONEY_RECOVERY_TC_CONFIG`)
- Modify: `apps/ce_workflow_agent/app.py:6898` (route branch condition)
- Modify: `apps/ce_workflow_agent/app.py` — the 10 `REGRESSION_CASES["money-recovery"]` entries
  for TC-16 through TC-25 (currently at lines 3789-4141 as of this plan's writing; re-locate by
  searching `"id": "TC-16"` through `"id": "TC-25"` since line numbers may have shifted)
- Test: `apps/ce_workflow_agent/test_freeze_money_recovery_test_data_override_route.py`

**Interfaces:**
- Consumes: the 10 `(index, real text, RecallType number)` tuples recorded in Task 1.
- Produces: `MONEY_RECOVERY_TC_CONFIG["TC-16"]` through `["TC-25"]`, each
  `{"trans_id": None, "description": brsvc.DEFAULT_DESCRIPTION, "request_type_index": <int>}` —
  Task 3 reads these same keys when it live-runs each TC and records the real outcome.

Before writing code, fill in from Task 1 (replace every `<INDEX_N>` / `<TEXT_N>` below with the
real values found — do not leave any placeholder in committed code):

| TC | RecallType | index | real dropdown text |
|---|---|---|---|
| TC-16 | 1 (`RT_FROM_MERCHANT`) | `<INDEX_1>` | `<TEXT_1>` |
| TC-17 | 2 (`RT_FROM_USER`) | `<INDEX_2>` | `<TEXT_2>` |
| TC-18 | 3 (`RT_FROM_FINAL_SETTLEMENT`) | `<INDEX_3>` | `<TEXT_3>` |
| TC-19 | 4 (`RT_FROM_INTERNAL`) | 3 (already confirmed) | "Xử lý giao dịch lỗi do nội bộ" |
| TC-20 | 5 (`RT_FROM_CHEAT`) | `<INDEX_5>` | `<TEXT_5>` |
| TC-21 | 6 (`RT_FROM_LEGAL`) | `<INDEX_6>` | `<TEXT_6>` |
| TC-22 | 7 (`RT_FROM_BANK`) | `<INDEX_7>` | `<TEXT_7>` |
| TC-23 | 8 (`RT_FROM_CLEAR_USER_BALANCE`) | `<INDEX_8>` | `<TEXT_8>` |
| TC-24 | 9 (`RT_FROM_USER_MISTAKE`) | 8 (already confirmed) | `<TEXT_9>` |
| TC-25 | 10 (`RT_DIFFERENT`) | `<INDEX_10>` | `<TEXT_10>` |

- [ ] **Step 1: Add the 10 config entries**

In `apps/ce_workflow_agent/app.py`, in `MONEY_RECOVERY_TC_CONFIG` (search for
`MONEY_RECOVERY_TC_CONFIG = {`), add after the `"TC-02"` entry:

```python
    # TC-16..25 — 1 case per RecallType (1-10), index xác nhận live-verify <NGÀY> (xem Task 1 của
    # docs/superpowers/plans/2026-09-16-money-recovery-tc16-25-automation.md). Không overridable —
    # mỗi TC định nghĩa bởi đúng 1 request_type_index cố định, đó chính là điều đang được test.
    "TC-16": {"trans_id": None, "description": brsvc.DEFAULT_DESCRIPTION, "request_type_index": <INDEX_1>},
    "TC-17": {"trans_id": None, "description": brsvc.DEFAULT_DESCRIPTION, "request_type_index": <INDEX_2>},
    "TC-18": {"trans_id": None, "description": brsvc.DEFAULT_DESCRIPTION, "request_type_index": <INDEX_3>},
    "TC-19": {"trans_id": None, "description": brsvc.DEFAULT_DESCRIPTION, "request_type_index": 3},
    "TC-20": {"trans_id": None, "description": brsvc.DEFAULT_DESCRIPTION, "request_type_index": <INDEX_5>},
    "TC-21": {"trans_id": None, "description": brsvc.DEFAULT_DESCRIPTION, "request_type_index": <INDEX_6>},
    "TC-22": {"trans_id": None, "description": brsvc.DEFAULT_DESCRIPTION, "request_type_index": <INDEX_7>},
    "TC-23": {"trans_id": None, "description": brsvc.DEFAULT_DESCRIPTION, "request_type_index": <INDEX_8>},
    "TC-24": {"trans_id": None, "description": brsvc.DEFAULT_DESCRIPTION, "request_type_index": 8},
    "TC-25": {"trans_id": None, "description": brsvc.DEFAULT_DESCRIPTION, "request_type_index": <INDEX_10>},
```

- [ ] **Step 2: Generalize the route branch**

In the `money_recovery_regression_run()` route (search for
`if tc_id == "TC-01":\n        result["steps"] = {`), change the condition from:

```python
    if tc_id == "TC-01":
```

to:

```python
    if tc_id in {"TC-01", "TC-16", "TC-17", "TC-18", "TC-19", "TC-20",
                 "TC-21", "TC-22", "TC-23", "TC-24", "TC-25"}:
```

Leave the body of that `if` block (the `result["steps"] = {"login": ..., "autofill": ...,
"create": create_step}` dict) completely unchanged — it doesn't reference `tc_id` internally, so
it already works correctly for any of these 11 cases.

- [ ] **Step 3: Update the 10 REGRESSION_CASES entries**

For each of TC-16 through TC-25 (find each by searching `"id": "TC-16"` etc.), make these three
edits:

1. Add `"automated": "single",` as the last key in the dict (after `"test_steps": [...]`, matching
   where TC-01/TC-19 already place it).
2. Add `"key": "login"` / `"key": "autofill"` / `"key": "create"` to the 3 existing `test_steps`
   entries respectively (they currently have no `"key"` field at all) — e.g. for TC-16:

```python
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool → Phong toả & Thu hồi → Thu hồi → bấm 'Tạo yêu cầu'",
                    "expected": "Modal 'Tạo yêu cầu thu hồi tiền' hiện ra",
                    "status": "pending",
                    "key": "login",
                },
                {
                    "step": "Chọn Loại yêu cầu = '1 - Giao dịch lỗi do Merchant', chọn Bộ phận tạo "
                            "yêu cầu, nhập UserID cần thu hồi + Số tiền thu hồi",
                    "expected": "Các field nhận giá trị hợp lệ, User ID nhận tiền tự điền sẵn (disabled)",
                    "status": "pending",
                    "key": "autofill",
                },
                {
                    "step": "Upload Chứng từ đính kèm + nhập Mô tả chi tiết giao dịch → bấm 'Tạo mới'",
                    "expected": "Ticket tạo thành công, status 'Khởi tạo yêu cầu' (INIT), "
                                "current_approve_by = CREATOR, RecallType lưu đúng = 1",
                    "status": "pending",
                    "key": "create",
                },
            ],
```

Apply the same `"key": "login"` / `"key": "autofill"` / `"key": "create"` additions to TC-17
through TC-25's 3 steps each — keep every other field (`step`, `expected`, `status: "pending"`)
exactly as currently written for now (Task 3 updates `status`/`actual` with real results).

3. Update the "Loại yêu cầu" `test_data` row's `value` text to state the CONFIRMED index/text
   instead of "chưa xác nhận" — e.g. for TC-16:

```python
                {"label": "Loại yêu cầu", "value": "1 - Giao dịch lỗi do Merchant (index dropdown <INDEX_1> — UI thật: \"<TEXT_1>\", xác nhận live-verify <NGÀY>)"},
```

Do this for all 10 (TC-19 and TC-24 already have partially-confirmed text — update them too so
all 10 consistently cite a confirmed index and, where applicable, note the live-verify date).

- [ ] **Step 4: Add a wiring test**

In `apps/ce_workflow_agent/test_freeze_money_recovery_test_data_override_route.py`, in the
`MoneyRecoveryRegressionRunUsesOverrideTest` class (search for it — it already contains
`test_tc01_run_falls_back_to_defaults_when_no_override` and similar), add:

```python
    async def test_tc16_run_uses_its_own_fixed_request_type_index_and_populates_steps(self):
        # TC-16..25 reuse the exact same route branch as TC-01 (login/autofill/create steps) but
        # each has its own fixed request_type_index in MONEY_RECOVERY_TC_CONFIG, not overridable.
        async def fake_create_request(user_id, amount=None, department=None, request_type_index=None,
                                       description=None, trans_id=None, money_source=None):
            self.assertEqual(request_type_index, webapp.MONEY_RECOVERY_TC_CONFIG["TC-16"]["request_type_index"])
            return {"response": {"id": "20001", "current_status": "INIT", "current_step": "1",
                                  "current_approve_by": "CREATOR"}}

        with patch.object(webapp.brsvc, "create_request", side_effect=fake_create_request), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            result = await webapp.money_recovery_regression_run("TC-16", user="qe")

        self.assertIn("login", result["steps"])
        self.assertIn("autofill", result["steps"])
        self.assertEqual(result["steps"]["create"]["status"], "pass")
```

- [ ] **Step 5: Run test to verify it passes**

Run: `.venv/bin/python -m unittest test_freeze_money_recovery_test_data_override_route -v` from
`apps/ce_workflow_agent/` (or `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
for the whole suite).

Expected: PASS, including the new test.

- [ ] **Step 6: Compile-check and diff-check**

Run: `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients` (expect no
output) and `git diff --check` (expect no output).

- [ ] **Step 7: Commit**

First check `git status` for `apps/ce_workflow_agent/app.py` and
`apps/ce_workflow_agent/test_freeze_money_recovery_test_data_override_route.py` — both should be
clean before you started (no pre-existing unrelated changes). If either already had unrelated
uncommitted content, stop and follow the Global Constraints note on commit hygiene rather than
bundling it in.

```bash
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/test_freeze_money_recovery_test_data_override_route.py
git commit -m "$(cat <<'EOF'
feat: wire money-recovery TC-16..25 to real automation, one per RecallType

Each case now has a confirmed request_type_index (live-verified dropdown
order, see docs/superpowers/plans/2026-09-16-money-recovery-tc16-25-automation.md
Task 1) in MONEY_RECOVERY_TC_CONFIG, reuses the TC-01 route branch
(generalized to cover TC-16..25 too, identical login/autofill/create
step shape), and gets "automated": "single" + key-tagged test_steps so
the UI shows real results instead of falling back to client-side
simulation. Not yet live-run for real — test_steps stay "pending"
until Task 3.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 3: Live-run all 10 cases for real and record the verified outcome

**Files:**
- Modify: `apps/ce_workflow_agent/app.py` — the same 10 `REGRESSION_CASES` entries (this time
  their `test_steps`' `status`/`actual` fields, plus a "Verify thật" comment block above each,
  matching the pattern already used for TC-01/TC-19/TC-24)
- Modify: `apps/ce_workflow_agent/docs/features/money_recovery.md`

**Interfaces:**
- Consumes: `MONEY_RECOVERY_TC_CONFIG["TC-16"..."TC-25"]` and the generalized route branch from
  Task 2 — call each through the real running web app, not directly, so you're testing the same
  path an operator would use.

There is no unit test for this task — the "test" is the real run against the QC CS Tool. Do not
mark any step `"pass"` in committed code unless you have a real ticket id and a real response
`RecallType` value confirming it.

- [ ] **Step 1: Start the web app and log in**

```bash
cd /Users/lap15188/Documents/ai-suport
.venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent
```

Open `http://localhost:8800`, log in, navigate to `/features/money-recovery`, open the
Regression tab.

- [ ] **Step 2: Run TC-16 through TC-25 one at a time**

For each TC-16..TC-25, in order: expand its card, click "▶ Run" (mode "Web"), wait for it to
finish, and read the result. For each, record:
- The real ticket id and full `response` dict (visible in the "create" row's Actual Result
  column, or check the server log / browser network tab if you need the raw JSON).
- Whether `response`'s RecallType field (check the raw response body — the exact field name may
  differ from `"RecallType"`; inspect what TC-01's response actually returned for reference) has
  the value you expect for that TC (1 for TC-16, 2 for TC-17, ..., 10 for TC-25).

If any run fails (timeout, wrong RecallType, validation error), do NOT paper over it — record the
real failure exactly as observed. This matches the precedent already set by TC-19/TC-24's own
comments ("Đính chính") when something didn't match the first assumption.

- [ ] **Step 3: Update each TC's `test_steps` with the real outcome**

For each of TC-16..25, update the `"create"` step's `"status"` (from `"pending"` to `"pass"` or
`"fail"`, based on what you actually observed) and `"actual"` text (real ticket id, real
`current_status`/`current_step`/`current_approve_by`, and — critically — whether the returned
RecallType matched the expected value). Also flip `"login"`/`"autofill"` to `"pass"` if the run
got that far without error (these two are almost always `"pass"` unless the run failed before
reaching ticket creation).

Add a short comment block directly above each TC's `test_steps` (matching the style already used
for TC-01: `# Verify thật <ngày> (ticket id <real id>) — ...`) stating the real result in one or
two sentences — don't just flip statuses silently, leave a trail like the rest of this file does.

- [ ] **Step 4: Update `docs/features/money_recovery.md`**

In `## Checklist regression — Thu hồi tiền (Recover Money)`, find the bullet:

```markdown
- **Tạo yêu cầu thu hồi đơn lẻ theo từng Loại yêu cầu** (TC-16 → TC-25 — checklist thủ công, chưa tự động hoá): mỗi TC ứng với 1 giá trị `RecallType` (1-10, xem bảng enum ở mục Tổng quan) — verify ticket sinh đúng `RecallType` tương ứng, không lẫn giữa các loại có ý nghĩa gần giống nhau (đặc biệt TC-17 `RT_FROM_USER`=2 và TC-24 `RT_FROM_USER_MISTAKE`=9, dễ chọn nhầm trên dropdown thật).
```

Replace it with (fill in the real verify date and note any TCs that failed, if any did):

```markdown
- **Tạo yêu cầu thu hồi đơn lẻ theo từng Loại yêu cầu** (TC-16 → TC-25 — đã tự động hoá <NGÀY_VERIFY>): mỗi TC tạo 1 ticket thật ứng với 1 giá trị `RecallType` (1-10, xem bảng enum ở mục Tổng quan), verify ticket sinh đúng `RecallType` tương ứng qua `browser_recovery.py::create_request()` (không code automation mới — chỉ khác `request_type_index` mỗi TC). Index dropdown thật đã xác nhận sống cho cả 10 loại — xem `MONEY_RECOVERY_TC_CONFIG` trong `app.py`. <GHI CHÚ NẾU CÓ TC NÀO FAIL THẬT — không xoá, ghi rõ như các "Đính chính" khác trong file này>.
```

- [ ] **Step 5: Run the full verification**

```bash
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
git diff --check
```

All three must be clean (the Task 2 wiring test from Step 4 of Task 2 should still pass — you're
only changing string/status literals, not the `request_type_index` values it asserts against).

- [ ] **Step 6: Commit**

```bash
git status --porcelain -- apps/ce_workflow_agent/app.py apps/ce_workflow_agent/docs/features/money_recovery.md
```

Confirm both were clean before you started this task (no unrelated pre-existing changes bundled
in) — then:

```bash
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/docs/features/money_recovery.md
git commit -m "$(cat <<'EOF'
feat: live-verify money-recovery TC-16..25, record real results

Ran all 10 cases against the real QC CS Tool through the web app's own
"▶ Run" button. test_steps now carry real ticket ids and confirmed
RecallType values instead of "pending" placeholders.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
EOF
)"
```

---

## Final check (after all 3 tasks)

```bash
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
git diff --check
git log --oneline -3
```

Expected: tests pass, compileall silent, git diff --check silent, and the 2 commits from Tasks 2-3
(Task 1 has no commit) appear in the log.
