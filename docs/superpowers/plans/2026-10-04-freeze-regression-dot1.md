# Phong toả số dư — Regression từ test design, Đợt 1 — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tab Regression của `freeze-balance` dựng case từ các dòng "Đã duyệt" trong file test design; 29 case form tạo đơn lẻ và validate (Đợt 1) chạy thật trên CS Tool QC, so từng kết quả mong đợi, lưu lịch sử chạy.

**Architecture:** `service_test_design.approved_testcases()` đọc case đã duyệt từ file (nguồn duy nhất của nội dung). `regression_freeze.py` giữ registry `HANDLERS` + `run_case()` (timeout, trace, gom kiểm tra thành PASS/FAIL). `freeze_form.py` chứa thao tác Playwright dùng chung trên màn Đóng băng số dư. `freeze_fixture.py` tự tạo user test và file chứng từ. `service_regression_runs.py` lưu lịch sử chạy SQLite. `app.py` nối tất cả vào `_grouped_regression_cases()` và route Run sẵn có.

**Tech Stack:** FastAPI, Jinja2, Playwright async (Chromium headed dùng chung qua `browser_shared_session`), SQLite (stdlib), gRPC/HTTP data services sẵn có (`ulcsvc`, `nfcsvc`, `bkksvc`), openpyxl, unittest.

Spec: `docs/superpowers/specs/2026-10-04-freeze-regression-from-test-design-design.md`

## Global Constraints

- Nội dung testcase (tiêu đề, dữ liệu, các bước, kết quả mong đợi) chỉ đọc từ `apps/ce_workflow_agent/docs/features/test_design/freeze_balance.md`, không chép vào code.
- Chỉ chạy trên QC (`CS_URL` mặc định `https://qc-support.zalopay.vn/ce/master/v4`); mọi thao tác ghi chỉ trên user test do fixture tự tạo, không dùng `OUTAPP_TICKET_TEST_USER_ID`, không chạm dữ liệu khách hàng thật.
- Kết quả mong đợi theo nghiệp vụ trong file; case dính bug đã biết (BUG-FB-xx) phải FAIL, không nới kiểm tra để PASS.
- Lỗi chuẩn bị dữ liệu → case FAIL ở bước chuẩn bị, ghi rõ lý do, không chạy tiếp.
- Mỗi case có timeout tổng (`asyncio.wait_for`, 300s) và để lại trace/screenshot khi lỗi.
- Không đổi hành vi các hàm cũ trong `browser_freeze.py` (TC-01..05 cũ vẫn chạy được).
- Không dùng test phân quyền; 27 case "Chờ duyệt" và 8 case "Chờ PO" ngoài phạm vi.
- Code comment/docstring tiếng Việt, khớp phong cách module hiện có.
- Không commit trừ khi người dùng yêu cầu (bước Commit trong từng task chỉ chạy khi đã được đồng ý).
- Sau mỗi thay đổi code: restart uvicorn (task nền `bjagpnufe` hoặc task server hiện hành) theo `CLAUDE.md`.
- Chạy test: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'` từ repo root.

Case Đợt 1 (29): TC-FB-001, 002, 003, 004, 005, 006, 007, 008, 009, 010, 012, 013, 014, 015, 016, 017, 019, 020, 024, 025, 026, 027, 028, 029, 030, 031, 032, 033, 036.

---

## File Structure

| File | Trách nhiệm |
|---|---|
| `apps/ce_workflow_agent/service_test_design.py` (sửa) | Thêm `approved_testcases(path)` và `category_tree(path)` |
| `apps/ce_workflow_agent/service_regression_runs.py` (mới) | Ghi/đọc lịch sử chạy regression (SQLite) |
| `apps/ce_workflow_agent/freeze_fixture.py` (mới) | Tạo user test (đăng ký, KYC, NFC, nạp tiền) và sinh file chứng từ |
| `apps/ce_workflow_agent/regression_freeze.py` (mới) | `HANDLERS`, `Ctx`, `run_case()`, handler từng TC-FB |
| `apps/ce_workflow_agent/freeze_form.py` (mới) | Thao tác Playwright dùng chung trên màn Đóng băng số dư |
| `apps/ce_workflow_agent/app.py` (sửa) | Dựng case TC-FB cho tab Regression, ẩn TC cũ đã được thay, dispatch route Run, ghi lịch sử |
| `apps/ce_workflow_agent/templates/feature_detail.html` (sửa) | Nhãn "Chưa tự động hoá", bỏ qua case đó khi Run tất cả/nhóm, hiển thị lần chạy gần nhất, xuống dòng ở cột Thực tế |
| `apps/ce_workflow_agent/test_freeze_regression.py` (mới) | Test parser, fixture, run_case, registry, grouping, route |
| `apps/ce_workflow_agent/test_service_regression_runs.py` (mới) | Test lịch sử chạy |
| `apps/ce_workflow_agent/test_freeze_money_recovery_test_data_override_route.py` (sửa) | Giữ test override TC-01/02 cũ bằng cách patch `HANDLERS` rỗng |
| `docs/superpowers/specs/2026-10-04-freeze-regression-from-test-design-design.md` (sửa) | Sửa "28 case" thành 29, thêm mục Verify Đợt 1 |
| `apps/ce_workflow_agent/docs/features/freeze_balance.md`, `CLAUDE.md` (sửa) | Đồng bộ mục Checklist regression và mô tả kiến trúc mới |

---

### Task 1: Đọc case đã duyệt và bảng mã danh mục từ file test design

**Files:**
- Modify: `apps/ce_workflow_agent/service_test_design.py` (thêm cuối file)
- Test: `apps/ce_workflow_agent/test_freeze_regression.py` (mới)

**Interfaces:**
- Produces: `approved_testcases(path) -> list[dict]`, mỗi dict có khoá `id, scenario, scenario_name, title, data, steps, expected, priority`. `category_tree(path) -> dict[str, dict[str, list[str]]]` (Loại yêu cầu → Nguồn tiếp nhận → danh sách Lý do, đã bỏ phần "(mã)").

- [ ] **Step 1: Write the failing test**

Tạo `apps/ce_workflow_agent/test_freeze_regression.py`:

```python
import os
import sys
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("WEB_PASSWORD", "test-password")
os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")

import service_test_design as tdsvc  # noqa: E402

FREEZE_TD = APP_DIR / "docs" / "features" / "test_design" / "freeze_balance.md"
DOT1 = [f"TC-FB-{n:03d}" for n in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 13, 14, 15, 16, 17,
                                    19, 20, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 36)]


class ApprovedTestcasesTest(unittest.TestCase):
    def test_reads_only_approved_rows_with_scenario_names(self):
        cases = tdsvc.approved_testcases(FREEZE_TD)
        ids = [c["id"] for c in cases]
        self.assertEqual(len(ids), 58)
        for tc_id in DOT1:
            self.assertIn(tc_id, ids)
        self.assertNotIn("TC-FB-018", ids)  # Chờ PO
        first = cases[0]
        self.assertEqual(first["id"], "TC-FB-001")
        self.assertEqual(first["scenario"], "SC-FB-01.1")
        self.assertEqual(first["scenario_name"], "Tạo phong toả dương khi số tiền không vượt số dư")
        self.assertEqual(first["title"], "Tạo phong toả dương với giá trị mặc định")
        self.assertTrue(first["steps"].startswith("1) Vào Phong toả & Thu hồi"))
        self.assertIn("Đã phong toả", first["expected"])
        self.assertEqual(first["priority"], "P1")

    def test_missing_testcase_table_returns_empty(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.md"
            p.write_text("# Tiêu đề\n\n| A | B |\n|---|---|\n| 1 | 2 |\n", encoding="utf-8")
            self.assertEqual(tdsvc.approved_testcases(p), [])


class CategoryTreeTest(unittest.TestCase):
    def test_tree_matches_live_code_table(self):
        tree = tdsvc.category_tree(FREEZE_TD)
        self.assertEqual(list(tree), [
            "Lỗi phát sinh từ bên ngoài", "Lỗi phát sinh nội bộ", "Lỗi phát sinh từ chủ ví",
            "Giao dịch gian lận", "Yêu cầu của cơ quan có thẩm quyền",
        ])
        self.assertEqual(sum(len(d) for d in tree.values()), 10)
        self.assertEqual(sum(len(r) for d in tree.values() for r in d.values()), 19)
        self.assertEqual(tree["Lỗi phát sinh nội bộ"]["FA"], ["Refund nhầm giao dịch", "Refund nhầm số tiền"])
        self.assertEqual(
            tree["Lỗi phát sinh nội bộ"]["OPs"][0],
            "Top up trao giải nhầm số điện thoại User (lỗi của ZP)",
        )


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m unittest apps/ce_workflow_agent/test_freeze_regression.py -v` (từ repo root)
Expected: FAIL với `AttributeError: module 'service_test_design' has no attribute 'approved_testcases'`

- [ ] **Step 3: Write minimal implementation**

Thêm vào cuối `apps/ce_workflow_agent/service_test_design.py`:

```python
def _tables(path):
    return [b for b in parse(Path(path).read_text(encoding="utf-8")) if b["type"] == "table"]


def approved_testcases(path):
    """Các dòng bảng Testcase có cột Duyệt = "Đã duyệt", kèm tên scenario lấy từ bảng Scenario.
    Đây là nguồn duy nhất của nội dung case trên tab Regression (không chép text vào code)."""
    tables = _tables(path)
    scenarios = next((t for t in tables if t["header"][:3] == ["Mã", "Use case", "Scenario"]), None)
    names = {r[0]: r[2] for r in scenarios["rows"]} if scenarios else {}
    table = next((t for t in tables if t["header"][:3] == ["Mã", "Scenario", "Tiêu đề"]), None)
    if table is None:
        return []
    col = {h: i for i, h in enumerate(table["header"])}
    cases = []
    for r in table["rows"]:
        if r[col["Duyệt"]] != "Đã duyệt":
            continue
        cases.append({
            "id": r[col["Mã"]],
            "scenario": r[col["Scenario"]],
            "scenario_name": names.get(r[col["Scenario"]], ""),
            "title": r[col["Tiêu đề"]],
            "data": r[col["Dữ liệu & tiền điều kiện"]],
            "steps": r[col["Các bước"]],
            "expected": r[col["Kết quả mong đợi"]],
            "priority": r[col["Ưu tiên"]],
        })
    return cases


_CODE_SUFFIX = re.compile(r"\s*\(\d+\)\s*$")


def category_tree(path):
    """Bảng mã danh mục (Loại yêu cầu → Nguồn tiếp nhận → Lý do) dạng dict lồng nhau, bỏ phần
    "(mã)" ở cuối mỗi tên — dùng để kiểm tra cascade 3 dropdown trên form tạo phong toả."""
    table = next(t for t in _tables(path) if t["header"] and t["header"][0].startswith("Loại yêu cầu"))
    tree = {}
    for r in table["rows"]:
        reasons = [_CODE_SUFFIX.sub("", x.strip()) for x in r[2].split(";") if x.strip()]
        tree.setdefault(_CODE_SUFFIX.sub("", r[0]), {})[_CODE_SUFFIX.sub("", r[1])] = reasons
    return tree
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m unittest apps/ce_workflow_agent/test_freeze_regression.py -v`
Expected: PASS (3 tests)

- [ ] **Step 5: Commit** (chỉ khi người dùng đồng ý commit)

```bash
git add apps/ce_workflow_agent/service_test_design.py apps/ce_workflow_agent/test_freeze_regression.py
git commit -m "feat: read approved testcases and category tree from test design file"
```

---

### Task 2: Lịch sử chạy regression (SQLite)

**Files:**
- Create: `apps/ce_workflow_agent/service_regression_runs.py`
- Test: `apps/ce_workflow_agent/test_service_regression_runs.py`

**Interfaces:**
- Produces: `record(slug, tc_id, started_at, duration_s, status, summary, user) -> None`; `latest(slug) -> dict[tc_id, {"started_at", "duration_s", "status", "summary", "user"}]`; module var `DB_PATH` (đọc lúc gọi, test patch được).

- [ ] **Step 1: Write the failing test**

```python
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))

import service_regression_runs as runsvc  # noqa: E402


class RegressionRunsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patcher = patch.object(runsvc, "DB_PATH", Path(self.tmp.name) / "runs.sqlite3")
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        self.tmp.cleanup()

    def test_latest_returns_newest_run_per_case(self):
        runsvc.record("freeze-balance", "TC-FB-001", "2026-10-04T10:00:00", 12.5, "fail", "❌ a", "qe")
        runsvc.record("freeze-balance", "TC-FB-001", "2026-10-04T11:00:00", 10.0, "pass", "✅ b", "qe")
        runsvc.record("freeze-balance", "TC-FB-002", "2026-10-04T09:00:00", 3.0, "pass", "✅ c", "qe")
        runsvc.record("user-query", "TC-01", "2026-10-04T12:00:00", 1.0, "pass", "x", "qe")
        latest = runsvc.latest("freeze-balance")
        self.assertEqual(set(latest), {"TC-FB-001", "TC-FB-002"})
        self.assertEqual(latest["TC-FB-001"]["status"], "pass")
        self.assertEqual(latest["TC-FB-001"]["summary"], "✅ b")
        self.assertEqual(latest["TC-FB-001"]["started_at"], "2026-10-04T11:00:00")

    def test_latest_empty_without_db(self):
        self.assertEqual(runsvc.latest("freeze-balance"), {})


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m unittest apps/ce_workflow_agent/test_service_regression_runs.py -v`
Expected: FAIL với `ModuleNotFoundError: No module named 'service_regression_runs'`

