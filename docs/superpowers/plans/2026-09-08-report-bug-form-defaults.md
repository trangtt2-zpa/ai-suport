# Điều chỉnh mặc định form "Report Bug" — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Priority của bug mới luôn cố định P3 (Medium), Description có sẵn template chuẩn để
user điền vào, Assignee tự lấy từ assignee thật của story (hiển thị read-only) — áp dụng cho cả
form ở trang chi tiết story và modal ở trang list.

**Architecture:** `service_jira.py` thêm field `assignee_username` (username Jira thật, khác với
`assignee` hiện có là tên hiển thị) vào output của `get_issue()`/`search()`. 2 template
(`jira_detail.html`, `jira_list.html`) đổi Priority/Assignee sang hidden field + hiển thị
read-only, Description có sẵn nội dung mẫu trong textarea. Không đổi route/`report_bug()` — vẫn
nhận đúng 4 tham số cũ, chỉ khác giá trị client gửi lên.

**Tech Stack:** Python (service layer), Jinja2 template, JS thuần (đã có sẵn cơ chế
`window.CEDialog`/submit interceptor, không viết mới).

## Global Constraints

- Route `POST /jira/{key}/report-bug` và hàm `report_bug()` **không đổi** — mọi thay đổi chỉ ở
  giá trị mặc định/cách nhập liệu phía client.
- Field `assignee` gửi lên route phải là **username Jira thật** (`{"name": username}` khi tạo
  issue, theo Data Center convention) — không phải display name. Story Unassigned → gửi chuỗi
  rỗng → route xử lý y hệt cơ chế đã có (`assignee or None` → `None`).
- Nội dung mặc định của Description (cả 2 form) phải là chuỗi cố định sau, không đổi từ ngữ:
  ```
  <detail for the bug>

  Test Environment
  - Environment:

  Steps to Observe:
  ...
  ...
  ...
  Actual result:
  <Replace your actual data here>
  <Replace your actual data here>
  Expected result:
  <Replace your actual data here>
  <Replace your actual data here>
  ```
  Viết dưới dạng HTML entity `&lt;`/`&gt;` cho các dấu `<`/`>` trong source template (nhất quán
  với cách file này đã viết `&amp;` cho dấu `&`) — trình duyệt sẽ decode lại thành `<`/`>` thật
  khi hiển thị trong textarea.
- Ở `jira_list.html`, nút "Tạo bug" mỗi dòng phải truyền dữ liệu (key, assignee username, assignee
  display) qua `data-*` attribute, **không** nối trực tiếp vào chuỗi JS trong `onclick` như key
  trước đây — vì assignee display name là dữ liệu người dùng thật, có thể chứa dấu nháy đơn làm
  hỏng chuỗi JS nếu nối thẳng.
- `form.reset()` trong `openReportBug()` phải chạy **trước** khi set bất kỳ field nào bằng JS
  (bao gồm cả field `assignee` hidden mới) — quy tắc đã có từ trước, `reset()` xóa mọi field kể
  cả field vừa set nếu set trước nó.
- Chạy sau mỗi task: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`,
  `.venv/bin/python -m compileall -q apps/ce_workflow_agent`, `git diff --check`.

---

### Task 1: `assignee_username` trong `service_jira.py`

**Files:**
- Modify: `apps/ce_workflow_agent/service_jira.py`
- Test: `apps/ce_workflow_agent/test_service_jira_assignee_username.py` (mới)

**Interfaces:**
- Produces: `_username(p) -> str` — hàm thuần, trả về `p["name"]` nếu có, ngược lại chuỗi rỗng.
- Modifies: `_normalize_issue()` thêm key `"assignee_username"` vào dict trả về (dùng bởi
  `get_issue()`, trang chi tiết story).
- Modifies: `search()` thêm key `"assignee_username"` vào mỗi item trong `result["issues"]`
  (dùng bởi trang list).

- [ ] **Step 1: Viết test trước, tạo file mới `test_service_jira_assignee_username.py`**

```python
import unittest
from unittest.mock import patch

import service_jira as jsvc


