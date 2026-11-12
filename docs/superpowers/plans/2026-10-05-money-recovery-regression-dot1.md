# Thu hồi tiền — Regression từ test design, Plan 1 (tách lõi + Đợt 1) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tách phần lõi chạy regression dùng chung khỏi code Phong toả, rồi tự động hoá 49 case Đợt 1 của Thu hồi tiền (form tạo đơn lẻ, validate, TransID, mở phong toả khi thu hồi) chạy thật trên CS Tool QC từ file test design đã duyệt.

**Architecture:** `regression_core.py` (registry/Ctx/run_case/khoá/chặn non-QC) và `test_fixture.py` (tạo user test, file chứng từ) được tách nguyên từ `regression_freeze.py` / `freeze_fixture.py`; hai file Phong toả import lại, giữ tên công khai cũ. Thu hồi tiền có `recovery_form.py` (thao tác Playwright trên màn Thu hồi) và `regression_recovery.py` (handler TC-MR). `app.py` dựng tab Automation Test của `money-recovery` từ file test design bằng cùng hàm tổng quát với Phong toả.

**Tech Stack:** FastAPI, Jinja2, Playwright async (Chromium headed dùng chung qua `browser_shared_session`), SQLite (stdlib), gRPC/HTTP data services sẵn có (`ulcsvc`, `nfcsvc`, `bkksvc`), unittest.

Spec: `docs/superpowers/specs/2026-10-05-money-recovery-regression-from-test-design-design.md`

## Global Constraints

- Nội dung testcase (tiêu đề, dữ liệu, các bước, kết quả mong đợi) chỉ đọc từ `apps/ce_workflow_agent/docs/features/test_design/money_recovery.md`; tên Loại yêu cầu và Mô tả mặc định đọc từ bảng "Mã Loại yêu cầu" của chính file đó. Chuỗi kỳ vọng nào buộc phải viết trong code phải có unit test chứng minh chuỗi đó có trong file.
- Chỉ chạy trên QC (host `CS_URL` bắt đầu bằng `qc-`); mọi thao tác ghi (bấm "Tạo mới") chỉ trên user test do fixture tự tạo; user dùng chung 250505000000976 chỉ để tra cứu trên form, không bao giờ bấm "Tạo mới" với user này; không dùng `OUTAPP_TICKET_TEST_USER_ID`; không chạm dữ liệu khách hàng thật.
- Plan này KHÔNG bấm Duyệt / Chấp thuận / Từ chối / Xử lý (đó là Đợt 4, plan riêng).
- Kết quả mong đợi theo nghiệp vụ trong file; case dính bug đã biết (BUG-MR-xx) phải FAIL và ghi mã bug trong tên kiểm tra, không nới kiểm tra để PASS.
- Lỗi chuẩn bị dữ liệu → case FAIL ở bước chuẩn bị (`FixtureError`), ghi rõ lý do, không chạy tiếp.
- Mỗi case có timeout tổng 300s (`asyncio.wait_for`), để lại trace/screenshot khi lỗi; các case regression (Phong toả và Thu hồi) chạy tuần tự qua 1 khoá chung.
- Không đổi hành vi hàm cũ trong `browser_recovery.py`, `browser_freeze.py`; toàn bộ test Phong toả hiện có phải PASS mà không sửa nội dung kiểm tra (chỉ được sửa import/patch target khi bắt buộc do tách module).
- Số tiền thu hồi ≤ 10.000đ; file chứng từ dưới 1MB (QC chặn upload trên khoảng 1MB).
- Code comment/docstring tiếng Việt, khớp phong cách `regression_freeze.py` / `freeze_form.py`.
- Không commit trừ khi người dùng yêu cầu (bước Commit trong từng task chỉ chạy khi đã được đồng ý).
- Khảo sát/chạy sống: dùng uvicorn riêng cổng 8801, KHÔNG đụng server 8800; controller sẽ restart 8800.
- Chạy test: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'` từ repo root.

Case Đợt 1 (49): TC-MR-001, 002, 003, 005, 007, 008, 009, 010, 011, 012, 013, 014, 015, 016, 017, 019, 020, 021, 022, 023, 024, 025, 026, 027, 028, 029, 030, 032, 033, 035, 039, 041, 042, 043, 044, 047, 050, 052, 053, 054, 055, 058, 059, 060, 061, 062, 063, 064, 068.

---

## File Structure

| File | Trách nhiệm |
|---|---|
| `apps/ce_workflow_agent/regression_core.py` (mới) | `CaseAbort`, `Ctx`, `summarize`, khoá chạy chung, chặn non-QC, `run_case()` tổng quát |
| `apps/ce_workflow_agent/test_fixture.py` (mới) | `FixtureError`, `UserFixture` (đăng ký → KYC → NFC → nạp tiền, lưu response nạp tiền), sinh file chứng từ |
| `apps/ce_workflow_agent/regression_freeze.py` (sửa) | Bỏ phần lõi, import từ `regression_core`; giữ `HANDLERS`, `handler`, `run_case(tc_id, fixture=None, open_page=None)`, `CASE_TIMEOUT_S`, `DEBUG_DUMP_TIMEOUT_S`, `Ctx`, `CaseAbort`, `summarize` dùng được như cũ |
| `apps/ce_workflow_agent/freeze_fixture.py` (sửa) | Re-export từ `test_fixture` (`FixtureError`, `FreezeFixture = UserFixture`, `REGISTER_ATTEMPTS`, `DOC_FORMATS`, `doc_files`, ...), giữ `fixture` riêng của Phong toả |
| `apps/ce_workflow_agent/recovery_form.py` (mới) | Thao tác Playwright trên màn Thu hồi tiền: form tạo, danh sách, chi tiết |
| `apps/ce_workflow_agent/regression_recovery.py` (mới) | `HANDLERS` TC-MR, `run_case`, bảng Loại yêu cầu đọc từ file, helper kiểm tra, 49 handler |
| `apps/ce_workflow_agent/app.py` (sửa) | Hàm tổng quát dựng case từ test design cho `freeze-balance` và `money-recovery`, `RECOVERY_LEGACY_REPLACED_BY`, route Run dispatch `TC-MR-` |
| `apps/ce_workflow_agent/templates/feature_detail.html` (sửa) | `case_select` áp dụng cho cả `money-recovery` |
| `apps/ce_workflow_agent/test_regression_core.py` (mới) | Test lõi + fixture sau khi tách |
| `apps/ce_workflow_agent/test_recovery_regression.py` (mới) | Test bảng loại yêu cầu, literal, wiring app, handler logic |
| `apps/ce_workflow_agent/test_freeze_regression.py` (sửa) | Chỉ sửa test template `case_select` |
| `apps/ce_workflow_agent/test_freeze_money_recovery_test_data_override_route.py` (sửa) | Patch thêm `rrsvc.HANDLERS` rỗng cho test override TC-01/02 cũ |
| `docs/superpowers/specs/2026-10-05-money-recovery-regression-from-test-design-design.md` (sửa) | Mục Verify Đợt 1 |
| `apps/ce_workflow_agent/docs/features/money_recovery.md` (sửa) | Mục `## Checklist regression — ...` |
| `CLAUDE.md` (sửa) | Đoạn về regression sinh từ test design dùng chung lõi |

---

### Task 1: Tách lõi `regression_core.py` và `test_fixture.py`

**Files:**
- Create: `apps/ce_workflow_agent/regression_core.py`
- Create: `apps/ce_workflow_agent/test_fixture.py`
- Modify: `apps/ce_workflow_agent/regression_freeze.py:1-173`
- Modify: `apps/ce_workflow_agent/freeze_fixture.py` (toàn bộ)
- Test: `apps/ce_workflow_agent/test_regression_core.py`

**Interfaces:**
- Produces:
  - `regression_core.CASE_TIMEOUT_S = 300`, `DEBUG_DUMP_TIMEOUT_S = 30`, `class CaseAbort(Exception)`, `class Ctx(page, fixture, tc_id)` (`check`, `note`, `fail_line`, `fresh_user(amount)`, `shared_user()`), `summarize(ctx, error=None) -> {"status","actual"}`, `run_lock() -> asyncio.Lock`, `non_qc_reason(url, label) -> str|None`,
    `async run_case(tc_id, handlers, *, fixture, open_page, cs_url, label, trace_name, debug_prefix, timeout_s, dump_timeout_s, on_finish=None) -> {"status","actual","checks","started_at","duration_s"}`.
  - `test_fixture.FixtureError`, `test_fixture.UserFixture(ulc=..., nfc=..., bkk=...)` với `fresh_user(amount=100_000) -> str`, `shared_user()`, `mark_dirty(user_id)`, `reset()`, `created`, `cash_responses: dict[user_id, dict]`; hàm `trans_id_of(resp) -> str|None`; `REGISTER_ATTEMPTS`, `PIN`, `FILES_DIR`, `JPEG_SOURCE`, `DOC_FORMATS`, `PDF_SIZES`, `doc_files()`, `invalid_files()`, `sized_pdf(label)`, `png_files(n)`, `jpeg_attachment() -> Path`.
  - `regression_freeze` giữ nguyên tên công khai: `HANDLERS`, `handler`, `run_case`, `Ctx`, `CaseAbort`, `summarize`, `CASE_TIMEOUT_S`, `DEBUG_DUMP_TIMEOUT_S`, `bfsvc`, `ffix`, `ff`, `_default_open_page`.

- [ ] **Step 1: Write the failing test**

`apps/ce_workflow_agent/test_regression_core.py`:

```python
import asyncio
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("WEB_PASSWORD", "test-password")
os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")

import freeze_fixture as ffix  # noqa: E402
import regression_core as core  # noqa: E402
import regression_freeze as rf  # noqa: E402
import test_fixture as tfix  # noqa: E402

QC = "https://qc-support.zalopay.vn/ce/master/v4"


def _page():
    page = MagicMock()
    page.screenshot = AsyncMock()
    page.content = AsyncMock(return_value="<html></html>")
    page.context = MagicMock()
    return page


class SharedNamesTest(unittest.TestCase):
    def test_freeze_modules_reexport_core_and_fixture(self):
        self.assertIs(rf.Ctx, core.Ctx)
        self.assertIs(rf.CaseAbort, core.CaseAbort)
        self.assertIs(ffix.FixtureError, tfix.FixtureError)
        self.assertIs(ffix.FreezeFixture, tfix.UserFixture)
        self.assertIsInstance(ffix.fixture, tfix.UserFixture)

    def test_non_qc_reason(self):
        self.assertIsNone(core.non_qc_reason(QC, "TC-MR"))
        reason = core.non_qc_reason("https://support.zalopay.vn/ce", "TC-MR")
        self.assertIn("TC-MR", reason)
        self.assertIn("qc-", reason)


class CoreRunCaseTest(unittest.IsolatedAsyncioTestCase):
    async def _run(self, fn, **kw):
        opts = dict(fixture=MagicMock(), open_page=AsyncMock(return_value=_page()), cs_url=QC,
                    label="TC-XX", trace_name="t", debug_prefix=Path("/tmp/_debug_core_test"),
                    timeout_s=5, dump_timeout_s=1)
        opts.update(kw)
        with patch.object(core.browser_trace, "traced_action", MagicMock(return_value=_Null())):
            return await core.run_case("TC-XX-1", {"TC-XX-1": fn}, **opts)

    async def test_pass_and_fail(self):
        async def ok(ctx):
            ctx.check("a", 1, 1)

        async def bad(ctx):
            ctx.check("a", 1, 2)
        self.assertEqual((await self._run(ok))["status"], "pass")
        r = await self._run(bad)
        self.assertEqual(r["status"], "fail")
        self.assertIn("mong đợi: 1", r["actual"])

    async def test_fixture_error_reported_as_prep_failure(self):
        async def fn(ctx):
            raise tfix.FixtureError("Chuẩn bị dữ liệu thất bại ở bước set KYC: x")
        r = await self._run(fn)
        self.assertEqual(r["status"], "fail")
        self.assertIn("set KYC", r["actual"])

    async def test_refuses_non_qc_without_opening_browser(self):
        opener = AsyncMock()

        async def fn(ctx):
            ctx.check("a", 1, 1)
        r = await self._run(fn, cs_url="https://support.zalopay.vn/ce", open_page=opener)
        self.assertEqual(r["status"], "fail")
        opener.assert_not_called()

    async def test_on_finish_called(self):
        done = MagicMock()

        async def fn(ctx):
            ctx.check("a", 1, 1)
        await self._run(fn, on_finish=done)
        done.assert_called_once()

    async def test_runs_share_one_lock_across_features(self):
        active, peak = [0], [0]

        async def fn(ctx):
            active[0] += 1
            peak[0] = max(peak[0], active[0])
            await asyncio.sleep(0.05)
            active[0] -= 1
            ctx.check("a", 1, 1)
        await asyncio.gather(self._run(fn, label="TC-FB"), self._run(fn, label="TC-MR"))
        self.assertEqual(peak[0], 1)


class _Null:
    async def __aenter__(self):
        return None

    async def __aexit__(self, *a):
        return False


class FixtureCashResponseTest(unittest.TestCase):
    def test_fresh_user_keeps_cash_response(self):
        ulc, nfc, bkk = MagicMock(), MagicMock(), MagicMock()
        ulc.register_by_phone.return_value = "261005000000001"
        bkk.add_cash.return_value = {"returncode": 1, "transid": 261005000000777}
        fx = tfix.UserFixture(ulc=ulc, nfc=nfc, bkk=bkk)
        uid = fx.fresh_user(100_000)
        self.assertEqual(fx.cash_responses[uid]["transid"], 261005000000777)
        self.assertEqual(tfix.trans_id_of(fx.cash_responses[uid]), "261005000000777")

    def test_trans_id_of_nested_and_missing(self):
        self.assertEqual(tfix.trans_id_of({"data": {"zp_trans_id": "261005000000888"}}), "261005000000888")
        self.assertIsNone(tfix.trans_id_of({"returncode": 1}))


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m unittest apps/ce_workflow_agent/test_regression_core.py -v`
Expected: ERROR `ModuleNotFoundError: No module named 'regression_core'`

- [ ] **Step 3: Write `regression_core.py`**

Chuyển nguyên phần lõi (dòng 23–172 hiện tại của `regression_freeze.py`) sang file mới, tham số hoá những gì riêng của Phong toả:

