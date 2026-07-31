# CE Agent
https://claude.ai/code/artifact/9c5e8d97-9742-4349-bc24-d6e02f9d228f 

Giao diện web cho team Customer Experience (CE) của Zalopay — gộp TestLink, Jira, tài liệu domain và 2 trợ lý AI vào một chỗ, không cần dùng CLI/Claude Code trực tiếp. Đây là bản mở rộng từ "Quick TestLink" (nay là section **TestLink** bên trong app này).

## Cài đặt

```bash
cd /Users/lap15188/Documents/ai-suport
python3 -m venv .venv        # nếu chưa có virtualenv
source .venv/bin/activate
pip install -r apps/ce_workflow_agent/requirements.txt
```

> Luôn chạy server bằng `.venv/bin/uvicorn` (không dùng `uvicorn` global qua pyenv) — bản FastAPI/Starlette cài trong `.venv` mới tương thích với code hiện tại; dùng nhầm python global có thể lỗi `TypeError: Router.__init__() got an unexpected keyword argument 'on_startup'`.

## Cấu hình

Thêm vào file `.env` ở project root:

```
TESTLINK_URL=...
TESTLINK_API_KEY=...

JIRA_URL=https://jira.zalopay.vn
JIRA_API_TOKEN=...            # Personal Access Token (Bearer), KHÔNG phải Basic Auth kiểu Jira Cloud

CONFLUENCE_URL=https://confluence.zalopay.vn
CONFLUENCE_API_TOKEN=...      # Personal Access Token (Bearer), cùng cơ chế với Jira

WEB_USER=<username chung của team>
WEB_PASSWORD=<mật khẩu chung của team>
WEB_SECRET_KEY=<chuỗi ngẫu nhiên bất kỳ, dùng để mã hoá session cookie>

# Tuỳ chọn riêng cho Quality Time Machine
QTM_CLAUDE_MODEL=haiku
QTM_CLAUDE_EFFORT=low
QTM_CLAUDE_TIMEOUT_SECONDS=90
QTM_CLAUDE_RETRY_TIMEOUT_SECONDS=60
QTM_TESTLINK_PROJECT=ZaloPay       # Tuỳ chọn nếu TestLink có nhiều project
QTM_TESTLINK_PLANS_SCANNED=5       # Số plan gần nhất được quét để tìm execution evidence

# Microsoft Teams evidence cho Quality Time Machine (read-only)
# Cách 1: delegated token ngắn hạn, phù hợp chạy thử
TEAMS_GRAPH_ACCESS_TOKEN=...
# Cách 2: app registration nội bộ, phù hợp chạy lâu dài
TEAMS_TENANT_ID=...
TEAMS_CLIENT_ID=...
TEAMS_CLIENT_SECRET=...
QTM_TEAMS_SYNC_DAYS=30
QTM_TEAMS_MAX_MESSAGES_PER_SOURCE=50
```

## Chạy

```bash
cd /Users/lap15188/Documents/ai-suport
.venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent
```

Sau đó:

- Truy cập từ máy bạn: http://localhost:8800
- Truy cập từ máy khác trong cùng VPN nội bộ: `http://<IP máy bạn>:8800` (lấy IP bằng `ipconfig getifaddr en0` trên Mac)

Đăng nhập bằng `WEB_USER` / `WEB_PASSWORD` đã cấu hình — mặc định sau khi login sẽ vào thẳng **CE Knowledge**.

## Chia sẻ cho người khác dùng (không cần cài gì)

Người khác trong team **không cần cài đặt gì** — chỉ cần đang ở cùng VPN nội bộ công ty với máy đang chạy server:

1. Người chạy server (bạn) giữ máy **mở và giữ kết nối VPN**, terminal chạy `.venv/bin/uvicorn ...` không được tắt.
2. Lấy IP máy bạn: `ipconfig getifaddr en0` (Mac).
3. Gửi cho họ link: `http://<IP máy bạn>:8800`.
4. Họ đăng nhập bằng `WEB_USER` / `WEB_PASSWORD` chung của team (không phải tài khoản cá nhân).

**Giới hạn cần lưu ý:**

