# Cột "Tạo bug" trên trang tìm kiếm Jira — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Cho phép tạo bug ngay từ trang kết quả tìm Jira (`/jira?jql=...`) qua 1 modal dùng
chung, không rời trang, không mất `jql`/`page` đang xem.

**Architecture:** Route `POST /jira/{key}/report-bug` (đã có) nhận thêm 1 field `next` optional
để redirect về đúng URL list thay vì luôn về trang chi tiết story. `jira_list.html` thêm 1 cột
nút "Tạo bug" mỗi dòng + 1 `<dialog>` dùng chung (style theo mẫu `.qtm-guide-dialog` đã có) được
JS populate theo dòng vừa bấm. Không viết cơ chế submit/fetch mới — form trong dialog là 1
`<form method="post">` thường, cơ chế intercept submit đã có sẵn trong `base.html` tự động fetch
ngầm + `document.write()` lại trang trả về.

**Tech Stack:** FastAPI route (Python), Jinja2 template, vanilla JS (`<dialog>` + `window.CEDialog`
đã có), CSS thuần (không thư viện UI).

## Global Constraints

- Route `/jira/{key}/report-bug` khi KHÔNG có `next` (hoặc `next` rỗng) phải giữ nguyên hành vi
  cũ — redirect về `/jira/{key}` — để form "Report Bug" trên trang chi tiết story (đã có từ
  trước, không sửa) tiếp tục hoạt động đúng như cũ.
- `next` chỉ được chấp nhận nếu bắt đầu bằng `/` và KHÔNG bắt đầu bằng `//` (chặn open-redirect
  qua protocol-relative URL) — không hợp lệ thì rơi về fallback `/jira/{key}`, không bao giờ raise
  lỗi.
- Danh sách priority phải khớp đúng 5 giá trị thật đã dùng ở form "Report Bug" trên trang chi
  tiết story: `P1 (Highest)`, `P2 (High)`, `P3 (Medium)` (mặc định), `P4 (Low)`, `P5 (Lowest)`.
- **Gotcha đã biết của repo này**: điều hướng trong app dùng `document.write()` để thay nội dung
  trang mà không reload thật (xem `base.html` dòng ~449-452, ~514-517) — khai báo `const`/`let` ở
  top-level `<script>` sẽ ném lỗi "redeclare" khi trang load lại lần 2 qua cơ chế này (đã từng vá
  lỗi này ở `feature_detail.html`/`quality_time_machine.html`). Mọi biến top-level trong `<script>`
  mới thêm ở `jira_list.html` phải dùng `var`, hàm dùng `function` declaration — không dùng
  `const`/`let`.
- Không viết code fetch/AJAX mới cho việc submit form trong dialog — dựa hoàn toàn vào listener
  `submit` chung đã có sẵn trong `base.html`.
- Test tự động chỉ áp dụng cho phần route (`apps/ce_workflow_agent` có unittest suite thật).
  Phần dialog/JS/CSS verify thủ công qua browser — đúng convention hiện có của repo cho thay đổi
  UI thuần (không có test JS trong dự án này).
- Chạy sau mỗi task: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`,
  `.venv/bin/python -m compileall -q apps/ce_workflow_agent`, `git diff --check`.

---

### Task 1: Route `next` param + `_safe_next` helper

**Files:**
- Modify: `apps/ce_workflow_agent/app.py:708-722` (route `jira_report_bug`)
- Test: `apps/ce_workflow_agent/test_jira_report_bug_route.py` (bổ sung test case)

**Interfaces:**
- Produces: `_safe_next(next_url: str, fallback: str) -> str` — hàm thuần, không phụ thuộc
  request/session.
- Modifies: route `jira_report_bug` thêm tham số `next: str = Form("")`, đích redirect đổi từ
  `f"/jira/{key}"` (hardcode) sang `_safe_next(next, f"/jira/{key}")`.

- [ ] **Step 1: Viết test trước, thêm vào cuối class `JiraReportBugRouteTest` trong
  `test_jira_report_bug_route.py` (trước dòng `if __name__ == "__main__":`)**

```python
    async def test_valid_next_redirects_there(self):
        request = _RequestStub()
        with patch.object(webapp.jsvc, "report_bug", return_value=("PCPOP-999", None)):
            response = await webapp.jira_report_bug(
                request, key="PCPOP-123", summary="S", description="D",
                priority="P3 (Medium)", assignee="",
                next="/jira?jql=project%3DPCPOP&page=2", user="qe",
            )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["location"], "/jira?jql=project%3DPCPOP&page=2")

    async def test_invalid_next_falls_back_to_detail_page(self):
        request = _RequestStub()
        with patch.object(webapp.jsvc, "report_bug", return_value=("PCPOP-999", None)):
            response = await webapp.jira_report_bug(
                request, key="PCPOP-123", summary="S", description="D",
                priority="P3 (Medium)", assignee="",
                next="//evil.com/steal", user="qe",
            )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["location"], "/jira/PCPOP-123")

    async def test_next_without_leading_slash_falls_back(self):
        request = _RequestStub()
        with patch.object(webapp.jsvc, "report_bug", return_value=("PCPOP-999", None)):
            response = await webapp.jira_report_bug(
                request, key="PCPOP-123", summary="S", description="D",
                priority="P3 (Medium)", assignee="",
                next="evil.com", user="qe",
            )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["location"], "/jira/PCPOP-123")

    def test_safe_next_accepts_relative_path(self):
        self.assertEqual(webapp._safe_next("/jira?jql=x", "/fallback"), "/jira?jql=x")

    def test_safe_next_rejects_protocol_relative(self):
        self.assertEqual(webapp._safe_next("//evil.com", "/fallback"), "/fallback")

    def test_safe_next_rejects_missing_leading_slash(self):
        self.assertEqual(webapp._safe_next("evil.com", "/fallback"), "/fallback")

    def test_safe_next_empty_uses_fallback(self):
        self.assertEqual(webapp._safe_next("", "/fallback"), "/fallback")
