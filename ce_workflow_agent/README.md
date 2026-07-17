# CE Agent

Giao diện web cho team CE — gộp thao tác TestLink và Jira vào một chỗ, không cần CLI/Claude Code. Đây là bước mở rộng từ "Quick TestLink" (nay là section **TestLink** bên trong app này).

## Cài đặt

```bash
cd /Users/lap15188/Documents/ai-suport
python3 -m venv .venv        # nếu chưa có virtualenv
source .venv/bin/activate
pip install -r ce_workflow_agent/requirements.txt
```

## Cấu hình

Thêm vào file `.env` ở project root (đã có sẵn `TESTLINK_URL`, `TESTLINK_API_KEY`, `JIRA_URL`, `JIRA_USERNAME`, `JIRA_API_TOKEN`):

```
WEB_USER=admin
WEB_PASSWORD=<mật khẩu chung của team>
WEB_SECRET_KEY=<chuỗi ngẫu nhiên bất kỳ, dùng để mã hoá session cookie>
```

Lưu ý: `JIRA_API_TOKEN` là **Personal Access Token của Jira Data Center**, dùng qua Bearer auth (không phải Basic Auth email+token như Jira Cloud).

## Chạy

```bash
cd /Users/lap15188/Documents/ai-suport
uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir ce_workflow_agent
```

Sau đó:

- Truy cập từ máy bạn: http://localhost:8800
- Truy cập từ máy khác trong cùng VPN nội bộ: `http://<IP máy bạn>:8800` (lấy IP bằng `ipconfig getifaddr en0` trên Mac)

Đăng nhập bằng `WEB_USER` / `WEB_PASSWORD` đã cấu hình ở trên.

## Cấu trúc

- `service.py` — tái sử dụng logic XML-RPC từ `testlink_api.py` (không đụng vào CLI gốc), trả về dữ liệu thay vì print/exit.
- `service_jira.py` — tái sử dụng logic REST từ `jira_api.py`, chuẩn hoá dữ liệu (issue, comment) cho template.
- `app.py` — FastAPI app: session login, routes cho từng nhóm chức năng (TestLink + Jira).
- `templates/` — giao diện Jinja2 (không cần build frontend riêng).
- `static/style.css` — CSS thuần, không phụ thuộc framework ngoài.

## Chức năng hiện có

**Section TestLink:**

| Tab | Chức năng |
|---|---|
| Builds | Tạo 3 build QC/STG/PRD cho 1 task, tạo build đơn |
| Test Cases | Xem/lọc theo suite & build, thêm/xóa test case khỏi plan, tạo test case mới |
| Report | Xem tổng quan pass/fail/blocked theo plan hoặc theo build, chi tiết case fail/blocked |
| Report kết quả | Report 1 test case (pass/fail/blocked), report bulk qua JSON |
| CI/CD Audit | Coverage từng build, cảnh báo build chưa đạt 100% |

**Section Jira:**

| Trang | Chức năng |
|---|---|
| `/jira` | Tìm ticket theo JQL, xem nhanh theo key |
| `/jira/{key}` | Xem chi tiết ticket (mô tả, comment), thêm comment mới |

*(Xoá/cập nhật build TestLink đã bị bỏ khỏi UI — TestLink server không hỗ trợ 2 method này qua XML-RPC.)*

**Section CE Knowledge (Domain Knowledge Assistant):**

| Trang | Chức năng |
|---|---|
| `/kb` | Hỏi câu hỏi domain CE (kiến trúc, service, PRD) — Tier 1 trả lời từ `kb-customer-experience.md`, tự động escalate sang Confluence (Tier 2) khi KB local không có section nào khớp tiêu đề |

Kiến trúc 2 tầng (`assistant.py` điều phối):
- **Tier 1 — `service_kb.py`**: keyword search theo section trong KB local (không dùng vector DB, KB chỉ ~400 dòng).
- **Tier 2 — `service_confluence.py` + `confluence_api.py`**: chỉ kích hoạt khi KB local không có section nào khớp tiêu đề (`kbsvc.has_title_match()` trả về False). Search giới hạn trong space `PD`/`DOCS` (đúng 2 space chứa tài liệu CE theo KB) để tránh lôi nhầm nội dung ngoài phạm vi — đã test thấy search không giới hạn có thể ra kết quả không liên quan/nhạy cảm từ space khác.
- Query gửi lên Confluence dùng **từ khóa trích xuất** (`kbsvc.extract_keywords()`, ưu tiên từ kỹ thuật/có gạch nối như `owl-freeze-balance`), không phải nguyên câu hỏi — gửi nguyên câu dài thường ra 0 kết quả.

`llm.py` gọi `claude -p` (headless Claude Code) thay vì Anthropic API trực tiếp — không cần `ANTHROPIC_API_KEY`, nhưng đổi lại:
- Mỗi câu hỏi mất **~10-30s** (CLI khởi động lại mỗi lần gọi, lâu hơn nếu có escalate Confluence)
- Chỉ chạy được trên máy đã đăng nhập Claude Code
- Tính vào quota Claude cá nhân của người chạy server, không phải billing API riêng

Nếu sau này cần nhanh hơn/ổn định hơn cho nhiều người dùng cùng lúc, có thể chuyển `llm.py` sang gọi thẳng Anthropic API (cần thêm `ANTHROPIC_API_KEY` + package `anthropic`).

## Lộ trình tiếp theo

- Tính năng tự sinh checklist Feature/Regression test từ ticket Jira (ghép Jira + KB + `llm.py`), tích hợp thẳng vào `/jira/{key}`.

## Lưu ý bảo mật

- App KHÔNG có auth theo từng người dùng — chỉ 1 tài khoản chung cho cả team, phù hợp dùng nội bộ qua VPN, KHÔNG nên public ra internet.
- `.env` đã nằm trong `.gitignore`, không commit lên git.