- [ ] **Step 3: Write minimal implementation**

`apps/ce_workflow_agent/service_regression_runs.py`:

```python
"""Lịch sử chạy regression (mỗi lần bấm Run 1 case) — nền cho "Lần chạy gần nhất" trên tab
Regression và cho việc đo impact sau này. SQLite 1 bảng, không ORM, cùng kiểu service_notes.py."""

import os
import sqlite3
from pathlib import Path

DB_PATH = Path(os.getenv(
    "CE_REGRESSION_RUNS_DB",
    str(Path(__file__).resolve().parent / ".data" / "regression_runs.sqlite3"),
))


def _connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE IF NOT EXISTS runs (id INTEGER PRIMARY KEY AUTOINCREMENT, slug TEXT NOT NULL,"
        " tc_id TEXT NOT NULL, started_at TEXT NOT NULL, duration_s REAL, status TEXT NOT NULL,"
        " summary TEXT, user TEXT)"
    )
    return conn


def record(slug, tc_id, started_at, duration_s, status, summary, user):
    with _connect() as conn:
        conn.execute(
            "INSERT INTO runs (slug, tc_id, started_at, duration_s, status, summary, user)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (slug, tc_id, started_at, duration_s, status, summary, user),
        )


def latest(slug):
    if not DB_PATH.exists():
        return {}
    with _connect() as conn:
        rows = conn.execute(
            "SELECT r.* FROM runs r JOIN (SELECT tc_id, MAX(id) AS id FROM runs WHERE slug = ?"
            " GROUP BY tc_id) m ON r.id = m.id",
            (slug,),
        ).fetchall()
    return {
        r["tc_id"]: {k: r[k] for k in ("started_at", "duration_s", "status", "summary", "user")}
        for r in rows
    }
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m unittest apps/ce_workflow_agent/test_service_regression_runs.py -v`
Expected: PASS (2 tests)

- [ ] **Step 5: Commit** (chỉ khi người dùng đồng ý commit)

```bash
git add apps/ce_workflow_agent/service_regression_runs.py apps/ce_workflow_agent/test_service_regression_runs.py
git commit -m "feat: store regression run history in sqlite"
```

---

### Task 3: Fixture dữ liệu — user test và file chứng từ

**Files:**
- Create: `apps/ce_workflow_agent/freeze_fixture.py`
- Test: `apps/ce_workflow_agent/test_freeze_regression.py` (thêm class)

**Interfaces:**
- Consumes: `ulcsvc.register_by_phone(phone, pin) -> user_id`, `ulcsvc.set_identity_profile(user_id, identity_number)`, `nfcsvc.set_user_nfc(user_id)`, `bkksvc.add_cash(user_id, amount)`.
- Produces: `FixtureError(Exception)`; `FreezeFixture(ulc=..., nfc=..., bkk=...)` với `fresh_user(amount=100_000) -> str`, `shared_user() -> str`, `mark_dirty(user_id) -> None`, `reset() -> None`, thuộc tính `created: list[dict]`; module singleton `fixture`; `DOC_FORMATS: list[str]`; `doc_files() -> dict[str, Path]`; `invalid_files() -> list[Path]`; `sized_pdf(label) -> Path` với label `"2.9MB"`/`"3.1MB"`; `png_files(n) -> list[Path]`; `FILES_DIR: Path`.

- [ ] **Step 1: Write the failing test**

Thêm vào `apps/ce_workflow_agent/test_freeze_regression.py` (trước `if __name__`):

```python
import tempfile  # noqa: E402
from unittest.mock import MagicMock, patch  # noqa: E402

import freeze_fixture as ffix  # noqa: E402


class FreezeFixtureUserTest(unittest.TestCase):
    def _fixture(self):
        ulc, nfc, bkk = MagicMock(), MagicMock(), MagicMock()
        ulc.register_by_phone.side_effect = ["111", "222", "333"]
        return ffix.FreezeFixture(ulc=ulc, nfc=nfc, bkk=bkk), ulc, nfc, bkk

    def test_fresh_user_registers_kyc_nfc_and_funds(self):
        fx, ulc, nfc, bkk = self._fixture()
        self.assertEqual(fx.fresh_user(100_000), "111")
        ulc.set_identity_profile.assert_called_once()
        nfc.set_user_nfc.assert_called_once_with("111")
        bkk.add_cash.assert_called_once_with("111", 100_000)
        self.assertEqual(fx.created[0]["user_id"], "111")

    def test_zero_amount_skips_add_cash(self):
        fx, _, _, bkk = self._fixture()
        fx.fresh_user(0)
        bkk.add_cash.assert_not_called()

    def test_shared_user_cached_until_dirty(self):
        fx, _, _, _ = self._fixture()
        self.assertEqual(fx.shared_user(), "111")
        self.assertEqual(fx.shared_user(), "111")
        fx.mark_dirty("999")  # user khác: không ảnh hưởng
        self.assertEqual(fx.shared_user(), "111")
        fx.mark_dirty("111")
        self.assertEqual(fx.shared_user(), "222")

    def test_failure_names_the_step(self):
        fx, _, nfc, _ = self._fixture()
        nfc.set_user_nfc.side_effect = RuntimeError("boom")
        with self.assertRaisesRegex(ffix.FixtureError, "set NFC.*boom"):
            fx.fresh_user()


class FreezeFixtureFilesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        jpeg = Path(self.tmp.name) / "src.jpg"
        jpeg.write_bytes(b"\xff\xd8\xff\xe0fake-jpeg\xff\xd9")
        self.patchers = [
            patch.object(ffix, "FILES_DIR", Path(self.tmp.name) / "files"),
            patch.object(ffix, "JPEG_SOURCE", jpeg),
        ]
        for p in self.patchers:
            p.start()

    def tearDown(self):
        for p in self.patchers:
            p.stop()
        self.tmp.cleanup()

    def test_doc_files_cover_8_formats_under_3mb(self):
        files = ffix.doc_files()
        self.assertEqual(list(files), ffix.DOC_FORMATS)
        for ext, path in files.items():
            self.assertEqual(path.suffix, "." + ext)
            self.assertTrue(0 < path.stat().st_size < 3_000_000)

    def test_sized_pdfs_have_exact_sizes(self):
        self.assertEqual(ffix.sized_pdf("2.9MB").stat().st_size, 2_900_000)
        self.assertEqual(ffix.sized_pdf("3.1MB").stat().st_size, 3_250_586)
        self.assertTrue(ffix.sized_pdf("2.9MB").read_bytes().startswith(b"%PDF-1.4"))

    def test_invalid_and_png_files(self):
        self.assertEqual([p.suffix for p in ffix.invalid_files()], [".exe", ".zip", ".gif"])
        pngs = ffix.png_files(6)
        self.assertEqual(len({p.read_bytes() for p in pngs}), 6)  # 6 file khác nội dung
        self.assertTrue(all(p.read_bytes().startswith(b"\x89PNG") for p in pngs))

    def test_missing_jpeg_source_raises_fixture_error(self):
        with patch.object(ffix, "JPEG_SOURCE", Path(self.tmp.name) / "none.jpg"):
            with self.assertRaises(ffix.FixtureError):
                ffix.doc_files()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m unittest apps/ce_workflow_agent/test_freeze_regression.py -v`
Expected: FAIL với `ModuleNotFoundError: No module named 'freeze_fixture'`

- [ ] **Step 3: Write minimal implementation**

`apps/ce_workflow_agent/freeze_fixture.py`:

```python
"""Dữ liệu test tự chuẩn bị cho regression Phong toả số dư (TC-FB, xem
regression_freeze.py) — không dùng account dùng chung OUTAPP_TICKET_TEST_USER_ID.

User: mỗi user tạo mới qua gRPC RegisterByPhone (SĐT ngẫu nhiên), Set KYC, Set NFC (cùng các
bước đầu của "Quick full setup" ở /data-test, bỏ Link Bank vì phong toả không cần), rồi nạp tiền
qua bookkeeping. Case cần số dư chính xác hoặc sẽ tạo ticket dùng fresh_user(); case chỉ validate
form (không tạo ticket) dùng chung shared_user() — nếu case đó lỡ tạo được ticket (bug sản
phẩm), mark_dirty() để case sau nhận user mới, giữ đúng tiền điều kiện "không có ticket phong
toả đang hiệu lực".

File: sinh tự động vào FILES_DIR (pdf đúng kích thước, đủ 8 định dạng, file sai định dạng, png).
Riêng jpeg chép từ ảnh test có sẵn (OUTAPP_TICKET_TEST_IMAGE_PATH) vì không có thư viện ảnh."""

import io
import os
import random
import struct
import zipfile
import zlib
from pathlib import Path

import openpyxl

import service_grpc_user_ekyc_nfc as nfcsvc
import service_grpc_user_life_cycle as ulcsvc
import service_http_bookkeeping as bkksvc

PIN = os.getenv("USER_QUERY_GRPC_AUTO_CREATE_PIN", "111111")
FILES_DIR = Path(os.getenv(
    "CE_REGRESSION_FREEZE_FILES_DIR",
    str(Path(__file__).resolve().parent / ".data" / "regression_freeze_files"),
))
JPEG_SOURCE = Path(os.getenv(
    "OUTAPP_TICKET_TEST_IMAGE_PATH", str(Path.home() / "Downloads" / "bank_test.jpg"),
))
DOC_FORMATS = ["pdf", "doc", "docx", "jpeg", "xlsx", "png", "msg", "eml"]
# 2,9MB nhỏ hơn cả 3.000.000 và 3*1024*1024; 3,1MB (3,1 * 1024 * 1024, làm tròn lên) lớn hơn
# cả hai — đúng biên dù FE tính MB theo 1000 hay 1024.
PDF_SIZES = {"2.9MB": 2_900_000, "3.1MB": 3_250_586}


class FixtureError(Exception):
    pass


def _digits(n):
    return "".join(random.choice("0123456789") for _ in range(n))


class FreezeFixture:
    def __init__(self, ulc=ulcsvc, nfc=nfcsvc, bkk=bkksvc):
        self._ulc, self._nfc, self._bkk = ulc, nfc, bkk
        self._shared = None
        self.created = []

    def fresh_user(self, amount=100_000):
        phone = "84" + _digits(9)
        step = "tạo user (RegisterByPhone)"
        try:
            user_id = str(self._ulc.register_by_phone(phone, PIN))
            step = "set KYC"
            self._ulc.set_identity_profile(user_id, "0" + _digits(11))
            step = "set NFC"
            self._nfc.set_user_nfc(user_id)
            if amount:
                step = f"nạp {amount}đ"
                self._bkk.add_cash(user_id, amount)
        except Exception as e:
            raise FixtureError(f"Chuẩn bị dữ liệu thất bại ở bước {step}: {e}") from e
        self.created.append({"user_id": user_id, "phone": phone, "amount": amount})
        return user_id

    def shared_user(self):
        if self._shared is None:
            self._shared = self.fresh_user()
        return self._shared

    def mark_dirty(self, user_id):
        if user_id == self._shared:
            self._shared = None

    def reset(self):
        self._shared = None


fixture = FreezeFixture()


def _write(name, data):
    FILES_DIR.mkdir(parents=True, exist_ok=True)
    path = FILES_DIR / name
    path.write_bytes(data)
    return path


def _pdf(size=None):
    body = (b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
            b"2 0 obj<</Type/Pages/Kids[]/Count 0>>endobj\ntrailer<</Root 1 0 R>>\n")
    end = b"%%EOF\n"
    if size:
        pad = size - len(body) - len(end)
        body += b"%" + b"0" * (pad - 2) + b"\n"
    return body + end


def _png(seed):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    raw = b"\x00" + bytes([seed % 256, (seed * 7) % 256, (seed * 13 + 1) % 256])
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def _zip(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in entries.items():
            z.writestr(name, text)
    return buf.getvalue()


def _docx():
    return _zip({
        "[Content_Types].xml": (
            '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'),
        "_rels/.rels": (
            '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'),
        "word/document.xml": (
            '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:body><w:p><w:r><w:t>CE Agent regression</w:t></w:r></w:p></w:body></w:document>'),
    })


def _xlsx():
    wb = openpyxl.Workbook()
    wb.active["A1"] = "CE Agent regression"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 504


def doc_files():
    if not JPEG_SOURCE.exists():
        raise FixtureError(f"Thiếu ảnh jpeg nguồn {JPEG_SOURCE} (OUTAPP_TICKET_TEST_IMAGE_PATH)")
    data = {
        "pdf": _pdf(), "doc": _OLE, "docx": _docx(), "jpeg": JPEG_SOURCE.read_bytes(),
        "xlsx": _xlsx(), "png": _png(0), "msg": _OLE + b"msg",
        "eml": (b"From: qc@example.com\r\nTo: cs@example.com\r\nSubject: CE Agent regression\r\n"
                b"\r\nChung tu test\r\n"),
    }
    return {ext: _write(f"chung_tu_test.{ext}", data[ext]) for ext in DOC_FORMATS}


def invalid_files():
    gif = (b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00"
           b",\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;")
    return [
        _write("sai_dinh_dang.exe", b"MZ" + b"\x00" * 126),
        _write("sai_dinh_dang.zip", _zip({"a.txt": "CE Agent regression"})),
        _write("sai_dinh_dang.gif", gif),
    ]


def sized_pdf(label):
    return _write(f"chung_tu_{label.replace('.', '_')}.pdf", _pdf(PDF_SIZES[label]))


def png_files(n):
    return [_write(f"anh_{i + 1}.png", _png(i + 1)) for i in range(n)]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m unittest apps/ce_workflow_agent/test_freeze_regression.py -v`
