# Thêm Severity, Epic Link, Bug in Environments + format lại Description — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Bug tạo qua "Report Bug" có thêm Severity (cố định Medium), Bug in Environments (cố
định Sandbox_QC), Epic Link (tự lấy từ story/task chính), và Description mẫu format gọn hơn.

**Architecture:** `packages/ce_clients/jira_api.py` thêm 3 field mới vào `create_issue()` (đã
xác nhận field ID thật qua Jira `createmeta`). `service_jira.py` đọc thêm `epic_link` của story
(field `customfield_10101`) và forward 3 field mới qua `report_bug()`. Route web thêm 3
`Form(...)` field. 2 template thêm hidden field tương ứng + reformat Description mặc định.

**Tech Stack:** Python (CLI + service + route), Jinja2 template, JS thuần (mở rộng cơ chế
`data-*`/`openReportBug()` đã có).

## Global Constraints

- Field ID đã xác nhận thật qua Jira `createmeta` (project PCPOP, issue type Bug, 2026-09-08) —
  dùng đúng nguyên các giá trị này, không đoán:
  - Severity: `customfield_11102`, kiểu single-select, format `{"value": "Medium"}`.
  - Bug in Environments: `customfield_13800`, kiểu multi-select, format `[{"value": "Sandbox_QC"}]`.
  - Epic Link: `customfield_10101`, kiểu Epic Link chuẩn (Greenhopper), format string = key của
    Epic (vd `"PCPOP-100000"`), KHÔNG bọc trong `{"value": ...}`.
- Story không có Epic Link → bỏ qua field khi tạo bug (không set gì), không chặn tạo bug — cùng
  cơ chế đã áp dụng cho Assignee khi story Unassigned.
- Description mặc định (cả 2 form) phải đúng nguyên văn:
  ```
  Test Environment: Sandbox_QC

  Steps to Observe:
  1. 
  2. 
  3. 

  Actual result:


  Expected result:

  ```
  (không còn dùng entity `&lt;`/`&gt;` vì format mới không có dấu `<`/`>`).
- `packages/ce_clients/` không có test tự động — verify qua `compileall` + `--help` (đúng
  convention đã áp dụng từ trước).
- `apps/ce_workflow_agent/` có unittest suite thật — mọi hàm/route mới phải có test.
- Chạy sau mỗi task: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`,
  `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients`, `git diff --check`.

---

### Task 1: `create_issue()` trong `jira_api.py` thêm 3 field

**Files:**
- Modify: `packages/ce_clients/jira_api.py`

**Interfaces:**
- Modifies: `create_issue(project_key, summary, description="", issue_type="Bug", priority=None,
  assignee=None, workstream="User Operation", severity=None, environments=None, epic_link=None)`
  — 3 tham số mới ở cuối, đều optional.
- Produces: hằng số `SEVERITY_FIELD = "customfield_11102"`,
  `ENVIRONMENTS_FIELD = "customfield_13800"`, `EPIC_LINK_FIELD = "customfield_10101"`.
- Produces: CLI subcommand `create-issue` thêm `--severity`, `--environments`, `--epic-link`.

- [ ] **Step 1: Thêm hằng số, ngay dưới `WORKSTREAM_FIELD` (dòng 93)**

```python
SEVERITY_FIELD = "customfield_11102"  # xác nhận thật qua createmeta PCPOP/Bug, 2026-09-08
ENVIRONMENTS_FIELD = "customfield_13800"  # "Bug in Environments", xác nhận thật 2026-09-08
EPIC_LINK_FIELD = "customfield_10101"  # "Epic Link", xác nhận thật 2026-09-08
```

- [ ] **Step 2: Sửa `create_issue()` (dòng 96-112) — thêm 3 tham số + xử lý field**

Từ:
```python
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
```

Thành:
```python
def create_issue(project_key, summary, description="", issue_type="Bug",
                  priority=None, assignee=None, workstream="User Operation",
                  severity=None, environments=None, epic_link=None):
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
    if severity:
        fields[SEVERITY_FIELD] = {"value": severity}
    if environments:
        fields[ENVIRONMENTS_FIELD] = [{"value": environments}]
    if epic_link:
        fields[EPIC_LINK_FIELD] = epic_link
    result = _call("POST", "/rest/api/2/issue", body={"fields": fields})
    return result.get("key")