- Server chỉ sống khi máy bạn bật + đang chạy lệnh `uvicorn` — tắt máy/ngủ máy/đóng terminal là mọi người mất quyền truy cập.
- Toàn team dùng chung 1 tài khoản (`WEB_USER`/`WEB_PASSWORD`) — không phân biệt được ai đang thao tác gì trong log.
- Riêng tính năng **CE Knowledge** và **Test Design Assistant** chỉ chạy được khi máy bạn (máy chạy server) đã đăng nhập Claude Code — người dùng khác không cần cài Claude Code, chỉ máy host mới cần.

Nếu muốn có 1 địa chỉ cố định, luôn sẵn sàng (không phụ thuộc máy cá nhân bạn bật/tắt) — cần deploy `ce_workflow_agent` lên 1 máy chủ/VM nội bộ luôn bật thay vì chạy từ laptop.

## Cấu trúc

- `service.py` — tái sử dụng logic XML-RPC từ `testlink_api.py` (không đụng vào CLI gốc), trả về dữ liệu thay vì print/exit.
- `service_jira.py` — tái sử dụng logic REST từ `jira_api.py`, chuẩn hoá dữ liệu (issue, comment) cho template.
- `service_confluence.py` — tra cứu Confluence (qua `confluence_api.py`), là nguồn kiến thức CE duy nhất; cache TTL 2 giờ cho search/page.
- `service_docs.py` — parse các file Markdown tài liệu Main Feature (`# Knowledge` / `# Test` / `# Nguồn tài liệu`).
- `assistant.py` — điều phối gọi Confluence cho CE Knowledge (không còn KB local).
- `llm.py` — bọc `claude -p` (headless Claude Code), dùng chung cho CE Knowledge và Test Design Assistant.
- `app.py` — FastAPI app: session login, toàn bộ route.
- `templates/` — giao diện Jinja2 (không cần build frontend riêng), `templates/tabs/` là các tab con của trang chi tiết Test Plan.
- `static/style.css` — CSS thuần (theme xanh Zalopay, có dark mode), `static/favicon.svg` — logo.

## Chức năng hiện có

### TestLink

| Trang | Chức năng |
|---|---|
| `/plans` | Danh sách Test Plan, tìm theo tên (mặc định lọc `[OPF][UO]`), phân trang 10 dòng/trang |
| `/plans/new` | Tạo Test Plan mới — **nếu tên plan chứa `[OPF][UO]`**, tự động thêm toàn bộ test case thuộc suite "63 ES Product - Customer Experience" (và suite con) vào plan vừa tạo |
| Tab Builds | Tạo 3 build QC/STG/PRD cho 1 task, tạo build đơn |
| Tab Test Cases | Lọc theo suite (cây lồng nhau, chỉ hiện suite trong nhánh CE để tối ưu tốc độ) & build; ẩn case status "Not Run"; thêm toàn bộ case của 1 suite vào plan; tạo test case mới |
| Tab Report | Tổng quan pass/fail/blocked theo plan hoặc theo build |
| Tab Report kết quả | Report 1 test case (pass/fail/blocked), report bulk qua JSON |
| Tab CI/CD Audit | Coverage từng build, cảnh báo build chưa đạt 100% |

Nếu chỉ có **1 project** trong TestLink, vào `/` sẽ tự động redirect thẳng vào `/plans` (bỏ qua trang chọn project).

*(Xoá/cập nhật build, và xoá test case khỏi plan đã bị bỏ khỏi UI — TestLink server hiện tại không hỗ trợ các method này qua XML-RPC, hoặc team chủ động không cần dùng.)*

### Jira

| Trang | Chức năng |
|---|---|
| `/jira` | Tìm ticket theo JQL — mặc định lọc `Workstream = User Operation`, loại Epic, `QC PIC`/assignee cụ thể, loại trừ status Done/Closed/Live/Cancelled. Có gợi ý field/hàm JQL bên dưới ô tìm. Cột: Type, Key, Summary, Status, Assignee, QC PIC. Phân trang 10 dòng/trang |
| `/jira/{key}` | Xem chi tiết ticket (mô tả, comment), thêm comment mới |

### CE Knowledge (Domain Knowledge Assistant)