Expected: PASS (11 tests)

- [ ] **Step 5: Commit** (chỉ khi người dùng đồng ý commit)

```bash
git add apps/ce_workflow_agent/freeze_fixture.py apps/ce_workflow_agent/test_freeze_regression.py
git commit -m "feat: freeze regression fixture for test users and attachment files"
```

---

### Task 4: Khung chạy case — registry, Ctx, run_case

**Files:**
- Create: `apps/ce_workflow_agent/regression_freeze.py`
- Test: `apps/ce_workflow_agent/test_freeze_regression.py` (thêm class)

**Interfaces:**
- Consumes: `freeze_fixture.fixture`, `FixtureError`; `browser_freeze._session`, `browser_freeze._ensure_logged_in`; `browser_trace.traced_action(context, name, debug_path)`.
- Produces:
  - `HANDLERS: dict[str, coroutine function(ctx)]`, decorator `handler(tc_id)`.
  - `CaseAbort(Exception)` — handler ném khi không thể kiểm tra tiếp (các kiểm tra trước vẫn giữ).
  - `Ctx(page, fixture, tc_id)` với `checks: list`, `check(name, expected, actual, ok=None)`, `note(text)`, `description` (str "Test tự động - CE Agent regression {tc_id}"), `async fresh_user(amount=100_000)`, `async shared_user()`.
  - `summarize(checks) -> {"status": "pass"|"fail", "actual": str}`.
  - `async run_case(tc_id, fixture=None, open_page=None) -> {"status", "actual", "checks", "started_at", "duration_s"}`.
  - `CASE_TIMEOUT_S = 300`.

- [ ] **Step 1: Write the failing test**

Thêm vào `apps/ce_workflow_agent/test_freeze_regression.py`:

```python
import asyncio  # noqa: E402
from unittest.mock import AsyncMock  # noqa: E402

import regression_freeze as rf  # noqa: E402


def _fake_page():
    page = MagicMock()
    page.screenshot = AsyncMock()
    page.content = AsyncMock(return_value="<html></html>")
    return page


class RunCaseTest(unittest.IsolatedAsyncioTestCase):
    async def _run(self, fn, fixture=None):
        page = _fake_page()
        with patch.dict(rf.HANDLERS, {"TC-FB-999": fn}, clear=False), \
             patch.object(rf, "DEBUG_DIR", Path(tempfile.mkdtemp())):
            return await rf.run_case("TC-FB-999", fixture=fixture or MagicMock(),
                                     open_page=AsyncMock(return_value=page))

    async def test_all_checks_ok_is_pass(self):
        async def h(ctx):
            ctx.check("Số tiền", "1,000", "1,000")
            ctx.note("ghi chú")
        r = await self._run(h)
        self.assertEqual(r["status"], "pass")
        self.assertIn("✅ Số tiền: 1,000", r["actual"])
        self.assertIn("ℹ️ ghi chú", r["actual"])
        self.assertEqual(len(r["checks"]), 1)

    async def test_failed_check_shows_expected(self):
        async def h(ctx):
            ctx.check("Số tiền", "1,000", "10,005")
        r = await self._run(h)
        self.assertEqual(r["status"], "fail")
        self.assertIn("❌ Số tiền: 10,005 (mong đợi: 1,000)", r["actual"])

    async def test_no_checks_is_fail(self):
        async def h(ctx):
            return None
        r = await self._run(h)
        self.assertEqual(r["status"], "fail")

    async def test_abort_keeps_previous_checks(self):
        async def h(ctx):
            ctx.check("ZasID", "có", "có", ok=True)
            raise rf.CaseAbort("không tạo được ticket")
        r = await self._run(h)
        self.assertEqual(r["status"], "fail")
        self.assertIn("✅ ZasID", r["actual"])
        self.assertIn("❌ Dừng: không tạo được ticket", r["actual"])

    async def test_fixture_error_is_prep_failure(self):
        async def h(ctx):
            await ctx.fresh_user()
        fx = MagicMock()
        fx.fresh_user.side_effect = rf.ffix.FixtureError("Chuẩn bị dữ liệu thất bại ở bước set NFC: x")
        r = await self._run(h, fixture=fx)
        self.assertEqual(r["status"], "fail")
        self.assertIn("❌ Chuẩn bị dữ liệu thất bại ở bước set NFC", r["actual"])

    async def test_unexpected_error_is_automation_failure(self):
        async def h(ctx):
            raise ValueError("selector không thấy")
        r = await self._run(h)
        self.assertEqual(r["status"], "fail")
        self.assertIn("❌ Lỗi automation (không phải kết quả nghiệp vụ): selector không thấy", r["actual"])

    async def test_timeout_is_fail(self):
        async def h(ctx):
            await asyncio.sleep(5)
        with patch.object(rf, "CASE_TIMEOUT_S", 0.05):
            r = await self._run(h)
        self.assertEqual(r["status"], "fail")
        self.assertIn("Timeout", r["actual"])

    async def test_unknown_case_raises_key_error(self):
        with self.assertRaises(KeyError):
            await rf.run_case("TC-FB-000", fixture=MagicMock(), open_page=AsyncMock())
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m unittest apps/ce_workflow_agent/test_freeze_regression.py -v`
Expected: FAIL với `ModuleNotFoundError: No module named 'regression_freeze'`

- [ ] **Step 3: Write minimal implementation**

`apps/ce_workflow_agent/regression_freeze.py`:

```python
"""Regression Phong toả số dư sinh từ bộ test design đã duyệt (TC-FB-xxx) — xem spec
docs/superpowers/specs/2026-10-04-freeze-regression-from-test-design-design.md.

Nội dung case (bước, kết quả mong đợi) nằm ở docs/features/test_design/freeze_balance.md; file
này CHỈ chứa phần chạy: mỗi handler thao tác thật trên CS Tool QC rồi ghi từng kiểm tra qua
ctx.check(). run_case() gom kiểm tra thành PASS/FAIL, bọc timeout + trace như các module
browser_*.py khác. Thao tác UI dùng chung nằm ở freeze_form.py."""

import asyncio
import time
from datetime import datetime
from pathlib import Path

import browser_freeze as bfsvc
import browser_trace
import freeze_fixture as ffix

CASE_TIMEOUT_S = 300
DEBUG_DIR = Path(__file__).resolve().parent
HANDLERS = {}


def handler(tc_id):
    def register(fn):
        HANDLERS[tc_id] = fn
        return fn
    return register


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


async def _default_open_page():
    await bfsvc._session.ensure_ready()
    return bfsvc._session.page


async def _dump_debug(page):
    try:
        await page.screenshot(path=str(DEBUG_DIR / "_debug_freeze_regression.png"), full_page=True)
        (DEBUG_DIR / "_debug_freeze_regression.html").write_text(await page.content(), encoding="utf-8")
    except Exception:
        pass


async def run_case(tc_id, fixture=None, open_page=None):
    fn = HANDLERS[tc_id]
    started = datetime.now()
    t0 = time.monotonic()
    page = await (open_page or _default_open_page)()
    ctx = Ctx(page, fixture or ffix.fixture, tc_id)
    error = None
    try:
        async with browser_trace.traced_action(
            page.context, name=f"freeze-regression-{tc_id}",
            debug_path=DEBUG_DIR / "_debug_freeze_regression_trace.zip",
        ):
            await asyncio.wait_for(fn(ctx), timeout=CASE_TIMEOUT_S)
    except CaseAbort as e:
        error = f"Dừng: {e}"
    except ffix.FixtureError as e:
        error = str(e)
    except asyncio.TimeoutError:
        error = f"Timeout sau {CASE_TIMEOUT_S}s — cửa sổ Chromium có thể bị che/mất focus"
        await _dump_debug(page)
    except Exception as e:
        error = f"Lỗi automation (không phải kết quả nghiệp vụ): {e}"
        await _dump_debug(page)
    finally:
        if open_page is None:
            bfsvc._session.schedule_idle_close()
    return {**summarize(ctx, error), "checks": ctx.checks,
            "started_at": started.isoformat(timespec="seconds"),
            "duration_s": round(time.monotonic() - t0, 1)}
```

Lưu ý: `traced_action` nuốt mọi lỗi của chính việc tracing (nên `MagicMock().context` trong test không làm hỏng luồng) nhưng luôn re-raise nguyên lỗi của action (đã đọc `browser_trace.py`) — `CaseAbort`/`FixtureError`/`TimeoutError` tới đúng các nhánh `except` ở trên.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m unittest apps/ce_workflow_agent/test_freeze_regression.py -v`
Expected: PASS (19 tests)

- [ ] **Step 5: Commit** (chỉ khi người dùng đồng ý commit)

```bash
git add apps/ce_workflow_agent/regression_freeze.py apps/ce_workflow_agent/test_freeze_regression.py
git commit -m "feat: freeze regression runner with per-check results"
```

---

### Task 5: Nối vào web app — tab Regression và route Run

**Files:**
- Modify: `apps/ce_workflow_agent/app.py` (import đầu file; `_grouped_regression_cases` ~dòng 5959; route `freeze_balance_regression_run` ~dòng 6983)
- Modify: `apps/ce_workflow_agent/templates/feature_detail.html` (card case ~dòng 497-522; `runAllTestCases` ~dòng 1150; `runGroupTestCases` ~dòng 1184)
- Modify: `apps/ce_workflow_agent/test_freeze_money_recovery_test_data_override_route.py` (class `DisplayResolutionTest`)
- Test: `apps/ce_workflow_agent/test_freeze_regression.py`

**Interfaces:**
- Consumes: `tdsvc.approved_testcases`, `runsvc.record/latest`, `rfsvc.HANDLERS`, `rfsvc.run_case`, `_test_design_file(slug)` (đã có, trả `Path | None`).
- Produces: `FREEZE_LEGACY_REPLACED_BY: dict[str, list[str]]`, `FREEZE_LEGACY_GROUP: str`, `_freeze_test_design_cases() -> list[dict]`, `_resolved_flat_cases(slug, cases) -> list[dict]`, `_run_freeze_test_design_case(tc_id, user) -> dict`. Case dict TC-FB: `id, summary, test_data, test_steps[1 dòng key "run"], automated ("single"|"pending"), group, group_key, last_run, staleness`.

- [ ] **Step 1: Write the failing test**

Thêm vào `apps/ce_workflow_agent/test_freeze_regression.py`:

```python
import json  # noqa: E402

import app as webapp  # noqa: E402


async def _noop(ctx):
    ctx.check("x", 1, 1)


class FreezeRegressionWiringTest(unittest.TestCase):
    def test_cases_built_from_approved_rows_grouped_by_scenario(self):
        with patch.dict(webapp.rfsvc.HANDLERS, {"TC-FB-001": _noop}, clear=True), \
             patch.object(webapp.runsvc, "latest", return_value={}), \
             patch.object(webapp.tdovsvc, "list_overrides", return_value={}):
            cases = webapp._grouped_regression_cases("freeze-balance")
        fb = [c for c in cases if c["id"].startswith("TC-FB-")]
        self.assertEqual(len(fb), 58)
        c1 = fb[0]
        self.assertEqual(c1["id"], "TC-FB-001")
        self.assertEqual(c1["automated"], "single")
        self.assertEqual(c1["group"], "SC-FB-01.1 · Tạo phong toả dương khi số tiền không vượt số dư")
        self.assertEqual(c1["group_key"], "sc-fb-01-1")
        self.assertEqual(c1["test_steps"][0]["key"], "run")
        self.assertTrue(c1["test_steps"][0]["step"].startswith("1) Vào Phong toả"))
        self.assertEqual(next(c for c in fb if c["id"] == "TC-FB-002")["automated"], "pending")

    def test_legacy_case_hidden_only_when_all_replacements_automated(self):
        handlers = {"TC-FB-001": _noop, "TC-FB-028": _noop, "TC-FB-006": _noop}
        with patch.dict(webapp.rfsvc.HANDLERS, handlers, clear=True), \
             patch.object(webapp.runsvc, "latest", return_value={}), \
             patch.object(webapp.tdovsvc, "list_overrides", return_value={}):
            ids = [c["id"] for c in webapp._grouped_regression_cases("freeze-balance")]
        self.assertNotIn("TC-01", ids)
        self.assertNotIn("TC-02", ids)
        for legacy in ("TC-03", "TC-04", "TC-05"):
            self.assertIn(legacy, ids)

    def test_last_run_prefills_step_row(self):
        run = {"started_at": "2026-10-04T10:00:00", "duration_s": 9.0, "status": "fail",
               "summary": "❌ a", "user": "qe"}
        with patch.dict(webapp.rfsvc.HANDLERS, {"TC-FB-001": _noop}, clear=True), \
             patch.object(webapp.runsvc, "latest", return_value={"TC-FB-001": run}), \
             patch.object(webapp.tdovsvc, "list_overrides", return_value={}):
            c1 = webapp._grouped_regression_cases("freeze-balance")[0]
        self.assertEqual(c1["test_steps"][0]["status"], "fail")
        self.assertEqual(c1["test_steps"][0]["actual"], "❌ a")
        self.assertEqual(c1["last_run"], "04/10/2026 10:00 · FAIL · 9.0s")

    def test_template_handles_pending_cases(self):
        t = (APP_DIR / "templates" / "feature_detail.html").read_text(encoding="utf-8")
        self.assertIn('tc.automated == "pending"', t)
        self.assertIn("Chưa tự động hoá", t)
        self.assertEqual(t.count("tc.automated === 'pending'"), 2)  # Run tất cả + Run nhóm