```python
"""Lõi chạy regression sinh từ bộ test design đã duyệt — dùng chung cho Phong toả số dư
(regression_freeze.py, TC-FB) và Thu hồi tiền (regression_recovery.py, TC-MR). Xem spec
docs/superpowers/specs/2026-10-05-money-recovery-regression-from-test-design-design.md.

Mỗi feature giữ registry HANDLERS + hàm mở trang riêng, rồi gọi run_case() ở đây: timeout tổng,
trace + screenshot khi lỗi, chặn chạy ngoài QC, và 1 khoá chung để mọi case regression (của mọi
feature) chạy tuần tự trên cửa sổ Chromium dùng chung."""

import asyncio
import time
import weakref
from datetime import datetime
from urllib.parse import urlparse

import browser_trace
import test_fixture as tfix

CASE_TIMEOUT_S = 300
# Chặn trên cho screenshot/HTML dump sau lỗi: chạy sống Phong toả Task 10 (mất mạng nội bộ giữa
# chừng), page.content() treo ~11 phút SAU khi case đã timeout, giữ cả request "Run" tới 986s.
DEBUG_DUMP_TIMEOUT_S = 30


class CaseAbort(Exception):
    """Không kiểm tra tiếp được (vd không tạo được ticket) — các kiểm tra trước đó vẫn giữ."""


class Ctx:
    def __init__(self, page, fixture, tc_id):
        self.page = page
        self.fixture = fixture
        self.tc_id = tc_id
        self.description = f"Test tự động - CE Agent regression {tc_id}"
        self.checks = []
        self._lines = []

    def check(self, name, expected, actual, ok=None):
        passed = bool(expected == actual) if ok is None else bool(ok)
        item = {"check": name, "expected": str(expected), "actual": str(actual), "ok": passed}
        self.checks.append(item)
        line = f"{'✅' if passed else '❌'} {name}: {actual}"
        self._lines.append(line if passed else f"{line} (mong đợi: {expected})")

    def note(self, text):
        self._lines.append(f"ℹ️ {text}")

    def fail_line(self, text):
        self._lines.append(f"❌ {text}")

    async def fresh_user(self, amount=100_000):
        return await asyncio.to_thread(self.fixture.fresh_user, amount)

    async def shared_user(self):
        return await asyncio.to_thread(self.fixture.shared_user)


def summarize(ctx, error=None):
    if error:
        ctx.fail_line(error)
    ok = bool(ctx.checks) and all(c["ok"] for c in ctx.checks) and not error
    if not ctx.checks and not error:
        ctx.fail_line("Handler không ghi kiểm tra nào")
    return {"status": "pass" if ok else "fail", "actual": "\n".join(ctx._lines)}


# Mỗi lần chỉ 1 case regression (mọi feature) chạy: các feature dùng chung 1 cửa sổ Chromium,
# 2 người bấm Run cùng lúc sẽ cùng điều khiển trình duyệt. Lock tạo theo từng event loop
# (asyncio.Lock gắn với loop ở lần chờ đầu tiên; test chạy nhiều loop khác nhau).
_RUN_LOCKS = weakref.WeakKeyDictionary()


def run_lock():
    loop = asyncio.get_running_loop()
    lock = _RUN_LOCKS.get(loop)
    if lock is None:
        lock = _RUN_LOCKS[loop] = asyncio.Lock()
    return lock


def non_qc_reason(url, label):
    """Chỉ chạy trên CS Tool QC: host của CS_URL phải bắt đầu bằng "qc-". Trả về lý do từ chối,
    hoặc None nếu được chạy."""
    host = urlparse(url).hostname or ""
    if host.startswith("qc-"):
        return None
    return (f"Từ chối chạy: regression {label} chỉ chạy trên QC (host CS_URL phải bắt đầu bằng "
            f"\"qc-\"), CS_URL hiện là {url}")


async def dump_debug(page, debug_prefix, timeout_s):
    async def dump():
        await page.screenshot(path=f"{debug_prefix}.png", full_page=True)
        with open(f"{debug_prefix}.html", "w", encoding="utf-8") as f:
            f.write(await page.content())
    try:
        await asyncio.wait_for(dump(), timeout=timeout_s)
    except Exception:
        pass


async def run_case(tc_id, handlers, *, fixture, open_page, cs_url, label, trace_name, debug_prefix,
                   timeout_s=CASE_TIMEOUT_S, dump_timeout_s=DEBUG_DUMP_TIMEOUT_S, on_finish=None):
    fn = handlers[tc_id]
    refused = non_qc_reason(cs_url, label)
    if refused:
        ctx = Ctx(None, fixture, tc_id)
        return {**summarize(ctx, refused), "checks": ctx.checks,
                "started_at": datetime.now().isoformat(timespec="seconds"), "duration_s": 0.0}
    async with run_lock():
        return await _run_locked(tc_id, fn, fixture, open_page, trace_name, debug_prefix,
                                 timeout_s, dump_timeout_s, on_finish)


async def _run_locked(tc_id, fn, fixture, open_page, trace_name, debug_prefix, timeout_s,
                      dump_timeout_s, on_finish):
    started = datetime.now()
    t0 = time.monotonic()
    ctx = Ctx(None, fixture, tc_id)
    error = None
    try:
        try:
            ctx.page = page = await open_page()
        except Exception as e:
            # Lỗi mở Chromium / đăng nhập: vẫn trả kết quả FAIL (route ghi được lịch sử) thay vì
            # để exception lọt ra thành HTTP 500 dạng text.
            error = f"Lỗi mở trình duyệt / đăng nhập CS Tool: {e}"
        else:
            try:
                async with browser_trace.traced_action(
                    page.context, name=f"{trace_name}-{tc_id}",
                    debug_path=f"{debug_prefix}_trace.zip",
                ):
                    await asyncio.wait_for(fn(ctx), timeout=timeout_s)
            except CaseAbort as e:
                error = f"Dừng: {e}"
            except tfix.FixtureError as e:
                error = str(e)
            except asyncio.TimeoutError:
                error = f"Timeout sau {timeout_s}s — cửa sổ Chromium có thể bị che/mất focus"
                await dump_debug(page, debug_prefix, dump_timeout_s)
            except Exception as e:
                error = f"Lỗi automation (không phải kết quả nghiệp vụ): {e}"
                await dump_debug(page, debug_prefix, dump_timeout_s)
    finally:
        if on_finish:
            on_finish()
    return {**summarize(ctx, error), "checks": ctx.checks,
            "started_at": started.isoformat(timespec="seconds"),
            "duration_s": round(time.monotonic() - t0, 1)}
```

Lưu ý: `browser_trace.traced_action(..., debug_path=...)` hiện nhận `Path`; nếu nó gọi phương thức của `Path` (vd `.write_bytes`), truyền `Path(f"{debug_prefix}_trace.zip")` thay vì chuỗi — đọc `browser_trace.py` trước khi viết dòng này.

- [ ] **Step 4: Write `test_fixture.py`**

Chuyển toàn bộ `freeze_fixture.py` hiện tại sang `test_fixture.py` với các thay đổi sau (còn lại giữ nguyên từng dòng, kể cả comment):
1. Docstring đầu file: "Dữ liệu test tự chuẩn bị cho regression sinh từ test design (Phong toả TC-FB, Thu hồi TC-MR)..." — giữ các đoạn giải thích về user và file.
2. `class FreezeFixture` đổi tên thành `class UserFixture`; thêm `self.cash_responses = {}` trong `__init__` và trong `fresh_user()` ngay sau khi kiểm tra returncode thành công: `self.cash_responses[user_id] = resp`.
3. `FILES_DIR` đọc `CE_REGRESSION_FILES_DIR`, fallback `CE_REGRESSION_FREEZE_FILES_DIR`, mặc định `.data/regression_freeze_files` (giữ thư mục cũ để không sinh lại file):

```python
FILES_DIR = Path(os.getenv(
    "CE_REGRESSION_FILES_DIR",
    os.getenv("CE_REGRESSION_FREEZE_FILES_DIR",
              str(Path(__file__).resolve().parent / ".data" / "regression_freeze_files")),
))
```

4. Bỏ dòng `fixture = FreezeFixture()` (mỗi feature tự giữ instance riêng).
5. Thêm 2 hàm cuối file:

```python
def trans_id_of(resp):
    """TransID của giao dịch nạp tiền trong response bookkeeping (nếu có) — tìm khoá chứa "trans"
    ở mọi cấp, giá trị toàn chữ số. Dùng cho case cần 1 TransID thật của chính user test (Thu hồi
    TC-MR-053). Không có → None (case báo lỗi chuẩn bị dữ liệu, không đoán)."""
    if isinstance(resp, dict):
        for key, value in resp.items():
            if "trans" in str(key).lower() and str(value).isdigit():
                return str(value)
        for value in resp.values():
            found = trans_id_of(value)
            if found:
                return found
    return None


def jpeg_attachment():
    """Ảnh chứng từ hợp lệ (< 1MB) cho các case tạo yêu cầu — chép ảnh test có sẵn
    (OUTAPP_TICKET_TEST_IMAGE_PATH) vào FILES_DIR với tên cố định bank_test.jpg."""
    if not JPEG_SOURCE.exists():
        raise FixtureError(f"Thiếu ảnh jpeg nguồn {JPEG_SOURCE} (OUTAPP_TICKET_TEST_IMAGE_PATH)")
    data = JPEG_SOURCE.read_bytes()
    if len(data) >= 1_000_000:
        raise FixtureError(f"Ảnh {JPEG_SOURCE} nặng {len(data)} bytes — cần dưới 1MB (QC chặn ~1MB)")
    return _write("bank_test.jpg", data)
```

- [ ] **Step 5: Rút gọn `freeze_fixture.py` thành lớp re-export**

```python
"""Dữ liệu test của regression Phong toả số dư (TC-FB) — phần chung (tạo user, sinh file chứng
từ) đã tách sang test_fixture.py để Thu hồi tiền (TC-MR) dùng lại. File này giữ các tên cũ cho
regression_freeze.py và test, cùng instance `fixture` riêng của Phong toả (user dùng chung của
Phong toả không lẫn với Thu hồi)."""

from test_fixture import (  # noqa: F401 — re-export tên cũ
    DOC_FORMATS, FILES_DIR, JPEG_SOURCE, PDF_SIZES, PIN, REGISTER_ATTEMPTS, FixtureError,
    UserFixture, doc_files, invalid_files, png_files, sized_pdf,
)

FreezeFixture = UserFixture

fixture = FreezeFixture()
```

Kiểm tra: `test_freeze_regression.py` có test `patch.object(ffix, "JPEG_SOURCE", ...)` rồi gọi `ffix.doc_files()` (test_missing_jpeg_source_raises_fixture_error). Vì `doc_files` giờ đọc `test_fixture.JPEG_SOURCE`, sửa riêng test đó thành `patch.object(ffix.doc_files.__globals__ ... )` là KHÔNG được; thay vào đó đổi patch target của đúng test này sang `test_fixture` (`import test_fixture as tfix` rồi `patch.object(tfix, "JPEG_SOURCE", ...)`) — đây là sửa patch target do tách module, không đổi nội dung kiểm tra. Làm tương tự cho mọi test khác của Phong toả patch biến module của fixture (tìm `patch.object(ffix,`).

- [ ] **Step 6: Rút gọn phần đầu `regression_freeze.py`**

Thay dòng 9–172 hiện tại bằng:

```python
import asyncio
import re
from datetime import datetime, timedelta
from pathlib import Path

import browser_freeze as bfsvc
import freeze_fixture as ffix
import freeze_form as ff
import regression_core as core
import service_test_design as tdsvc
from regression_core import CaseAbort, Ctx, summarize  # noqa: F401 — tên cũ dùng trong handler/test

CASE_TIMEOUT_S = core.CASE_TIMEOUT_S
DEBUG_DUMP_TIMEOUT_S = core.DEBUG_DUMP_TIMEOUT_S
DEBUG_DIR = Path(__file__).resolve().parent
HANDLERS = {}


def handler(tc_id):
    def register(fn):
        HANDLERS[tc_id] = fn
        return fn
    return register


async def _default_open_page():
    """Mở tab freeze của browser dùng chung VÀ đăng nhập CS Tool trước khi bấm giờ case: chờ SSO
    (_ensure_logged_in() có thể chờ ~5 phút người vận hành đăng nhập) không bị tính vào
    CASE_TIMEOUT_S. Handler gọi lại ff.open_create_form() → _ensure_logged_in() lần nữa, lúc đó
    session đã sẵn nên chỉ là điều hướng qua menu."""
    await bfsvc._session.ensure_ready()
    page = bfsvc._session.page
    await bfsvc._ensure_logged_in(page)
    return page


async def run_case(tc_id, fixture=None, open_page=None):
    # Đọc CASE_TIMEOUT_S / DEBUG_DUMP_TIMEOUT_S / bfsvc.CS_ROOT_URL lúc gọi (test patch các tên này).
    return await core.run_case(
        tc_id, HANDLERS, fixture=fixture or ffix.fixture,
        open_page=open_page or _default_open_page, cs_url=bfsvc.CS_ROOT_URL, label="TC-FB",
        trace_name="freeze-regression", debug_prefix=DEBUG_DIR / "_debug_freeze_regression",
        timeout_s=CASE_TIMEOUT_S, dump_timeout_s=DEBUG_DUMP_TIMEOUT_S,
        on_finish=None if open_page else bfsvc._session.schedule_idle_close,
    )
```

Giữ docstring đầu file, thêm 1 câu: "Phần lõi (Ctx, run_case, khoá, chặn non-QC) nằm ở regression_core.py, dùng chung với Thu hồi tiền." Các import `time`, `weakref`, `urlparse`, `browser_trace` nếu không còn dùng thì bỏ. Từ dòng `TEST_DESIGN_FILE = ...` trở xuống giữ nguyên.

Test Phong toả patch `rf._dump_debug` / `rf._non_qc_reason` / `rf._RUN_LOCKS` (nếu có): đổi patch target sang `rf.core.dump_debug` / `rf.core.non_qc_reason` / `rf.core._RUN_LOCKS` — chỉ sửa target, không sửa assert.

- [ ] **Step 7: Run tests**

Run: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
Expected: PASS toàn bộ (test Phong toả + test_regression_core mới).

- [ ] **Step 8: Commit** (chỉ khi người dùng đồng ý commit)

```bash
git add apps/ce_workflow_agent/regression_core.py apps/ce_workflow_agent/test_fixture.py apps/ce_workflow_agent/regression_freeze.py apps/ce_workflow_agent/freeze_fixture.py apps/ce_workflow_agent/test_regression_core.py apps/ce_workflow_agent/test_freeze_regression.py
git commit -m "refactor: extract shared regression core and test fixture"
```

---

### Task 2: Khung TC-MR trên web app

**Files:**
- Create: `apps/ce_workflow_agent/regression_recovery.py` (khung: registry, run_case, bảng Loại yêu cầu)
- Modify: `apps/ce_workflow_agent/app.py` (khối `FREEZE_LEGACY_REPLACED_BY` … `_grouped_regression_cases`, `_run_freeze_test_design_case`, route `money_recovery_regression_run`)
- Modify: `apps/ce_workflow_agent/templates/feature_detail.html:470`
- Modify: `apps/ce_workflow_agent/test_freeze_regression.py` (test template `case_select`)
- Modify: `apps/ce_workflow_agent/test_freeze_money_recovery_test_data_override_route.py` (setUp)
- Test: `apps/ce_workflow_agent/test_recovery_regression.py`

**Interfaces:**
- Consumes: `regression_core.run_case`, `test_fixture.UserFixture`, `tdsvc.approved_testcases(path)`, `tdsvc.parse(text)`.
- Produces:
  - `regression_recovery.HANDLERS`, `handler(tc_id)`, `fixture` (`UserFixture`), `run_case(tc_id, fixture=None, open_page=None)`, `TEST_DESIGN_FILE`, `type_table() -> {int: {"name","desc","receiver_locked"}}`, `type_name(code)`, `type_desc(code)`, `CaseAbort`, `Ctx`.
  - `app.TEST_DESIGN_REGRESSION = {slug: {"module", "legacy", "legacy_group"}}`, `app._test_design_regression_cases(slug)`, `app._run_test_design_case(slug, tc_id, user)`, `app.RECOVERY_LEGACY_REPLACED_BY`, `app.RECOVERY_LEGACY_GROUP`, `import regression_recovery as rrsvc` trong app.

- [ ] **Step 1: Write the failing tests**

`apps/ce_workflow_agent/test_recovery_regression.py`:

```python
import asyncio
import os
import re
import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("WEB_PASSWORD", "test-password")
os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")

import app as webapp  # noqa: E402
import regression_recovery as rr  # noqa: E402
import service_test_design as tdsvc  # noqa: E402

MR_TD = APP_DIR / "docs" / "features" / "test_design" / "money_recovery.md"
DOT1 = [f"TC-MR-{n:03d}" for n in (1, 2, 3, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 19, 20, 21,
                                    22, 23, 24, 25, 26, 27, 28, 29, 30, 32, 33, 35, 39, 41, 42, 43,
                                    44, 47, 50, 52, 53, 54, 55, 58, 59, 60, 61, 62, 63, 64, 68)]


class TypeTableTest(unittest.TestCase):
    def test_reads_request_type_table_from_test_design(self):
        table = rr.type_table()
        self.assertEqual(sorted(table), list(range(1, 12)))
        self.assertEqual(table[4]["name"], "Xử lý giao dịch lỗi do nội bộ")
        self.assertEqual(table[4]["desc"], "Zalopay xử lý giao dịch lỗi từ giao dịch")
        self.assertEqual(table[6]["desc"], "Thu hồi từ yêu cầu {{ticket_id}}")
        self.assertEqual(table[11]["name"], "Thu hồi do lỗi giao dịch Số dư sinh lời")
        self.assertTrue(table[1]["receiver_locked"])
        self.assertFalse(table[4]["receiver_locked"])


class RecoveryWiringTest(unittest.TestCase):
    def test_tc_mr_cases_built_from_approved_rows(self):
        with patch.dict(rr.HANDLERS, {"TC-MR-001": AsyncMock()}, clear=True), \
             patch.object(webapp.runsvc, "latest", return_value={}):
            cases = webapp._grouped_regression_cases("money-recovery")
        ids = [c["id"] for c in cases]
        approved = [c["id"] for c in tdsvc.approved_testcases(MR_TD)]
        self.assertEqual(ids[:len(approved)], approved)
        by_id = {c["id"]: c for c in cases}
        self.assertEqual(by_id["TC-MR-001"]["automated"], "single")
        self.assertEqual(by_id["TC-MR-002"]["automated"], "pending")
        self.assertTrue(by_id["TC-MR-001"]["history"])
        # TC-01 cũ bị TC-MR-001 thay (đã duyệt + có handler); TC-02, TC-17 vẫn còn.
        self.assertNotIn("TC-01", ids)
        self.assertIn("TC-02", ids)
        self.assertIn("TC-17", ids)

    def test_legacy_shown_when_no_handler(self):
        with patch.dict(rr.HANDLERS, {}, clear=True), patch.object(webapp.runsvc, "latest", return_value={}):
            ids = [c["id"] for c in webapp._grouped_regression_cases("money-recovery")]
        for legacy in ("TC-01", "TC-02", "TC-03", "TC-04", "TC-16", "TC-25"):
            self.assertIn(legacy, ids)

    def test_legacy_map_targets_exist_in_file(self):
        approved = {c["id"] for c in tdsvc.approved_testcases(MR_TD)}
        for legacy, new_ids in webapp.RECOVERY_LEGACY_REPLACED_BY.items():
            self.assertTrue(set(new_ids) <= approved, legacy)


class RecoveryRouteTest(unittest.IsolatedAsyncioTestCase):
    async def test_route_dispatches_tc_mr_without_legacy_test_user(self):
        result = {"status": "pass", "actual": "✅ x", "checks": [], "started_at": "2026-10-05T10:00:00",
                  "duration_s": 1.0}
        with patch.dict(rr.HANDLERS, {"TC-MR-001": AsyncMock()}, clear=True), \
             patch.object(webapp.rrsvc, "run_case", AsyncMock(return_value=result)) as run, \
             patch.object(webapp.runsvc, "record") as record, \
             patch.object(webapp, "_require_test_user_id", side_effect=AssertionError("không được gọi")):
            out = await webapp.money_recovery_regression_run("TC-MR-001", user="qc")
        run.assert_awaited_once_with("TC-MR-001")
        record.assert_called_once()
        self.assertEqual(out["steps"]["run"]["status"], "pass")

    async def test_unknown_tc_mr_is_404(self):
        with patch.dict(rr.HANDLERS, {}, clear=True):
            with self.assertRaises(webapp.HTTPException) as e:
                await webapp.money_recovery_regression_run("TC-MR-001", user="qc")
        self.assertEqual(e.exception.status_code, 404)


class RecoveryTemplateTest(unittest.TestCase):
    def test_case_select_enabled_for_money_recovery(self):
        t = (APP_DIR / "templates" / "feature_detail.html").read_text(encoding="utf-8")
        self.assertIn("{% set case_select = slug in ('freeze-balance', 'money-recovery') %}", t)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m unittest apps/ce_workflow_agent/test_recovery_regression.py -v`
