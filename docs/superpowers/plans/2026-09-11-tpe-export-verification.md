# TPE Export Verification (PDF/Excel) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add 2 new automated regression cases to `tpe-transaction` — TC-10 (export to PDF) and
TC-11 (export to Excel) — that search by UserID, export the results, read the exported file back,
and verify the file's row count and first-row values (UserID/Trạng thái) match what the UI shows.

**Architecture:** 2 new `browser_tpe.py` functions (`search_and_export_pdf`,
`search_and_export_excel`) perform their own inline search (same DOM interaction
`search_transactions()` already uses, hardcoded to `info_type="UserID"`) then click the export
button, download the file, and parse it back (`pdfplumber` for PDF — new dependency; `openpyxl`
for Excel — already a dependency). 2 new step-builder functions in `app.py` turn the raw
UI-vs-file data into pass/fail steps, wired into `tpe_transaction_regression_run()` via a new
`TPE_EXPORT_TC_CONFIG` dispatch dict, checked before the existing `TPE_TC_CONFIG` fallback.

**Tech Stack:** Playwright (existing), `openpyxl` (existing dependency), `pdfplumber` (new
dependency), `unittest`.

## Global Constraints

- **DOM locators in this plan are UNVERIFIED against the live CS Tool.** They follow this
  codebase's established conventions (`get_by_role("button", name=..., exact=True)`, the same
  antd-dropdown-hidden-panel-avoidance pattern `search_transactions()` already uses) but were
  written without a live browser session. Every other `browser_*.py` module in this repo went
  through exactly this: code written to convention, then corrected after one real run, with the
  docstring updated to say what was actually found (grep for "Verify thật ngày" in
  `browser_tpe.py`/`browser_freeze.py`/etc. for the established phrasing). Do NOT treat this
  plan's code as verified — the final task explicitly hands off a live-verification step to a
  human operator, and no task should claim these functions "work" beyond "compiles and the
  unit-testable logic around them is covered."
- TC-10 is the PDF export case, TC-11 is the Excel export case — do not swap these ids.
- Excel comparison is exact (cell values via `openpyxl`, since `.xlsx` has reliable structure).
  PDF comparison is substring-based (does the UI's UserID/Trạng thái value appear anywhere in
  the PDF's extracted text) — deliberately more lenient, since PDF table extraction can't be
  assumed reliable. Do not make PDF comparison stricter than this without a real PDF to test
  against first.
- TC-10/TC-11's only overridable field is `user_id` (mirroring TC-01) — the export format itself
  is not overridable, it's what defines each TC (same reasoning already applied to `info_type`
  for TC-01..09).
- Do not modify `freeze-balance`/`money-recovery`'s existing export TCs (TC-05/TC-04) — their
  "file > 0 byte" verification level is intentionally being left as-is; this plan does not
  retrofit them.
- Spec reference: `docs/superpowers/specs/2026-09-11-tpe-export-verification-design.md`.

---

## File Structure

- `apps/ce_workflow_agent/browser_tpe.py` — 2 new functions.
- `apps/ce_workflow_agent/requirements.txt` — add `pdfplumber`.
- `apps/ce_workflow_agent/app.py` — `TPE_EXPORT_TC_CONFIG`, 2 new `TPE_TC_OVERRIDE_FIELDS`
  entries, `_tpe_export_scaffold_test_steps()`, 2 new `REGRESSION_CASES["tpe-transaction"]`
  entries, `_tpe_excel_export_steps()`/`_tpe_pdf_export_steps()`, route wiring.
- `apps/ce_workflow_agent/test_tpe_export_route.py` — new test file (config shape, step-builder
  logic, route dispatch — everything testable without a live browser).
- `apps/ce_workflow_agent/docs/features/tpe_transaction.md` — document the 2 new TCs.

---

### Task 1: Add `pdfplumber` dependency and the 2 `browser_tpe.py` export functions

**Files:**
- Modify: `apps/ce_workflow_agent/requirements.txt`
- Modify: `apps/ce_workflow_agent/browser_tpe.py` (append after `search_transactions()`, i.e.
  after its closing `finally: _session.schedule_idle_close()` at the end of the file)

**Interfaces:**
- Produces: `async def search_and_export_excel(user_id) -> dict` and
  `async def search_and_export_pdf(user_id) -> dict`, both raising `BrowserTpeError` on failure.
  `search_and_export_excel` returns
  `{"ui_total_rows", "ui_headers", "ui_first_row", "file_total_rows", "file_headers", "file_first_row", "export_file_size"}`.
  `search_and_export_pdf` returns
  `{"ui_total_rows", "ui_headers", "ui_first_row", "file_total_rows", "file_text", "export_file_size"}`
  (`file_total_rows` is `None` if no table could be extracted from the PDF). Task 3 calls both
  of these and consumes exactly these dict keys.