class FreezeRegressionRouteTest(unittest.IsolatedAsyncioTestCase):
    async def test_runs_handler_and_records_history(self):
        result = {"status": "pass", "actual": "✅ x: 1", "checks": [{"ok": True}],
                  "started_at": "2026-10-04T10:00:00", "duration_s": 3.2}
        with patch.dict(webapp.rfsvc.HANDLERS, {"TC-FB-001": _noop}, clear=True), \
             patch.object(webapp.rfsvc, "run_case", AsyncMock(return_value=result)), \
             patch.object(webapp.runsvc, "record") as record:
            body = await webapp.freeze_balance_regression_run("TC-FB-001", user="qe")
        self.assertEqual(body["steps"]["run"], {"status": "pass", "actual": "✅ x: 1"})
        record.assert_called_once_with("freeze-balance", "TC-FB-001", "2026-10-04T10:00:00",
                                       3.2, "pass", "✅ x: 1", "qe")

    async def test_404_for_case_without_handler_or_not_approved(self):
        with patch.dict(webapp.rfsvc.HANDLERS, {"TC-FB-018": _noop}, clear=True):
            for tc_id in ("TC-FB-002", "TC-FB-018"):
                with self.assertRaises(webapp.HTTPException) as cm:
                    await webapp.freeze_balance_regression_run(tc_id, user="qe")
                self.assertEqual(cm.exception.status_code, 404)
```

Sửa `test_freeze_money_recovery_test_data_override_route.py`: trong class `DisplayResolutionTest`, thêm `setUp`/`tearDown` để TC-01/TC-02 cũ còn hiển thị (chúng chỉ bị ẩn khi TC-FB thay thế đã có handler):

```python
    def setUp(self):
        self._handlers = patch.dict(webapp.rfsvc.HANDLERS, {}, clear=True)
        self._handlers.start()

    def tearDown(self):
        self._handlers.stop()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m unittest apps/ce_workflow_agent/test_freeze_regression.py -v`
Expected: FAIL với `AttributeError: module 'app' has no attribute 'rfsvc'`

- [ ] **Step 3: Write implementation — app.py**

Thêm import cạnh các import service (sau `import service_test_design as tdsvc`):

```python
import regression_freeze as rfsvc
import service_regression_runs as runsvc
```

Ngay trước `def _grouped_regression_cases(slug: str) -> list:` thêm:

```python
# TC cũ của Phong toả (viết tay trong REGRESSION_CASES) → các TC-FB thay thế (cột "Đã có" của
# file test design). TC cũ chỉ còn hiển thị khi CHƯA mọi TC-FB thay thế có handler, để không mất
# automation đang chạy được trong lúc chuyển dần qua 4 đợt.
FREEZE_LEGACY_REPLACED_BY = {
    "TC-01": ["TC-FB-001", "TC-FB-028"],
    "TC-02": ["TC-FB-006"],
    "TC-03": ["TC-FB-056", "TC-FB-065"],
    "TC-04": ["TC-FB-037"],
    "TC-05": ["TC-FB-070", "TC-FB-079"],
}
FREEZE_LEGACY_GROUP = "Regression cũ (chờ chuyển sang TC-FB)"


def _format_last_run(run):
    if not run:
        return None
    when = datetime.fromisoformat(run["started_at"]).strftime("%d/%m/%Y %H:%M")
    return f"{when} · {run['status'].upper()} · {run['duration_s']}s"


def _freeze_test_design_cases():
    """Case TC-FB của tab Regression, dựng từ các dòng "Đã duyệt" trong file test design (nguồn
    duy nhất của nội dung case) + kết quả lần chạy gần nhất trong service_regression_runs."""
    path = _test_design_file("freeze-balance")
    if path is None:
        return []
    last = runsvc.latest("freeze-balance")
    cases = []
    for r in tdsvc.approved_testcases(path):
        run = last.get(r["id"])
        cases.append({
            "id": r["id"],
            "summary": r["title"],
            "test_data": [
                {"label": "Dữ liệu & tiền điều kiện", "value": r["data"]},
                {"label": "Ưu tiên", "value": r["priority"]},
            ],
            "test_steps": [{
                "step": r["steps"], "expected": r["expected"], "key": "run",
                "actual": run["summary"] if run else "",
                "status": run["status"] if run else "pending",
            }],
            "automated": "single" if r["id"] in rfsvc.HANDLERS else "pending",
            "group": " · ".join(x for x in (r["scenario"], r["scenario_name"]) if x),
            "group_key": re.sub(r"[^a-z0-9]+", "-", r["scenario"].lower()).strip("-"),
            "last_run": _format_last_run(run),
            "staleness": None,
        })
    return cases
```

Tách phần thân nhánh `else` hiện tại của `_grouped_regression_cases` thành hàm dùng chung (giữ nguyên comment thứ tự resolver/override đang có), đặt ngay sau `_freeze_test_design_cases`:

```python
def _resolved_flat_cases(slug, cases):
    resolvers = _TESTDATA_RESOLVERS_BY_SLUG.get(slug)
    if resolvers:
        cases = [_with_real_test_data_values(tc, resolvers) for tc in cases]
    if slug in TC_OVERRIDE_FIELDS_BY_SLUG:
        # Resolvers run first, overrides second — (giữ nguyên đoạn comment hiện có ở đây)
        overrides = tdovsvc.list_overrides(slug)
        cases = [_with_current_test_data(slug, tc, overrides) for tc in cases]
    return cases
```

Trong `_grouped_regression_cases`, ngay sau dòng `cases = REGRESSION_CASES.get(slug, [])` chèn nhánh freeze, và thay nhánh `else` bằng lời gọi hàm mới:

```python
    if slug == "freeze-balance":
        handled = set(rfsvc.HANDLERS)
        legacy = [tc for tc in cases
                  if not set(FREEZE_LEGACY_REPLACED_BY.get(tc["id"], [tc["id"]])) <= handled]
        legacy = [{**tc, "group": FREEZE_LEGACY_GROUP, "group_key": "legacy",
                   "staleness": _regression_case_staleness(tc)}
                  for tc in _resolved_flat_cases(slug, legacy)]
        return _freeze_test_design_cases() + legacy
```

```python
    else:
        return [{**tc, "staleness": _regression_case_staleness(tc)}
                for tc in _resolved_flat_cases(slug, cases)]
```

Route: thêm hàm trước `@app.post("/features/freeze-balance/regression/{tc_id}/run")` và dòng dispatch đầu tiên trong `freeze_balance_regression_run` (trước `_require_test_user_id()`, vì TC-FB tự tạo user):

```python
async def _run_freeze_test_design_case(tc_id, user):
    path = _test_design_file("freeze-balance")
    approved = {r["id"] for r in tdsvc.approved_testcases(path)} if path else set()
    if tc_id not in approved or tc_id not in rfsvc.HANDLERS:
        raise HTTPException(status_code=404, detail=f"{tc_id} chưa được duyệt hoặc chưa tự động hoá")
    result = await rfsvc.run_case(tc_id)
    await asyncio.to_thread(
        runsvc.record, "freeze-balance", tc_id, result["started_at"], result["duration_s"],
        result["status"], result["actual"], user,
    )
    return {"checks": result["checks"], "duration_s": result["duration_s"],
            "steps": {"run": {"status": result["status"], "actual": result["actual"]}}}
```

```python
async def freeze_balance_regression_run(tc_id: str, user: str = Depends(require_login)):
    if tc_id.startswith("TC-FB-"):
        return await _run_freeze_test_design_case(tc_id, user)
    test_user_id = _require_test_user_id()
```

- [ ] **Step 4: Write implementation — feature_detail.html**

Trong card case, thêm nhánh trước `{% else %}` của khối nút (sau nhánh `{% elif tc.automated == "single" %} ... ▶ Run</button>`):

```html
      {% elif tc.automated == "pending" %}
      <span class="muted" style="font-size:12px; white-space:nowrap">Chưa tự động hoá</span>
```

Dòng "Lần chạy gần nhất":

```html
    <div class="muted" style="font-size:11px; margin-top:4px; text-align:right">Lần chạy gần nhất: <span id="tc-lastrun-{{ tc.id }}">{{ tc.last_run or 'Chưa chạy lần nào' }}</span></div>
```

Ô Thực tế giữ xuống dòng giữa các kiểm tra — thêm vào khối `<style>` của template:

```css
  .tc-step-actual { white-space: pre-line; }
```

Trong vòng `for` của cả `runAllTestCases()` và `runGroupTestCases()`, dòng đầu tiên sau `if (loadingHandle?.signal?.aborted) break;`:

```js
        if (tc.automated === 'pending') continue;
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
Expected: PASS toàn bộ (gồm `DisplayResolutionTest` cũ và các test mới)

- [ ] **Step 6: Restart server và kiểm tra UI**

Restart uvicorn, đăng nhập, mở `/features/freeze-balance?tab=regression`. Kiểm tra: 58 case TC-FB theo nhóm scenario, mọi case hiện "Chưa tự động hoá" (chưa có handler), nhóm "Regression cũ" có đủ TC-01..05, server log không có traceback.

- [ ] **Step 7: Commit** (chỉ khi người dùng đồng ý commit)

```bash
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/templates/feature_detail.html apps/ce_workflow_agent/test_freeze_regression.py apps/ce_workflow_agent/test_freeze_money_recovery_test_data_override_route.py
git commit -m "feat: freeze regression tab built from approved test design cases"
```

---

### Task 6: Thao tác UI dùng chung `freeze_form.py` + dò DOM sống (chỉ đọc)

**Files:**
- Create: `apps/ce_workflow_agent/freeze_form.py`
- Create (scratchpad, không vào repo): `probe_freeze_form.py`

**Interfaces:**
- Consumes: `browser_freeze._ensure_logged_in(page)`, `browser_userquery.search_profile(user_id) -> {"fields": dict}`.
- Produces (mọi hàm `async` trừ khi ghi khác):
  - Hằng: `POSITIVE = "Chỉ phong toả số dư ví"`, `NEGATIVE = "Phong toả âm"`, `DEFAULT_CATEGORY = ("Lỗi phát sinh nội bộ", "FA", "Refund nhầm giao dịch")`, `CREATE_CALL_MARK = "ticket:create"`.
  - Form: `open_create_form(page)`, `close_form(page)`, `modal_title(page) -> str`, `fill_user(page, user_id) -> {"balance": str, "zas_id": str}`, `balance_text(page) -> str`, `control_value(page, field) -> str`, `is_locked(page, field) -> bool`, `set_amount(page, value)`, `amount_value(page) -> str`, `type_into(page, field, text) -> list[str]` (giá trị ô sau mỗi phím), `blur(page)`, `set_days(page, value)`, `days_value(page) -> str`, `set_description(page, text)`, `field_error(page, field) -> str`, `blockade_value(page) -> str`, `dropdown_options(page, field) -> list[str]`, `select_text(page, field, text)`, `select_category(page, type_, department=None, reason=None)`, `selected_text(page, field) -> str`, `placeholder_text(page, field) -> str`, `zms_checkboxes(page) -> list[tuple[str, bool]]`, `required_labels(page) -> list[str]`, `modal_buttons(page) -> list[str]`.
  - Gửi: `submit(page, clicks=1, wait_ms=4000) -> {"posts": list, "notices": list[str], "button_busy": bool}`; hàm thường `create_calls(result) -> list`, `request_id_of(post) -> str | None`, `error_dto_of(post)`.
  - Chứng từ: `upload(page, paths) -> {"count": int, "messages": list[str]}`, `upload_count(page) -> int`.
  - Danh sách/chi tiết: `find_row(page, request_id, user_id) -> dict[str, str]`, `open_detail(page, request_id, user_id) -> dict[str, str]`, `download_attachment(page, file_name) -> tuple[str, bytes]`.
  - Số dư: `account_balances(user_id) -> dict[str, int]`; hàm thường `money(text) -> int | None`, `pick(balances, *needles) -> int | None`, `parse_cs_time(text) -> datetime | None`, `is_blank(text) -> bool`.

Field key dùng chung cho mọi hàm có tham số `field`: `"userId"`, `"zasId"`, `"balance"`, `"amount"`, `"freezePeriod"`, `"blockadeType"`, `"type"`, `"department"`, `"reason"`, `"description"`, `"attachments"`.

- [ ] **Step 1: Viết `freeze_form.py`**

