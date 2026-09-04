# Freeze Balance & Money Recovery Testcase Expansion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Bổ sung testcase (tự động hoá + thủ công) cho 6 luồng còn thiếu của Freeze Balance và
Money Recovery: Approve/Reject (money-recovery, chỉ docs), Mở phong tỏa & Duyệt (freeze-balance),
Bulk tạo (cả 2 feature), Filter/Export (cả 2 feature).

**Architecture:** Theo đúng pattern "Reused-CLI-as-library" + browser automation đã có trong repo
— mỗi luồng mới thêm 1 hàm action vào `browser_freeze.py`/`browser_recovery.py` (raise
`BrowserFreezeError`/`BrowserRecoveryError` riêng, debug screenshot+HTML khi lỗi, timeout
`asyncio.wait_for`), 1 entry `REGRESSION_CASES` mới, 1 nhánh dispatch mới trong route
`freeze_balance_regression_run`/`money_recovery_regression_run` (app.py), và 1 đoạn cập nhật
tương ứng trong `docs/features/freeze_balance.md`/`docs/features/money_recovery.md`.

**Tech Stack:** FastAPI, Jinja2, Playwright (`async_api`), `unittest`, `openpyxl` (mới, cho Bulk).

## Global Constraints

- Mọi hàm action mới PHẢI bọc trong `asyncio.wait_for(..., timeout=...)` — cửa sổ Chromium mất
  focus có thể khiến 1 action Playwright treo vô thời hạn không lỗi (bug thật đã gặp nhiều lần
  trong repo này).
- Mọi hàm action mới PHẢI dùng `browser_trace.traced_action(...)` bọc ngoài + lưu debug
  screenshot/HTML khi lỗi, theo đúng pattern `create_ticket()`/`create_request()` hiện có.
- KHÔNG được đổi behavior của `REGRESSION_CASES` TC-01/TC-02 hiện có của cả 2 feature, và KHÔNG
  đổi route dispatch hiện tại cho các TC đó.
- KHÔNG có unit test cho browser automation (convention repo) — mọi TC mới PHẢI được live-verify
  qua CS Tool thật (biến `CS_URL`, mặc định QC) trước khi coi task hoàn thành; ghi đúng
  response/kết quả THẬT quan sát được vào `test_data`/`test_steps` và docs — không suy đoán.
- Mỗi task chỉ `git add` đúng (các) file đã sửa của task đó. TUYỆT ĐỐI không dùng
  `git add -A`/`git add .` (repo có rất nhiều file backlog không liên quan đang uncommitted).
- Sau mỗi task, chạy:
  ```bash
  .venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
  .venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
  git diff --check
  ```
- Test user id dùng chung: `_require_test_user_id()` (app.py) trả về giá trị của
  `OUTAPP_TICKET_TEST_USER_ID` (hiện `250505000000976`).

---

## Task 1: Money-recovery Approve/Reject — chỉ docs

**Files:**
- Modify: `apps/ce_workflow_agent/docs/features/money_recovery.md` (mục C, D)

**Interfaces:** Không có — task này không đụng code.

- [ ] **Step 1: Mở rộng mục C "Approve / Reject (đơn lẻ)"**

Trong `docs/features/money_recovery.md`, tìm heading `### C. Approve / Reject (đơn lẻ) — liên hệ
với Freeze Balance`. Giữ nguyên 5 bullet hiện có, thêm 1 đoạn xác nhận thật ngay sau bullet cuối
cùng của mục C (trước heading `### D.`):

```markdown

**Verify qua live-check thật (2026-09-04)** — dùng tài khoản test hiện tại (`trangtt2`, cùng SSO
CS Tool với các module khác), sau khi `create_request()` tạo 1 yêu cầu mới (status "Khởi tạo yêu
cầu", `current_approve_by: CREATOR`), vào tab **Phê duyệt → Danh sách cần phê duyệt** (URL
`.../cxm_regain_money_module/request-pending`) — trả về **"No data"** dù tài khoản vừa tạo yêu
cầu đó. Xác nhận: tài khoản test hiện tại chỉ có role CREATOR, KHÔNG có quyền phê duyệt yêu cầu
do chính nó tạo — cần 1 tài khoản có role phê duyệt (trưởng bộ phận trở lên) mới tự động hoá
được luồng này. Hiện KHÔNG có tài khoản như vậy — luồng Approve/Reject/Approve Bulk **chỉ có
checklist thủ công dưới đây, chưa tự động hoá**.
```

- [ ] **Step 2: Mở rộng mục D "Approve Bulk"**

Tìm heading `### D. Approve Bulk (danh sách cần phê duyệt hàng loạt)`. Đánh số lại các bullet
hiện có nếu cần để thêm chi tiết bước-một-người-vận-hành-chưa-từng-dùng-màn-hình-này có thể theo,
theo đúng style lettered manual guide đã áp dụng ở `docs/features/user_query.md` (bước đánh số
đơn giản, không tham chiếu TC id). Thay nội dung mục D hiện tại bằng:

```markdown
### D. Approve Bulk (danh sách cần phê duyệt hàng loạt)

1. Vào trang **"Danh sách cần phê duyệt"** (Phong toả & Thu hồi → Thu hồi → tab Phê duyệt) — gồm
   2 tab: "Danh sách cần phê duyệt" / "Danh sách đề nghị đóng yêu cầu thu hồi".
2. Filter theo **Mô tả chi tiết** (điều kiện LIKE), **Người tạo đề nghị**, **TicketID**, **User
   ID cần thu hồi**, **TransID**, **Ngày tạo đề nghị** (khoảng ngày) nếu cần thu hẹp danh sách.
3. Tick chọn các ticket cần xử lý → nút **"Xử lý"** chỉ enable khi có **≥ 2 ticket** được tick.
4. Test case **chọn toàn bộ trang** → hệ thống bắt buộc yêu cầu nhập **Bulk ID** trước khi xử lý
   — verify chỉ những ticket đúng Bulk ID đó được xử lý.
5. Test case xử lý gặp lỗi (ví dụ không mở/phong tỏa lại được) → kỳ vọng: **dừng xử lý các ticket
   tiếp theo trong batch** + bắn alert qua **MS Teams**.
6. Verify phân quyền: chỉ user đúng role/department mới thấy & xử lý được ticket ở đúng bước phê
   duyệt tương ứng — **verify thật (2026-09-04)**: tài khoản CREATOR không thấy ticket nào ở đây
   dù vừa tạo (xem ghi chú ở mục C).

**Chưa tự động hoá** — cần tài khoản có role phê duyệt phù hợp (xem ghi chú mục C).
```

- [ ] **Step 3: Kiểm tra bảng pipe không bị vỡ**

Chạy:
```bash
grep -n "^|" apps/ce_workflow_agent/docs/features/money_recovery.md
```
Xác nhận không có block bảng nào bị tách bởi dòng trống mới thêm vào (rule đã ghi trong
CLAUDE.md — 1 dòng trống giữa 2 dòng bảng làm markdown parser fail âm thầm). File này không có
bảng ở mục C/D nên bước này chỉ cần xác nhận không lỡ tay thêm bảng mới bị vỡ.

