# Tạo Bug từ Story trên Jira — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Cho phép tạo 1 Jira Bug issue và tự động link "Relates" tới 1 story, từ web app `ce_workflow_agent` (trang chi tiết story) và từ skill `jira-ce` (Claude Code qua MCP).

**Architecture:** Thêm 2 hàm REST mới (`create_issue`, `link_issues`) + 2 subcommand CLI vào `packages/ce_clients/jira_api.py` (lớp gọi Jira thật, theo đúng convention `_call()`/`JiraError` sẵn có). `apps/ce_workflow_agent/service_jira.py` wrap thành 1 hàm nghiệp vụ `report_bug()`. `app.py` thêm 1 route POST gọi hàm đó, `jira_detail.html` thêm form. Song song, mở rộng skill `jira-ce` (file ngoài repo) với 1 mục mới dùng Atlassian MCP.

**Tech Stack:** Python stdlib (`urllib`) cho CLI, FastAPI cho web route, Jinja2 cho template, `unittest`/`unittest.mock` cho test.

## Global Constraints

- Jira instance là **Data Center**, auth bằng `Authorization: Bearer {JIRA_API_TOKEN}` (REST API v2 `/rest/api/2/...`) — không dùng Basic Auth.
- Web app **không được** tự gọi Jira REST trực tiếp — mọi lời gọi phải đi qua `packages/ce_clients/jira_api.py` (pattern "Reused-CLI-as-library", xem `CLAUDE.md`).
- `packages/ce_clients/` là CLI script thuần stdlib, **không có** bộ unit test riêng trong repo này — verify bằng `compileall` + chạy CLI trực tiếp (convention hiện có, không tạo test infra mới cho thư mục này).
- `apps/ce_workflow_agent/` có `unittest` suite thật — mọi hàm mới trong `service_jira.py`/route mới trong `app.py` phải có test, chạy bằng:
  `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
- Sau mỗi task code, chạy thêm: `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients` và `git diff --check`.
- Field Workstream = `customfield_12104` (đã xác nhận thật qua `createmeta`), giá trị luôn `"User Operation"`, format `{"value": "User Operation"}`.
- Priority hợp lệ trên PCPOP (đã xác nhận thật): `P1 (Highest)`, `P2 (High)`, `P3 (Medium)`, `P4 (Low)`, `P5 (Lowest)`. Mặc định `P3 (Medium)`.
- Assignee gửi dạng `{"name": "<username>"}` (Data Center, không phải `accountId`).
- Link type dùng cố định: `"Relates"` (đã xác nhận tồn tại thật trên instance).
- Bất kỳ hành động nào **tạo/link 1 issue thật trên Jira sản xuất** là hành động khó đảo ngược, hiển thị cho cả team — **không được agent tự chạy** mà không có xác nhận rõ ràng của người thực thi plan; các bước có gọi Jira thật phải được đánh dấu và chờ người vận hành xác nhận trước khi chạy.
- Toàn bộ text hiển thị cho user (flash message, label nút, nội dung skill) viết bằng tiếng Việt, theo đúng convention hiện có trong `app.py`/`jira_detail.html`.

---

### Task 1: `create_issue()` / `link_issues()` trong `jira_api.py`

**Files:**
- Modify: `packages/ce_clients/jira_api.py`

**Interfaces:**
- Produces: `create_issue(project_key: str, summary: str, description: str = "", issue_type: str = "Bug", priority: str | None = None, assignee: str | None = None, workstream: str | None = "User Operation") -> str` (trả về issue key mới tạo, vd `"PCPOP-999999"`)
- Produces: `link_issues(from_key: str, to_key: str, link_type: str = "Relates") -> None` (raise `JiraError` nếu thất bại, không có giá trị trả về có ý nghĩa)
- Produces: CLI subcommand `create-issue --project --summary [--description] [--issue-type] [--priority] [--assignee] [--workstream]`, in ra `{"key": "..."}`
- Produces: CLI subcommand `link-issues --from-key --to-key [--link-type]`, in ra `{"linked": true}`
- Consumes: `_call(method, path, params=None, body=None)`, `JiraError` (đã có sẵn trong file, dòng 33-59)

- [ ] **Step 1: Thêm hằng số và 2 hàm core, ngay dưới `transition_issue` (sau dòng 90)**

```python
WORKSTREAM_FIELD = "customfield_12104"  # xác nhận thật qua createmeta PCPOP/Bug, 2026-09-07


