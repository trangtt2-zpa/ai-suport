# Merchant Operation Knowledge Assistant — Design

## Context

`ai-suport` hiện phục vụ team Customer Experience / User Operation (CE) qua `packages/ce_clients/` (CLI wrap
TestLink/Jira/Confluence/Out-App Ticket) và `apps/ce_workflow_agent/` (web app CE Agent). Team **Merchant Operation**
(cùng project Jira `PCPOP`, lọc bằng field `Workstream = "Merchant Operation"`, ~1,019 issue/107 Epic tính đến
2026-08-08) chưa có công cụ tương tự. Đây là việc đầu tiên mở domain mới: một app song song, bắt đầu từ tính năng
**trợ lý tri thức (Knowledge assistant)** — tra cứu Confluence domain Merchant qua chat, giống "CE Knowledge" của
`ce_workflow_agent` nhưng phạm vi và prompt khác.

Nguồn tri thức chính thức của domain Merchant là trang Confluence **"[Merchant] Merchant Platform"**
(`space PD`, `pageId 67704481`) — cây tài liệu "page tree v2" có 11 nhóm chủ đề (Onboarding, Merchant Management,
Payments & Refunds, Settlement/Reconciliation/Wallet, Agreement & Billing, Merchant Apps & Website, Internal Tools,
Soundbox, Data & Analytics, Operations & Support, Overview/Roadmap/Research/Reports) và archive, tổng ~1,043 trang
(theo `[Master] Merchant Operation — Product Requirement Coverage Register`, trang 347779421, crawl 2026-08-08).

## Scope (v1)

- **Trong phạm vi:** 1 app FastAPI mới `apps/merchant_workflow_agent/`, chỉ có tính năng Knowledge (route `/kb`,
  giống hệt cơ chế CE Knowledge: form hỏi → SSE stream câu trả lời từ Confluence + LLM).
- **Ngoài phạm vi v1:** TestLink, Jira ticket workflow, browser automation CS Tool/Merchant tool, bất kỳ tính năng nào
  khác của `ce_workflow_agent`. Các tính năng này có thể thêm ở spec/plan riêng sau, theo từng domain cụ thể khi có
  nhu cầu thật (không làm trước).
- Không tách thư viện dùng chung giữa 2 app ở bước này (xem mục "Quyết định" bên dưới).

## Kiến trúc

`apps/merchant_workflow_agent/` mirror tối thiểu cấu trúc `apps/ce_workflow_agent/`, chỉ giữ phần cần cho Knowledge:

```
apps/merchant_workflow_agent/
  app_paths.py          # APP_DIR, REPO_ROOT (copy nguyên mẫu từ ce_workflow_agent)
  app.py                # FastAPI app, session middleware, login/logout, include kb router — rút gọn, bỏ mọi route CE
  web_core.py           # templates (Jinja), render, flash, require_login, NotAuthenticated — copy nguyên mẫu
  routers/
    kb.py                # route GET /kb (trang), GET /kb/stream (SSE) — mirror apps/ce_workflow_agent/routers/kb.py
  services/
    service_confluence.py # wrap packages/ce_clients/confluence_api.py; CQL cố định ancestor=67704481
    llm.py                 # gọi `claude -p` headless, system prompt domain Merchant Operation
    assistant.py           # gather_context() — giữ hình dạng như CE
  templates/
    base.html, login.html, kb.html   # copy rút gọn, bỏ sidebar các tính năng CE không có ở app này
  static/style.css        # copy tối thiểu
  tests/
    test_kb_stream.py     # mirror test CE, mock Confluence + LLM
```

Dùng chung với `ce_workflow_agent`:
- `.env` ở gốc repo: `WEB_USER`, `WEB_PASSWORD`, `WEB_SECRET_KEY` (đăng nhập dùng chung một bộ, theo quyết định của
  user), `CONFLUENCE_URL`, `CONFLUENCE_API_TOKEN`.
- `packages/ce_clients/confluence_api.py` — gọi thẳng (import qua `sys.path.insert`, đúng pattern
  "Reused-CLI-as-library" đã có trong `CLAUDE.md`), không chép lại logic REST/Bearer auth.

Không dùng chung:
- `service_confluence.py`, `llm.py`, `assistant.py`, template, router — mỗi app giữ bản riêng vì khác phạm vi CQL,
  khác system prompt, khác UI; xem "Quyết định" bên dưới vì sao không tách gói chung ở bước này.

## Thành phần

### `services/service_confluence.py`

- Hàm `search_pages(query, limit=5)` và `get_page_text(page_id)` — copy nguyên logic cache (`_CACHE_TTL = 2*3600`)
  và `extract_keywords()` từ bản CE.
- Khác biệt duy nhất: CQL dùng `ancestor = 67704481` (cây con "Merchant Platform") thay vì `space in (PD, DOCS)` của
  CE. Việc giới hạn theo `ancestor` thay vì `space` là vì domain Merchant nằm chung `space PD` với toàn bộ nội dung
  khác của công ty — giới hạn theo `space` sẽ trả cả nội dung không liên quan.

### `services/llm.py`

- Giữ cơ chế gọi `claude -p --output-format stream-json --include-partial-messages` (không cần `ANTHROPIC_API_KEY`,
  dùng Claude Code CLI đã đăng nhập trên máy chạy app — cùng giới hạn như bản CE: chiếm quota cá nhân người vận
  hành, chỉ chạy được trên máy có Claude Code).
