# Điều chỉnh mặc định form "Report Bug" (Priority cố định, Description mẫu, Assignee tự động)

## Problem

Form "Report Bug" (cả ở trang chi tiết story `jira_detail.html` và modal trên trang list
`jira_list.html`, xem `docs/superpowers/specs/2026-09-07-jira-bug-from-story-design.md` và
`docs/superpowers/specs/2026-09-08-jira-list-create-bug-column-design.md`) hiện bắt user tự chọn
Priority, tự gõ Assignee, và tự viết Description từ đầu. Trong thực tế đội CE luôn dùng:
- Priority cố định P3 (Medium) cho mọi bug loại này.
- Assignee nên tự động lấy từ chính assignee của story đang test (người đang làm story đó là
  người phù hợp nhất để xử lý bug liên quan).
- Description luôn theo 1 format cố định (Test Environment / Steps to Observe / Actual result /
  Expected result) — hiện user phải tự nhớ và gõ lại mỗi lần.

## Phạm vi

Chỉ sửa **mặc định hiển thị của 2 form đã có** (trang chi tiết + modal list) và bổ sung 1 field
dữ liệu mới ở tầng service. Không đổi route, không đổi `report_bug()`, không đổi hành vi backend
— cả 2 vẫn nhận đúng 4 tham số `summary`/`description`/`priority`/`assignee` như cũ, chỉ khác
giá trị client gửi lên.

Ngoài phạm vi: không thêm UI cho user tự đổi Priority/Assignee trở lại (nếu cần đổi phải sửa
trực tiếp trên Jira sau khi tạo — chấp nhận được vì đây là giá trị mặc định hợp lý cho đa số
trường hợp).

## Kiến trúc

### 1. Priority — cố định P3 (Medium)

Cả 2 form: thay `<select name="priority">...5 option...</select>` bằng
`<input type="hidden" name="priority" value="P3 (Medium)">`. Không cần sửa route/service —
route vẫn nhận `priority` qua `Form(...)`, chỉ khác giá trị client luôn gửi cố định.

### 2. Description — nội dung mẫu sẵn trong textarea

Cả 2 form: đặt sẵn nội dung mặc định (text tĩnh, không phụ thuộc dữ liệu) bên trong
`<textarea name="description">`:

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

User tự sửa/thay thế nội dung này trước khi bấm submit. Ở modal list, `form.reset()` (đã có
trong `openReportBug()`) sẽ tự khôi phục lại đúng nội dung mẫu này mỗi lần mở dialog cho dòng
khác — vì đây là default value tĩnh trong HTML, không phải giá trị set bằng JS.

### 3. Assignee — tự lấy từ assignee thật của story, hiển thị read-only

`service_jira.py` hiện chỉ có tên hiển thị (`_person()` trả về `displayName` hoặc `name`), không
đủ để set đúng assignee cho bug mới (Jira Data Center cần **username** thật qua
`{"name": username}`, không phải display name). Thêm 1 helper mới:

```python
def _username(p):
    return (p or {}).get("name") or ""
```

Thêm field `assignee_username` (dùng `_username()`) vào:
- `_normalize_issue()` — dùng bởi `get_issue()` (trang chi tiết story).
- `search()` — dùng bởi trang list, thêm vào dict mỗi dòng kết quả.

Cả 2 nơi giữ nguyên field `assignee` (display name) đã có — không đổi hành vi hiển thị hiện tại
ở chỗ khác của trang, chỉ thêm field mới song song.

**Story không có assignee** → `assignee_username` rỗng → hidden field gửi chuỗi rỗng → route xử
lý y hệt cơ chế đã có (`assignee or None` → `None`) → bug mới cũng Unassigned, không set gì.

**Template — trang chi tiết story:**
```html
<input type="hidden" name="assignee" value="{{ issue.assignee_username }}">
<span class="muted" style="font-size:13px">Assignee: {{ issue.assignee }}</span>
```

**Template — modal trang list:** cần truyền cả username lẫn display name qua nút mỗi dòng. Đổi
cách truyền dữ liệu cho nút "Tạo bug" từ nối thẳng vào chuỗi JS trong `onclick` sang `data-*`
attribute (an toàn hơn — key Jira chắc chắn không chứa dấu nháy nên trước giờ ổn, nhưng tên
assignee là dữ liệu người dùng thật, có thể chứa dấu nháy đơn và làm hỏng chuỗi JS nếu nối thẳng):

```html
<button type="button" class="btn secondary small"
        data-key="{{ it.key }}"
        data-assignee-username="{{ it.assignee_username }}"
        data-assignee="{{ it.assignee }}"
        onclick="openReportBug(this)">Tạo bug</button>
```

`openReportBug(button)` đổi tham số từ nhận `key` (string) sang nhận cả `button` (element), đọc
`button.dataset.key` / `button.dataset.assigneeUsername` / `button.dataset.assignee`, set vào
hidden field `assignee` + 1 span read-only hiển thị tên (giống pattern hidden+span ở trang chi
tiết). Vẫn giữ đúng thứ tự `form.reset()` trước khi set các field khác (quy tắc đã có từ trước).

## Error handling

Không đổi gì — mọi lỗi tạo bug (create fail, link fail/warning) vẫn xử lý y hệt route hiện có.
Field `assignee_username` rỗng không phải lỗi, chỉ là trường hợp bình thường (story chưa gán ai).

## Testing

- Không cần test tự động mới cho phần template (đúng convention hiện có — UI thuần verify thủ
  công). Nếu thêm `_username()`/field `assignee_username` vào `service_jira.py`, có thể thêm 1-2
  test nhỏ xác nhận field mới xuất hiện đúng trong `get_issue()`/`search()` (không bắt buộc,
  nhưng nên có vì đây là logic thuần, dễ test).
- Verify thủ công: mở trang chi tiết 1 story có assignee → xác nhận form Report Bug hiển thị
  đúng tên assignee (read-only), Priority không còn dropdown (cố định P3), Description có sẵn
  template. Thử với 1 story Unassigned → xác nhận hiển thị "Unassigned" hoặc để trống hợp lý,
  không lỗi. Tương tự cho modal trên trang list — mở nút "Tạo bug" ở 1 dòng có assignee và 1 dòng
  Unassigned, xác nhận đúng dữ liệu từng dòng (đặc biệt quan trọng: đổi dòng phải đổi đúng theo,
  không dính dữ liệu dòng trước — do `data-*` đọc lại mỗi lần bấm nút, không có state cũ).