def create_issue(project_key, summary, description="", issue_type="Bug",
                  priority=None, assignee=None, workstream="User Operation"):
    fields = {
        "project": {"key": project_key},
        "summary": summary,
        "issuetype": {"name": issue_type},
    }
    if description:
        fields["description"] = description
    if priority:
        fields["priority"] = {"name": priority}
    if assignee:
        fields["assignee"] = {"name": assignee}
    if workstream:
        fields[WORKSTREAM_FIELD] = {"value": workstream}
    result = _call("POST", "/rest/api/2/issue", body={"fields": fields})
    return result.get("key")


def link_issues(from_key, to_key, link_type="Relates"):
    _call("POST", "/rest/api/2/issueLink", body={
        "type": {"name": link_type},
        "inwardIssue": {"key": from_key},
        "outwardIssue": {"key": to_key},
    })
```

- [ ] **Step 2: Thêm CLI wrapper, ngay dưới `cmd_transition` (sau dòng 136)**

```python
def cmd_create_issue(args):
    try:
        key = create_issue(args.project, args.summary, description=args.description,
                            issue_type=args.issue_type, priority=args.priority,
                            assignee=args.assignee, workstream=args.workstream)
        ok({"key": key})
    except JiraError as e:
        err(str(e))


def cmd_link_issues(args):
    try:
        link_issues(args.from_key, args.to_key, link_type=args.link_type)
        ok({"linked": True})
    except JiraError as e:
        err(str(e))
```

- [ ] **Step 3: Đăng ký subparser, ngay dưới subparser `transition` (sau dòng 165, trước dòng `args = p.parse_args()`)**

```python
    sp = sub.add_parser("create-issue")
    sp.add_argument("--project", required=True)
    sp.add_argument("--summary", required=True)
    sp.add_argument("--description", default="")
    sp.add_argument("--issue-type", default="Bug")
    sp.add_argument("--priority", default=None)
    sp.add_argument("--assignee", default=None)
    sp.add_argument("--workstream", default="User Operation")

    sp = sub.add_parser("link-issues")
    sp.add_argument("--from-key", required=True)
    sp.add_argument("--to-key", required=True)
    sp.add_argument("--link-type", default="Relates")
```

- [ ] **Step 4: Thêm vào dispatch dict (dòng 169-175)**

```python
    {
        "get-issue": cmd_get_issue,
        "search": cmd_search,
        "add-comment": cmd_add_comment,
        "get-transitions": cmd_get_transitions,
        "transition": cmd_transition,
        "create-issue": cmd_create_issue,
        "link-issues": cmd_link_issues,
    }[args.cmd](args)
```

- [ ] **Step 5: Verify cú pháp (không gọi mạng)**

Run: `.venv/bin/python -m compileall -q packages/ce_clients`
Expected: không có output (compile sạch).

Run: `python3 packages/ce_clients/jira_api.py create-issue --help`
Expected: in ra usage với đủ 7 flag (`--project`, `--summary`, `--description`, `--issue-type`, `--priority`, `--assignee`, `--workstream`).

Run: `python3 packages/ce_clients/jira_api.py link-issues --help`
Expected: in ra usage với đủ 3 flag (`--from-key`, `--to-key`, `--link-type`).

- [ ] **Step 6 (CẦN NGƯỜI VẬN HÀNH XÁC NHẬN TRƯỚC KHI CHẠY — tạo 1 issue THẬT trên Jira sản xuất):**

Chọn 1 project/story test an toàn (không dùng PCPOP thật nếu chưa được phép), sau đó:

```bash
python3 packages/ce_clients/jira_api.py create-issue --project PCPOP \
  --summary "[TEST] jira_api create-issue smoke test" \
  --description "Tạo để verify create-issue/link-issues, có thể xoá/đóng sau khi verify." \
  --priority "P3 (Medium)"