```

- [ ] **Step 3: Sửa `cmd_create_issue()` (dòng 169-176)**

Từ:
```python
def cmd_create_issue(args):
    try:
        key = create_issue(args.project, args.summary, description=args.description,
                            issue_type=args.issue_type, priority=args.priority,
                            assignee=args.assignee, workstream=args.workstream)
        ok({"key": key})
    except JiraError as e:
        err(str(e))
```

Thành:
```python
def cmd_create_issue(args):
    try:
        key = create_issue(args.project, args.summary, description=args.description,
                            issue_type=args.issue_type, priority=args.priority,
                            assignee=args.assignee, workstream=args.workstream,
                            severity=args.severity, environments=args.environments,
                            epic_link=args.epic_link)
        ok({"key": key})
    except JiraError as e:
        err(str(e))
```

- [ ] **Step 4: Thêm CLI flag vào subparser `create-issue` (dòng 215-222, sau dòng
  `sp.add_argument("--workstream", default="User Operation")`)**

```python
    sp.add_argument("--severity", default=None)
    sp.add_argument("--environments", default=None)
    sp.add_argument("--epic-link", default=None)
```

- [ ] **Step 5: Verify cú pháp (không gọi mạng)**

Run: `.venv/bin/python -m compileall -q packages/ce_clients`
Expected: không có output.

Run: `python3 packages/ce_clients/jira_api.py create-issue --help`
Expected: usage hiển thị đủ `--severity`, `--environments`, `--epic-link` cùng các flag cũ.

- [ ] **Step 6: Commit**

```bash
git add packages/ce_clients/jira_api.py
git commit -m "feat: add severity, environments, epic_link params to jira_api create-issue"
```

---

### Task 2: `service_jira.py` — đọc `epic_link`, forward 3 field mới qua `report_bug()`

**Files:**
- Modify: `apps/ce_workflow_agent/service_jira.py`
- Modify: `apps/ce_workflow_agent/test_service_jira_report_bug.py` (cập nhật 1 test hiện có)
- Test: `apps/ce_workflow_agent/test_service_jira_epic_link.py` (mới)

**Interfaces:**
- Consumes: `jra.create_issue(..., severity=None, environments=None, epic_link=None)` (Task 1).
- Modifies: `_normalize_issue()`/`search()` thêm key `"epic_link"` (string, rỗng nếu không có).
- Modifies: `report_bug(story_key, summary, description, priority=None, assignee=None,
  severity=None, environments=None, epic_link=None)` — 3 tham số mới, forward nguyên vào
  `jra.create_issue(...)`.

- [ ] **Step 1: Thêm `customfield_10101` vào `fields=` của `get_issue()` (dòng 62-65)**

Từ:
```python
        raw = jra.get_issue(
            key,
            fields="summary,description,status,priority,issuetype,assignee,reporter,created,updated,comment",
        )
```

Thành:
```python
        raw = jra.get_issue(
            key,
            fields="summary,description,status,priority,issuetype,assignee,reporter,created,updated,comment,customfield_10101",
        )
```

- [ ] **Step 2: Thêm `epic_link` vào `_normalize_issue()` (dòng 51, ngay sau dòng
  `"assignee_username": _username(f.get("assignee")),`)**

```python
        "assignee_username": _username(f.get("assignee")),
        "epic_link": f.get("customfield_10101") or "",
```

- [ ] **Step 3: Thêm `customfield_10101` vào `fields=` của `search()` (dòng 240-243)**

Từ:
```python
        raw = jra.search(
            jql, max_results=max_results, start_at=start_at,
            fields=f"summary,status,assignee,priority,issuetype,updated,description,comment,{QC_PIC_FIELD}",
        )
```

Thành:
```python
        raw = jra.search(
            jql, max_results=max_results, start_at=start_at,
            fields=f"summary,status,assignee,priority,issuetype,updated,description,comment,{QC_PIC_FIELD},customfield_10101",
        )
```

- [ ] **Step 4: Thêm `epic_link` vào dict mỗi dòng trong `search()` (dòng 262, ngay sau dòng
  `"assignee_username": _username(f.get("assignee")),`)**

```python
            "assignee_username": _username(f.get("assignee")),
            "epic_link": f.get("customfield_10101") or "",
```

- [ ] **Step 5: Viết test trước cho `epic_link`, tạo file mới `test_service_jira_epic_link.py`**

```python
import unittest
from unittest.mock import patch

import service_jira as jsvc


