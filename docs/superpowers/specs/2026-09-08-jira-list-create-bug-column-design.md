# Cột "Tạo bug" trên trang tìm kiếm Jira

## Problem

Trang chi tiết 1 ticket Jira (`/jira/{key}`) đã có form "Report Bug" tạo bug + link tới ticket
đang xem (xem `docs/superpowers/specs/2026-09-07-jira-bug-from-story-design.md`). Nhưng để dùng
được, người dùng phải rời trang kết quả tìm kiếm (`/jira?jql=...`) và mở từng ticket một. Khi
đang duyệt nhiều story cùng lúc (vd sau 1 buổi test), việc phải nhảy qua lại giữa list và detail
chỉ để báo bug là bất tiện.

## Phạm vi

Thêm 1 cột **"Tạo bug"** vào bảng kết quả trang `/jira` (`templates/jira_list.html`), mỗi dòng có
1 nút mở modal tạo bug ngay tại chỗ — không cần rời trang, không mất trạng thái tìm kiếm
(`jql`, `page`) đang xem.

Ngoài phạm vi: không đổi hành vi form "Report Bug" đã có trên trang chi tiết story; không thêm
modal riêng cho mỗi dòng (dùng 1 modal dùng chung, JS populate theo dòng được bấm).

## Kiến trúc

### 1. Modal dùng chung trên `jira_list.html`

Copy cấu trúc/CSS của `_quality_time_machine_guide.html` + class `.qtm-guide-dialog` (đã có sẵn
trong `static/style.css`, gồm shell/header/close button/backdrop) sang 1 dialog mới, ví dụ
`report-bug-dialog`, đặt style riêng (không sửa `.qtm-guide-dialog` gốc — 2 dialog dùng class
CSS khác nhau dù layout giống nhau, tránh 1 sửa đổi ảnh hưởng cả 2 chỗ dùng).

Bên trong dialog là 1 `<form>` y hệt nội dung form "Report Bug" đã có ở `jira_detail.html`
(summary, description, priority select 5 giá trị P1-P5 mặc định P3 (Medium), assignee) — thêm 1
`<input type="hidden" name="next">` và 1 phần tử hiển thị key đang thao tác trong tiêu đề modal.

Mở/đóng dùng `window.CEDialog.open/close` đã có sẵn trong `base.html` — không viết cơ chế mở
modal mới.

### 2. Nút "Tạo bug" mỗi dòng + JS `openReportBug(key)`

Thêm cột `<th>Tạo bug</th>` vào bảng (cập nhật `colspan` của dòng "Không tìm thấy ticket nào"
tương ứng), mỗi dòng có:
```html
<button type="button" class="btn secondary small" onclick="openReportBug('{{ it.key }}')">Tạo bug</button>
```

`openReportBug(key)`:
1. `form.reset()` trước tiên (xóa dữ liệu lần mở trước).
2. Set `form.action = '/jira/' + encodeURIComponent(key) + '/report-bug'`.
3. Set text hiển thị key trong tiêu đề modal.
4. Set hidden field `next` = `window.location.pathname + window.location.search` (URL list đang
   xem, gồm cả `jql`/`page`) — **thực hiện sau `form.reset()`**, vì `reset()` xóa mọi input kể cả
   hidden field vừa set nếu set trước.
5. `window.CEDialog.open('report-bug-dialog')`.

Không viết code fetch/AJAX mới — cơ chế intercept submit form đã có sẵn trong `base.html`
(dòng ~464-528: bắt sự kiện `submit`, fetch ngầm, `document.write()` lại trang trả về, cập nhật
URL bằng `pushState`) tự động áp dụng cho form mới này vì nó cũng là 1 `<form>` POST thường,
không có `data-native-submit` hay `target`.

### 3. Route `POST /jira/{key}/report-bug` — thêm tham số `next` optional

Thêm `next: str = Form("")` vào signature route (`app.py`). Sau khi xử lý xong (thành công, cảnh
báo, hay lỗi), quyết định URL redirect:

```python
def _safe_next(next_url: str, fallback: str) -> str:
    if next_url.startswith("/") and not next_url.startswith("//"):
        return next_url
    return fallback

...
return RedirectResponse(url=_safe_next(next, f"/jira/{key}"), status_code=302)
```

Chặn `//...` để tránh open-redirect (trình duyệt hiểu `//evil.com` là URL tuyệt đối cùng scheme).
Form "Report Bug" trên trang chi tiết story (đã có từ trước) không gửi field `next` → `next=""`
→ rơi vào fallback `/jira/{key}` → **hành vi cũ giữ nguyên, không cần sửa gì ở form đó**.

## Error handling

Giữ nguyên toàn bộ error handling đã có của route (tạo bug fail → flash lỗi; tạo OK nhưng link
fail → flash cảnh báo; thành công → flash success) — chỉ đổi đích redirect, không đổi logic xử
lý. `_safe_next` fail-safe về `/jira/{key}` nếu `next` không hợp lệ, không bao giờ raise lỗi.

## Testing

- Unit test mới (hoặc bổ sung vào `test_jira_report_bug_route.py`): route với `next` hợp lệ (vd
  `/jira?jql=...&page=2`) → redirect đúng tới đó; `next` rỗng → redirect `/jira/{key}` (hành vi
  cũ); `next` là `//evil.com` hoặc không bắt đầu bằng `/` → redirect về `/jira/{key}` (fallback),
  không redirect tới giá trị độc hại.
- Phần modal/JS: verify thủ công qua browser (đúng convention UI hiện có của repo — không có
  test tự động cho JS trong dự án này) — mở `/jira?jql=...`, bấm "Tạo bug" ở 1 dòng, xác nhận
  modal hiện đúng key, submit xong quay lại đúng list/trang đang xem kèm flash message, không
  mất `jql`/`page` đã áp dụng.
