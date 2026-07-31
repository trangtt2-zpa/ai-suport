# AI Support — CE Quality Intelligence

Repository hỗ trợ Quality Engineering cho mảng Customer Experience (CE) của Zalopay. Sản phẩm
chính là **CE Agent**, một web app nội bộ kết nối Jira, Confluence, TestLink, Microsoft Teams
evidence và browser automation để đưa QE đi theo một luồng thống nhất:

`Jira → Phân tích rủi ro → Test Design → QE review/execution → Học sau phát hành`

## Thành phần chính

| Thành phần | Vai trò |
|---|---|
| `apps/ce_workflow_agent/` | Web app FastAPI/Jinja2 dành cho QE và CE |
| `packages/ce_clients/` | Client dùng chung cho Jira, Confluence, TestLink và Out-App Ticket |
| `.agents/skills/quality-time-machine/` | Skill release pre-mortem có risk model và report validator |
| `skills-export/*.skill` | Các skill đóng gói để tra cứu CE, Jira, Confluence và TestLink |
| `.env.example` | Template cấu hình, không chứa credential thật |
| `.gitlab-ci.yml` | Pipeline chạy unit test và compile check |

Skill `ce-knowledge-base` đóng gói một KB local và có thể mở rộng tìm kiếm qua connector.
Web app không dùng bản KB local này; CE Knowledge trên web truy vấn trực tiếp Confluence để
tránh hai nguồn nội dung bị lệch.

## Chức năng hiện tại

### Quality Intelligence

- **Quality Time Machine** đọc Jira story/task/bug mới và GitLab Merge Request, sau đó tìm
  evidence liên quan từ Jira, Confluence, TestLink, Teams đã đồng bộ và Quality Learning.
- Tách rõ sự kiện lịch sử, mối liên hệ với thay đổi hiện tại và giả thuyết rủi ro; không coi
  bug cũ là bằng chứng change hiện tại chắc chắn có lỗi.
- Chấm risk, sinh regression pack, lưu report theo fingerprint/version và cho phép phân tích lại.
- Dựng **Change Impact & Coverage Graph** theo luồng changed file → cơ chế tác động → giả thuyết
  rủi ro → test đề xuất. Liên kết suy luận được phân biệt với mapping risk → test trực tiếp;
  coverage chỉ phản ánh bước thiết kế, không phải bằng chứng test đã pass hoặc đủ điều kiện release.
- Ưu tiên tìm GitLab MR trong comment **Impact Analysis** của Jira; nếu không có MR hợp lệ thì
  quét toàn bộ comment, rồi đọc metadata, changed files và diff. Nếu ticket chưa có link, QE nhập
  MR/context thủ công. Context tham gia fingerprint nhưng không xuất hiện trực tiếp trên URL.
- UI chỉ có một hành động **Phân tích**; MR URL và context thủ công là hai nguồn tùy chọn trong
  mục **Bổ sung dữ liệu phân tích** và không được nhập đồng thời.
- Có thể chuyển đúng report version sang Test Design, đồng bộ regression pack lên Jira hoặc tạo
  test case trong TestLink sau thao tác xác nhận của người dùng.
- Ghi nhận kết quả thực tế sau release và tái sử dụng feedback có trace thành Quality Learning.

### Knowledge và Test Design

- **CE Knowledge** trả lời câu hỏi domain từ các trang Confluence liên quan trong space cho phép.
- **Test Design** kết hợp Jira description, Confluence và Quality Time Machine report có version
  để sinh checklist feature/regression.
- Coverage gate kiểm tra mapping rủi ro P0/P1 sang test; QE vẫn là người review, execute và quyết
  định release.
- Checklist có thể copy, chỉnh sửa, preview và đăng thành Jira comment sau khi xác nhận.

### Jira, TestLink và regression

- Tìm Jira bằng JQL, xem ticket/comment và điều hướng thẳng sang phân tích rủi ro hoặc Test Design.
- Quản lý TestLink plan, build, test case, execution result, report và CI/CD audit.
- Tài liệu Main Features cho CSTool/Inapp được render từ Markdown trong app.
- Mỗi Main Feature có tab **Data Test** với Test Data Factory: chọn scenario, nhập identifier,
  tạo data pack có TTL, data gaps, hướng dẫn chuẩn bị và checklist xác minh. Provider hiện là
  `SPEC_ONLY`, chưa gọi API tạo account/giao dịch/ticket thật và không cho chọn production.
  Pack chỉ chuyển sang `QE_VERIFIED` sau xác nhận thủ công và khi không còn data gap.
