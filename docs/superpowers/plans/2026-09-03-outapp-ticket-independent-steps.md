# Outapp-Ticket Independent Steps Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make each `test_steps` row for 6 outapp-ticket regression TCs (TC-01/02/03/04/07/12)
show its own distinct Actual Result after a real ①②③ Run, instead of every row sharing 1 key
and getting the exact same broadcasted text per button.

**Architecture:** Each of the 3 routes (`create`, `submit-documents`, `check-and-approve`) gets a
small helper function that builds a `"steps": {key: {"status","actual"}}` dict from data the
underlying `browser_outapp.py` function already computes (for submit/approve) or from a new
`checkpoints` dict added to `_do_create()` (for create — the only function that needed new
instrumentation, since it's a single atomic try/except sequence with no existing per-substep
signal). 3 JS functions in `feature_detail.html` get a `data.steps` consumption branch, mirroring
the pattern `runSingleAutomatedCase()` already uses for other features.

**Tech Stack:** FastAPI route handlers, Playwright (browser_outapp.py), plain JS
(feature_detail.html). No new dependencies.

## Global Constraints

- Scope is EXACTLY these 6 TCs: `TC-01`, `TC-02`, `TC-03`, `TC-04`, `TC-07`, `TC-12`. Do NOT
  touch `TC-05`/`TC-06`/`TC-08`/`TC-09`/`TC-10`/`TC-11` (blocked by an unrelated liquidate-balance
  precondition) or `TC-13`/`TC-14` (no `create`/`approve` keys at all, different shape). Do NOT
  touch any other feature (`user-query`, `freeze-balance`, `money-recovery`, `tpe-transaction`).
- `mode="api"` branches of all 3 routes are UNCHANGED — no `"steps"` added there. The JS
  `data.steps` branch is additive (falls back to the old broadcast behavior when `data.steps` is
  absent), so api mode keeps working exactly as before.
- `_do_create()`'s existing action order, selectors, and error-handling are UNCHANGED — only ADD
  lines that record a `checkpoints[key] = "..."` string at 5 points already in the function, and
  add `"checkpoints": checkpoints` to the final return dict. Do not touch `submit_documents()` or
  `approve_ticket()` in `browser_outapp.py` at all — their existing return values already have
  everything needed.
- Do NOT change any `"step"`/`"expected"` text in `REGRESSION_CASES` — only `"key"` values, and
  for TC-01 specifically, DELETE the one stale test_steps entry described in Task 1 (its
  `"step"`/`"expected"`/`"actual"` describe a lookup-by-table flow that `_do_create()` no longer
  performs — confirmed by reading the current code, which reads `ticket_id`/`hash_link` directly
  off the create API response).
- Access every field pulled from a dict that might be missing a key via `.get(...)` with a safe
  default — `checkpoints`, `verified_before_approve`, `stages` entries, etc. are all plain dicts
  from browser automation, never assume a key is present.
- No unit tests exist for `browser_outapp.py` (repo convention — see `CLAUDE.md`'s Testing
  convention). Each task must still verify its own route's JSON shape via a direct curl call
  (does not require the full ①②③ UI flow); the full live ①②③ verification across all 6 TCs
  happens once, in the Final Check section, after all 4 tasks are done.
- Repo has many unrelated pre-existing uncommitted files (backlog from other work). Every task's
  `git add` must name only the exact files that task modified — never `git add -A` or `git add .`.
  Before every commit, run `git status --short` and `git diff --cached --stat` to confirm only
  the intended files are staged.
- Full spec: `docs/superpowers/specs/2026-09-03-outapp-ticket-independent-steps-design.md`.

---

### Task 1: `_do_create()` checkpoints + `_outapp_create_steps()` + route wiring + REGRESSION_CASES `create` keys

**Files:**
- Modify: `apps/ce_workflow_agent/browser_outapp.py:281-331` (`_do_create()`, nested inside
  `create_ticket()`).
- Modify: `apps/ce_workflow_agent/app.py` — add `_outapp_create_steps()` before
  `outapp_regression_create()` (currently at line 5287), modify that route, and modify
  `REGRESSION_CASES["outapp-ticket"]`'s TC-01/TC-02/TC-03/TC-04/TC-07/TC-12 `test_steps`.

**Interfaces:**
- Consumes: nothing new from other tasks.
- Produces: `create_ticket()`'s return dict now includes `"checkpoints"` — a dict with keys
  `"login"`, `"navigate"`, `"fill"`, `"submit_api"`, `"open_hash_link"`, each a string. Later
  tasks (2, 3) do not depend on this shape, but Task 4 (JS) depends on the route response having
  a top-level `"steps"` dict — same shape this task establishes for the `create` route.
- `_outapp_create_steps(tc_id, result, lock_note=None) -> dict` — the exact function this task
  adds; Tasks 2/3 add sibling functions `_outapp_submit_steps`/`_outapp_approve_steps` with the
  same `(tc_id, result)` signature convention (no `lock_note` param on those two).

- [ ] **Step 1: Add checkpoint recording to `_do_create()`**

Find this exact block in `browser_outapp.py`:

```python
    async def _do_create():
        await _ensure_logged_in(page)
        await _dismiss_stray_modal(page)

        await page.get_by_role("button", name="Tạo Link").click()
        await page.locator(f'[id="{_field_id("user_id")}"]').fill(user_id)
        await _select_antd_option(page, "request_type", request_type)
        await _select_antd_option(page, "request_source", request_source)
        await page.locator(f'[id="{_field_id("zns_phone_number")}"]').fill(zns_phone)
        submit_btn = page.get_by_text("Tạo", exact=False).last
        await submit_btn.wait_for(state="visible", timeout=10000)

        async with page.expect_response(
            lambda r: "/api/ticket/create" in r.url and r.request.method == "POST",
            timeout=20000,
        ) as create_resp_info:
            await submit_btn.click()
        create_resp = await create_resp_info.value
        create_body = await create_resp.json()
        if not create_resp.ok or create_body.get("return_code") != 1:
            raise BrowserOutAppError(f"API tạo ticket trả lỗi: HTTP {create_resp.status}: {create_body}")
        data = create_body.get("data", {})
        ticket_id = str(data.get("id"))
        hash_link_id = data.get("hash_link")
        if not ticket_id or not hash_link_id:
            raise BrowserOutAppError(f"Response tạo ticket thiếu id/hash_link: {create_body}")
        status = "Tạo mới"  # ticket vừa tạo luôn ở trạng thái này, không cần đọc lại

        parsed_cs_url = urlsplit(OUTAPP_TICKET_CS_URL)
        hash_link = f"{parsed_cs_url.scheme}://{parsed_cs_url.netloc}/submit/{hash_link_id}"
        # Trang chi tiết ticket trong CS Tool (cùng URL mở ra khi bấm nút "Xử lý" trên dòng ticket
        # ở bảng danh sách — xem approve_ticket()) — dùng để hiện link "Mark" cho người vận hành
        # nhảy thẳng vào xem/xử lý ticket mà không cần tự search lại.
        detail_url = f"{OUTAPP_TICKET_CS_URL}/{ticket_id}"

        try:
            await page.locator(".ant-modal-wrap").wait_for(state="hidden", timeout=10000)
        except Exception:
            pass  # không quan trọng nữa — ticket_id/hash_link đã lấy được từ response rồi

        await _session.save_state()

        try:
            submit_page = await _session.context.new_page()
            await submit_page.goto(hash_link, wait_until="domcontentloaded")
            await submit_page.bring_to_front()
            _session.submit_page = submit_page
        except Exception:
            pass  # không chặn kết quả chính — user vẫn có thể tự bấm hash_link nếu tab lỗi

        return {"ticket_id": ticket_id, "hash_link": hash_link, "detail_url": detail_url, "status": status}
```

Replace with:

```python
    async def _do_create():
        checkpoints = {}
        await _ensure_logged_in(page)
        await _dismiss_stray_modal(page)
        checkpoints["login"] = "Đăng nhập CS Tool thành công (không lỗi tới bước mở modal)"

        await page.get_by_role("button", name="Tạo Link").click()
        checkpoints["navigate"] = "Modal 'Tạo yêu cầu cung cấp chứng từ' mở đúng"
        await page.locator(f'[id="{_field_id("user_id")}"]').fill(user_id)
        await _select_antd_option(page, "request_type", request_type)
        await _select_antd_option(page, "request_source", request_source)
        await page.locator(f'[id="{_field_id("zns_phone_number")}"]').fill(zns_phone)
        checkpoints["fill"] = (
            f"Điền đủ 4 field: UserId={user_id}, Loại yêu cầu={request_type}, "
            f"Nguồn yêu cầu={request_source}, SĐT nhận ZNS={zns_phone} — không lỗi validate"
        )
        submit_btn = page.get_by_text("Tạo", exact=False).last
        await submit_btn.wait_for(state="visible", timeout=10000)

        async with page.expect_response(
            lambda r: "/api/ticket/create" in r.url and r.request.method == "POST",
            timeout=20000,
        ) as create_resp_info:
            await submit_btn.click()
        create_resp = await create_resp_info.value
        create_body = await create_resp.json()
        if not create_resp.ok or create_body.get("return_code") != 1:
            raise BrowserOutAppError(f"API tạo ticket trả lỗi: HTTP {create_resp.status}: {create_body}")
        data = create_body.get("data", {})
        ticket_id = str(data.get("id"))
        hash_link_id = data.get("hash_link")
        if not ticket_id or not hash_link_id:
            raise BrowserOutAppError(f"Response tạo ticket thiếu id/hash_link: {create_body}")
        status = "Tạo mới"  # ticket vừa tạo luôn ở trạng thái này, không cần đọc lại
        checkpoints["submit_api"] = f"Gọi API thành công, ticket {ticket_id} sinh ra đúng status '{status}'"

        parsed_cs_url = urlsplit(OUTAPP_TICKET_CS_URL)
        hash_link = f"{parsed_cs_url.scheme}://{parsed_cs_url.netloc}/submit/{hash_link_id}"
        # Trang chi tiết ticket trong CS Tool (cùng URL mở ra khi bấm nút "Xử lý" trên dòng ticket
        # ở bảng danh sách — xem approve_ticket()) — dùng để hiện link "Mark" cho người vận hành
        # nhảy thẳng vào xem/xử lý ticket mà không cần tự search lại.
        detail_url = f"{OUTAPP_TICKET_CS_URL}/{ticket_id}"

        try:
            await page.locator(".ant-modal-wrap").wait_for(state="hidden", timeout=10000)
        except Exception:
            pass  # không quan trọng nữa — ticket_id/hash_link đã lấy được từ response rồi

        await _session.save_state()

        try:
            submit_page = await _session.context.new_page()
            await submit_page.goto(hash_link, wait_until="domcontentloaded")
            await submit_page.bring_to_front()
            _session.submit_page = submit_page
            checkpoints["open_hash_link"] = f"Mở hash link {hash_link} thành công ở tab mới"
        except Exception:
            # không chặn kết quả chính — user vẫn có thể tự bấm hash_link nếu tab lỗi
            checkpoints["open_hash_link"] = (
                f"Không tự mở được tab hash link {hash_link} (lỗi không chặn kết quả chính) — "
                "người vận hành cần tự bấm link"
            )

        return {
            "ticket_id": ticket_id, "hash_link": hash_link, "detail_url": detail_url, "status": status,
            "checkpoints": checkpoints,
        }
```