```

Expected: trả về `{"key": "PCPOP-xxxxxx"}`, mở link đó trên Jira thật, xác nhận có field Workstream = "User Operation".

```bash
python3 packages/ce_clients/jira_api.py link-issues --from-key PCPOP-xxxxxx --to-key <story-key-thật> --link-type Relates
```

Expected: `{"linked": true}`, mở issue trên Jira thật, xác nhận mục "Relates to" xuất hiện đúng chiều.

Sau khi verify xong, người vận hành tự quyết định đóng/xoá ticket test này (không tự động hoá).

- [ ] **Step 7: Commit**

```bash
git add packages/ce_clients/jira_api.py
git commit -m "feat: add create-issue and link-issues subcommands to jira_api.py"
```

---

### Task 2: `report_bug()` trong `service_jira.py`

**Files:**
- Modify: `apps/ce_workflow_agent/service_jira.py`
- Test: `apps/ce_workflow_agent/test_service_jira_report_bug.py` (mới)

**Interfaces:**
- Consumes: `jra.create_issue(project_key, summary, description="", issue_type="Bug", priority=None, assignee=None, workstream="User Operation") -> str` và `jra.link_issues(from_key, to_key, link_type="Relates") -> None` (Task 1), `jra.JiraError`
- Consumes: `service_jira.JiraError` (đã có, dòng 21-22)
- Produces: `report_bug(story_key: str, summary: str, description: str, priority: str | None = None, assignee: str | None = None) -> tuple[str, str | None]` — trả `(bug_key, warning_or_none)`, raise `JiraError` nếu tạo bug thất bại.

- [ ] **Step 1: Viết test trước (thêm file mới)**

```python
import unittest
from unittest.mock import patch

import service_jira as jsvc


class ReportBugTest(unittest.TestCase):
    def test_report_bug_success_returns_key_no_warning(self):
        with patch.object(jsvc.jra, "create_issue", return_value="PCPOP-999") as create, \
             patch.object(jsvc.jra, "link_issues", return_value=None) as link:
            bug_key, warning = jsvc.report_bug(
                "PCPOP-123", "Tóm tắt lỗi", "Mô tả chi tiết",
                priority="P3 (Medium)", assignee="trangtt2",
            )
        self.assertEqual(bug_key, "PCPOP-999")
        self.assertIsNone(warning)
        create.assert_called_once_with(
            "PCPOP", "Tóm tắt lỗi", description="Mô tả chi tiết",
            issue_type="Bug", priority="P3 (Medium)", assignee="trangtt2",
        )
        link.assert_called_once_with("PCPOP-999", "PCPOP-123", link_type="Relates")

    def test_report_bug_link_failure_returns_warning_not_raise(self):
        with patch.object(jsvc.jra, "create_issue", return_value="PCPOP-999"), \
             patch.object(jsvc.jra, "link_issues", side_effect=jsvc.jra.JiraError("HTTP 400: boom")):
            bug_key, warning = jsvc.report_bug("PCPOP-123", "S", "D")
        self.assertEqual(bug_key, "PCPOP-999")
        self.assertIn("PCPOP-999", warning)
        self.assertIn("PCPOP-123", warning)
        self.assertIn("boom", warning)

    def test_report_bug_create_failure_raises_and_skips_link(self):
        with patch.object(jsvc.jra, "create_issue", side_effect=jsvc.jra.JiraError("HTTP 400: bad")) as create, \
             patch.object(jsvc.jra, "link_issues") as link:
            with self.assertRaises(jsvc.JiraError):
                jsvc.report_bug("PCPOP-123", "S", "D")
        create.assert_called_once()
        link.assert_not_called()


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Chạy test, xác nhận fail vì `report_bug` chưa tồn tại**

Run: `.venv/bin/python -m unittest apps.ce_workflow_agent.test_service_jira_report_bug -v` (hoặc `cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_service_jira_report_bug -v`)
Expected: FAIL — `AttributeError: module 'service_jira' has no attribute 'report_bug'`

- [ ] **Step 3: Implement `report_bug()`, thêm vào cuối `service_jira.py` (sau `add_comment`, dòng 270)**