```

- [ ] **Step 2: Chạy test, xác nhận fail**

Run: `cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_jira_report_bug_route -v`
Expected: 4 test mới FAIL — `test_valid_next_redirects_there` và 2 test fallback FAIL vì
`response.headers["location"]` vẫn là `/jira/PCPOP-123` thay vì giá trị mong đợi (route chưa nhận
`next`); 4 test `test_safe_next_*` FAIL với `AttributeError: module 'app' has no attribute '_safe_next'`.

- [ ] **Step 3: Implement — thêm helper + sửa route trong `app.py` (thay thế đoạn dòng 708-722)**

```python
def _safe_next(next_url, fallback):
    if next_url.startswith("/") and not next_url.startswith("//"):
        return next_url
    return fallback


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

- [ ] **Step 4: Chạy lại test, xác nhận pass**

Run: `cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_jira_report_bug_route -v`
Expected: tất cả test (3 cũ + 7 mới = 10) PASS.

- [ ] **Step 5: Chạy toàn bộ suite + compileall + git diff --check**

Run:
```bash
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
.venv/bin/python -m compileall -q apps/ce_workflow_agent
git diff --check
```
Expected: tất cả pass, không lỗi compile, không lỗi whitespace.

- [ ] **Step 6: Commit**

```bash
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/test_jira_report_bug_route.py
git commit -m "feat: add optional next-redirect param to POST /jira/{key}/report-bug"
```

---

### Task 2: Modal + cột "Tạo bug" trên `jira_list.html`

**Files:**
- Modify: `apps/ce_workflow_agent/static/style.css` (thêm block CSS mới sau dòng 1513, trước
  `.qtm-guide-quick`)
- Modify: `apps/ce_workflow_agent/templates/jira_list.html`

**Interfaces:**
- Consumes: route `POST /jira/{key}/report-bug` với field `next` (Task 1) — form trong dialog
  POST tới đó, field `next` set bằng JS.
- Consumes: `window.CEDialog.open(id)` / `.close(id)` (đã có trong `base.html`).

- [ ] **Step 1: Thêm CSS mới vào `static/style.css`, chèn ngay sau dòng 1513 (`.qtm-guide-body p { ... }`
  kết thúc), trước dòng `.qtm-guide-quick {`**

```css
.report-bug-dialog {
  width: min(560px, calc(100vw - 32px));
  max-width: none;
  max-height: min(88vh, 900px);
  padding: 0;
  border: 0;
  border-radius: 18px;
  background: var(--card);
  color: var(--text);
  box-shadow: 0 28px 80px rgba(15, 23, 42, 0.28);
  overflow: hidden;
}
.report-bug-dialog::backdrop {
  background: rgba(15, 23, 42, 0.56);
  backdrop-filter: blur(3px);
}
.report-bug-shell {
  display: flex;
  flex-direction: column;
  max-height: min(88vh, 900px);
}
.report-bug-header {
  position: relative;
  padding: 22px 64px 18px 24px;
  border-bottom: 1px solid var(--border);
  background: linear-gradient(135deg, var(--brand-soft), var(--card));
}
.report-bug-header h2 {
  margin: 3px 0 6px;
  font-size: 20px;
}
.report-bug-close {
  position: absolute;
  top: 15px;
  right: 18px;
  width: 36px;
  height: 36px;
  padding: 0;
  border: 1px solid var(--border);
  border-radius: 50%;
  background: var(--card);
  color: var(--muted);
  font-size: 25px;
  line-height: 1;
  cursor: pointer;
}
.report-bug-close:hover {
  border-color: var(--brand);
  color: var(--brand);
}
.report-bug-body {
  padding: 22px 24px 28px;
  overflow-y: auto;
  overscroll-behavior: contain;
}
```