- [ ] **Step 2: Run compileall to verify `browser_outapp.py` still parses**

Run: `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients`
Expected: silent (no output).

- [ ] **Step 3: Add `_outapp_create_steps()` helper in `app.py`**

Find this exact line in `app.py`:

```python
@app.post("/features/outapp-ticket/regression/{tc_id}/create")
```

Add this function immediately BEFORE it (same file, top-level, not nested):

```python
# TC-01/02/03 có step "create" tách riêng theo checkpoint thật của _do_create(); TC-04/07/12
# chỉ có 1 dòng "create" trong REGRESSION_CASES nên gộp cả 5 checkpoint thành 1 chuỗi.
_OUTAPP_CREATE_MULTI_STEP_TCS = {"TC-01", "TC-02", "TC-03"}
_OUTAPP_CREATE_CHECKPOINT_ORDER = ("login", "navigate", "fill", "submit_api", "open_hash_link")


def _outapp_create_steps(tc_id, result, lock_note=None):
    checkpoints = result.get("checkpoints") or {}
    if tc_id in _OUTAPP_CREATE_MULTI_STEP_TCS:
        return {
            key: {"status": "pass", "actual": checkpoints.get(key, "Không có dữ liệu checkpoint")}
            for key in _OUTAPP_CREATE_CHECKPOINT_ORDER
        }
    combined = " → ".join(
        checkpoints.get(key, "?") for key in _OUTAPP_CREATE_CHECKPOINT_ORDER
    )
    if lock_note:
        combined = f"{lock_note} → {combined}"
    return {"create": {"status": "pass", "actual": combined}}
```

- [ ] **Step 4: Wire the helper into `outapp_regression_create()`**

Find this exact block in `app.py`:

```python
    if cfg.get("lock_before_create"):
        # TC-04 cần account THẬT SỰ đang bị khoá để verify hết được flow "Mở khóa tài khoản" —
        # xem ghi chú ở OUTAPP_TC_CONFIG["TC-04"]. Khoá qua trang Thông tin tài khoản TRƯỚC khi
        # tạo ticket — nếu bước này lỗi thì dừng luôn, không tạo ticket trên 1 account chưa chắc
        # đã bị khoá thật.
        try:
            await buqsvc.create_account_request(
                test_user_id, "Khóa tài khoản", OUTAPP_LOCK_ACCOUNT_DESCRIPTION,
                reason=buqsvc.DEFAULT_LOCK_REASON,
            )
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(
                status_code=400,
                detail=f"Không khoá được tài khoản trước khi tạo ticket Mở khoá tài khoản: {e}",
            )
    try:
        return await bosvc.create_ticket(test_user_id, request_type=cfg["request_type_label"])
    except bosvc.BrowserOutAppError as e:
        raise HTTPException(status_code=400, detail=str(e))
```

Replace with:

```python
    lock_note = None
    if cfg.get("lock_before_create"):
        # TC-04 cần account THẬT SỰ đang bị khoá để verify hết được flow "Mở khóa tài khoản" —
        # xem ghi chú ở OUTAPP_TC_CONFIG["TC-04"]. Khoá qua trang Thông tin tài khoản TRƯỚC khi
        # tạo ticket — nếu bước này lỗi thì dừng luôn, không tạo ticket trên 1 account chưa chắc
        # đã bị khoá thật.
        try:
            await buqsvc.create_account_request(
                test_user_id, "Khóa tài khoản", OUTAPP_LOCK_ACCOUNT_DESCRIPTION,
                reason=buqsvc.DEFAULT_LOCK_REASON,
            )
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(
                status_code=400,
                detail=f"Không khoá được tài khoản trước khi tạo ticket Mở khoá tài khoản: {e}",
            )
        lock_note = "Đã khoá tài khoản thành công trước khi tạo ticket"
    try:
        result = await bosvc.create_ticket(test_user_id, request_type=cfg["request_type_label"])
    except bosvc.BrowserOutAppError as e:
        raise HTTPException(status_code=400, detail=str(e))
    result["steps"] = _outapp_create_steps(tc_id, result, lock_note=lock_note)
    return result
```

- [ ] **Step 5: Update TC-01's `test_steps` — delete the stale "tìm lại ticket qua bảng" row and relabel the remaining 5 `create` keys**