```python
"""Thao tác Playwright dùng chung trên màn "Đóng băng số dư" cho regression TC-FB
(regression_freeze.py). Tái dùng selector đã verify trong browser_freeze.py (field id
userId/zasId/freezePeriod/blockadeType/type/department/reason/description, placeholder Số tiền,
panel dropdown loại trừ `-hidden`, nút "Tạo" exact, ô tìm `advanced_search_searchInput`), không
sửa các hàm cũ ở đó. Selector mới (lỗi dưới field, thông báo, chứng từ, chi tiết ticket) verify
sống ở Task 6 của plan Đợt 1 — xem phần "Verify" trong spec."""

import asyncio
import re
import unicodedata
from datetime import datetime

import browser_freeze as bfsvc
import browser_userquery as buqsvc

POSITIVE = "Chỉ phong toả số dư ví"
NEGATIVE = "Phong toả âm"
DEFAULT_CATEGORY = ("Lỗi phát sinh nội bộ", "FA", "Refund nhầm giao dịch")
CREATE_CALL_MARK = "ticket:create"
API_MARK = "freeze-balance"
MODAL = ".ant-modal-wrap:not([style*='display: none']) .ant-modal"
OPEN_DROPDOWN = ".ant-select-dropdown:not(.ant-select-dropdown-hidden)"
NOTICE = ".ant-notification-notice, .ant-message-notice"
FIELDS = {
    "userId": '[id="userId"]',
    "zasId": '[id="zasId"]',
    "amount": 'input[placeholder="Nhập số tiền đóng băng"]',
    "freezePeriod": '[id="freezePeriod"]',
    "blockadeType": '[id="blockadeType"]',
    "type": '[id="type"]',
    "department": '[id="department"]',
    "reason": '[id="reason"]',
    "description": '[id="description"]',
}
LABELS = {"balance": "Số dư ví", "attachments": "Chứng từ"}


def modal(page):
    return page.locator(MODAL).last


def form_item(page, field):
    if field in LABELS:
        label = page.locator(f'label:text-is("{LABELS[field]}")')
        return modal(page).locator(".ant-form-item").filter(has=label).first
    return modal(page).locator(".ant-form-item").filter(has=page.locator(FIELDS[field])).first


def control(page, field):
    if field in LABELS:
        return form_item(page, field).locator("input").first
    return modal(page).locator(FIELDS[field]).first


async def open_create_form(page):
    await bfsvc._ensure_logged_in(page)
    await page.get_by_role("button", name="Tạo yêu cầu").click()
    await control(page, "userId").wait_for(state="visible", timeout=10000)


async def close_form(page):
    if await page.locator(MODAL).count() == 0:
        return
    try:
        await modal(page).locator(".ant-modal-close").click(timeout=3000)
        await page.locator(MODAL).first.wait_for(state="hidden", timeout=5000)
    except Exception:
        await page.keyboard.press("Escape")


async def modal_title(page):
    return (await modal(page).locator(".ant-modal-title").inner_text()).strip()


async def control_value(page, field):
    return (await control(page, field).input_value()).strip()


async def balance_text(page):
    return await control_value(page, "balance")


async def is_locked(page, field):
    c = control(page, field)
    return await c.is_disabled() or (await c.get_attribute("readonly")) is not None


async def blur(page):
    await page.keyboard.press("Tab")
    await page.wait_for_timeout(400)


async def fill_user(page, user_id):
    await control(page, "userId").fill(str(user_id))
    await blur(page)
    await page.wait_for_timeout(1600)  # tool tự gọi API lấy Số dư ví/ZasID
    return {"balance": await balance_text(page), "zas_id": await control_value(page, "zasId")}


async def set_amount(page, value):
    c = control(page, "amount")
    await c.fill("")
    await c.fill(str(value))
    await blur(page)


async def amount_value(page):
    return await control_value(page, "amount")


async def type_into(page, field, text):
    """Gõ từng phím như người dùng (không dùng fill) — trả về giá trị ô sau mỗi phím để biết ký
    tự nào bị FE chặn. text rỗng = chỉ xoá trắng ô."""
    c = control(page, field)
    await c.click()
    await c.select_text()
    await page.keyboard.press("Backspace")
    seen = []
    for ch in text:
        await page.keyboard.type(ch)
        seen.append(await c.input_value())
    return seen


async def set_days(page, value):
    await type_into(page, "freezePeriod", str(value))
    await blur(page)


async def days_value(page):
    return await control_value(page, "freezePeriod")


async def set_description(page, text):
    await control(page, "description").fill(text)


async def field_error(page, field):
    texts = await form_item(page, field).locator(".ant-form-item-explain-error").all_inner_texts()
    return " ".join(t.strip() for t in texts if t.strip())


async def blockade_value(page):
    return await selected_text(page, "blockadeType")


async def selected_text(page, field):
    item = form_item(page, field).locator(".ant-select-selection-item")
    # antd giữ span giá trị cũ khi đổi giá trị — span đầu tiên là giá trị hiện tại (browser_freeze).
    return (await item.first.inner_text()).strip() if await item.count() else ""


async def placeholder_text(page, field):
    ph = form_item(page, field).locator(".ant-select-selection-placeholder")
    return (await ph.first.inner_text()).strip() if await ph.count() else ""


async def dropdown_options(page, field):
    await control(page, field).click(force=True)
    await page.wait_for_timeout(500)
    texts = await page.locator(f"{OPEN_DROPDOWN} .ant-select-item-option-content").all_inner_texts()
    await page.keyboard.press("Escape")
    await page.wait_for_timeout(200)
    return [t.strip() for t in texts]


async def select_text(page, field, text):
    await control(page, field).click(force=True)
    option = page.locator(f"{OPEN_DROPDOWN} .ant-select-item-option-content").filter(
        has_text=re.compile("^" + re.escape(text) + "$"))
    await option.first.wait_for(state="visible", timeout=10000)
    await option.first.click(force=True)
    await page.wait_for_timeout(300)


async def select_category(page, type_, department=None, reason=None):
    for field, text in (("type", type_), ("department", department), ("reason", reason)):
        if text is None:
            return
        await select_text(page, field, text)


async def zms_checkboxes(page):
    boxes = modal(page).locator(".ant-checkbox-wrapper")
    out = []
    for i in range(await boxes.count()):
        box = boxes.nth(i)
        out.append(((await box.inner_text()).strip(),
                    await box.locator(".ant-checkbox-checked").count() > 0))
    return out


async def required_labels(page):
    texts = await modal(page).locator("label.ant-form-item-required").all_inner_texts()
    return [t.strip() for t in texts]


async def modal_buttons(page):
    texts = await modal(page).locator(".ant-modal-footer button").all_inner_texts()
    return [re.sub(r"\s+", "", t) for t in texts]


async def notices(page):
    return [t.strip() for t in await page.locator(NOTICE).all_inner_texts() if t.strip()]


async def submit(page, clicks=1, wait_ms=4000):
    """Bấm "Tạo" `clicks` lần liên tiếp, ghi mọi response POST của API phong toả và mọi thông báo
    hiện ra trong `wait_ms` (thông báo antd tự tắt sau vài giây nên đọc dồn theo từng nhịp)."""
    posts, tasks = [], []

    async def grab(resp):
        try:
            body = await resp.json()
        except Exception:
            body = None
        posts.append({"url": resp.url, "status": resp.status, "body": body})

    def on_response(resp):
        if API_MARK in resp.url and resp.request.method == "POST":
            tasks.append(asyncio.ensure_future(grab(resp)))

    page.on("response", on_response)
    seen, busy = [], False
    try:
        btn = modal(page).get_by_role("button", name="Tạo", exact=True)
        for i in range(clicks):
            try:
                await btn.click(force=True, no_wait_after=True, timeout=3000)
            except Exception:
                break  # modal đã đóng sau lần bấm trước
            if i == 0:
                try:
                    cls = await btn.get_attribute("class", timeout=500) or ""
                    busy = "ant-btn-loading" in cls or await btn.is_disabled(timeout=500)
                except Exception:
                    busy = True  # nút đã biến mất ngay: không thể bấm lại
        for _ in range(max(1, wait_ms // 500)):
            for n in await notices(page):
                if n not in seen:
                    seen.append(n)
            await page.wait_for_timeout(500)
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
    finally:
        page.remove_listener("response", on_response)
    return {"posts": posts, "notices": seen, "button_busy": busy}


def create_calls(result):
    return [p for p in result["posts"] if CREATE_CALL_MARK in p["url"]]


def _data(post):
    body = post.get("body") or {}
    return body.get("data", body) or {}


def request_id_of(post):
    return (_data(post).get("blockade_dto") or {}).get("request_id")


def error_dto_of(post):
    return _data(post).get("error_dto")


async def upload_count(page):
    return await modal(page).locator(".ant-upload-list-item").count()


async def upload(page, paths):
    before = await notices(page)
    await modal(page).locator("input[type=file]").first.set_input_files([str(p) for p in paths])
    await page.wait_for_timeout(1500)
    messages = [n for n in await notices(page) if n not in before]
    err = await field_error(page, "attachments")
    if err:
        messages.append(err)
    return {"count": await upload_count(page), "messages": messages}


async def _search_user(page, user_id):
    await bfsvc._ensure_logged_in(page)
    await page.locator('[id="advanced_search_searchInput"]').fill(str(user_id))
    async with page.expect_response(
        lambda r: "freeze-balance/tickets:read" in r.url and r.request.method == "GET", timeout=20000,
    ):
        await page.get_by_role("button", name="Tìm kiếm", exact=True).click()
    await page.wait_for_timeout(500)


async def find_row(page, request_id, user_id):
    """Đọc 1 dòng danh sách theo Request ID (tìm theo UserID trước — user test mới chỉ có vài
    dòng nên luôn nằm ở trang 1). Trả về {tên cột: text ô}."""
    for _ in range(3):
        await _search_user(page, user_id)
        row = page.locator(".ant-table-row", has_text=str(request_id)).first
        if await row.count():
            header = [t.strip() for t in await page.locator(".ant-table-thead th").all_inner_texts()]
            cells = [t.strip() for t in await row.locator("td").all_inner_texts()]
            return dict(zip(header, cells))
        await page.wait_for_timeout(2000)
    raise LookupError(f"Không thấy dòng Request ID {request_id} khi tìm UserID {user_id}")


async def open_detail(page, request_id, user_id):
    """Bấm "Xem chi tiết" của dòng, đọc mọi cặp nhãn/giá trị trong khung chi tiết (antd
    Descriptions đọc theo từng container như browser_userquery; form item đọc label + phần
    control)."""
    await find_row(page, request_id, user_id)
    row = page.locator(".ant-table-row", has_text=str(request_id)).first
    await row.get_by_text("Xem chi tiết", exact=True).click()
    await page.wait_for_timeout(1500)
    fields = {}
    containers = page.locator(".ant-descriptions-item-container:visible")
    for i in range(await containers.count()):
        c = containers.nth(i)
        if await c.locator(".ant-descriptions-item-label").count():
            fields[(await c.locator(".ant-descriptions-item-label").inner_text()).strip()] = (
                await c.locator(".ant-descriptions-item-content").inner_text()).strip()
    items = page.locator(".ant-modal .ant-form-item:visible, .ant-drawer .ant-form-item:visible")
    for i in range(await items.count()):
        it = items.nth(i)
        if await it.locator("label").count():
            label = (await it.locator("label").first.inner_text()).strip()
            fields.setdefault(label, (await it.locator(".ant-form-item-control").inner_text()).strip())
    return fields


async def download_attachment(page, file_name):
    async with page.expect_download() as info:
        await page.get_by_text(file_name, exact=True).first.click()
    download = await info.value
    path = await download.path()
    with open(path, "rb") as f:
        return download.suggested_filename, f.read()


def money(text):
    digits = re.sub(r"[^\d-]", "", text or "")
    return int(digits) if digits not in ("", "-") else None


def _norm(text):
    return unicodedata.normalize("NFC", text).casefold().replace("tỏa", "toả")


def pick(balances, *needles):
    for needle in needles:
        for key, value in balances.items():
            if _norm(needle) in _norm(key):
                return value
    return None


async def account_balances(user_id):
    """Số dư trên màn Thông tin tài khoản (card "Thông tin khách hàng") — mọi field bắt đầu
    bằng "Số dư", đổi sang số nguyên VND."""
    result = await buqsvc.search_profile(str(user_id))
    fields = result.get("fields") or {}
    return {k: money(v) for k, v in fields.items() if _norm(k).startswith(_norm("Số dư"))}


def parse_cs_time(text):
    try:
        return datetime.strptime((text or "").strip(), "%H:%M:%S - %d/%m/%Y")
    except ValueError:
        return None


def is_blank(text):
    return (text or "").strip() in ("", "-", "—", "Không có")
```

- [ ] **Step 2: Compile**

Run: `.venv/bin/python -m compileall -q apps/ce_workflow_agent/freeze_form.py`
Expected: không lỗi

- [ ] **Step 3: Dò DOM sống, chỉ đọc**

Người dùng đăng nhập SSO trong cửa sổ Chromium nếu được hỏi. Script probe (scratchpad) chạy các hàm trên với **UserID không tồn tại 999999999999999** và một user test vừa tạo bằng `freeze_fixture.fixture.fresh_user()`, **không bấm "Tạo" với dữ liệu hợp lệ**:

```python
import asyncio, json, sys
sys.path.insert(0, "apps/ce_workflow_agent")
import browser_freeze as bfsvc, freeze_form as ff, freeze_fixture as ffix

async def main():
    await bfsvc._session.ensure_ready()
    page = bfsvc._session.page
    out = {}
    user_id = ffix.fixture.fresh_user(100_000)
    await ff.open_create_form(page)
    out["title"] = await ff.modal_title(page)
    out["defaults"] = {"amount": await ff.amount_value(page), "days": await ff.days_value(page),
                       "balance": await ff.balance_text(page), "zas": await ff.control_value(page, "zasId")}
    out["locked"] = [await ff.is_locked(page, "balance"), await ff.is_locked(page, "zasId")]
    out["blockade_opts_empty_user"] = await ff.dropdown_options(page, "blockadeType")
    out["placeholders"] = [await ff.placeholder_text(page, f) for f in ("type", "department", "reason")]
    out["zms"] = await ff.zms_checkboxes(page)
    out["required"] = await ff.required_labels(page)
    out["buttons"] = await ff.modal_buttons(page)
    out["type_opts"] = await ff.dropdown_options(page, "type")
    out["user"] = await ff.fill_user(page, user_id)
    out["blockade_after_user"] = [await ff.blockade_value(page), await ff.dropdown_options(page, "blockadeType")]
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    await ff.set_amount(page, 0)
    out["submit_amount_0"] = await ff.submit(page)      # bị chặn ở FE, không tạo ticket
    out["amount_error"] = await ff.field_error(page, "amount")
    out["upload_gif"] = await ff.upload(page, [ffix.invalid_files()[2]])
    await ff.close_form(page)
    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))

asyncio.run(main())
```

Nếu `submit_amount_0` lại tạo được ticket (bug sản phẩm), ghi Request ID vào spec — ticket nằm trên user test vừa tạo nên không ảnh hưởng dữ liệu thật.

Mở thêm "Xem chi tiết" của **một ticket có sẵn trên user test cũ** (ví dụ từ lần chạy TC-01 cũ) bằng `ff.open_detail(...)` để thấy tên nhãn chi tiết (Ngày tạo, Thời hạn phong toả, Chứng từ đính kèm, Mô tả) và dạng khung (modal, drawer hay tab mới); đọc tên cột ở `ff.find_row(...)`.

- [ ] **Step 4: Sửa selector theo kết quả dò**

Với từng giá trị ra rỗng hoặc sai so với ảnh chụp màn hình, sửa đúng hằng/hàm liên quan trong `freeze_form.py` (vd `MODAL`, `NOTICE`, `LABELS`, cách đọc chi tiết nếu mở tab mới, `CREATE_CALL_MARK` theo URL thật trong `submit_amount_0["posts"]`). Ghi lại tên cột danh sách và tên nhãn chi tiết thật vào mục "Verify Đợt 1" trong spec — các handler ở Task 7–9 dùng đúng các tên này; nếu khác tên dự kiến (`Số tiền yêu cầu`, `Số tiền phong toả`, `Loại phong toả`, `Trạng thái`, `Tác vụ`, `Mô tả chi tiết`, `Ngày tạo`, `Thời hạn phong toả`, `Chứng từ đính kèm`, `Mô tả`), đổi hằng `COL`/`DETAIL` ở đầu phần handler (Task 7) cho khớp.

- [ ] **Step 5: Commit** (chỉ khi người dùng đồng ý commit)

```bash
git add apps/ce_workflow_agent/freeze_form.py
git commit -m "feat: shared freeze balance form helpers verified against live CS Tool"
```

---

### Task 7: Handler form mặc định và validate không tạo ticket

Case: TC-FB-002, 008, 010, 012, 013, 014, 015, 016, 019, 020, 024, 025, 026, 027.

**Files:**
- Modify: `apps/ce_workflow_agent/regression_freeze.py` (thêm cuối file)
- Test: `apps/ce_workflow_agent/test_freeze_regression.py`

**Interfaces:**
- Consumes: mọi hàm `freeze_form` ở Task 6; `tdsvc.category_tree`; `Ctx` ở Task 4.
- Produces: `COL`, `DETAIL` (tên cột/nhãn), `TEST_DESIGN_FILE`, helper `_form_for(ctx, user_id) -> dict`, `_expect_blocked(ctx, user_id, result, field, field_name, expected_error=None)`, `_expect_created(ctx, user_id, result) -> str`, `_check_row(ctx, row, column, expected, as_money=False)`.

- [ ] **Step 1: Write the failing test**

```python
class HandlerRegistryTest(unittest.TestCase):
    def test_every_handler_is_an_approved_case(self):
        approved = {c["id"] for c in tdsvc.approved_testcases(FREEZE_TD)}
        self.assertTrue(set(rf.HANDLERS) <= approved, set(rf.HANDLERS) - approved)

    def test_validation_handlers_registered(self):
        for n in (2, 8, 10, 12, 13, 14, 15, 16, 19, 20, 24, 25, 26, 27):
            self.assertIn(f"TC-FB-{n:03d}", rf.HANDLERS)


class ExpectBlockedTest(unittest.IsolatedAsyncioTestCase):
    async def test_created_ticket_marks_user_dirty_and_fails(self):
        ctx = rf.Ctx(MagicMock(), MagicMock(), "TC-FB-016")
        result = {"posts": [{"url": "x/ticket:create", "status": 200,
                             "body": {"blockade_dto": {"request_id": "R1"}}}], "notices": []}
        with patch.object(rf.ff, "field_error", AsyncMock(return_value="Số tiền phải lớn hơn 0")):
            await rf._expect_blocked(ctx, "U1", result, "amount", "Số tiền", "Số tiền phải lớn hơn 0")
        ctx.fixture.mark_dirty.assert_called_once_with("U1")
        self.assertEqual([c["ok"] for c in ctx.checks], [False, True])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m unittest apps/ce_workflow_agent/test_freeze_regression.py -v`
Expected: FAIL (`HandlerRegistryTest.test_validation_handlers_registered`: `'TC-FB-002' not found`)

- [ ] **Step 3: Write implementation**

Thêm vào `regression_freeze.py` (import đầu file thêm `import freeze_form as ff`, `import service_test_design as tdsvc`, `from datetime import timedelta`):

```python
TEST_DESIGN_FILE = Path(__file__).resolve().parent / "docs" / "features" / "test_design" / "freeze_balance.md"
# Tên cột danh sách và nhãn trang chi tiết — đối chiếu với kết quả dò DOM ở Task 6.
COL = {"requested": "Số tiền yêu cầu", "frozen": "Số tiền phong toả", "type": "Loại phong toả",
       "status": "Trạng thái", "actions": "Tác vụ", "description": "Mô tả chi tiết"}
DETAIL = {"created": "Ngày tạo", "expiry": "Thời hạn phong toả",
          "attachments": "Chứng từ đính kèm", "description": "Mô tả"}
FAILED_NOTICE = "Tạo ticket thất bại"
UNKNOWN_USER = "999999999999999"


async def _form_for(ctx, user_id):
    await ff.open_create_form(ctx.page)
    info = await ff.fill_user(ctx.page, user_id)
    if not info["zas_id"]:
        raise CaseAbort(f"UserID {user_id} không có ZasID trên form — dữ liệu test chưa đúng")
    return info


def _request_ids(result):
    return [rid for rid in (ff.request_id_of(p) for p in ff.create_calls(result)) if rid]


async def _expect_blocked(ctx, user_id, result, field, field_name, expected_error=None):
    rids = _request_ids(result)
    if rids and user_id:
        ctx.fixture.mark_dirty(user_id)
    ctx.check("Không tạo ticket", "không có Request ID mới", ", ".join(rids) or "không tạo",
              ok=not rids)
    err = await ff.field_error(ctx.page, field)
    if expected_error:
        ctx.check(f"Lỗi dưới {field_name}", expected_error, err or "(không có lỗi)")
    else:
        ctx.check(f"Có lỗi dưới {field_name}", "có thông báo lỗi", err or "(không có lỗi)", ok=bool(err))


def _check_failed_notice(ctx, result):
    shown = " | ".join(result["notices"]) or "(không có thông báo)"
    ctx.check("Popup góc phải báo lỗi", f"Lỗi - {FAILED_NOTICE}", shown,
              ok=any(FAILED_NOTICE in n for n in result["notices"]))


def _check_no_create_call(ctx, result):
    calls = ff.create_calls(result)
    ctx.check("Không gọi ticket:create", "0 lần gọi", f"{len(calls)} lần gọi", ok=not calls)


@handler("TC-FB-002")
async def tc_002(ctx):
    page = ctx.page
    await ff.open_create_form(page)
    ctx.check("Tiêu đề form", "Tạo yêu cầu phong toả số dư ví", await ff.modal_title(page))
    ctx.check("Số tiền mặc định", "1,000", await ff.amount_value(page))
    ctx.check("Số ngày mặc định", "30", await ff.days_value(page))
    ctx.check("Số dư ví", "0", await ff.balance_text(page))
    ctx.check("ZasID", "", await ff.control_value(page, "zasId"))
    locked = [await ff.is_locked(page, "balance"), await ff.is_locked(page, "zasId")]
    ctx.check("Số dư ví và ZasID bị khoá", "khoá cả 2", locked, ok=all(locked))
    ctx.check("Option Loại phong toả khi số dư 0", [ff.NEGATIVE], await ff.dropdown_options(page, "blockadeType"))
    for field, name in (("type", "Loại yêu cầu"), ("department", "Nguồn tiếp nhận"), ("reason", "Lý do")):
        ph = await ff.placeholder_text(page, field)
        ctx.check(f"Placeholder {name}", "- Chọn ... -", ph or "(trống)",
                  ok=ph.startswith("- Chọn") and ph.endswith("-"))
    boxes = await ff.zms_checkboxes(page)
    ctx.check("2 checkbox ZMS đều tick", "2 ô, đều tick", boxes,
              ok=len(boxes) == 2 and all(checked for _, checked in boxes))
    want = ["UserID", "ZasID", "Loại phong toả", "Loại yêu cầu", "Nguồn tiếp nhận", "Lý do"]
    got = await ff.required_labels(page)
    ctx.check("Dấu bắt buộc", ", ".join(want), ", ".join(got), ok=all(w in got for w in want))
    buttons = await ff.modal_buttons(page)
    ctx.check("Nút Huỷ và Tạo", "Huỷ, Tạo", ", ".join(buttons),
              ok="Tạo" in buttons and any(b in ("Huỷ", "Hủy") for b in buttons))
    await ff.close_form(page)


@handler("TC-FB-008")
async def tc_008(ctx):
    page = ctx.page
    user_id = await ctx.shared_user()
    info = await _form_for(ctx, user_id)
    x = ff.money(info["balance"])
    if not x:
        raise CaseAbort(f"Số dư ví đọc được không hợp lệ: {info['balance']!r}")
    await ff.set_amount(page, x + 1000)
    ctx.check(f"Số tiền {x + 1000:,} (lớn hơn số dư) → Loại phong toả", ff.NEGATIVE, await ff.blockade_value(page))
    await ff.set_amount(page, 1000)
    opts = await ff.dropdown_options(page, "blockadeType")
    ctx.check("Sửa về 1,000 → dropdown có lại 2 option", 2, len(opts))
    ctx.check("Sửa về 1,000 → giá trị tự về", ff.POSITIVE, await ff.blockade_value(page))
    await ff.close_form(page)


@handler("TC-FB-010")
async def tc_010(ctx):
    page = ctx.page
    await ff.open_create_form(page)
    info = await ff.fill_user(page, UNKNOWN_USER)
    err = await ff.field_error(page, "userId")
    ctx.check("Thông báo dưới UserID (BUG-FB-05 nếu trống)", "UserID không chính xác", err or "(không có)")
    ctx.check("Số dư ví", "0", info["balance"], ok=ff.money(info["balance"]) in (0, None))
    ctx.check("ZasID", "", info["zas_id"])
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    result = await ff.submit(page)
    zas_err = await ff.field_error(page, "zasId")
    ctx.check("Bấm Tạo bị chặn tại ZasID", "có lỗi dưới ZasID", zas_err or "(không có lỗi)", ok=bool(zas_err))
    _check_no_create_call(ctx, result)
    _check_failed_notice(ctx, result)
    await ff.close_form(page)


@handler("TC-FB-012")
async def tc_012(ctx):
    page = ctx.page
    await ff.open_create_form(page)
    await ff.type_into(page, "userId", "1")
    await ff.type_into(page, "userId", "")
    await ff.blur(page)
    ctx.check("Thông báo dưới UserID", "Vui lòng nhập UserID", await ff.field_error(page, "userId") or "(không có)")
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    result = await ff.submit(page)
    _check_no_create_call(ctx, result)
    _check_failed_notice(ctx, result)
    await ff.close_form(page)


@handler("TC-FB-013")
async def tc_013(ctx):
    page = ctx.page
    await ff.open_create_form(page)
    seen = await ff.type_into(page, "amount", "abc")
    ctx.check("Ô không nhận chữ khi gõ", "không xuất hiện chữ", seen,
              ok=not any(re.search(r"[A-Za-z]", s) for s in seen))
    await ff.blur(page)
    ctx.check("Giá trị sau khi rời ô", "0", await ff.amount_value(page))
    await ff.close_form(page)


@handler("TC-FB-014")
async def tc_014(ctx):
    page = ctx.page
    await ff.open_create_form(page)
    seen = await ff.type_into(page, "amount", "1000.5")
    ctx.check('Ô không nhận dấu "." khi gõ', 'không có "."', seen, ok=not any("." in s for s in seen))
    await ff.blur(page)
    value = await ff.amount_value(page)
    ctx.check("Giá trị sau khi rời ô (BUG-FB-01 nếu ra 10,005)", "1,000", value, ok=ff.money(value) == 1000)
    await ff.close_form(page)


@handler("TC-FB-015")
async def tc_015(ctx):
    page = ctx.page
    user_id = await ctx.shared_user()
    await _form_for(ctx, user_id)
    seen = await ff.type_into(page, "amount", "-1000")
    ctx.check('Ô không nhận dấu "-" khi gõ (BUG-FB-02 nếu nhận rồi tự bỏ)', 'không có "-"', seen,
              ok=not any("-" in s for s in seen))
    await ff.blur(page)
    ctx.note(f"Giá trị sau khi rời ô: {await ff.amount_value(page)}. Bước 3 (bấm Tạo) không có "
             "kết quả mong đợi riêng nên không bấm, tránh tạo ticket thừa trên user test.")
    await ff.close_form(page)


@handler("TC-FB-016")
async def tc_016(ctx):
    page = ctx.page
    user_id = await ctx.shared_user()
    await _form_for(ctx, user_id)
    await ff.set_amount(page, 0)
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    result = await ff.submit(page)
    await _expect_blocked(ctx, user_id, result, "amount", "Số tiền", "Số tiền phải lớn hơn 0")
    _check_failed_notice(ctx, result)
    await ff.close_form(page)


@handler("TC-FB-019")
async def tc_019(ctx):
    page = ctx.page
    user_id = await ctx.shared_user()
    await _form_for(ctx, user_id)
    await ff.type_into(page, "amount", "")
    await ff.blur(page)
    value = await ff.amount_value(page)
    ctx.check("Ô Số tiền sau khi xoá trắng không tự về 0", "(trống)", value or "(trống)", ok=value == "")
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    result = await ff.submit(page)
    await _expect_blocked(ctx, user_id, result, "amount", "Số tiền")
    await ff.close_form(page)


@handler("TC-FB-020")
async def tc_020(ctx):
    page = ctx.page
    for value in ("abc", "1000.5", " 500 "):
        user_id = await ctx.shared_user()  # user mới nếu lần trước lỡ tạo được ticket
        await _form_for(ctx, user_id)
        await ff.set_days(page, value)
        await ff.select_category(page, *ff.DEFAULT_CATEGORY)
        result = await ff.submit(page)
        await _expect_blocked(ctx, user_id, result, "freezePeriod", f'Số ngày (nhập "{value}", BUG-FB-04)')
        await ff.close_form(page)


@handler("TC-FB-024")
async def tc_024(ctx):
    page = ctx.page
    user_id = await ctx.shared_user()
    await _form_for(ctx, user_id)
    await ff.set_days(page, "")
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    result = await ff.submit(page)
    await _expect_blocked(ctx, user_id, result, "freezePeriod", "Số ngày (không được bỏ trống)")
    await ff.close_form(page)


@handler("TC-FB-025")
async def tc_025(ctx):
    page = ctx.page
    tree = tdsvc.category_tree(TEST_DESIGN_FILE)
    await ff.open_create_form(page)
    ctx.check("Nguồn tiếp nhận trước khi chọn Loại", [], await ff.dropdown_options(page, "department"))
    ctx.check("Lý do trước khi chọn Loại", [], await ff.dropdown_options(page, "reason"))
    ctx.check("Loại yêu cầu có đúng 5 option", list(tree), await ff.dropdown_options(page, "type"))
    for type_, departments in tree.items():
        await ff.select_text(page, "type", type_)
        ctx.check(f"Nguồn của {type_}", list(departments), await ff.dropdown_options(page, "department"))
        for department, reasons in departments.items():
            await ff.select_text(page, "department", department)
            ctx.check(f"Lý do của {type_} / {department}", reasons, await ff.dropdown_options(page, "reason"))
    await ff.close_form(page)


@handler("TC-FB-026")
async def tc_026(ctx):
    page = ctx.page
    await ff.open_create_form(page)
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    await ff.select_text(page, "type", "Giao dịch gian lận")
    for field, name in (("department", "Nguồn tiếp nhận"), ("reason", "Lý do")):
        chosen = await ff.selected_text(page, field)
        ph = await ff.placeholder_text(page, field)
        ctx.check(f"{name} reset về placeholder", "- Chọn ... -", chosen or ph or "(trống)",
                  ok=not chosen and ph.startswith("- Chọn"))
    await ff.close_form(page)


@handler("TC-FB-027")
async def tc_027(ctx):
    page = ctx.page
    type_, department, reason = ff.DEFAULT_CATEGORY
    cases = (("reason", "Lý do", (type_, department, None)),
             ("department", "Nguồn tiếp nhận", (type_, None, None)),
             ("type", "Loại yêu cầu", (None, None, None)))
    for field, name, chosen in cases:
        user_id = await ctx.shared_user()
        await _form_for(ctx, user_id)
        if chosen[0]:
            await ff.select_category(page, *chosen)
        result = await ff.submit(page)
        await _expect_blocked(ctx, user_id, result, field, f"{name} (bỏ trống)")
        await ff.close_form(page)
```