Expected: ERROR `No module named 'regression_recovery'`

- [ ] **Step 3: Write khung `regression_recovery.py`**

```python
"""Regression Thu hồi tiền sinh từ bộ test design đã duyệt (TC-MR-xxx) — xem spec
docs/superpowers/specs/2026-10-05-money-recovery-regression-from-test-design-design.md.

Nội dung case nằm ở docs/features/test_design/money_recovery.md; file này CHỈ chứa phần chạy.
Lõi (Ctx, run_case, khoá, chặn non-QC) ở regression_core.py dùng chung với Phong toả; thao tác
UI trên màn Thu hồi ở recovery_form.py. Tên Loại yêu cầu / Mô tả mặc định đọc từ bảng "Mã Loại
yêu cầu" của file test design (type_table()), không chép vào code."""

import asyncio
import functools
import os
import re
from datetime import datetime, timedelta
from pathlib import Path

import browser_recovery as brsvc
import regression_core as core
import service_test_design as tdsvc
import test_fixture as tfix
from regression_core import CaseAbort, Ctx  # noqa: F401

CASE_TIMEOUT_S = core.CASE_TIMEOUT_S
DEBUG_DUMP_TIMEOUT_S = core.DEBUG_DUMP_TIMEOUT_S
DEBUG_DIR = Path(__file__).resolve().parent
TEST_DESIGN_FILE = DEBUG_DIR / "docs" / "features" / "test_design" / "money_recovery.md"
HANDLERS = {}
fixture = tfix.UserFixture()


def handler(tc_id):
    def register(fn):
        HANDLERS[tc_id] = fn
        return fn
    return register


async def _default_open_page():
    """Mở tab "recovery" của browser dùng chung và đăng nhập trước khi bấm giờ case (chờ SSO
    không bị tính vào CASE_TIMEOUT_S) — cùng cách regression_freeze._default_open_page()."""
    await brsvc._session.ensure_ready()
    page = brsvc._session.page
    await brsvc._ensure_logged_in(page)
    return page


async def run_case(tc_id, fixture=None, open_page=None):
    return await core.run_case(
        tc_id, HANDLERS, fixture=fixture or globals()["fixture"],
        open_page=open_page or _default_open_page, cs_url=brsvc.CS_ROOT_URL, label="TC-MR",
        trace_name="recovery-regression", debug_prefix=DEBUG_DIR / "_debug_recovery_regression",
        timeout_s=CASE_TIMEOUT_S, dump_timeout_s=DEBUG_DUMP_TIMEOUT_S,
        on_finish=None if open_page else brsvc._session.schedule_idle_close,
    )


TYPE_TABLE_HEADER = ["Mã", "Loại yêu cầu (nguồn Ví)", "Mô tả mặc định", "Khoá thêm", "User ID nhận tiền"]


@functools.lru_cache(maxsize=1)
def type_table(path=TEST_DESIGN_FILE):
    """{mã request_type: {"name", "desc", "receiver_locked"}} từ bảng "Mã Loại yêu cầu ..." của
    file test design (mã 11 là loại duy nhất của nguồn MMF, tên bỏ hậu tố "(nguồn MMF)")."""
    for block in tdsvc.parse(Path(path).read_text(encoding="utf-8")):
        if block["type"] == "table" and block["header"] == TYPE_TABLE_HEADER:
            return {
                int(r[0]): {"name": re.sub(r"\s*\(nguồn MMF\)$", "", r[1]).strip(), "desc": r[2],
                            "receiver_locked": r[4] == "Khoá"}
                for r in block["rows"]
            }
    raise tfix.FixtureError("Không thấy bảng Mã Loại yêu cầu trong file test design Thu hồi tiền")


def type_name(code):
    return type_table()[code]["name"]


def type_desc(code):
    return type_table()[code]["desc"]
```

(Dòng `fixture=fixture or globals()["fixture"]` tránh tham số `fixture` che biến module cùng tên.)

- [ ] **Step 4: Tổng quát hoá phần test design trong `app.py`**

1. Thêm `import regression_recovery as rrsvc` ngay sau `import regression_freeze as rfsvc`.
2. Ngay sau `FREEZE_LEGACY_GROUP = ...` thêm:

```python
# TC cũ của Thu hồi tiền → các TC-MR thay thế (cột "Đã có" của file test design). TC-02 và TC-17
# không có trong bảng: case thay thế (TC-MR-006, 051, 056) đang "Chờ dev" nên TC cũ ở lại.
RECOVERY_LEGACY_REPLACED_BY = {
    "TC-01": ["TC-MR-001"],
    "TC-03": ["TC-MR-069"],
    "TC-04": ["TC-MR-102", "TC-MR-114"],
    "TC-16": ["TC-MR-005"],
    "TC-18": ["TC-MR-007"],
    "TC-19": ["TC-MR-008"],
    "TC-20": ["TC-MR-009"],
    "TC-21": ["TC-MR-010", "TC-MR-023", "TC-MR-060"],
    "TC-22": ["TC-MR-011"],
    "TC-23": ["TC-MR-012"],
    "TC-24": ["TC-MR-013"],
    "TC-25": ["TC-MR-014"],
}
RECOVERY_LEGACY_GROUP = "Regression cũ (chờ chuyển sang TC-MR)"

# Feature có tab Automation Test dựng từ file test design: module chứa HANDLERS/run_case, bảng
# TC cũ → TC mới, tên nhóm hiển thị TC cũ còn lại.
TEST_DESIGN_REGRESSION = {
    "freeze-balance": {"module": rfsvc, "legacy": FREEZE_LEGACY_REPLACED_BY,
                       "legacy_group": FREEZE_LEGACY_GROUP},
    "money-recovery": {"module": rrsvc, "legacy": RECOVERY_LEGACY_REPLACED_BY,
                       "legacy_group": RECOVERY_LEGACY_GROUP},
}
```

3. Đổi `def _freeze_test_design_cases():` thành `def _test_design_regression_cases(slug):`; bên trong thay `"freeze-balance"` bằng `slug` (cả `_test_design_file(slug)`, `runsvc.latest(slug)`, câu log `f"... {slug}"`) và `rfsvc.HANDLERS` bằng `TEST_DESIGN_REGRESSION[slug]["module"].HANDLERS`; docstring đổi "Case TC-FB" thành "Case TC-FB/TC-MR".
4. Trong `_grouped_regression_cases`, thay khối `if slug == "freeze-balance":` bằng:

```python
    if slug in TEST_DESIGN_REGRESSION:
        cfg = TEST_DESIGN_REGRESSION[slug]
        try:
            td_cases = _test_design_regression_cases(slug)
        except Exception:
            # File test design hỏng/không đọc được: vẫn mở được trang, hiện TC cũ như trước.
            logger.exception("Không dựng được case từ file test design %s", slug)
            td_cases = []
        # Chỉ case vừa "Đã duyệt" vừa có handler mới thay được TC cũ (= HANDLERS ∩ đã duyệt).
        handled = {c["id"] for c in td_cases if c["automated"] == "single"}
        legacy = [tc for tc in cases
                  if not set(cfg["legacy"].get(tc["id"], [tc["id"]])) <= handled]
        legacy = [{**tc, "group": cfg["legacy_group"], "group_key": "legacy",
                   "staleness": _regression_case_staleness(tc)}
                  for tc in _resolved_flat_cases(slug, legacy)]
        return td_cases + legacy
```

5. Đổi `async def _run_freeze_test_design_case(tc_id, user):` thành:

```python
async def _run_test_design_case(slug, tc_id, user):
    module = TEST_DESIGN_REGRESSION[slug]["module"]
    path = _test_design_file(slug)
    approved = {r["id"] for r in tdsvc.approved_testcases(path)} if path else set()
    if tc_id not in approved or tc_id not in module.HANDLERS:
        raise HTTPException(status_code=404, detail=f"{tc_id} chưa được duyệt hoặc chưa tự động hoá")
    result = await module.run_case(tc_id)
    await asyncio.to_thread(
        runsvc.record, slug, tc_id, result["started_at"], result["duration_s"],
        result["status"], result["actual"], user,
    )
    return {"checks": result["checks"], "duration_s": result["duration_s"],
            "steps": {"run": {"status": result["status"], "actual": result["actual"]}}}
```

   và route Phong toả gọi `return await _run_test_design_case("freeze-balance", tc_id, user)`.
6. Route `money_recovery_regression_run`: dòng đầu thân hàm (TRƯỚC `test_user_id = _require_test_user_id()`):

```python
    if tc_id.startswith("TC-MR-"):
        return await _run_test_design_case("money-recovery", tc_id, user)
```

   và sửa comment đầu route: thêm "Case TC-MR-xxx (sinh từ file test design) dùng user test do regression_recovery tự tạo, không dùng OUTAPP_TICKET_TEST_USER_ID."
7. `grep -n "_freeze_test_design_cases\|_run_freeze_test_design_case" apps/ce_workflow_agent/*.py` phải không còn kết quả.

- [ ] **Step 5: Template + test cũ**

`feature_detail.html` dòng `{% set case_select = slug == 'freeze-balance' %}` → `{% set case_select = slug in ('freeze-balance', 'money-recovery') %}`; comment phía trên đổi "Phong toả số dư (yêu cầu người vận hành)" thành "Phong toả số dư và Thu hồi tiền (yêu cầu người vận hành)".

`test_freeze_regression.py`, trong `FreezeCaseSelectTemplateTest.test_freeze_balance_has_no_group_buttons_but_has_case_select`, đổi chuỗi assert `"{% set case_select = slug == 'freeze-balance' %}"` thành `"{% set case_select = slug in ('freeze-balance', 'money-recovery') %}"`.

`test_freeze_money_recovery_test_data_override_route.py`, trong `setUp` của class có `self._handlers = patch.dict(webapp.rfsvc.HANDLERS, {}, clear=True)`, thêm:

```python
        self._mr_handlers = patch.dict(webapp.rrsvc.HANDLERS, {}, clear=True)
        self._mr_handlers.start()
        self.addCleanup(self._mr_handlers.stop)
```

- [ ] **Step 6: Run tests**

Run: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
Expected: PASS.

- [ ] **Step 7: Commit** (chỉ khi người dùng đồng ý commit)

```bash
git add apps/ce_workflow_agent/regression_recovery.py apps/ce_workflow_agent/app.py apps/ce_workflow_agent/templates/feature_detail.html apps/ce_workflow_agent/test_recovery_regression.py apps/ce_workflow_agent/test_freeze_regression.py apps/ce_workflow_agent/test_freeze_money_recovery_test_data_override_route.py
git commit -m "feat: money recovery automation tab from test design"
```

---

### Task 3: `recovery_form.py` — thao tác UI, dò DOM sống

**Files:**
- Create: `apps/ce_workflow_agent/recovery_form.py`
- Test: `apps/ce_workflow_agent/test_recovery_regression.py` (thêm class)
- Modify: `docs/superpowers/specs/2026-10-05-money-recovery-regression-from-test-design-design.md` (thêm mục "Verify Đợt 1 — dò DOM sống (Task 3)")

**Interfaces:**
- Consumes: `brsvc._ensure_logged_in(page)`, `brsvc._session`, `ff.money(text)` (freeze_form), `ff.type_into` làm mẫu.
- Produces (mọi hàm `async`, tham số đầu là `page`, trừ hàm thuần ghi chú `def`):
  - `LABELS: dict[key, nhãn]` với key: `creator, requestDate, source, type, department, issueBy, userFrom, receiver, transId, transDate, amount, recovered, remaining, attachment, reason, eform, note`.
  - `def modal(page)`, `def form_item(page, key)`, `def control(page, key)`.
  - `open_create_form(page)`, `close_form(page)`, `cancel(page)` (bấm "Huỷ"), `reset(page)` (bấm "Reset"), `modal_open(page) -> bool`, `modal_title(page) -> str`, `modal_buttons(page) -> list[str]` (khoảng trắng gộp 1 dấu cách, vd `"Tạo mới"`), `required_labels(page) -> list[str]`.
  - `value(page, key) -> str` (select: text đang chọn hoặc ""; input/textarea: giá trị), `placeholder(page, key) -> str`, `is_locked(page, key) -> bool`.
  - `dropdown_opens(page, key) -> bool`, `dropdown_options(page, key) -> list[str]` (đủ danh sách kể cả list ảo phải cuộn, đúng thứ tự), `select_text(page, key, text)`.
  - `fill(page, key, text)` (fill + Tab), `type_into(page, key, text) -> list[str]` (gõ từng phím, giá trị sau mỗi phím), `paste(page, key, text)` (chọn hết nội dung ô rồi `keyboard.insert_text`, Tab), `blur(page)`.
  - `field_error(page, key) -> str` ("" nếu không có), `help_lines(page, key) -> list[str]` (các dòng chữ hiển thị dưới control, không gồm lỗi).
  - `fill_user(page, user_id) -> {"lines": list[str], "api": dict|None}` (điền User ID cần thu hồi + Tab, chờ response `users:read`).
  - `fill_trans_id(page, text) -> {"lookups": int, "error": str, "link": str}` (`lookups` = số request `trans-info:read` phát sinh).
  - `freeze_toggle_state(page) -> {"present": bool, "checked": bool, "disabled": bool}`, `set_freeze_toggle(page, checked)`, `freeze_ticket_options(page) -> list[{"text","checked","disabled"}]`.
  - `upload_attachment(page, path)`.
  - `fill_standard(page, user_id, *, source="Ví", type_=None, department="CS", amount=1000, attachment=None, issue_by=None)` — chọn theo thứ tự Nguồn tiền → Loại → Bộ phận → (Phòng ban) → User ID → Số tiền → chứng từ; tham số `None` = bỏ qua field đó; `attachment=None` = bỏ qua, truyền `Path` để upload.
  - `submit(page, clicks=1, wait_ms=4000) -> {"posts": [{"url","status","body"}], "notices": list[str], "button_busy": bool, "clicked": int, "modal_open": bool}` (posts = mọi POST tới API thu hồi trong lúc bấm).
  - `def create_calls(result) -> list[post]` (post có `CREATE_MARK = "requests:create"` trong url), `def created_id(post) -> str|None`, `def created_data(post) -> dict`, `def error_of(post) -> str` ("" nếu không lỗi).
  - `ticket_count(page, user_id) -> int` (lọc danh sách theo User ID cần thu hồi, đếm dòng), `find_row(page, ticket_id, user_id) -> {tên cột: text}`, `open_detail(page, ticket_id, user_id) -> (detail_page, {nhãn: giá trị})` (trang chi tiết mở ở TAB MỚI — người gọi đóng `detail_page` khi xong).

- [ ] **Step 1: Write the failing test (phần thuần, không cần trình duyệt)**

Thêm vào `test_recovery_regression.py`:

```python
import recovery_form as rf  # noqa: E402


class RecoveryFormPureTest(unittest.TestCase):
    def test_created_id_and_error(self):
        ok = {"url": "https://x/requests:create", "status": 200, "body": {"data": {"id": 10101, "request_type": 4}}}
        bad = {"url": "https://x/requests:create", "status": 200,
               "body": {"error": {"code": 9, "error_message": "FailedPrecondition: sai"}}}
        other = {"url": "https://x/users:read", "status": 200, "body": {}}
        result = {"posts": [other, ok]}
        self.assertEqual(rf.create_calls(result), [ok])
        self.assertEqual(rf.created_id(ok), "10101")
        self.assertEqual(rf.created_data(ok)["request_type"], 4)
        self.assertEqual(rf.error_of(ok), "")
        self.assertIsNone(rf.created_id(bad))
        self.assertIn("FailedPrecondition", rf.error_of(bad))

    def test_labels_cover_all_keys(self):
        for key in ("creator", "requestDate", "source", "type", "department", "issueBy", "userFrom",
                    "receiver", "transId", "transDate", "amount", "recovered", "remaining",
                    "attachment", "reason", "eform", "note"):
            self.assertIn(key, rf.LABELS)
```

- [ ] **Step 2: Run to verify it fails**

Run: `.venv/bin/python -m unittest apps/ce_workflow_agent/test_recovery_regression.py -v`
Expected: ERROR `No module named 'recovery_form'`

- [ ] **Step 3: Viết `recovery_form.py` (bản đầu, sẽ chỉnh theo DOM sống ở Step 4)**

```python
"""Thao tác Playwright dùng chung trên màn "Thu hồi" (Phong toả & Thu hồi > Thu hồi) cho regression
TC-MR (regression_recovery.py). Cùng kỹ thuật freeze_form.py: tìm field theo NHÃN của form item
antd (không theo id tự sinh), panel dropdown loại trừ `-hidden`, nút bấm `exact=True`. Selector
dò sống ở Task 3 của plan Đợt 1 — xem mục "Verify Đợt 1 — dò DOM sống (Task 3)" trong spec.
Field id đã biết từ browser_recovery.py: `Tạo yêu cầu_sourceType/requestType/createdByDepartment/
issueBy/userFrom/files/reason`, `amount`."""

import asyncio
import re

import browser_recovery as brsvc

MODAL = ".ant-modal-wrap:not([style*='display: none']) .ant-modal"
OPEN_DROPDOWN = ".ant-select-dropdown:not(.ant-select-dropdown-hidden)"
NOTICE = ".ant-notification-notice, .ant-message-notice"
API_MARK = "regain"  # dò sống: phần URL chung của API module Thu hồi — sửa nếu khác
CREATE_MARK = "requests:create"
USER_READ_MARK = "users:read"
TRANS_READ_MARK = "trans-info:read"
FREEZE_TICKETS_MARK = "unfreeze-balance-tickets:read"
LIST_READ_MARK = "requests:read"  # dò sống: API danh sách — sửa nếu khác
LABELS = {
    "creator": "Người tạo yêu cầu", "requestDate": "Ngày yêu cầu",
    "source": "Nguồn tiền cần thu hồi", "type": "Loại yêu cầu",
    "department": "Bộ phận tạo yêu cầu", "issueBy": "Phòng ban / Merchant / Bank gây lỗi",
    "userFrom": "User ID cần thu hồi", "receiver": "User ID nhận tiền", "transId": "TransID",
    "transDate": "Ngày giao dịch", "amount": "Số tiền thu hồi", "recovered": "Số tiền đã thu hồi",
    "remaining": "Số tiền còn lại", "attachment": "Chứng từ đính kèm",
    "reason": "Mô tả chi tiết giao dịch", "eform": "Số eform", "note": "Mô tả",
}
SELECTS = {"source", "type", "department", "issueBy"}
FREEZE_TOGGLE = "Mở phong tỏa khi thu hồi"


def modal(page):
    return page.locator(MODAL).last


def form_item(page, key):
    label = page.locator(f'label:text-is("{LABELS[key]}")')
    return modal(page).locator(".ant-form-item").filter(has=label).first


def control(page, key):
    item = form_item(page, key)
    if key in SELECTS:
        return item.locator(".ant-select").first
    if key == "attachment":
        return item.locator('input[type="file"]').first
    return item.locator("input, textarea").first


async def blur(page):
    await page.keyboard.press("Tab")
    await page.wait_for_timeout(400)


async def open_create_form(page):
    await brsvc._ensure_logged_in(page)
    await page.get_by_role("button", name="Tạo yêu cầu", exact=True).click()
    await modal(page).locator(".ant-modal-title").wait_for(state="visible", timeout=10000)


async def modal_open(page):
    return await page.locator(MODAL).count() > 0 and await modal(page).is_visible()


async def close_form(page):
    if not await modal_open(page):
        return
    try:
        await modal(page).locator(".ant-modal-close").click(timeout=3000)
        await page.locator(MODAL).first.wait_for(state="hidden", timeout=5000)
    except Exception:
        await page.keyboard.press("Escape")


async def cancel(page):
    await modal(page).get_by_role("button", name=re.compile(r"^\s*Hu[ỷỷ]\s*$")).click()
    await page.wait_for_timeout(500)


async def reset(page):
    await modal(page).get_by_role("button", name="Reset", exact=True).click()
    await page.wait_for_timeout(500)


async def modal_title(page):
    return (await modal(page).locator(".ant-modal-title").inner_text()).strip()


async def modal_buttons(page):
    texts = await modal(page).locator(".ant-modal-footer button, .ant-form button").all_inner_texts()
    return [" ".join(t.split()) for t in texts if t.strip()]


async def required_labels(page):
    texts = await modal(page).locator("label.ant-form-item-required").all_inner_texts()
    return [t.strip() for t in texts]


async def value(page, key):
    if key in SELECTS:
        item = form_item(page, key).locator(".ant-select-selection-item")
        return (await item.first.inner_text()).strip() if await item.count() else ""
    return (await control(page, key).input_value()).strip()


async def placeholder(page, key):
    if key in SELECTS:
        ph = form_item(page, key).locator(".ant-select-selection-placeholder")
        return (await ph.first.inner_text()).strip() if await ph.count() else ""
    return (await control(page, key).get_attribute("placeholder") or "").strip()


async def is_locked(page, key):
    if key in SELECTS:
        cls = await control(page, key).get_attribute("class") or ""
        return "ant-select-disabled" in cls
    c = control(page, key)
    return await c.is_disabled() or (await c.get_attribute("readonly")) is not None


async def dropdown_opens(page, key):
    await control(page, key).click(force=True)
    await page.wait_for_timeout(600)
    opened = await page.locator(OPEN_DROPDOWN).count() > 0
    await page.keyboard.press("Escape")
    await page.wait_for_timeout(200)
    return opened


async def dropdown_options(page, key):
    """Toàn bộ option theo thứ tự — dropdown antd dùng list ảo (chỉ render ~8 dòng) nên cuộn
    `.rc-virtual-list-holder` tới khi không thấy option mới."""
    await control(page, key).click(force=True)
    await page.wait_for_timeout(500)
    seen = []
    holder = page.locator(f"{OPEN_DROPDOWN} .rc-virtual-list-holder")
    for _ in range(30):
        texts = await page.locator(f"{OPEN_DROPDOWN} .ant-select-item-option-content").all_inner_texts()
        new = [t.strip() for t in texts if t.strip() not in seen]
        seen += new
        if not new or not await holder.count():
            break
        await holder.first.evaluate("e => e.scrollTop += 160")
        await page.wait_for_timeout(200)
    await page.keyboard.press("Escape")
    await page.wait_for_timeout(200)
    return seen


async def select_text(page, key, text):
    await control(page, key).click(force=True)
    holder = page.locator(f"{OPEN_DROPDOWN} .rc-virtual-list-holder")
    option = page.locator(f"{OPEN_DROPDOWN} .ant-select-item-option-content").filter(
        has_text=re.compile("^" + re.escape(text) + "$"))
    for _ in range(30):
        if await option.count() and await option.first.is_visible():
            break
        if not await holder.count():
            break
        await holder.first.evaluate("e => e.scrollTop += 160")
        await page.wait_for_timeout(200)
    await option.first.click(force=True, timeout=10000)
    await page.wait_for_timeout(400)


async def fill(page, key, text):
    c = control(page, key)
    await c.fill("")
    await c.fill(str(text))
    await blur(page)


async def type_into(page, key, text):
    """Gõ từng phím như người dùng; trả giá trị ô sau mỗi phím (biết ký tự nào bị FE chặn). Bấm lại
    vào ô + End nếu ô render lại và mất focus (gặp ở ô Số tiền màn Phong toả)."""
    c = control(page, key)
    await c.click()
    await c.select_text()
    await page.keyboard.press("Backspace")
    seen = []
    for ch in text:
        if not await c.evaluate("e => document.activeElement === e"):
            await c.click()
            await page.keyboard.press("End")
        await page.keyboard.type(ch)
        seen.append(await c.input_value())
    return seen


async def paste(page, key, text):
    c = control(page, key)
    await c.click()
    await c.select_text()
    await page.keyboard.insert_text(text)
    await blur(page)


async def field_error(page, key):
    texts = await form_item(page, key).locator(".ant-form-item-explain-error").all_inner_texts()
    return " ".join(t.strip() for t in texts if t.strip())


async def help_lines(page, key):
    """Dòng chữ hiển thị dưới control (vd "Trang Trang - 84388838362", "Số dư ví: 213,456"), bỏ
    giá trị của chính control và thông báo lỗi."""
    item = form_item(page, key)
    text = await item.locator(".ant-form-item-control").first.inner_text()
    errors = set(t.strip() for t in await item.locator(".ant-form-item-explain-error").all_inner_texts())
    own = await value(page, key) if key not in ("attachment",) else ""
    return [ln.strip() for ln in text.splitlines()
            if ln.strip() and ln.strip() not in errors and ln.strip() != own]


async def fill_user(page, user_id):
    api = None
    try:
        async with page.expect_response(lambda r: USER_READ_MARK in r.url, timeout=10000) as info:
            await fill(page, "userFrom", user_id)
        try:
            api = await (await info.value).json()
        except Exception:
            api = None
    except Exception:
        pass  # không có lời gọi (vd ô rỗng) — đọc những gì form hiện
    await page.wait_for_timeout(800)
    return {"lines": await help_lines(page, "userFrom"), "api": api}


async def fill_trans_id(page, text):
    lookups = []

    def on_request(req):
        if TRANS_READ_MARK in req.url:
            lookups.append(req.url)
    page.on("request", on_request)
    try:
        await fill(page, "transId", text)
        await page.wait_for_timeout(1500)
    finally:
        page.remove_listener("request", on_request)
    link = modal(page).get_by_text(re.compile(r"Xem chi tiết giao dịch với transID"))
    link_text = (await link.first.inner_text()).strip() if await link.count() else ""
    return {"lookups": len(lookups), "error": await field_error(page, "transId"), "link": link_text}


def _freeze_toggle(page):
    return modal(page).locator(".ant-checkbox-wrapper").filter(has_text=FREEZE_TOGGLE).first


async def freeze_toggle_state(page):
    w = _freeze_toggle(page)
    if not await w.count():
        return {"present": False, "checked": False, "disabled": False}
    cls = await w.get_attribute("class") or ""
    return {"present": True, "checked": "ant-checkbox-wrapper-checked" in cls,
            "disabled": "ant-checkbox-wrapper-disabled" in cls}


async def set_freeze_toggle(page, checked):
    state = await freeze_toggle_state(page)
    if state["present"] and not state["disabled"] and state["checked"] != checked:
        if checked:
            try:
                async with page.expect_response(lambda r: FREEZE_TICKETS_MARK in r.url, timeout=10000):
                    await _freeze_toggle(page).click()
            except Exception:
                pass
        else:
            await _freeze_toggle(page).click()
        await page.wait_for_timeout(600)


async def freeze_ticket_options(page):
    out = []
    boxes = modal(page).locator(".ant-checkbox-wrapper").filter(has_not_text=FREEZE_TOGGLE)
    for i in range(await boxes.count()):
        b = boxes.nth(i)
        cls = await b.get_attribute("class") or ""
        out.append({"text": " ".join((await b.inner_text()).split()),
                    "checked": "ant-checkbox-wrapper-checked" in cls,
                    "disabled": "ant-checkbox-wrapper-disabled" in cls})
    return out


async def upload_attachment(page, path):
    await control(page, "attachment").set_input_files(str(path))
    await page.wait_for_timeout(800)


async def fill_standard(page, user_id, *, source="Ví", type_=None, department="CS", amount=1000,
                        attachment=None, issue_by=None):
    """Điền form tạo theo luồng chuẩn. Nguồn tiền PHẢI chọn trước Loại yêu cầu (Loại bị khoá tới
    khi có Nguồn tiền — verify sống 2026-09-14 trong browser_recovery.create_request)."""
    if source:
        await select_text(page, "source", source)
    if type_:
        await select_text(page, "type", type_)
    if department:
        await select_text(page, "department", department)
    if issue_by:
        await select_text(page, "issueBy", issue_by)
    if user_id is not None:
        await fill_user(page, user_id)
    if amount is not None:
        await fill(page, "amount", amount)
    if attachment is not None:
        await upload_attachment(page, attachment)


_BUSY_WATCH_JS = """b => {
    const mark = () => {
        if (b.classList.contains('ant-btn-loading') || b.disabled) window.__ceBtnBusy = true;
    };
    window.__ceBtnBusy = false;
    new MutationObserver(mark).observe(b, {attributes: true, childList: true, subtree: true});
}"""


async def submit(page, clicks=1, wait_ms=4000):
    """Bấm "Tạo mới" `clicks` lần, ghi mọi response POST của API Thu hồi và mọi thông báo hiện ra
    trong `wait_ms` — cùng cách freeze_form.submit()."""
    posts, tasks = [], []

    async def grab(resp):
        try:
            body = await resp.json()
        except Exception:
            body = None
        posts.append({"url": resp.url, "status": resp.status, "body": body})

    def on_response(resp):
        if resp.request.method == "POST" and (API_MARK in resp.url or CREATE_MARK in resp.url):
            tasks.append(asyncio.ensure_future(grab(resp)))

    page.on("response", on_response)
    seen, busy, clicked = [], False, 0
    try:
        btn = modal(page).get_by_role("button", name="Tạo mới", exact=True)
        try:
            await btn.evaluate(_BUSY_WATCH_JS, timeout=3000)
        except Exception:
            pass
        for _ in range(clicks):
            try:
                await btn.click(force=True, no_wait_after=True, timeout=3000)
                clicked += 1
            except Exception:
                break
        try:
            busy = bool(await page.evaluate("() => window.__ceBtnBusy === true"))
        except Exception:
            pass
        for _ in range(max(1, wait_ms // 500)):
            for n in [t.strip() for t in await page.locator(NOTICE).all_inner_texts() if t.strip()]:
                if n not in seen:
                    seen.append(n)
            await page.wait_for_timeout(500)
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
    finally:
        page.remove_listener("response", on_response)
    return {"posts": posts, "notices": seen, "button_busy": busy, "clicked": clicked,
            "modal_open": await modal_open(page)}


def create_calls(result):
    return [p for p in result["posts"] if CREATE_MARK in p["url"]]


def created_data(post):
    body = post.get("body") or {}
    data = body.get("data", body) if isinstance(body, dict) else {}
    return data if isinstance(data, dict) else {}


def created_id(post):
    if (post.get("body") or {}).get("error"):
        return None
    rid = created_data(post).get("id")
    return str(rid) if rid not in (None, "", 0) else None


def error_of(post):
    body = post.get("body") or {}
    err = body.get("error") if isinstance(body, dict) else None
    if err:
        return err.get("error_message") or err.get("message") or str(err)
    if post.get("status", 200) >= 400:
        return f"HTTP {post.get('status')}"
    return ""


async def _search(page, user_id):
    """Lọc danh sách theo "User ID cần thu hồi" (ô lọc trên trang danh sách, KHÔNG phải form tạo)."""
    await brsvc._ensure_logged_in(page)
    box = page.locator(".ant-form-item").filter(
        has=page.locator('label:text-is("User ID cần thu hồi")')).locator("input").first
    await box.fill(str(user_id))
    try:
        async with page.expect_response(lambda r: LIST_READ_MARK in r.url, timeout=20000):
            await page.get_by_role("button", name="Tìm kiếm", exact=True).click()
    except Exception:
        await page.get_by_role("button", name="Tìm kiếm", exact=True).click()
    await page.wait_for_timeout(800)


async def ticket_count(page, user_id):
    await _search(page, user_id)
    return await page.locator(".ant-table-tbody .ant-table-row").count()


async def find_row(page, ticket_id, user_id):
    for _ in range(3):
        await _search(page, user_id)
        row = page.locator(".ant-table-row").filter(
            has=page.locator("td").filter(has_text=re.compile("^" + re.escape(str(ticket_id)) + "$"))).first
        if await row.count():
            header = [t.strip() for t in await page.locator(".ant-table-thead th").all_inner_texts()]
            cells = [t.strip() for t in await row.locator("td").all_inner_texts()]
            return dict(zip(header, cells))
        await page.wait_for_timeout(2000)
    raise LookupError(f"Không thấy ticket {ticket_id} khi lọc User ID {user_id}")


_DETAIL_JS = """root => {
    const out = {};
    for (const item of root.querySelectorAll('.ant-form-item')) {
        const label = item.querySelector('.ant-form-item-label label');
        if (!label) continue;
        const key = label.innerText.trim().replace(/:$/, '').trim();
        const input = item.querySelector('input, textarea');
        const sel = item.querySelector('.ant-select-selection-item');
        const value = sel ? sel.innerText.trim() : (input ? input.value.trim()
            : (item.querySelector('.ant-form-item-control') || {innerText: ''}).innerText.trim());
        if (key && !(key in out)) out[key] = value;
    }
    return out;
}"""


async def open_detail(page, ticket_id, user_id):
    """Trang chi tiết ".../request/{id}" mở ở TAB MỚI khi bấm ID trên danh sách (khảo sát 04/10).
    Trả (trang chi tiết, {nhãn: giá trị}); người gọi đóng trang chi tiết khi xong."""
    await find_row(page, ticket_id, user_id)
    row = page.locator(".ant-table-row").filter(has_text=str(ticket_id)).first
    async with page.context.expect_page(timeout=15000) as info:
        await row.get_by_text(str(ticket_id), exact=True).first.click()
    detail = await info.value
    await detail.wait_for_load_state("domcontentloaded")
    await detail.get_by_text("Chi tiết yêu cầu thu hồi tiền").first.wait_for(timeout=15000)
    await detail.wait_for_timeout(1500)
    return detail, await detail.locator("body").evaluate(_DETAIL_JS)
```