```python
def report_bug(story_key, summary, description, priority=None, assignee=None):
    project_key = story_key.split("-")[0]
    try:
        bug_key = jra.create_issue(
            project_key, summary, description=description,
            issue_type="Bug", priority=priority, assignee=assignee,
        )
    except jra.JiraError as e:
        raise JiraError(str(e)) from None
    try:
        jra.link_issues(bug_key, story_key, link_type="Relates")
    except jra.JiraError as e:
        return bug_key, f"Đã tạo bug {bug_key} nhưng link tới {story_key} thất bại: {e}"
    return bug_key, None
```

- [ ] **Step 4: Chạy lại test, xác nhận pass**

Run: `cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_service_jira_report_bug -v`
Expected: 3 test PASS.

- [ ] **Step 5: Chạy toàn bộ suite hiện có để chắc không phá cái gì**

Run: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
Expected: tất cả PASS (không có test nào fail thêm so với trước task này).

- [ ] **Step 6: Commit**

```bash
git add apps/ce_workflow_agent/service_jira.py apps/ce_workflow_agent/test_service_jira_report_bug.py
git commit -m "feat: add report_bug() to service_jira, wrapping create-issue + link-issues"
```

---

### Task 3: Route `POST /jira/{key}/report-bug` trong `app.py`

**Files:**
- Modify: `apps/ce_workflow_agent/app.py`
- Test: `apps/ce_workflow_agent/test_jira_report_bug_route.py` (mới)

**Interfaces:**
- Consumes: `jsvc.report_bug(story_key, summary, description, priority=None, assignee=None) -> tuple[str, str | None]`, `jsvc.JiraError` (Task 2)
- Consumes: `flash(request, message, category="success")`, `require_login` (đã có trong `app.py`)
- Produces: route handler `jira_report_bug(request, key, summary, description, priority, assignee, user) -> RedirectResponse` tại `POST /jira/{key}/report-bug`, luôn redirect `302` về `/jira/{key}`.

- [ ] **Step 1: Viết test trước (thêm file mới, theo đúng pattern `test_tc_requests_route.py`)**

```python
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("WEB_PASSWORD", "test-password")
os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")

import app as webapp  # noqa: E402


class _RequestStub:
    def __init__(self):
        self.session = {}


class JiraReportBugRouteTest(unittest.IsolatedAsyncioTestCase):
    async def test_success_flashes_success_and_redirects(self):
        request = _RequestStub()
        with patch.object(webapp.jsvc, "report_bug", return_value=("PCPOP-999", None)) as report_bug:
            response = await webapp.jira_report_bug(
                request, key="PCPOP-123", summary="Tóm tắt", description="Mô tả",
                priority="P3 (Medium)", assignee="", user="qe",
            )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["location"], "/jira/PCPOP-123")
        report_bug.assert_called_once_with(
            "PCPOP-123", "Tóm tắt", "Mô tả", priority="P3 (Medium)", assignee=None,
        )
        flashes = request.session["_flashes"]
        self.assertEqual(len(flashes), 1)
        self.assertEqual(flashes[0]["category"], "success")
        self.assertIn("PCPOP-999", flashes[0]["message"])

    async def test_link_warning_flashes_error_category(self):
        request = _RequestStub()
        with patch.object(webapp.jsvc, "report_bug",
                           return_value=("PCPOP-999", "Đã tạo bug PCPOP-999 nhưng link thất bại")):
            response = await webapp.jira_report_bug(
                request, key="PCPOP-123", summary="S", description="D",
                priority="P3 (Medium)", assignee="", user="qe",
            )
        self.assertEqual(response.status_code, 302)
        flashes = request.session["_flashes"]
        self.assertEqual(flashes[0]["category"], "error")

    async def test_create_failure_flashes_error_and_redirects(self):
        request = _RequestStub()
        with patch.object(webapp.jsvc, "report_bug", side_effect=webapp.jsvc.JiraError("HTTP 400: bad")):
            response = await webapp.jira_report_bug(
                request, key="PCPOP-123", summary="S", description="D",
                priority="P3 (Medium)", assignee="", user="qe",
            )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["location"], "/jira/PCPOP-123")
        flashes = request.session["_flashes"]
        self.assertEqual(flashes[0]["category"], "error")


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Chạy test, xác nhận fail**

Run: `cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_jira_report_bug_route -v`
Expected: FAIL — `AttributeError: module 'app' has no attribute 'jira_report_bug'`

- [ ] **Step 3: Implement route, ngay dưới `jira_add_comment` (sau dòng 705)**

```python
@app.post("/jira/{key}/report-bug")
async def jira_report_bug(request: Request, key: str,
                           summary: str = Form(...), description: str = Form(...),
                           priority: str = Form("P3 (Medium)"), assignee: str = Form(""),
                           user: str = Depends(require_login)):
    try:
        bug_key, warning = jsvc.report_bug(key, summary, description,
                                            priority=priority, assignee=assignee or None)
        if warning:
            flash(request, warning, "error")
        else:
            flash(request, f"Đã tạo bug {bug_key} và link tới {key}")
    except jsvc.JiraError as e:
        flash(request, f"Lỗi tạo bug: {e}", "error")
    return RedirectResponse(url=f"/jira/{key}", status_code=302)
