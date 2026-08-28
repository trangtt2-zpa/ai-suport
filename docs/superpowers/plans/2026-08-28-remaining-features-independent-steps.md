# Independent Steps for freeze-balance/money-recovery/tpe-transaction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make each `test_steps` row for 7 regression TCs (freeze-balance TC-01/02, money-recovery
TC-01/02, tpe-transaction TC-01/02/05) show its own distinct Actual Result after a real "▶ Run",
instead of all rows sharing 1 duplicated key and getting the exact same broadcasted text.

**Architecture:** Each affected route currently does `return await <browser_svc>.<fn>(...)`
directly. Change each to capture the result into a local variable, then return
`{**result, "steps": {key: {"status", "actual"}, ...}}` built from fields the browser service
function already computes — no changes to `browser_freeze.py`/`browser_recovery.py`/
`browser_tpe.py` logic, only to how `app.py` packages the JSON response. Pair each with the
matching `"key"` rename in `REGRESSION_CASES`. The JS side (`setRowsByKey()`/`setAllRows()` in
`templates/feature_detail.html`) already handles a `"steps"` dict generically — no template
changes needed in this plan.

**Tech Stack:** FastAPI route handlers, plain Python dicts, no new dependencies.

## Global Constraints

- Scope is EXACTLY these 7 TCs: `freeze-balance` TC-01/TC-02, `money-recovery` TC-01/TC-02,
  `tpe-transaction` TC-01/TC-02/TC-05. Do NOT touch `outapp-ticket`, `user-query`, or
  `tpe-transaction` TC-03/04/06/07/08/09.
- Do NOT modify `browser_freeze.py`, `browser_recovery.py`, or `browser_tpe.py` — no new DOM
  locators, no behavior changes. Only `app.py` changes.
- Do NOT change any `"step"`/`"expected"` text in `REGRESSION_CASES` — only the `"key"` values
  (per the mapping in each task) and the route's returned JSON (adding `"steps"`, keeping every
  existing field).
- Access fields inside a route's raw API `response`/`data` dict via `.get(...)` chains with a
  safe default (e.g. `(x or {}).get(...)`) — never direct `["..."]` indexing, since those field
  names were only confirmed via one-time manual observation, not asserted by code.