- [ ] **Step 4: Dò DOM sống và sửa từng hàm cho khớp**

Khởi động uvicorn riêng cổng 8801, viết script tạm trong scratchpad (không đặt trong repo) dùng `browser_shared_session` (headed, storage state có sẵn), mở màn Thu hồi qua `brsvc._ensure_logged_in`, rồi kiểm tra từng hàm ở Interfaces trên form THẬT. Được phép: mở form, chọn, gõ, xoá, Reset, Huỷ, lọc danh sách, mở chi tiết ticket có sẵn (10069). Được phép tạo ĐÚNG 1 yêu cầu trên 1 user test mới (`test_fixture.UserFixture().fresh_user(100_000)`) để kiểm `submit`/`create_calls`/`created_id`/`find_row`/`open_detail`. KHÔNG bấm Xử lý/Duyệt/Từ chối. Với mỗi hàm ghi lại DOM thật đã thấy và sửa code nếu khác (selector, URL marker `API_MARK`/`LIST_READ_MARK`, cách đọc help line, checkbox phong toả, tab mới của chi tiết, nhãn chi tiết). Cụ thể phải xác nhận:
1. Nhãn 17 field đúng chuỗi trong `LABELS` (đặc biệt "Mô tả" vs "Mô tả chi tiết giao dịch", "Số tiền thu hồi").
2. `dropdown_options("issueBy")` trả đủ danh sách dài (list ảo) đúng thứ tự.
3. `help_lines("userFrom")` sau `fill_user(250505000000976)` trả các dòng "Trang Trang - 84388838362", "Số dư ví: …", "Số dư bị phong tỏa: …"; `fill_user()["api"]` có số dư (ghi tên khoá thật, vd `balance`, `frozen_balance`).
4. `freeze_toggle_state` / `freeze_ticket_options` với user 250505000000976 (live 04/10 có 2 ticket phong toả).
5. `fill_trans_id("123456789")`, `("abc")`, `("260818000001295")` trả `error`/`lookups`/`link` đúng như mô tả trong file test design.
6. `submit` trên form trống: `posts` rỗng, lỗi hiện dưới các field.
7. URL thật của API tạo / danh sách / chi tiết, và tên cột danh sách (ID, Nội dung yêu cầu, Nguồn tiền, Ngày tạo yêu cầu, Trạng thái, Người tạo, Người phê duyệt).
8. Nhãn trên trang chi tiết cho: Mô tả chi tiết giao dịch, Phòng ban / Merchant / Bank gây lỗi, Số eform, Ghi chú/Mô tả, Ngày giao dịch, Số tiền còn lại.

Thêm vào cuối spec mục:

```markdown
## Verify Đợt 1 — dò DOM sống (Task 3, <ngày>)

- API: tạo <url>, danh sách <url>, users:read <url>, trans-info:read <url>, unfreeze-balance-tickets:read <url>.
- Cột danh sách thật: <liệt kê>.
- Nhãn trang chi tiết thật: <liệt kê>.
- Khác so với bản đầu recovery_form.py: <hàm — đã thấy gì — đã sửa thế nào>.
- Yêu cầu tạo khi dò: <ticket id — UserID>.
```

Không chạy handler nào ở task này.

- [ ] **Step 5: Run tests**

Run: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
Expected: PASS.

- [ ] **Step 6: Commit** (chỉ khi người dùng đồng ý commit)

```bash
git add apps/ce_workflow_agent/recovery_form.py apps/ce_workflow_agent/test_recovery_regression.py docs/superpowers/specs/2026-10-05-money-recovery-regression-from-test-design-design.md
git commit -m "feat: money recovery form helpers verified on QC"
```

---

### Task 4: Handler form chỉ đọc (23 case, không bấm Tạo mới với dữ liệu hợp lệ)

Case: TC-MR-002, 003, 015, 016, 017, 019, 026, 027, 028, 032, 035, 041, 042, 043, 047, 050, 052, 054, 055, 058, 059, 061, 062.

**Files:**
- Modify: `apps/ce_workflow_agent/regression_recovery.py`
- Test: `apps/ce_workflow_agent/test_recovery_regression.py`

**Interfaces:**
- Consumes: Task 2 (`handler`, `type_name`, `type_desc`, `CaseAbort`), Task 3 (`recovery_form` API), `freeze_form.money`.
- Produces: hằng `SHARED_USER`, `SHARED_USER_LABEL`, `UNKNOWN_USER`, `RECEIVER`, `RECEIVER_LABEL`, `NONRECOVERABLE_TRANS`, `WALLET`, `MMF`, `INTERNAL` (= mã 4), `CS_ACCOUNT`, `ISSUE_BY_CS`, `LITERALS`; helper `_open_wallet_internal(ctx)`, `_check_no_create_call(ctx, result)`, `_desc_with_trans(code, trans_id)`.

- [ ] **Step 1: Write the failing tests**

Thêm vào `test_recovery_regression.py`:

```python
READONLY = [f"TC-MR-{n:03d}" for n in (2, 3, 15, 16, 17, 19, 26, 27, 28, 32, 35, 41, 42, 43, 47, 50,
                                       52, 54, 55, 58, 59, 61, 62)]


class ReadonlyHandlersRegisteredTest(unittest.TestCase):
    def test_registered(self):
        for tc_id in READONLY:
            self.assertIn(tc_id, rr.HANDLERS)


class LiteralsInTestDesignTest(unittest.TestCase):
    def test_every_hardcoded_expectation_is_in_the_file(self):
        text = MR_TD.read_text(encoding="utf-8")
        for literal in rr.LITERALS:
            self.assertIn(literal, text, literal)


class DescWithTransTest(unittest.TestCase):
    def test_mapping_matches_tc_059(self):
        t = "260818000001295"
        self.assertEqual(rr._desc_with_trans(4, t), "Zalopay xử lý giao dịch lỗi từ giao dịch " + t)
        self.assertEqual(rr._desc_with_trans(10, t), "Zalopay xử lý giao dịch lỗi từ giao dịch " + t)
        self.assertEqual(rr._desc_with_trans(9, t), "Zalopay xử lý giao dịch chuyển nhầm tiền " + t)
        self.assertEqual(rr._desc_with_trans(3, t), "Yêu cầu tất toán tài khoản theo yêu cầu khách hàng")
        self.assertEqual(rr._desc_with_trans(6, t), "Thu hồi từ yêu cầu {{ticket_id}}")


def _patch_form(**overrides):
    """Patch toàn bộ recovery_form bằng AsyncMock (giá trị mặc định rỗng) + các override."""
    import recovery_form as form
    names = ["open_create_form", "close_form", "cancel", "reset", "modal_open", "modal_title",
             "modal_buttons", "required_labels", "value", "placeholder", "is_locked",
             "dropdown_opens", "dropdown_options", "select_text", "fill", "type_into", "paste",
             "field_error", "help_lines", "fill_user", "fill_trans_id", "freeze_toggle_state",
             "set_freeze_toggle", "freeze_ticket_options", "upload_attachment", "fill_standard",
             "submit", "ticket_count", "find_row", "open_detail", "blur"]
    patches = [patch.object(form, n, overrides.get(n, AsyncMock(return_value=None))) for n in names]
    return patches


class ReadonlyHandlerLogicTest(unittest.IsolatedAsyncioTestCase):
    async def _run(self, tc_id, **overrides):
        ctx = rr.Ctx(MagicMock(), MagicMock(), tc_id)
        ps = _patch_form(**overrides)
        for p in ps:
            p.start()
        try:
            await rr.HANDLERS[tc_id](ctx)
        finally:
            for p in ps:
                p.stop()
        return ctx

    async def test_027_bug_value_fails(self):
        ctx = await self._run("TC-MR-027",
                              type_into=AsyncMock(return_value=["1", "10", "100", "1,000", "1,000", "10,005"]),
                              value=AsyncMock(return_value="10,005"))
        self.assertFalse(all(c["ok"] for c in ctx.checks))
        self.assertTrue(any("BUG-MR-01" in c["check"] for c in ctx.checks))

    async def test_055_no_lookup_and_message(self):
        ctx = await self._run("TC-MR-055", fill_trans_id=AsyncMock(
            return_value={"lookups": 0, "error": "TransID phải là số nguyên dương", "link": ""}))
        self.assertTrue(all(c["ok"] for c in ctx.checks), ctx.checks)

    async def test_015_type_locked_then_ten_options(self):
        names = [rr.type_name(c) for c in range(1, 11)]
        ctx = await self._run("TC-MR-015", dropdown_opens=AsyncMock(return_value=False),
                              dropdown_options=AsyncMock(return_value=names))
        self.assertTrue(all(c["ok"] for c in ctx.checks), ctx.checks)
```

- [ ] **Step 2: Run to verify they fail**

Run: `.venv/bin/python -m unittest apps/ce_workflow_agent/test_recovery_regression.py -v`
Expected: FAIL/ERROR (handler chưa có, `rr.LITERALS` chưa có).

- [ ] **Step 3: Viết hằng, helper và 23 handler**

Thêm vào khối import đầu `regression_recovery.py`: `import unicodedata`, `import freeze_form as ff` (dùng `ff.money()` đổi "1,000" → 1000) và `import recovery_form as rf`. Rồi thêm vào sau `type_desc`:

```python
SHARED_USER = "250505000000976"
SHARED_USER_LABEL = "Trang Trang - 84388838362"
UNKNOWN_USER = "999999999999999"
RECEIVER = "181203000001502"
RECEIVER_LABEL = "Qtran - 84983692452"
NONRECOVERABLE_TRANS = "260818000001295"
WALLET, MMF = "Ví", "MMF"
INTERNAL = 4  # mã "Xử lý giao dịch lỗi do nội bộ" — loại dùng cho luồng tạo chuẩn
CS_ACCOUNT = os.getenv("OUTAPP_TICKET_SSO_EMAIL", "trangtt2@vng.com.vn").split("@")[0]
ISSUE_BY_CS = "CS - Phòng CSKH"
DEPARTMENTS = ["CS", "FA", "OP"]
USER_REQUIRED_MSG = "Please enter User ID cần thu hồi"
TRANS_NOT_INT_MSG = "TransID phải là số nguyên dương"
TRANS_NOT_FOUND_MSG = "Đã xảy ra lỗi khi lấy thông tin giao dịch: Transaction with transID= 123456789 does not exist"
FORM_TITLE = "Tạo yêu cầu thu hồi tiền"
REQUIRED = ["Người tạo yêu cầu", "Ngày yêu cầu", "Nguồn tiền cần thu hồi", "Loại yêu cầu",
            "Bộ phận tạo yêu cầu", "User ID cần thu hồi", "User ID nhận tiền", "Số tiền thu hồi",
            "Chứng từ đính kèm", "Mô tả chi tiết giao dịch"]
# Chuỗi kỳ vọng phải viết trong code — test LiteralsInTestDesignTest kiểm chúng có trong file.
LITERALS = [SHARED_USER_LABEL, RECEIVER_LABEL, NONRECOVERABLE_TRANS, ISSUE_BY_CS, USER_REQUIRED_MSG,
            TRANS_NOT_INT_MSG, TRANS_NOT_FOUND_MSG, FORM_TITLE, "Chọn nguồn tiền cần thu hồi",
            "Chọn loại yêu cầu", "Nhập bộ phận", "Vui lòng chọn", "Số dư MMF: 0", "Trạng thái MMF: Blocked",
            "EF-TEST-001", "Ghi chú test thu hồi", "Thu hồi từ yêu cầu"] + REQUIRED


async def _open_wallet_internal(ctx):
    await rf.open_create_form(ctx.page)
    await rf.select_text(ctx.page, "source", WALLET)
    await rf.select_text(ctx.page, "type", type_name(INTERNAL))


def _check_no_create_call(ctx, result):
    calls = rf.create_calls(result)
    ctx.check("Không gửi requests:create", "0 lần gọi", f"{len(calls)} lần gọi", ok=not calls)


def _desc_with_trans(code, trans_id):
    """Mô tả mặc định khi có TransID (TC-MR-059): nhóm lỗi và loại 10 → mô tả nhóm lỗi + TransID;
    nhóm chuyển nhầm → mô tả + TransID; tất toán và loại 6 giữ nguyên mô tả không TransID."""
    error_desc, mistransfer_desc = type_desc(1), type_desc(9)
    desc = type_desc(code)
    if code == 10 or desc == error_desc:
        return f"{error_desc} {trans_id}"
    if desc == mistransfer_desc:
        return f"{mistransfer_desc} {trans_id}"
    return desc


def _money(text):
    return ff.money(text)


@handler("TC-MR-002")
async def tc_002(ctx):
    page = ctx.page
    opened = datetime.now()
    await rf.open_create_form(page)
    ctx.check("Tiêu đề", FORM_TITLE, await rf.modal_title(page))
    creator = await rf.value(page, "creator")
    ctx.check("Người tạo yêu cầu", CS_ACCOUNT, creator, ok=CS_ACCOUNT in creator)
    req_date = await rf.value(page, "requestDate")
    try:
        parsed = datetime.strptime(req_date, "%Y-%m-%d %H:%M:%S")
        fresh = abs(parsed - opened) < timedelta(minutes=2)
    except ValueError:
        fresh = False
    ctx.check("Ngày yêu cầu = lúc mở form, dạng yyyy-MM-dd HH:mm:ss", opened.strftime("%Y-%m-%d %H:%M:%S"),
              req_date, ok=fresh)
    for key in ("creator", "requestDate"):
        ctx.check(f"{rf.LABELS[key]} bị khoá", True, await rf.is_locked(page, key))
    ctx.check("Placeholder Nguồn tiền", "Chọn nguồn tiền cần thu hồi", await rf.placeholder(page, "source"))
    ctx.check("Placeholder Loại yêu cầu", "Chọn loại yêu cầu", await rf.placeholder(page, "type"))
    ctx.check("Loại yêu cầu bị khoá", True, await rf.is_locked(page, "type"))
    ctx.check("User ID nhận tiền mặc định", RECEIVER, await rf.value(page, "receiver"))
    ctx.check("User ID nhận tiền bị khoá", True, await rf.is_locked(page, "receiver"))
    lines = await rf.help_lines(page, "receiver")
    ctx.check("Dòng dưới User ID nhận tiền", RECEIVER_LABEL, lines, ok=RECEIVER_LABEL in lines)
    for key in ("amount", "recovered", "remaining"):
        ctx.check(f"Placeholder {rf.LABELS[key]}", "0", await rf.placeholder(page, key))
    for key in ("recovered", "remaining", "reason"):
        ctx.check(f"{rf.LABELS[key]} bị khoá", True, await rf.is_locked(page, key))
    ctx.check("Mô tả chi tiết giao dịch trống", "", await rf.value(page, "reason"))
    required = await rf.required_labels(page)
    ctx.check("Field có dấu bắt buộc", sorted(REQUIRED), sorted(required))
    # NFC: chữ "ỷ" có thể là ký tự dựng sẵn hoặc tổ hợp tuỳ cách FE render.
    buttons = [unicodedata.normalize("NFC", b) for b in await rf.modal_buttons(page)]
    ctx.check("Nút trên form", "Huỷ, Reset, Tạo mới", buttons,
              ok=all(unicodedata.normalize("NFC", want) in buttons for want in ("Huỷ", "Reset", "Tạo mới")))
    await rf.close_form(page)


@handler("TC-MR-003")
async def tc_003(ctx):
    page = ctx.page
    await _open_wallet_internal(ctx)
    info = await rf.fill_user(page, SHARED_USER)
    lines, api = info["lines"], info["api"] or {}
    data = api.get("data", api) if isinstance(api, dict) else {}
    ctx.check("Tên - SĐT", SHARED_USER_LABEL, lines, ok=SHARED_USER_LABEL in lines)
    for label, key in (("Số dư ví", "balance"), ("Số dư bị phong tỏa", "frozen_balance")):
        amount = (data or {}).get(key)
        want = f"{label}: {int(amount):,}" if amount is not None else f"{label}: <users:read.{key}>"
        ctx.check(f"{label} khớp users:read", want, lines, ok=amount is not None and want in lines)
    state = await rf.freeze_toggle_state(page)
    ctx.check(f'Checkbox "{rf.FREEZE_TOGGLE}" có và chưa tick', "có, chưa tick",
              f"{'có' if state['present'] else 'không có'}, {'đã tick' if state['checked'] else 'chưa tick'}",
              ok=state["present"] and not state["checked"])
    await rf.close_form(page)


@handler("TC-MR-015")
async def tc_015(ctx):
    page = ctx.page
    await rf.open_create_form(page)
    opens = await rf.dropdown_opens(page, "type")
    ctx.check("Loại yêu cầu không mở khi chưa chọn Nguồn tiền", "không mở", "mở" if opens else "không mở",
              ok=not opens)
    await rf.select_text(page, "source", WALLET)
    want = [type_name(c) for c in range(1, 11)]
    ctx.check("10 Loại yêu cầu đúng thứ tự (nguồn Ví)", want, await rf.dropdown_options(page, "type"))
    await rf.close_form(page)


@handler("TC-MR-016")
async def tc_016(ctx):
    page = ctx.page
    await rf.open_create_form(page)
    ctx.check("Nguồn tiền", [WALLET, MMF], await rf.dropdown_options(page, "source"))
    ctx.check("Bộ phận tạo yêu cầu", DEPARTMENTS, await rf.dropdown_options(page, "department"))
    ctx.check("Placeholder Bộ phận", "Nhập bộ phận", await rf.placeholder(page, "department"))
    await rf.close_form(page)


@handler("TC-MR-017")
async def tc_017(ctx):
    page = ctx.page
    await rf.open_create_form(page)
    options = await rf.dropdown_options(page, "issueBy")
    junk = [o for o in options if not re.match(r"^[A-Z0-9_]+ - \S", o)]
    ctx.check("Có 23 phòng ban dạng Mã - Tên", 23, len(options) - len(junk))
    ctx.check("Không có option rác (BUG-MR-08 nếu có \"Vui lòng chọn\")", "không có", junk or "không có",
              ok=not junk)
    ctx.check("Option đầu", "BC - …", options[0] if options else "(rỗng)",
              ok=bool(options) and options[0].startswith("BC - "))
    ctx.check("Option cuối", "WALLET - Phòng PT Hạ tầng sản phẩm (WALLET)", options[-1] if options else "(rỗng)")
    await rf.close_form(page)


@handler("TC-MR-019")
async def tc_019(ctx):
    page = ctx.page
    await _open_wallet_internal(ctx)
    await rf.type_into(page, "userFrom", "1")
    await rf.type_into(page, "userFrom", "")
    await rf.blur(page)
    err = await rf.field_error(page, "userFrom")
    ctx.check("Có thông báo bắt buộc dưới User ID cần thu hồi", "có thông báo", err or "(không có)", ok=bool(err))
    ctx.check("Thông báo bằng tiếng Việt như các message khác (BUG-MR-16)", "tiếng Việt, không \"Please enter\"",
              err or "(không có)", ok=bool(err) and not err.startswith("Please enter"))
    await rf.close_form(page)


@handler("TC-MR-026")
async def tc_026(ctx):
    page = ctx.page
    await rf.open_create_form(page)
    seen = await rf.type_into(page, "amount", "abc")
    ctx.check("Ô Số tiền không nhận chữ khi gõ", "không xuất hiện chữ", seen,
              ok=not any(re.search(r"[A-Za-z]", s) for s in seen))
    await rf.blur(page)
    ctx.check("Giá trị sau khi rời ô", "", await rf.value(page, "amount"))
    await rf.close_form(page)


@handler("TC-MR-027")
async def tc_027(ctx):
    page = ctx.page
    await rf.open_create_form(page)
    seen = await rf.type_into(page, "amount", "1000.5")
    ctx.check('Ô không nhận dấu "." khi gõ', 'không có "."', seen, ok=not any("." in s for s in seen))
    await rf.blur(page)
    value = await rf.value(page, "amount")
    ctx.check("Giá trị sau khi rời ô (BUG-MR-01 nếu ra 10,005)", "1,000", value, ok=_money(value) == 1000)
    await rf.close_form(page)


@handler("TC-MR-028")
async def tc_028(ctx):
    page = ctx.page
    await rf.open_create_form(page)
    seen = await rf.type_into(page, "amount", "-1000")
    ctx.check('Ô không nhận dấu "-" khi gõ (BUG-MR-02 nếu nhận rồi tự bỏ)', 'không có "-"', seen,
              ok=not any("-" in s for s in seen))
    await rf.blur(page)
    ctx.note(f"Giá trị sau khi rời ô: {await rf.value(page, 'amount')}")
    await rf.close_form(page)


@handler("TC-MR-032")
async def tc_032(ctx):
    page = ctx.page
    await rf.open_create_form(page)
    for pasted, shown in ((" 500 ", "500"), ("1,000", "1,000")):
        await rf.paste(page, "amount", pasted)
        ctx.check(f'Dán "{pasted}" → ô Số tiền', shown, await rf.value(page, "amount"))
        ctx.check(f'Dán "{pasted}" → Số tiền còn lại', shown, await rf.value(page, "remaining"),
                  ok=_money(await rf.value(page, "remaining")) == _money(shown))
    await rf.close_form(page)


@handler("TC-MR-035")
async def tc_035(ctx):
    page = ctx.page
    await rf.open_create_form(page)
    for amount, shown in ((1000, "1,000"), (0, "0"), (2500, "2,500")):
        await rf.fill(page, "amount", amount)
        remaining = await rf.value(page, "remaining")
        ctx.check(f"Số tiền {amount} → Số tiền còn lại (BUG-MR-07 nếu giữ giá trị cũ)", shown, remaining,
                  ok=_money(remaining) == amount)
    await rf.close_form(page)


@handler("TC-MR-041")
async def tc_041(ctx):
    page = ctx.page
    await _open_wallet_internal(ctx)
    before = await rf.value(page, "reason")
    ctx.check("Mô tả chi tiết giao dịch", type_desc(INTERNAL), before)
    ctx.check("Mô tả chi tiết giao dịch bị khoá", True, await rf.is_locked(page, "reason"))
    try:
        await rf.control(page, "reason").click(timeout=2000)
        await page.keyboard.type("x")
    except Exception:
        pass
    ctx.check("Gõ vào ô không đổi nội dung", before, await rf.value(page, "reason"))
    await rf.close_form(page)


@handler("TC-MR-042")
async def tc_042(ctx):
    page = ctx.page
    await _open_wallet_internal(ctx)
    first_date = await rf.value(page, "requestDate")
    await rf.fill_user(page, SHARED_USER)
    await rf.fill(page, "amount", 5000)
    await rf.fill(page, "note", "ghi chu")
    posts = []

    def on_response(resp):
        if rf.CREATE_MARK in resp.url:
            posts.append(resp.url)
    page.on("response", on_response)
    try:
        await rf.cancel(page)
    finally:
        page.remove_listener("response", on_response)
    ctx.check("Modal đóng sau Huỷ", "đóng", "vẫn mở" if await rf.modal_open(page) else "đóng")
    ctx.check("Huỷ không gửi request tạo", 0, len(posts))
    await page.wait_for_timeout(1100)
    await rf.open_create_form(page)
    for key in ("source", "type", "userFrom", "amount", "note"):
        ctx.check(f"Mở lại: {rf.LABELS[key]} trống (BUG-MR-07 nếu Số tiền còn giữ 5,000)", "",
                  await rf.value(page, key))
    ctx.check("Mở lại: Ngày yêu cầu cập nhật giờ mới", f"khác {first_date}", await rf.value(page, "requestDate"),
              ok=await rf.value(page, "requestDate") != first_date)
    await rf.close_form(page)


@handler("TC-MR-043")
async def tc_043(ctx):
    page = ctx.page
    await _open_wallet_internal(ctx)
    creator, req_date, receiver = (await rf.value(page, k) for k in ("creator", "requestDate", "receiver"))
    await rf.fill_user(page, SHARED_USER)
    await rf.fill(page, "amount", 1000)
    await rf.fill_trans_id(page, NONRECOVERABLE_TRANS)
    await rf.fill(page, "eform", "EF123")
    await rf.fill(page, "note", "ghi chu test")
    await rf.reset(page)
    for key in ("source", "type", "department", "userFrom", "amount", "transId", "eform", "note"):
        ctx.check(f"Sau Reset: {rf.LABELS[key]} trống", "", await rf.value(page, key))
    ctx.check("Sau Reset: Loại yêu cầu khoá lại", True, await rf.is_locked(page, "type"))
    ctx.check("Sau Reset: Người tạo giữ nguyên", creator, await rf.value(page, "creator"))
    ctx.check("Sau Reset: Ngày yêu cầu giữ nguyên", req_date, await rf.value(page, "requestDate"))
    ctx.check("Sau Reset: User ID nhận tiền giữ nguyên", RECEIVER, await rf.value(page, "receiver"),
              ok=await rf.value(page, "receiver") == receiver == RECEIVER)
    for key in ("recovered", "remaining"):
        v = await rf.value(page, key)
        ctx.check(f"Sau Reset: {rf.LABELS[key]} về 0 (BUG-MR-07)", "0", v or "(trống)", ok=_money(v) in (0, None))
    await rf.close_form(page)


@handler("TC-MR-047")
async def tc_047(ctx):
    page = ctx.page
    await rf.open_create_form(page)
    await rf.select_text(page, "source", MMF)
    ctx.check("Loại yêu cầu nguồn MMF", [type_name(11)], await rf.dropdown_options(page, "type"))
    await rf.select_text(page, "type", type_name(11))
    ctx.check("Mô tả chi tiết", type_desc(11), await rf.value(page, "reason"))
    lines = (await rf.fill_user(page, SHARED_USER))["lines"]
    for want in (SHARED_USER_LABEL, "Số dư MMF: 0", "Trạng thái MMF: Blocked"):
        ctx.check(f'Dòng "{want}" dưới User ID', want, lines, ok=want in lines)
    state = await rf.freeze_toggle_state(page)
    ctx.check(f'Không có checkbox "{rf.FREEZE_TOGGLE}"', "không có", "có" if state["present"] else "không có")
    await rf.close_form(page)


@handler("TC-MR-050")
async def tc_050(ctx):
    page = ctx.page
    await _open_wallet_internal(ctx)
    await rf.fill_user(page, SHARED_USER)
    wallet_types = [type_name(c) for c in range(1, 11)]
    for source, types, needle in ((MMF, [type_name(11)], "Số dư MMF"), (WALLET, wallet_types, "Số dư ví")):
        await rf.select_text(page, "source", source)
        await page.wait_for_timeout(800)
        ctx.check(f"Đổi sang {source}: Loại yêu cầu về placeholder", "", await rf.value(page, "type"))
        ctx.check(f"Đổi sang {source}: Mô tả chi tiết xoá trống", "", await rf.value(page, "reason"))
        ctx.check(f"Đổi sang {source}: danh sách loại", types, await rf.dropdown_options(page, "type"))
        lines = await rf.help_lines(page, "userFrom")
        ctx.check(f"Đổi sang {source}: thông tin dưới User ID có \"{needle}\"", needle, lines,
                  ok=any(ln.startswith(needle) for ln in lines))
    await rf.close_form(page)


@handler("TC-MR-052")
async def tc_052(ctx):
    page = ctx.page
    await _open_wallet_internal(ctx)
    r = await rf.fill_trans_id(page, NONRECOVERABLE_TRANS)
    want = f"Xem chi tiết giao dịch với transID {NONRECOVERABLE_TRANS}"
    ctx.check("Link xem chi tiết giao dịch", want, r["link"])
    if r["link"]:
        link = rf.modal(page).get_by_text(want).first
        async with page.context.expect_page(timeout=15000) as info:
            await link.click()
        tpe = await info.value
        await tpe.wait_for_load_state("domcontentloaded")
        await tpe.wait_for_timeout(3000)
        body = await tpe.locator("body").inner_text()
        ctx.check("Tab mới mở màn TPE - Lịch sử giao dịch đúng TransID", NONRECOVERABLE_TRANS,
                  tpe.url, ok=NONRECOVERABLE_TRANS in body or NONRECOVERABLE_TRANS in tpe.url)
        await tpe.close()
    ctx.check("Form không mất dữ liệu: Nguồn tiền", WALLET, await rf.value(page, "source"))
    ctx.check("Form không mất dữ liệu: TransID", NONRECOVERABLE_TRANS, await rf.value(page, "transId"))
    await rf.close_form(page)


@handler("TC-MR-054")
async def tc_054(ctx):
    page = ctx.page
    await _open_wallet_internal(ctx)
    r = await rf.fill_trans_id(page, "123456789")
    ctx.check("Thông báo dưới TransID", TRANS_NOT_FOUND_MSG, r["error"])
    _check_no_create_call(ctx, await rf.submit(page))
    await rf.close_form(page)


@handler("TC-MR-055")
async def tc_055(ctx):
    page = ctx.page
    await _open_wallet_internal(ctx)
    r = await rf.fill_trans_id(page, "abc")
    ctx.check("Thông báo dưới TransID", TRANS_NOT_INT_MSG, r["error"])
    ctx.check("Không gọi trans-info:read", 0, r["lookups"])
    await rf.close_form(page)


@handler("TC-MR-058")
async def tc_058(ctx):
    page = ctx.page
    await rf.open_create_form(page)
    await rf.select_text(page, "source", WALLET)
    for code in range(1, 11):
        await rf.select_text(page, "type", type_name(code))
        ctx.check(f"Loại {code}: Mô tả chi tiết mặc định", type_desc(code), await rf.value(page, "reason"))
        ctx.check(f"Loại {code}: ô bị khoá", True, await rf.is_locked(page, "reason"))
    await rf.close_form(page)


@handler("TC-MR-059")
async def tc_059(ctx):
    page = ctx.page
    await rf.open_create_form(page)
    await rf.select_text(page, "source", WALLET)
    for code in range(1, 11):
        await rf.select_text(page, "type", type_name(code))
        await rf.fill_trans_id(page, NONRECOVERABLE_TRANS)
        ctx.check(f"Loại {code} có TransID: Mô tả chi tiết", _desc_with_trans(code, NONRECOVERABLE_TRANS),
                  await rf.value(page, "reason"))
    await rf.close_form(page)


@handler("TC-MR-061")
async def tc_061(ctx):
    page = ctx.page
    await _open_wallet_internal(ctx)
    await rf.fill_trans_id(page, NONRECOVERABLE_TRANS)
    await rf.fill_trans_id(page, "")
    ctx.check("Mô tả chi tiết trả về mặc định", type_desc(INTERNAL), await rf.value(page, "reason"))
    ctx.check("Ngày giao dịch trống (BUG-MR-06)", "", await rf.value(page, "transDate"))
    ctx.check("Ngày giao dịch nhập lại được (BUG-MR-06)", False, await rf.is_locked(page, "transDate"))
    ctx.check("User ID nhận tiền về mặc định (BUG-MR-06)", RECEIVER, await rf.value(page, "receiver"))
    for key in ("recovered", "remaining"):
        v = await rf.value(page, key)
        ctx.check(f"{rf.LABELS[key]} về 0 (BUG-MR-06)", "0", v or "(trống)", ok=_money(v) in (0, None))
    await rf.close_form(page)


@handler("TC-MR-062")
async def tc_062(ctx):
    page = ctx.page
    await _open_wallet_internal(ctx)
    await rf.fill_trans_id(page, NONRECOVERABLE_TRANS)
    await rf.select_text(page, "type", type_name(9))
    ctx.check("Mô tả cập nhật theo loại mới, giữ TransID", _desc_with_trans(9, NONRECOVERABLE_TRANS),
              await rf.value(page, "reason"))
    await rf.close_form(page)
```

- [ ] **Step 4: Run tests**

Run: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
Expected: PASS.

- [ ] **Step 5: Chạy sống trên QC** — uvicorn 8801, POST `/features/money-recovery/regression/{tc}/run` cho 23 case. Mỗi FAIL phân loại: lệch sản phẩm so với test design (ghi mã BUG-MR nếu có) / lỗi automation (phải sửa helper/handler, KHÔNG nới kiểm tra) / lỗi môi trường. Ghi bảng kết quả vào report.