- `SYSTEM_PROMPT` viết lại cho domain Merchant Operation (Settlement/Reconciliation/Wallet, Merchant Management,
  Payments & Refunds, Agreement & Billing...) thay vì domain CE/CX.
- Giữ `normalize_markdown_lists()` và marker `===NGUỒN_ĐÃ_DÙNG===` + `_visible_answer()` y hệt bản CE.

### `routers/kb.py` + `templates/kb.html`

- `GET /kb` render form hỏi (không gọi LLM).
- `GET /kb/stream?q=` — SSE: `sources` (sau khi tra Confluence, ~0.5s nếu cache hit) → `delta` (text thô từ
  `claude -p`) → `done` (HTML đã render qua `_render_llm_markdown()`, danh sách nguồn đã lọc qua `_title_used()` —
  so khớp lỏng, không cần khớp tuyệt đối).
- UI tối giản: bỏ sidebar CE (Overview, Freeze, Recovery, ...), chỉ còn mục Knowledge.

### Đăng nhập

- `app.py` đọc `WEB_USER`/`WEB_PASSWORD`/`WEB_SECRET_KEY` từ cùng `.env` gốc như `ce_workflow_agent` — chạy app này
  trên port khác (vd 8801) cùng lúc với `ce_workflow_agent` (8800), không xung đột.

## Data flow

```
Browser → GET /kb                       → render form (kb.html)
Browser → GET /kb/stream?q=<câu hỏi>    → SSE:
  1. event "sources"  — service_confluence.search_pages() (CQL ancestor=67704481, cache 2h)
  2. event "delta"*N  — llm._stream_claude() raw text, marker-length tail bị giữ lại chưa hiện
  3. event "done"     — HTML render xong + danh sách trang đã dùng thật (_title_used())
```

## Xử lý lỗi

- Confluence lỗi/timeout: trả event `sources` rỗng, LLM vẫn trả lời dựa trên context ít hơn hoặc báo không tìm thấy
  tài liệu — không chặn toàn bộ luồng (giữ hành vi như CE).
- `claude -p` lỗi (máy không có Claude Code đăng nhập, hoặc hết quota): báo lỗi rõ ràng trong khung chat, không
  crash server.
- Markdown model viết thiếu dòng trống trước list: `normalize_markdown_lists()` xử lý trước khi render.

## Testing

- `tests/test_kb_stream.py`: mock `service_confluence.search_pages`/`get_page_text` và `llm._stream_claude`, kiểm
  tra thứ tự event SSE (`sources` → `delta` → `done`) và nội dung HTML trả về — mirror
  `apps/ce_workflow_agent/test_kb_stream.py`.
- Lệnh chạy: `.venv/bin/python -m unittest discover -s apps/merchant_workflow_agent -p 'test_*.py'` (thêm vào quy
  ước testing chung, tương tự lệnh hiện có cho `ce_workflow_agent`).
- Không có test automation trình duyệt thật ở v1 (không có browser automation nào trong scope).

## Vận hành

- Chạy: `.venv/bin/uvicorn app:app --host 0.0.0.0 --port 8801 --app-dir apps/merchant_workflow_agent` (port 8801,
  khác `ce_workflow_agent` 8800, chạy song song được).
- Không có smoke/backup script riêng ở v1 (không có `.data/` cần sao lưu — Knowledge không ghi gì xuống đĩa ngoài
  cache in-process).

## Quyết định (và vì sao)

- **Không tách thư viện Knowledge dùng chung giữa 2 app (YAGNI):** mới có 2 nơi dùng (CE, Merchant), mỗi nơi khác
  CQL scope và system prompt. Tách gói chung bây giờ là trừu tượng hoá sớm, tăng chi phí hiểu code mà chưa có lợi ích
  rõ (không có nơi thứ 3 dùng). Khi có domain thứ 3 cần Knowledge assistant tương tự, cân nhắc tách
  `packages/ce_clients/knowledge_kb.py` nhận tham số `scope` (CQL) + `system_prompt`.
- **Dùng chung đăng nhập `WEB_USER`/`WEB_PASSWORD`:** theo yêu cầu của user — đơn giản hơn cho giai đoạn thử nghiệm
  nội bộ trước khi giao hẳn cho team Merchant Operation.
- **Giới hạn Confluence theo `ancestor=67704481` thay vì `space`:** domain Merchant nằm trong `space PD` dùng chung
  toàn công ty; giới hạn theo `space` như CE đang làm sẽ lẫn nội dung không liên quan merchant.
- **Không động tới Jira/TestLink ở v1:** để xác nhận giá trị của Knowledge assistant trước, tránh xây rộng khi chưa
  biết Merchant Operation team thật sự cần gì ở các tính năng khác (tương tự cách CE ngày xưa bắt đầu từ việc bọc
  CLI rồi mới có web app).

## Việc tiếp theo (ngoài phạm vi spec này)

- Xác nhận với Merchant Operation team: phạm vi Confluence đã đủ chưa, hay cần thêm không gian khác (vd `OP`,
  `ZTM`) — hiện spec này chỉ giới hạn đúng cây "Merchant Platform" trong `PD`.
- Khi có tín hiệu rõ về tính năng kế tiếp (Jira ticket, TestLink, hay một CS/Merchant Tool cụ thể cần tự động hoá),
  viết spec riêng theo đúng tiến trình brainstorming, không mở rộng trước.