```

- [ ] **Step 4: Chạy lại test, xác nhận pass**

Run: `cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_jira_report_bug_route -v`
Expected: 3 test PASS.

- [ ] **Step 5: Chạy toàn bộ suite + compileall + git diff --check**

Run:
```bash
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
git diff --check
```
Expected: tất cả pass, không lỗi compile, không lỗi whitespace.

- [ ] **Step 6: Commit**

```bash
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/test_jira_report_bug_route.py
git commit -m "feat: add POST /jira/{key}/report-bug route"
```

---

### Task 4: Form "Report Bug" trong `jira_detail.html`

**Files:**
- Modify: `apps/ce_workflow_agent/templates/jira_detail.html`

**Interfaces:**
- Consumes: route `POST /jira/{{ issue.key }}/report-bug` (Task 3), field names `summary`, `description`, `priority`, `assignee` (khớp `Form(...)` trong route).

- [ ] **Step 1: Thêm form, chèn giữa dòng 55 (`</form>` của "Thêm comment") và dòng 56 (`</div>` đóng `.card`)**

```html
  <h3>Report Bug</h3>
  <form method="post" action="/jira/{{ issue.key }}/report-bug">
    <div class="form-row">
      <input type="text" name="summary" required placeholder="Tóm tắt lỗi">
    </div>
    <div class="form-row">
      <textarea name="description" required
                placeholder="Mô tả: bước tái hiện, kết quả mong đợi vs thực tế"
                style="min-height:120px"></textarea>
    </div>
    <div class="form-row">
      <select name="priority">
        <option value="P1 (Highest)">P1 (Highest)</option>
        <option value="P2 (High)">P2 (High)</option>
        <option value="P3 (Medium)" selected>P3 (Medium)</option>
        <option value="P4 (Low)">P4 (Low)</option>
        <option value="P5 (Lowest)">P5 (Lowest)</option>
      </select>
      <input type="text" name="assignee" placeholder="Assignee (bỏ trống = Unassigned)">
    </div>
    <button class="btn" type="submit">Tạo Bug &amp; Link tới {{ issue.key }}</button>
  </form>