Find this exact block in `app.py` (TC-01's `test_steps` list):

```python
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (SSO Microsoft — lần đầu/hết hạn session cần tự xác "
                            "thực Face/fingerprint/PIN/security key, những lần sau session được nhớ "
                            "tới khi hết hạn)",
                    "expected": "Đăng nhập thành công, vào được màn hình Out-App Ticket (nút 'Tạo Link' hiển thị)",
                    "actual": "Đăng nhập thành công qua SSO Microsoft (account picker tự nhớ, không "
                              "cần nhập lại email/mật khẩu)",
                    "status": "pass",
                    # Đăng nhập được validate ngay trong create_ticket() (① ném lỗi trước khi tạo
                    # ticket nếu chưa đăng nhập xong) — gộp key "create" để nút ① tự cập nhật cả
                    # step này, không thì Run all thành công thật vẫn không tự set được step 1,
                    # tổng không bao giờ lên "Pass" (bug phát hiện 2026-07-30).
                    "key": "create",
                },
                {
                    "step": "Vào Outapp - Quản lý chứng từ → bấm 'Tạo Link'",
                    "expected": "Modal 'Tạo yêu cầu cung cấp chứng từ' mở ra",
                    "actual": "Modal mở đúng, đủ 4 field UserId/Loại yêu cầu/Nguồn yêu cầu/SĐT nhận ZNS",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Điền modal: UserId, Loại yêu cầu = Xác minh chính chủ, Nguồn yêu cầu "
                            "(Call/Inapp/Chat), SĐT nhận ZNS — cả 4 field đều bắt buộc",
                    "expected": "Cả 4 field nhận giá trị hợp lệ, không báo lỗi validate",
                    "actual": "Điền đủ 4 field, không có lỗi validate",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Bấm 'Tạo'",
                    "expected": "Gọi thành công POST /ce/out-app-ticket-core/api/ticket/create, "
                                "ticket sinh ra với status 'Tạo mới'",
                    "actual": "Gọi API thành công, ticket sinh ra đúng status 'Tạo mới'",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Tìm lại ticket vừa tạo trong danh sách (đổi filter Trạng thái sang 'Tất "
                            "cả' vì mặc định ẩn 'Tạo mới'), bấm icon Copy trên dòng đó để lấy hash link",
                    "expected": "Tìm thấy đúng ticket vừa tạo, copy được hash link qua icon (link "
                                "KHÔNG hiện dạng text trong DOM)",
                    "actual": "Tìm thấy ticket, copy hash link qua clipboard thành công",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Mở hash link (không cần đăng nhập) — tự động, mở sẵn ở tab mới kế "
                            "bên tab CS Tool",
                    "expected": "Vào đúng trang /submit/web/identity-verification",
                    "actual": "Redirect đúng, không cần đăng nhập",
                    "status": "pass",
                    "key": "create",
                },
```

Replace with (deletes the "Tìm lại ticket vừa tạo..." entry entirely, relabels the remaining 5 to distinct keys):

```python
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (SSO Microsoft — lần đầu/hết hạn session cần tự xác "
                            "thực Face/fingerprint/PIN/security key, những lần sau session được nhớ "
                            "tới khi hết hạn)",
                    "expected": "Đăng nhập thành công, vào được màn hình Out-App Ticket (nút 'Tạo Link' hiển thị)",
                    "actual": "Đăng nhập thành công qua SSO Microsoft (account picker tự nhớ, không "
                              "cần nhập lại email/mật khẩu)",
                    "status": "pass",
                    # Đăng nhập được validate ngay trong create_ticket() (① ném lỗi trước khi tạo
                    # ticket nếu chưa đăng nhập xong) — gộp vào nút ① qua key "login" (1 trong 5
                    # checkpoint của _do_create()) để nút ① tự cập nhật cả step này, không thì Run
                    # all thành công thật vẫn không tự set được step 1, tổng không bao giờ lên
                    # "Pass" (bug phát hiện 2026-07-30).
                    "key": "login",
                },
                {
                    "step": "Vào Outapp - Quản lý chứng từ → bấm 'Tạo Link'",
                    "expected": "Modal 'Tạo yêu cầu cung cấp chứng từ' mở ra",
                    "actual": "Modal mở đúng, đủ 4 field UserId/Loại yêu cầu/Nguồn yêu cầu/SĐT nhận ZNS",
                    "status": "pass",
                    "key": "navigate",
                },
                {
                    "step": "Điền modal: UserId, Loại yêu cầu = Xác minh chính chủ, Nguồn yêu cầu "
                            "(Call/Inapp/Chat), SĐT nhận ZNS — cả 4 field đều bắt buộc",
                    "expected": "Cả 4 field nhận giá trị hợp lệ, không báo lỗi validate",
                    "actual": "Điền đủ 4 field, không có lỗi validate",
                    "status": "pass",
                    "key": "fill",
                },
                {
                    "step": "Bấm 'Tạo'",
                    "expected": "Gọi thành công POST /ce/out-app-ticket-core/api/ticket/create, "
                                "ticket sinh ra với status 'Tạo mới'",
                    "actual": "Gọi API thành công, ticket sinh ra đúng status 'Tạo mới'",
                    "status": "pass",
                    "key": "submit_api",
                },
                {
                    "step": "Mở hash link (không cần đăng nhập) — tự động, mở sẵn ở tab mới kế "
                            "bên tab CS Tool",
                    "expected": "Vào đúng trang /submit/web/identity-verification",
                    "actual": "Redirect đúng, không cần đăng nhập",
                    "status": "pass",
                    "key": "open_hash_link",
                },
```

Note: the `"step"`/`"expected"`/`"actual"` text you see AFTER this block (starting with `"Mục
'Xác minh nguồn gốc số dư Ví'..."`, keyed `"submit"`) is UNCHANGED by this task — leave it and
everything after it exactly as-is. This step only touches the 6 `create`-keyed entries shown
above, replacing them with 5.

- [ ] **Step 6: Update TC-02's `create` keys**

Find this exact block in `app.py`:

```python
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (session còn hiệu lực từ lần đăng nhập trước, không "
                            "cần xác thực lại)",
                    "expected": "Đăng nhập thành công, vào được màn hình Out-App Ticket (nút 'Tạo Link' hiển thị)",
                    "actual": "Session còn hiệu lực, vào thẳng màn hình Out-App Ticket",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Vào Outapp - Quản lý chứng từ → bấm 'Tạo Link'",
                    "expected": "Modal 'Tạo yêu cầu cung cấp chứng từ' mở ra",
                    "actual": "Modal mở đúng, đủ 4 field UserId/Loại yêu cầu/Nguồn yêu cầu/SĐT nhận ZNS",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Điền modal: UserId, Loại yêu cầu = Reset PIN, Nguồn yêu cầu (Call/Inapp/"
                            "Chat), SĐT nhận ZNS — cả 4 field đều bắt buộc",
                    "expected": "Cả 4 field nhận giá trị hợp lệ, không báo lỗi validate",
                    "actual": "Điền đủ 4 field, không có lỗi validate — option 'Reset PIN' khớp đúng "
                              "text trong dropdown 'Loại yêu cầu'",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Bấm 'Tạo'",
                    "expected": "Gọi thành công POST .../api/ticket/create, ticket sinh ra với status 'Tạo mới'",
                    "actual": "Gọi API thành công, ticket 9271785399614924 sinh ra đúng status 'Tạo mới'",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Lấy ticket_id/hash_link trực tiếp từ response API tạo ticket, tự mở hash "
                            "link ở tab mới kế bên tab CS Tool",
                    "expected": "Mở hash link thành công, không cần đăng nhập",
                    "actual": "Redirect đúng vào trang submit chứng từ, không cần đăng nhập",
                    "status": "pass",
                    "key": "create",
                },
```

Replace with (only the 5 `"key"` lines change, to `login`/`navigate`/`fill`/`submit_api`/
`open_hash_link`):

```python
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (session còn hiệu lực từ lần đăng nhập trước, không "
                            "cần xác thực lại)",
                    "expected": "Đăng nhập thành công, vào được màn hình Out-App Ticket (nút 'Tạo Link' hiển thị)",
                    "actual": "Session còn hiệu lực, vào thẳng màn hình Out-App Ticket",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Vào Outapp - Quản lý chứng từ → bấm 'Tạo Link'",
                    "expected": "Modal 'Tạo yêu cầu cung cấp chứng từ' mở ra",
                    "actual": "Modal mở đúng, đủ 4 field UserId/Loại yêu cầu/Nguồn yêu cầu/SĐT nhận ZNS",
                    "status": "pass",
                    "key": "navigate",
                },
                {
                    "step": "Điền modal: UserId, Loại yêu cầu = Reset PIN, Nguồn yêu cầu (Call/Inapp/"
                            "Chat), SĐT nhận ZNS — cả 4 field đều bắt buộc",
                    "expected": "Cả 4 field nhận giá trị hợp lệ, không báo lỗi validate",
                    "actual": "Điền đủ 4 field, không có lỗi validate — option 'Reset PIN' khớp đúng "
                              "text trong dropdown 'Loại yêu cầu'",
                    "status": "pass",
                    "key": "fill",
                },
                {
                    "step": "Bấm 'Tạo'",
                    "expected": "Gọi thành công POST .../api/ticket/create, ticket sinh ra với status 'Tạo mới'",
                    "actual": "Gọi API thành công, ticket 9271785399614924 sinh ra đúng status 'Tạo mới'",
                    "status": "pass",
                    "key": "submit_api",
                },
                {
                    "step": "Lấy ticket_id/hash_link trực tiếp từ response API tạo ticket, tự mở hash "
                            "link ở tab mới kế bên tab CS Tool",
                    "expected": "Mở hash link thành công, không cần đăng nhập",
                    "actual": "Redirect đúng vào trang submit chứng từ, không cần đăng nhập",
                    "status": "pass",
                    "key": "open_hash_link",
                },
```

- [ ] **Step 7: Update TC-03's `create` keys**

Find this exact block in `app.py` (identical shape to TC-02's, different wording):

```python
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (session còn hiệu lực từ lần đăng nhập trước)",
                    "expected": "Đăng nhập thành công, vào được màn hình Out-App Ticket (nút 'Tạo Link' hiển thị)",
                    "actual": "Session còn hiệu lực, vào thẳng màn hình Out-App Ticket",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Vào Outapp - Quản lý chứng từ → bấm 'Tạo Link'",
                    "expected": "Modal 'Tạo yêu cầu cung cấp chứng từ' mở ra",
                    "actual": "Modal mở đúng, đủ 4 field UserId/Loại yêu cầu/Nguồn yêu cầu/SĐT nhận ZNS",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Điền modal: UserId, Loại yêu cầu = Tái sử dụng số điện thoại, Nguồn yêu "
                            "cầu (Call/Inapp/Chat), SĐT nhận ZNS",
                    "expected": "Cả 4 field nhận giá trị hợp lệ, không báo lỗi validate",
                    "actual": "Điền đủ 4 field, không lỗi validate — option 'Tái sử dụng số điện "
                              "thoại' khớp đúng text trong dropdown 'Loại yêu cầu'. Lưu ý: gặp 1 lần "
                              "flaky field 'SĐT nhận ZNS' bị bỏ trống khi chạy live, retry lại thành "
                              "công — không phải lỗi riêng của loại này",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Bấm 'Tạo'",
                    "expected": "Gọi thành công POST .../api/ticket/create, ticket sinh ra với status 'Tạo mới'",
                    "actual": "Gọi API thành công, ticket 2731785401142720 sinh ra đúng status 'Tạo mới'",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Lấy ticket_id/hash_link trực tiếp từ response API tạo ticket, tự mở hash "
                            "link ở tab mới kế bên tab CS Tool",
                    "expected": "Mở hash link thành công, không cần đăng nhập",
                    "actual": "Redirect đúng vào trang submit chứng từ, không cần đăng nhập",
                    "status": "pass",
                    "key": "create",
                },
```

Replace with (only the 5 `"key"` lines change, to `login`/`navigate`/`fill`/`submit_api`/
`open_hash_link`):

```python
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (session còn hiệu lực từ lần đăng nhập trước)",
                    "expected": "Đăng nhập thành công, vào được màn hình Out-App Ticket (nút 'Tạo Link' hiển thị)",
                    "actual": "Session còn hiệu lực, vào thẳng màn hình Out-App Ticket",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Vào Outapp - Quản lý chứng từ → bấm 'Tạo Link'",
                    "expected": "Modal 'Tạo yêu cầu cung cấp chứng từ' mở ra",
                    "actual": "Modal mở đúng, đủ 4 field UserId/Loại yêu cầu/Nguồn yêu cầu/SĐT nhận ZNS",
                    "status": "pass",
                    "key": "navigate",
                },
                {
                    "step": "Điền modal: UserId, Loại yêu cầu = Tái sử dụng số điện thoại, Nguồn yêu "
                            "cầu (Call/Inapp/Chat), SĐT nhận ZNS",
                    "expected": "Cả 4 field nhận giá trị hợp lệ, không báo lỗi validate",
                    "actual": "Điền đủ 4 field, không lỗi validate — option 'Tái sử dụng số điện "
                              "thoại' khớp đúng text trong dropdown 'Loại yêu cầu'. Lưu ý: gặp 1 lần "
                              "flaky field 'SĐT nhận ZNS' bị bỏ trống khi chạy live, retry lại thành "
                              "công — không phải lỗi riêng của loại này",
                    "status": "pass",
                    "key": "fill",
                },
                {
                    "step": "Bấm 'Tạo'",
                    "expected": "Gọi thành công POST .../api/ticket/create, ticket sinh ra với status 'Tạo mới'",
                    "actual": "Gọi API thành công, ticket 2731785401142720 sinh ra đúng status 'Tạo mới'",
                    "status": "pass",
                    "key": "submit_api",
                },
                {
                    "step": "Lấy ticket_id/hash_link trực tiếp từ response API tạo ticket, tự mở hash "
                            "link ở tab mới kế bên tab CS Tool",
                    "expected": "Mở hash link thành công, không cần đăng nhập",
                    "actual": "Redirect đúng vào trang submit chứng từ, không cần đăng nhập",
                    "status": "pass",
                    "key": "open_hash_link",
                },
```

- [ ] **Step 8: Update TC-04's `create` key (1 row, stays 1 key)**

Find this exact block in `app.py`:

```python
                {
                    "step": "Đăng nhập CS Tool (session còn hiệu lực) → tự khoá tài khoản qua trang "
                            "Thông tin tài khoản (cùng 1 cửa sổ Chromium, tab riêng) → 'Tạo Link' → "
                            "điền modal Loại yêu cầu = Mở khóa tài khoản → bấm 'Tạo'",
                    "expected": "Ticket sinh ra đúng status 'Tạo mới', chỉ 1 cửa sổ Chromium mở ra "
                                "cho cả bước khoá lẫn bước tạo ticket",
                    "actual": "Ticket 10891786530422999 sinh ra đúng status 'Tạo mới' — cả bước khoá "
                              "(browser_userquery) và tạo ticket (browser_outapp) chạy trong CÙNG 1 "
                              "cửa sổ Chromium (2 tab riêng trong cùng browser), xác nhận qua "
                              "browser_outapp._session.context is browser_userquery._session.page.context",
                    "status": "pass",
                    "key": "create",
                },
```

Replace with (only the `"key"` line changes — this row stays exactly 1 row, key stays `"create"`,
this edit is a no-op on the key itself but documents the row is intentionally unsplit; skip this
step if the key is already `"create"` after inspection — the point of this step is verifying, not
necessarily editing):

```python
                {
                    "step": "Đăng nhập CS Tool (session còn hiệu lực) → tự khoá tài khoản qua trang "
                            "Thông tin tài khoản (cùng 1 cửa sổ Chromium, tab riêng) → 'Tạo Link' → "
                            "điền modal Loại yêu cầu = Mở khóa tài khoản → bấm 'Tạo'",
                    "expected": "Ticket sinh ra đúng status 'Tạo mới', chỉ 1 cửa sổ Chromium mở ra "
                                "cho cả bước khoá lẫn bước tạo ticket",
                    "actual": "Ticket 10891786530422999 sinh ra đúng status 'Tạo mới' — cả bước khoá "
                              "(browser_userquery) và tạo ticket (browser_outapp) chạy trong CÙNG 1 "
                              "cửa sổ Chromium (2 tab riêng trong cùng browser), xác nhận qua "
                              "browser_outapp._session.context is browser_userquery._session.page.context",
                    "status": "pass",
                    "key": "create",
                },
```

TC-04's `create` key is already `"create"` and stays `"create"` — `_outapp_create_steps()`
handles it via the "gộp 5 checkpoint + lock_note" branch since `"TC-04"` is not in
`_OUTAPP_CREATE_MULTI_STEP_TCS`. No text edit needed here; this step exists so you explicitly
verify TC-04 needs no key change, rather than skipping it and wondering later.

- [ ] **Step 9: Verify TC-07's and TC-12's `create` keys are already `"create"` (no edit needed)**

Both TC-07 (`app.py`, `"step": "Bấm '① Tạo ticket' → modal ... → mở hash link ở tab mới"`) and
TC-12 (`app.py`, `"step": "Đăng nhập CS Tool → 'Tạo Link' → điền modal ... → bấm 'Tạo'"`) already
have exactly 1 `test_steps` row with `"key": "create"`. Same reasoning as TC-04 — `tc_id` not in
`_OUTAPP_CREATE_MULTI_STEP_TCS` routes them through the combined-text branch. Confirm both by
reading `app.py` around `"id": "TC-07"` and `"id": "TC-12"`; do not edit if already `"create"`.

- [ ] **Step 10: Run the automated checks**

Run: `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients && .venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py' && git diff --check`
Expected: compileall silent, `Ran 196 tests ... OK` (or however many currently pass — no
failures/errors), `git diff --check` silent.

- [ ] **Step 11: Live-verify the `create` route's JSON shape (button ① only, for TC-01 and TC-04)**

```bash
lsof -ti:8800 | xargs -r kill; sleep 1
cd /Users/lap15188/Documents/ai-suport
nohup .venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent > /tmp/uvicorn_outapp.log 2>&1 &
disown
sleep 3
WEB_USER=$(grep '^WEB_USER=' .env | cut -d= -f2-)
WEB_PASSWORD=$(grep '^WEB_PASSWORD=' .env | cut -d= -f2-)
curl -s -c /tmp/cookies_outapp.txt -X POST http://127.0.0.1:8800/login -d "username=$WEB_USER" -d "password=$WEB_PASSWORD" -o /dev/null -w "login: %{http_code}\n"
curl -s -b /tmp/cookies_outapp.txt -X POST http://127.0.0.1:8800/features/outapp-ticket/regression/TC-01/create -d "mode=browser" -o /tmp/outapp_tc01_create.json -w "TC-01 create: %{http_code}\n" --max-time 120
cat /tmp/outapp_tc01_create.json
```

Expected: `200`, JSON has `"steps"` with exactly 5 keys `login`/`navigate`/`fill`/`submit_api`/
`open_hash_link`, each `"actual"` distinct and non-empty. **Do not run TC-04's create route in
this step** — TC-04 locks the shared test account, and this task only needs to prove the JSON
shape works; the full end-to-end sequence (including TC-04 last) happens in the plan's Final
Check section after all 4 tasks are done. If you want a second data point beyond TC-01, use
TC-02 or TC-03 instead of TC-04.

- [ ] **Step 12: Commit**

```bash
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/browser_outapp.py
git status --short
git diff --cached --stat
```

Confirm the stat shows exactly these 2 files, then:

```bash
git commit -m "$(cat <<'EOF'
outapp-ticket ①: independent create step results (TC-01/02/03/04/07/12)

_do_create() (browser_outapp.py) now records 5 real checkpoints
(login/navigate/fill/submit_api/open_hash_link) as it reaches them,
returned as "checkpoints". The route wraps this into a "steps" dict:
TC-01/02/03 (5 create rows) get one key per checkpoint; TC-04/07/12
(1 create row) get a single "create" key with all 5 checkpoints
joined into one string (TC-04 also prepends its account-lock status).

TC-01's REGRESSION_CASES entry also drops 1 stale test_steps row
("Tìm lại ticket vừa tạo trong danh sách... bấm icon Copy") that no
longer matches real behavior — create_ticket() has read ticket_id/
hash_link directly off the create API response for a while now, with
no table lookup step. TC-01 goes from 6 create rows to 5, matching
TC-02/03's already-accurate shape.

Live-verified: POST /features/outapp-ticket/regression/TC-01/create
returns steps.login/navigate/fill/submit_api/open_hash_link with
distinct actual text.
EOF
)"
```

---

### Task 2: `_outapp_submit_steps()` + route wiring + REGRESSION_CASES `submit` keys

**Files:**
- Modify: `apps/ce_workflow_agent/app.py` — add `_outapp_stage_text()`, `_outapp_stage_ok()`,
  `_outapp_submit_steps()` before `outapp_regression_submit_documents()` (currently at line
  5326), modify that route, and modify `REGRESSION_CASES["outapp-ticket"]`'s TC-01/TC-02/TC-03/
  TC-04/TC-07/TC-12 `test_steps` (the `submit`-keyed entries only).

**Interfaces:**
- Consumes: nothing from Task 1 — this task only reads `bosvc.submit_documents()`'s existing
  return shape (`{"stages": [...], "final_status", "search_error", "all_uploads_ok", "passed"}`,
  unchanged, already in the codebase). `stages[i] = {"stage", "slots_found", "slots_set",
  "uploads": [{"label", "ok", "detail"}, ...]}`.
- Produces: `_outapp_submit_steps(tc_id, result) -> dict` — same `(tc_id, result)` signature
  convention as Task 1's `_outapp_create_steps`. Task 3 does not depend on this function.

- [ ] **Step 1: Add `_outapp_stage_text()`, `_outapp_stage_ok()`, `_outapp_submit_steps()` helpers**

Find this exact line in `app.py`:

```python
@app.post("/features/outapp-ticket/regression/{tc_id}/submit-documents")
```

Add these 3 functions immediately BEFORE it:

```python
def _outapp_stage_text(stage):
    uploads = stage.get("uploads") or []
    detail = ", ".join(f"{'✅' if u.get('ok') else '❌'} {u.get('label')}" for u in uploads)
    return (
        f"{stage.get('stage')}: {stage.get('slots_set')}/{stage.get('slots_found')} ảnh set — "
        f"{detail}"
    )


def _outapp_stage_ok(stage):
    uploads = stage.get("uploads") or []
    return bool(uploads) and all(u.get("ok") for u in uploads)


# Số stage THẬT ổn định đã quan sát được cho TC-01/02 (2: "Xác minh nguồn gốc số dư Ví" rồi
# CCCD/chân dung) và TC-03 (1: không có bước "Xác minh nguồn gốc", vào thẳng 4 ảnh) — nhưng số
# giai đoạn nói chung KHÔNG cố định (phụ thuộc điều kiện thật của user), nên nếu số stage thật
# khác kỳ vọng này, _outapp_submit_steps() tự rơi về nhánh gộp 1 key thay vì cố ép vào
# submit_1/submit_2/submit_final và lỗi index.
_OUTAPP_SUBMIT_EXPECTED_STAGES = {"TC-01": 2, "TC-02": 2, "TC-03": 1}


def _outapp_submit_steps(tc_id, result):
    stages = result.get("stages") or []
    final_status = result.get("final_status")
    search_error = result.get("search_error")
    final_actual = (
        f"Lỗi khi tìm lại ticket để verify status cuối: {search_error}" if search_error
        else f"Ticket chuyển status: {final_status}"
    )
    final_ok = bool(final_status) and not search_error

    expected_n = _OUTAPP_SUBMIT_EXPECTED_STAGES.get(tc_id)
    if expected_n is not None and len(stages) == expected_n:
        steps = {
            f"submit_{i + 1}": {
                "status": "pass" if _outapp_stage_ok(stages[i]) else "fail",
                "actual": _outapp_stage_text(stages[i]),
            }
            for i in range(expected_n)
        }
        steps["submit_final"] = {"status": "pass" if final_ok else "fail", "actual": final_actual}
        return steps

    combined = "; ".join(_outapp_stage_text(s) for s in stages) + f" | {final_actual}"
    all_ok = all(_outapp_stage_ok(s) for s in stages) and final_ok
    return {"submit": {"status": "pass" if all_ok else "fail", "actual": combined}}
```

- [ ] **Step 2: Wire the helper into `outapp_regression_submit_documents()`**

Find this exact block in `app.py`:

```python
    test_user_id = _require_test_user_id()
    try:
        return await bosvc.submit_documents(ticket_id, user_id=test_user_id,
                                             bank_source_label=cfg["bank_source_label"],
                                             extra_fields=cfg.get("extra_fields"),
                                             bank_binding_evidence_choice=cfg.get("bank_binding_evidence_choice", "Có"))
    except bosvc.BrowserOutAppError as e:
        raise HTTPException(status_code=400, detail=str(e))
```

Replace with:

```python
    test_user_id = _require_test_user_id()
    try:
        result = await bosvc.submit_documents(ticket_id, user_id=test_user_id,
                                               bank_source_label=cfg["bank_source_label"],
                                               extra_fields=cfg.get("extra_fields"),
                                               bank_binding_evidence_choice=cfg.get("bank_binding_evidence_choice", "Có"))
    except bosvc.BrowserOutAppError as e:
        raise HTTPException(status_code=400, detail=str(e))
    result["steps"] = _outapp_submit_steps(tc_id, result)
    return result
```

- [ ] **Step 3: Update TC-01's `submit` keys (3 rows → `submit_1`/`submit_2`/`submit_final`)**

Find this exact block in `app.py` (the 3 `test_steps` entries keyed `"submit"` under TC-01, right
after the 5 `create`-keyed entries from Task 1):

```python
                {
                    "step": "Mục 'Xác minh nguồn gốc số dư Ví': chọn 1 nguồn (Lịch sử giao dịch "
                            "ngân hàng) rồi upload 2 ảnh — dùng ảnh test thật tại "
                            "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)",
                    "expected": "Upload thành công, gọi POST .../api/outapp-ticket/upload-file, "
                                "verify qua network response (return_code == 1)",
                    "actual": "2/2 ảnh upload SUCCESS, verify qua network response thật (API chỉ "
                              "gửi request lúc bấm 'Tiếp tục' của cả mục, không phải ngay sau mỗi ảnh)",
                    "status": "pass",
                    "key": "submit",
                },
                {
                    "step": "Bấm 'Tiếp tục' → hiện thêm mục 'Cung cấp đầy đủ hình ảnh': 2 mặt "
                            "CCCD/VNEID + 1 ảnh chân dung rõ mặt cầm giấy tờ tuỳ thân (3 ảnh) — "
                            "dùng chung ảnh test tại ~/Downloads/bank_64.jpg cho cả 3 ô",
                    "expected": "Hiện đúng 3 ô upload (2 mặt CCCD + 1 chân dung), upload verify "
                                "qua network response",
                    "actual": "Hiện đúng 3 ô, cả 3 ảnh upload SUCCESS — ảnh bank_64.jpg dùng chung "
                              "cho cả CCCD/chân dung vẫn được hệ thống chấp nhận",
                    "status": "pass",
                    "key": "submit",
                },
                {
                    "step": "Bấm 'Tiếp tục' lần 2 (submit cuối)",
                    "expected": "Ticket chuyển sang status 'Chờ xử lý'",
                    "actual": "Ticket chuyển đúng sang 'Chờ xử lý' (verify qua tìm lại ticket theo "
                              "ticket_id trên CS Tool)",
                    "status": "pass",
                    "key": "submit",
                },
```

Replace with (only the 3 `"key"` lines change, to `submit_1`/`submit_2`/`submit_final`):

```python
                {
                    "step": "Mục 'Xác minh nguồn gốc số dư Ví': chọn 1 nguồn (Lịch sử giao dịch "
                            "ngân hàng) rồi upload 2 ảnh — dùng ảnh test thật tại "
                            "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)",
                    "expected": "Upload thành công, gọi POST .../api/outapp-ticket/upload-file, "
                                "verify qua network response (return_code == 1)",
                    "actual": "2/2 ảnh upload SUCCESS, verify qua network response thật (API chỉ "
                              "gửi request lúc bấm 'Tiếp tục' của cả mục, không phải ngay sau mỗi ảnh)",
                    "status": "pass",
                    "key": "submit_1",
                },
                {
                    "step": "Bấm 'Tiếp tục' → hiện thêm mục 'Cung cấp đầy đủ hình ảnh': 2 mặt "
                            "CCCD/VNEID + 1 ảnh chân dung rõ mặt cầm giấy tờ tuỳ thân (3 ảnh) — "
                            "dùng chung ảnh test tại ~/Downloads/bank_64.jpg cho cả 3 ô",
                    "expected": "Hiện đúng 3 ô upload (2 mặt CCCD + 1 chân dung), upload verify "
                                "qua network response",
                    "actual": "Hiện đúng 3 ô, cả 3 ảnh upload SUCCESS — ảnh bank_64.jpg dùng chung "
                              "cho cả CCCD/chân dung vẫn được hệ thống chấp nhận",
                    "status": "pass",
                    "key": "submit_2",
                },
                {
                    "step": "Bấm 'Tiếp tục' lần 2 (submit cuối)",
                    "expected": "Ticket chuyển sang status 'Chờ xử lý'",
                    "actual": "Ticket chuyển đúng sang 'Chờ xử lý' (verify qua tìm lại ticket theo "
                              "ticket_id trên CS Tool)",
                    "status": "pass",
                    "key": "submit_final",
                },
```

- [ ] **Step 4: Update TC-02's `submit` keys (3 rows → `submit_1`/`submit_2`/`submit_final`)**

Find this exact block in `app.py`:

```python
                {
                    "step": "Mục 'Xác minh nguồn gốc số dư Ví': chọn 1 nguồn (Lịch sử giao dịch ngân "
                            "hàng) rồi upload 2 ảnh — dùng ảnh test thật tại ~/Downloads/bank_64.jpg",
                    "expected": "Upload thành công, verify qua network response upload-file (return_code == 1)",
                    "actual": "2/2 ảnh upload SUCCESS, verify qua network response thật",
                    "status": "pass",
                    "key": "submit",
                },
                {
                    "step": "Bấm 'Tiếp tục' → hiện thêm mục CCCD/VNEID 2 mặt + 1 ảnh chân dung (3 ảnh) "
                            "— dùng chung ảnh test cho cả 3 ô",
                    "expected": "Hiện đúng 3 ô upload, cả 3 ảnh verify qua network response thành công",
                    "actual": "Hiện đúng 3 ô, cả 3 ảnh upload SUCCESS — cấu trúc 2+3 ảnh giống hệt TC-01",
                    "status": "pass",
                    "key": "submit",
                },
                {
                    "step": "Bấm 'Tiếp tục' lần 2 (submit cuối)",
                    "expected": "Ticket chuyển sang status 'Chờ xử lý'",
                    "actual": "Ticket chuyển đúng sang 'Chờ xử lý'",
                    "status": "pass",
                    "key": "submit",
                },
```

Replace with (only the 3 `"key"` lines change, to `submit_1`/`submit_2`/`submit_final`):

```python
                {
                    "step": "Mục 'Xác minh nguồn gốc số dư Ví': chọn 1 nguồn (Lịch sử giao dịch ngân "
                            "hàng) rồi upload 2 ảnh — dùng ảnh test thật tại ~/Downloads/bank_64.jpg",
                    "expected": "Upload thành công, verify qua network response upload-file (return_code == 1)",
                    "actual": "2/2 ảnh upload SUCCESS, verify qua network response thật",
                    "status": "pass",
                    "key": "submit_1",
                },
                {
                    "step": "Bấm 'Tiếp tục' → hiện thêm mục CCCD/VNEID 2 mặt + 1 ảnh chân dung (3 ảnh) "
                            "— dùng chung ảnh test cho cả 3 ô",
                    "expected": "Hiện đúng 3 ô upload, cả 3 ảnh verify qua network response thành công",
                    "actual": "Hiện đúng 3 ô, cả 3 ảnh upload SUCCESS — cấu trúc 2+3 ảnh giống hệt TC-01",
                    "status": "pass",
                    "key": "submit_2",
                },
                {
                    "step": "Bấm 'Tiếp tục' lần 2 (submit cuối)",
                    "expected": "Ticket chuyển sang status 'Chờ xử lý'",
                    "actual": "Ticket chuyển đúng sang 'Chờ xử lý'",
                    "status": "pass",
                    "key": "submit_final",
                },
```

- [ ] **Step 5: Update TC-03's `submit` keys (2 rows → `submit_1`/`submit_final`)**

Find this exact block in `app.py`:

```python
                {
                    "step": "Mục 'Cung cấp đầy đủ các hình ảnh': điền SĐT cần đăng ký Zalopay + upload "
                            "4 ảnh (2 mặt CCCD/VNEID, 1 chân dung, 1 ảnh SIM/thuê bao nhà mạng) — "
                            "KHÔNG có bước chọn nguồn số dư như TC-01/02",
                    "expected": "Điền SĐT + upload 4 ảnh thành công, verify qua network response "
                                "upload-file (return_code == 1)",
                    "actual": "4/4 ảnh upload SUCCESS, verify qua network response thật — chỉ 1 giai "
                              "đoạn duy nhất (khác cấu trúc 2 giai đoạn của TC-01/02)",
                    "status": "pass",
                    "key": "submit",
                },
                {
                    "step": "Bấm 'Tiếp tục' (submit cuối)",
                    "expected": "Ticket chuyển sang status 'Chờ xử lý'",
                    "actual": "Ticket chuyển đúng sang 'Chờ xử lý'",
                    "status": "pass",
                    "key": "submit",
                },
```

Replace with (only the 2 `"key"` lines change, to `submit_1`/`submit_final`):

```python
                {
                    "step": "Mục 'Cung cấp đầy đủ các hình ảnh': điền SĐT cần đăng ký Zalopay + upload "
                            "4 ảnh (2 mặt CCCD/VNEID, 1 chân dung, 1 ảnh SIM/thuê bao nhà mạng) — "
                            "KHÔNG có bước chọn nguồn số dư như TC-01/02",
                    "expected": "Điền SĐT + upload 4 ảnh thành công, verify qua network response "
                                "upload-file (return_code == 1)",
                    "actual": "4/4 ảnh upload SUCCESS, verify qua network response thật — chỉ 1 giai "
                              "đoạn duy nhất (khác cấu trúc 2 giai đoạn của TC-01/02)",
                    "status": "pass",
                    "key": "submit_1",
                },
                {
                    "step": "Bấm 'Tiếp tục' (submit cuối)",
                    "expected": "Ticket chuyển sang status 'Chờ xử lý'",
                    "actual": "Ticket chuyển đúng sang 'Chờ xử lý'",
                    "status": "pass",
                    "key": "submit_final",
                },
```

- [ ] **Step 6: Verify TC-04's, TC-07's, and TC-12's `submit` keys are already `"submit"` (no edit needed)**

All 3 have exactly 1 `test_steps` row keyed `"submit"` — `_outapp_submit_steps()` routes these
through the combined-text fallback branch (since `_OUTAPP_SUBMIT_EXPECTED_STAGES.get(tc_id)` is
`None` for all 3). Confirm by reading `app.py` around `"id": "TC-04"`, `"id": "TC-07"`, and
`"id": "TC-12"` — no text edit needed if the key is already `"submit"`.

- [ ] **Step 7: Run the automated checks**

Run: `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients && .venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py' && git diff --check`
Expected: all silent/passing.

- [ ] **Step 8: Live-verify the `submit-documents` route's JSON shape**

This route needs an existing `ticket_id` from button ①, so it can't be tested standalone without
first calling create. Reuse the server already running from Task 1 (or restart it):

```bash
lsof -ti:8800 | xargs -r kill; sleep 1
cd /Users/lap15188/Documents/ai-suport
nohup .venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent > /tmp/uvicorn_outapp.log 2>&1 &
disown
sleep 3
WEB_USER=$(grep '^WEB_USER=' .env | cut -d= -f2-)
WEB_PASSWORD=$(grep '^WEB_PASSWORD=' .env | cut -d= -f2-)
curl -s -c /tmp/cookies_outapp.txt -X POST http://127.0.0.1:8800/login -d "username=$WEB_USER" -d "password=$WEB_PASSWORD" -o /dev/null -w "login: %{http_code}\n"
curl -s -b /tmp/cookies_outapp.txt -X POST http://127.0.0.1:8800/features/outapp-ticket/regression/TC-01/create -d "mode=browser" -o /tmp/outapp_tc01_create.json -w "TC-01 create: %{http_code}\n" --max-time 120
TICKET_ID=$(python3 -c "import json; print(json.load(open('/tmp/outapp_tc01_create.json'))['ticket_id'])")
curl -s -b /tmp/cookies_outapp.txt -X POST http://127.0.0.1:8800/features/outapp-ticket/regression/TC-01/submit-documents -d "ticket_id=$TICKET_ID&mode=browser" -o /tmp/outapp_tc01_submit.json -w "TC-01 submit: %{http_code}\n" --max-time 180
cat /tmp/outapp_tc01_submit.json
```

Expected: `200`, JSON has `"steps"` with keys `submit_1`/`submit_2`/`submit_final` (or, if the
real run happened to produce a different stage count than 2, a single `submit` key — either is
acceptable, but note in your report which one happened), each `"actual"` distinct and non-empty.

- [ ] **Step 9: Commit**

```bash
git add apps/ce_workflow_agent/app.py
git status --short
git diff --cached --stat
```

Confirm the stat shows exactly this 1 file, then:

```bash
git commit -m "$(cat <<'EOF'
outapp-ticket ②: independent submit-documents step results (TC-01/02/03/04/07/12)

submit_documents() already returns per-image/per-stage detail via
"stages" (unchanged) — this only reshapes it into a "steps" dict.
TC-01/02 (3 submit rows, 2 real stages) get submit_1/submit_2/
submit_final; TC-03 (2 rows, 1 real stage) gets submit_1/submit_final;
TC-04/07/12 (1 row) get a single "submit" key with every stage +
the final status check joined into one string. If a real run ever
produces a different stage count than the 2/2/1 historically observed
for TC-01/02/03, the helper falls back to the same single-key shape
rather than indexing out of range.

Live-verified: POST .../TC-01/submit-documents returns steps.submit_1/
submit_2/submit_final with distinct actual text.
EOF
)"
```

---

### Task 3: `_outapp_approve_steps()` + route wiring + REGRESSION_CASES `approve` keys

**Files:**
- Modify: `apps/ce_workflow_agent/app.py` — add `_outapp_approve_steps()` before
  `outapp_regression_check_and_approve()` (currently at line 5344), modify that route, and modify
  `REGRESSION_CASES["outapp-ticket"]`'s TC-01/TC-02/TC-03/TC-04/TC-07/TC-12 `test_steps` (the
  `approve`-keyed entries only).

**Interfaces:**
- Consumes: nothing from Tasks 1/2 — reads `bosvc.approve_ticket()`'s existing return shape
  (`{"status","passed","detail","verified_before_approve": {"request_type","status_before",
  "has_documents"}, "comment_posted"}`, unchanged) plus the route's own `result["restore_warning"]`
  (set earlier in the same route for TC-04, unchanged).
- Produces: `_outapp_approve_steps(tc_id, result) -> dict` — same signature convention as Tasks
  1/2's helpers.

- [ ] **Step 1: Add `_outapp_approve_steps()` helper**

Find this exact line in `app.py`:

```python
@app.post("/features/outapp-ticket/regression/{tc_id}/check-and-approve")
```

Add this function immediately BEFORE it:

```python
def _outapp_approve_steps(tc_id, result):
    vba = result.get("verified_before_approve") or {}
    verify_actual = (
        f"Loại yêu cầu: {vba.get('request_type')}, Trạng thái trước duyệt: {vba.get('status_before')}, "
        f"có chứng từ: {vba.get('has_documents')}, bình luận đã lưu: {result.get('comment_posted')}"
    )
    verify_ok = bool(vba) and bool(result.get("comment_posted"))
    final_actual = f"Trạng thái sau khi duyệt: {result.get('status')}"
    if result.get("restore_warning"):
        final_actual += f" | {result['restore_warning']}"
    final_ok = bool(result.get("passed"))

    if tc_id == "TC-07":
        return {"approve": {
            "status": "pass" if verify_ok and final_ok else "fail",
            "actual": f"{verify_actual} | {final_actual}",
        }}
    return {
        "verify": {"status": "pass" if verify_ok else "fail", "actual": verify_actual},
        "final": {"status": "pass" if final_ok else "fail", "actual": final_actual},
    }
```

- [ ] **Step 2: Wire the helper into `outapp_regression_check_and_approve()`**

Find this exact block in `app.py` (the tail of the function, mode="browser" branch — AFTER the
`if mode == "api": ... return {...}` block earlier in the same function, which stays untouched):

```python
    if approve_error is not None:
        detail = approve_error if not unlock_warning else f"{approve_error} | {unlock_warning}"
        raise HTTPException(status_code=400, detail=detail)
    if unlock_warning:
        result["restore_warning"] = unlock_warning
    return result
```

Replace with:

```python
    if approve_error is not None:
        detail = approve_error if not unlock_warning else f"{approve_error} | {unlock_warning}"
        raise HTTPException(status_code=400, detail=detail)
    if unlock_warning:
        result["restore_warning"] = unlock_warning
    result["steps"] = _outapp_approve_steps(tc_id, result)
    return result
```

- [ ] **Step 3: Update TC-01's `approve` keys (2 rows → `verify`/`final`)**

Find this exact block in `app.py`:

```python
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' trên dòng ticket (mở tab chi tiết riêng) → "
                            "bấm 'Chấp thuận' → xác nhận 'Đồng ý' ở dialog",
                    "expected": "Xử lý thành công, không báo lỗi",
                    "actual": "Toast 'Thành công', lịch sử ticket ghi nhận UPDATE_STATUS → "
                              "RS_APPROVED",
                    "status": "pass",
                    "key": "approve",
                },
                {
                    "step": "Kiểm tra ticket chuyển sang status 'Hoàn thành' và user nhận được ZMS qua SĐT",
                    "expected": "Status 'Hoàn thành', ZMS gửi đúng cho user qua SĐT",
                    "actual": "Trạng thái trên trang chi tiết ticket hiện đúng 'Hoàn thành'. Chưa "
                              "verify được phần ZMS (không có quyền truy cập SMS thật của SĐT test).",
                    "status": "pass",
                    "key": "approve",
                },
            ],
            # Case duy nhất gọi API thật (owl-out-app-ticket-core) thay vì demo Math.random() —
            # xem browser_outapp.py/service_outapp.py.
            "automated": True,
        },
        {
            "id": "TC-02",
```

Replace with (only the 2 `"key"` lines change, to `verify`/`final`):

```python
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' trên dòng ticket (mở tab chi tiết riêng) → "
                            "bấm 'Chấp thuận' → xác nhận 'Đồng ý' ở dialog",
                    "expected": "Xử lý thành công, không báo lỗi",
                    "actual": "Toast 'Thành công', lịch sử ticket ghi nhận UPDATE_STATUS → "
                              "RS_APPROVED",
                    "status": "pass",
                    "key": "verify",
                },
                {
                    "step": "Kiểm tra ticket chuyển sang status 'Hoàn thành' và user nhận được ZMS qua SĐT",
                    "expected": "Status 'Hoàn thành', ZMS gửi đúng cho user qua SĐT",
                    "actual": "Trạng thái trên trang chi tiết ticket hiện đúng 'Hoàn thành'. Chưa "
                              "verify được phần ZMS (không có quyền truy cập SMS thật của SĐT test).",
                    "status": "pass",
                    "key": "final",
                },
            ],
            # Case duy nhất gọi API thật (owl-out-app-ticket-core) thay vì demo Math.random() —
            # xem browser_outapp.py/service_outapp.py.
            "automated": True,
        },
        {
            "id": "TC-02",
```

- [ ] **Step 4: Update TC-02's `approve` keys (2 rows → `verify`/`final`)**

Find this exact block in `app.py`:

```python
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' trên dòng ticket (mở tab chi tiết riêng) → verify "
                            "Loại yêu cầu/Trạng thái/Chứng từ → bấm 'Chấp thuận' → xác nhận 'Đồng ý'",
                    "expected": "Verify đúng Loại yêu cầu 'Reset PIN', Trạng thái 'Chờ xử lý', có "
                                "chứng từ đã nộp — xử lý thành công",
                    "actual": "Verify khớp cả 3 điều kiện, bình luận 'Oke' lưu thành công qua API, "
                              "'Chấp thuận' + 'Đồng ý' xử lý không lỗi",
                    "status": "pass",
                    "key": "approve",
                },
                {
                    "step": "Kiểm tra ticket chuyển sang status 'Hoàn thành' (không gọi API riêng, "
                            "giống Xác minh chính chủ theo docs)",
                    "expected": "Status 'Hoàn thành'",
                    "actual": "Trạng thái trên trang chi tiết ticket hiện đúng 'Hoàn thành'",
                    "status": "pass",
                    "key": "approve",
                },
```

Replace with (only the 2 `"key"` lines change, to `verify`/`final`):

```python
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' trên dòng ticket (mở tab chi tiết riêng) → verify "
                            "Loại yêu cầu/Trạng thái/Chứng từ → bấm 'Chấp thuận' → xác nhận 'Đồng ý'",
                    "expected": "Verify đúng Loại yêu cầu 'Reset PIN', Trạng thái 'Chờ xử lý', có "
                                "chứng từ đã nộp — xử lý thành công",
                    "actual": "Verify khớp cả 3 điều kiện, bình luận 'Oke' lưu thành công qua API, "
                              "'Chấp thuận' + 'Đồng ý' xử lý không lỗi",
                    "status": "pass",
                    "key": "verify",
                },
                {
                    "step": "Kiểm tra ticket chuyển sang status 'Hoàn thành' (không gọi API riêng, "
                            "giống Xác minh chính chủ theo docs)",
                    "expected": "Status 'Hoàn thành'",
                    "actual": "Trạng thái trên trang chi tiết ticket hiện đúng 'Hoàn thành'",
                    "status": "pass",
                    "key": "final",
                },
```

- [ ] **Step 5: Update TC-03's `approve` keys (2 rows → `verify`/`final`)**

Find this exact block in `app.py`:

```python
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' trên dòng ticket (mở tab chi tiết riêng) → verify "
                            "Loại yêu cầu/Trạng thái/Chứng từ → bấm 'Chấp thuận' → xác nhận 'Đồng ý'",
                    "expected": "Verify đúng Loại yêu cầu 'Tái sử dụng số điện thoại', Trạng thái 'Chờ "
                                "xử lý', có chứng từ đã nộp — xử lý thành công",
                    "actual": "Verify khớp cả 3 điều kiện, bình luận 'Oke' lưu thành công qua API, "
                              "'Chấp thuận' + 'Đồng ý' xử lý không lỗi",
                    "status": "pass",
                    "key": "approve",
                },
                {
                    "step": "Kiểm tra ticket chuyển sang status 'Hoàn thành'",
                    "expected": "Status 'Hoàn thành'",
                    "actual": "Trạng thái trên trang chi tiết ticket hiện đúng 'Hoàn thành'",
                    "status": "pass",
                    "key": "approve",
                },
```

Replace with (only the 2 `"key"` lines change, to `verify`/`final`):

```python
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' trên dòng ticket (mở tab chi tiết riêng) → verify "
                            "Loại yêu cầu/Trạng thái/Chứng từ → bấm 'Chấp thuận' → xác nhận 'Đồng ý'",
                    "expected": "Verify đúng Loại yêu cầu 'Tái sử dụng số điện thoại', Trạng thái 'Chờ "
                                "xử lý', có chứng từ đã nộp — xử lý thành công",
                    "actual": "Verify khớp cả 3 điều kiện, bình luận 'Oke' lưu thành công qua API, "
                              "'Chấp thuận' + 'Đồng ý' xử lý không lỗi",
                    "status": "pass",
                    "key": "verify",
                },
                {
                    "step": "Kiểm tra ticket chuyển sang status 'Hoàn thành'",
                    "expected": "Status 'Hoàn thành'",
                    "actual": "Trạng thái trên trang chi tiết ticket hiện đúng 'Hoàn thành'",
                    "status": "pass",
                    "key": "final",
                },
```

- [ ] **Step 6: Update TC-04's `approve` keys (2 rows → `verify`/`final`)**

Find this exact block in `app.py`:

```python
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' → verify Loại yêu cầu/Trạng thái/Chứng từ → "
                            "bình luận 'Oke' → bấm 'Chấp thuận' → xác nhận 'Đồng ý' → tự mở lại yêu "
                            "cầu 'Mở khóa tài khoản' để trả account dùng chung về trạng thái hoạt động",
                    "expected": "Verify đúng cả 3 điều kiện, bình luận lưu thành công, xử lý duyệt "
                                "không lỗi, không có cảnh báo unlock thất bại",
                    "actual": "Verify khớp cả 3 điều kiện (Loại yêu cầu 'Mở khóa tài khoản', Trạng "
                              "thái 'Chờ xử lý', có chứng từ), bình luận 'Oke' lưu thành công qua "
                              "API, 'Chấp thuận' + 'Đồng ý' thành công — KHÔNG còn lỗi 'Unlock "
                              "account fail' như lần chạy trước (2026-07-30, trước khi có bước tự "
                              "khoá thật ở ①), không có restore_warning",
                    "status": "pass",
                    "key": "approve",
                },
                {
                    "step": "Kiểm tra ticket chuyển sang status 'Hoàn thành'",
                    "expected": "Status 'Hoàn thành'",
                    "actual": "Status 'Hoàn thành' — LẦN ĐẦU TIÊN toàn bộ TC-04 pass thật end-to-end",
                    "status": "pass",
                    "key": "approve",
                },
```

Replace with (only the 2 `"key"` lines change, to `verify`/`final`):

```python
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' → verify Loại yêu cầu/Trạng thái/Chứng từ → "
                            "bình luận 'Oke' → bấm 'Chấp thuận' → xác nhận 'Đồng ý' → tự mở lại yêu "
                            "cầu 'Mở khóa tài khoản' để trả account dùng chung về trạng thái hoạt động",
                    "expected": "Verify đúng cả 3 điều kiện, bình luận lưu thành công, xử lý duyệt "
                                "không lỗi, không có cảnh báo unlock thất bại",
                    "actual": "Verify khớp cả 3 điều kiện (Loại yêu cầu 'Mở khóa tài khoản', Trạng "
                              "thái 'Chờ xử lý', có chứng từ), bình luận 'Oke' lưu thành công qua "
                              "API, 'Chấp thuận' + 'Đồng ý' thành công — KHÔNG còn lỗi 'Unlock "
                              "account fail' như lần chạy trước (2026-07-30, trước khi có bước tự "
                              "khoá thật ở ①), không có restore_warning",
                    "status": "pass",
                    "key": "verify",
                },
                {
                    "step": "Kiểm tra ticket chuyển sang status 'Hoàn thành'",
                    "expected": "Status 'Hoàn thành'",
                    "actual": "Status 'Hoàn thành' — LẦN ĐẦU TIÊN toàn bộ TC-04 pass thật end-to-end",
                    "status": "pass",
                    "key": "final",
                },
```

- [ ] **Step 7: Update TC-12's `approve` keys (2 rows → `verify`/`final`)**

Find this exact block in `app.py`:

```python
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' → bấm 'Chấp thuận' → xác nhận 'Đồng ý'",
                    "expected": "Xử lý thành công, không báo lỗi",
                    "status": "pending",
                    "key": "approve",
                },
                {
                    "step": "Kiểm tra ticket chuyển sang status 'Hoàn thành'",
                    "expected": "Status 'Hoàn thành'",
                    "status": "pending",
                    "key": "approve",
                },
```

Replace with (only the 2 `"key"` lines change, to `verify`/`final`):

```python
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' → bấm 'Chấp thuận' → xác nhận 'Đồng ý'",
                    "expected": "Xử lý thành công, không báo lỗi",
                    "status": "pending",
                    "key": "verify",
                },
                {
                    "step": "Kiểm tra ticket chuyển sang status 'Hoàn thành'",
                    "expected": "Status 'Hoàn thành'",
                    "status": "pending",
                    "key": "final",
                },
```

- [ ] **Step 8: Verify TC-07's `approve` key is already `"approve"` (no edit needed)**

TC-07 has exactly 1 `test_steps` row keyed `"approve"` (`"step": "Bấm '③ Kiểm tra & Duyệt' → ..."`)
— `_outapp_approve_steps()` returns a single `"approve"` key specifically when `tc_id == "TC-07"`.
Confirm by reading `app.py` around `"id": "TC-07"` — no text edit needed.

- [ ] **Step 9: Run the automated checks**

Run: `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients && .venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py' && git diff --check`
Expected: all silent/passing.

- [ ] **Step 10: Live-verify the `check-and-approve` route's JSON shape**

Continuing from Task 2's Step 8 (same `TICKET_ID`, same server) — if the server was restarted or
the shell session lost `TICKET_ID`, redo Task 2 Step 8's create+submit calls first, then:

```bash
curl -s -b /tmp/cookies_outapp.txt -X POST http://127.0.0.1:8800/features/outapp-ticket/regression/TC-01/check-and-approve -d "ticket_id=$TICKET_ID&mode=browser" -o /tmp/outapp_tc01_approve.json -w "TC-01 approve: %{http_code}\n" --max-time 120
cat /tmp/outapp_tc01_approve.json
```

Expected: `200`, JSON has `"steps"` with keys `verify`/`final`, each `"actual"` distinct and
non-empty, `"passed": true`, final status `"Hoàn thành"`.

- [ ] **Step 11: Commit**

```bash
git add apps/ce_workflow_agent/app.py
git status --short
git diff --cached --stat
```

Confirm the stat shows exactly this 1 file, then:

```bash
git commit -m "$(cat <<'EOF'
outapp-ticket ③: independent check-and-approve step results (TC-01/02/03/04/07/12)

approve_ticket() already returns verified_before_approve (pre-approve
checks) and status/passed (post-approve) separately (unchanged) —
this only reshapes it into a "steps" dict. TC-01/02/03/04/12 (2
approve rows) get verify/final; TC-07 (1 row) gets a single "approve"
key with both joined. TC-04's restore_warning (set earlier in the
same route on unlock failure) is folded into the "final" step's
actual text when present.

Live-verified: POST .../TC-01/check-and-approve returns steps.verify/
final with distinct actual text.
EOF
)"
```

---

### Task 4: JS `data.steps` consumption in the 3 outapp-ticket button functions

**Files:**
- Modify: `apps/ce_workflow_agent/templates/feature_detail.html` — `outappCreateTicket()`,
  `outappSubmitDocuments()`, `outappCheckAndApprove()`.

**Interfaces:**
- Consumes: the `"steps"` dict shape Tasks 1-3 now attach to each route's `mode="browser"`
  response — `{key: {"status": "pass"|"fail", "actual": string}}`. Same shape
  `runSingleAutomatedCase()` already consumes elsewhere in this file via `setRowsByKey()`. Also
  consumes `setAllRows(id, status, actualText)` — an existing helper (added in an earlier,
  separate independent-steps round for `user-query`) that sets EVERY `<tr>` in a TC's step table
  regardless of `data-key`, already defined in this same file.
- Produces: nothing further tasks depend on — this is the last task.

**Important — why Step 4 below is required, not optional:** after Tasks 1-3, TC-01/TC-02/TC-03
no longer have ANY `test_steps` row with the literal key `'create'`, `'submit'`, or `'approve'`
(their rows were relabeled to `login`/`navigate`/`fill`/`submit_api`/`open_hash_link`,
`submit_1`/`submit_2`/`submit_final`, `verify`/`final`). The 3 functions below currently
hardcode `setRowsByKey(id, 'create'/'submit'/'approve', 'pending'/'fail', ...)` for the
before-fetch and error-catch cases (Steps 1-3 above only fix the success path). Left as-is,
those hardcoded calls would silently update ZERO rows for TC-01/02/03 specifically (querying a
`data-key` that no longer exists on any row of theirs) — the exact bug class already fixed once
for `user-query` via `setAllRows()`, just not yet applied here. TC-04/07/12 are NOT affected by
this specific gap (they kept single keys `create`/`submit`/`approve`), but fixing it uniformly
for all 6 TCs is simpler and safer than special-casing.

- [ ] **Step 1: Add `data.steps` branch to `outappCreateTicket()`**

Find this exact block in `templates/feature_detail.html`:

```js
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || ('HTTP ' + res.status));
      OUTAPP_TICKET_IDS[id] = data.ticket_id;
      saveMarkLink(id, data.detail_url ? '<a href="' + data.detail_url + '" target="_blank" rel="noopener">' + data.detail_url + '</a>' : '—');
      setRowsByKey(id, 'create', 'pass', '① Ticket ' + data.ticket_id + ' — status: ' + data.status);
      if (btn3) btn3.disabled = (mode === 'api');
      btn1.disabled = false; // cho phép bấm lại ① để chạy 1 vòng test mới (sẽ tạo thêm ticket thật mới)
      return true;
```

Replace with:

```js
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || ('HTTP ' + res.status));
      OUTAPP_TICKET_IDS[id] = data.ticket_id;
      saveMarkLink(id, data.detail_url ? '<a href="' + data.detail_url + '" target="_blank" rel="noopener">' + data.detail_url + '</a>' : '—');
      if (data.steps && typeof data.steps === 'object') {
        Object.entries(data.steps).forEach(([key, s]) => setRowsByKey(id, key, s.status, s.actual));
      } else {
        setRowsByKey(id, 'create', 'pass', '① Ticket ' + data.ticket_id + ' — status: ' + data.status);
      }
      if (btn3) btn3.disabled = (mode === 'api');
      btn1.disabled = false; // cho phép bấm lại ① để chạy 1 vòng test mới (sẽ tạo thêm ticket thật mới)
      return true;
```

- [ ] **Step 2: Add `data.steps` branch to `outappSubmitDocuments()`**

Find this exact block:

```js
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || ('HTTP ' + res.status));
      const allUploads = (data.stages || []).flatMap(s => s.uploads);
      const summary = allUploads.map(r => (r.ok ? '✅' : '❌') + ' ' + r.label).join('; ');
      setRowsByKey(id, 'submit', data.all_uploads_ok ? 'pass' : 'fail',
        '② ' + summary + ' — status cuối: ' + (data.final_status || '?'));
      btn2.disabled = false;
      btn3.disabled = false; // cho phép bấm lại ② nếu muốn submit lại chứng từ cho cùng ticket
      return !!data.passed;
```

Replace with:

```js
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || ('HTTP ' + res.status));
      if (data.steps && typeof data.steps === 'object') {
        Object.entries(data.steps).forEach(([key, s]) => setRowsByKey(id, key, s.status, s.actual));
      } else {
        const allUploads = (data.stages || []).flatMap(s => s.uploads);
        const summary = allUploads.map(r => (r.ok ? '✅' : '❌') + ' ' + r.label).join('; ');
        setRowsByKey(id, 'submit', data.all_uploads_ok ? 'pass' : 'fail',
          '② ' + summary + ' — status cuối: ' + (data.final_status || '?'));
      }
      btn2.disabled = false;
      btn3.disabled = false; // cho phép bấm lại ② nếu muốn submit lại chứng từ cho cùng ticket
      return !!data.passed;
```

- [ ] **Step 3: Add `data.steps` branch to `outappCheckAndApprove()`**

Find this exact block:

```js
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || ('HTTP ' + res.status));
      if (data.passed) {
        setRowsByKey(id, 'approve', 'pass', '③ ' + data.detail);
        btn2.disabled = false;
        return true;
      } else {
        setRowsByKey(id, 'approve', 'fail', '③ ' + data.detail);
        btn2.disabled = false;
        return false;
      }
```

Replace with:

```js
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || ('HTTP ' + res.status));
      if (data.steps && typeof data.steps === 'object') {
        Object.entries(data.steps).forEach(([key, s]) => setRowsByKey(id, key, s.status, s.actual));
        btn2.disabled = false;
        return !!data.passed;
      }
      if (data.passed) {
        setRowsByKey(id, 'approve', 'pass', '③ ' + data.detail);
        btn2.disabled = false;
        return true;
      } else {
        setRowsByKey(id, 'approve', 'fail', '③ ' + data.detail);
        btn2.disabled = false;
        return false;
      }
```

- [ ] **Step 4: Replace the hardcoded pending/catch broadcasts with `setAllRows()` in all 3 functions**

Find this exact line in `outappCreateTicket()`:

```js
    setRowsByKey(id, 'create', 'pending',
      mode === 'api' ? 'Đang gọi API tạo ticket...' : 'Đang mở browser & tạo ticket...');
```

Replace with:

```js
    setAllRows(id, 'pending',
      mode === 'api' ? 'Đang gọi API tạo ticket...' : 'Đang mở browser & tạo ticket...');
```

Find this exact line (the `catch` branch of the same function):

```js
      setRowsByKey(id, 'create', 'fail', '① Lỗi: ' + e.message);
```

Replace with:

```js
      setAllRows(id, 'fail', '① Lỗi: ' + e.message);
```

Find this exact line in `outappSubmitDocuments()` (the early-return guard when no ticket exists
yet):

```js
    if (!OUTAPP_TICKET_IDS[id]) { setRowsByKey(id, 'submit', 'pending', 'Chưa có ticket — bấm nút ① trước.'); return false; }
```

Replace with:

```js
    if (!OUTAPP_TICKET_IDS[id]) { setAllRows(id, 'pending', 'Chưa có ticket — bấm nút ① trước.'); return false; }
```

Find this exact line (the pending-before-fetch line of the same function):

```js
    setRowsByKey(id, 'submit', 'pending', 'Đang submit chứng từ (upload ảnh + verify)...');
```

Replace with:

```js
    setAllRows(id, 'pending', 'Đang submit chứng từ (upload ảnh + verify)...');
```

Find this exact line (the `catch` branch of the same function):

```js
      setRowsByKey(id, 'submit', 'fail', '② Lỗi: ' + e.message);
```

Replace with:

```js
      setAllRows(id, 'fail', '② Lỗi: ' + e.message);
```

Find this exact line in `outappCheckAndApprove()` (the early-return guard when no ticket exists):

```js
    if (!ticketId) { setRowsByKey(id, 'approve', 'pending', 'Chưa có ticket — bấm nút ① trước.'); return false; }
```

Replace with:

```js
    if (!ticketId) { setAllRows(id, 'pending', 'Chưa có ticket — bấm nút ① trước.'); return false; }
```

Find this exact line (the pending-before-fetch line of the same function):

```js
    setRowsByKey(id, 'approve', 'pending', 'Đang kiểm tra & duyệt...');
```

Replace with:

```js
    setAllRows(id, 'pending', 'Đang kiểm tra & duyệt...');
```

Find this exact line (the `catch` branch of the same function):

```js
      setRowsByKey(id, 'approve', 'fail', '③ Lỗi: ' + e.message);
```

Replace with:

```js
      setAllRows(id, 'fail', '③ Lỗi: ' + e.message);
```

Do NOT touch the `data.passed`/`else` branch inside `outappCheckAndApprove()`'s try block (the
`setRowsByKey(id, 'approve', 'pass'/'fail', '③ ' + data.detail)` calls added/kept in Step 3 above)
— those 2 lines are the `data.steps`-absent fallback for TC-04/07/12 (which still use a single
literal key), and must stay as `setRowsByKey(id, 'approve', ...)`, not `setAllRows()`.