This task has **no automated test** — these functions drive a real, live Chromium browser
against a real CS Tool session, which this repo's test suite never does (confirmed: no existing
test file imports or calls `browser_freeze.py`/`browser_recovery.py`/`browser_tpe.py`'s browser
functions directly). Verification here is limited to "the file imports and compiles" — real
behavioral verification is Task 3's final manual-verification step.

- [ ] **Step 1: Add the dependency**

Add this line to `apps/ce_workflow_agent/requirements.txt` (anywhere in the file, e.g. right
after the existing `openpyxl>=3.1` line):

```
pdfplumber>=0.10
```

- [ ] **Step 2: Install it**

Run: `.venv/bin/pip install pdfplumber>=0.10`
Expected: installs successfully (pulls in `pdfminer.six`, `pypdfium2`, and a few other
transitive dependencies — this is expected and fine).

- [ ] **Step 3: Add the import to `browser_tpe.py`**

At the top of `apps/ce_workflow_agent/browser_tpe.py`, change:

```python
import asyncio
import os
from pathlib import Path

import browser_shared_session as shared_session
import browser_trace
```

to:

```python
import asyncio
import os
import tempfile
from pathlib import Path

import openpyxl
import pdfplumber

import browser_shared_session as shared_session
import browser_trace
```

(`tempfile` and `openpyxl` are new imports needed by Step 4 below; `os` and `Path` were already
imported.)

- [ ] **Step 4: Append the 2 new functions to the end of `browser_tpe.py`**

Add this at the very end of the file (after the existing `search_transactions()`'s closing
`finally: _session.schedule_idle_close()` line):

```python


async def _tpe_search_ui_data(page, user_id):
    """Shared inline search step for both export functions below — always searches by
    info_type="UserID" (export TCs don't need the info_type flexibility search_transactions()
    has), and returns the same shape of UI data (total_rows/headers/first_row) that
    search_transactions() extracts, so app.py's step-builders can reuse _tpe_find_cell() on it
    identically to how the lookup TCs already do."""
    await _ensure_logged_in(page)

    row = page.locator(".ant-row.ant-form-item-row", has_text="Loại thông tin")
    await row.locator(".ant-select-selector").click(force=True)
    await page.wait_for_timeout(400)
    option = page.locator(
        ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content",
        has_text="UserID",
    ).first
    await option.wait_for(state="visible", timeout=10000)
    await option.click(force=True)
    await page.wait_for_timeout(200)

    await page.locator('[id="infoValues"]').fill(str(user_id))
    await page.get_by_role("button", name="Tìm kiếm", exact=True).click()

    result_rows = page.locator(".ant-table-tbody tr.ant-table-row")
    try:
        await result_rows.first.wait_for(state="visible", timeout=15000)
    except Exception:
        raise BrowserTpeError(
            f"Không tìm thấy giao dịch nào cho UserID={user_id!r} — kiểm tra lại UserID hoặc "
            "khoảng thời gian filter mặc định."
        )
    await page.wait_for_timeout(500)

    total_rows = await result_rows.count()
    first_row_cells = await result_rows.first.locator("td").all_inner_texts()
    header_cells = await page.locator(".ant-table-thead th.ant-table-cell").all_inner_texts()
    return total_rows, header_cells, first_row_cells


async def search_and_export_excel(user_id):
    """Tra cứu theo UserID (info_type cố định "UserID", xem _tpe_search_ui_data()), bấm 'Xuất
    Excel', tải file, đọc lại bằng openpyxl, trả về cả dữ liệu UI và dữ liệu file để app.py đối
    chiếu (_tpe_excel_export_steps()). CHƯA verify sống — tên nút "Xuất Excel" và định dạng file
    .xlsx là GIẢ ĐỊNH theo quy ước đặt tên đã thấy ở nơi khác trong CS Tool, cần xác nhận lại khi
    chạy thật lần đầu (xem Global Constraints trong plan)."""
    await _session.ensure_ready()
    page = _session.page

    async def _do_search_and_export():
        ui_total_rows, ui_headers, ui_first_row = await _tpe_search_ui_data(page, user_id)

        export_btn = page.get_by_role("button", name="Xuất Excel", exact=True)
        async with page.expect_download() as download_info:
            await export_btn.click()
        download = await download_info.value
        export_path = Path(tempfile.gettempdir()) / f"tpe_export_{os.getpid()}.xlsx"
        await download.save_as(str(export_path))
        export_file_size = export_path.stat().st_size

        wb = openpyxl.load_workbook(str(export_path))
        ws = wb.active
        file_headers = [str(c.value) if c.value is not None else "" for c in ws[1]]
        file_data_rows = list(ws.iter_rows(min_row=2, values_only=True))
        file_first_row = (
            [str(v) if v is not None else "" for v in file_data_rows[0]] if file_data_rows else []
        )

        await _session.save_state()
        return {
            "ui_total_rows": ui_total_rows, "ui_headers": ui_headers, "ui_first_row": ui_first_row,
            "file_total_rows": len(file_data_rows), "file_headers": file_headers,
            "file_first_row": file_first_row, "export_file_size": export_file_size,
        }

    try:
        async with browser_trace.traced_action(
            _session.context, name="tpe-search_and_export_excel",
            debug_path=Path(__file__).resolve().parent / "_debug_tpe_export_trace.zip",
        ):
            return await asyncio.wait_for(_do_search_and_export(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_tpe.png"), full_page=True)
            (debug_dir / "_debug_tpe.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserTpeError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi xuất Excel — cửa sổ Chromium có thể đang bị "
            "che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
    except BrowserTpeError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_tpe.png"), full_page=True)
            (debug_dir / "_debug_tpe.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserTpeError(f"Lỗi khi xuất Excel qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()


async def search_and_export_pdf(user_id):
    """Giống search_and_export_excel() nhưng bấm 'Xuất PDF', đọc lại bằng pdfplumber. KHÔNG
    assume PDF có cấu trúc bảng ổn định để trích cell theo vị trí — chỉ trích TOÀN BỘ text các
    trang, verify bằng substring match (xem _tpe_pdf_export_steps() ở app.py). Nếu
    page.extract_table() trả về 1 bảng thật, file_total_rows = số dòng bảng trừ 1 dòng header;
    nếu không trích được bảng nào, file_total_rows = None và app.py bỏ qua so sánh số dòng cho
    nhánh PDF. CHƯA verify sống — xem docstring search_and_export_excel() cho lưu ý tương tự."""
    await _session.ensure_ready()
    page = _session.page

    async def _do_search_and_export():
        ui_total_rows, ui_headers, ui_first_row = await _tpe_search_ui_data(page, user_id)

        export_btn = page.get_by_role("button", name="Xuất PDF", exact=True)
        async with page.expect_download() as download_info:
            await export_btn.click()
        download = await download_info.value
        export_path = Path(tempfile.gettempdir()) / f"tpe_export_{os.getpid()}.pdf"
        await download.save_as(str(export_path))
        export_file_size = export_path.stat().st_size

        with pdfplumber.open(str(export_path)) as pdf:
            full_text = "\n".join(p.extract_text() or "" for p in pdf.pages)
            table = pdf.pages[0].extract_table() if pdf.pages else None
        file_total_rows = (len(table) - 1) if table else None

        await _session.save_state()
        return {
            "ui_total_rows": ui_total_rows, "ui_headers": ui_headers, "ui_first_row": ui_first_row,
            "file_total_rows": file_total_rows, "file_text": full_text,
            "export_file_size": export_file_size,
        }

    try:
        async with browser_trace.traced_action(
            _session.context, name="tpe-search_and_export_pdf",
            debug_path=Path(__file__).resolve().parent / "_debug_tpe_export_trace.zip",
        ):
            return await asyncio.wait_for(_do_search_and_export(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_tpe.png"), full_page=True)
            (debug_dir / "_debug_tpe.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserTpeError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi xuất PDF — cửa sổ Chromium có thể đang bị "
            "che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
    except BrowserTpeError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_tpe.png"), full_page=True)
            (debug_dir / "_debug_tpe.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserTpeError(f"Lỗi khi xuất PDF qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()
```