```

- [ ] **Step 2: Verify route wiring KHÔNG tạo issue thật (dùng key không tồn tại để chỉ chạm nhánh lỗi)**

Start server:
```bash
.venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent
```
Đăng nhập bằng `WEB_USER`/`WEB_PASSWORD` trong `.env`, mở `/jira/PCPOP-123456789` (key chắc chắn không tồn tại) trên browser — xác nhận trang vẫn render, form "Report Bug" hiển thị đúng 4 field (summary, description, priority dropdown 5 giá trị, assignee).

Submit form với `summary`/`description` bất kỳ — vì `key` không tồn tại nên `jra.create_issue` sẽ POST với `project` rút từ `PCPOP-123456789` → vẫn là `"PCPOP"` (project có thật) nên **sẽ tạo issue thật**. Để tránh side-effect ngoài ý muốn, bước verify submit-thật này **để người vận hành tự quyết định chạy hay không** — không bắt buộc trong task này. Chỉ bắt buộc xác nhận: form render đúng, POST tới đúng URL (xem qua Network tab của browser hoặc server log in ra `POST /jira/.../report-bug`).

Check server log: không có traceback khi mở trang / khi form submit thất bại do lỗi input.

- [ ] **Step 3: Commit**

```bash
git add apps/ce_workflow_agent/templates/jira_detail.html
git commit -m "feat: add Report Bug form to jira_detail.html"
```

---

### Task 5: Mục "F. Tạo Bug từ Story" trong skill `jira-ce`

**Files:**
- Modify: `~/.claude/skills/jira-ce/SKILL.md` (ngoài repo `ai-suport`, không phải git repo — không có bước commit)

**Interfaces:**
- Consumes: MCP tool `jira_create_issue` (đã dùng ở mục A của skill), 1 MCP tool tạo issue link (tên chính xác **chưa xác nhận được** trong phiên hiện tại vì Atlassian MCP timeout — xem Step 2).

- [ ] **Step 1: Thêm dòng vào bảng "Nhận diện ý định" (đầu file, sau dòng có "sprint", "board"...)**

```markdown
| "tạo bug", "report bug", "log bug cho story" | → **F. Tạo Bug từ Story** |
```

- [ ] **Step 2: Xác nhận tên tool MCP dùng để tạo issue link, TRƯỚC khi viết mục F**

Trong 1 session Claude Code có Atlassian MCP kết nối thật (không phải session viết plan này), liệt kê tool MCP hiện có (thường bắt đầu `jira_` hoặc `mcp__atlassian__`) và xác nhận tool nào tạo issue link (nhận `inwardIssue`/`outwardIssue`/`type`). Ghi lại tên tool chính xác để dùng ở Step 3.

- [ ] **Step 3: Thêm mục F, sau mục E (Sprint & Board), trước "## Quy tắc chung"**

```markdown
---

## F. Tạo Bug từ Story

Khi user báo lỗi phát hiện lúc test 1 story (vd: "test PCPOP-123 thấy bug X, tạo bug link tới nó"):

### F1 — Thu thập thông tin

| Trường | Bắt buộc | Mặc định |
|---|---|---|
| Story key | Có | Lấy từ context/user |
| Summary | Có | — |
| Mô tả lỗi | Có | Bước tái hiện, kết quả mong đợi vs thực tế |
| Priority | Không | P3 (Medium) |
| Assignee | Không | Unassigned |
| Project key | Có | Lấy từ prefix của story key (vd PCPOP-123 → PCPOP) |
| Issue type | Có | Bug (cố định) |
| Workstream | Có | Luôn "User Operation" — không hỏi user |

### F2 — Tạo bug

Dùng `jira_create_issue` với project = project key của story, issuetype = Bug,
workstream = User Operation.

### F3 — Link tới story

Dùng tool MCP <TÊN_TOOL_XÁC_NHẬN_Ở_STEP_2> để tạo issue link, link type **"Relates"**
(inward/outward đều "relates to"), hướng: bug relates to story.

### F4 — Trả kết quả

\`\`\`
✅ Đã tạo bug và link tới story:
🐛 [KEY-456 — Summary](https://jira.zalopay.vn/browse/KEY-456)
🔗 Linked to: [KEY-123 — Story summary](https://jira.zalopay.vn/browse/KEY-123)
\`\`\`
```

Thay `<TÊN_TOOL_XÁC_NHẬN_Ở_STEP_2>` bằng tên tool thật xác nhận ở Step 2 trước khi lưu file — không để nguyên placeholder.

- [ ] **Step 4: Verify bằng cách đọc lại file, xác nhận không còn placeholder**

Run: `grep -n "TÊN_TOOL_XÁC_NHẬN\|TBD\|TODO" ~/.claude/skills/jira-ce/SKILL.md`
Expected: không có kết quả nào.

- [ ] **Step 5 (thủ công, không bắt buộc trong lần implement này): thử thật trong 1 session Claude Code có MCP**

Gõ thử: "test PCPOP-xxx thấy bug demo, tạo bug link tới nó" (dùng story test, không dùng story thật) — xác nhận skill tạo đúng bug + link "Relates", trả kết quả đúng format F4.