`regression_freeze.py` cần thêm `import re` ở đầu file.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
Expected: PASS

- [ ] **Step 5: Chạy sống trên QC từng case của task này**

Restart server, mở `/features/freeze-balance?tab=regression`, bấm "▶ Run" lần lượt 14 case. Với mỗi case FAIL: mở `_debug_freeze_regression.png` hoặc trace (`playwright show-trace apps/ce_workflow_agent/_debug_freeze_regression_trace.zip`) để phân loại **lỗi automation** (sửa selector/handler rồi chạy lại) hay **bug sản phẩm** (giữ FAIL, ghi mã bug). Dự kiến FAIL do bug: 010 (BUG-FB-05), 014 (BUG-FB-01), 015 (BUG-FB-02), 020 (BUG-FB-04).

- [ ] **Step 6: Commit** (chỉ khi người dùng đồng ý commit)

```bash
git add apps/ce_workflow_agent/regression_freeze.py apps/ce_workflow_agent/test_freeze_regression.py
git commit -m "feat: automate freeze form defaults and validation cases"
```

---

### Task 8: Handler tạo ticket và kiểm tra kết quả

Case: TC-FB-001, 003, 004, 005, 006, 007, 009, 017, 028, 033, 036.

**Files:**
- Modify: `apps/ce_workflow_agent/regression_freeze.py`
- Test: `apps/ce_workflow_agent/test_freeze_regression.py`

**Interfaces:**
- Consumes: helper Task 7, `ff.find_row`, `ff.open_detail`, `ff.account_balances`, `ff.pick`, `ff.parse_cs_time`, `ff.is_blank`.

- [ ] **Step 1: Write the failing test**

```python
class CreateHandlersRegisteredTest(unittest.TestCase):
    def test_create_handlers_registered(self):
        for n in (1, 3, 4, 5, 6, 7, 9, 17, 28, 33, 36):
            self.assertIn(f"TC-FB-{n:03d}", rf.HANDLERS)


class ExpectCreatedTest(unittest.IsolatedAsyncioTestCase):
    async def test_aborts_without_request_id(self):
        ctx = rf.Ctx(MagicMock(), MagicMock(), "TC-FB-001")
        result = {"posts": [{"url": "x/ticket:create", "status": 200,
                             "body": {"error_dto": {"code": 1}}}], "notices": []}
        with self.assertRaises(rf.CaseAbort):
            rf._expect_created(ctx, "U1", result)
        self.assertFalse(ctx.checks[0]["ok"])

    def test_check_row_money(self):
        ctx = rf.Ctx(MagicMock(), MagicMock(), "TC-FB-017")
        rf._check_row(ctx, {"Số tiền phong toả": "1"}, rf.COL["frozen"], 1, as_money=True)
        rf._check_row(ctx, {}, rf.COL["type"], "Phong toả âm")
        self.assertEqual([c["ok"] for c in ctx.checks], [True, False])
        self.assertIn("không có cột", ctx.checks[1]["actual"])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m unittest apps/ce_workflow_agent/test_freeze_regression.py -v`
Expected: FAIL (`AttributeError: module 'regression_freeze' has no attribute '_expect_created'`)

- [ ] **Step 3: Write implementation**

