# CE Agent

CE Agent là web app nội bộ cho Quality Engineering và Customer Experience của Zalopay. App hợp
nhất CE Knowledge, Quality Time Machine, Test Design, Generate Test Plan, Jira, TestLink, tài liệu Main Features và
browser regression vào một giao diện FastAPI/Jinja2 duy nhất.

Luồng chất lượng được khuyến nghị:

`Jira search → Jira detail → Quality Time Machine → Risk-aware Test Design → QE review/execution → Post-release learning`

## Kiến trúc

| File/thư mục | Trách nhiệm |
|---|---|
| `app.py` | Entry point: FastAPI app, session, login/logout, include các router |
| `web_core.py`, `web_shared.py` | Render/login dùng chung; helper và cấu hình dùng chung giữa các router |
| `routers/` | Route theo nhóm URL (features + features_outapp/freeze/recovery/user_query/tpe/chat, data_test, overview, qc_report, test_plan, jira, kb, notes, plans, quality_time_machine, tc_requests, test_design, tools) |
| `config/` | Dữ liệu tĩnh: MAIN_FEATURES, REGRESSION_CASES, TC config, hướng dẫn dữ liệu test |
| `services/assistant.py` | Tìm context CE trực tiếp từ Confluence |
| `services/llm.py` | Gọi `claude -p` cho CE Knowledge, Test Design và release pre-mortem |
| `services/service.py` | Service TestLink XML-RPC |
| `services/service_jira.py` | Jira REST adapter |
| `services/service_confluence.py` | Confluence search/page adapter, có cache TTL |
| `services/service_test_plan.py` | Thu thập scope, chuẩn hóa JSON, preview và dựng Confluence Test Plan draft |
| `services/service_quality_time_machine.py` | Evidence collection, risk report, versioning, sync và learning |
| `services/service_gitlab.py` | Đọc và chuẩn hóa GitLab MR metadata/changed files/diff |
| `services/service_docs.py` | Parse tài liệu Markdown của Main Features |
| `services/service_outapp.py` | Direct API support cho Out-App Ticket |
| `automation/browser_*.py` | Browser automation thật cho các luồng CSTool |
| `docs/features/` | Knowledge/Test/Nguồn tài liệu của từng Main Feature |
| `templates/`, `static/` | Jinja2 UI, loading bot, CSS và favicon |
| `tests/test_*.py` | Unit/contract test cho QTM và loading UI |

CE Knowledge trên web không dùng KB local. App truy vấn trực tiếp Confluence để tránh nội dung
local và nguồn thật bị lệch. Skill export `ce-knowledge-base` ở repository root vẫn giữ KB local
cho workflow riêng của skill.

## Cài đặt

Yêu cầu Python 3.11+ và Claude Code CLI đã đăng nhập trên máy chạy server.

```bash
cd /path/to/ai-suport
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r apps/ce_workflow_agent/requirements.txt
cp .env.example .env
```

Nếu chạy browser regression:

```bash
python -m playwright install chromium
```

Luôn chạy app bằng Python/uvicorn trong `.venv` để dùng đúng phiên bản FastAPI/Starlette.

## Cấu hình

### Bắt buộc để khởi động

```env
WEB_USER=replace-me
WEB_PASSWORD=replace-me
WEB_SECRET_KEY=replace-with-a-long-random-value
```

App không khởi động nếu thiếu `WEB_PASSWORD` hoặc `WEB_SECRET_KEY`.

### Jira, Confluence và TestLink

```env
JIRA_URL=https://jira.zalopay.vn
JIRA_API_TOKEN=replace-me

CONFLUENCE_URL=https://confluence.zalopay.vn
CONFLUENCE_API_TOKEN=replace-me
CONFLUENCE_DRAFT_SPACE_KEY=~username

TESTLINK_URL=https://testlink.example.internal
TESTLINK_API_KEY=replace-me
```

Jira/Confluence nội bộ dùng Personal Access Token dạng Bearer. Không dùng Basic Auth kiểu Jira
Cloud và không ghi token trực tiếp vào README, source code hoặc Git remote URL.