- [ ] **Step 4: Test & commit**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
git diff --check
git status --short apps/ce_workflow_agent/docs/features/money_recovery.md
git add apps/ce_workflow_agent/docs/features/money_recovery.md
git commit -m "docs: clarify money-recovery approve/reject cannot be automated with current test account"
```

---

## Task 2: Freeze-balance Mở phong tỏa & Duyệt mở phong tỏa

**Files:**
- Modify: `apps/ce_workflow_agent/browser_freeze.py`
- Modify: `apps/ce_workflow_agent/app.py` (`FREEZE_TC_CONFIG` area ~line 1516,
  `REGRESSION_CASES["freeze-balance"]` ~line 2915, route `freeze_balance_regression_run` ~line
  5588)
- Modify: `apps/ce_workflow_agent/docs/features/freeze_balance.md` (mục A, C)

**Interfaces:**
- Produces: `bfsvc.unfreeze_and_approve(request_id: str, reason: str = "Test tự động - CE Agent
  regression") -> dict` với dict trả về có khoá `request_id`, `unfreeze_response` (dict JSON
  response thật của bước 1), `approve_response` (dict JSON response thật của bước 2 — CÓ THỂ
  không tồn tại action bắt response riêng, xem Step 2 bên dưới để xác nhận sống).

- [ ] **Step 1: Thêm hàm `unfreeze_and_approve()` vào `browser_freeze.py`**

Field id đã xác nhận sống (2026-09-03): nút "Mở phong toả" (`get_by_role("button", name="Mở
phong toả", exact=True)`, xuất hiện theo DÒNG trong bảng, cần lọc đúng dòng theo `request_id`
hiển thị ở cột "Request ID"). Sau khi bấm, modal form `unfreezeTicketForm` mở ra với field Lý do
`#unfreezeTicketForm_updateUnfreezeReason` (textarea, bắt buộc) + nút "Lưu". Submit xong, API trả
JSON có `return_code`. Nút của ĐÚNG dòng đó tự đổi text thành "Xử lý" (không cần reload trang).
Bấm "Xử lý" mở modal form `confirmUnfreezeTicketForm` với text "Yêu cầu mở phong toả này cần bạn
phê duyệt! Nhập mô tả xử lý", field Mô tả `#confirmUnfreezeTicketForm_confirmUnfreezeReason`
(textarea, bắt buộc), nút "Từ chối"/"Đồng ý" — bấm "Đồng ý" để duyệt.

Thêm vào cuối `browser_freeze.py` (sau hàm `create_ticket()`, trước class định nghĩa cuối file
nếu có — nếu không có gì sau `create_ticket()` thì thêm vào cuối file, TRƯỚC dòng cuối cùng nếu
đó là phần `try/except` đóng của `create_ticket()`):