class AssigneeUsernameTest(unittest.TestCase):
    def test_username_helper_extracts_name_field(self):
        self.assertEqual(
            jsvc._username({"name": "trangtt2", "displayName": "Trang Trang"}), "trangtt2"
        )

    def test_username_helper_returns_empty_for_none(self):
        self.assertEqual(jsvc._username(None), "")

    def test_username_helper_returns_empty_when_name_missing(self):
        self.assertEqual(jsvc._username({"displayName": "Trang Trang"}), "")

    def test_get_issue_exposes_assignee_username(self):
        raw = {
            "key": "PCPOP-123",
            "fields": {
                "summary": "S", "description": "D", "status": {"name": "Open"},
                "priority": {"name": "P3 (Medium)"}, "issuetype": {"name": "Story"},
                "assignee": {"name": "trangtt2", "displayName": "Trang Trang"},
                "reporter": {"name": "reporter1", "displayName": "Reporter One"},
                "created": "", "updated": "", "comment": {"comments": []},
            },
        }
        with patch.object(jsvc.jra, "get_issue", return_value=raw):
            issue = jsvc.get_issue("PCPOP-123")
        self.assertEqual(issue["assignee"], "Trang Trang")
        self.assertEqual(issue["assignee_username"], "trangtt2")

    def test_get_issue_assignee_username_empty_when_unassigned(self):
        raw = {
            "key": "PCPOP-123",
            "fields": {
                "summary": "S", "description": "D", "status": {"name": "Open"},
                "priority": {"name": "P3 (Medium)"}, "issuetype": {"name": "Story"},
                "assignee": None, "reporter": None,
                "created": "", "updated": "", "comment": {"comments": []},
            },
        }
        with patch.object(jsvc.jra, "get_issue", return_value=raw):
            issue = jsvc.get_issue("PCPOP-123")
        self.assertEqual(issue["assignee"], "Unassigned")
        self.assertEqual(issue["assignee_username"], "")

    def test_search_exposes_assignee_username_per_row(self):
        raw = {
            "total": 1,
            "issues": [{
                "key": "PCPOP-999",
                "fields": {
                    "summary": "S", "status": {"name": "Open"},
                    "priority": {"name": "P3 (Medium)"}, "issuetype": {"name": "Story"},
                    "assignee": {"name": "trangtt2", "displayName": "Trang Trang"},
                    "updated": "", "description": "", "comment": {"comments": []},
                },
            }],
        }
        with patch.object(jsvc.jra, "search", return_value=raw):
            result = jsvc.search("project = PCPOP")
        self.assertEqual(result["issues"][0]["assignee_username"], "trangtt2")


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Chạy test, xác nhận fail**

Run: `cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_service_jira_assignee_username -v`
Expected: FAIL — `AttributeError: module 'service_jira' has no attribute '_username'` (và các
test còn lại fail vì thiếu key `assignee_username` trong dict trả về).

- [ ] **Step 3: Implement — thêm helper ngay dưới `_person()` (sau dòng 26)**

```python
def _username(p):
    return (p or {}).get("name") or ""
```

- [ ] **Step 4: Thêm `assignee_username` vào `_normalize_issue()` (dòng 46, ngay sau dòng
  `"assignee": _person(f.get("assignee")),`)**

```python
        "assignee": _person(f.get("assignee")),
        "assignee_username": _username(f.get("assignee")),
```

- [ ] **Step 5: Thêm `assignee_username` vào `search()` (dòng 256, ngay sau dòng
  `"assignee": _person(f.get("assignee")),`)**

```python
            "assignee": _person(f.get("assignee")),
            "assignee_username": _username(f.get("assignee")),
```

- [ ] **Step 6: Chạy lại test, xác nhận pass**

Run: `cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_service_jira_assignee_username -v`
Expected: 5 test PASS.

- [ ] **Step 7: Chạy toàn bộ suite + compileall + git diff --check**

Run:
```bash
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
.venv/bin/python -m compileall -q apps/ce_workflow_agent
git diff --check
```
Expected: tất cả pass, không lỗi compile/whitespace, không có test nào fail thêm so với baseline
đã biết trước khi bắt đầu task này.

- [ ] **Step 8: Commit**

```bash
git add apps/ce_workflow_agent/service_jira.py apps/ce_workflow_agent/test_service_jira_assignee_username.py
git commit -m "feat: expose assignee_username in service_jira get_issue/search output"
```

---

### Task 2: Cập nhật 2 form Report Bug (Priority cố định, Description mẫu, Assignee tự động)

**Files:**
- Modify: `apps/ce_workflow_agent/templates/jira_detail.html`
- Modify: `apps/ce_workflow_agent/templates/jira_list.html`