### Generate Test Plan

Route `/test-plan` nhận Epic key/title, danh sách Jira ticket và link Confluence do QE xác định.
Bot tạo preview theo cấu trúc A–F của `Test Plan - Template`: overview, feature scope, regression,
test design Happy/Unhappy, entry/exit criteria, risk, assumption và dependency. Mỗi ticket đọc
thành công luôn xuất hiện trong scope; trạng thái thực thi và quality evaluation được giữ
`TODO/TBD`.

```env
CONFLUENCE_DRAFT_SPACE_KEY=~username
TEST_PLAN_CLAUDE_TIMEOUT_SECONDS=240
# Tuỳ chọn khi muốn dùng template cache khác
TEST_PLAN_TEMPLATE_PATH=
```

Tạo preview chỉ đọc Jira/Confluence. Nút `Tạo Confluence Draft` là write action riêng có xác nhận,
chỉ chấp nhận personal space key bắt đầu bằng `~` và không fallback sang publish nếu Confluence
không hỗ trợ `status=draft`. User tự mở Confluence và bấm Publish sau khi review.

### QC Report Automation

Route `/qc-report` tích hợp workflow từ `reference/qc-report-cli-master`. Trang web luôn chạy
preflight trước, sau đó mới cho phép user xác nhận thao tác ghi TestLink/Jira. Workflow hỗ trợ
QC, STG và PRD; STG/PRD có thể chọn TestLink case ID cụ thể. Các lần chạy lặp lại dùng lại plan,
build, test case và plan link mà CLI đã tạo.

Runtime cần Bun 1.3+, dependencies của CLI (`npm ci` trong folder reference), Chrome và:

```env
QC_USER=
QC_PASS=
QC_OTP_SECRET=
# Có thể bỏ trống nếu app đã có JIRA_API_TOKEN
QC_JIRA_TOKEN=
TESTLINK_CHROME_EXECUTABLE=/Applications/Google Chrome.app/Contents/MacOS/Google Chrome
QC_REPORT_TIMEOUT_SECONDS=900
```

Nút chạy chỉ xuất hiện khi preflight không có blocker. Workflow sẽ đánh Passed và sync Jira,
nên UI bắt buộc checkbox và hộp thoại xác nhận ngay trước khi chạy.

### Quality Time Machine

```env
QTM_CLAUDE_MODEL=haiku
QTM_CLAUDE_EFFORT=low
QTM_CLAUDE_TIMEOUT_SECONDS=90
QTM_CLAUDE_RETRY_TIMEOUT_SECONDS=60
QTM_TESTLINK_PROJECT=Zalopay
QTM_TESTLINK_PLANS_SCANNED=5

# Tuỳ chọn nếu cần đổi nơi lưu SQLite
QTM_CACHE_PATH=
```

QTM gọi Claude một lần với full evidence; khi timeout có thể retry bằng context rút gọn. Report
được cache theo fingerprint của Jira snapshot, evidence, model/analyzer và MR/diff context.

### GitLab Merge Request

```env
GITLAB_URL=https://gitlab.zalopay.vn
GITLAB_API_TOKEN=replace-me
GITLAB_API_TIMEOUT_SECONDS=20
QTM_GITLAB_MAX_DIFF_FILES=50
```

Token chỉ được gửi trong header `PRIVATE-TOKEN`, không gắn vào URL. Ưu tiên project/group access
token có scope `read_api` và chỉ cấp quyền trên những project QE cần phân tích. QTM dùng API lấy
MR metadata và endpoint `/diffs`; diff bị collapsed/too-large hoặc vượt giới hạn được ghi thành
data gap.

### Browser regression

Các biến thường dùng:

```env
# URL gốc CS Tool, dùng chung cho cả 5 browser_*.py — đổi 1 chỗ là đổi môi trường cho tất cả
CS_URL=https://qc-support.zalopay.vn/ce/master/v4

OUTAPP_TICKET_TEST_USER_ID=
OUTAPP_TICKET_TEST_ZNS_PHONE=
OUTAPP_TICKET_TEST_NEW_PHONE=
OUTAPP_TICKET_TEST_IMAGE_PATH=
OUTAPP_TICKET_SSO_EMAIL=

FREEZE_BALANCE_TEST_AMOUNT=1000
FREEZE_BALANCE_TEST_DAYS=30
FREEZE_BALANCE_TEST_OPTION_INDEX=1

MONEY_RECOVERY_TEST_AMOUNT=1000
MONEY_RECOVERY_TEST_DEPARTMENT=CS
MONEY_RECOVERY_TEST_TYPE_INDEX=3
MONEY_RECOVERY_TEST_MONEY_SOURCE=Ví
MONEY_RECOVERY_BULK_TEST_FILE=~/Downloads/filetest_Thu hồi hàng loạt.xlsx

USER_QUERY_TEST_INFO_TYPE=ZALOPAY_ID
TPE_TEST_INFO_TYPE=UserID
```

Cả 5 module `browser_*.py` (CSTool) dùng CHUNG 1 biến `CS_URL` — URL gốc vào CS Tool (mặc định
`https://qc-support.zalopay.vn/ce/master/v4` nếu không set). Mỗi module tự nối thêm path riêng
của feature đó (hardcode trong code, không qua env) vào sau `CS_URL` để ra URL deep-link cuối
cùng — đổi `CS_URL` (VD sang môi trường STG) là đổi được gốc cho tất cả feature cùng lúc.

Không commit Playwright state, session token, ảnh/chứng từ thật hoặc dữ liệu khách hàng.

## Chạy app

```bash
cd /path/to/ai-suport
.venv/bin/uvicorn app:app \
  --host 0.0.0.0 \
  --port 8800 \
  --app-dir apps/ce_workflow_agent
```

Truy cập:

- Máy host: `http://localhost:8800`
- Quality Time Machine: `http://localhost:8800/quality-time-machine`
- Máy khác cùng VPN: `http://<IP-máy-host>:8800`

Sau login, người dùng có thể chọn CE Knowledge, Main Features, Quality Time Machine, TestLink,
Jira, Test Design hoặc Notes từ sidebar. Notes lưu ghi chú cá nhân bằng SQLite, cho phép mở lại,
chỉnh sửa và tìm theo tiêu đề hoặc nội dung. Route `/` ưu tiên TestLink: nếu chỉ có một project, app chuyển
thẳng sang danh sách plan; nếu có nhiều project, app hiển thị trang chọn project.

Notes mặc định được lưu tại `.data/notes.sqlite3`; có thể đổi bằng `CE_NOTES_DB_PATH`. Note được
tách theo username đăng nhập. Không lưu credential, secret hoặc dữ liệu khách hàng thật trong note.

## Các chức năng

### CE Knowledge

Route: `/kb`

1. Trích keyword từ câu hỏi.
2. Tìm tối đa các trang liên quan trong Confluence, giới hạn phạm vi được service cho phép.
3. Lấy nội dung tối đa ba trang làm context.
4. Gọi Claude Code headless để trả lời chỉ từ context đã cung cấp.
5. Hiển thị riêng những nguồn model thực sự dùng.

Confluence là nguồn kiến thức duy nhất của web app và có cache TTL để giảm round-trip cho câu hỏi
lặp lại. Nếu tài liệu không đủ, model phải nói rõ thiếu evidence thay vì bịa.

### Main Features và regression

Route: `/features/{slug}`

| Nhóm | Slug | Tên hiển thị |
|---|---|---|
| CSTool | `outapp-ticket` | Quản lý chứng từ |
| CSTool | `freeze-balance` | Phong tỏa số dư |
| CSTool | `money-recovery` | Thu hồi tiền |
| CSTool | `user-query` | Thông tin tài khoản |
| CSTool | `tpe-transaction` | TPE - Thông tin giao dịch |
| Inapp | `submit-ticket` | Submit ticket |
| Inapp | `chatbot` | Chatbot |
| Inapp | `livechat` | Livechat |