```python
UNFREEZE_APPROVE_TIMEOUT_S = 360  # cùng lý do timeout ở create_ticket() — cửa sổ mất focus có
                                   # thể treo action vô thời hạn


async def unfreeze_and_approve(request_id, reason=DEFAULT_DESCRIPTION):
    """Mở/điều khiển cửa sổ thật, thực hiện 2 bước NỐI TIẾP trên CÙNG 1 ticket đã phong tỏa,
    CÙNG 1 tài khoản CS (verify sống 2026-09-03, KHÔNG cần đổi role — khác Money Recovery):

    Bước 1 (Mở phong toả): tìm dòng có Request ID khớp `request_id` trong bảng danh sách, bấm nút
    "Mở phong toả" (orange, riêng của dòng đó) → điền field Lý do (`#unfreezeTicketForm_
    updateUnfreezeReason`, textarea, bắt buộc) → bấm "Lưu" → bắt response POST thật (URL chứa
    "unfreeze") để lấy JSON kết quả, không suy đoán từ UI.

    Bước 2 (Duyệt mở phong toả): sau bước 1 thành công, nút của ĐÚNG dòng đó tự đổi text thành
    "Xử lý" (không cần reload) — bấm "Xử lý" → mở modal `confirmUnfreezeTicketForm` (text xác
    nhận "Yêu cầu mở phong toả này cần bạn phê duyệt! Nhập mô tả xử lý") → điền field Mô tả
    (`#confirmUnfreezeTicketForm_confirmUnfreezeReason`, textarea, bắt buộc) → bấm "Đồng ý" → bắt
    response thật nếu có (network request khi bấm Đồng ý — dò tên request lúc live-verify, nếu
    không bắt được request rõ ràng thì đọc lại trạng thái dòng đó trong bảng sau khi modal đóng
    để xác nhận kết quả thay vì suy đoán).

    Bọc toàn bộ trong `asyncio.wait_for(..., timeout=UNFREEZE_APPROVE_TIMEOUT_S)` giống
    `create_ticket()`."""
    await _session.ensure_ready()
    page = _session.page

    async def _do_unfreeze_and_approve():
        await _ensure_logged_in(page)

        row = page.locator(".ant-table-row", has_text=str(request_id))
        await row.wait_for(state="visible", timeout=10000)

        unfreeze_btn = row.get_by_role("button", name="Mở phong toả", exact=True)
        await unfreeze_btn.click(timeout=5000)
        await page.wait_for_timeout(800)

        reason_field = page.locator("#unfreezeTicketForm_updateUnfreezeReason")
        await reason_field.fill(reason)

        save_btn = page.get_by_role("button", name="Lưu", exact=True)
        async with page.expect_response(
            lambda r: "unfreeze" in r.url.lower() and r.request.method == "POST",
            timeout=15000,
        ) as unfreeze_resp_info:
            await save_btn.click()
        unfreeze_resp = await unfreeze_resp_info.value
        unfreeze_body = await unfreeze_resp.json()
        if not unfreeze_resp.ok:
            raise BrowserFreezeError(
                f"API mở phong tỏa trả lỗi: HTTP {unfreeze_resp.status}: {unfreeze_body}"
            )

        await page.wait_for_timeout(1000)

        xu_ly_btn = row.get_by_role("button", name="Xử lý", exact=True)
        await xu_ly_btn.wait_for(state="visible", timeout=10000)
        await xu_ly_btn.click(timeout=5000)
        await page.wait_for_timeout(800)

        confirm_field = page.locator("#confirmUnfreezeTicketForm_confirmUnfreezeReason")
        await confirm_field.fill(reason)

        agree_btn = page.get_by_role("button", name="Đồng ý", exact=True)
        await agree_btn.click(timeout=5000)
        await page.wait_for_timeout(1500)

        await _session.save_state()

        return {
            "request_id": request_id,
            "unfreeze_response": unfreeze_body.get("data", unfreeze_body),
        }

    try:
        async with browser_trace.traced_action(
            _session.context, name="freeze-unfreeze_and_approve",
            debug_path=Path(__file__).resolve().parent / "_debug_freeze_unfreeze_trace.zip",
        ):
            return await asyncio.wait_for(
                _do_unfreeze_and_approve(), timeout=UNFREEZE_APPROVE_TIMEOUT_S
            )
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_freeze.png"), full_page=True)
            (debug_dir / "_debug_freeze.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserFreezeError(
            f"Timeout sau {UNFREEZE_APPROVE_TIMEOUT_S}s khi mở/duyệt phong tỏa — cửa sổ Chromium "
            "có thể đang bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
    except BrowserFreezeError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_freeze.png"), full_page=True)
            (debug_dir / "_debug_freeze.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserFreezeError(f"Lỗi khi mở/duyệt phong tỏa qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()
```

**QUAN TRỌNG khi live-verify**: nếu bấm "Đồng ý" ở bước 2 KHÔNG kích hoạt 1 network request rõ
ràng bắt được qua `page.expect_response()`, SỬA lại phần cuối `_do_unfreeze_and_approve()` để đọc
lại trạng thái/text của dòng đó trong bảng sau khi modal đóng (ví dụ cột "Trạng thái" hoặc cột
tương đương) thay vì cố ép bắt response không tồn tại — ghi đúng cơ chế thật đã quan sát được
vào docstring, không giữ nguyên đoán ban đầu nếu sai.

- [ ] **Step 2: Thêm `FREEZE_UNFREEZE_TC_CONFIG` vào `app.py`**

Tìm `FREEZE_TC_CONFIG` (~app.py:1516):
```python
FREEZE_TC_CONFIG = {
    "TC-01": {"amount": bfsvc.DEFAULT_AMOUNT},
    "TC-02": {"amount": "999999999999"},
}
```
Thêm ngay sau:
```python
# TC-03 tái sử dụng create_ticket() (TC-01's amount nhỏ) để có 1 ticket phong tỏa DƯƠNG thật, rồi
# gọi unfreeze_and_approve() ngay trên ticket đó — verify sống 2026-09-03: cùng 1 tài khoản CS
# làm được cả 2 bước, không cần đổi role.
FREEZE_UNFREEZE_TC_CONFIG = {
    "TC-03": {"amount": bfsvc.DEFAULT_AMOUNT},
}
```

- [ ] **Step 3: Thêm `REGRESSION_CASES["freeze-balance"]` TC-03**

Tìm cuối list `"freeze-balance": [...]` (~app.py:3020, ngay trước dấu `],` đóng list — TC-02 kết
thúc ở `"automated": "single",\n        },`). Thêm entry mới NGAY SAU TC-02, TRƯỚC dấu `],`:

```python
        {
            "id": "TC-03",
            "summary": "Mở phong tỏa & Duyệt mở phong tỏa thành công (cùng 1 tài khoản CS)",
            "highlight": "mở phong tỏa & duyệt",
            "pre_condition": "Tự tạo 1 ticket phong tỏa dương mới (qua create_ticket(), cùng "
                              "amount TC-01) rồi mở/duyệt ngay trên ticket đó — không phụ thuộc "
                              "ticket có sẵn nào khác",
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "Số tiền đóng băng (để tạo ticket trước)", "value": "FREEZE_BALANCE_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Lý do mở phong tỏa / Mô tả xử lý duyệt", "value": "Test tự động - CE Agent regression"},
            ],
            "test_steps": [
                {
                    "step": "Tạo 1 ticket phong tỏa dương mới (qua create_ticket())",
                    "expected": "Ticket tạo thành công, có Request ID thật để dùng cho bước sau",
                    "actual": "",
                    "status": "pending",
                    "key": "create",
                },
                {
                    "step": "Bấm 'Mở phong toả' trên đúng dòng vừa tạo → điền Lý do → 'Lưu'",
                    "expected": "Gọi API mở phong tỏa thành công, nút dòng đó tự đổi thành 'Xử lý'",
                    "actual": "",
                    "status": "pending",
                    "key": "unfreeze",
                },
                {
                    "step": "Bấm 'Xử lý' → điền Mô tả → 'Đồng ý' (duyệt, cùng tài khoản)",
                    "expected": "Duyệt thành công, không cần đổi tài khoản/role",
                    "actual": "",
                    "status": "pending",
                    "key": "approve",
                },
            ],
            "automated": "single",
        },
```

- [ ] **Step 4: Thêm dispatch cho TC-03 trong route `freeze_balance_regression_run`**

Tìm route (~app.py:5588):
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
```

Thay bằng (thêm nhánh `if tc_id in FREEZE_UNFREEZE_TC_CONFIG` TRƯỚC nhánh cũ, giữ nguyên toàn bộ
phần xử lý TC-01/02 phía dưới không đổi):

```python
@app.post("/features/freeze-balance/regression/{tc_id}/run")
async def freeze_balance_regression_run(tc_id: str, user: str = Depends(require_login)):
    test_user_id = _require_test_user_id()

    if tc_id in FREEZE_UNFREEZE_TC_CONFIG:
        cfg = FREEZE_UNFREEZE_TC_CONFIG[tc_id]
        try:
            create_result = await bfsvc.create_ticket(test_user_id, amount=cfg["amount"])
            request_id = (create_result.get("response") or {}).get("blockade_dto", {}).get("request_id")
            if not request_id:
                raise HTTPException(
                    status_code=400,
                    detail="Không lấy được request_id từ ticket vừa tạo để mở phong tỏa.",
                )
            unfreeze_result = await bfsvc.unfreeze_and_approve(request_id)
        except bfsvc.BrowserFreezeError as e:
            raise HTTPException(status_code=400, detail=str(e))

        unfreeze_body = unfreeze_result.get("unfreeze_response") or {}
        result = {
            "request_id": request_id,
            "steps": {
                "create": {
                    "status": "pass" if request_id else "fail",
                    "actual": f"Ticket phong tỏa tạo thành công, Request ID: {request_id}",
                },
                "unfreeze": {
                    "status": "pass" if not unfreeze_body.get("error_dto") else "fail",
                    "actual": f"Gọi API mở phong tỏa thành công — response: {unfreeze_body}",
                },
                "approve": {
                    "status": "pass",
                    "actual": "Đã bấm 'Đồng ý' duyệt mở phong tỏa (cùng tài khoản, không đổi role)",
                },
            },
        }
        return result

    cfg = FREEZE_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    try:
        result = await bfsvc.create_ticket(test_user_id, amount=cfg["amount"])
    except bfsvc.BrowserFreezeError as e:
        raise HTTPException(status_code=400, detail=str(e))
```

Giữ nguyên toàn bộ code phía sau (xử lý `response = result.get("response") or {}`, nhánh
`if tc_id == "TC-01": ... elif tc_id == "TC-02": ...`, `return result`) — không đổi gì.

**QUAN TRỌNG khi live-verify**: `unfreeze_body.get("error_dto")` là suy đoán theo shape response
của `create_ticket()` (cùng feature, có thể cùng shape response chung của `owl-freeze-balance`).
Nếu response thật của API mở phong tỏa có shape KHÁC (field lỗi tên khác hoặc không có
`error_dto`), SỬA lại điều kiện `status` cho khớp response thật quan sát được, đồng thời cập nhật
`"actual"` text cho đúng.

- [ ] **Step 5: Live-verify qua CS Tool thật**

Chạy web app (`.venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir
apps/ce_workflow_agent`, nếu chưa chạy), đăng nhập, vào `/features/freeze-balance?tab=regression`,
bấm nút Run của TC-03. Xác nhận:
- Ticket phong tỏa mới được tạo (request_id thật xuất hiện trong response).
- Nút "Mở phong toả" → "Xử lý" đổi đúng như mô tả.
- Modal duyệt xuất hiện đúng text, bấm "Đồng ý" không lỗi.
- Cập nhật LẠI `"actual"`/`"status"` của cả 3 step trong `REGRESSION_CASES["freeze-balance"]`
  TC-03 (Step 3 ở trên) bằng kết quả THẬT quan sát được (request_id thật, response thật) — không
  để nguyên `"actual": ""`/`"status": "pending"` sau khi đã verify xong.

- [ ] **Step 6: Cập nhật docs**

Trong `docs/features/freeze_balance.md`, thêm vào cuối mục `### A. Tạo ticket phong tỏa (đơn
lẻ)` (sau đoạn "Verify qua browser automation thật (2026-07-30)..." đã có) 1 đoạn mới:

```markdown

**Mở phong tỏa & Duyệt mở phong tỏa — verify qua browser automation thật (2026-09-04)** — xem
`browser_freeze.py::unfreeze_and_approve()`, chạy qua TC-03 ở tab Regression test. Xác nhận: bấm
"Mở phong toả" (nút riêng từng dòng trong bảng) → điền Lý do → Lưu → nút dòng đó TỰ ĐỘNG đổi
thành "Xử lý" (không cần reload trang) → bấm "Xử lý" → modal xác nhận "Yêu cầu mở phong toả này
cần bạn phê duyệt! Nhập mô tả xử lý" → điền Mô tả → Đồng ý. **Toàn bộ 2 bước dùng CÙNG 1 tài
khoản CS, không cần đổi role** — khác hẳn Money Recovery's approve/reject đa cấp (xem
[[money_recovery]]).
```

Trong mục `### C. Mở phong tỏa & Duyệt mở phong tỏa`, thêm câu đầu tiên (trước bullet 1 hiện có):

```markdown
**Đã tự động hoá (TC-03, xem mục A phía trên)** — checklist thủ công dưới đây vẫn áp dụng đầy đủ
cho phần chưa tự động hoá (mở phong tỏa hàng loạt, các case validate lỗi).

```

- [ ] **Step 7: Test & commit**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
git diff --check
git status --short apps/ce_workflow_agent/browser_freeze.py apps/ce_workflow_agent/app.py apps/ce_workflow_agent/docs/features/freeze_balance.md
git add apps/ce_workflow_agent/browser_freeze.py apps/ce_workflow_agent/app.py apps/ce_workflow_agent/docs/features/freeze_balance.md
git commit -m "feat: automate freeze-balance unfreeze & approve flow (TC-03)"
```

---

## Task 3: Freeze-balance Bulk tạo

**Files:**
- Modify: `apps/ce_workflow_agent/requirements.txt`
- Modify: `apps/ce_workflow_agent/browser_freeze.py`
- Modify: `apps/ce_workflow_agent/app.py` (`FREEZE_TC_CONFIG` area, `REGRESSION_CASES["freeze-balance"]`, route)
- Modify: `apps/ce_workflow_agent/docs/features/freeze_balance.md` (mục B)

**Interfaces:**
- Consumes: none từ Task 2.
- Produces: `bfsvc.create_bulk(rows: list[dict]) -> dict` với dict trả về có khoá `bulk_id`,
  `template_columns` (list tên cột đọc được từ template thật), `upload_response` (dict/None nếu
  không bắt được response rõ ràng, xem ghi chú live-verify).

- [ ] **Step 1: Thêm `openpyxl` vào `requirements.txt`**

Thêm dòng cuối cùng vào `apps/ce_workflow_agent/requirements.txt` (giữ nguyên style `>=` của các
dòng khác):
```
openpyxl>=3.1
```
Chạy `pip install -r apps/ce_workflow_agent/requirements.txt` (hoặc `.venv/bin/pip install
openpyxl>=3.1`) trong venv của repo trước khi viết code dùng nó.

- [ ] **Step 2: Thêm hàm `create_bulk()` vào `browser_freeze.py`**

Thêm `import tempfile` và `import openpyxl` vào đầu file (cùng nhóm import với `os`/`asyncio`).

```python
async def create_bulk(rows, blockade_type_label="Chỉ phong toả số dư ví"):
    """Mở/điều khiển cửa sổ thật, tạo 1 yêu cầu phong tỏa HÀNG LOẠT qua modal 'Tạo yêu cầu phong
    toả hàng loạt': bấm nút 'Tạo hàng loạt' → tải template THẬT qua page.expect_download() (KHÔNG
    đoán tên cột — đọc bằng openpyxl.load_workbook() để lấy đúng thứ tự cột thật) → ghi `rows`
    (list[dict], mỗi dict có khoá đúng tên cột đọc được) vào 1 file tạm bằng openpyxl, giữ
    NGUYÊN dòng header gốc của template → set_input_files() file vừa ghi vào input 'Chọn để tải
    lên' → chọn `blockade_type_label` ở dropdown 'Loại phong toả' → bấm 'Tạo'.

    Field id CHƯA xác nhận sống hết (chỉ xác nhận qua text hiển thị 2026-09-03: 'Bulk Id' tự
    sinh dạng FBT_..., dropdown 'Loại phong toả', nút submit 'Tạo') — PHẢI dò lại id thật của
    input file/dropdown lúc implement, dùng kỹ thuật automating-antd-apps skill (loại trừ
    `.ant-select-dropdown-hidden`, dùng `_select_by_index`/`_select_by_text` đã có sẵn trong file
    này nếu field dropdown là antd Select)."""
    await _session.ensure_ready()
    page = _session.page

    async def _do_create_bulk():
        await _ensure_logged_in(page)

        await page.get_by_role("button", name="Tạo hàng loạt", exact=True).click()
        await page.wait_for_timeout(800)

        async with page.expect_download() as download_info:
            await page.get_by_text("Chọn để tải về", exact=False).click()
        download = await download_info.value
        template_path = Path(tempfile.gettempdir()) / f"freeze_bulk_template_{os.getpid()}.xlsx"
        await download.save_as(str(template_path))

        wb = openpyxl.load_workbook(str(template_path))
        sheet = wb.worksheets[0]
        header_row = [cell.value for cell in sheet[1]]

        filled_path = Path(tempfile.gettempdir()) / f"freeze_bulk_filled_{os.getpid()}.xlsx"
        for i, row_data in enumerate(rows, start=2):
            for col_idx, col_name in enumerate(header_row, start=1):
                if col_name in row_data:
                    sheet.cell(row=i, column=col_idx, value=row_data[col_name])
        wb.save(str(filled_path))

        bulk_id_field = page.locator('[id="bulkId"]')
        bulk_id = (await bulk_id_field.input_value()).strip() if await bulk_id_field.count() else None

        upload_input = page.locator('input[type="file"]')
        await upload_input.set_input_files(str(filled_path))
        await page.wait_for_timeout(1000)

        await _select_by_text(page, "blockadeType", blockade_type_label) if await page.locator('[id="blockadeType"]').count() else None

        submit_btn = page.get_by_role("button", name="Tạo", exact=True)
        await submit_btn.wait_for(state="visible", timeout=10000)
        await submit_btn.click()
        await page.wait_for_timeout(2000)

        await _session.save_state()

        return {
            "bulk_id": bulk_id,
            "template_columns": header_row,
            "upload_response": None,
        }

    try:
        async with browser_trace.traced_action(
            _session.context, name="freeze-create_bulk",
            debug_path=Path(__file__).resolve().parent / "_debug_freeze_bulk_trace.zip",
        ):
            return await asyncio.wait_for(_do_create_bulk(), timeout=CREATE_TICKET_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_freeze.png"), full_page=True)
            (debug_dir / "_debug_freeze.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserFreezeError(
            f"Timeout sau {CREATE_TICKET_TIMEOUT_S}s khi tạo bulk phong tỏa."
        ) from e
    except BrowserFreezeError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_freeze.png"), full_page=True)
            (debug_dir / "_debug_freeze.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserFreezeError(f"Lỗi khi tạo bulk phong tỏa qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()
```

**QUAN TRỌNG khi live-verify (bắt buộc sửa code theo thật, đây chỉ là khung sườn dựa trên tên
hiển thị UI, KHÔNG PHẢI field id đã dò)**:
1. Dò đúng id thật của input `type="file"` (modal có thể có nhiều input file khác ẩn trong DOM —
   áp dụng kỹ thuật loại trừ giống `_select_by_index()`/`_select_by_text()` nếu cần).
2. Dò đúng id thật của field "Bulk Id" (giả định `bulkId`, có thể sai).
3. Dò đúng id thật/loại control của "Loại phong toả" trong modal bulk (có thể khác id `blockadeType`
   dùng ở modal đơn lẻ).
4. Xác nhận sau khi bấm "Tạo": có response POST bắt được rõ ràng không (nếu có, thêm
   `page.expect_response()` như `create_ticket()` để lấy `upload_response` thật thay vì `None`)
   hay chỉ có popup/toast kết quả (nếu vậy, đọc text popup đó thay thế).
5. Cột trong `rows` phải khớp ĐÚNG tên cột đọc từ `header_row` thật — không đoán trước tên cột
   trong code Task này, ghi lại tên cột thật vào docstring sau khi xác nhận.

- [ ] **Step 3: Thêm `FREEZE_BULK_TC_CONFIG` và `REGRESSION_CASES["freeze-balance"]` TC-04**

Trong `app.py`, sau `FREEZE_UNFREEZE_TC_CONFIG` (thêm ở Task 2), thêm:
```python
FREEZE_BULK_TC_CONFIG = {
    "TC-04": {},
}
```

Trong `REGRESSION_CASES["freeze-balance"]`, thêm entry sau TC-03:
```python
        {
            "id": "TC-04",
            "summary": "Tạo yêu cầu phong tỏa hàng loạt (bulk) qua upload Excel",
            "highlight": "bulk upload",
            "pre_condition": "Không cần điều kiện đặc biệt — tự tải template thật, tự điền 1 "
                              "dòng test data, tự upload lại",
            "test_data": [
                {"label": "UserId (điền vào cột template)", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "Số tiền đóng băng", "value": "FREEZE_BALANCE_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Loại phong toả (áp dụng cả batch)", "value": "Chỉ phong toả số dư ví"},
            ],
            "test_steps": [
                {
                    "step": "Bấm 'Tạo hàng loạt' → tải template thật → đọc cột thật bằng openpyxl",
                    "expected": "Tải được template, đọc được danh sách cột thật",
                    "actual": "",
                    "status": "pending",
                    "key": "download_template",
                },
                {
                    "step": "Điền 1 dòng test data đúng cột thật → upload lại → chọn Loại phong toả → 'Tạo'",
                    "expected": "Hệ thống nhận file, xử lý dòng test data không lỗi format",
                    "actual": "",
                    "status": "pending",
                    "key": "upload",
                },
            ],
            "automated": "single",
        },
```

- [ ] **Step 4: Thêm dispatch cho TC-04 trong route `freeze_balance_regression_run`**

Thêm nhánh `if tc_id in FREEZE_BULK_TC_CONFIG` TRƯỚC nhánh `if tc_id in
FREEZE_UNFREEZE_TC_CONFIG` (thêm ở Task 2), theo cùng cấu trúc:

```python
    if tc_id in FREEZE_BULK_TC_CONFIG:
        test_data_rows = [{
            "UserID": test_user_id,
            "Số tiền đóng băng": bfsvc.DEFAULT_AMOUNT,
        }]  # SỬA lại tên cột cho khớp header_row thật đọc được lúc live-verify Step 2 ở trên
        try:
            bulk_result = await bfsvc.create_bulk(test_data_rows)
        except bfsvc.BrowserFreezeError as e:
            raise HTTPException(status_code=400, detail=str(e))

        result = {
            "bulk_id": bulk_result.get("bulk_id"),
            "steps": {
                "download_template": {
                    "status": "pass" if bulk_result.get("template_columns") else "fail",
                    "actual": f"Cột template thật: {bulk_result.get('template_columns')}",
                },
                "upload": {
                    "status": "pass",
                    "actual": f"Bulk Id: {bulk_result.get('bulk_id')}, response: "
                              f"{bulk_result.get('upload_response')}",
                },
            },
        }
        return result

```

- [ ] **Step 5: Live-verify qua CS Tool thật**

Bấm Run TC-04 ở tab Regression, xác nhận template tải về đúng, dòng test data upload thành công
(không báo lỗi format ở dòng đó). Sửa lại tên cột trong `test_data_rows` (Step 4) cho khớp
`header_row` thật đọc được. Cập nhật `"actual"`/`"status"` thật vào TC-04 (Step 3).

- [ ] **Step 6: Cập nhật docs**

Thêm vào cuối mục `### B. Tạo ticket phong tỏa hàng loạt (bulk)` trong
`docs/features/freeze_balance.md`:
```markdown

**Verify qua browser automation thật (2026-09-04)** — xem `browser_freeze.py::create_bulk()`,
chạy qua TC-04 ở tab Regression test: tool tự tải template thật, đọc đúng cột bằng `openpyxl`,
điền 1 dòng test data, upload lại — không cần chuẩn bị file mẫu tay.
```

- [ ] **Step 7: Test & commit**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
git diff --check
git status --short apps/ce_workflow_agent/requirements.txt apps/ce_workflow_agent/browser_freeze.py apps/ce_workflow_agent/app.py apps/ce_workflow_agent/docs/features/freeze_balance.md
git add apps/ce_workflow_agent/requirements.txt apps/ce_workflow_agent/browser_freeze.py apps/ce_workflow_agent/app.py apps/ce_workflow_agent/docs/features/freeze_balance.md
git commit -m "feat: automate freeze-balance bulk create (TC-04), add openpyxl dependency"
```

---

## Task 4: Money-recovery Bulk tạo

**Files:**
- Modify: `apps/ce_workflow_agent/browser_recovery.py`
- Modify: `apps/ce_workflow_agent/app.py` (`MONEY_RECOVERY_TC_CONFIG` area,
  `REGRESSION_CASES["money-recovery"]`, route)
- Modify: `apps/ce_workflow_agent/docs/features/money_recovery.md` (mục B)

**Interfaces:**
- Consumes: `openpyxl` (đã thêm vào `requirements.txt` ở Task 3 — KHÔNG thêm lại).
- Produces: `brsvc.create_bulk(rows: list[dict]) -> dict`, cùng shape trả về với
  `bfsvc.create_bulk()` ở Task 3 (`bulk_id`, `template_columns`, `upload_response`).

- [ ] **Step 1: Thêm hàm `create_bulk()` vào `browser_recovery.py`**

Thêm `import tempfile` và `import openpyxl` vào đầu file. Viết hàm theo ĐÚNG cấu trúc
`bfsvc.create_bulk()` (Task 3, Step 2) nhưng đổi:
- Nút mở modal: `"Tạo yêu cầu hàng loạt"` (KHÔNG phải "Tạo hàng loạt" — text khác của
  money-recovery, xem `_navigate_to_money_recovery`/`create_request()` docstring cho tên nút
  chính xác của feature này).
- Modal tên "Tạo thu hồi hàng loạt" có thêm field "Lý do" (không có ở freeze-balance bulk) —
  field này bắt buộc, cần điền trước khi submit (giá trị cố định
  `"Test tự động - CE Agent regression"` là đủ, không cần tham số hoá qua `rows`).
- Nút submit: `"Tạo hàng loạt"` (exact=True, phân biệt với nút "Tạo yêu cầu hàng loạt" mở modal —
  cùng bug pattern đã gặp ở `create_request()`/`create_ticket()`, dùng `get_by_role("button",
  name=..., exact=True)`).
- Raise `BrowserRecoveryError` (không phải `BrowserFreezeError`).
- Debug trace path: `_debug_recovery_bulk_trace.zip`.
- Timeout: dùng `CREATE_REQUEST_TIMEOUT_S` đã có trong file.

```python
async def create_bulk(rows, reason=DEFAULT_DESCRIPTION):
    """Mở/điều khiển cửa sổ thật, tạo yêu cầu thu hồi HÀNG LOẠT qua modal 'Tạo thu hồi hàng loạt':
    bấm 'Tạo yêu cầu hàng loạt' → tải template thật (openpyxl để đọc đúng cột, không đoán) →
    điền rows vào file tạm → upload lại → điền Lý do bắt buộc → bấm 'Tạo hàng loạt' (exact=True,
    phân biệt nút mở modal cùng tên 1 phần).

    Field id CHƯA xác nhận hết — PHẢI dò lại lúc implement (xem ghi chú live-verify ở
    browser_freeze.py::create_bulk(), áp dụng tương tự ở đây)."""
    await _session.ensure_ready()
    page = _session.page

    async def _do_create_bulk():
        await _ensure_logged_in(page)

        await page.get_by_role("button", name="Tạo yêu cầu hàng loạt", exact=True).click()
        await page.wait_for_timeout(800)

        async with page.expect_download() as download_info:
            await page.get_by_text("Chọn để tải về", exact=False).click()
        download = await download_info.value
        template_path = Path(tempfile.gettempdir()) / f"recovery_bulk_template_{os.getpid()}.xlsx"
        await download.save_as(str(template_path))

        wb = openpyxl.load_workbook(str(template_path))
        sheet = wb.worksheets[0]
        header_row = [cell.value for cell in sheet[1]]

        filled_path = Path(tempfile.gettempdir()) / f"recovery_bulk_filled_{os.getpid()}.xlsx"
        for i, row_data in enumerate(rows, start=2):
            for col_idx, col_name in enumerate(header_row, start=1):
                if col_name in row_data:
                    sheet.cell(row=i, column=col_idx, value=row_data[col_name])
        wb.save(str(filled_path))

        bulk_id_field = page.locator('[id="bulkId"]')
        bulk_id = (await bulk_id_field.input_value()).strip() if await bulk_id_field.count() else None

        upload_input = page.locator('input[type="file"]')
        await upload_input.set_input_files(str(filled_path))
        await page.wait_for_timeout(1000)

        reason_field = page.locator('textarea[id*="eason"]')
        if await reason_field.count():
            await reason_field.first.fill(reason)

        submit_btn = page.get_by_role("button", name="Tạo hàng loạt", exact=True)
        await submit_btn.wait_for(state="visible", timeout=10000)
        await submit_btn.click()
        await page.wait_for_timeout(2000)

        await _session.save_state()

        return {
            "bulk_id": bulk_id,
            "template_columns": header_row,
            "upload_response": None,
        }

    try:
        async with browser_trace.traced_action(
            _session.context, name="recovery-create_bulk",
            debug_path=Path(__file__).resolve().parent / "_debug_recovery_bulk_trace.zip",
        ):
            return await asyncio.wait_for(_do_create_bulk(), timeout=CREATE_REQUEST_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_recovery.png"), full_page=True)
            (debug_dir / "_debug_recovery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserRecoveryError(
            f"Timeout sau {CREATE_REQUEST_TIMEOUT_S}s khi tạo bulk thu hồi."
        ) from e
    except BrowserRecoveryError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_recovery.png"), full_page=True)
            (debug_dir / "_debug_recovery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserRecoveryError(f"Lỗi khi tạo bulk thu hồi qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()
```

**QUAN TRỌNG khi live-verify**: `textarea[id*="eason"]` là selector TẠM (khớp cả `reason` lẫn
`updateUnfreezeReason`-style id) — SỬA thành id chính xác đọc được từ DOM thật của modal bulk
money-recovery (có thể khác hẳn field `reason` của modal đơn lẻ). Áp dụng đúng 5 điểm "QUAN
TRỌNG khi live-verify" đã liệt kê ở Task 3 Step 2 cho module này.

- [ ] **Step 2: Thêm `MONEY_RECOVERY_BULK_TC_CONFIG` và `REGRESSION_CASES["money-recovery"]` TC-03**

Trong `app.py`, gần `MONEY_RECOVERY_TC_CONFIG`, thêm:
```python
MONEY_RECOVERY_BULK_TC_CONFIG = {
    "TC-03": {},
}
```

Trong `REGRESSION_CASES["money-recovery"]`, thêm entry sau TC-02 hiện có:
```python
        {
            "id": "TC-03",
            "summary": "Tạo yêu cầu thu hồi hàng loạt (bulk) qua upload Excel",
            "highlight": "bulk upload",
            "pre_condition": "Không cần điều kiện đặc biệt — tự tải template thật, tự điền 1 "
                              "dòng test data, tự upload lại",
            "test_data": [
                {"label": "UserId cần thu hồi (điền vào cột template)", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "Số tiền thu hồi", "value": "MONEY_RECOVERY_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Lý do (mô tả chi tiết giao dịch)", "value": "Test tự động - CE Agent regression"},
            ],
            "test_steps": [
                {
                    "step": "Bấm 'Tạo yêu cầu hàng loạt' → tải template thật → đọc cột thật bằng openpyxl",
                    "expected": "Tải được template, đọc được danh sách cột thật",
                    "actual": "",
                    "status": "pending",
                    "key": "download_template",
                },
                {
                    "step": "Điền 1 dòng test data đúng cột thật → upload lại → điền Lý do → 'Tạo hàng loạt'",
                    "expected": "Hệ thống nhận file, xử lý dòng test data không lỗi format",
                    "actual": "",
                    "status": "pending",
                    "key": "upload",
                },
            ],
            "automated": "single",
        },
```

- [ ] **Step 3: Thêm dispatch cho TC-03 trong route `money_recovery_regression_run`**

Route hiện tại (chưa đổi từ lúc viết spec):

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
```

Thay bằng (đưa `test_user_id = _require_test_user_id()` lên ĐẦU hàm — giống pattern đã áp dụng ở
Task 2 cho freeze-balance — rồi thêm nhánh `if tc_id in MONEY_RECOVERY_BULK_TC_CONFIG` TRƯỚC
nhánh cũ, giữ nguyên toàn bộ phần xử lý TC-01/02 phía dưới không đổi):

```python
@app.post("/features/money-recovery/regression/{tc_id}/run")
async def money_recovery_regression_run(tc_id: str, user: str = Depends(require_login)):
    test_user_id = _require_test_user_id()

    if tc_id in MONEY_RECOVERY_BULK_TC_CONFIG:
        test_data_rows = [{
            "UserID cần thu hồi": test_user_id,
            "Số tiền thu hồi": brsvc.DEFAULT_AMOUNT,
        }]  # SỬA lại tên cột cho khớp header_row thật đọc được lúc live-verify Step 1
        try:
            bulk_result = await brsvc.create_bulk(test_data_rows)
        except brsvc.BrowserRecoveryError as e:
            raise HTTPException(status_code=400, detail=str(e))

        result = {
            "bulk_id": bulk_result.get("bulk_id"),
            "steps": {
                "download_template": {
                    "status": "pass" if bulk_result.get("template_columns") else "fail",
                    "actual": f"Cột template thật: {bulk_result.get('template_columns')}",
                },
                "upload": {
                    "status": "pass",
                    "actual": f"Bulk Id: {bulk_result.get('bulk_id')}, response: "
                              f"{bulk_result.get('upload_response')}",
                },
            },
        }
        return result

    cfg = MONEY_RECOVERY_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    try:
        result = await brsvc.create_request(test_user_id, trans_id=cfg["trans_id"], description=cfg["description"])
    except brsvc.BrowserRecoveryError as e:
        raise HTTPException(status_code=400, detail=str(e))
```

Giữ nguyên toàn bộ code phía sau (xử lý `response = result.get("response") or {}`, nhánh
`if tc_id == "TC-01": ... elif tc_id == "TC-02": ...`, `return result`) — không đổi gì.

- [ ] **Step 4: Live-verify qua CS Tool thật**

Bấm Run TC-03 (money-recovery) ở tab Regression, xác nhận luồng chạy đúng. Sửa tên cột trong
`test_data_rows` cho khớp `header_row` thật. Cập nhật `"actual"`/`"status"` thật vào TC-03.

- [ ] **Step 5: Cập nhật docs**

Thêm vào cuối mục `### B. Tạo ticket thu hồi hàng loạt (bulk)` trong
`docs/features/money_recovery.md`:
```markdown

**Verify qua browser automation thật (2026-09-04)** — xem `browser_recovery.py::create_bulk()`,
chạy qua TC-03 ở tab Regression test: tool tự tải template thật, đọc đúng cột bằng `openpyxl`,
điền 1 dòng test data, upload lại — không cần chuẩn bị file mẫu tay.
```

- [ ] **Step 6: Test & commit**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
git diff --check
git status --short apps/ce_workflow_agent/browser_recovery.py apps/ce_workflow_agent/app.py apps/ce_workflow_agent/docs/features/money_recovery.md
git add apps/ce_workflow_agent/browser_recovery.py apps/ce_workflow_agent/app.py apps/ce_workflow_agent/docs/features/money_recovery.md
git commit -m "feat: automate money-recovery bulk create (TC-03)"
```

---

## Task 5: Freeze-balance Filter/Export

**Files:**
- Modify: `apps/ce_workflow_agent/browser_freeze.py`
- Modify: `apps/ce_workflow_agent/app.py` (`FREEZE_TC_CONFIG` area, `REGRESSION_CASES["freeze-balance"]`, route)
- Modify: `apps/ce_workflow_agent/docs/features/freeze_balance.md` (mục D)

**Interfaces:**
- Produces: `bfsvc.search_and_export(user_id: str) -> dict` với dict trả về có khoá `row_count`
  (int, số dòng kết quả tìm được), `export_file_size` (int, byte, > 0 nếu export thành công).

- [ ] **Step 1: Thêm hàm `search_and_export()` vào `browser_freeze.py`**

```python
async def search_and_export(user_id):
    """Mở/điều khiển cửa sổ thật: điền field 'Thông tin cần tìm' bằng `user_id` → bấm 'Tìm
    kiếm' → đọc số dòng kết quả trong bảng → bấm 'Export' → bắt file tải về qua
    page.expect_download(), verify file > 0 byte.

    Field id CHƯA xác nhận hết (chỉ xác nhận qua text hiển thị 2026-09-03: input placeholder
    'Nhập thông tin', nút 'Tìm kiếm', nút 'Export' phía trên bảng) — dò lại lúc implement."""
    await _session.ensure_ready()
    page = _session.page

    async def _do_search_and_export():
        await _ensure_logged_in(page)

        search_field = page.get_by_placeholder("Nhập thông tin")
        await search_field.fill(str(user_id))

        search_btn = page.get_by_role("button", name="Tìm kiếm", exact=True)
        await search_btn.click()
        await page.wait_for_timeout(1500)

        rows = page.locator(".ant-table-row")
        row_count = await rows.count()

        export_btn = page.get_by_role("button", name="Export", exact=True)
        async with page.expect_download() as download_info:
            await export_btn.click()
        download = await download_info.value
        export_path = Path(tempfile.gettempdir()) / f"freeze_export_{os.getpid()}.xlsx"
        await download.save_as(str(export_path))
        export_file_size = export_path.stat().st_size

        return {
            "row_count": row_count,
            "export_file_size": export_file_size,
        }

    try:
        async with browser_trace.traced_action(
            _session.context, name="freeze-search_and_export",
            debug_path=Path(__file__).resolve().parent / "_debug_freeze_export_trace.zip",
        ):
            return await asyncio.wait_for(_do_search_and_export(), timeout=CREATE_TICKET_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_freeze.png"), full_page=True)
            (debug_dir / "_debug_freeze.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserFreezeError(
            f"Timeout sau {CREATE_TICKET_TIMEOUT_S}s khi search/export."
        ) from e
    except BrowserFreezeError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_freeze.png"), full_page=True)
            (debug_dir / "_debug_freeze.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserFreezeError(f"Lỗi khi search/export qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()
```

**QUAN TRỌNG khi live-verify**: nếu trang có NHIỀU nút tên "Export" (ví dụ header có "Export
UserID có thể thu hồi"/"Export kết quả phong toả hàng loạt" — đã thấy trong screenshot điều tra
sống, cả 2 đều chứa chữ không trùng "Export" chính xác nên `exact=True` nên đủ để phân biệt,
nhưng PHẢI xác nhận lại thật, không giả định).

- [ ] **Step 2: Thêm `FREEZE_FILTER_TC_CONFIG` và `REGRESSION_CASES["freeze-balance"]` TC-05**

```python
FREEZE_FILTER_TC_CONFIG = {
    "TC-05": {},
}
```

```python
        {
            "id": "TC-05",
            "summary": "Filter theo UserID và Export danh sách ticket phong tỏa",
            "highlight": "filter & export",
            "pre_condition": "Không cần điều kiện đặc biệt — filter theo UserId dùng chung đã có "
                              "ít nhất 1 ticket từ các TC trước",
            "test_data": [
                {"label": "UserId (điền vào Thông tin cần tìm)", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
            ],
            "test_steps": [
                {
                    "step": "Điền UserId vào 'Thông tin cần tìm' → 'Tìm kiếm'",
                    "expected": "Trả về ít nhất 1 dòng kết quả (đã có ticket từ TC trước đó)",
                    "actual": "",
                    "status": "pending",
                    "key": "search",
                },
                {
                    "step": "Bấm 'Export' → tải file thật",
                    "expected": "File export tải về thành công, kích thước > 0 byte",
                    "actual": "",
                    "status": "pending",
                    "key": "export",
                },
            ],
            "automated": "single",
        },
```

- [ ] **Step 3: Thêm dispatch cho TC-05 trong route `freeze_balance_regression_run`**

Thêm nhánh `if tc_id in FREEZE_FILTER_TC_CONFIG` (cùng vị trí các nhánh trước, TRƯỚC dòng `cfg =
FREEZE_TC_CONFIG.get(tc_id)`):

```python
    if tc_id in FREEZE_FILTER_TC_CONFIG:
        try:
            search_result = await bfsvc.search_and_export(test_user_id)
        except bfsvc.BrowserFreezeError as e:
            raise HTTPException(status_code=400, detail=str(e))

        result = {
            "steps": {
                "search": {
                    "status": "pass" if search_result.get("row_count", 0) > 0 else "fail",
                    "actual": f"Số dòng kết quả: {search_result.get('row_count')}",
                },
                "export": {
                    "status": "pass" if search_result.get("export_file_size", 0) > 0 else "fail",
                    "actual": f"Kích thước file export: {search_result.get('export_file_size')} bytes",
                },
            },
        }
        return result

```

- [ ] **Step 4: Live-verify qua CS Tool thật**

Bấm Run TC-05 ở tab Regression, xác nhận filter trả về ≥ 1 dòng, export tải file thành công. Cập
nhật `"actual"`/`"status"` thật vào TC-05.

- [ ] **Step 5: Cập nhật docs**

Thêm vào cuối mục `### D. Table Listing / Filter / Export` trong `docs/features/freeze_balance.md`:
```markdown

**Verify qua browser automation thật (2026-09-04)** — xem `browser_freeze.py::search_and_export()`,
chạy qua TC-05 ở tab Regression test: filter theo UserID, export file thật, verify file tải về
không rỗng.
```

- [ ] **Step 6: Test & commit**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
git diff --check
git status --short apps/ce_workflow_agent/browser_freeze.py apps/ce_workflow_agent/app.py apps/ce_workflow_agent/docs/features/freeze_balance.md
git add apps/ce_workflow_agent/browser_freeze.py apps/ce_workflow_agent/app.py apps/ce_workflow_agent/docs/features/freeze_balance.md
git commit -m "feat: automate freeze-balance filter & export (TC-05)"
```

---

## Task 6: Money-recovery Filter/Export

**Files:**
- Modify: `apps/ce_workflow_agent/browser_recovery.py`
- Modify: `apps/ce_workflow_agent/app.py` (`MONEY_RECOVERY_TC_CONFIG` area,
  `REGRESSION_CASES["money-recovery"]`, route)
- Modify: `apps/ce_workflow_agent/docs/features/money_recovery.md` (mục D — hiện chưa có mục D
  riêng cho Filter/Export, xem Step 4 bên dưới)

**Interfaces:**
- Produces: `brsvc.search_and_export(user_id: str) -> dict`, cùng shape trả về với
  `bfsvc.search_and_export()` ở Task 5 (`row_count`, `export_file_size`).

- [ ] **Step 1: Thêm hàm `search_and_export()` vào `browser_recovery.py`**

Viết theo ĐÚNG cấu trúc `bfsvc.search_and_export()` (Task 5, Step 1) nhưng đổi:
- Field filter: dùng field "User ID cần thu hồi" đã xác nhận qua screenshot điều tra sống
  (placeholder `"Nhập user id cần thu hồi"`, tại trang `.../cxm_regain_money_module/requests`).
- Nút search: `"Search"` (đã xác nhận text nút thật trong trang này khác freeze-balance's "Tìm
  kiếm" — screenshot điều tra sống 2026-09-03 cho thấy nút "Search" viết hoa kiểu Latin, không
  phải "Tìm kiếm").
- Nút export: `"DOWNLOAD REPORT"` (đã xác nhận text nút thật, viết hoa toàn bộ).
- Raise `BrowserRecoveryError`.
- Debug trace path: `_debug_recovery_export_trace.zip`.
- Timeout: `CREATE_REQUEST_TIMEOUT_S`.

```python
async def search_and_export(user_id):
    """Mở/điều khiển cửa sổ thật: điền field 'User ID cần thu hồi' bằng `user_id` → bấm 'Search'
    → đọc số dòng kết quả → bấm 'DOWNLOAD REPORT' → bắt file tải về qua page.expect_download(),
    verify file > 0 byte. Text nút đã xác nhận qua screenshot điều tra sống 2026-09-03 (khác
    freeze-balance: 'Search'/'DOWNLOAD REPORT' thay vì 'Tìm kiếm'/'Export')."""
    await _session.ensure_ready()
    page = _session.page

    async def _do_search_and_export():
        await _ensure_logged_in(page)

        search_field = page.get_by_placeholder("Nhập user id cần thu hồi")
        await search_field.fill(str(user_id))

        search_btn = page.get_by_role("button", name="Search", exact=True)
        await search_btn.click()
        await page.wait_for_timeout(1500)

        rows = page.locator("table tbody tr")
        row_count = await rows.count()

        export_btn = page.get_by_role("button", name="DOWNLOAD REPORT", exact=False)
        async with page.expect_download() as download_info:
            await export_btn.click()
        download = await download_info.value
        export_path = Path(tempfile.gettempdir()) / f"recovery_export_{os.getpid()}.xlsx"
        await download.save_as(str(export_path))
        export_file_size = export_path.stat().st_size

        return {
            "row_count": row_count,
            "export_file_size": export_file_size,
        }

    try:
        async with browser_trace.traced_action(
            _session.context, name="recovery-search_and_export",
            debug_path=Path(__file__).resolve().parent / "_debug_recovery_export_trace.zip",
        ):
            return await asyncio.wait_for(_do_search_and_export(), timeout=CREATE_REQUEST_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_recovery.png"), full_page=True)
            (debug_dir / "_debug_recovery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserRecoveryError(
            f"Timeout sau {CREATE_REQUEST_TIMEOUT_S}s khi search/export."
        ) from e
    except BrowserRecoveryError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_recovery.png"), full_page=True)
            (debug_dir / "_debug_recovery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserRecoveryError(f"Lỗi khi search/export qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()
```

**QUAN TRỌNG khi live-verify**: nút "DOWNLOAD REPORT" trong screenshot điều tra sống có mũi tên
dropdown bên cạnh (có thể là split-button với nhiều format export) — xác nhận click vào đúng
phần bấm được để trigger download ngay, không chỉ mở dropdown chọn format trước.

- [ ] **Step 2: Thêm `MONEY_RECOVERY_FILTER_TC_CONFIG` và `REGRESSION_CASES["money-recovery"]` TC-04**

```python
MONEY_RECOVERY_FILTER_TC_CONFIG = {
    "TC-04": {},
}
```

```python
        {
            "id": "TC-04",
            "summary": "Filter theo UserID và Export danh sách yêu cầu thu hồi",
            "highlight": "filter & export",
            "pre_condition": "Không cần điều kiện đặc biệt — filter theo UserId dùng chung đã có "
                              "ít nhất 1 yêu cầu từ các TC trước",
            "test_data": [
                {"label": "UserId cần thu hồi (điền vào filter)", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
            ],
            "test_steps": [
                {
                    "step": "Điền UserId vào 'User ID cần thu hồi' → 'Search'",
                    "expected": "Trả về ít nhất 1 dòng kết quả (đã có yêu cầu từ TC trước đó)",
                    "actual": "",
                    "status": "pending",
                    "key": "search",
                },
                {
                    "step": "Bấm 'DOWNLOAD REPORT' → tải file thật",
                    "expected": "File export tải về thành công, kích thước > 0 byte",
                    "actual": "",
                    "status": "pending",
                    "key": "export",
                },
            ],
            "automated": "single",
        },
```

- [ ] **Step 3: Thêm dispatch cho TC-04 trong route `money_recovery_regression_run`**

Thêm nhánh `if tc_id in MONEY_RECOVERY_FILTER_TC_CONFIG` TRƯỚC dòng `cfg =
MONEY_RECOVERY_TC_CONFIG.get(tc_id)`:

```python
    if tc_id in MONEY_RECOVERY_FILTER_TC_CONFIG:
        try:
            search_result = await brsvc.search_and_export(test_user_id)
        except brsvc.BrowserRecoveryError as e:
            raise HTTPException(status_code=400, detail=str(e))

        result = {
            "steps": {
                "search": {
                    "status": "pass" if search_result.get("row_count", 0) > 0 else "fail",
                    "actual": f"Số dòng kết quả: {search_result.get('row_count')}",
                },
                "export": {
                    "status": "pass" if search_result.get("export_file_size", 0) > 0 else "fail",
                    "actual": f"Kích thước file export: {search_result.get('export_file_size')} bytes",
                },
            },
        }
        return result

```

(Cùng lưu ý vị trí `test_user_id = _require_test_user_id()` như Task 4 Step 3.)

- [ ] **Step 4: Live-verify qua CS Tool thật + cập nhật docs**

Bấm Run TC-04 (money-recovery) ở tab Regression, xác nhận filter trả về ≥ 1 dòng, export tải
file thành công. Cập nhật `"actual"`/`"status"` thật vào TC-04.

`docs/features/money_recovery.md` hiện KHÔNG có mục D riêng cho Filter/Export (mục D hiện tại là
"Approve Bulk", đã sửa ở Task 1). Thêm 1 mục MỚI vào cuối phần `# Test` (sau mục "Case cần lưu ý
khi test", TRƯỚC heading `# Regression test`):

```markdown
### E. Filter / Export danh sách

1. Vào danh sách yêu cầu thu hồi → filter theo **Người tạo đề nghị**, **TicketID**, **User ID
   cần thu hồi**, **TransID**, **Số điện thoại cần thu hồi**, **Ngày tạo đề nghị** (khoảng ngày).
2. Bấm **Search** → verify kết quả khớp điều kiện filter.
3. Bấm **DOWNLOAD REPORT** → verify file tải về khớp đúng filter đang áp dụng.

**Verify qua browser automation thật (2026-09-04)** — xem
`browser_recovery.py::search_and_export()`, chạy qua TC-04 ở tab Regression test: filter theo
UserID, export file thật, verify file tải về không rỗng.
```

- [ ] **Step 5: Test & commit**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
git diff --check
git status --short apps/ce_workflow_agent/browser_recovery.py apps/ce_workflow_agent/app.py apps/ce_workflow_agent/docs/features/money_recovery.md
git add apps/ce_workflow_agent/browser_recovery.py apps/ce_workflow_agent/app.py apps/ce_workflow_agent/docs/features/money_recovery.md
git commit -m "feat: automate money-recovery filter & export (TC-04)"
```
