# Tạo Bug từ Story trên Jira (web app + skill jira-ce)

## Problem

Khi test 1 story trên Jira, QC/CS phát hiện bug thường phải tự tạo issue Bug mới rồi tự tay
đi link tới story đang test — không có cách nào làm việc này ngay trên web app
`ce_workflow_agent`, và skill `jira-ce` (Claude Code) cũng chưa có luồng riêng cho việc này.

`packages/ce_clients/jira_api.py` hiện chưa có subcommand `create-issue` hay `link-issues`
(chỉ có `get-issue`, `search`, `add-comment`, `get-transitions`, `transition`) — mọi thao tác
tạo/link issue hiện chỉ làm được thủ công trên Jira hoặc qua MCP (chưa có quy trình chuẩn).

## Phạm vi

Xây song song 2 lối vào, dùng chung 1 lớp CLI mới (đúng pattern "Reused-CLI-as-library" của
repo — không duplicate logic gọi Jira REST giữa web app và CLI):

1. **Web app**: nút/form "Report Bug" trên trang chi tiết story (`jira_detail.html`) — tạo bug
   và tự động link tới story đang xem.
2. **Skill `jira-ce`** (Claude Code, qua Atlassian MCP): mục mới "F. Tạo Bug từ Story" trong
   `~/.claude/skills/jira-ce/SKILL.md`.

Link type dùng cho cả 2 lối vào: **"Relates"** (quan hệ chung, không phân biệt chiều nhân quả).

Ngoài phạm vi: không làm UI chọn link type tuỳ ý (hardcode "Relates"), không làm bulk-create
nhiều bug cùng lúc, không tự động transition story khi tạo bug.

## Kiến trúc

### 1. `packages/ce_clients/jira_api.py` — 2 subcommand mới

- **`create-issue`**: args `--project`, `--summary`, `--description`, `--issue-type` (mặc định
  `Bug`), `--priority` (mặc định `Medium`), `--assignee` (optional). POST
  `/rest/api/2/issue` với body:
  ```json
  {"fields": {"project": {"key": ...}, "summary": ..., "description": ...,
              "issuetype": {"name": "Bug"}, "priority": {"name": ...},
              "assignee": {"name": ...}}}
  ```
  Trả về `key` của issue mới tạo (từ response JSON).

- **`link-issues`**: args `--from-key`, `--to-key`, `--link-type` (mặc định `Relates`). POST
  `/rest/api/2/issueLink` với body:
  ```json
  {"type": {"name": "Relates"}, "inwardIssue": {"key": from_key}, "outwardIssue": {"key": to_key}}
  ```
  Jira trả 201 rỗng khi thành công — subcommand coi không raise là thành công.

Cả 2 theo đúng convention hiện có: dùng `_call(method, path, params=None, body=None)`
(header `Authorization: Bearer {JIRA_API_TOKEN}`), raise `JiraError` trên `HTTPError`
(`f"HTTP {code}: {detail[:500]}"`), wrap bằng `cmd_X(args)` (`try/except JiraError → err(...)`)
+ đăng ký subparser + dispatch dict, giống `cmd_add_comment`/`cmd_transition`.

**Cần xác nhận trước khi hardcode field Workstream**: skill `jira-ce` hiện quy ước mọi ticket
CE luôn set `Workstream = "User Operation"`, nhưng field này chưa có `customfield_XXXXX` ID
nào được biết trong `jira_api.py` (khác với `QC_PIC_FIELD = "customfield_10418"` đã có trong
`service_jira.py`). Trước khi implement `create-issue`, cần tra ID thật qua
`GET /rest/api/2/issue/createmeta?projectKeys=PCPOP&issuetypeNames=Bug&expand=projects.issuetypes.fields`
(cùng auth Bearer đã có) — nếu Workstream là field bắt buộc trên project PCPOP, `create-issue`
phải set nó, nếu không API sẽ trả lỗi 400 "field required".

### 2. `service_jira.py` — hàm `report_bug()`

```python
def report_bug(story_key, summary, description, priority="Medium", assignee=None):
    project_key = story_key.split("-")[0]
    try:
        bug_key = jra.create_issue(project_key, summary, description,
                                     issue_type="Bug", priority=priority, assignee=assignee)
    except jra.JiraError as e:
        raise JiraError(str(e)) from None
    try:
        jra.link_issues(bug_key, story_key, "Relates")
    except jra.JiraError as e:
        return bug_key, f"Đã tạo bug {bug_key} nhưng link tới {story_key} thất bại: {e}"
    return bug_key, None
```

Project key lấy từ prefix của `story_key` (vd `PCPOP-123` → `PCPOP`) — không hỏi user.
Nếu tạo bug thành công nhưng link thất bại: **không rollback** (Jira không có API xoá issue
đơn giản, và bug đã tạo vẫn hữu ích dù thiếu link) — trả `(bug_key, warning_message)` để caller
tự quyết định cách hiển thị.