Mỗi trang đọc file Markdown tương ứng trong `docs/features/`, gồm Knowledge, Test và nguồn tài
liệu. App kiểm tra độ cũ của tài liệu nguồn theo cache để QE biết khi nội dung có thể cần review.

Tab **Data Test** của cả tám feature sử dụng chung Test Data Factory trong
`service_test_data_factory.py`. QE chọn scenario và môi trường, nhập các identifier/điều kiện
đã có rồi tạo một pack có version, TTL, data gaps, cách chuẩn bị và checklist xác minh. Pack được
lưu trong `.data/test_data_factory.sqlite3`. Provider hiện là `SPEC_ONLY`: không gọi API tạo
account, giao dịch hoặc ticket thật, không cho dùng production và không được xem là bằng chứng
data đã sẵn sàng cho đến khi QE xác minh. Pack không còn gap có thể được đánh dấu
`QE_VERIFIED`; thao tác này chỉ ghi nhận review của QE, không giả lập execution của API tạo data.

Regression automation thật hiện có (nhóm CSTool, browser automation qua Playwright):

- Out-App Ticket: bảy case, hỗ trợ tạo ticket, submit chứng từ và kiểm tra/duyệt.
- Phong tỏa số dư: hai case browser automation.
- Thu hồi tiền: 14 case browser automation (TC-01→04, TC-16→25 — tạo ticket đơn lẻ, hành vi
  TransID, tạo hàng loạt, filter/export, và 10 case theo từng Loại yêu cầu) — 11/14 pass thật,
  2/14 fail thật chưa rõ nguyên nhân gốc (TC-02, TC-17), 1/14 pending (TC-03, đổi cách upload
  bulk sang file cố định, chưa verify sống lại).
- Thông tin tài khoản: ba case browser automation.
- TPE: hai case browser automation.

Nhóm Inapp (Submit ticket, Chatbot, Livechat) hiện **chưa có automation thật** — mobile app cần
driver riêng (Appium, đang setup, xem `automating-antd-apps`/skill mobile tương ứng khi hoàn
tất). Mỗi feature có sẵn 3 TC placeholder đúng format hiển thị của CSTool (test_data/test_steps
dạng bảng) nhưng KHÔNG có key `automated`, nên nút "▶ Run" chỉ mô phỏng Pass/Fail ngẫu nhiên
(`runTestCase()`) — không tạo execution/release evidence. Khi có automation thật cho 1 case,
thêm key `automated: "single"` (hoặc `true` nếu cần multi-step) và route tương ứng, giống cách
đã làm với 4 feature "single" của CSTool.

UI không còn gắn badge phân biệt "Automation thật"/"Mô phỏng UI" nữa (đã bỏ theo yêu cầu, vì
CSTool automation luôn chạy thật) — phân biệt case nào automation thật/case nào chỉ mô phỏng UI
giờ chỉ còn thể hiện qua việc case đó có key `automated` trong `REGRESSION_CASES` hay không,
không còn badge riêng trên UI.

Một số luồng SSO yêu cầu người chạy đăng nhập/xác thực thủ công ở cửa sổ Chromium lần đầu.
Nút hủy dừng request phía UI; cần kiểm tra trạng thái hệ thống trước khi chạy lại một thao tác
có side effect.

### Jira

| Route | Chức năng |
|---|---|
| `/jira` | Tìm ticket bằng JQL, phân trang và chuyển sang phân tích rủi ro |
| `/jira/{key}` | Xem description/comment, thêm comment, mở QTM hoặc Test Design |

JQL mặc định tập trung project `PCPOP`, Workstream `User Operation`, loại Epic và các trạng thái
đã hoàn tất. Có thể thay JQL trực tiếp trên UI.

### TestLink

