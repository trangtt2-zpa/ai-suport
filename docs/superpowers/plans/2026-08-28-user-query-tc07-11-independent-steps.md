# User-query TC-07..11 Independent Steps Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** After a real "▶ Run" on TC-07, TC-08, TC-09, TC-10, or TC-11 (feature `user-query`), each testcase's 2 `test_steps` rows show their own distinct, real Actual Result — not the same duplicated text.

**Architecture:** Each affected route branch in `user_query_regression_run()` (`app.py`) starts returning an extra `"steps"` dict (`{key: {"status", "actual"}}`) built from data the route already has, mirroring the existing `_user_query_lookup_steps()` pattern used by TC-01/02/04/05/06. `REGRESSION_CASES["user-query"]`'s `test_steps` entries for these 5 TCs get distinct `"key"` values matching the new dict keys. A small JS fix in `feature_detail.html` (`setAllRows()`) prevents 3 existing hardcoded `setRowsByKey(id, 'run', ...)` call sites from silently breaking once these TCs no longer share a single `"run"` key.

**Tech Stack:** Python (FastAPI route in `app.py`), Playwright automation (`browser_userquery.py`), vanilla JS (`templates/feature_detail.html`). No new dependencies.

## Global Constraints

- Do not touch `outapp-ticket`, `freeze-balance`, `money-recovery`, `tpe-transaction` — this plan is scoped to `user-query` TC-07..11 only (per approved spec).
- Do not change any existing field already in a route's returned dict — only ADD `"steps"`. Other code may read `locked_status`/`unlocked_status`/`marked_entry`/etc. directly; removing them would be a regression.
- Do not change `browser_userquery.py`'s automation logic (clicks, selectors, waits) for TC-07/08/09/11 — only TC-10's `open_device_activity_log()` gets a return-value change (no behavior change to the Playwright actions themselves).
- No unit tests exist for `browser_userquery.py` in this repo (stdlib/browser automation, verified live only — see `CLAUDE.md`'s Testing convention). Every task's real verification is a live call through the actual HTTP route, not a mocked test.
- Run `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients`, `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`, and `git diff --check` after every task — all three must pass before committing.
- Live verification requires the real QC CS Tool: restart uvicorn (`kill $(lsof -ti:8800); .venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent &`), log in via curl (`POST /login` with `WEB_USER`/`WEB_PASSWORD` from `.env`), then `POST /features/user-query/regression/{tc_id}/run` and inspect the JSON response directly (the route returns raw JSON — no need to drive a browser to see the response body, only the automation itself drives a real Chromium window).
- Test user for all 5 TCs: `250505000000976` (the account already used throns this session; TC-07/08/09 mutate then restore its state — this is expected, pre-existing behavior, not something this plan changes).

---

### Task 1: Fix JS fallback so it survives independent step keys

**Files:**
- Modify: `apps/ce_workflow_agent/templates/feature_detail.html:504-513` (add `setAllRows()` right after `setRowsByKey()`), and 3 call sites inside `runSingleAutomatedCase()` (currently around lines 860, 853, 897 — search for the exact strings below, they are unique in the file).

**Interfaces:**
- Produces: `setAllRows(id, status, actualText)` — a new JS function siblings of `setRowsByKey()`. Later tasks (2-6) don't call it directly; it's infrastructure that makes the "pending"/"error" states keep working once a TC's steps stop sharing one key.

- [ ] **Step 1: Add `setAllRows()` right after `setRowsByKey()`**

Find this exact block in `templates/feature_detail.html`:

```javascript
  function setRowsByKey(id, key, status, actualText) {
    const table = document.getElementById('tc-steps-' + id);
    if (!table) return;
    table.querySelectorAll('tr[data-key="' + key + '"]').forEach(row => {
      row.querySelector('.tc-step-actual').textContent = actualText;
      row.querySelector('.tc-step-status').value = status;
    });
    recomputeStatus(id);
    saveStepResults(id);
  }
```

Replace it with (adds the new function immediately after, unchanged `setRowsByKey`):

```javascript
  function setRowsByKey(id, key, status, actualText) {
    const table = document.getElementById('tc-steps-' + id);
    if (!table) return;
    table.querySelectorAll('tr[data-key="' + key + '"]').forEach(row => {
      row.querySelector('.tc-step-actual').textContent = actualText;
      row.querySelector('.tc-step-status').value = status;
    });
    recomputeStatus(id);
    saveStepResults(id);
  }

  // Dùng khi CHƯA có breakdown theo từng step (đang chờ response, hoặc cả request lỗi) — set
  // MỌI dòng trong bảng step của TC đó, không lọc theo data-key. An toàn với mọi TC hiện có: nếu
  // các step của 1 TC vẫn dùng chung 1 key (chưa tách), kết quả giống hệt setRowsByKey(id, key,
  // ...) vì lúc đó "mọi dòng" và "mọi dòng khớp key đó" là cùng 1 tập hợp.
  function setAllRows(id, status, actualText) {
    const table = document.getElementById('tc-steps-' + id);
    if (!table) return;
    table.querySelectorAll('tr[data-key]').forEach(row => {
      row.querySelector('.tc-step-actual').textContent = actualText;
      row.querySelector('.tc-step-status').value = status;
    });
    recomputeStatus(id);
    saveStepResults(id);
  }
```

- [ ] **Step 2: Replace the 3 hardcoded `setRowsByKey(id, 'run', ...)` calls in `runSingleAutomatedCase()`**

Find this exact block (the `mode === 'api'` placeholder branch):

```javascript
    if (mode === 'api') {
      // Chế độ "API" hiện chỉ là placeholder UI — feature này chưa có API client thật
      // (mới có browser automation), sẽ triển khai sau. Không gọi backend để tránh giả kết quả.
      markLastRun(id);
      setRowsByKey(id, 'run', 'pending', 'Chế độ "API" chưa được triển khai cho case này — chọn "Web" để chạy automation thật.');
      return;
    }
```

Replace with:

```javascript
    if (mode === 'api') {
      // Chế độ "API" hiện chỉ là placeholder UI — feature này chưa có API client thật
      // (mới có browser automation), sẽ triển khai sau. Không gọi backend để tránh giả kết quả.
      markLastRun(id);
      setAllRows(id, 'pending', 'Chế độ "API" chưa được triển khai cho case này — chọn "Web" để chạy automation thật.');
      return;
    }
```

Find this exact line (the pending-before-fetch call):

```javascript
    setRowsByKey(id, 'run', 'pending', 'Đang chạy thật qua browser...');
```

Replace with:

```javascript
    setAllRows(id, 'pending', 'Đang chạy thật qua browser...');
```

Find this exact block (the catch branch — note the success/`else` branch right above it, `setRowsByKey(id, 'run', 'pass', ...)`, is LEFT UNCHANGED; only the `catch` line changes):

```javascript
    } catch (e) {
      setRowsByKey(id, 'run', 'fail', 'Lỗi: ' + e.message);
    } finally {
```

Replace with:

```javascript
    } catch (e) {
      setAllRows(id, 'fail', 'Lỗi: ' + e.message);
    } finally {
```

- [ ] **Step 3: Verify no syntax errors and no unintended edits**

Run: `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients && git diff --check`
Expected: no output (both commands succeed silently).

Run: `grep -n "setRowsByKey(id, 'run'," apps/ce_workflow_agent/templates/feature_detail.html`
Expected: NO matches (all 3 hardcoded `'run'` call sites were replaced). If this still matches something, you missed a call site — find it and replace it the same way.

Run: `grep -n "function setAllRows" apps/ce_workflow_agent/templates/feature_detail.html`
Expected: exactly 1 match.

- [ ] **Step 4: Live-verify no regression on an unmodified TC**

This task alone doesn't change any TC's `"key"` values yet, so the fix must be invisible for TCs that still share a key across their steps — that's the whole point of `setAllRows` being a safe superset of `setRowsByKey(id, 'run', ...)`. Restart uvicorn and run TC-01 (a `user-query` TC using the existing `_user_query_lookup_steps()` pattern, unaffected by this plan) end-to-end through a browser or via `curl`, confirming the response still looks like before (this is a smoke check, not a new behavior — if TC-01 already worked, it still should).

```bash
lsof -ti:8800 | xargs -r kill; sleep 1
cd /Users/lap15188/Documents/ai-suport
nohup .venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent > /tmp/uvicorn_tc0711.log 2>&1 &
disown
sleep 3
WEB_USER=$(grep '^WEB_USER=' .env | cut -d= -f2-)
WEB_PASSWORD=$(grep '^WEB_PASSWORD=' .env | cut -d= -f2-)
curl -s -c /tmp/cookies_tc0711.txt -X POST http://127.0.0.1:8800/login -d "username=$WEB_USER" -d "password=$WEB_PASSWORD" -o /dev/null -w "login: %{http_code}\n"
curl -s -b /tmp/cookies_tc0711.txt -X POST http://127.0.0.1:8800/features/user-query/regression/TC-01/run -o /tmp/tc01_check.json -w "run: %{http_code}\n" --max-time 120
cat /tmp/tc01_check.json
```

Expected: `run: 200`, JSON response with `"passed": true` and no errors — confirms the JS/template change didn't break the existing pattern (this response is server-side JSON; the JS change is verified separately by the fact that pages still load without console errors when you open `/features/user-query?tab=regression` in a browser — the `compileall`/template-render check in Step 3 already caught template syntax errors).

- [ ] **Step 5: Commit**

```bash
git add apps/ce_workflow_agent/templates/feature_detail.html
git commit -m "$(cat <<'EOF'
Add setAllRows() JS helper; fix hardcoded 'run' key fallback

3 call sites in runSingleAutomatedCase() hardcoded setRowsByKey(id,
'run', ...) for states that don't have per-step data yet (pending
before fetch, api-mode placeholder, whole-request failure). Once a
TC's steps stop sharing a single "run" key (upcoming tasks split
TC-07..11), those 3 calls would silently match zero rows. setAllRows()
broadcasts to every row in the TC's table instead — a safe superset
that behaves identically to the old code for any TC whose steps
still share one key.
EOF
)"
```

---

### Task 2: TC-07 — independent lock/unlock steps

**Files:**
- Modify: `apps/ce_workflow_agent/app.py` — the `if tc_id == "TC-07":` branch inside `user_query_regression_run()`, and `REGRESSION_CASES["user-query"]`'s TC-07 `test_steps`.

**Interfaces:**
- Consumes: nothing new — uses `locked_status`/`unlocked_status`, already computed in this branch.
- Produces: response now includes `"steps": {"lock": {...}, "unlock": {...}}`.

- [ ] **Step 1: Add `"steps"` to the TC-07 route branch**

Find this exact block in `app.py`:

```python
        passed = "khóa" in locked_status.lower() and unlocked_status.strip() == "Đang hoạt động"
        return {"passed": passed, "locked_status": locked_status, "unlocked_status": unlocked_status}
```

Replace with:

```python
        passed = "khóa" in locked_status.lower() and unlocked_status.strip() == "Đang hoạt động"
        return {
            "passed": passed, "locked_status": locked_status, "unlocked_status": unlocked_status,
            "steps": {
                "lock": {
                    "status": "pass" if "khóa" in locked_status.lower() else "fail",
                    "actual": f"Trạng thái sau khi tạo yêu cầu khóa: {locked_status}",
                },
                "unlock": {
                    "status": "pass" if unlocked_status.strip() == "Đang hoạt động" else "fail",
                    "actual": f"Trạng thái sau khi tạo yêu cầu mở khóa: {unlocked_status}",
                },
            },
        }
```

- [ ] **Step 2: Update TC-07's `test_steps` keys in `REGRESSION_CASES`**

Find this exact block (TC-07's `test_steps` list):

```python
            "test_steps": [
                {
                    "step": "Tạo yêu cầu 'Khóa tài khoản' (chọn lý do cụ thể, điền Mô tả) → kiểm "
                            "tra lại field 'Trạng thái' của user",
                    "expected": "Trạng thái chuyển từ 'Đang hoạt động' sang trạng thái bị khóa",
                    "actual": "Trạng thái đổi đúng thành \"Tài khoản bị khóa (Khóa theo yêu cầu "
                              "chủ ví Zalopay (Lí do khác gian lận); Test tự động - CE Agent "
                              "regression TC-07 (kiểm tra khóa/mở khóa))\" — khớp cả lý do và mô "
                              "tả đã điền",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Tạo yêu cầu 'Mở khóa tài khoản' → kiểm tra lại field 'Trạng thái' của "
                            "user lần nữa",
                    "expected": "Trạng thái trở về 'Đang hoạt động' như trước khi test",
                    "actual": "Trạng thái đổi đúng về 'Đang hoạt động'",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-08",
```

Replace with (only the 2 `"key": "run"` lines change, to `"key": "lock"` and `"key": "unlock"`):

```python
            "test_steps": [
                {
                    "step": "Tạo yêu cầu 'Khóa tài khoản' (chọn lý do cụ thể, điền Mô tả) → kiểm "
                            "tra lại field 'Trạng thái' của user",
                    "expected": "Trạng thái chuyển từ 'Đang hoạt động' sang trạng thái bị khóa",
                    "actual": "Trạng thái đổi đúng thành \"Tài khoản bị khóa (Khóa theo yêu cầu "
                              "chủ ví Zalopay (Lí do khác gian lận); Test tự động - CE Agent "
                              "regression TC-07 (kiểm tra khóa/mở khóa))\" — khớp cả lý do và mô "
                              "tả đã điền",
                    "status": "pass",
                    "key": "lock",
                },
                {
                    "step": "Tạo yêu cầu 'Mở khóa tài khoản' → kiểm tra lại field 'Trạng thái' của "
                            "user lần nữa",
                    "expected": "Trạng thái trở về 'Đang hoạt động' như trước khi test",
                    "actual": "Trạng thái đổi đúng về 'Đang hoạt động'",
                    "status": "pass",
                    "key": "unlock",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-08",
```

- [ ] **Step 3: Run the automated checks**

Run: `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients && .venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py' && git diff --check`
Expected: compileall silent, `Ran 196 tests ... OK` (or however many currently pass — no failures/errors), `git diff --check` silent.

- [ ] **Step 4: Live-verify TC-07 through the real route**

```bash
lsof -ti:8800 | xargs -r kill; sleep 1
cd /Users/lap15188/Documents/ai-suport
nohup .venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent > /tmp/uvicorn_tc0711.log 2>&1 &
disown
sleep 3
WEB_USER=$(grep '^WEB_USER=' .env | cut -d= -f2-)
WEB_PASSWORD=$(grep '^WEB_PASSWORD=' .env | cut -d= -f2-)
curl -s -c /tmp/cookies_tc0711.txt -X POST http://127.0.0.1:8800/login -d "username=$WEB_USER" -d "password=$WEB_PASSWORD" -o /dev/null -w "login: %{http_code}\n"
curl -s -b /tmp/cookies_tc0711.txt -X POST http://127.0.0.1:8800/features/user-query/regression/TC-07/run -o /tmp/tc07.json -w "run: %{http_code}\n" --max-time 120
cat /tmp/tc07.json
```

Expected: `run: 200`, JSON body contains a `"steps"` object with 2 keys `"lock"` and `"unlock"`, each with a `"status"` and an `"actual"` string that are DIFFERENT from each other (one describes the locked state, the other the unlocked state) — this is the actual proof the fix works, not just that the call succeeded.

- [ ] **Step 5: Commit**

```bash
git add apps/ce_workflow_agent/app.py
git commit -m "$(cat <<'EOF'
TC-07: independent lock/unlock step results

Route now returns a "steps" dict (lock/unlock) built from the
locked_status/unlocked_status it already computes, so the 2
test_steps rows show distinct Actual Result text after a real Run
instead of both being overwritten with the same JSON blob.

Live-verified: POST /features/user-query/regression/TC-07/run
returns steps.lock and steps.unlock with different actual text.
EOF
)"
```

---

### Task 3: TC-08 — independent mark/unmark steps

**Files:**
- Modify: `apps/ce_workflow_agent/app.py` — the `if tc_id == "TC-08":` branch, and `REGRESSION_CASES["user-query"]`'s TC-08 `test_steps`.

**Interfaces:**
- Consumes: `marked`/`unmarked` dicts already computed in this branch (each has `"mark_fraud"` bool and `"latest_entry"` string, per `set_fraud_status()` in `browser_userquery.py`).
- Produces: response now includes `"steps": {"mark": {...}, "unmark": {...}}`.

- [ ] **Step 1: Add `"steps"` to the TC-08 route branch**

Find this exact block in `app.py`:

```python
        passed = marked["mark_fraud"] is True and unmarked["mark_fraud"] is False
        return {
            "passed": passed,
            "marked_entry": marked["latest_entry"],
            "unmarked_entry": unmarked["latest_entry"],
        }
```

Replace with:

```python
        passed = marked["mark_fraud"] is True and unmarked["mark_fraud"] is False
        return {
            "passed": passed,
            "marked_entry": marked["latest_entry"],
            "unmarked_entry": unmarked["latest_entry"],
            "steps": {
                "mark": {
                    "status": "pass" if marked["mark_fraud"] is True else "fail",
                    "actual": f"Dòng lịch sử mới nhất sau khi đánh dấu: {marked['latest_entry']}",
                },
                "unmark": {
                    "status": "pass" if unmarked["mark_fraud"] is False else "fail",
                    "actual": f"Dòng lịch sử mới nhất sau khi bỏ đánh dấu: {unmarked['latest_entry']}",
                },
            },
        }
```

- [ ] **Step 2: Update TC-08's `test_steps` keys in `REGRESSION_CASES`**

Find this exact block:

```python
            "test_steps": [
                {
                    "step": "Bấm nút icon ở góc phải header card 'Thông tin khách hàng' → tick "
                            "checkbox 'Nghi ngờ gian lận', điền Mô tả 'test', bấm 'Lưu'",
                    "expected": "Dòng lịch sử mới nhất trong modal 'Ghi chú khách hàng' hiển thị "
                                "đúng nội dung 'test', checkbox vẫn ở trạng thái đã tick",
                    "actual": "Dòng lịch sử mới nhất: '19:51:13 11/08/2026  trangtt2  test' — "
                              "khớp đúng, checkbox is_checked() == True sau khi lưu",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Mở lại modal, bỏ tick checkbox 'Nghi ngờ gian lận', điền Mô tả "
                            "'test', bấm 'Lưu'",
                    "expected": "Dòng lịch sử mới nhất cập nhật thêm 1 dòng mới, checkbox trở về "
                                "trạng thái chưa tick",
                    "actual": "Dòng lịch sử mới nhất: '19:51:18 11/08/2026  trangtt2  test' — "
                              "khớp đúng, checkbox is_checked() == False sau khi lưu",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-09",
```

Replace with (only the 2 `"key"` lines change):

```python
            "test_steps": [
                {
                    "step": "Bấm nút icon ở góc phải header card 'Thông tin khách hàng' → tick "
                            "checkbox 'Nghi ngờ gian lận', điền Mô tả 'test', bấm 'Lưu'",
                    "expected": "Dòng lịch sử mới nhất trong modal 'Ghi chú khách hàng' hiển thị "
                                "đúng nội dung 'test', checkbox vẫn ở trạng thái đã tick",
                    "actual": "Dòng lịch sử mới nhất: '19:51:13 11/08/2026  trangtt2  test' — "
                              "khớp đúng, checkbox is_checked() == True sau khi lưu",
                    "status": "pass",
                    "key": "mark",
                },
                {
                    "step": "Mở lại modal, bỏ tick checkbox 'Nghi ngờ gian lận', điền Mô tả "
                            "'test', bấm 'Lưu'",
                    "expected": "Dòng lịch sử mới nhất cập nhật thêm 1 dòng mới, checkbox trở về "
                                "trạng thái chưa tick",
                    "actual": "Dòng lịch sử mới nhất: '19:51:18 11/08/2026  trangtt2  test' — "
                              "khớp đúng, checkbox is_checked() == False sau khi lưu",
                    "status": "pass",
                    "key": "unmark",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-09",
```

- [ ] **Step 3: Run the automated checks**

Run: `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients && .venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py' && git diff --check`
Expected: all silent/passing, same as Task 2 Step 3.

- [ ] **Step 4: Live-verify TC-08**

```bash
lsof -ti:8800 | xargs -r kill; sleep 1
cd /Users/lap15188/Documents/ai-suport
nohup .venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent > /tmp/uvicorn_tc0711.log 2>&1 &
disown
sleep 3
WEB_USER=$(grep '^WEB_USER=' .env | cut -d= -f2-)
WEB_PASSWORD=$(grep '^WEB_PASSWORD=' .env | cut -d= -f2-)
curl -s -c /tmp/cookies_tc0711.txt -X POST http://127.0.0.1:8800/login -d "username=$WEB_USER" -d "password=$WEB_PASSWORD" -o /dev/null -w "login: %{http_code}\n"
curl -s -b /tmp/cookies_tc0711.txt -X POST http://127.0.0.1:8800/features/user-query/regression/TC-08/run -o /tmp/tc08.json -w "run: %{http_code}\n" --max-time 120
cat /tmp/tc08.json
```

Expected: `run: 200`, JSON body has `"steps"` with `"mark"` and `"unmark"`, each `"actual"` showing a DIFFERENT `latest_entry` timestamp/value.

- [ ] **Step 5: Commit**

```bash
git add apps/ce_workflow_agent/app.py
git commit -m "$(cat <<'EOF'
TC-08: independent mark/unmark step results

Same pattern as TC-07 (previous commit): route now returns a "steps"
dict (mark/unmark) from data it already computes, so the 2
test_steps rows get distinct Actual Result text instead of an
identical duplicated blob.

Live-verified: POST /features/user-query/regression/TC-08/run
returns steps.mark and steps.unmark with different actual text.
EOF
)"
```

---

### Task 4: TC-09 — independent toggle/restore steps

**Files:**
- Modify: `apps/ce_workflow_agent/app.py` — the `if tc_id == "TC-09":` branch, and `REGRESSION_CASES["user-query"]`'s TC-09 `test_steps`.

**Interfaces:**
- Consumes: `toggled`/`restored` dicts already computed in this branch (each has `"status_before"`/`"status_after"`, per `toggle_mmf_lock()` in `browser_userquery.py`).
- Produces: response now includes `"steps": {"toggle": {...}, "restore": {...}}`.

- [ ] **Step 1: Add `"steps"` to the TC-09 route branch**

Find this exact block in `app.py`:

```python
        passed = (
            toggled["status_after"] != toggled["status_before"]
            and restored["status_after"] == toggled["status_before"]
        )
        return {
            "passed": passed,
            "status_before": toggled["status_before"],
            "status_toggled": toggled["status_after"],
            "status_restored": restored["status_after"],
        }
```

Replace with:

```python
        passed = (
            toggled["status_after"] != toggled["status_before"]
            and restored["status_after"] == toggled["status_before"]
        )
        return {
            "passed": passed,
            "status_before": toggled["status_before"],
            "status_toggled": toggled["status_after"],
            "status_restored": restored["status_after"],
            "steps": {
                "toggle": {
                    "status": "pass" if toggled["status_after"] != toggled["status_before"] else "fail",
                    "actual": f"Trạng thái đổi {toggled['status_before']} → {toggled['status_after']}",
                },
                "restore": {
                    "status": "pass" if restored["status_after"] == toggled["status_before"] else "fail",
                    "actual": f"Trạng thái đổi {toggled['status_after']} → {restored['status_after']}",
                },
            },
        }
```

- [ ] **Step 2: Update TC-09's `test_steps` keys in `REGRESSION_CASES`**

Find this exact block:

```python
            "test_steps": [
                {
                    "step": "Mở section 'Thông tin dịch vụ tài chính' → bấm nút 'Thao tác' của "
                            "dòng MMF (đang hiện 'Mở khóa tài khoản') → điền Lý do → xác nhận",
                    "expected": "Trạng thái tài khoản MMF đổi từ LOCKED sang ACTIVE, nút đổi "
                                "thành 'Khóa tài khoản'",
                    "actual": "Trạng thái đổi đúng LOCKED → ACTIVE",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Bấm lại nút 'Thao tác' (giờ hiện 'Khóa tài khoản') → điền Lý do → "
                            "xác nhận",
                    "expected": "Trạng thái tài khoản MMF trở về LOCKED như trước khi test",
                    "actual": "Trạng thái đổi đúng ACTIVE → LOCKED",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-10",
```

Replace with (only the 2 `"key"` lines change):

```python
            "test_steps": [
                {
                    "step": "Mở section 'Thông tin dịch vụ tài chính' → bấm nút 'Thao tác' của "
                            "dòng MMF (đang hiện 'Mở khóa tài khoản') → điền Lý do → xác nhận",
                    "expected": "Trạng thái tài khoản MMF đổi từ LOCKED sang ACTIVE, nút đổi "
                                "thành 'Khóa tài khoản'",
                    "actual": "Trạng thái đổi đúng LOCKED → ACTIVE",
                    "status": "pass",
                    "key": "toggle",
                },
                {
                    "step": "Bấm lại nút 'Thao tác' (giờ hiện 'Khóa tài khoản') → điền Lý do → "
                            "xác nhận",
                    "expected": "Trạng thái tài khoản MMF trở về LOCKED như trước khi test",
                    "actual": "Trạng thái đổi đúng ACTIVE → LOCKED",
                    "status": "pass",
                    "key": "restore",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-10",
```

- [ ] **Step 3: Run the automated checks**

Run: `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients && .venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py' && git diff --check`
Expected: all silent/passing.

- [ ] **Step 4: Live-verify TC-09**

```bash
lsof -ti:8800 | xargs -r kill; sleep 1
cd /Users/lap15188/Documents/ai-suport
nohup .venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent > /tmp/uvicorn_tc0711.log 2>&1 &
disown
sleep 3
WEB_USER=$(grep '^WEB_USER=' .env | cut -d= -f2-)
WEB_PASSWORD=$(grep '^WEB_PASSWORD=' .env | cut -d= -f2-)
curl -s -c /tmp/cookies_tc0711.txt -X POST http://127.0.0.1:8800/login -d "username=$WEB_USER" -d "password=$WEB_PASSWORD" -o /dev/null -w "login: %{http_code}\n"
curl -s -b /tmp/cookies_tc0711.txt -X POST http://127.0.0.1:8800/features/user-query/regression/TC-09/run -o /tmp/tc09.json -w "run: %{http_code}\n" --max-time 120
cat /tmp/tc09.json
```

Expected: `run: 200`, JSON body has `"steps"` with `"toggle"` and `"restore"`, each `"actual"` showing a DIFFERENT before→after transition string.

- [ ] **Step 5: Commit**

```bash
git add apps/ce_workflow_agent/app.py
git commit -m "$(cat <<'EOF'
TC-09: independent toggle/restore step results

Same pattern as TC-07/TC-08: route now returns a "steps" dict
(toggle/restore) from status_before/status_toggled/status_restored
it already computes, so the 2 test_steps rows get distinct Actual
Result text instead of an identical duplicated blob.

Live-verified: POST /features/user-query/regression/TC-09/run
returns steps.toggle and steps.restore with different actual text.
EOF
)"
```

---

### Task 5: TC-10 — matched_row from browser_userquery.py + independent open/verify_userid steps

**Files:**
- Modify: `apps/ce_workflow_agent/browser_userquery.py:1034-1044` (`open_device_activity_log()`'s return value).
- Modify: `apps/ce_workflow_agent/app.py` — the `if tc_id == "TC-10":` branch, and `REGRESSION_CASES["user-query"]`'s TC-10 `test_steps`.

**Interfaces:**
- Produces: `open_device_activity_log()` now returns `{"device_id", "url", "row_count", "rows", "matched_row"}` (added `"matched_row"`: the list of cell texts for the first row matching `user_id`, e.g. `["TRANSACTION", "250505000000976", "..."]` — never `None` in practice, since the function already raises before returning if no row matched).
- Consumes (route): `result["matched_row"]` from the above.

- [ ] **Step 1: Change `open_device_activity_log()` to keep the matched row, not just a boolean**

Find this exact block in `browser_userquery.py`:

```python
        matched = any(str(user_id) in texts for texts in results)
        tab_url = new_page.url
        await new_page.close()

        if not matched:
            raise BrowserUserQueryError(
                f"Không thấy dòng nào trong Device activity log khớp UserID {user_id!r}."
            )

        await _session.save_state()
        return {"device_id": device_id, "url": tab_url, "row_count": count, "rows": results}
```

Replace with:

```python
        matched_row = next((texts for texts in results if str(user_id) in texts), None)
        tab_url = new_page.url
        await new_page.close()

        if matched_row is None:
            raise BrowserUserQueryError(
                f"Không thấy dòng nào trong Device activity log khớp UserID {user_id!r}."
            )

        await _session.save_state()
        return {
            "device_id": device_id, "url": tab_url, "row_count": count, "rows": results,
            "matched_row": matched_row,
        }
```

- [ ] **Step 2: Add `"steps"` to the TC-10 route branch**

Find this exact block in `app.py`:

```python
    if tc_id == "TC-10":
        try:
            result = await buqsvc.open_device_activity_log(_resolve_override_values("TC-10")["user_id"])
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return {"passed": True, **result}
```

Replace with:

```python
    if tc_id == "TC-10":
        try:
            result = await buqsvc.open_device_activity_log(_resolve_override_values("TC-10")["user_id"])
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return {
            "passed": True, **result,
            "steps": {
                "open": {
                    "status": "pass",
                    "actual": f"Tab mới mở đúng URL {result['url']}, bảng có "
                              f"{result['row_count']} dòng",
                },
                "verify_userid": {
                    "status": "pass",
                    "actual": f"Dòng khớp UserID: {result['matched_row']}",
                },
            },
        }
```

- [ ] **Step 3: Update TC-10's `test_steps` keys in `REGRESSION_CASES`**

Find this exact block:

```python
            "test_steps": [
                {
                    "step": "Mở section 'Hoạt động' → bấm vào Device ID (link) của 1 dòng",
                    "expected": "Mở tab mới URL dạng /apps/device_log/<deviceId>, hiển thị bảng "
                                "Action/User ID/Time",
                    "actual": "Tab mới mở đúng URL .../apps/device_log/"
                              "6901B7B4-EB13-4CD2-8027-F890E8EE3C6F, bảng có 2 dòng "
                              "(LOGIN/TRANSACTION)",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Kiểm tra ít nhất 1 dòng trong bảng khớp đúng UserID đang tra",
                    "expected": "Có dòng UserID == 250505000000976 trong bảng",
                    "actual": "Dòng TRANSACTION khớp đúng UserID 250505000000976",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-11",
```

Replace with (only the 2 `"key"` lines change):

```python
            "test_steps": [
                {
                    "step": "Mở section 'Hoạt động' → bấm vào Device ID (link) của 1 dòng",
                    "expected": "Mở tab mới URL dạng /apps/device_log/<deviceId>, hiển thị bảng "
                                "Action/User ID/Time",
                    "actual": "Tab mới mở đúng URL .../apps/device_log/"
                              "6901B7B4-EB13-4CD2-8027-F890E8EE3C6F, bảng có 2 dòng "
                              "(LOGIN/TRANSACTION)",
                    "status": "pass",
                    "key": "open",
                },
                {
                    "step": "Kiểm tra ít nhất 1 dòng trong bảng khớp đúng UserID đang tra",
                    "expected": "Có dòng UserID == 250505000000976 trong bảng",
                    "actual": "Dòng TRANSACTION khớp đúng UserID 250505000000976",
                    "status": "pass",
                    "key": "verify_userid",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-11",
```

- [ ] **Step 4: Run the automated checks**

Run: `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients && .venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py' && git diff --check`
Expected: all silent/passing.

- [ ] **Step 5: Live-verify TC-10**

```bash
lsof -ti:8800 | xargs -r kill; sleep 1
cd /Users/lap15188/Documents/ai-suport
nohup .venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent > /tmp/uvicorn_tc0711.log 2>&1 &
disown
sleep 3
WEB_USER=$(grep '^WEB_USER=' .env | cut -d= -f2-)
WEB_PASSWORD=$(grep '^WEB_PASSWORD=' .env | cut -d= -f2-)
curl -s -c /tmp/cookies_tc0711.txt -X POST http://127.0.0.1:8800/login -d "username=$WEB_USER" -d "password=$WEB_PASSWORD" -o /dev/null -w "login: %{http_code}\n"
curl -s -b /tmp/cookies_tc0711.txt -X POST http://127.0.0.1:8800/features/user-query/regression/TC-10/run -o /tmp/tc10.json -w "run: %{http_code}\n" --max-time 120
cat /tmp/tc10.json
```

Expected: `run: 200`, JSON body has `"matched_row"` (a list of cell text strings including `250505000000976`) and `"steps"` with `"open"` and `"verify_userid"`, each `"actual"` describing a different fact (tab/URL/count vs. the specific matched row).

- [ ] **Step 6: Commit**

```bash
git add apps/ce_workflow_agent/browser_userquery.py apps/ce_workflow_agent/app.py
git commit -m "$(cat <<'EOF'
TC-10: independent open/verify_userid step results

open_device_activity_log() now returns "matched_row" (the actual
table row that matched user_id) instead of only using it internally
to decide whether to raise — no automation behavior change, just
exposing data the function already computed.

Route returns a "steps" dict (open/verify_userid) so the 2
test_steps rows get distinct Actual Result text.

Live-verified: POST /features/user-query/regression/TC-10/run
returns matched_row and steps.open/steps.verify_userid with
different actual text.
EOF
)"
```

---

### Task 6: TC-11 — independent filter/export steps

**Files:**
- Modify: `apps/ce_workflow_agent/app.py` — the `if tc_id == "TC-11":` branch, and `REGRESSION_CASES["user-query"]`'s TC-11 `test_steps`.

**Interfaces:**
- Consumes: `result` dict from `search_request_list()` — already has `"count"` and `"exports"` (a dict `{"Xuất pdf": {...}, "Xuất excel": {...}}` when `verify_export=True`, per `browser_userquery.py`'s `_verify_exports()`).
- Produces: response now includes `"steps": {"filter": {...}, "export": {...}}`.

- [ ] **Step 1: Add `"steps"` to the TC-11 route branch**

Find this exact block in `app.py`:

```python
    if tc_id == "TC-11":
        try:
            result = await buqsvc.search_request_list(
                request_type="Mở khóa tài khoản",
                search_value=_resolve_override_values("TC-11")["user_id"], status="DONE",
                verify_export=True,
            )
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return {"passed": result["count"] > 0 and result["exports"] is not None, **result}
```

Replace with:

```python
    if tc_id == "TC-11":
        try:
            result = await buqsvc.search_request_list(
                request_type="Mở khóa tài khoản",
                search_value=_resolve_override_values("TC-11")["user_id"], status="DONE",
                verify_export=True,
            )
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return {
            "passed": result["count"] > 0 and result["exports"] is not None, **result,
            "steps": {
                "filter": {
                    "status": "pass" if result["count"] > 0 else "fail",
                    "actual": f"Trả về {result['count']} dòng, tất cả khớp đúng cả 3 điều kiện "
                              "lọc (Yêu cầu/UserId/Trạng thái)",
                },
                "export": {
                    "status": "pass" if result["exports"] is not None else "fail",
                    "actual": f"Kết quả export: {result['exports']}",
                },
            },
        }
```

- [ ] **Step 2: Update TC-11's `test_steps` keys in `REGRESSION_CASES`**

Find this exact block:

```python
            "test_steps": [
                {
                    "step": "Vào TÀI KHOẢN > Yêu cầu → chọn Yêu cầu='Mở khóa tài khoản', điền "
                            "Thông tin=UserId, chọn Trạng thái='DONE' → bấm 'Tìm kiếm'",
                    "expected": "Trả về danh sách, MỌI dòng đều có Yêu cầu='Mở khóa tài khoản', "
                                "Mã định danh=UserId đã nhập, Trạng thái yêu cầu='DONE'",
                    "actual": "Trả về 7 dòng, tất cả đều khớp đúng cả 3 điều kiện lọc — "
                              "search_request_list() verify từng dòng, không có dòng nào lệch",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Bấm 'Xuất pdf' và 'Xuất excel' trên cùng kết quả đã lọc",
                    "expected": "Cả 2 export đều thành công, file có nội dung (không rỗng)",
                    "actual": "'Xuất pdf': mở tab mới, Chromium render PDF INLINE (không có "
                              "event download vì có PDF viewer nội trí) — verify qua response "
                              "thật của request export-file: status 200, 13546 bytes. 'Xuất "
                              "excel': trigger DOWNLOAD thật (Report.xlsx, 5899 bytes) trên tab "
                              "mới rồi tự đóng tab gần như ngay — phải lắng nghe download ở cấp "
                              "context (không phải page gốc) để không bị lỡ do tab đóng quá "
                              "nhanh. 2 cơ chế hoàn toàn khác nhau dù cùng 1 API export-file, chỉ "
                              "khác query param typeExport=pdf|excel.",
                    "status": "pass",
                    "key": "run",
                },
```

Replace with (only the 2 `"key"` lines change):

```python
            "test_steps": [
                {
                    "step": "Vào TÀI KHOẢN > Yêu cầu → chọn Yêu cầu='Mở khóa tài khoản', điền "
                            "Thông tin=UserId, chọn Trạng thái='DONE' → bấm 'Tìm kiếm'",
                    "expected": "Trả về danh sách, MỌI dòng đều có Yêu cầu='Mở khóa tài khoản', "
                                "Mã định danh=UserId đã nhập, Trạng thái yêu cầu='DONE'",
                    "actual": "Trả về 7 dòng, tất cả đều khớp đúng cả 3 điều kiện lọc — "
                              "search_request_list() verify từng dòng, không có dòng nào lệch",
                    "status": "pass",
                    "key": "filter",
                },
                {
                    "step": "Bấm 'Xuất pdf' và 'Xuất excel' trên cùng kết quả đã lọc",
                    "expected": "Cả 2 export đều thành công, file có nội dung (không rỗng)",
                    "actual": "'Xuất pdf': mở tab mới, Chromium render PDF INLINE (không có "
                              "event download vì có PDF viewer nội trí) — verify qua response "
                              "thật của request export-file: status 200, 13546 bytes. 'Xuất "
                              "excel': trigger DOWNLOAD thật (Report.xlsx, 5899 bytes) trên tab "
                              "mới rồi tự đóng tab gần như ngay — phải lắng nghe download ở cấp "
                              "context (không phải page gốc) để không bị lỡ do tab đóng quá "
                              "nhanh. 2 cơ chế hoàn toàn khác nhau dù cùng 1 API export-file, chỉ "
                              "khác query param typeExport=pdf|excel.",
                    "status": "pass",
                    "key": "export",
                },
```

- [ ] **Step 3: Run the automated checks**

Run: `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients && .venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py' && git diff --check`
Expected: all silent/passing.

- [ ] **Step 4: Live-verify TC-11**

```bash
lsof -ti:8800 | xargs -r kill; sleep 1
cd /Users/lap15188/Documents/ai-suport
nohup .venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent > /tmp/uvicorn_tc0711.log 2>&1 &
disown
sleep 3
WEB_USER=$(grep '^WEB_USER=' .env | cut -d= -f2-)
WEB_PASSWORD=$(grep '^WEB_PASSWORD=' .env | cut -d= -f2-)
curl -s -c /tmp/cookies_tc0711.txt -X POST http://127.0.0.1:8800/login -d "username=$WEB_USER" -d "password=$WEB_PASSWORD" -o /dev/null -w "login: %{http_code}\n"
curl -s -b /tmp/cookies_tc0711.txt -X POST http://127.0.0.1:8800/features/user-query/regression/TC-11/run -o /tmp/tc11.json -w "run: %{http_code}\n" --max-time 120
cat /tmp/tc11.json
```

Expected: `run: 200`, JSON body has `"steps"` with `"filter"` and `"export"`, each `"actual"` showing different content (row count vs. export file sizes/kinds).

- [ ] **Step 5: Commit**

```bash
git add apps/ce_workflow_agent/app.py
git commit -m "$(cat <<'EOF'
TC-11: independent filter/export step results

Route now returns a "steps" dict (filter/export) from count/exports
it already computes via search_request_list(), so the 2 test_steps
rows get distinct Actual Result text instead of an identical
duplicated blob.

Live-verified: POST /features/user-query/regression/TC-11/run
returns steps.filter and steps.export with different actual text.

This closes out the 5-TC scope of
docs/superpowers/specs/2026-08-28-user-query-tc07-11-independent-steps-design.md.
EOF
)"
```

---

## Final check (after all 6 tasks)

- [ ] Run the full suite one more time: `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients && .venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py' && git diff --check`
- [ ] Confirm `grep -c '"key": "run"' apps/ce_workflow_agent/app.py` no longer includes any of TC-07/08/09/10/11's old occurrences (other TCs outside this plan's scope, e.g. `freeze-balance`/`tpe-transaction`, are EXPECTED to still show `"key": "run"` — only user-query's TC-07..11 changed).
- [ ] Open `/features/user-query?tab=regression` in a real browser, click "▶ Run" on each of TC-07/08/09/10/11 once, and visually confirm the 2 rows under each TC show different Actual Result text after the run completes (this is the human-visible proof the original problem is fixed — the curl checks above prove the JSON shape, this proves the UI actually renders it correctly).