- Regression automation thật hiện có cho Out-App Ticket, Phong tỏa số dư, Thu hồi tiền,
  Thông tin tài khoản và TPE. UI phân biệt rõ automation thật với mô phỏng; kết quả mô phỏng
  không được dùng làm release evidence.

### Trải nghiệm xử lý tác vụ dài

- Bot đứng tại banner CE khi rảnh và di chuyển vào đúng content container khi trang đang xử lý.
- Loading chạy ngầm trong vùng kết quả, có nhạc nhẹ và nút hủy.
- CE Knowledge, Test Design, Quality Time Machine, Jira, TestLink và regression dùng chung cơ chế
  loading/cancel phù hợp với từng container.

## Cài đặt nhanh

Yêu cầu:

- Python 3.11+
- Quyền truy cập các hệ thống nội bộ tương ứng
- Claude Code CLI đã đăng nhập trên máy host để chạy các tính năng AI
- Chromium của Playwright nếu cần chạy browser regression

```bash
cd /path/to/ai-suport
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r apps/ce_workflow_agent/requirements.txt
python -m playwright install chromium
cp .env.example .env
```

Điền credential thật vào `.env`. Các biến bắt buộc để khởi động web gồm
`WEB_USER`, `WEB_PASSWORD` và `WEB_SECRET_KEY`; từng integration cần thêm credential tương ứng.
Xem cấu hình chi tiết tại [apps/ce_workflow_agent/README.md](apps/ce_workflow_agent/README.md).

## Chạy web app

```bash
.venv/bin/uvicorn app:app \
  --host 0.0.0.0 \
  --port 8800 \
  --app-dir apps/ce_workflow_agent
```

Mở `http://localhost:8800`. Route đúng của Quality Time Machine là
`http://localhost:8800/quality-time-machine`.

Máy khác trong cùng VPN có thể truy cập `http://<IP-máy-host>:8800`. Đây là mô hình chạy nội bộ
từ laptop; muốn có địa chỉ ổn định cần triển khai lên VM/server nội bộ luôn bật.

## Kiểm thử

```bash
.venv/bin/python -m unittest discover \
  -s apps/ce_workflow_agent \
  -p 'test_*.py'

.venv/bin/python -m compileall -q \
  apps/ce_workflow_agent \
  packages/ce_clients

git diff --check
```

GitLab CI chạy unit test và compile check bằng Python 3.11 cho mỗi pipeline.

## Cấu trúc repository

```text
ai-suport/
├── .agents/skills/
│   ├── find-skills/
│   └── quality-time-machine/
├── apps/ce_workflow_agent/
│   ├── app.py
│   ├── assistant.py
│   ├── llm.py
│   ├── service_*.py
│   ├── browser_*.py
│   ├── docs/features/
│   ├── templates/
│   ├── static/
│   └── test_*.py
├── packages/ce_clients/
│   ├── confluence_api.py
│   ├── gitlab_api.py
│   ├── jira_api.py
│   ├── outapp_ticket_api.py
│   └── testlink_api.py
├── skills-export/
├── .env.example
├── .gitlab-ci.yml
├── CLAUDE.md
└── README.md
```

## Skill exports

| Skill | Chức năng |
|---|---|
| `ce-knowledge-base.skill` | Tra cứu KB CE local và mở rộng sang nguồn Atlassian khi cần |
| `jira-ce.skill` | Tra cứu/tạo/cập nhật/transition Jira cho CE |
| `confluence-ce.skill` | Tìm kiếm và đọc tài liệu Confluence |
| `testlink-ce.skill` | Thao tác TestLink qua `packages/ce_clients/testlink_api.py` |

## Bảo mật và giới hạn

- Không commit `.env`, `.mcp.json`, session Playwright, SQLite runtime data hoặc credential.
- Nếu token/password từng xuất hiện trong Git history, phải revoke/rotate; xóa file ở commit mới
  không xóa secret khỏi lịch sử cũ.
- Web app dùng một tài khoản chung, chưa có RBAC/audit theo từng người dùng và không được public
  ra internet.
- Microsoft Teams trên web cần Microsoft Graph credential riêng; token của Teams connector trong
  Codex không được tái sử dụng cho web app.
- GitLab MR integration cần read-only API token; diff bị collapsed/too-large hoặc vượt giới hạn
  được báo thành data gap, không được hiểu là file không thay đổi.
- Report AI, risk score và coverage gate là decision support, không thay thế QE review, execution
  evidence hoặc release approval.

## Tài liệu chi tiết

Xem [CE Agent README](apps/ce_workflow_agent/README.md) để biết cấu hình integration, route,
luồng nghiệp vụ, browser automation, storage và vận hành.