| Route/khu vực | Chức năng |
|---|---|
| `/` | Chọn project hoặc chuyển thẳng nếu chỉ có một project |
| `/plans` | Danh sách active plan, search và phân trang |
| `/plans/new` | Tạo plan; plan `[OPF][UO]` tự thêm suite CE |
| Tab Builds | Tạo build đơn hoặc bộ QC/STG/PRD |
| Tab Test Cases | Lọc case, thêm suite vào plan và tạo test case |
| Tab Report | Tổng hợp Pass/Fail/Blocked |
| Tab Report kết quả | Report một case hoặc bulk |
| Tab CI/CD Audit | Kiểm tra coverage theo build |

TestLink server hiện tại không hỗ trợ `tl.deleteBuild` và `tl.updateBuild`, nên hai thao tác này
không xuất hiện trên UI. Một số method filter không hoạt động đúng chuẩn; `service.py` tự lọc ở
client. Dropdown suite giới hạn trong nhánh `63 ES Product - Customer Experience` để tránh duyệt
hàng nghìn suite.

### Quality Time Machine

Route: `/quality-time-machine`

QTM dùng cho story/task/bug mới và GitLab MR cần đánh giá trước release:

1. Đọc Jira change hiện tại và GitLab MR nếu được cung cấp.
2. Tìm historical evidence liên quan trong Jira, Confluence, TestLink và
   Quality Learning.
3. Tách `observed evidence → change connection → failure hypothesis`.
4. Tính risk priority theo rubric cố định và sinh regression pack.
5. Lưu report theo fingerprint/version để cùng snapshot cho cùng kết quả.

Kết quả gồm:

- Verdict `PASS`, `REVIEW`, `FAIL` hoặc `INSUFFICIENT_EVIDENCE`
- Change fingerprint và source coverage
- Risk heatmap, confidence, coverage, business impact và open questions
- Evidence ledger có trace
- Regression checklist có failure target
- Change Impact & Coverage Graph nối changed files, cơ chế tác động, risk và test. Graph hiển thị
  rõ cạnh heuristic so với mapping risk → test trực tiếp, cùng trạng thái
  `READY_FOR_QE_REVIEW`, `REVIEW_GAPS` hoặc `INSUFFICIENT_CONTEXT`.
- Analysis metadata, version, cache state và data gaps

Nguyên tắc:

- Thiếu evidence không đồng nghĩa không có rủi ro.
- Historical bug không chứng minh change hiện tại chắc chắn có bug.
- Hypothesis không được hiển thị như lỗi đã xác nhận.
- QTM là decision support; QE và release owner vẫn quyết định release.
- Coverage trong graph là design coverage, không chứng minh test đã chạy/pass hoặc sản phẩm đã
  sẵn sàng release.

Các khả năng bổ sung:

- **Guide** giải thích toàn bộ chỉ số và cách đọc report.
- **Phân tích lại** tạo report version mới thay vì ngẫu nhiên hóa cùng snapshot.
- **MR / diff context** cho phép dán changed files/diff/mô tả kỹ thuật; khi đã có context, report
  không còn ghi gap “chưa có MR/code”.
- **GitLab Merge Request integration** nhận MR URL hoặc `group/project!IID`, tự đọc metadata,
  branch, head SHA, changed files và diff; các dòng có dấu hiệu chứa secret được redacted trước
  khi gửi vào AI.
- Khi chưa có context thủ công, QTM ưu tiên comment Jira có nhãn **Impact Analysis**. Nếu không
  có MR hợp lệ tại đó, hệ thống quét toàn bộ comment theo thứ tự mới nhất và dùng link đầu tiên
  trong comment đầu tiên có MR hợp lệ. Nếu không tìm thấy hoặc không đọc được, form nhập MR thủ
  công vẫn luôn khả dụng.
- Form QTM có một nút chính **Phân tích**. GitLab MR URL và context thủ công được gom trong
  **Bổ sung dữ liệu phân tích**; người dùng chỉ chọn một nguồn cho mỗi lần phân tích.
- **Chuyển sang Test Design** mang theo đúng `qtm_version`.
- **Đăng Jira** và **Tạo TestLink cases** là write action có xác nhận, có sync audit và chống
  đồng bộ trùng theo report version/đích.
- **Post-release learning** lưu outcome thực tế, risk đã xảy ra và issue URL/ghi chú.