class EpicLinkTest(unittest.TestCase):
    def test_get_issue_exposes_epic_link(self):
        raw = {
            "key": "PCPOP-123",
            "fields": {
                "summary": "S", "description": "D", "status": {"name": "Open"},
                "priority": {"name": "P3 (Medium)"}, "issuetype": {"name": "Story"},
                "assignee": None, "reporter": None,
                "created": "", "updated": "", "comment": {"comments": []},
                "customfield_10101": "PCPOP-100000",
            },
        }
        with patch.object(jsvc.jra, "get_issue", return_value=raw):
            issue = jsvc.get_issue("PCPOP-123")
        self.assertEqual(issue["epic_link"], "PCPOP-100000")

    def test_get_issue_epic_link_empty_when_missing(self):
        raw = {
            "key": "PCPOP-123",
            "fields": {
                "summary": "S", "description": "D", "status": {"name": "Open"},
                "priority": {"name": "P3 (Medium)"}, "issuetype": {"name": "Story"},
                "assignee": None, "reporter": None,
                "created": "", "updated": "", "comment": {"comments": []},
                "customfield_10101": None,
            },
        }
        with patch.object(jsvc.jra, "get_issue", return_value=raw):
            issue = jsvc.get_issue("PCPOP-123")
        self.assertEqual(issue["epic_link"], "")

    def test_search_exposes_epic_link_per_row(self):
        raw = {
            "total": 1,
            "issues": [{
                "key": "PCPOP-999",
                "fields": {
                    "summary": "S", "status": {"name": "Open"},
                    "priority": {"name": "P3 (Medium)"}, "issuetype": {"name": "Story"},
                    "assignee": None,
                    "updated": "", "description": "", "comment": {"comments": []},
                    "customfield_10101": "PCPOP-100000",
                },
            }],
        }
        with patch.object(jsvc.jra, "search", return_value=raw):
            result = jsvc.search("project = PCPOP")
        self.assertEqual(result["issues"][0]["epic_link"], "PCPOP-100000")


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 6: Chạy test, xác nhận fail**

Run: `cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_service_jira_epic_link -v`
Expected: FAIL — `KeyError: 'epic_link'` (field chưa tồn tại trong dict trả về).

- [ ] **Step 7: Sửa `report_bug()` (dòng 278-291) — thêm 3 tham số, forward vào `create_issue`**

Từ:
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
    except Exception as e:
        return bug_key, f"Đã tạo bug {bug_key} nhưng link tới {story_key} thất bại: {e}"
    return bug_key, None
```

Thành:
```python
def report_bug(story_key, summary, description, priority=None, assignee=None,
                severity=None, environments=None, epic_link=None):
    project_key = story_key.split("-")[0]
    try:
        bug_key = jra.create_issue(
            project_key, summary, description=description,
            issue_type="Bug", priority=priority, assignee=assignee,
            severity=severity, environments=environments, epic_link=epic_link,
        )
    except jra.JiraError as e:
        raise JiraError(str(e)) from None
    try:
        jra.link_issues(bug_key, story_key, link_type="Relates")
    except Exception as e:
        return bug_key, f"Đã tạo bug {bug_key} nhưng link tới {story_key} thất bại: {e}"
    return bug_key, None
```

- [ ] **Step 8: Cập nhật test hiện có `test_report_bug_success_returns_key_no_warning` trong
  `test_service_jira_report_bug.py` — thêm 3 kwarg mới vào cả lời gọi lẫn assertion (BẮT BUỘC,
  không phải optional: `create.assert_called_once_with(...)` sẽ fail nếu không cập nhật vì
  `report_bug()` giờ luôn forward `severity`/`environments`/`epic_link` vào lời gọi
  `jra.create_issue`, kể cả khi giá trị là `None`)**

Từ:
```python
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
```

Thành:
```python
    def test_report_bug_success_returns_key_no_warning(self):
        with patch.object(jsvc.jra, "create_issue", return_value="PCPOP-999") as create, \
             patch.object(jsvc.jra, "link_issues", return_value=None) as link:
            bug_key, warning = jsvc.report_bug(
                "PCPOP-123", "Tóm tắt lỗi", "Mô tả chi tiết",
                priority="P3 (Medium)", assignee="trangtt2",
                severity="Medium", environments="Sandbox_QC", epic_link="PCPOP-100000",
            )
        self.assertEqual(bug_key, "PCPOP-999")
        self.assertIsNone(warning)
        create.assert_called_once_with(
            "PCPOP", "Tóm tắt lỗi", description="Mô tả chi tiết",
            issue_type="Bug", priority="P3 (Medium)", assignee="trangtt2",
            severity="Medium", environments="Sandbox_QC", epic_link="PCPOP-100000",
        )
        link.assert_called_once_with("PCPOP-999", "PCPOP-123", link_type="Relates")