- [ ] **Step 6: Commit** (chỉ khi người dùng đồng ý commit)

```bash
git add apps/ce_workflow_agent/regression_recovery.py apps/ce_workflow_agent/test_recovery_regression.py
git commit -m "feat: automate money recovery read-only form cases"
```

---

### Task 5: Handler bị chặn khi bấm Tạo mới (9 case)

Case: TC-MR-020, 021, 022, 023, 024, 025, 029, 033, 053.

**Files:**
- Modify: `apps/ce_workflow_agent/regression_recovery.py`
- Test: `apps/ce_workflow_agent/test_recovery_regression.py`

**Interfaces:**
- Consumes: Task 4 (`_open_wallet_internal`, `_check_no_create_call`, hằng), `test_fixture.jpeg_attachment()`, `test_fixture.trans_id_of()`, `ctx.fixture.cash_responses`.
- Produces: `async _expect_blocked(ctx, user_id, result, key, before=None)`, `async _attachment()`.

- [ ] **Step 1: Write the failing tests**

```python
BLOCKED = [f"TC-MR-{n:03d}" for n in (20, 21, 22, 23, 24, 25, 29, 33, 53)]


class BlockedHandlersTest(unittest.IsolatedAsyncioTestCase):
    def test_registered(self):
        for tc_id in BLOCKED:
            self.assertIn(tc_id, rr.HANDLERS)

    async def test_expect_blocked_counts_new_tickets(self):
        ctx = rr.Ctx(MagicMock(), MagicMock(), "TC-MR-029")
        with patch.object(rr.rf, "field_error", AsyncMock(return_value="")), \
             patch.object(rr.rf, "close_form", AsyncMock()), \
             patch.object(rr.rf, "ticket_count", AsyncMock(return_value=1)):
            await rr._expect_blocked(ctx, "U1", {"posts": []}, "amount", before=0)
        self.assertFalse(ctx.checks[0]["ok"])  # 1 ticket mới dù response không có id
        self.assertFalse(ctx.checks[1]["ok"])  # không có lỗi dưới Số tiền
        ctx.fixture.mark_dirty.assert_called_once_with("U1")

    async def test_053_without_cash_trans_id_is_prep_failure(self):
        fixture = MagicMock()
        fixture.fresh_user.return_value = "U53"
        fixture.cash_responses = {"U53": {"returncode": 1}}
        ctx = rr.Ctx(MagicMock(), fixture, "TC-MR-053")
        with self.assertRaises(rr.tfix.FixtureError):
            await rr.HANDLERS["TC-MR-053"](ctx)
```

- [ ] **Step 2: Run to verify they fail**

Run: `.venv/bin/python -m unittest apps/ce_workflow_agent/test_recovery_regression.py -v`
Expected: FAIL/ERROR.

- [ ] **Step 3: Viết helper và 9 handler**

```python
async def _attachment():
    return await asyncio.to_thread(tfix.jpeg_attachment)


async def _expect_blocked(ctx, user_id, result, key, before=None):
    """Form phải chặn: không có ticket mới (response không có id VÀ danh sách của user không tăng —
    bài học Phong toả: backend có thể lưu ticket hỏng dù response lỗi) và có lỗi dưới field `key`."""
    err = await rf.field_error(ctx.page, key)
    await rf.close_form(ctx.page)
    ids = [i for i in (rf.created_id(p) for p in rf.create_calls(result)) if i]
    new = 0
    if user_id and before is not None:
        new = max(0, await rf.ticket_count(ctx.page, user_id) - before)
    created = bool(ids) or new > 0
    if created and user_id:
        ctx.fixture.mark_dirty(user_id)
    actual = (f"{max(new, len(ids))} ticket mới (ID: {', '.join(ids) or 'không có trong response'})"
              if created else "không tạo")
    ctx.check("Không tạo ticket", "không có ticket mới", actual, ok=not created)
    ctx.check(f"Có lỗi dưới {rf.LABELS[key]}", "có thông báo lỗi", err or "(không có lỗi)", ok=bool(err))


@handler("TC-MR-020")
async def tc_020(ctx):
    page = ctx.page
    await rf.open_create_form(page)
    result = await rf.submit(page)
    _check_no_create_call(ctx, result)
    for key in ("source", "type", "department", "userFrom", "amount", "attachment"):
        err = await rf.field_error(page, key)
        ctx.check(f"Lỗi bắt buộc dưới {rf.LABELS[key]}", "có thông báo lỗi", err or "(không có)", ok=bool(err))
    ctx.check("Modal vẫn mở", "mở", "mở" if result["modal_open"] else "đóng")
    await rf.close_form(page)


async def _blocked_standard(ctx, key, *, amount=1000, department="CS", attachment=True, type_code=INTERNAL):
    page = ctx.page
    user_id = await ctx.fresh_user(100_000)
    before = await rf.ticket_count(page, user_id)
    await rf.open_create_form(page)
    await rf.fill_standard(page, user_id, type_=type_name(type_code), department=department,
                           amount=amount, attachment=await _attachment() if attachment else None)
    await _expect_blocked(ctx, user_id, await rf.submit(page), key, before=before)


@handler("TC-MR-021")
async def tc_021(ctx):
    await _blocked_standard(ctx, "department", department=None)


@handler("TC-MR-022")
async def tc_022(ctx):
    await _blocked_standard(ctx, "attachment", attachment=False)


@handler("TC-MR-023")
async def tc_023(ctx):
    await _blocked_standard(ctx, "issueBy", type_code=6)


@handler("TC-MR-029")
async def tc_029(ctx):
    await _blocked_standard(ctx, "amount", amount=0)


@handler("TC-MR-033")
async def tc_033(ctx):
    await _blocked_standard(ctx, "amount", amount=None)


@handler("TC-MR-024")
async def tc_024(ctx):
    page = ctx.page
    before = await rf.ticket_count(page, UNKNOWN_USER)
    await _open_wallet_internal(ctx)
    await rf.fill_user(page, SHARED_USER)
    info = await rf.fill_user(page, UNKNOWN_USER)
    ctx.check("Xoá thông tin user trước (BUG-MR-04)", f"không còn {SHARED_USER_LABEL}", info["lines"],
              ok=SHARED_USER_LABEL not in info["lines"])
    err = await rf.field_error(page, "userFrom")
    ctx.check("Báo user không tồn tại dưới ô (BUG-MR-04)", "có thông báo", err or "(không có)", ok=bool(err))
    await rf.select_text(page, "department", "CS")
    await rf.fill(page, "amount", 1000)
    await rf.upload_attachment(page, await _attachment())
    result = await rf.submit(page)
    ids = [i for i in (rf.created_id(p) for p in rf.create_calls(result)) if i]
    await rf.close_form(page)
    new = max(0, await rf.ticket_count(page, UNKNOWN_USER) - before)
    ctx.check("Không tạo ticket cho UserID không tồn tại", "không tạo",
              f"{max(new, len(ids))} ticket mới" if (ids or new) else "không tạo", ok=not ids and not new)


@handler("TC-MR-025")
async def tc_025(ctx):
    page = ctx.page
    await _open_wallet_internal(ctx)
    await rf.fill(page, "userFrom", "abc")
    err = await rf.field_error(page, "userFrom")
    ctx.check("Báo UserID sai định dạng khi rời ô (BUG-MR-16)", "có thông báo", err or "(không có)", ok=bool(err))
    _check_no_create_call(ctx, await rf.submit(page))
    await rf.close_form(page)


@handler("TC-MR-053")
async def tc_053(ctx):
    page = ctx.page
    user_id = await ctx.fresh_user(100_000)
    trans_id = tfix.trans_id_of(ctx.fixture.cash_responses.get(user_id))
    if not trans_id:
        raise tfix.FixtureError(
            "Chuẩn bị dữ liệu thất bại: không có TransID thu hồi được của user test (response nạp "
            "tiền không có TransID) — cần TransID thật chưa thu hồi theo câu hỏi Q8 của test design")
    before = await rf.ticket_count(page, user_id)
    await _open_wallet_internal(ctx)
    await rf.fill_trans_id(page, trans_id)
    await rf.select_text(page, "department", "CS")
    await rf.fill_user(page, user_id)  # tra TransID thật có thể xoá User ID cần thu hồi (browser_recovery)
    await rf.fill(page, "amount", 11000)
    await rf.upload_attachment(page, await _attachment())
    result = await rf.submit(page)
    shown = " | ".join(result["notices"] + [rf.error_of(p) for p in rf.create_calls(result) if rf.error_of(p)])
    ctx.check("Có thông báo số tiền khác số tiền giao dịch", "có thông báo rõ ràng", shown or "(không có)",
              ok=bool(shown))
    await _expect_blocked(ctx, user_id, result, "amount", before=before)
```

Lưu ý: ở TC-MR-053 kiểm tra cuối `_expect_blocked(..., "amount")` đòi có lỗi dưới ô Số tiền; nếu dò sống cho thấy CS Tool báo lỗi dạng popup/thông báo chung (không dưới ô), đổi `key` sang field hiển thị lỗi thật nhưng GIỮ yêu cầu "có thông báo rõ ràng" và "không tạo ticket"; ghi lý do vào report.

- [ ] **Step 4: Run tests** — `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'` → PASS.

- [ ] **Step 5: Chạy sống 9 case trên QC** (uvicorn 8801), phân loại FAIL như Task 4. Ghi UserID / ticket ID nếu có ticket bị tạo ngoài ý muốn.

- [ ] **Step 6: Commit** (chỉ khi người dùng đồng ý commit)

```bash
git add apps/ce_workflow_agent/regression_recovery.py apps/ce_workflow_agent/test_recovery_regression.py
git commit -m "feat: automate money recovery blocked-submit cases"
```

---

### Task 6: Handler tạo yêu cầu thành công (15 case)

Case: TC-MR-001, 005, 007, 008, 009, 010, 011, 012, 013, 014, 030, 039, 044, 060, 063.

**Files:**
- Modify: `apps/ce_workflow_agent/regression_recovery.py`
- Test: `apps/ce_workflow_agent/test_recovery_regression.py`

**Interfaces:**
- Consumes: Task 3–5.
- Produces: `COL = {"id","content","source","created","status","creator","approver"}`, `DETAIL = {"reason","issueBy","eform","note","transDate","remaining"}`, `_expect_created(ctx, user_id, result) -> ticket_id`, `async _create_type(ctx, code, *, amount=1000, issue_by=None, before_submit=None) -> (ticket_id, user_id, result)`, `async _detail(ctx, ticket_id, user_id) -> dict`.

- [ ] **Step 1: Write the failing tests**

```python
CREATED = [f"TC-MR-{n:03d}" for n in (1, 5, 7, 8, 9, 10, 11, 12, 13, 14, 30, 39, 44, 60, 63)]


class CreatedHandlersTest(unittest.IsolatedAsyncioTestCase):
    def test_registered(self):
        for tc_id in CREATED:
            self.assertIn(tc_id, rr.HANDLERS)

    def test_expect_created_aborts_without_id(self):
        ctx = rr.Ctx(MagicMock(), MagicMock(), "TC-MR-001")
        bad = {"posts": [{"url": "x/requests:create", "status": 200, "body": {"error": {"error_message": "sai"}}}]}
        with self.assertRaises(rr.CaseAbort):
            rr._expect_created(ctx, "U1", bad)
        self.assertFalse(ctx.checks[0]["ok"])

    def test_expect_created_marks_dirty(self):
        ctx = rr.Ctx(MagicMock(), MagicMock(), "TC-MR-001")
        ok = {"posts": [{"url": "x/requests:create", "status": 200, "body": {"data": {"id": 10200}}}]}
        self.assertEqual(rr._expect_created(ctx, "U1", ok), "10200")
        ctx.fixture.mark_dirty.assert_called_once_with("U1")

    def test_content_pattern(self):
        today = datetime.now().strftime("%y%m%d")
        self.assertTrue(rr._content_ok(f"TH-{today}10200 Thu hồi 1000 từ U1 qua {rr.RECEIVER}", "10200", "U1", 1000))
        self.assertFalse(rr._content_ok(f"TH-{today}10200 Thu hồi 1000 từ U2 qua {rr.RECEIVER}", "10200", "U1", 1000))
```

- [ ] **Step 2: Run to verify they fail** — Expected: FAIL/ERROR.

- [ ] **Step 3: Viết helper và 15 handler**