`/kb` — hỏi câu hỏi domain CE (kiến trúc, service, PRD). `assistant.py` gọi thẳng `service_confluence.py` — không còn KB local (trước đây có nhưng nội dung chỉ copy tay từ chính Confluence nên bỏ để tránh 2 nguồn lệch nhau). Search giới hạn trong space `PD`/`DOCS` để tránh lôi nhầm nội dung nhạy cảm từ space khác, có cache TTL 2 giờ để câu hỏi lặp lại không tốn round-trip API.

### Main Features (tài liệu tổng hợp tĩnh)

Sidebar "Main Features" chia 2 nhóm, mỗi trang `/features/{slug}` render sẵn 1 file `.md` trong `docs/features/` của app này (không gọi AI, không đổi theo câu hỏi):

**CSTool**: Quản lý chứng từ, Phong tỏa số dư, Thu hồi tiền, Thông tin tài khoản, TPE - Thông tin giao dịch
**Inapp**: Submit ticket, Chatbot, Livechat

Mỗi file gồm `# Knowledge` (Tổng quan, Kiến trúc & Service, API Endpoints, Database) → `# Test` (quy trình test qua CS Tool/CXM Tool, case cần lưu ý) → `# Nguồn tài liệu`.

### Test Design Assistant

`/test-design` — nhập 1 Jira ticket key (vd `PCPOP-152927`) → tự động:

1. Lấy summary/description ticket qua Jira API
2. Tìm nội dung Confluence liên quan (dùng chung `assistant.gather_context`)
3. Gọi LLM sinh checklist theo đúng format chuẩn của team: **1/ Feature test** / **2/ Regression test**
4. Hiển thị kèm nguồn đã dùng, có nút **📋 Copy** để dán thẳng vào comment Jira

Chỉ hiển thị để xem/copy — không tự động post lên Jira.

Khi đi từ Quality Time Machine bằng nút **Chuyển sang Test Design**, URL mang theo
`qtm_version` và Test Design chuyển sang chế độ risk-aware:

1. Đọc đúng Quality Time Machine report version đã chọn
2. Đưa P0/P1 risk, evidence và recommended regression pack vào prompt
3. Yêu cầu mỗi test ghi rõ risk ID (`[R1]`, `[R2]`...)
4. Tự bổ sung deterministic test còn thiếu nếu LLM bỏ sót material risk
5. Hiển thị coverage gate và giữ release gate ở trạng thái chờ QE review/execution

Coverage gate chỉ xác nhận risk đã được map sang test; không tự thay thế quyết định release.

### Quality Time Machine

`/quality-time-machine` — nhập Jira feature/story để chạy release pre-mortem read-only:

1. Đọc current change và tạo change fingerprint
2. Tìm bug/incident liên quan trong Microsoft Teams, Jira, RCA/tài liệu trong Confluence và lịch sử execution trong TestLink
3. Tách historical evidence, change connection và failure hypothesis
4. Tính risk score/priority theo rubric cố định
5. Sinh regression pack có chỉ rõ failure mà từng test có thể bắt

Kết quả gồm verdict `PASS` / `REVIEW` / `FAIL` / `INSUFFICIENT_EVIDENCE`, risk heatmap,
source coverage, evidence ledger và checklist có thể copy.

- Report được cache theo fingerprint của Jira/evidence/model/analyzer. Cùng snapshot trả đúng cùng
  một kết quả; nút **Phân tích lại** tạo report version mới.
- Khu vực **Post-release learning** ghi nhận rủi ro bắt trúng, bỏ sót và release không có issue;
  dashboard tổng hợp learning rate từ các release đã được QE đối chiếu.
- Feedback đã được QE xác nhận được tái sử dụng thành nguồn **Quality Learning** có trace cho
  những ticket tương tự sau này; đây là vòng lặp học từ kết quả thực tế, không phải model tự bịa.
- Có thể đăng regression pack lên Jira hoặc tạo test case trong TestLink sau khi người dùng xác nhận.
  Mỗi report version/đích có audit chống đồng bộ trùng.
- QE có thể dán changed files, diff hoặc mô tả MR vào **MR / diff context**. Nội dung được lưu
  bằng context ID nội bộ, tham gia fingerprint và không xuất hiện trực tiếp trên URL.