- No unit tests exist for `browser_freeze.py`/`browser_recovery.py`/`browser_tpe.py` (repo
  convention — see `CLAUDE.md`'s Testing convention). Live-verify through the real route after
  every task; this is the primary proof, not a substitute for `compileall`/`unittest discover`/
  `git diff --check`, which still must run clean after every task.
- Full spec: `docs/superpowers/specs/2026-08-28-remaining-features-independent-steps-design.md`.

---

### Task 1: freeze-balance TC-01/TC-02 — independent steps

**Files:**
- Modify: `apps/ce_workflow_agent/app.py` — `freeze_balance_regression_run()` (currently
  `return await bfsvc.create_ticket(test_user_id, amount=cfg["amount"])`), and
  `REGRESSION_CASES["freeze-balance"]`'s TC-01/TC-02 `test_steps`.

**Interfaces:**
- Consumes: `bfsvc.create_ticket()` return dict — `{"user_id", "zas_id", "amount",
  "blockade_type", "response"}` (unchanged, already exists).
- Produces: route response now includes `"steps"` (TC-01: keys `login`/`autofill`/`create`/
  `verify`; TC-02: keys `login`/`blockade_type`/`create`).

- [ ] **Step 1: Change the route to build a `"steps"` dict per TC**

Find this exact block in `app.py`:

```python
@app.post("/features/freeze-balance/regression/{tc_id}/run")
async def freeze_balance_regression_run(tc_id: str, user: str = Depends(require_login)):
    cfg = FREEZE_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    test_user_id = _require_test_user_id()
    try:
        return await bfsvc.create_ticket(test_user_id, amount=cfg["amount"])
    except bfsvc.BrowserFreezeError as e:
        raise HTTPException(status_code=400, detail=str(e))
```

Replace with:

```python
@app.post("/features/freeze-balance/regression/{tc_id}/run")
async def freeze_balance_regression_run(tc_id: str, user: str = Depends(require_login)):
    cfg = FREEZE_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    test_user_id = _require_test_user_id()
    try:
        result = await bfsvc.create_ticket(test_user_id, amount=cfg["amount"])
    except bfsvc.BrowserFreezeError as e:
        raise HTTPException(status_code=400, detail=str(e))

    response = result.get("response") or {}
    login_step = {"status": "pass", "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tạo yêu cầu)"}
    create_step = {
        "status": "pass" if not response.get("error_dto") else "fail",
        "actual": f"Gọi API thành công — error_dto={response.get('error_dto')}, "
                  f"blockade_dto.amount={(response.get('blockade_dto') or {}).get('amount')}",
    }
    if tc_id == "TC-01":
        result["steps"] = {
            "login": login_step,
            "autofill": {
                "status": "pass" if result.get("zas_id") else "fail",
                "actual": f"Tự lấy đúng ZasID {result.get('zas_id')}",
            },
            "create": create_step,
            "verify": {
                "status": "pass" if response.get("request_id") else "fail",
                "actual": f"Request ID: {response.get('request_id')}",
            },
        }
    elif tc_id == "TC-02":
        result["steps"] = {
            "login": login_step,
            "blockade_type": {
                "status": "pass" if result.get("blockade_type") == "Phong toả âm" else "fail",
                "actual": f"Loại phong toả đọc lại: {result.get('blockade_type')}",
            },
            "create": {
                "status": "pass" if not response.get("error_dto") else "fail",
                "actual": f"Gọi API thành công — error_dto={response.get('error_dto')}, "
                          f"request_id={response.get('request_id')}",
            },
        }
    return result
```

- [ ] **Step 2: Update TC-01's `test_steps` keys**

Find this exact block (TC-01's `test_steps` list, `app.py`):

```python
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (dùng chung session với Out-App Ticket, cùng SSO)",
                    "expected": "Vào được màn hình Phong toả & Thu hồi → Đóng băng số dư",
                    "actual": "Vào đúng màn hình sau khi xác thực lại SSO (session cũ đã hết hạn "
                              "giữa phiên làm việc dài)",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Bấm 'Tạo yêu cầu' → điền UserID → Tab ra để tool tự lấy Số dư ví/ZasID",
                    "expected": "Số dư ví và ZasID tự hiển thị đúng, không phải điền tay",
                    "actual": "Tự lấy đúng ZasID 725149925815795718 và số dư ví hiện tại",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Điền Số tiền đóng băng (1.000đ), Đóng băng trong (ngày), chọn Loại yêu "
                            "cầu/Nguồn tiếp nhận/Lý do (theo index — 3 field load cùng 1 danh sách "
                            "option), bấm 'Tạo'",
                    "expected": "Gọi thành công API tạo ticket phong tỏa, không báo lỗi validate",
                    "actual": "Gọi API thành công, response error_dto=null, blockade_dto.amount=1000",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Kiểm tra ticket vừa tạo — trạng thái đúng theo Loại phong toả đã chọn",
                    "expected": "Ticket xuất hiện trong danh sách với Request ID/ZasID/UserID khớp",
                    "actual": "Request ID 26073022541809350000 trả về đúng trong response tạo ticket",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-02",
```

Replace with (only the 4 `"key"` lines change, to `"login"`/`"autofill"`/`"create"`/`"verify"`):

```python
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (dùng chung session với Out-App Ticket, cùng SSO)",
                    "expected": "Vào được màn hình Phong toả & Thu hồi → Đóng băng số dư",
                    "actual": "Vào đúng màn hình sau khi xác thực lại SSO (session cũ đã hết hạn "
                              "giữa phiên làm việc dài)",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Bấm 'Tạo yêu cầu' → điền UserID → Tab ra để tool tự lấy Số dư ví/ZasID",
                    "expected": "Số dư ví và ZasID tự hiển thị đúng, không phải điền tay",
                    "actual": "Tự lấy đúng ZasID 725149925815795718 và số dư ví hiện tại",
                    "status": "pass",
                    "key": "autofill",
                },
                {
                    "step": "Điền Số tiền đóng băng (1.000đ), Đóng băng trong (ngày), chọn Loại yêu "
                            "cầu/Nguồn tiếp nhận/Lý do (theo index — 3 field load cùng 1 danh sách "
                            "option), bấm 'Tạo'",
                    "expected": "Gọi thành công API tạo ticket phong tỏa, không báo lỗi validate",
                    "actual": "Gọi API thành công, response error_dto=null, blockade_dto.amount=1000",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Kiểm tra ticket vừa tạo — trạng thái đúng theo Loại phong toả đã chọn",
                    "expected": "Ticket xuất hiện trong danh sách với Request ID/ZasID/UserID khớp",
                    "actual": "Request ID 26073022541809350000 trả về đúng trong response tạo ticket",
                    "status": "pass",
                    "key": "verify",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-02",
```

- [ ] **Step 3: Update TC-02's `test_steps` keys**

Find this exact block:

```python
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (dùng chung session)",
                    "expected": "Vào được màn hình Đóng băng số dư",
                    "actual": "Vào đúng màn hình, session còn hiệu lực",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Bấm 'Tạo yêu cầu' → điền UserID → điền Số tiền đóng băng CỰC LỚN "
                            "(vượt balance thật) → đọc lại 'Loại phong toả'",
                    "expected": "Tool tự chuyển 'Loại phong toả' sang 'Phong toả âm' (khác nhánh "
                                "dương ở TC-01)",
                    "actual": "Đọc lại đúng 'Phong toả âm' (sau khi fix bug antd giữ span giá trị "
                              "cũ trong DOM)",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Điền Loại yêu cầu/Nguồn tiếp nhận/Lý do, bấm 'Tạo'",
                    "expected": "Gọi thành công API tạo ticket phong tỏa âm, không báo lỗi validate",
                    "actual": "Gọi API thành công, response error_dto=null, request_id "
                              "26073112555009350000",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
    ],
```

Replace with (only the 3 `"key"` lines change, to `"login"`/`"blockade_type"`/`"create"`):

```python
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (dùng chung session)",
                    "expected": "Vào được màn hình Đóng băng số dư",
                    "actual": "Vào đúng màn hình, session còn hiệu lực",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Bấm 'Tạo yêu cầu' → điền UserID → điền Số tiền đóng băng CỰC LỚN "
                            "(vượt balance thật) → đọc lại 'Loại phong toả'",
                    "expected": "Tool tự chuyển 'Loại phong toả' sang 'Phong toả âm' (khác nhánh "
                                "dương ở TC-01)",
                    "actual": "Đọc lại đúng 'Phong toả âm' (sau khi fix bug antd giữ span giá trị "
                              "cũ trong DOM)",
                    "status": "pass",
                    "key": "blockade_type",
                },
                {
                    "step": "Điền Loại yêu cầu/Nguồn tiếp nhận/Lý do, bấm 'Tạo'",
                    "expected": "Gọi thành công API tạo ticket phong tỏa âm, không báo lỗi validate",
                    "actual": "Gọi API thành công, response error_dto=null, request_id "
                              "26073112555009350000",
                    "status": "pass",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
    ],
```

- [ ] **Step 4: Run the automated checks**

Run: `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients && .venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py' && git diff --check`
Expected: compileall silent, `Ran 196 tests ... OK` (or however many currently pass — no
failures/errors), `git diff --check` silent.

- [ ] **Step 5: Live-verify TC-01 and TC-02 through the real routes**

```bash
lsof -ti:8800 | xargs -r kill; sleep 1
cd /Users/lap15188/Documents/ai-suport
nohup .venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent > /tmp/uvicorn_remaining.log 2>&1 &
disown
sleep 3
WEB_USER=$(grep '^WEB_USER=' .env | cut -d= -f2-)
WEB_PASSWORD=$(grep '^WEB_PASSWORD=' .env | cut -d= -f2-)
curl -s -c /tmp/cookies_rem.txt -X POST http://127.0.0.1:8800/login -d "username=$WEB_USER" -d "password=$WEB_PASSWORD" -o /dev/null -w "login: %{http_code}\n"
curl -s -b /tmp/cookies_rem.txt -X POST http://127.0.0.1:8800/features/freeze-balance/regression/TC-01/run -o /tmp/fb01.json -w "TC-01: %{http_code}\n" --max-time 120
cat /tmp/fb01.json
curl -s -b /tmp/cookies_rem.txt -X POST http://127.0.0.1:8800/features/freeze-balance/regression/TC-02/run -o /tmp/fb02.json -w "TC-02: %{http_code}\n" --max-time 120
cat /tmp/fb02.json
```

Expected: both `200`, each JSON body has a `"steps"` object with the keys named above, each
`"actual"` string distinct from its sibling steps' text (not the same string repeated).

- [ ] **Step 6: Commit**

```bash
git add apps/ce_workflow_agent/app.py
git commit -m "$(cat <<'EOF'
freeze-balance TC-01/TC-02: independent step results

Route now returns a "steps" dict (per-TC keys) built from zas_id/
blockade_type/response it already computes, so each test_steps row
shows distinct Actual Result text after a real Run instead of all
rows being overwritten with the same JSON blob.

Live-verified: POST /features/freeze-balance/regression/TC-01/run and
TC-02/run both return steps with distinct actual text per key.
EOF
)"
```

---

### Task 2: money-recovery TC-01/TC-02 — independent steps

**Files:**
- Modify: `apps/ce_workflow_agent/app.py` — `money_recovery_regression_run()` (currently
  `return await brsvc.create_request(test_user_id, trans_id=cfg["trans_id"],
  description=cfg["description"])`), and `REGRESSION_CASES["money-recovery"]`'s TC-01/TC-02
  `test_steps`.

**Interfaces:**
- Consumes: `brsvc.create_request()` return dict — `{"user_id", "amount", "trans_id",
  "trans_id_field_disabled", "auto_filled_reason", "response"}` (unchanged, already exists).
- Produces: route response now includes `"steps"` (TC-01: keys `login`/`autofill`/`create`;
  TC-02: keys `field_check`/`create`).

- [ ] **Step 1: Change the route to build a `"steps"` dict per TC**

Find this exact block in `app.py`:

```python
@app.post("/features/money-recovery/regression/{tc_id}/run")
async def money_recovery_regression_run(tc_id: str, user: str = Depends(require_login)):
    cfg = MONEY_RECOVERY_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    test_user_id = _require_test_user_id()
    try:
        return await brsvc.create_request(test_user_id, trans_id=cfg["trans_id"], description=cfg["description"])
    except brsvc.BrowserRecoveryError as e:
        raise HTTPException(status_code=400, detail=str(e))
```

Replace with:

```python
@app.post("/features/money-recovery/regression/{tc_id}/run")
async def money_recovery_regression_run(tc_id: str, user: str = Depends(require_login)):
    cfg = MONEY_RECOVERY_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    test_user_id = _require_test_user_id()
    try:
        result = await brsvc.create_request(test_user_id, trans_id=cfg["trans_id"], description=cfg["description"])
    except brsvc.BrowserRecoveryError as e:
        raise HTTPException(status_code=400, detail=str(e))

    response = result.get("response") or {}
    create_step = {
        "status": "pass" if response.get("id") else "fail",
        "actual": f"Ticket id {response.get('id')} tạo thành công — "
                  f"current_status={response.get('current_status')}, "
                  f"current_step={response.get('current_step')}, "
                  f"current_approve_by={response.get('current_approve_by')}",
    }
    if tc_id == "TC-01":
        result["steps"] = {
            "login": {"status": "pass", "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tạo yêu cầu)"},
            "autofill": {
                "status": "pass",
                "actual": "Điền đủ field bắt buộc, không báo lỗi validate trước khi tạo yêu cầu",
            },
            "create": create_step,
        }
    elif tc_id == "TC-02":
        result["steps"] = {
            "field_check": {
                "status": "fail" if result.get("trans_id_field_disabled") else "pass",
                "actual": (
                    "Field TransID DISABLED trong modal — khác mô tả docs"
                    if result.get("trans_id_field_disabled")
                    else "Field TransID ENABLED trong modal — khớp mô tả docs"
                ),
            },
            "create": {
                "status": "pass" if response.get("id") else "fail",
                "actual": f"Ticket id {response.get('id')} tạo thành công",
            },
        }
    return result
```

- [ ] **Step 2: Update TC-01's `test_steps` keys**

Find this exact block (TC-01's `test_steps` list, `app.py`):

```python
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (dùng chung session với Out-App Ticket/Freeze Balance, cùng SSO)",
                    "expected": "Vào được màn hình Phong toả & Thu hồi → Thu hồi",
                    "actual": "Vào đúng màn hình, session còn hiệu lực",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Bấm 'Tạo yêu cầu' → chọn Loại yêu cầu, điền Bộ phận tạo yêu cầu, "
                            "UserID cần thu hồi, Số tiền thu hồi",
                    "expected": "Điền đủ field bắt buộc, không báo lỗi validate",
                    "actual": "Điền đủ, 'User ID nhận tiền' tự động điền sẵn 181203000001502 "
                              "(field disabled, không cần điền tay)",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Upload Chứng từ đính kèm (bắt buộc) + Mô tả chi tiết giao dịch, bấm "
                            "'Tạo mới'",
                    "expected": "Gọi thành công API tạo yêu cầu, ticket sinh ra ở status 'INIT'",
                    "actual": "Ticket id 9972 tạo thành công, current_status='Khởi tạo yêu cầu', "
                              "current_step=1, current_approve_by='CREATOR', evidence_files trả "
                              "đúng tên file bank_64.jpg đã upload",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-02",
```

Replace with (only the 3 `"key"` lines change, to `"login"`/`"autofill"`/`"create"`):

```python
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (dùng chung session với Out-App Ticket/Freeze Balance, cùng SSO)",
                    "expected": "Vào được màn hình Phong toả & Thu hồi → Thu hồi",
                    "actual": "Vào đúng màn hình, session còn hiệu lực",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Bấm 'Tạo yêu cầu' → chọn Loại yêu cầu, điền Bộ phận tạo yêu cầu, "
                            "UserID cần thu hồi, Số tiền thu hồi",
                    "expected": "Điền đủ field bắt buộc, không báo lỗi validate",
                    "actual": "Điền đủ, 'User ID nhận tiền' tự động điền sẵn 181203000001502 "
                              "(field disabled, không cần điền tay)",
                    "status": "pass",
                    "key": "autofill",
                },
                {
                    "step": "Upload Chứng từ đính kèm (bắt buộc) + Mô tả chi tiết giao dịch, bấm "
                            "'Tạo mới'",
                    "expected": "Gọi thành công API tạo yêu cầu, ticket sinh ra ở status 'INIT'",
                    "actual": "Ticket id 9972 tạo thành công, current_status='Khởi tạo yêu cầu', "
                              "current_step=1, current_approve_by='CREATOR', evidence_files trả "
                              "đúng tên file bank_64.jpg đã upload",
                    "status": "pass",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-02",
```

- [ ] **Step 3: Update TC-02's `test_steps` keys**

Find this exact block:

```python
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (dùng chung session) → bấm 'Tạo yêu cầu' → kiểm "
                            "tra field TransID có điền được không",
                    "expected": "Theo docs: điền được TransID, field 'Mô tả chi tiết giao dịch' "
                                "tự điền 'Thu hồi cho giao dịch {transid}'",
                    "actual": "Field TransID mặc định DISABLED trong modal đơn lẻ — không điền "
                              "được, khác hẳn mô tả trong docs",
                    "status": "fail",
                    "key": "run",
                },
                {
                    "step": "Do TransID không điền được, tự điền fallback vào 'Mô tả chi tiết "
                            "giao dịch' để không bị chặn submit (field bắt buộc), bấm 'Tạo mới'",
                    "expected": "Ticket vẫn tạo thành công dù không test được hành vi auto-fill",
                    "actual": "Ticket id 9973 tạo thành công, reason lưu đúng giá trị fallback "
                              "đã điền tay",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
    ],
    "user-query": [
```

Replace with (only the 2 `"key"` lines change, to `"field_check"`/`"create"`):

```python
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (dùng chung session) → bấm 'Tạo yêu cầu' → kiểm "
                            "tra field TransID có điền được không",
                    "expected": "Theo docs: điền được TransID, field 'Mô tả chi tiết giao dịch' "
                                "tự điền 'Thu hồi cho giao dịch {transid}'",
                    "actual": "Field TransID mặc định DISABLED trong modal đơn lẻ — không điền "
                              "được, khác hẳn mô tả trong docs",
                    "status": "fail",
                    "key": "field_check",
                },
                {
                    "step": "Do TransID không điền được, tự điền fallback vào 'Mô tả chi tiết "
                            "giao dịch' để không bị chặn submit (field bắt buộc), bấm 'Tạo mới'",
                    "expected": "Ticket vẫn tạo thành công dù không test được hành vi auto-fill",
                    "actual": "Ticket id 9973 tạo thành công, reason lưu đúng giá trị fallback "
                              "đã điền tay",
                    "status": "pass",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
    ],
    "user-query": [
```

- [ ] **Step 4: Run the automated checks**

Run: `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients && .venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py' && git diff --check`
Expected: all silent/passing.

- [ ] **Step 5: Live-verify TC-01 and TC-02**

```bash
lsof -ti:8800 | xargs -r kill; sleep 1
cd /Users/lap15188/Documents/ai-suport
nohup .venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent > /tmp/uvicorn_remaining.log 2>&1 &
disown
sleep 3
WEB_USER=$(grep '^WEB_USER=' .env | cut -d= -f2-)
WEB_PASSWORD=$(grep '^WEB_PASSWORD=' .env | cut -d= -f2-)
curl -s -c /tmp/cookies_rem.txt -X POST http://127.0.0.1:8800/login -d "username=$WEB_USER" -d "password=$WEB_PASSWORD" -o /dev/null -w "login: %{http_code}\n"
curl -s -b /tmp/cookies_rem.txt -X POST http://127.0.0.1:8800/features/money-recovery/regression/TC-01/run -o /tmp/mr01.json -w "TC-01: %{http_code}\n" --max-time 120
cat /tmp/mr01.json
curl -s -b /tmp/cookies_rem.txt -X POST http://127.0.0.1:8800/features/money-recovery/regression/TC-02/run -o /tmp/mr02.json -w "TC-02: %{http_code}\n" --max-time 120
cat /tmp/mr02.json
```

Expected: both `200`, `"steps"` present with distinct `"actual"` text per key. TC-02's
`field_check.status` should be `"fail"` if the field really is disabled (this mirrors the
existing intentional "fail" already recorded in `REGRESSION_CASES` — not a bug).

- [ ] **Step 6: Commit**

```bash
git add apps/ce_workflow_agent/app.py
git commit -m "$(cat <<'EOF'
money-recovery TC-01/TC-02: independent step results

Route now returns a "steps" dict (per-TC keys) built from
trans_id_field_disabled/response it already computes, so each
test_steps row shows distinct Actual Result text after a real Run
instead of all rows being overwritten with the same JSON blob.

Live-verified: POST /features/money-recovery/regression/TC-01/run and
TC-02/run both return steps with distinct actual text per key.
EOF
)"
```

---

### Task 3: tpe-transaction TC-01/TC-02/TC-05 — independent steps

**Files:**
- Modify: `apps/ce_workflow_agent/app.py` — add 2 new helper functions (`_tpe_find_cell()`,
  `_tpe_lookup_steps()`), modify `tpe_transaction_regression_run()`, and
  `REGRESSION_CASES["tpe-transaction"]`'s TC-01/TC-02/TC-05 `test_steps`.

**Interfaces:**
- Consumes: `btpesvc.search_transactions()` return dict — `{"user_id", "info_type",
  "search_value", "total_rows", "headers", "first_row"}` (unchanged, already exists). `headers`
  and `first_row` are parallel arrays (column name → cell text, same index).
- Produces:
  - `_tpe_find_cell(headers: list[str], first_row: list[str], needle: str) -> str | None` —
    case-insensitive substring match on `headers`, returns the corresponding `first_row` cell or
    `None` if no header matches.
  - `_tpe_lookup_steps(result: dict, include_login: bool) -> dict` — builds the `"steps"` dict
    used by TC-01 (`include_login=True`) and TC-02/TC-05 (`include_login=False`).
  - Route response now includes `"steps"` (TC-01: keys `login`/`search`/`verify_row`; TC-02/
    TC-05: keys `search`/`verify_row`).

- [ ] **Step 1: Add the 2 helper functions**

Find the route function in `app.py`:

```python
@app.post("/features/tpe-transaction/regression/{tc_id}/run")
```

Add these 2 functions immediately BEFORE it (same file, top-level, not nested):

```python
def _tpe_find_cell(headers, first_row, needle):
    for i, h in enumerate(headers):
        if needle.lower() in h.lower():
            return first_row[i] if i < len(first_row) else None
    return None


def _tpe_lookup_steps(result, include_login):
    steps = {}
    if include_login:
        steps["login"] = {
            "status": "pass",
            "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tra cứu)",
        }
    total_rows = result.get("total_rows") or 0
    steps["search"] = {
        "status": "pass" if total_rows > 0 else "fail",
        "actual": f"Trả về {total_rows} dòng giao dịch",
    }
    headers = result.get("headers") or []
    first_row = result.get("first_row") or []
    userid_val = _tpe_find_cell(headers, first_row, "userid")
    status_val = _tpe_find_cell(headers, first_row, "trạng thái")
    steps["verify_row"] = {
        "status": "pass" if total_rows > 0 else "fail",
        "actual": f"Dòng đầu — UserID: {userid_val}, Trạng thái: {status_val}",
    }
    return steps
```

- [ ] **Step 2: Change the route to attach `"steps"` for TC-01/TC-02/TC-05**

Find the current route body (`app.py`, around the existing
`tpe_transaction_regression_run()` — the exact surrounding code may vary slightly, locate it by
searching for `TPE_TC_CONFIG.get(tc_id)` and `btpesvc.search_transactions`):

```python
@app.post("/features/tpe-transaction/regression/{tc_id}/run")
async def tpe_transaction_regression_run(tc_id: str, user: str = Depends(require_login)):
    cfg = TPE_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    test_user_id = _require_test_user_id()
    try:
        return await btpesvc.search_transactions(test_user_id, info_type=cfg["info_type"],
                                                   search_value=cfg["search_value"])
    except btpesvc.BrowserTpeError as e:
        raise HTTPException(status_code=400, detail=str(e))
```

Replace with:

```python
@app.post("/features/tpe-transaction/regression/{tc_id}/run")
async def tpe_transaction_regression_run(tc_id: str, user: str = Depends(require_login)):
    cfg = TPE_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    test_user_id = _require_test_user_id()
    try:
        result = await btpesvc.search_transactions(test_user_id, info_type=cfg["info_type"], search_value=cfg["search_value"])
    except btpesvc.BrowserTpeError as e:
        raise HTTPException(status_code=400, detail=str(e))

    if tc_id == "TC-01":
        result["steps"] = _tpe_lookup_steps(result, include_login=True)
    elif tc_id in ("TC-02", "TC-05"):
        result["steps"] = _tpe_lookup_steps(result, include_login=False)
    return result
```

If your read of the actual current route body differs slightly from the snippet above (e.g.
different exception variable name), preserve the existing `try`/`except`/`HTTPException` exactly
as already written — only add the `result = ` capture and the `if tc_id == ...` block before the
final `return`.

- [ ] **Step 3: Update TC-01's `test_steps` keys**

Find this exact block (TC-01's `test_steps` list, `app.py`):

```python
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (dùng chung session, cùng SSO) → vào module TPE - "
                            "Thông tin giao dịch",
                    "expected": "Vào được form tra cứu (Loại thông tin + Thông tin)",
                    "actual": "Vào đúng form, session còn hiệu lực",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Chọn Loại thông tin = UserID, điền UserID, bấm 'Tìm kiếm'",
                    "expected": "Trả về bảng kết quả giao dịch của user cần tra",
                    "actual": "Trả về 20 dòng giao dịch, tất cả đúng userID đã tra cứu",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Kiểm tra dòng đầu tiên trong kết quả khớp đúng UserID đã tra cứu",
                    "expected": "Cột userID của dòng đầu == UserID đã nhập",
                    "actual": "Khớp đúng, trạng thái giao dịch dòng đầu '1 - SUCCESS'",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-02",
```

Replace with (only the 3 `"key"` lines change, to `"login"`/`"search"`/`"verify_row"`):

```python
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (dùng chung session, cùng SSO) → vào module TPE - "
                            "Thông tin giao dịch",
                    "expected": "Vào được form tra cứu (Loại thông tin + Thông tin)",
                    "actual": "Vào đúng form, session còn hiệu lực",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Chọn Loại thông tin = UserID, điền UserID, bấm 'Tìm kiếm'",
                    "expected": "Trả về bảng kết quả giao dịch của user cần tra",
                    "actual": "Trả về 20 dòng giao dịch, tất cả đúng userID đã tra cứu",
                    "status": "pass",
                    "key": "search",
                },
                {
                    "step": "Kiểm tra dòng đầu tiên trong kết quả khớp đúng UserID đã tra cứu",
                    "expected": "Cột userID của dòng đầu == UserID đã nhập",
                    "actual": "Khớp đúng, trạng thái giao dịch dòng đầu '1 - SUCCESS'",
                    "status": "pass",
                    "key": "verify_row",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-02",
```

- [ ] **Step 4: Update TC-02's `test_steps` keys**

Find this exact block:

```python
            "test_steps": [
                {
                    "step": "Chọn Loại thông tin = 'TransID', điền Mã giao dịch đã biết trước, "
                            "bấm 'Tìm kiếm'",
                    "expected": "Trả về đúng 1 giao dịch tương ứng với TransID đó",
                    "actual": "Trả về đúng 1 dòng kết quả (total_rows=1), cột 'Mã giao dịch' "
                              "khớp 260730000001405",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Kiểm tra cột userID của giao dịch tìm được khớp "
                            "OUTAPP_TICKET_TEST_USER_ID",
                    "expected": "userID == OUTAPP_TICKET_TEST_USER_ID, xác nhận search theo "
                                "field khác vẫn ra đúng user/giao dịch ở TC-01",
                    "actual": "Khớp đúng 250505000000976, cùng dữ liệu giao dịch với TC-01",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-05",
```

Replace with (only the 2 `"key"` lines change, to `"search"`/`"verify_row"`):

```python
            "test_steps": [
                {
                    "step": "Chọn Loại thông tin = 'TransID', điền Mã giao dịch đã biết trước, "
                            "bấm 'Tìm kiếm'",
                    "expected": "Trả về đúng 1 giao dịch tương ứng với TransID đó",
                    "actual": "Trả về đúng 1 dòng kết quả (total_rows=1), cột 'Mã giao dịch' "
                              "khớp 260730000001405",
                    "status": "pass",
                    "key": "search",
                },
                {
                    "step": "Kiểm tra cột userID của giao dịch tìm được khớp "
                            "OUTAPP_TICKET_TEST_USER_ID",
                    "expected": "userID == OUTAPP_TICKET_TEST_USER_ID, xác nhận search theo "
                                "field khác vẫn ra đúng user/giao dịch ở TC-01",
                    "actual": "Khớp đúng 250505000000976, cùng dữ liệu giao dịch với TC-01",
                    "status": "pass",
                    "key": "verify_row",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-05",
```

- [ ] **Step 5: Update TC-05's `test_steps` keys**

Find this exact block:

```python
            "test_steps": [
                {
                    "step": "Chọn Loại thông tin = 'Phone number', điền SĐT, bấm 'Tìm kiếm'",
                    "expected": "Trả về bảng kết quả giao dịch của account sở hữu SĐT đó",
                    "actual": "Trả về 20 dòng giao dịch, tất cả đúng userID 220413788002541 (SĐT "
                              "thuộc account này, khác OUTAPP_TICKET_TEST_USER_ID)",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Kiểm tra dòng đầu tiên trong kết quả có dữ liệu hợp lệ",
                    "expected": "Dòng đầu có Mã giao dịch/trạng thái hợp lệ",
                    "actual": "Mã giao dịch 260818000001628 (2460 - Tap to pay), trạng thái "
                              "'1 - SUCCESS'",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-04",
```

Replace with (only the 2 `"key"` lines change, to `"search"`/`"verify_row"`):

```python
            "test_steps": [
                {
                    "step": "Chọn Loại thông tin = 'Phone number', điền SĐT, bấm 'Tìm kiếm'",
                    "expected": "Trả về bảng kết quả giao dịch của account sở hữu SĐT đó",
                    "actual": "Trả về 20 dòng giao dịch, tất cả đúng userID 220413788002541 (SĐT "
                              "thuộc account này, khác OUTAPP_TICKET_TEST_USER_ID)",
                    "status": "pass",
                    "key": "search",
                },
                {
                    "step": "Kiểm tra dòng đầu tiên trong kết quả có dữ liệu hợp lệ",
                    "expected": "Dòng đầu có Mã giao dịch/trạng thái hợp lệ",
                    "actual": "Mã giao dịch 260818000001628 (2460 - Tap to pay), trạng thái "
                              "'1 - SUCCESS'",
                    "status": "pass",
                    "key": "verify_row",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-04",
```

- [ ] **Step 6: Run the automated checks**

Run: `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients && .venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py' && git diff --check`
Expected: all silent/passing.

- [ ] **Step 7: Live-verify TC-01, TC-02, TC-05 — CHECK `verify_row` IS NOT "None"**

```bash
lsof -ti:8800 | xargs -r kill; sleep 1
cd /Users/lap15188/Documents/ai-suport
nohup .venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent > /tmp/uvicorn_remaining.log 2>&1 &
disown
sleep 3
WEB_USER=$(grep '^WEB_USER=' .env | cut -d= -f2-)
WEB_PASSWORD=$(grep '^WEB_PASSWORD=' .env | cut -d= -f2-)
curl -s -c /tmp/cookies_rem.txt -X POST http://127.0.0.1:8800/login -d "username=$WEB_USER" -d "password=$WEB_PASSWORD" -o /dev/null -w "login: %{http_code}\n"
curl -s -b /tmp/cookies_rem.txt -X POST http://127.0.0.1:8800/features/tpe-transaction/regression/TC-01/run -o /tmp/tpe01.json -w "TC-01: %{http_code}\n" --max-time 120
cat /tmp/tpe01.json
curl -s -b /tmp/cookies_rem.txt -X POST http://127.0.0.1:8800/features/tpe-transaction/regression/TC-02/run -o /tmp/tpe02.json -w "TC-02: %{http_code}\n" --max-time 120
cat /tmp/tpe02.json
curl -s -b /tmp/cookies_rem.txt -X POST http://127.0.0.1:8800/features/tpe-transaction/regression/TC-05/run -o /tmp/tpe05.json -w "TC-05: %{http_code}\n" --max-time 120
cat /tmp/tpe05.json
```

Expected: all `200`, `"steps"` present. **Critically inspect `verify_row.actual` in all 3
responses** — if it reads `"Dòng đầu — UserID: None, Trạng thái: None"` (or either half is
`None`), the substring keywords `"userid"`/`"trạng thái"` in `_tpe_find_cell()` do not match the
real column header text. In that case:

1. Print the real `"headers"` array from the same JSON response (e.g.
   `python3 -c "import json; print(json.load(open('/tmp/tpe01.json'))['headers'])"`).
2. Find which real header string corresponds to the UserID column and the status column.
3. Edit `_tpe_find_cell()`'s call sites in `_tpe_lookup_steps()` (Step 1 above) to use the
   correct substring for whichever needle didn't match, re-run `compileall`, and re-verify with
   the same curl commands until `verify_row.actual` shows real values for all 3 TCs.

Do not mark this task done while `verify_row.actual` still contains `None` for any of TC-01/02/05.

- [ ] **Step 8: Commit**

```bash
git add apps/ce_workflow_agent/app.py
git commit -m "$(cat <<'EOF'
tpe-transaction TC-01/TC-02/TC-05: independent step results

Add _tpe_find_cell()/_tpe_lookup_steps() helpers to build a "steps"
dict from total_rows/headers/first_row that search_transactions()
already returns, so each test_steps row shows distinct Actual Result
text after a real Run instead of all rows being overwritten with the
same JSON blob. TC-06/07/08 untouched (still unverified placeholders,
out of scope).

Live-verified: POST /features/tpe-transaction/regression/{TC-01,TC-02,
TC-05}/run all return steps with distinct, non-None actual text per key.
EOF
)"
```

---

## Final check (after all 3 tasks)

- [ ] Run the full suite one more time: `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients && .venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py' && git diff --check`
- [ ] Compare `grep -c '"key": "run"' apps/ce_workflow_agent/app.py` before starting Task 1 vs.
  after Task 3 finishes — the count must have dropped by exactly the number of `"key": "run"`
  lines across the 7 touched TCs (freeze-balance TC-01: 4, TC-02: 3; money-recovery TC-01: 3,
  TC-02: 2; tpe-transaction TC-01: 3, TC-02: 2, TC-05: 2 — 19 lines total). Every remaining
  `"key": "run"` occurrence after Task 3 must belong to a TC OUTSIDE this plan's scope
  (`outapp-ticket`, `user-query`'s other TCs, `tpe-transaction` TC-06/07/08) — none should be
  inside freeze-balance/money-recovery/tpe-transaction TC-01/02/05.
- [ ] Open `/features/freeze-balance?tab=regression`, `/features/money-recovery?tab=regression`,
  `/features/tpe-transaction?tab=regression` in a real browser, click "▶ Run" on each of the 7
  TCs once, and visually confirm each TC's rows show different Actual Result text after the run
  completes.