```

**Lưu ý**: 3 test còn lại trong file này (`test_report_bug_link_failure_returns_warning_not_raise`,
`test_report_bug_link_network_failure_returns_warning_not_raise`,
`test_report_bug_create_failure_raises_and_skips_link`) gọi `jsvc.report_bug("PCPOP-123", "S", "D")`
chỉ với 3 tham số vị trí, dựa vào default `None` của các tham số còn lại — đây là lời gọi Python
trực tiếp (không qua FastAPI Form), nên default áp dụng bình thường, KHÔNG cần sửa 3 test này.

- [ ] **Step 9: Chạy lại test, xác nhận pass**

Run:
```bash
cd apps/ce_workflow_agent
../../.venv/bin/python -m unittest test_service_jira_epic_link -v
../../.venv/bin/python -m unittest test_service_jira_report_bug -v
```
Expected: tất cả PASS.

- [ ] **Step 10: Chạy toàn bộ suite + compileall + git diff --check**

Run:
```bash
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
git diff --check
```
Expected: tất cả pass, không có test nào fail thêm so với baseline trước task này.

- [ ] **Step 11: Commit**

```bash
git add apps/ce_workflow_agent/service_jira.py apps/ce_workflow_agent/test_service_jira_epic_link.py apps/ce_workflow_agent/test_service_jira_report_bug.py
git commit -m "feat: expose epic_link and forward severity/environments/epic_link in report_bug"
```

---

### Task 3: Route `POST /jira/{key}/report-bug` thêm 3 field Form

**Files:**
- Modify: `apps/ce_workflow_agent/app.py`
- Modify: `apps/ce_workflow_agent/test_jira_report_bug_route.py`

**Interfaces:**
- Consumes: `jsvc.report_bug(story_key, summary, description, priority=None, assignee=None,
  severity=None, environments=None, epic_link=None)` (Task 2).
- Modifies: route `jira_report_bug` thêm `severity: str = Form("Medium")`,
  `environments: str = Form("Sandbox_QC")`, `epic_link: str = Form("")`.

- [ ] **Step 1: Sửa route (dòng 714-729)**

Từ:
```python
@app.post("/jira/{key}/report-bug")
async def jira_report_bug(request: Request, key: str,
                          summary: str = Form(...), description: str = Form(...),
                          priority: str = Form("P3 (Medium)"), assignee: str = Form(""),
                          next: str = Form(""),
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
    return RedirectResponse(url=_safe_next(next, f"/jira/{key}"), status_code=302)
```

Thành:
```python
@app.post("/jira/{key}/report-bug")
async def jira_report_bug(request: Request, key: str,
                          summary: str = Form(...), description: str = Form(...),
                          priority: str = Form("P3 (Medium)"), assignee: str = Form(""),
                          severity: str = Form("Medium"), environments: str = Form("Sandbox_QC"),
                          epic_link: str = Form(""),
                          next: str = Form(""),
                          user: str = Depends(require_login)):
    try:
        bug_key, warning = jsvc.report_bug(key, summary, description,
                                           priority=priority, assignee=assignee or None,
                                           severity=severity, environments=environments,
                                           epic_link=epic_link or None)
        if warning:
            flash(request, warning, "error")
        else:
            flash(request, f"Đã tạo bug {bug_key} và link tới {key}")
    except jsvc.JiraError as e:
        flash(request, f"Lỗi tạo bug: {e}", "error")
    return RedirectResponse(url=_safe_next(next, f"/jira/{key}"), status_code=302)
```

- [ ] **Step 2: Cập nhật 6 test `async def` hiện có trong `test_jira_report_bug_route.py` — thêm
  `severity="Medium", environments="Sandbox_QC", epic_link=""` vào MỌI lời gọi
  `webapp.jira_report_bug(...)` (bắt buộc — route giờ luôn forward các field này vào
  `jsvc.report_bug`, và `test_success_flashes_success_and_redirects` có
  `assert_called_once_with(...)` sẽ fail nếu thiếu)**

`test_success_flashes_success_and_redirects` — từ:
```python
            response = await webapp.jira_report_bug(
                request, key="PCPOP-123", summary="Tóm tắt", description="Mô tả",
                priority="P3 (Medium)", assignee="", next="", user="qe",
            )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["location"], "/jira/PCPOP-123")
        report_bug.assert_called_once_with(
            "PCPOP-123", "Tóm tắt", "Mô tả", priority="P3 (Medium)", assignee=None,
        )