Teams chỉ đọc allowlist dành cho CE: các channel General/Bug Report/Emergency/Issues của
`Zalopay Production Communication Channel` và hai group `BUG_CSTOOL`,
`Submit ticket - Urgent`. Adapter chỉ lưu message có đồng thời tín hiệu bug/incident và
phạm vi CE; không lưu tên người gửi. Token của Teams connector trong Codex không được chia sẻ
cho web app, vì vậy host web cần cấu hình Microsoft Graph riêng.

Để kích hoạt Teams trên web, sao chép `.env.example` thành `.env`, chọn một trong hai cách
xác thực ở trên và nhờ admin Microsoft 365 cấp quyền đọc đúng các nguồn allowlist. Khi trạng
thái trên trang báo đã kết nối, QE vẫn phải bấm **Đồng bộ Teams** để nạp bug signal vào cache
cục bộ. Không đưa token hoặc client secret vào GitLab repository.

Giới hạn còn lại: chưa tự đọc MR/diff từ code host; nguồn này hiện cần dán context.

### Quality workflow khuyến nghị

`Jira search → Jira detail → Quality Time Machine → Risk-aware Test Design → QE review/execution → Post-release learning`

- Trang Jira Search có action **Phân tích rủi ro** trên từng ticket.
- Jira Detail ưu tiên Quality Time Machine; Test Design cơ bản vẫn tồn tại cho trường hợp không có report.
- Quality Time Machine truyền report version sang Test Design để tránh dùng nhầm snapshot.
- Chỉ khi coverage, open questions và execution đều đạt thì QE mới cân nhắc release.

### `llm.py` — cách CE Knowledge và Test Design Assistant sinh câu trả lời

Gọi `claude -p` (headless Claude Code) thay vì Anthropic API trực tiếp — không cần `ANTHROPIC_API_KEY`, nhưng đổi lại:

- Mỗi câu hỏi mất **~10-30s** (CE Knowledge) hoặc **~1-2 phút** (Test Design Assistant, checklist dài hơn) — CLI khởi động lại mỗi lần gọi
- Chỉ chạy được trên máy đã đăng nhập Claude Code
- Tính vào quota Claude cá nhân của người chạy server, không phải billing API riêng

Nếu sau này cần nhanh hơn/ổn định hơn cho nhiều người dùng cùng lúc, có thể chuyển `llm.py` sang gọi thẳng Anthropic API (cần thêm `ANTHROPIC_API_KEY` + package `anthropic`).

## Giới hạn đã biết của TestLink server này

Một số method XML-RPC chuẩn không được server này hỗ trợ hoặc có hành vi khác chuẩn — đã xử lý (workaround) trong `service.py`:

- `tl.deleteBuild` / `tl.updateBuild` — không tồn tại → đã bỏ khỏi UI.
- `tl.getTestPlanByID` — không tồn tại → lấy tên plan bằng cách lọc từ `getProjectTestPlans`.
- `getTestCasesForTestPlan` — tham số `testsuiteid`/`buildid` bị **bỏ qua**, luôn trả toàn bộ case của plan → phải tự lọc phía client (theo suite: đối chiếu với `getTestCasesForTestSuite`; theo build: lọc theo field `exec_on_build`).
- `getTestSuitesForTestSuite` — không có tham số `deep` hoạt động thật, phải tự duyệt đệ quy; và tùy số lượng phần tử trả về `''` / dict phẳng 1 suite / dict nhiều suite theo id (xử lý ở `_as_suite_list()`).
- Project TestLink có ~9,000 suite tổng cộng — duyệt đệ quy toàn bộ mất hàng chục phút, nên dropdown chọn suite (thêm/tạo test case) chỉ giới hạn trong nhánh **"63 ES Product - Customer Experience"** (cache 6 giờ) thay vì toàn project.

## Lưu ý bảo mật

- App KHÔNG có auth theo từng người dùng — chỉ 1 tài khoản chung cho cả team, phù hợp dùng nội bộ qua VPN, KHÔNG nên public ra internet.
- `.env` và `.mcp.json` đã nằm trong `.gitignore`, không commit lên git.