Thêm 2 dòng vào block `@media (max-width: 600px)` đã có (cạnh dòng `.qtm-guide-header { padding:
18px 54px 15px 18px; }` / `.qtm-guide-body { padding: 18px; }`):

```css
  .report-bug-header { padding: 18px 54px 15px 18px; }
  .report-bug-body { padding: 18px; }
```

- [ ] **Step 2: Sửa bảng kết quả trong `jira_list.html` — thêm cột mới**

Dòng 31, đổi:
```html
    <thead><tr><th>Type</th><th>Key</th><th>Summary</th><th>Status</th><th>Assignee</th><th>QC PIC</th><th>Quality flow</th></tr></thead>
```
thành:
```html
    <thead><tr><th>Type</th><th>Key</th><th>Summary</th><th>Status</th><th>Assignee</th><th>QC PIC</th><th>Quality flow</th><th>Tạo bug</th></tr></thead>
```

Dòng 49-52 (cell "Quality flow"), thêm ngay sau `</td>` đóng ô đó (trước `</tr>` ở dòng 53):
```html
        <td><button type="button" class="btn secondary small" onclick="openReportBug('{{ it.key }}')">Tạo bug</button></td>
```

Dòng 55, đổi `colspan="7"` thành `colspan="8"`.

- [ ] **Step 3: Thêm dialog + script vào cuối `jira_list.html`, ngay trước `{% endblock %}` (sau
  dòng 77, `</div>` đóng `jira-results-workspace`)**

```html

<dialog class="report-bug-dialog" id="report-bug-dialog" aria-labelledby="report-bug-title">
  <div class="report-bug-shell">
    <header class="report-bug-header">
      <h2 id="report-bug-title">Tạo Bug &amp; Link tới <span id="report-bug-key"></span></h2>
      <button class="report-bug-close" type="button"
              onclick="window.CEDialog.close('report-bug-dialog')" aria-label="Đóng">×</button>
    </header>
    <div class="report-bug-body">
      <form method="post" id="report-bug-form">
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
    </div>
  </div>
</dialog>

<script>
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

  var reportBugDialog = document.getElementById('report-bug-dialog');
  if (reportBugDialog) {
    reportBugDialog.addEventListener('click', function (event) {
      if (event.target === reportBugDialog) window.CEDialog.close('report-bug-dialog');
    });
  }
</script>
```

**Lưu ý khi viết**: `form.reset()` PHẢI chạy trước khi set `form.action`/`nextField.value` —
`reset()` xóa mọi field kể cả hidden field vừa set nếu set trước nó.

- [ ] **Step 4: Verify cú pháp + không phá vỡ trang khác**

Run: `.venv/bin/python -m compileall -q apps/ce_workflow_agent` (không liên quan HTML/CSS nhưng
xác nhận không lỡ phá cú pháp Python nào khác trong cùng lần sửa)
Run: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
Expected: không có test nào fail thêm so với sau Task 1 (đây là thay đổi HTML/CSS/JS thuần,
không đụng route/service nên không ảnh hưởng test).

- [ ] **Step 5: Verify thủ công qua browser**

Start server (nếu chưa chạy):
```bash
.venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent
```
Đăng nhập, mở `/jira?jql=project%3DPCPOP%20ORDER%20BY%20updated%20DESC`, xác nhận:
- Cột "Tạo bug" xuất hiện ở cuối bảng, mỗi dòng có nút.
- Bấm nút ở 1 dòng bất kỳ → modal hiện ra, tiêu đề hiển thị đúng key của dòng đó, form trống
  (không dính dữ liệu từ lần mở trước nếu đã thử dòng khác).
- Bấm nút X hoặc click ra ngoài modal (backdrop) → modal đóng, không submit gì.
- Điền summary/description bất kỳ, bấm "Tạo Bug" → **CẦN NGƯỜI VẬN HÀNH TỰ QUYẾT ĐỊNH CHẠY THẬT
  HAY KHÔNG** vì đây là hành động tạo issue thật trên Jira sản xuất (giống lưu ý đã có ở plan
  "Tạo Bug từ Story" trước đó) — nếu chạy thật, xác nhận sau khi submit trang quay lại đúng
  `/jira?jql=...` (giữ nguyên jql đang xem, không nhảy về trang mặc định), có flash message
  thành công, và bug xuất hiện thật trên Jira kèm link "Relates" tới đúng story của dòng đã bấm.

- [ ] **Step 6: Commit**

```bash
git add apps/ce_workflow_agent/static/style.css apps/ce_workflow_agent/templates/jira_list.html
git commit -m "feat: add per-row Report Bug modal to Jira search results list"
```