SQLite runtime mặc định:

- `.data/quality_time_machine.sqlite3`: report, feedback, sync audit và change context

Thư mục `.data/` không được commit.

### Test Design

Route: `/test-design`

Chế độ cơ bản dùng Jira description và Confluence. Chế độ risk-aware nhận thêm QTM report version:

1. Đọc đúng snapshot đã chọn.
2. Đưa P0/P1 risk, evidence và recommended regression pack vào prompt.
3. Yêu cầu checklist ghi risk ID.
4. Bổ sung deterministic test nếu model bỏ sót material risk.
5. Hiển thị coverage gate và giữ release gate ở trạng thái chờ QE execution.

Checklist có thể copy, chỉnh sửa, preview và đăng lên Jira sau hộp xác nhận. Coverage gate chỉ
xác nhận risk đã được map sang test; không xác nhận test đã chạy hoặc sản phẩm đủ điều kiện release.

## Loading bot và tác vụ dài

Bot nằm cùng banner **Customer Experience (CE)** khi rảnh. Khi một tác vụ có loading bắt đầu, bot
di chuyển xuống đúng content container của tác vụ và quay lại banner khi hoàn tất/hủy.

Cơ chế dùng chung hỗ trợ:

- Form submit, link navigation và manual `fetch`
- Loading nội vùng thay vì che toàn màn hình
- AbortController/nút hủy
- Thông báo tiến độ luân phiên
- Nhạc chill phát trong thời gian xử lý khi trình duyệt cho phép audio

CE Knowledge, Test Design và QTM luôn giữ loading trong workspace kết quả. Jira, TestLink và
regression cũng khai báo container riêng để không che phần nhập liệu không liên quan.

## LLM runtime

`llm.py` gọi `claude -p`, không gọi Anthropic API trực tiếp:

- CE Knowledge timeout mặc định 60 giây.
- Test Design timeout mặc định 150 giây.
- QTM timeout mặc định 90 giây và có retry rút gọn 60 giây.
- Chỉ máy host cần Claude Code đã đăng nhập; người dùng web khác không cần cài Claude Code.
- Request sử dụng quota Claude của tài khoản trên máy host.

Vì mỗi request khởi tạo CLI riêng, tác vụ AI có thể mất từ vài chục giây đến vài phút tùy lượng
context. Nếu chuyển sang API riêng trong tương lai, cần thiết kế lại authentication, quota,
timeout và secret management.

## Kiểm thử và CI

Chạy toàn bộ test:

```bash
.venv/bin/python -m unittest discover \
  -s apps/ce_workflow_agent \
  -p 'test_*.py'

.venv/bin/python -m compileall -q \
  apps/ce_workflow_agent \
  packages/ce_clients

git diff --check
```

Test suite hiện kiểm tra:

- QTM normalization, risk/test coverage, caching/versioning, MR context, sync audit và learning
- GitLab MR parsing, host validation, diff truncation và secret redaction
- Loading container, cancel contract và nhãn regression thật/mô phỏng

`.gitlab-ci.yml` dùng Python 3.11, cài dependencies rồi chạy unittest và compileall.

## Vận hành và bảo mật

- App chỉ có một tài khoản chung `WEB_USER`/`WEB_PASSWORD`, chưa có RBAC hay audit theo danh tính.
- Chỉ chạy trong VPN/mạng nội bộ; không public trực tiếp ra internet.
- Máy host phải bật, giữ VPN và giữ uvicorn chạy. Muốn ổn định cần VM/server nội bộ.
- Không commit `.env`, `.mcp.json`, SQLite `.data/`, Playwright state, token hoặc client secret.
- Rotate ngay credential từng xuất hiện trong log/Git history; commit xóa file không xóa lịch sử cũ.
- GitLab MR cần read-only API token riêng.
- Browser automation tạo dữ liệu/tác động thật trên hệ thống test; chỉ chạy với test account và
  kiểm tra trạng thái trước khi retry.
- Mọi AI output cần QE review. `PASS` không thay thế execution evidence, approval hoặc monitoring
  sau release.