**Interfaces:**
- Consumes: `issue.assignee_username` / `it.assignee_username` (Task 1) — field mới trong dict
  trả về bởi `get_issue()`/`search()`, đã có sẵn trong context của cả 2 template (không cần sửa
  route để truyền thêm gì, `jsvc.get_issue`/`jsvc.search` đã trả về dict, template tự đọc field
  mới).

- [ ] **Step 1: Sửa form Report Bug trong `jira_detail.html` — thay thế toàn bộ đoạn dòng 57-78**

Từ:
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

Thành:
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

- [ ] **Step 2: Sửa nút "Tạo bug" mỗi dòng trong bảng — thay thế dòng 53**

Từ:
```html
        <td><button type="button" class="btn secondary small" onclick="openReportBug('{{ it.key }}')">Tạo bug</button></td>
```

Thành:
```html
        <td><button type="button" class="btn secondary small"
                    data-key="{{ it.key }}" data-assignee-username="{{ it.assignee_username }}"
                    data-assignee="{{ it.assignee }}"
                    onclick="openReportBug(this)">Tạo bug</button></td>
```

- [ ] **Step 3: Sửa form trong dialog — thay thế đoạn dòng 87-111**

Từ:
```html
      <form method="post" id="report-bug-form"
            data-loading-container-id="jira-results-workspace"
            data-loading-message="Đang tạo bug trên Jira…">
        <input type="hidden" name="next" id="report-bug-next">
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

- [ ] **Step 4: Sửa `openReportBug()` để nhận `button` thay vì `key`, populate assignee — thay
  thế đoạn dòng 117-126**

Từ:
```js
  function openReportBug(key) {
    var form = document.getElementById('report-bug-form');
    var keyLabel = document.getElementById('report-bug-key');
    var nextField = document.getElementById('report-bug-next');
    form.reset();
    form.action = '/jira/' + encodeURIComponent(key) + '/report-bug';
    keyLabel.textContent = key;
    nextField.value = window.location.pathname + window.location.search;
    window.CEDialog.open('report-bug-dialog');
  }
```

Thành:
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

**Lưu ý khi viết**: `form.reset()` vẫn phải chạy trước tiên — field `assignee` hidden mới không
có `value` mặc định trong markup nên `reset()` sẽ đưa nó về rỗng, JS set lại giá trị đúng ngay
sau đó, giống hệt cách field `next` đã hoạt động.

- [ ] **Step 5: Verify cú pháp + không phá vỡ test hiện có**

Run: `.venv/bin/python -m compileall -q apps/ce_workflow_agent`
Run: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
Expected: không có test nào fail thêm so với sau Task 1 (đây là thay đổi HTML/JS thuần, không
đụng route/service nên không ảnh hưởng test).

- [ ] **Step 6: Verify thủ công qua browser**

Start server (nếu chưa chạy):
```bash
.venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent
```
Đăng nhập, kiểm tra:
- Mở 1 story **có assignee** → `/jira/{key}` → form Report Bug: không còn dropdown Priority (chỉ
  còn dòng chữ "Priority: P3 (Medium)"), dòng "Assignee: <tên>" hiển thị đúng tên người đang được
  gán, Description đã có sẵn đúng template mẫu.
- Mở 1 story **Unassigned** → dòng "Assignee: Unassigned", Description vẫn có template, Priority
  vẫn "P3 (Medium)".
- Trên trang list (`/jira?jql=...`), bấm "Tạo bug" ở 1 dòng có assignee → modal hiện đúng tên
  assignee của dòng đó, template Description đúng mẫu, không có dropdown Priority. Bấm nút ở
  **dòng khác** (assignee khác/Unassigned) → xác nhận modal cập nhật đúng theo dòng mới, không
  còn dính dữ liệu dòng trước.
- **Không bấm submit thật** (sẽ tạo issue thật trên Jira production) trừ khi bạn (người vận hành)
  chủ động muốn thử — nếu thử, xác nhận trên Jira: bug mới có đúng Priority P3, đúng Assignee
  (username thật, không phải chuỗi rỗng/lỗi), Description đúng nội dung đã gõ.

- [ ] **Step 7: Commit**

```bash
git add apps/ce_workflow_agent/templates/jira_detail.html apps/ce_workflow_agent/templates/jira_list.html
git commit -m "feat: fix Report Bug priority to P3, prefill description template, auto-derive assignee from story"
```
