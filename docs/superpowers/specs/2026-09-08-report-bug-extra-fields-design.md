# Thêm Severity, Epic Link, Bug in Environments + format lại Description

## Problem

Form "Report Bug" (xem `docs/superpowers/specs/2026-09-08-report-bug-form-defaults-design.md`)
hiện chỉ set Priority (cố định), Assignee (tự động), Description (template cơ bản). Team CE cần
thêm 3 field nữa cho đúng quy trình báo bug:
- **Severity** luôn cố định Medium.
- **Bug in Environments** luôn cố định Sandbox_QC.
- **Epic Link** nên tự lấy từ story/task đang test, để bug nằm cùng epic, dễ track trong backlog.

Đồng thời format Description hiện tại (`<detail for the bug>` + 2 dòng
`<Replace your actual data here>` lặp lại) không gọn, muốn đổi sang format có số thứ tự bước rõ
ràng và điền sẵn giá trị Test Environment.

## Phạm vi

Chỉ mở rộng thêm field cho luồng "Report Bug" đã có (cả trang chi tiết + modal list). Không đổi
gì ở luồng khác. Field ID đã xác nhận thật qua Jira `createmeta` (project PCPOP, issue type Bug,
2026-09-08):

| Field | Field ID | Kiểu | Giá trị |
|---|---|---|---|
| Severity | `customfield_11102` | single-select | `{"value": "Medium"}` |
| Bug in Environments | `customfield_13800` | multi-select | `[{"value": "Sandbox_QC"}]` |
| Epic Link | `customfield_10101` | Epic Link chuẩn (Greenhopper) | string = key của Epic, vd `"PCPOP-100000"` |

## Kiến trúc

### 1. `packages/ce_clients/jira_api.py` — `create_issue()` thêm 3 tham số optional

```python
def create_issue(project_key, summary, description="", issue_type="Bug",
                  priority=None, assignee=None, workstream="User Operation",
                  severity=None, environments=None, epic_link=None):
    ...
    if severity:
        fields["customfield_11102"] = {"value": severity}
    if environments:
        fields["customfield_13800"] = [{"value": environments}]
    if epic_link:
        fields["customfield_10101"] = epic_link
```

CLI subcommand `create-issue` thêm `--severity`, `--environments`, `--epic-link` (đều optional,
không default cố định ở tầng CLI — cố định "Medium"/"Sandbox_QC" là quyết định của UI web, không
phải của CLI, giống cách `--priority` hiện tại không tự default P3).

### 2. `service_jira.py` — đọc Epic Link của story, forward severity/environments/epic_link

Thêm field `epic_link` vào `_normalize_issue()` và `search()` (đọc từ
`f.get("customfield_10101")` — field kiểu Epic Link trả về thẳng string key hoặc `None`, không
cần helper riêng như `_username()`). Thêm `customfield_10101` vào tham số `fields=` của cả
`get_issue()` và `search()`.

`report_bug()` thêm tham số `severity=None, environments=None, epic_link=None`, forward nguyên
vào `jra.create_issue(...)`. Story không có Epic Link → `epic_link` rỗng/`None` → bỏ qua field,
bug tạo bình thường không gán epic.

### 3. Web route — `POST /jira/{key}/report-bug` thêm 3 field Form

```python
severity: str = Form("Medium"), environments: str = Form("Sandbox_QC"), epic_link: str = Form(""),
```
Forward vào `jsvc.report_bug(..., severity=severity, environments=environments,
epic_link=epic_link or None)`.

### 4. Template — 2 form (`jira_detail.html`, `jira_list.html`)

- Thêm hidden field `severity` (cố định "Medium"), `environments` (cố định "Sandbox_QC"),
  `epic_link` (giá trị `issue.epic_link`/`it.epic_link`, có thể rỗng).
- Ở `jira_list.html`, nút "Tạo bug" mỗi dòng thêm `data-epic-link="{{ it.epic_link }}"`,
  `openReportBug(button)` đọc thêm `button.dataset.epicLink` và populate hidden field tương ứng
  (cùng pattern đã có cho `assignee`/`assignee_username`).
- Dòng tóm tắt read-only trên form đổi thành:
  `Priority: P3 (Medium) · Severity: Medium · Environment: Sandbox_QC · Assignee: {{ issue.assignee }}`
  (Epic Link không hiển thị trên form — tự động ngầm, không cần user thấy trước khi tạo, vì đây
  chỉ là metadata phân loại, không ảnh hưởng nội dung bug).
- Description mặc định đổi thành:
  ```
  Test Environment: Sandbox_QC

  Steps to Observe:
  1. 
  2. 
  3. 

  Actual result:


  Expected result:

  ```
  Áp dụng đồng nhất cho cả 2 form, giữ đúng convention cũ (viết bằng entity nếu có ký tự đặc biệt
  — format mới này không còn dấu `<`/`>` nên không cần entity nữa).

## Error handling

Không đổi cơ chế lỗi hiện có — mọi lỗi tạo bug (thiếu field bắt buộc, giá trị field không hợp lệ)
vẫn hiện qua flash message HTTP error gốc từ Jira, đúng nguyên tắc "không che giấu lỗi" đã áp
dụng từ đầu. 3 field mới đều optional ở tầng Jira (`required: False` theo createmeta đã xác
nhận), nên không có rủi ro tạo bug fail vì thiếu field.

## Testing

- `service_jira.py`: bổ sung test xác nhận `epic_link` xuất hiện đúng trong `get_issue()`/
  `search()` khi có/không có Epic Link (tương tự pattern `assignee_username`).
- Route: bổ sung test xác nhận `report_bug()` được gọi với đúng `severity`/`environments`/
  `epic_link` (mock, không gọi Jira thật).
- Manual verify: mở 1 story thuộc 1 epic → xác nhận `epic_link` đúng epic key (không hiển thị
  trên UI, chỉ verify qua network tab/response Jira thật nếu bấm submit thật). Mở 1 story không
  thuộc epic nào → xác nhận vẫn tạo bug bình thường, không lỗi.