```

Thành:
```python
            response = await webapp.jira_report_bug(
                request, key="PCPOP-123", summary="Tóm tắt", description="Mô tả",
                priority="P3 (Medium)", assignee="",
                severity="Medium", environments="Sandbox_QC", epic_link="",
                next="", user="qe",
            )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["location"], "/jira/PCPOP-123")
        report_bug.assert_called_once_with(
            "PCPOP-123", "Tóm tắt", "Mô tả", priority="P3 (Medium)", assignee=None,
            severity="Medium", environments="Sandbox_QC", epic_link=None,
        )
```

5 test còn lại (`test_link_warning_flashes_error_category`,
`test_create_failure_flashes_error_and_redirects`, `test_valid_next_redirects_there`,
`test_invalid_next_falls_back_to_detail_page`, `test_next_without_leading_slash_falls_back`) —
mỗi lời gọi `webapp.jira_report_bug(...)` thêm đúng 3 dòng
`severity="Medium", environments="Sandbox_QC", epic_link="",` vào giữa `assignee="",` và
`next=...` (không đổi gì khác trong 5 test này).

4 test `test_safe_next_*` (gọi `webapp._safe_next(...)` trực tiếp, không qua route) — không đổi.

- [ ] **Step 3: Thêm test mới xác nhận forward đúng 3 field — thêm vào cuối class, trước
  `if __name__ == "__main__":`**

```python
    async def test_extra_fields_forwarded_to_report_bug(self):
        request = _RequestStub()
        with patch.object(webapp.jsvc, "report_bug", return_value=("PCPOP-999", None)) as report_bug:
            await webapp.jira_report_bug(
                request, key="PCPOP-123", summary="S", description="D",
                priority="P3 (Medium)", assignee="",
                severity="Medium", environments="Sandbox_QC", epic_link="PCPOP-100000",
                next="", user="qe",
            )
        report_bug.assert_called_once_with(
            "PCPOP-123", "S", "D", priority="P3 (Medium)", assignee=None,
            severity="Medium", environments="Sandbox_QC", epic_link="PCPOP-100000",
        )
```

- [ ] **Step 4: Chạy test, xác nhận pass**

Run: `cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_jira_report_bug_route -v`
Expected: tất cả PASS (10 test cũ đã cập nhật + 1 test mới = 11).

- [ ] **Step 5: Chạy toàn bộ suite + compileall + git diff --check**

Run:
```bash
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
git diff --check
```
Expected: tất cả pass, không thêm fail nào so với baseline.

- [ ] **Step 6: Commit**

```bash
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/test_jira_report_bug_route.py
git commit -m "feat: forward severity/environments/epic_link fields on report-bug route"
```

---

### Task 4: Cập nhật 2 template — hidden field mới, reformat Description

**Files:**
- Modify: `apps/ce_workflow_agent/templates/jira_detail.html`
- Modify: `apps/ce_workflow_agent/templates/jira_list.html`

**Interfaces:**
- Consumes: `issue.epic_link` / `it.epic_link` (Task 2, có thể rỗng).
- Consumes: route nhận field `severity`/`environments`/`epic_link` (Task 3).

- [ ] **Step 1: Sửa form Report Bug trong `jira_detail.html` — thay thế đoạn dòng 57-83**

Từ:
```html
  <h3>Report Bug</h3>
  <form method="post" action="/jira/{{ issue.key }}/report-bug">
    <div class="form-row">
      <input type="text" name="summary" required placeholder="Tóm tắt lỗi">
    </div>
    <div class="form-row">
      <textarea name="description" required style="min-height:220px">&lt;detail for the bug&gt;

Test Environment
- Environment:

Steps to Observe:
...
...
...
Actual result:
&lt;Replace your actual data here&gt;
&lt;Replace your actual data here&gt;
Expected result:
&lt;Replace your actual data here&gt;
&lt;Replace your actual data here&gt;</textarea>
    </div>
    <input type="hidden" name="priority" value="P3 (Medium)">
    <input type="hidden" name="assignee" value="{{ issue.assignee_username }}">
    <p class="muted" style="font-size:13px; margin:4px 0 12px">Priority: P3 (Medium) · Assignee: {{ issue.assignee }}</p>
    <button class="btn" type="submit">Tạo Bug &amp; Link tới {{ issue.key }}</button>
  </form>
```

Thành:
```html
  <h3>Report Bug</h3>
  <form method="post" action="/jira/{{ issue.key }}/report-bug">
    <div class="form-row">
      <input type="text" name="summary" required placeholder="Tóm tắt lỗi">
    </div>
    <div class="form-row">
      <textarea name="description" required style="min-height:220px">Test Environment: Sandbox_QC

Steps to Observe:
1. 
2. 
3. 

Actual result:


Expected result:
</textarea>
    </div>
    <input type="hidden" name="priority" value="P3 (Medium)">
    <input type="hidden" name="assignee" value="{{ issue.assignee_username }}">
    <input type="hidden" name="severity" value="Medium">
    <input type="hidden" name="environments" value="Sandbox_QC">
    <input type="hidden" name="epic_link" value="{{ issue.epic_link }}">
    <p class="muted" style="font-size:13px; margin:4px 0 12px">Priority: P3 (Medium) · Severity: Medium · Environment: Sandbox_QC · Assignee: {{ issue.assignee }}</p>
    <button class="btn" type="submit">Tạo Bug &amp; Link tới {{ issue.key }}</button>
  </form>
```

- [ ] **Step 2: Sửa nút "Tạo bug" mỗi dòng trong bảng — thay thế đoạn dòng 53-56**

Từ:
```html
        <td><button type="button" class="btn secondary small"
                    data-key="{{ it.key }}" data-assignee-username="{{ it.assignee_username }}"
                    data-assignee="{{ it.assignee }}"
                    onclick="openReportBug(this)">Tạo bug</button></td>
```

Thành:
```html
        <td><button type="button" class="btn secondary small"
                    data-key="{{ it.key }}" data-assignee-username="{{ it.assignee_username }}"
                    data-assignee="{{ it.assignee }}" data-epic-link="{{ it.epic_link }}"
                    onclick="openReportBug(this)">Tạo bug</button></td>
```

- [ ] **Step 3: Sửa form trong dialog — thay thế đoạn dòng 91-119**

Từ:
```html
      <form method="post" id="report-bug-form"
            data-loading-container-id="jira-results-workspace"
            data-loading-message="Đang tạo bug trên Jira…">
        <input type="hidden" name="next" id="report-bug-next">
        <input type="hidden" name="priority" value="P3 (Medium)">
        <input type="hidden" name="assignee" id="report-bug-assignee">
        <div class="form-row">
          <input type="text" name="summary" required placeholder="Tóm tắt lỗi">
        </div>
        <div class="form-row">
          <textarea name="description" required style="min-height:220px">&lt;detail for the bug&gt;

Test Environment
- Environment:

Steps to Observe:
...
...
...
Actual result:
&lt;Replace your actual data here&gt;
&lt;Replace your actual data here&gt;
Expected result:
&lt;Replace your actual data here&gt;
&lt;Replace your actual data here&gt;</textarea>
        </div>
        <p class="muted" style="font-size:13px; margin:4px 0 12px">Priority: P3 (Medium) · Assignee: <span id="report-bug-assignee-display"></span></p>
        <button class="btn" type="submit">Tạo Bug</button>
      </form>
```

Thành:
```html
      <form method="post" id="report-bug-form"
            data-loading-container-id="jira-results-workspace"
            data-loading-message="Đang tạo bug trên Jira…">
        <input type="hidden" name="next" id="report-bug-next">
        <input type="hidden" name="priority" value="P3 (Medium)">
        <input type="hidden" name="assignee" id="report-bug-assignee">
        <input type="hidden" name="severity" value="Medium">
        <input type="hidden" name="environments" value="Sandbox_QC">
        <input type="hidden" name="epic_link" id="report-bug-epic-link">
        <div class="form-row">
          <input type="text" name="summary" required placeholder="Tóm tắt lỗi">
        </div>
        <div class="form-row">
          <textarea name="description" required style="min-height:220px">Test Environment: Sandbox_QC

Steps to Observe:
1. 
2. 
3. 

Actual result:


Expected result:
</textarea>
        </div>
        <p class="muted" style="font-size:13px; margin:4px 0 12px">Priority: P3 (Medium) · Severity: Medium · Environment: Sandbox_QC · Assignee: <span id="report-bug-assignee-display"></span></p>
        <button class="btn" type="submit">Tạo Bug</button>
      </form>
```

- [ ] **Step 4: Sửa `openReportBug()` — thay thế đoạn dòng 125-141**

Từ:
```js
  function openReportBug(button) {
    var key = button.dataset.key;
    var assigneeUsername = button.dataset.assigneeUsername;
    var assigneeDisplay = button.dataset.assignee;
    var form = document.getElementById('report-bug-form');
    var keyLabel = document.getElementById('report-bug-key');
    var nextField = document.getElementById('report-bug-next');
    var assigneeField = document.getElementById('report-bug-assignee');
    var assigneeDisplayEl = document.getElementById('report-bug-assignee-display');
    form.reset();
    form.action = '/jira/' + encodeURIComponent(key) + '/report-bug';
    keyLabel.textContent = key;
    nextField.value = window.location.pathname + window.location.search;
    assigneeField.value = assigneeUsername;
    assigneeDisplayEl.textContent = assigneeDisplay;
    window.CEDialog.open('report-bug-dialog');
  }
```

Thành:
```js
  function openReportBug(button) {
    var key = button.dataset.key;
    var assigneeUsername = button.dataset.assigneeUsername;
    var assigneeDisplay = button.dataset.assignee;
    var epicLink = button.dataset.epicLink;
    var form = document.getElementById('report-bug-form');
    var keyLabel = document.getElementById('report-bug-key');
    var nextField = document.getElementById('report-bug-next');
    var assigneeField = document.getElementById('report-bug-assignee');
    var assigneeDisplayEl = document.getElementById('report-bug-assignee-display');
    var epicLinkField = document.getElementById('report-bug-epic-link');
    form.reset();
    form.action = '/jira/' + encodeURIComponent(key) + '/report-bug';
    keyLabel.textContent = key;
    nextField.value = window.location.pathname + window.location.search;
    assigneeField.value = assigneeUsername;
    assigneeDisplayEl.textContent = assigneeDisplay;
    epicLinkField.value = epicLink;
    window.CEDialog.open('report-bug-dialog');
  }
```

**Lưu ý**: `form.reset()` vẫn đứng trước mọi lệnh set field — quy tắc đã áp dụng nhất quán từ đầu.

- [ ] **Step 5: Verify cú pháp + không phá vỡ test hiện có**

Run: `.venv/bin/python -m compileall -q apps/ce_workflow_agent`
Run: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
Expected: không có test nào fail thêm so với sau Task 3 (thay đổi HTML/JS thuần).

- [ ] **Step 6: Verify thủ công qua browser**

Start server (nếu chưa chạy):
```bash
.venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent
```
Đăng nhập, kiểm tra:
- Mở 1 story **thuộc 1 epic** → form Report Bug: dòng tóm tắt hiển thị "Priority: P3 (Medium) ·
  Severity: Medium · Environment: Sandbox_QC · Assignee: ...", Description có sẵn đúng format
  mới (Test Environment: Sandbox_QC / Steps to Observe: 1. 2. 3. / Actual result: / Expected
  result:).
- Trên trang list, bấm "Tạo bug" ở 1 dòng thuộc epic khác → xác nhận modal không lỗi (Epic Link
  không hiển thị trên UI nên không kiểm tra bằng mắt được — nếu muốn xác nhận đúng epic key, xem
  qua DevTools Network tab lúc submit thật, hoặc kiểm tra giá trị `document.getElementById('report-bug-epic-link').value` trong Console sau khi bấm nút).
- Mở 1 story **không thuộc epic nào** → xác nhận vẫn mở form/modal bình thường, không lỗi JS.
- **Không bấm submit thật** trừ khi bạn (người vận hành) chủ động muốn thử tạo bug thật trên
  Jira — nếu thử, xác nhận trên Jira: bug mới có đúng Severity=Medium, Bug in
  Environments=Sandbox_QC, Epic Link đúng epic của story (nếu có), Description đúng format mới.

- [ ] **Step 7: Commit**

```bash
git add apps/ce_workflow_agent/templates/jira_detail.html apps/ce_workflow_agent/templates/jira_list.html
git commit -m "feat: add severity/environments/epic-link fields and reformat description template"
```