- [ ] **Step 5: Run the automated checks**

Run: `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients && .venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py' && git diff --check`
Expected: all silent/passing (this task doesn't touch any `.py` file, but re-running confirms
nothing else broke).

- [ ] **Step 6: Commit**

```bash
git add apps/ce_workflow_agent/templates/feature_detail.html
git status --short
git diff --cached --stat
```

Confirm the stat shows exactly this 1 file, then:

```bash
git commit -m "$(cat <<'EOF'
outapp-ticket JS: consume "steps" dict in ①②③ button handlers

outappCreateTicket()/outappSubmitDocuments()/outappCheckAndApprove()
now check for data.steps (set by Tasks 1-3's route changes) and, if
present, dispatch each key to setRowsByKey() individually — same
pattern runSingleAutomatedCase() already uses for other features.
Falls back to the old single-string broadcast when data.steps is
absent (mode=api, or any unexpected response shape), so api mode is
fully unaffected.

Also replaced the hardcoded setRowsByKey(id, 'create'/'submit'/
'approve', 'pending'/'fail', ...) broadcasts with setAllRows() in all
3 functions: after Tasks 1-3, TC-01/02/03 no longer have any row keyed
literally 'create'/'submit'/'approve', so those hardcoded calls would
silently update zero rows for them otherwise — same bug class already
fixed once for user-query, just not yet applied here.
EOF
)"
```