### 3. Web route + form

`app.py`, route mới cạnh `/jira/{key}/comment`:

```python
@app.post("/jira/{key}/report-bug")
async def jira_report_bug(request: Request, key: str,
                           summary: str = Form(...), description: str = Form(...),
                           priority: str = Form("Medium"), assignee: str = Form(""),
                           user: str = Depends(require_login)):
    try:
        bug_key, warning = jsvc.report_bug(key, summary, description, priority, assignee or None)
        msg = warning or f"Đã tạo bug {bug_key} và link tới {key}"
        flash(request, msg, "error" if warning else None)
    except jsvc.JiraError as e:
        flash(request, str(e), "error")
    return RedirectResponse(url=f"/jira/{key}", status_code=302)
```

`jira_detail.html` — thêm section "Report Bug" ngay cạnh section "Thêm comment" đã có, dùng
đúng class `.card`/`.form-row`/`.btn`:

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
      <option value="Highest">Highest</option>
      <option value="High">High</option>
      <option value="Medium" selected>Medium</option>
      <option value="Low">Low</option>
    </select>
    <input type="text" name="assignee" placeholder="Assignee (bỏ trống = Unassigned)">
  </div>
  <button class="btn" type="submit">Tạo Bug &amp; Link tới {{ issue.key }}</button>
</form>
```

### 4. Skill `jira-ce` — mục mới "F. Tạo Bug từ Story"

Thêm vào `~/.claude/skills/jira-ce/SKILL.md`, sau mục E (Sprint & Board):

```markdown
## F. Tạo Bug từ Story

Khi user báo lỗi phát hiện lúc test 1 story (vd: "test PCPOP-123 thấy bug X, tạo bug link tới nó"):

### F1 — Thu thập thông tin
| Trường | Bắt buộc | Mặc định |
|---|---|---|
| Story key | Có | Lấy từ context/user |
| Summary | Có | — |
| Mô tả lỗi | Có | Bước tái hiện, kết quả mong đợi vs thực tế |
| Priority | Không | Medium |
| Assignee | Không | Unassigned |
| Project key | Có | Lấy từ prefix của story key (vd PCPOP-123 → PCPOP) |
| Issue type | Có | Bug (cố định) |
| Workstream | Có | Luôn "User Operation" — không hỏi user |

### F2 — Tạo bug
Dùng `jira_create_issue` (project = project key của story, issuetype = Bug,
workstream = User Operation).

### F3 — Link tới story
Dùng tool MCP link issue tương ứng (tên tool chính xác cần xác nhận khi Atlassian MCP kết nối —
tại thời điểm viết spec này MCP đang timeout trong session hiện tại), link type **"Relates"**,
hướng: bug relates to story.

### F4 — Trả kết quả
\`\`\`
✅ Đã tạo bug và link tới story:
🐛 [KEY-456 — Summary](https://jira.zalopay.vn/browse/KEY-456)
🔗 Linked to: [KEY-123 — Story summary](https://jira.zalopay.vn/browse/KEY-123)
\`\`\`
```

Cập nhật bảng "Nhận diện ý định" ở đầu skill, thêm dòng:
`"tạo bug", "report bug", "log bug cho story"` → **F. Tạo Bug từ Story**.

## Error handling

- `create-issue`/`link-issues` raise `JiraError` với message HTTP gốc từ Jira (không che giấu)
  — vd thiếu field bắt buộc, priority không tồn tại — để operator biết chính xác cần sửa gì.
- Tạo bug OK nhưng link fail: trả warning kèm bug key, không rollback.
- Tạo bug fail: raise `JiraError`, không tạo link, không có gì cần dọn.
- Web route: lỗi → `flash(..., "error")`, redirect về `/jira/{key}` — đúng pattern route
  `/jira/{key}/comment` đã có.

## Testing

- Unit test mới `test_service_jira_report_bug.py` (pattern `unittest` sẵn có): mock
  `jra.create_issue`/`jra.link_issues`, cover 3 case — thành công cả 2 bước, tạo bug OK nhưng
  link fail (trả warning, không raise), tạo bug fail (raise `JiraError`, không gọi link).
- `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients` +
  `git diff --check` theo quy ước testing chung của repo.
- Verify thủ công trên 1 project test trước khi dùng thật:
  - Tra field ID Workstream qua `createmeta` API, xác nhận có bắt buộc không.
  - Chạy trực tiếp `python3 packages/ce_clients/jira_api.py create-issue ...` và
    `link-issues ...`, xác nhận trên Jira thật.
  - Start uvicorn, mở `/jira/{story_key}`, submit form Report Bug, xác nhận bug xuất hiện trên
    Jira và có link "Relates" tới story.
- Skill `jira-ce` mục F: verify thủ công trong 1 session Claude Code có MCP Atlassian kết nối
  (không verify được trong session viết spec này do MCP timeout) — đặc biệt xác nhận tên tool
  MCP dùng để tạo issue link.