```python
# Tên cột danh sách / nhãn trang chi tiết — đối chiếu với kết quả dò DOM ở Task 3.
COL = {"id": "ID", "content": "Nội dung yêu cầu", "source": "Nguồn tiền", "created": "Ngày tạo yêu cầu",
       "status": "Trạng thái", "creator": "Người tạo", "approver": "Người phê duyệt"}
DETAIL = {"reason": "Mô tả chi tiết giao dịch", "issueBy": "Phòng ban / Merchant / Bank gây lỗi",
          "eform": "Số eform", "note": "Mô tả", "transDate": "Ngày giao dịch", "remaining": "Số tiền còn lại"}


def _expect_created(ctx, user_id, result):
    calls = rf.create_calls(result)
    tid = rf.created_id(calls[0]) if calls else None
    err = rf.error_of(calls[0]) if calls else "không gọi requests:create"
    if tid:
        ctx.fixture.mark_dirty(user_id)
    ctx.check("Tạo yêu cầu thành công", "có ID ticket, không lỗi", f"ID {tid}, lỗi: {err or 'không'}",
              ok=bool(tid) and not err)
    if not tid:
        raise CaseAbort("Không tạo được ticket nên không kiểm tra tiếp")
    ctx.note(f"UserID {user_id} — Ticket ID {tid}")
    return tid


def _content_ok(content, ticket_id, user_id, amount):
    m = re.fullmatch(rf"TH-(\d{{6}}){re.escape(str(ticket_id))} Thu hồi {amount} từ {re.escape(str(user_id))} "
                     rf"qua {RECEIVER}", (content or "").strip())
    return bool(m) and m.group(1) == datetime.now().strftime("%y%m%d")


async def _detail(ctx, ticket_id, user_id):
    detail_page, fields = await rf.open_detail(ctx.page, ticket_id, user_id)
    try:
        return fields
    finally:
        await detail_page.close()


async def _create_type(ctx, code, *, amount=1000, issue_by=None, before_submit=None):
    """Tạo 1 yêu cầu luồng chuẩn (Ví, Bộ phận CS, user test mới 100.000đ, chứng từ < 1MB) với Loại
    `code`; kiểm Mô tả mặc định hiện đúng và bị khoá trước khi bấm; `before_submit(page)` cho case
    cần điền thêm field."""
    page = ctx.page
    user_id = await ctx.fresh_user(100_000)
    await rf.open_create_form(page)
    await rf.fill_standard(page, user_id, type_=type_name(code), issue_by=issue_by, amount=amount,
                           attachment=await _attachment())
    ctx.check(f"Mô tả chi tiết mặc định loại {code}", type_desc(code), await rf.value(page, "reason"))
    ctx.check("Mô tả chi tiết bị khoá", True, await rf.is_locked(page, "reason"))
    if before_submit:
        await before_submit(page)
    result = await rf.submit(page)
    tid = _expect_created(ctx, user_id, result)
    data = rf.created_data(rf.create_calls(result)[0])
    ctx.check("response request_type", code, data.get("request_type"),
              ok=str(data.get("request_type")) == str(code))
    return tid, user_id, result


@handler("TC-MR-001")
async def tc_001(ctx):
    page = ctx.page
    tid, user_id, result = await _create_type(ctx, INTERNAL)
    ctx.check("Modal đóng sau khi tạo", "đóng", "vẫn mở" if result["modal_open"] else "đóng")
    row = await rf.find_row(page, tid, user_id)
    ctx.check("Dòng mới có ID = id trả về", tid, row.get(COL["id"]))
    want = f"TH-{{yyMMdd}}{tid} Thu hồi 1000 từ {user_id} qua {RECEIVER}"
    ctx.check("Nội dung yêu cầu", want, row.get(COL["content"]), ok=_content_ok(row.get(COL["content"]), tid, user_id, 1000))
    ctx.check("Nguồn tiền", WALLET, row.get(COL["source"]))
    ctx.check("Người tạo", CS_ACCOUNT, row.get(COL["creator"]), ok=CS_ACCOUNT in (row.get(COL["creator"]) or ""))
    status = row.get(COL["status"]) or ""
    ctx.check("Trạng thái là bước chờ phê duyệt đầu tiên (không còn Khởi tạo)", "bước chờ phê duyệt đầu tiên",
              status, ok=bool(status) and "Khởi tạo" not in status and "INIT" not in status.upper())
    fields = await _detail(ctx, tid, user_id)
    ctx.check("Mô tả chi tiết giao dịch đã lưu", type_desc(INTERNAL), fields.get(DETAIL["reason"]))


def _type_handler(tc_id, code, issue_by=None, extra=None):
    @handler(tc_id)
    async def run(ctx):
        tid, user_id, _ = await _create_type(ctx, code, issue_by=issue_by)
        if extra:
            await extra(ctx, tid, user_id)
    run.__name__ = f"tc_{tc_id[-3:]}"
    return run


async def _receiver_default(ctx, tid, user_id):
    fields = await _detail(ctx, tid, user_id)
    ctx.check("User ID nhận tiền = mặc định", RECEIVER, fields.get(rf.LABELS["receiver"]))


async def _type6_extra(ctx, tid, user_id):
    fields = await _detail(ctx, tid, user_id)
    ctx.check("Chi tiết lưu Phòng ban gây lỗi CS", "CS…", fields.get(DETAIL["issueBy"]),
              ok=(fields.get(DETAIL["issueBy"]) or "").startswith("CS"))
    ctx.check("Mô tả chi tiết lưu id thật", f"Thu hồi từ yêu cầu {tid}", fields.get(DETAIL["reason"]))


_type_handler("TC-MR-005", 1)
_type_handler("TC-MR-007", 3, extra=_receiver_default)
_type_handler("TC-MR-008", 4)
_type_handler("TC-MR-009", 5)
_type_handler("TC-MR-011", 7)
_type_handler("TC-MR-012", 8, extra=_receiver_default)
_type_handler("TC-MR-013", 9)
_type_handler("TC-MR-014", 10)


@handler("TC-MR-010")
async def tc_010(ctx):
    async def required_mark(p):
        labels = await rf.required_labels(p)
        ctx.check("Phòng ban gây lỗi có dấu bắt buộc khi chọn loại 6", rf.LABELS["issueBy"], labels,
                  ok=rf.LABELS["issueBy"] in labels)
    tid, user_id, _ = await _create_type(ctx, 6, issue_by=ISSUE_BY_CS, before_submit=required_mark)
    await _type6_extra(ctx, tid, user_id)


@handler("TC-MR-030")
async def tc_030(ctx):
    page = ctx.page
    tid, user_id, _ = await _create_type(ctx, INTERNAL, amount=1)
    row = await rf.find_row(page, tid, user_id)
    ctx.check("Nội dung yêu cầu", f"... Thu hồi 1 từ {user_id} qua {RECEIVER}", row.get(COL["content"]),
              ok=_content_ok(row.get(COL["content"]), tid, user_id, 1))
    fields = await _detail(ctx, tid, user_id)
    ctx.check("Số tiền còn lại ở chi tiết", 1, fields.get(DETAIL["remaining"]),
              ok=_money(fields.get(DETAIL["remaining"])) == 1)


@handler("TC-MR-039")
async def tc_039(ctx):
    async def fill_extra(page):
        await rf.fill(page, "eform", "EF-TEST-001")
        await rf.fill(page, "note", "Ghi chú test thu hồi")
    tid, user_id, _ = await _create_type(ctx, INTERNAL, before_submit=fill_extra)
    fields = await _detail(ctx, tid, user_id)
    ctx.check("Chi tiết hiện Số eform", "EF-TEST-001", fields.get(DETAIL["eform"]))
    note = fields.get(DETAIL["note"]) or fields.get("Ghi chú")
    ctx.check("Chi tiết hiện Ghi chú", "Ghi chú test thu hồi", note)


@handler("TC-MR-044")
async def tc_044(ctx):
    page = ctx.page
    user_id = await ctx.fresh_user(100_000)
    await rf.open_create_form(page)
    await rf.fill_standard(page, user_id, type_=type_name(INTERNAL), attachment=await _attachment())
    result = await rf.submit(page, clicks=3)
    ids = [i for i in (rf.created_id(p) for p in rf.create_calls(result)) if i]
    if ids:
        ctx.fixture.mark_dirty(user_id)
        ctx.note(f"UserID {user_id} — Ticket ID {', '.join(ids)}")
    await rf.close_form(page)
    rows = await rf.ticket_count(page, user_id)
    ctx.check("Chỉ 1 ticket được tạo", "1 dòng trên danh sách",
              f"{rows} dòng; {len(ids)} ID trong response; {result['clicked']}/3 lần bấm", ok=rows == 1 and len(ids) <= 1)
    ctx.check("Nút khoá hoặc loading khi đang chờ", True, result["button_busy"])


@handler("TC-MR-060")
async def tc_060(ctx):
    for code, issue_by in ((6, ISSUE_BY_CS), (10, None)):
        tid, user_id, _ = await _create_type(ctx, code, issue_by=issue_by)
        fields = await _detail(ctx, tid, user_id)
        ctx.check(f"Loại {code}: Mô tả chi tiết lưu id thật", f"Thu hồi từ yêu cầu {tid}", fields.get(DETAIL["reason"]))
    ctx.note("Phần \"giao dịch thu hồi trên Trans History dùng đúng mô tả\" chỉ kiểm được sau khi thu hồi "
             "được thực thi (Đợt 4).")


@handler("TC-MR-063")
async def tc_063(ctx):
    page = ctx.page
    await _open_wallet_internal(ctx)
    await rf.fill(page, "transDate", "abc")
    err = await rf.field_error(page, "transDate")
    ctx.check("Ngày giao dịch sai định dạng bị báo lỗi", "có thông báo lỗi", err or "(không có)", ok=bool(err))
    await rf.close_form(page)

    async def trans_date(p):
        await rf.fill(p, "transDate", "2026-09-01")
    tid, user_id, _ = await _create_type(ctx, INTERNAL, before_submit=trans_date)
    fields = await _detail(ctx, tid, user_id)
    shown = fields.get(DETAIL["transDate"]) or ""
    ctx.check("Ngày giao dịch lưu và hiển thị đúng", "01/09/2026", shown,
              ok="01/09/2026" in shown or "2026-09-01" in shown)
```

TC-MR-014 chỉ cần kiểm mô tả mặc định và request_type (đã nằm trong `_create_type`).

- [ ] **Step 4: Run tests** → PASS.

- [ ] **Step 5: Chạy sống 15 case trên QC** (uvicorn 8801). Ghi mọi UserID và Ticket ID đã tạo. Phân loại FAIL như Task 4.

- [ ] **Step 6: Commit** (chỉ khi người dùng đồng ý commit)

```bash
git add apps/ce_workflow_agent/regression_recovery.py apps/ce_workflow_agent/test_recovery_regression.py
git commit -m "feat: automate money recovery create cases"
```

---

### Task 7: Mở phong toả khi thu hồi (2 case) + fixture User F

Case: TC-MR-064, 068.

**Files:**
- Modify: `apps/ce_workflow_agent/regression_recovery.py`
- Test: `apps/ce_workflow_agent/test_recovery_regression.py`

**Interfaces:**
- Consumes: `browser_freeze._session`, `freeze_form` (`open_create_form`, `fill_user`, `set_amount`, `select_category`, `DEFAULT_CATEGORY`, `set_description`, `submit`, `create_calls`, `request_id_of`, `error_dto_of`, `close_form`).
- Produces: `async _user_with_freezes(ctx, amounts) -> (user_id, [request_id, ...])`.

- [ ] **Step 1: Write the failing tests**

```python
class FreezeLinkHandlersTest(unittest.IsolatedAsyncioTestCase):
    def test_registered(self):
        for tc_id in ("TC-MR-064", "TC-MR-068"):
            self.assertIn(tc_id, rr.HANDLERS)

    async def test_user_with_freezes_fails_prep_when_freeze_not_created(self):
        fixture = MagicMock()
        fixture.fresh_user.return_value = "UF"
        ctx = rr.Ctx(MagicMock(), fixture, "TC-MR-064")
        session = MagicMock()
        session.ensure_ready = AsyncMock()
        session.page = MagicMock()
        with patch.object(rr.bfsvc, "_session", session), \
             patch.object(rr.ff, "open_create_form", AsyncMock()), \
             patch.object(rr.ff, "fill_user", AsyncMock(return_value={"balance": "100,000", "zas_id": "Z"})), \
             patch.object(rr.ff, "set_amount", AsyncMock()), \
             patch.object(rr.ff, "select_category", AsyncMock()), \
             patch.object(rr.ff, "set_description", AsyncMock()), \
             patch.object(rr.ff, "close_form", AsyncMock()), \
             patch.object(rr.ff, "submit", AsyncMock(return_value={"posts": [], "notices": []})):
            with self.assertRaises(rr.tfix.FixtureError):
                await rr._user_with_freezes(ctx, [10_000, 20_000])
```

- [ ] **Step 2: Run to verify they fail** — Expected: FAIL/ERROR.

- [ ] **Step 3: Viết fixture và 2 handler** (thêm `import browser_freeze as bfsvc` vào khối import đầu file)

```python
async def _user_with_freezes(ctx, amounts):
    """User F: user test mới 100.000đ + các ticket phong toả dương `amounts` tạo bằng form Đóng băng
    số dư (tab "freeze" của browser dùng chung, cùng helper đã verify của regression Phong toả).
    Ticket không tạo được → lỗi chuẩn bị dữ liệu (không chạy tiếp trên dữ liệu thiếu)."""
    user_id = await ctx.fresh_user(100_000)
    await bfsvc._session.ensure_ready()
    fpage = bfsvc._session.page
    request_ids = []
    for amount in amounts:
        await ff.open_create_form(fpage)
        await ff.fill_user(fpage, user_id)
        await ff.set_amount(fpage, amount)
        await ff.select_category(fpage, *ff.DEFAULT_CATEGORY)
        await ff.set_description(fpage, f"Chuẩn bị dữ liệu {ctx.tc_id}")
        result = await ff.submit(fpage)
        calls = ff.create_calls(result)
        rid = ff.request_id_of(calls[0]) if calls else None
        if not rid:
            await ff.close_form(fpage)
            err = ff.error_dto_of(calls[0]) if calls else "không gọi API tạo"
            raise tfix.FixtureError(
                f"Chuẩn bị dữ liệu thất bại ở bước tạo phong toả {amount}đ cho {user_id}: {err}")
        request_ids.append(str(rid))
    ctx.note(f"User F {user_id} — phong toả {', '.join(request_ids)}")
    return user_id, request_ids


@handler("TC-MR-064")
async def tc_064(ctx):
    amounts = [10_000, 20_000]
    user_id, rids = await _user_with_freezes(ctx, amounts)
    page = ctx.page
    await _open_wallet_internal(ctx)
    lines = (await rf.fill_user(page, user_id))["lines"]
    for want in ("Số dư ví: 100,000", "Số dư bị phong tỏa: 30,000"):
        ctx.check(f'Dòng "{want}"', want, lines, ok=want in lines)
    await rf.set_freeze_toggle(page, True)
    options = await rf.freeze_ticket_options(page)
    want = sorted(f"{rid} - {amt:,}" for rid, amt in zip(rids, amounts))
    ctx.check("Danh sách ticket phong toả", want, sorted(o["text"] for o in options))
    ctx.check("Các ticket phong toả chưa tick", "chưa tick", [o["text"] for o in options if o["checked"]] or "chưa tick",
              ok=not any(o["checked"] for o in options))
    await rf.close_form(page)


@handler("TC-MR-068")
async def tc_068(ctx):
    page = ctx.page
    user_id = await ctx.fresh_user(100_000)
    await _open_wallet_internal(ctx)
    lines = (await rf.fill_user(page, user_id))["lines"]
    ctx.check('Dòng "Số dư bị phong tỏa: 0"', "Số dư bị phong tỏa: 0", lines, ok="Số dư bị phong tỏa: 0" in lines)
    state = await rf.freeze_toggle_state(page)
    await rf.set_freeze_toggle(page, True)
    options = await rf.freeze_ticket_options(page)
    ctx.check("Danh sách ticket phong toả trống hoặc checkbox bị khoá", "trống / khoá",
              f"{len(options)} ticket; checkbox {'khoá' if state['disabled'] else 'mở'}",
              ok=not options or state["disabled"])
    await rf.set_freeze_toggle(page, False)
    await rf.select_text(page, "department", "CS")
    await rf.fill(page, "amount", 1000)
    await rf.upload_attachment(page, await _attachment())
    _expect_created(ctx, user_id, await rf.submit(page))
```

- [ ] **Step 4: Run tests** → PASS.

- [ ] **Step 5: Chạy sống 2 case trên QC** (uvicorn 8801), ghi UserID, Request ID phong toả và Ticket ID.

- [ ] **Step 6: Commit** (chỉ khi người dùng đồng ý commit)

```bash
git add apps/ce_workflow_agent/regression_recovery.py apps/ce_workflow_agent/test_recovery_regression.py
git commit -m "feat: automate money recovery unfreeze-on-recovery cases"
```

---

### Task 8: Chạy trọn Đợt 1 hai lần, ghi kết quả, đồng bộ tài liệu

**Files:**
- Modify: `docs/superpowers/specs/2026-10-05-money-recovery-regression-from-test-design-design.md`
- Modify: `apps/ce_workflow_agent/docs/features/money_recovery.md` (mục `## Checklist regression — ...` dưới `# Regression test`)
- Modify: `CLAUDE.md` (bullet về Phong toả TC-FB trong mục "The other 4 CSTool modules")
- Test: `apps/ce_workflow_agent/test_recovery_regression.py`

- [ ] **Step 1: Test registry đủ 49 case**

```python
class Dot1RegisteredTest(unittest.TestCase):
    def test_all_dot1_cases_registered(self):
        self.assertEqual(sorted(rr.HANDLERS), sorted(DOT1))
```

Run: `.venv/bin/python -m unittest apps/ce_workflow_agent/test_recovery_regression.py -v` → PASS.

- [ ] **Step 2: Chạy 49 case hai lần liên tiếp** qua `POST /features/money-recovery/regression/{tc}/run` trên uvicorn 8801 (thứ tự như trên tab, tương đương "Run tất cả"). Case đổi PASS/FAIL giữa 2 lần mà không có thay đổi sản phẩm → sửa handler/helper (thường là thiếu chờ), chạy lại case đó, ghi vào report. Lỗi môi trường (mạng/VPN) → chạy lại, không tính là kết quả.

- [ ] **Step 3: Ghi mục Verify vào spec** (sau mục dò DOM của Task 3):

```markdown
## Verify Đợt 1 (<ngày chạy>)

- Kết quả 2 lần chạy: <số PASS>/49 PASS (lần 1) — <số PASS>/49 PASS (lần 2).
- FAIL do sản phẩm lệch test design: <TC-MR-xxx — BUG-MR-yy hoặc mô tả — thực tế>.
- FAIL do chuẩn bị dữ liệu: <TC-MR-xxx — lý do>.
- Lỗi automation đã sửa trong lúc verify: <TC-MR-xxx — nguyên nhân — cách sửa>.
- Ticket và user test đã tạo: <Ticket ID — UserID>; phong toả của User F: <Request ID — UserID>.
```

- [ ] **Step 4: Đồng bộ `money_recovery.md`** — trong `## Checklist regression — ...`: thêm mô tả theo nhóm scenario có mã TC-MR (vd "TC-MR-005, 007–014: tạo yêu cầu từng Loại ..."), nói rõ nội dung case đọc từ `docs/features/test_design/money_recovery.md`, chạy ở tab Automation Test (có ô chọn + "Run đã chọn"), và TC cũ còn hiển thị: TC-02, TC-17 (chờ case thay thế được duyệt), TC-03 (tới Đợt 3), TC-04 (tới Đợt 2). Không đổi `## Quy trình test/check qua CXM Tool`. Mọi bảng giữ liền mạch, không dòng trống giữa các dòng `|`.

- [ ] **Step 5: Đồng bộ `CLAUDE.md`** — sửa bullet "**Phong toả số dư also has TC-FB regression cases ...**" thành bullet chung cho 2 feature: TC-FB (Phong toả) và TC-MR (Thu hồi tiền) sinh từ file test design; lõi dùng chung `regression_core.py` (registry/Ctx/run_case, khoá chung mọi feature, chặn non-QC) + `test_fixture.py` (user test, file chứng từ); phần riêng `regression_freeze.py`/`freeze_form.py`/`freeze_fixture.py` và `regression_recovery.py`/`recovery_form.py`; app dùng `TEST_DESIGN_REGRESSION` (`_test_design_regression_cases`, `_run_test_design_case`) với `FREEZE_LEGACY_REPLACED_BY` / `RECOVERY_LEGACY_REPLACED_BY`; tab của cả 2 feature có ô chọn + "Run đã chọn", không nút nhóm (`case_select`). Giữ ngắn.

- [ ] **Step 6: Kiểm tra cuối**

```bash
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
git diff --check
```

Expected: test PASS, compileall không lỗi, `git diff --check` không in gì. Không tự restart 8800 (controller làm).

- [ ] **Step 7: Commit** (chỉ khi người dùng đồng ý commit)

```bash
git add docs/superpowers/specs/2026-10-05-money-recovery-regression-from-test-design-design.md apps/ce_workflow_agent/docs/features/money_recovery.md CLAUDE.md apps/ce_workflow_agent/test_recovery_regression.py
git commit -m "docs: record money recovery regression wave 1 verification"
```