---

## Final check (after all 4 tasks)

- [ ] Run the full suite one more time: `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients && .venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py' && git diff --check`
- [ ] Live-verify the full ①②③ sequence, in order, for TC-01, TC-02, TC-03, TC-07, TC-12 (in
  any order among themselves), and run **TC-04 LAST** (it locks/unlocks
  `OUTAPP_TICKET_TEST_USER_ID`, shared by every other TC — running it earlier risks failing the
  other TCs mid-sequence):

```bash
lsof -ti:8800 | xargs -r kill; sleep 1
cd /Users/lap15188/Documents/ai-suport
nohup .venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent > /tmp/uvicorn_outapp_final.log 2>&1 &
disown
sleep 3
WEB_USER=$(grep '^WEB_USER=' .env | cut -d= -f2-)
WEB_PASSWORD=$(grep '^WEB_PASSWORD=' .env | cut -d= -f2-)
curl -s -c /tmp/cookies_outapp_final.txt -X POST http://127.0.0.1:8800/login -d "username=$WEB_USER" -d "password=$WEB_PASSWORD" -o /dev/null -w "login: %{http_code}\n"

for TC in TC-01 TC-02 TC-03 TC-07 TC-12 TC-04; do
  echo "=== $TC ==="
  curl -s -b /tmp/cookies_outapp_final.txt -X POST http://127.0.0.1:8800/features/outapp-ticket/regression/$TC/create -d "mode=browser" -o /tmp/outapp_final_${TC}_create.json -w "$TC create: %{http_code}\n" --max-time 120
  TID=$(python3 -c "import json; print(json.load(open('/tmp/outapp_final_${TC}_create.json'))['ticket_id'])")
  cat /tmp/outapp_final_${TC}_create.json
  curl -s -b /tmp/cookies_outapp_final.txt -X POST http://127.0.0.1:8800/features/outapp-ticket/regression/$TC/submit-documents -d "ticket_id=$TID&mode=browser" -o /tmp/outapp_final_${TC}_submit.json -w "$TC submit: %{http_code}\n" --max-time 180
  cat /tmp/outapp_final_${TC}_submit.json
  curl -s -b /tmp/cookies_outapp_final.txt -X POST http://127.0.0.1:8800/features/outapp-ticket/regression/$TC/check-and-approve -d "ticket_id=$TID&mode=browser" -o /tmp/outapp_final_${TC}_approve.json -w "$TC approve: %{http_code}\n" --max-time 120
  cat /tmp/outapp_final_${TC}_approve.json
done
```

For each TC, confirm every one of the 3 responses has a `"steps"` dict whose entries show
genuinely different `"actual"` text from each other (not the same string repeated) — this is the
final proof the original bug is fixed.
- [ ] Open `/features/outapp-ticket?tab=regression` in a real browser, run "▶ Run all" on TC-01
  (or any of the 6 in scope), and visually confirm all 3 buttons' rows show distinct Actual
  Result text after each completes.