- [ ] **Step 5: Verify the file compiles and imports**

Run:
```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent
.venv/bin/python -c "import sys; sys.path.insert(0, 'apps/ce_workflow_agent'); import browser_tpe"
```
Expected: both succeed with no output/errors (the import doesn't launch a browser — the module
only creates its `_session` lazily on first real call).

- [ ] **Step 6: Run the full existing suite to confirm no regressions**

Run: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
Expected: PASS (should still be 278 — this task adds no new test file, only new
never-yet-called functions).

- [ ] **Step 7: Commit**

```bash
git add apps/ce_workflow_agent/requirements.txt apps/ce_workflow_agent/browser_tpe.py
git commit -m "feat: add pdfplumber dependency and TPE export browser automation functions"
```

---

### Task 2: Add config, override fields, and REGRESSION_CASES entries for TC-10/TC-11

**Files:**
- Modify: `apps/ce_workflow_agent/app.py:1753` (insert `TPE_EXPORT_TC_CONFIG` right after
  `TPE_TC_CONFIG`'s closing `}`)
- Modify: `apps/ce_workflow_agent/app.py:1711` (insert 2 new entries into
  `TPE_TC_OVERRIDE_FIELDS`, right before its closing `}`)
- Modify: `apps/ce_workflow_agent/app.py:2404` (insert `_tpe_export_scaffold_test_steps()` right
  after `_tpe_scaffold_test_steps()`'s closing `]`)
- Modify: `apps/ce_workflow_agent/app.py:4978-4982` (insert TC-10/TC-11 into
  `REGRESSION_CASES["tpe-transaction"]`, after TC-06 and the "TC-07/08 đã bị bỏ" comment, before
  the list's closing `]`)
- Test: `apps/ce_workflow_agent/test_tpe_export_route.py` (new file)

**Interfaces:**
- Produces: `TPE_EXPORT_TC_CONFIG = {"TC-10": "pdf", "TC-11": "excel"}` (a plain `{tc_id: format}`
  dict — Task 3's route reads this to decide which `btpesvc` function to call).
- `TPE_TC_OVERRIDE_FIELDS["TC-10"]`/`["TC-11"]` each become `[{"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()}]`
  — same shape as `TPE_TC_OVERRIDE_FIELDS["TC-01"]`, already exists as a pattern to copy exactly.
- `_tpe_export_scaffold_test_steps(fmt: str) -> list` — used by both new `REGRESSION_CASES`
  entries below.

- [ ] **Step 1: Write the failing tests**

Create `apps/ce_workflow_agent/test_tpe_export_route.py`:

```python
import os
import sys
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("WEB_PASSWORD", "test-password")
os.environ.setdefault("OUTAPP_TICKET_TEST_USER_ID", "250505000000976")
os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")

import app as webapp  # noqa: E402


class TpeExportConfigTest(unittest.TestCase):
    def test_tc10_is_pdf_tc11_is_excel(self):
        self.assertEqual(webapp.TPE_EXPORT_TC_CONFIG, {"TC-10": "pdf", "TC-11": "excel"})

    def test_tc10_tc11_have_only_user_id_override_field(self):
        for tc_id in ["TC-10", "TC-11"]:
            fields = webapp.TPE_TC_OVERRIDE_FIELDS[tc_id]
            self.assertEqual({f["key"] for f in fields}, {"user_id"})

    def test_tc10_tc11_present_in_regression_cases(self):
        cases = {tc["id"] for tc in webapp.REGRESSION_CASES["tpe-transaction"]}
        self.assertIn("TC-10", cases)
        self.assertIn("TC-11", cases)

    def test_tc10_tc11_marked_automated_single(self):
        cases = {tc["id"]: tc for tc in webapp.REGRESSION_CASES["tpe-transaction"]}
        self.assertEqual(cases["TC-10"]["automated"], "single")
        self.assertEqual(cases["TC-11"]["automated"], "single")


class TpeExportScaffoldStepsTest(unittest.TestCase):
    def test_returns_search_export_verify_match_keys_pending(self):
        steps = webapp._tpe_export_scaffold_test_steps("PDF")
        keys = [s["key"] for s in steps]
        self.assertEqual(keys, ["search", "export", "verify_match"])
        for step in steps:
            self.assertEqual(step["status"], "pending")
            self.assertNotIn("actual", step)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m unittest apps.ce_workflow_agent.test_tpe_export_route -v`
Expected: FAIL — `AttributeError: module 'app' has no attribute 'TPE_EXPORT_TC_CONFIG'`.

- [ ] **Step 3: Add `TPE_EXPORT_TC_CONFIG`**

Insert immediately after `TPE_TC_CONFIG`'s closing `}` (app.py:1753), before the
`FREEZE_BALANCE_TC_OVERRIDE_FIELDS` comment block:

```python

# TC-10 (Xuất PDF) / TC-11 (Xuất Excel) — 2 TC test tính năng xuất file, verify data khớp giữa
# UI và file (khác freeze-balance/money-recovery's export TC, vốn chỉ verify "file > 0 byte" —
# xem docs/superpowers/specs/2026-09-11-tpe-export-verification-design.md). Dùng dict RIÊNG
# (không gộp vào TPE_TC_CONFIG) vì route dispatch cho 2 TC này hoàn toàn khác nhánh info_type/
# search_value — cùng lý do freeze-balance/money-recovery tách FREEZE_BULK_TC_CONFIG/
# MONEY_RECOVERY_BULK_TC_CONFIG riêng khỏi *_TC_CONFIG.
TPE_EXPORT_TC_CONFIG = {"TC-10": "pdf", "TC-11": "excel"}
```

- [ ] **Step 4: Add TC-10/TC-11 to `TPE_TC_OVERRIDE_FIELDS`**

At app.py:1707-1711, change:

```python
    "TC-09": [
        {"key": "search_value", "label": "Description",
         "default": lambda: TPE_TC_CONFIG["TC-09"]["search_value"]},
    ],
}
```

to:

```python
    "TC-09": [
        {"key": "search_value", "label": "Description",
         "default": lambda: TPE_TC_CONFIG["TC-09"]["search_value"]},
    ],
    "TC-10": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
    ],
    "TC-11": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
    ],
}
```

- [ ] **Step 5: Add `_tpe_export_scaffold_test_steps()`**

Insert immediately after `_tpe_scaffold_test_steps()`'s closing `]` (app.py:2404), before the
next blank lines/function:

```python


def _tpe_export_scaffold_test_steps(fmt):
    """test_steps cho TC-10/TC-11 (xuất PDF/Excel, chưa verify thật) — 3 step khớp đúng step
    keys mà _tpe_excel_export_steps()/_tpe_pdf_export_steps() thực sự trả về khi Run."""
    return [
        {
            "step": f"Tra cứu theo UserID, bấm 'Xuất {fmt}'",
            "expected": f"Tải về file {fmt} chứa đúng kết quả đang hiển thị trên UI",
            "status": "pending",
            "key": "search",
        },
        {
            "step": f"Kiểm tra file {fmt} đã tải về, có nội dung (không rỗng)",
            "expected": "File > 0 byte",
            "status": "pending",
            "key": "export",
        },
        {
            "step": "Đối chiếu số dòng và dữ liệu dòng đầu (UserID, Trạng thái) giữa UI và file",
            "expected": "Khớp hoàn toàn giữa UI và file",
            "status": "pending",
            "key": "verify_match",
        },
    ]
```

- [ ] **Step 6: Add TC-10/TC-11 to `REGRESSION_CASES["tpe-transaction"]`**

At app.py:4979-4982, change:

```python
        # TC-07/08 (Phone (Cổng)/Email (Cổng)) đã bị bỏ (2026-09-10, quyết định chủ động) — không
        # khớp cột nào có trong bảng kết quả đã thấy, chưa tìm được hướng dẫn lấy giá trị thật
        # như TC-06, không cần dùng.
    ],
```

to:

```python
        # TC-07/08 (Phone (Cổng)/Email (Cổng)) đã bị bỏ (2026-09-10, quyết định chủ động) — không
        # khớp cột nào có trong bảng kết quả đã thấy, chưa tìm được hướng dẫn lấy giá trị thật
        # như TC-06, không cần dùng.
        {
            "id": "TC-10",
            "summary": "Xuất kết quả tra cứu ra PDF — verify data khớp giữa UI và file",
            "highlight": "PDF",
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
            ],
            "test_steps": _tpe_export_scaffold_test_steps("PDF"),
            "automated": "single",
        },
        {
            "id": "TC-11",
            "summary": "Xuất kết quả tra cứu ra Excel — verify data khớp giữa UI và file",
            "highlight": "Excel",
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
            ],
            "test_steps": _tpe_export_scaffold_test_steps("Excel"),
            "automated": "single",
        },
    ],
```

- [ ] **Step 7: Run test to verify it passes**

Run: `.venv/bin/python -m unittest apps.ce_workflow_agent.test_tpe_export_route -v`
Expected: PASS.

- [ ] **Step 8: Run the full suite**

Run: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
Expected: PASS.

- [ ] **Step 9: Commit**

```bash
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/test_tpe_export_route.py
git commit -m "feat: add TC-10/TC-11 config, override fields, and scaffold test_steps for TPE export"
```

---

### Task 3: Add step-builders, wire the Run route, and update docs

**Files:**
- Modify: `apps/ce_workflow_agent/app.py:7101` (insert `_tpe_excel_export_steps()`/
  `_tpe_pdf_export_steps()` right before the `tpe_transaction_regression_run()` route, i.e.
  right after `_tpe_lookup_steps()`'s closing `return steps`)
- Modify: `apps/ce_workflow_agent/app.py:7104-7108` (add the new dispatch branch at the top of
  `tpe_transaction_regression_run()`)
- Modify: `apps/ce_workflow_agent/docs/features/tpe_transaction.md`
- Test: `apps/ce_workflow_agent/test_tpe_export_route.py` (extend)

**Interfaces:**
- Consumes: `btpesvc.search_and_export_excel(user_id)` / `btpesvc.search_and_export_pdf(user_id)`
  (Task 1), `TPE_EXPORT_TC_CONFIG` (Task 2), `_resolve_override_values(slug, tc_id)` (pre-existing).

- [ ] **Step 1: Write the failing tests**

Append to `apps/ce_workflow_agent/test_tpe_export_route.py` (add these imports at the top first —
add `from unittest.mock import patch` next to the existing imports):

```python
from unittest.mock import patch  # add alongside the existing imports at the top of the file
```

Then append:

```python
class TpeExcelExportStepsTest(unittest.TestCase):
    def test_matching_data_passes_all_steps(self):
        result = {
            "ui_total_rows": 5, "ui_headers": ["UserID", "Trạng thái"], "ui_first_row": ["u1", "SUCCESS"],
            "file_total_rows": 5, "file_headers": ["UserID", "Trạng thái"], "file_first_row": ["u1", "SUCCESS"],
            "export_file_size": 1234,
        }
        steps = webapp._tpe_excel_export_steps(result)
        self.assertEqual(steps["search"]["status"], "pass")
        self.assertEqual(steps["export"]["status"], "pass")
        self.assertEqual(steps["verify_match"]["status"], "pass")

    def test_mismatched_row_count_fails_verify_match(self):
        result = {
            "ui_total_rows": 5, "ui_headers": ["UserID", "Trạng thái"], "ui_first_row": ["u1", "SUCCESS"],
            "file_total_rows": 3, "file_headers": ["UserID", "Trạng thái"], "file_first_row": ["u1", "SUCCESS"],
            "export_file_size": 1234,
        }
        steps = webapp._tpe_excel_export_steps(result)
        self.assertEqual(steps["verify_match"]["status"], "fail")

    def test_mismatched_userid_fails_verify_match(self):
        result = {
            "ui_total_rows": 5, "ui_headers": ["UserID", "Trạng thái"], "ui_first_row": ["u1", "SUCCESS"],
            "file_total_rows": 5, "file_headers": ["UserID", "Trạng thái"], "file_first_row": ["u2", "SUCCESS"],
            "export_file_size": 1234,
        }
        steps = webapp._tpe_excel_export_steps(result)
        self.assertEqual(steps["verify_match"]["status"], "fail")

    def test_empty_file_fails_export_step(self):
        result = {
            "ui_total_rows": 5, "ui_headers": ["UserID"], "ui_first_row": ["u1"],
            "file_total_rows": 0, "file_headers": [], "file_first_row": [],
            "export_file_size": 0,
        }
        steps = webapp._tpe_excel_export_steps(result)
        self.assertEqual(steps["export"]["status"], "fail")


class TpePdfExportStepsTest(unittest.TestCase):
    def test_matching_data_passes_all_steps(self):
        result = {
            "ui_total_rows": 5, "ui_headers": ["UserID", "Trạng thái"], "ui_first_row": ["u1", "SUCCESS"],
            "file_total_rows": 5, "file_text": "some header\nu1 SUCCESS 2026-01-01\n",
            "export_file_size": 999,
        }
        steps = webapp._tpe_pdf_export_steps(result)
        self.assertEqual(steps["search"]["status"], "pass")
        self.assertEqual(steps["export"]["status"], "pass")
        self.assertEqual(steps["verify_match"]["status"], "pass")

    def test_userid_missing_from_text_fails_verify_match(self):
        result = {
            "ui_total_rows": 5, "ui_headers": ["UserID", "Trạng thái"], "ui_first_row": ["u1", "SUCCESS"],
            "file_total_rows": 5, "file_text": "some header\nu2 SUCCESS 2026-01-01\n",
            "export_file_size": 999,
        }
        steps = webapp._tpe_pdf_export_steps(result)
        self.assertEqual(steps["verify_match"]["status"], "fail")

    def test_no_table_extracted_does_not_crash_and_skips_row_count(self):
        result = {
            "ui_total_rows": 5, "ui_headers": ["UserID", "Trạng thái"], "ui_first_row": ["u1", "SUCCESS"],
            "file_total_rows": None, "file_text": "u1 SUCCESS 2026-01-01\n",
            "export_file_size": 999,
        }
        steps = webapp._tpe_pdf_export_steps(result)
        self.assertIn("không trích được bảng", steps["verify_match"]["actual"])
        self.assertEqual(steps["verify_match"]["status"], "pass")


class TpeExportRegressionRunDispatchTest(unittest.IsolatedAsyncioTestCase):
    async def test_tc10_dispatches_to_pdf_export(self):
        async def fake_search_and_export_pdf(user_id):
            return {
                "ui_total_rows": 1, "ui_headers": ["UserID"], "ui_first_row": ["u1"],
                "file_total_rows": 1, "file_text": "u1\n", "export_file_size": 10,
            }

        with patch.object(webapp.btpesvc, "search_and_export_pdf", side_effect=fake_search_and_export_pdf) as mock_pdf, \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            result = await webapp.tpe_transaction_regression_run("TC-10", user="qe")
        mock_pdf.assert_called_once()
        self.assertIn("steps", result)
        self.assertEqual(set(result["steps"].keys()), {"search", "export", "verify_match"})

    async def test_tc11_dispatches_to_excel_export(self):
        async def fake_search_and_export_excel(user_id):
            return {
                "ui_total_rows": 1, "ui_headers": ["UserID"], "ui_first_row": ["u1"],
                "file_total_rows": 1, "file_headers": ["UserID"], "file_first_row": ["u1"],
                "export_file_size": 10,
            }

        with patch.object(webapp.btpesvc, "search_and_export_excel", side_effect=fake_search_and_export_excel) as mock_excel, \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            result = await webapp.tpe_transaction_regression_run("TC-11", user="qe")
        mock_excel.assert_called_once()
        self.assertIn("steps", result)

    async def test_tc10_uses_overridden_user_id(self):
        async def fake_search_and_export_pdf(user_id):
            self.assertEqual(user_id, "999999999999999")
            return {
                "ui_total_rows": 1, "ui_headers": ["UserID"], "ui_first_row": ["999999999999999"],
                "file_total_rows": 1, "file_text": "999999999999999\n", "export_file_size": 10,
            }

        def fake_get_current_value(_feature, tc_id, field_key, default):
            if tc_id == "TC-10" and field_key == "user_id":
                return "999999999999999"
            return default

        with patch.object(webapp.btpesvc, "search_and_export_pdf", side_effect=fake_search_and_export_pdf), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=fake_get_current_value):
            await webapp.tpe_transaction_regression_run("TC-10", user="qe")

    async def test_tc01_still_uses_original_fallback_branch(self):
        # Confirm the new TPE_EXPORT_TC_CONFIG branch doesn't shadow the existing TC-01 flow.
        async def fake_search_transactions(user_id, info_type=None, search_value=None):
            return {"total_rows": 1, "headers": [], "first_row": []}

        with patch.object(webapp.btpesvc, "search_transactions", side_effect=fake_search_transactions), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            result = await webapp.tpe_transaction_regression_run("TC-01", user="qe")
        self.assertEqual(set(result["steps"].keys()), {"login", "search", "verify_row"})


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m unittest apps.ce_workflow_agent.test_tpe_export_route -v`
Expected: FAIL — `AttributeError: module 'app' has no attribute '_tpe_excel_export_steps'`.

- [ ] **Step 3: Add the 2 step-builder functions**

Insert immediately after `_tpe_lookup_steps()`'s closing `return steps` (app.py:7100), before the
`# ── TPE - Thông tin giao dịch` comment that precedes the route:

```python


def _tpe_excel_export_steps(result):
    ui_rows = result.get("ui_total_rows") or 0
    file_rows = result.get("file_total_rows")
    file_size = result.get("export_file_size") or 0
    ui_userid = _tpe_find_cell(result.get("ui_headers") or [], result.get("ui_first_row") or [], "userid")
    file_userid = _tpe_find_cell(result.get("file_headers") or [], result.get("file_first_row") or [], "userid")
    ui_status = _tpe_find_cell(result.get("ui_headers") or [], result.get("ui_first_row") or [], "trạng thái")
    file_status = _tpe_find_cell(result.get("file_headers") or [], result.get("file_first_row") or [], "trạng thái")
    row_match = (file_rows == ui_rows) and str(ui_userid) == str(file_userid) and str(ui_status) == str(file_status)
    return {
        "search": {"status": "pass" if ui_rows > 0 else "fail", "actual": f"UI trả về {ui_rows} dòng giao dịch"},
        "export": {"status": "pass" if file_size > 0 else "fail", "actual": f"File Excel tải về {file_size} bytes"},
        "verify_match": {
            "status": "pass" if row_match else "fail",
            "actual": f"Số dòng UI={ui_rows}/file={file_rows}, UserID UI={ui_userid}/file={file_userid}, "
                      f"Trạng thái UI={ui_status}/file={file_status}",
        },
    }


def _tpe_pdf_export_steps(result):
    ui_rows = result.get("ui_total_rows") or 0
    file_size = result.get("export_file_size") or 0
    file_text = result.get("file_text") or ""
    ui_userid = _tpe_find_cell(result.get("ui_headers") or [], result.get("ui_first_row") or [], "userid")
    ui_status = _tpe_find_cell(result.get("ui_headers") or [], result.get("ui_first_row") or [], "trạng thái")
    userid_found = str(ui_userid) in file_text if ui_userid else False
    status_found = str(ui_status) in file_text if ui_status else False
    file_rows = result.get("file_total_rows")
    row_note = f"{file_rows}" if file_rows is not None else "không trích được bảng, bỏ qua so sánh số dòng"
    return {
        "search": {"status": "pass" if ui_rows > 0 else "fail", "actual": f"UI trả về {ui_rows} dòng giao dịch"},
        "export": {"status": "pass" if file_size > 0 else "fail", "actual": f"File PDF tải về {file_size} bytes"},
        "verify_match": {
            "status": "pass" if (userid_found and status_found) else "fail",
            "actual": f"Số dòng UI={ui_rows}/file={row_note}; UserID '{ui_userid}' "
                      f"{'có' if userid_found else 'KHÔNG'} xuất hiện trong PDF; Trạng thái '{ui_status}' "
                      f"{'có' if status_found else 'KHÔNG'} xuất hiện trong PDF",
        },
    }
```

- [ ] **Step 4: Wire the new dispatch branch into `tpe_transaction_regression_run()`**

At app.py:7104-7109, change:

```python
@app.post("/features/tpe-transaction/regression/{tc_id}/run")
async def tpe_transaction_regression_run(tc_id: str, user: str = Depends(require_login)):
    cfg = TPE_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    values = _resolve_override_values("tpe-transaction", tc_id)
```

to:

```python
@app.post("/features/tpe-transaction/regression/{tc_id}/run")
async def tpe_transaction_regression_run(tc_id: str, user: str = Depends(require_login)):
    if tc_id in TPE_EXPORT_TC_CONFIG:
        export_values = _resolve_override_values("tpe-transaction", tc_id)
        export_user_id = export_values.get("user_id") or _require_test_user_id()
        export_format = TPE_EXPORT_TC_CONFIG[tc_id]
        try:
            if export_format == "pdf":
                result = await btpesvc.search_and_export_pdf(export_user_id)
                result["steps"] = _tpe_pdf_export_steps(result)
            else:
                result = await btpesvc.search_and_export_excel(export_user_id)
                result["steps"] = _tpe_excel_export_steps(result)
        except btpesvc.BrowserTpeError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return result

    cfg = TPE_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    values = _resolve_override_values("tpe-transaction", tc_id)
```

(Named the local variables `export_values`/`export_user_id` rather than reusing `values`/
`test_user_id` — those names are used again, with different meaning, later in the same function
for the pre-existing `TPE_TC_CONFIG` fallback branch below; keeping them visually distinct avoids
any risk of an implementer confusing which branch a variable belongs to.)

The rest of the function (everything from `cfg = TPE_TC_CONFIG.get(tc_id)` onward, including the
`if tc_id == "TC-01": ... elif tc_id in ("TC-02", "TC-05"): ...` block at the end) is unchanged.

- [ ] **Step 5: Run test to verify it passes**

Run: `.venv/bin/python -m unittest apps.ce_workflow_agent.test_tpe_export_route -v`
Expected: PASS.

- [ ] **Step 6: Run the full suite**

Run: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
Expected: PASS.

- [ ] **Step 7: Run compileall and the whitespace check**

Run:
```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
git diff --check
```
Expected: both clean.

- [ ] **Step 8: Update `docs/features/tpe_transaction.md`**

In the "Checklist regression — TPE - Thông tin giao dịch" section (after the existing 6 bullets,
before `# Nguồn tài liệu`), add:

```markdown
- **Xuất file (TC-10/TC-11)**: TC-10 xuất PDF, TC-11 xuất Excel — verify số dòng và dữ liệu dòng
  đầu (UserID, Trạng thái) khớp giữa UI và file đã xuất. So sánh Excel là exact-match (đọc cấu
  trúc bảng thật qua openpyxl); so sánh PDF là substring-match (kiểm tra giá trị UI có xuất hiện
  trong text trích từ PDF hay không, khoan dung hơn vì PDF có thể không phải bảng thật) — **CHƯA
  verify sống**, cần chạy thật 1 lần trước khi tin tưởng kết quả (xem ghi chú trong
  `browser_tpe.py`'s `search_and_export_pdf()`/`search_and_export_excel()`).
```

- [ ] **Step 9: Manual verification (this repo's convention for route/UI changes)**

Start the server:
```bash
lsof -i :8800 | grep LISTEN | awk '{print $2}' | xargs -r kill
.venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent &
```

```bash
WEB_USER=$(grep -m1 "^WEB_USER=" .env | cut -d= -f2-)
WEB_PASSWORD=$(grep -m1 "^WEB_PASSWORD=" .env | cut -d= -f2-)
COOKIES=$(mktemp)
curl -s -c "$COOKIES" -X POST http://localhost:8800/login \
  --data-urlencode "username=$WEB_USER" --data-urlencode "password=$WEB_PASSWORD" -o /dev/null
curl -s -b "$COOKIES" "http://localhost:8800/features/tpe-transaction?tab=regression" \
  | grep -o 'tc-highlight">\(PDF\|Excel\)<' 
rm -f "$COOKIES"
lsof -i :8800 | grep LISTEN | awk '{print $2}' | xargs -r kill
```

Expected: both `PDF` and `Excel` highlights appear (TC-10/TC-11 render on the Regression tab).
Do NOT click "▶ Run" against the live CS Tool as part of this automated step — per the Global
Constraints, the DOM locators in `search_and_export_pdf`/`search_and_export_excel` are
unverified. That live click-through, in the visible Chromium window, watching whether "Xuất
PDF"/"Xuất Excel" are the real button names and whether the downloaded file parses as expected,
is a manual step for a human operator to do next — report back what's actually found (real
button names if different, real column headers in the exported Excel, whether the PDF has an
extractable table) so `browser_tpe.py`'s docstrings can be corrected with a "Verify thật ngày X"
note, matching every other module in this repo.

- [ ] **Step 10: Commit**

```bash
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/test_tpe_export_route.py apps/ce_workflow_agent/docs/features/tpe_transaction.md
git commit -m "feat: wire TC-10/TC-11 export verification into tpe_transaction_regression_run()"
```

---

## Self-Review Notes

- **Spec coverage:** all 5 architecture points from the spec are covered — `browser_tpe.py`
  functions + `pdfplumber` dependency (Task 1), config/override-fields/REGRESSION_CASES (Task 2),
  step-builders + route wiring + docs (Task 3). The spec's explicit "unverified DOM" disclaimer
  is carried into this plan's Global Constraints and Task 3's final manual-verification step,
  not silently dropped.
- **Type consistency:** `search_and_export_excel`/`search_and_export_pdf`'s return dict keys are
  used identically by `_tpe_excel_export_steps`/`_tpe_pdf_export_steps` (Task 3) as defined in
  Task 1's Interfaces block — `ui_total_rows`/`ui_headers`/`ui_first_row` common to both;
  `file_headers`/`file_first_row` only for Excel; `file_text` only for PDF; `file_total_rows` in
  both (nullable for PDF).
- **No placeholders:** every step has literal code, exact file/line anchors, and a runnable test
  command.