```python
def _expect_created(ctx, user_id, result):
    calls = ff.create_calls(result)
    rid = ff.request_id_of(calls[0]) if calls else None
    err = ff.error_dto_of(calls[0]) if calls else "không gọi API tạo"
    if rid:
        ctx.fixture.mark_dirty(user_id)
    ctx.check("Tạo ticket thành công", "có Request ID, error_dto rỗng",
              f"Request ID {rid}, error_dto={err}", ok=bool(rid) and not err)
    if not rid:
        raise CaseAbort("Không tạo được ticket nên không kiểm tra tiếp")
    return rid


def _check_row(ctx, row, column, expected, as_money=False):
    actual = row.get(column)
    if actual is None:
        ctx.check(column, expected, f"(không có cột {column})", ok=False)
    elif as_money:
        ctx.check(column, f"{expected:,}", actual, ok=ff.money(actual) == expected)
    else:
        ctx.check(column, expected, actual)


async def _create(ctx, user_id, amount=None, description=True):
    """Mở form cho user, (đặt số tiền), chọn danh mục mặc định, (mô tả), bấm Tạo, trả về
    (request_id, info form, loại phong toả lúc bấm)."""
    page = ctx.page
    info = await _form_for(ctx, user_id)
    if amount is not None:
        await ff.set_amount(page, amount)
    blockade = await ff.blockade_value(page)
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    if description:
        await ff.set_description(page, ctx.description)
    rid = _expect_created(ctx, user_id, await ff.submit(page))
    return rid, info, blockade


@handler("TC-FB-001")
async def tc_001(ctx):
    page = ctx.page
    user_id = await ctx.fresh_user(100_000)
    info = await _form_for(ctx, user_id)
    ctx.check("Số dư ví tự điền", "100,000", info["balance"], ok=ff.money(info["balance"]) == 100_000)
    ctx.check("ZasID tự điền", "có giá trị", info["zas_id"], ok=bool(info["zas_id"]))
    ctx.check("Loại phong toả mặc định", ff.POSITIVE, await ff.blockade_value(page))
    ctx.check("Số tiền giữ mặc định", "1,000", await ff.amount_value(page))
    ctx.check("Số ngày giữ mặc định", "30", await ff.days_value(page))
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    await ff.set_description(page, ctx.description)
    rid = _expect_created(ctx, user_id, await ff.submit(page))
    row = await ff.find_row(page, rid, user_id)
    _check_row(ctx, row, COL["requested"], 1000, as_money=True)
    _check_row(ctx, row, COL["frozen"], 1000, as_money=True)
    _check_row(ctx, row, COL["type"], ff.POSITIVE)
    _check_row(ctx, row, COL["status"], "Đã phong toả")
    actions = row.get(COL["actions"], "")
    ctx.check("Tác vụ có Mở phong toả và Xem chi tiết", "Mở phong toả, Xem chi tiết", actions or "(trống)",
              ok="Mở phong toả" in actions and "Xem chi tiết" in actions)


@handler("TC-FB-003")
async def tc_003(ctx):
    page = ctx.page
    user_id = await ctx.fresh_user(100_000)
    info = await _form_for(ctx, user_id)
    x = ff.money(info["balance"])
    if not x:
        raise CaseAbort(f"Số dư ví đọc được không hợp lệ: {info['balance']!r}")
    await ff.set_amount(page, x)
    ctx.check(f"Số tiền = số dư {x:,} → Loại phong toả", ff.POSITIVE, await ff.blockade_value(page))
    ctx.check("Loại phong toả vẫn có 2 option", 2, len(await ff.dropdown_options(page, "blockadeType")))
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    await ff.set_description(page, ctx.description)
    rid = _expect_created(ctx, user_id, await ff.submit(page))
    row = await ff.find_row(page, rid, user_id)
    _check_row(ctx, row, COL["frozen"], x, as_money=True)
    _check_row(ctx, row, COL["type"], ff.POSITIVE)


@handler("TC-FB-004")
async def tc_004(ctx):
    user_id = await ctx.fresh_user(100_000)
    rid, _, _ = await _create(ctx, user_id)
    detail = await ff.open_detail(ctx.page, rid, user_id)
    created = ff.parse_cs_time(detail.get(DETAIL["created"]))
    expiry = ff.parse_cs_time(detail.get(DETAIL["expiry"]))
    want = created + timedelta(days=30) if created else None
    ctx.check("Thời hạn phong toả = Ngày tạo + 30 ngày, cùng giờ phút giây",
              want.strftime("%H:%M:%S - %d/%m/%Y") if want else f"(không đọc được {DETAIL['created']})",
              detail.get(DETAIL["expiry"], f"(không có {DETAIL['expiry']})"),
              ok=bool(want and expiry and expiry == want))


@handler("TC-FB-005")
async def tc_005(ctx):
    page = ctx.page
    user_id = await ctx.fresh_user(100_000)
    rid1, _, b1 = await _create(ctx, user_id, amount=60_000)
    ctx.check("Ticket 1 (60,000 / số dư 100,000) → Loại phong toả", ff.POSITIVE, b1)
    info2 = await _form_for(ctx, user_id)
    ctx.note(f"Ticket 1: {rid1}. Form ticket 2 hiển thị Số dư ví {info2['balance']}")
    await ff.set_amount(page, 60_000)
    b2 = await ff.blockade_value(page)
    ctx.check("Ticket 2 phân loại theo số dư khả dụng còn lại (40,000 < 60,000)", ff.NEGATIVE, b2)
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    await ff.set_description(page, ctx.description)
    rid2 = _expect_created(ctx, user_id, await ff.submit(page))
    _check_row(ctx, await ff.find_row(page, rid2, user_id), COL["type"], ff.NEGATIVE)


@handler("TC-FB-006")
async def tc_006(ctx):
    page = ctx.page
    user_id = await ctx.fresh_user(100_000)
    await _form_for(ctx, user_id)
    await ff.set_amount(page, 999_999_999_999)
    ctx.check("Dropdown Loại phong toả chỉ còn", [ff.NEGATIVE], await ff.dropdown_options(page, "blockadeType"))
    ctx.check("Loại phong toả tự chọn", ff.NEGATIVE, await ff.blockade_value(page))
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    await ff.set_description(page, ctx.description)
    rid = _expect_created(ctx, user_id, await ff.submit(page))
    row = await ff.find_row(page, rid, user_id)
    _check_row(ctx, row, COL["type"], ff.NEGATIVE)
    _check_row(ctx, row, COL["frozen"], 999_999_999_999, as_money=True)
    _check_row(ctx, row, COL["status"], "Đã phong toả")


@handler("TC-FB-007")
async def tc_007(ctx):
    page = ctx.page
    user_id = await ctx.fresh_user(100_000)
    info = await _form_for(ctx, user_id)
    x = ff.money(info["balance"])
    if not x:
        raise CaseAbort(f"Số dư ví đọc được không hợp lệ: {info['balance']!r}")
    await ff.set_amount(page, x + 1)
    ctx.check(f"Số tiền {x + 1:,} → chỉ còn option", [ff.NEGATIVE], await ff.dropdown_options(page, "blockadeType"))
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    await ff.set_description(page, ctx.description)
    rid = _expect_created(ctx, user_id, await ff.submit(page))
    _check_row(ctx, await ff.find_row(page, rid, user_id), COL["type"], ff.NEGATIVE)


@handler("TC-FB-009")
async def tc_009(ctx):
    user_id = await ctx.fresh_user(100_000)
    before = await ff.account_balances(user_id)
    ctx.note(f"Trước khi phong toả: {before}")
    await _create(ctx, user_id, amount=10_000)
    await asyncio.sleep(3)
    after = await ff.account_balances(user_id)
    ctx.note(f"Sau khi phong toả: {after}")
    for needles, delta, name in ((("bị phong toả",), 10_000, "Số dư bị phong toả tăng 10,000"),
                                 (("khả dụng",), -10_000, "Số dư khả dụng giảm 10,000"),
                                 (("số dư ví",), 0, "Số dư Ví không đổi")):
        b, a = ff.pick(before, *needles), ff.pick(after, *needles)
        ctx.check(name, f"chênh {delta:+,}", f"{b} → {a}",
                  ok=a is not None and b is not None and a - b == delta)


@handler("TC-FB-017")
async def tc_017(ctx):
    user_id = await ctx.fresh_user(100_000)
    rid, _, _ = await _create(ctx, user_id, amount=1)
    _check_row(ctx, await ff.find_row(ctx.page, rid, user_id), COL["frozen"], 1, as_money=True)


@handler("TC-FB-028")
async def tc_028(ctx):
    user_id = await ctx.fresh_user(100_000)
    rid, _, _ = await _create(ctx, user_id, description=False)
    detail = await ff.open_detail(ctx.page, rid, user_id)
    for key in ("attachments", "description"):
        label = DETAIL[key]
        value = detail.get(label)
        ctx.check(f"{label} trống", "(trống)", value if value is not None else f"(không có nhãn {label})",
                  ok=value is not None and ff.is_blank(value))


@handler("TC-FB-033")
async def tc_033(ctx):
    page = ctx.page
    text300 = ("Mô tả kiểm thử biên 300 ký tự CE Agent. " * 10)[:300]
    user_id = await ctx.fresh_user(100_000)
    await _form_for(ctx, user_id)
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    await ff.set_description(page, text300)
    rid = _expect_created(ctx, user_id, await ff.submit(page))
    _check_row(ctx, await ff.find_row(page, rid, user_id), COL["description"], text300)
    other = await ctx.shared_user()
    await _form_for(ctx, other)
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    await ff.set_description(page, text300 + "x")
    await ff.blur(page)
    result = await ff.submit(page)
    await _expect_blocked(ctx, other, result, "description", "Mô tả (301 ký tự)",
                          "Mô tả không được vượt quá 300 ký tự")
    await ff.close_form(page)


@handler("TC-FB-036")
async def tc_036(ctx):
    page = ctx.page
    user_id = await ctx.fresh_user(100_000)
    await _form_for(ctx, user_id)
    await ff.select_category(page, *ff.DEFAULT_CATEGORY)
    await ff.set_description(page, ctx.description)
    result = await ff.submit(page, clicks=3, wait_ms=6000)
    rids = _request_ids(result)
    ctx.check("Bấm Tạo 3 lần nhanh → số ticket được tạo", 1, len(rids))
    ctx.check("Nút bị khoá hoặc loading khi đang chờ", "khoá/loading", result["button_busy"],
              ok=result["button_busy"])
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
Expected: PASS

- [ ] **Step 5: Chạy sống trên QC**

Restart server, Run lần lượt 11 case. Phân loại FAIL như Task 7 Step 5. Ghi Request ID của các ticket tạo ra (đều trên user test mới) vào mục Verify của spec.

- [ ] **Step 6: Commit** (chỉ khi người dùng đồng ý commit)

```bash
git add apps/ce_workflow_agent/regression_freeze.py apps/ce_workflow_agent/test_freeze_regression.py
git commit -m "feat: automate freeze single-create cases with list and detail checks"
```

---

### Task 9: Handler chứng từ đính kèm

Case: TC-FB-029, 030, 031, 032.

**Files:**
- Modify: `apps/ce_workflow_agent/regression_freeze.py`
- Test: `apps/ce_workflow_agent/test_freeze_regression.py`

**Interfaces:**
- Consumes: `ffix.doc_files/invalid_files/sized_pdf/png_files`, `ff.upload`, `ff.upload_count`, `ff.download_attachment`, helper Task 7–8.

- [ ] **Step 1: Write the failing test**

```python
class AttachmentHandlersRegisteredTest(unittest.TestCase):
    def test_all_dot1_cases_registered(self):
        self.assertEqual(sorted(rf.HANDLERS), sorted(DOT1))
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m unittest apps/ce_workflow_agent/test_freeze_regression.py -v`
Expected: FAIL (thiếu TC-FB-029..032)

- [ ] **Step 3: Write implementation**

```python
@handler("TC-FB-029")
async def tc_029(ctx):
    page = ctx.page
    files = await asyncio.to_thread(ffix.doc_files)
    paths = list(files.values())
    for batch in (paths[:5], paths[5:]):  # tối đa 5 file mỗi ticket
        user_id = await ctx.fresh_user(100_000)
        await _form_for(ctx, user_id)
        up = await ff.upload(page, batch)
        names = ", ".join(p.name for p in batch)
        ctx.check(f"Nhận đủ {len(batch)} file ({names})", len(batch), up["count"])
        await ff.select_category(page, *ff.DEFAULT_CATEGORY)
        await ff.set_description(page, ctx.description)
        rid = _expect_created(ctx, user_id, await ff.submit(page))
        await ff.open_detail(page, rid, user_id)
        for p in batch:
            name, data = await ff.download_attachment(page, p.name)
            ctx.check(f"Tải lại {p.name}", "đúng tên và nội dung",
                      f"{name}, {len(data)} bytes", ok=name == p.name and data == p.read_bytes())
        await ff.close_form(page)


@handler("TC-FB-030")
async def tc_030(ctx):
    page = ctx.page
    await ff.open_create_form(page)
    for p in await asyncio.to_thread(ffix.invalid_files):
        before = await ff.upload_count(page)
        up = await ff.upload(page, [p])
        ctx.check(f"Chặn file {p.suffix}", "không vào danh sách, có thông báo",
                  f"{up['count'] - before} file thêm vào; thông báo: {' | '.join(up['messages']) or '(không có)'}",
                  ok=up["count"] == before and bool(up["messages"]))
    await ff.close_form(page)


@handler("TC-FB-031")
async def tc_031(ctx):
    page = ctx.page
    small = await asyncio.to_thread(ffix.sized_pdf, "2.9MB")
    big = await asyncio.to_thread(ffix.sized_pdf, "3.1MB")
    await ff.open_create_form(page)
    up = await ff.upload(page, [small])
    ctx.check("pdf 2,9MB được nhận", 1, up["count"])
    up = await ff.upload(page, [big])
    ctx.check("pdf 3,1MB bị chặn với thông báo vượt dung lượng", "vẫn 1 file, có thông báo",
              f"{up['count']} file; thông báo: {' | '.join(up['messages']) or '(không có)'}",
              ok=up["count"] == 1 and bool(up["messages"]))
    await ff.close_form(page)


@handler("TC-FB-032")
async def tc_032(ctx):
    page = ctx.page
    pngs = await asyncio.to_thread(ffix.png_files, 6)
    await ff.open_create_form(page)
    up = await ff.upload(page, pngs[:5])
    ctx.check("5 file png được nhận", 5, up["count"])
    up = await ff.upload(page, pngs[5:])
    ctx.check("File thứ 6 bị chặn", "vẫn 5 file", f"{up['count']} file; thông báo: "
              f"{' | '.join(up['messages']) or '(không có)'}", ok=up["count"] == 5)
    await ff.close_form(page)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
Expected: PASS

- [ ] **Step 5: Chạy sống trên QC** — Run 4 case, phân loại FAIL như Task 7 Step 5.

- [ ] **Step 6: Commit** (chỉ khi người dùng đồng ý commit)

```bash
git add apps/ce_workflow_agent/regression_freeze.py apps/ce_workflow_agent/test_freeze_regression.py
git commit -m "feat: automate freeze attachment cases"
```

---

### Task 10: Chạy trọn Đợt 1, ghi kết quả và đồng bộ tài liệu

**Files:**
- Modify: `docs/superpowers/specs/2026-10-04-freeze-regression-from-test-design-design.md`
- Modify: `apps/ce_workflow_agent/docs/features/freeze_balance.md` (mục `## Checklist regression — ...` dưới `# Regression test`)
- Modify: `CLAUDE.md` (mục "The other 4 CSTool modules")

- [ ] **Step 1: Chạy cả Đợt 1 hai lần liên tiếp**

Bấm "▶ Run tất cả" trên tab Regression của Phong toả (case "Chưa tự động hoá" tự bỏ qua). Lần 2 để phát hiện case không ổn định (PASS/FAIL đổi giữa 2 lần mà không có thay đổi sản phẩm). Case không ổn định phải sửa handler (thường là thiếu chờ), không được để lại.

- [ ] **Step 2: Ghi mục Verify vào spec**

Sửa dòng Đợt 1 trong bảng Phân kỳ từ "(28 case đã duyệt)" thành "(29 case đã duyệt)". Thêm cuối spec:

```markdown
## Verify Đợt 1 (<ngày chạy>)

- Tên cột danh sách / nhãn chi tiết thật: <ghi từ Task 6>
- Kết quả 2 lần chạy: <số PASS>/29 PASS.
- FAIL do bug sản phẩm: <TC-FB-xxx — BUG-FB-yy — mô tả thực tế>.
- FAIL do automation đã sửa trong lúc verify: <TC-FB-xxx — nguyên nhân — cách sửa>.
- Ticket test đã tạo: <Request ID — UserID test>.
```

- [ ] **Step 3: Đồng bộ `freeze_balance.md`**

Trong `## Checklist regression — ...`: thay phần mô tả TC-01..05 bằng mô tả theo nhóm scenario, có mã TC-FB (ví dụ "TC-FB-001, 003, 017: tạo phong toả dương ..."), nói rõ nội dung case đọc từ `docs/features/test_design/freeze_balance.md`, và TC-03/04/05 cũ còn hiển thị tới Đợt 2–4. Không đổi `## Quy trình test/check qua CXM Tool` (hướng dẫn tay, không ghi mã TC). Mọi bảng giữ liền mạch, không dòng trống giữa các dòng `|`.

- [ ] **Step 4: Đồng bộ `CLAUDE.md`**

Thêm 1 đoạn ngắn dưới "The other 4 CSTool modules": Phong toả số dư có thêm regression TC-FB sinh từ file test design (`service_test_design.approved_testcases`), chạy qua `regression_freeze.py` (`HANDLERS`, `run_case`) + `freeze_form.py` + `freeze_fixture.py` (tự tạo user test, không dùng `OUTAPP_TICKET_TEST_USER_ID`), lịch sử ở `.data/regression_runs.sqlite3`; case "Đã duyệt" chưa có handler hiện "Chưa tự động hoá"; TC cũ ẩn khi mọi TC-FB thay thế có handler (`FREEZE_LEGACY_REPLACED_BY`).

- [ ] **Step 5: Kiểm tra cuối**

```bash
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
git diff --check
```

Expected: test PASS, compileall không lỗi, `git diff --check` không in gì. Restart server, mở lại tab Regression để xác nhận "Lần chạy gần nhất" và kết quả lấy từ lịch sử.

- [ ] **Step 6: Commit** (chỉ khi người dùng đồng ý commit)

```bash
git add docs/superpowers/specs/2026-10-04-freeze-regression-from-test-design-design.md apps/ce_workflow_agent/docs/features/freeze_balance.md CLAUDE.md
git commit -m "docs: record freeze regression wave 1 verification"
```
