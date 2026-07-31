
# AI Support — CE Knowledge Base (Zalopay)

Workspace Claude Code dành cho team **Customer Experience (CE)** của ZaloPay, tích hợp knowledge base nội bộ và kết nối trực tiếp Confluence/Jira để hỗ trợ nghiệp vụ CE.

> Phân biệt hai luồng: skill export `ce-knowledge-base` vẫn có KB local đóng gói;
> web app `apps/ce_workflow_agent` không dùng KB local mà truy vấn Confluence
> trực tiếp để tránh hai nguồn nội dung bị lệch.

---

## Tổng quan

| Thành phần | Mô tả |
|---|---|
| `skills-export/ce-knowledge-base.skill` | Custom skill tra cứu kiến thức CE domain |
| `skills-export/jira-ce.skill` | Custom skill thao tác Jira cho team CE |
| `skills-export/confluence-ce.skill` | Custom skill tìm kiếm/tra cứu Confluence cho team CE |
| `skills-export/testlink-ce.skill` | Custom skill thao tác TestLink cho team CE |
| MCP Atlassian | Kết nối Confluence & Jira của ZaloPay |
| `.claude/settings.json` | Cấu hình Claude Code cho project |

---

## Tính năng

- **Tra cứu KB nội bộ**: Tìm kiếm trong knowledge base CE local trước khi escalate
- **Escalate lên Confluence/Jira**: Tự động lấy tài liệu cập nhật nhất khi KB local không đủ
- **Hỗ trợ các nghiệp vụ CE**:
  - Help Center & Ticket management
  - CXM & Chatbot
  - Refund & Payment flow
  - SLA & Service catalog
  - Stakeholder communication
- **Jira CE**: Tạo/cập nhật ticket, tìm kiếm JQL, chuyển trạng thái, quản lý sprint
- **Confluence CE**: Tìm kiếm & tra cứu trang PRD/tech doc, duyệt cây trang, xem comment/lịch sử
- **TestLink CE**: Tra cứu test case, tạo plan/build, báo cáo kết quả, xem report

---

## Cài đặt

### Yêu cầu

- [Claude Code CLI](https://claude.ai/code) đã cài đặt
- Python 3.11+ (cho MCP Atlassian server)
- `mcp-atlassian` đã cài: `pip install mcp-atlassian`

### Bước 1 — Clone và vào thư mục

```bash
cd /path/to/ai-suport
```

### Bước 2 — Tạo file `.env`

Sao chép template và điền thông tin của bạn:

```bash
cp .env.example .env   # nếu có file mẫu
```

Nội dung `.env` cần có:

```env
# Confluence
CONFLUENCE_URL=https://confluence.zalopay.vn
CONFLUENCE_USERNAME=your_email@vng.com.vn
CONFLUENCE_API_TOKEN=your_confluence_token

# Jira
JIRA_URL=https://jira.zalopay.vn
JIRA_USERNAME=your_email@vng.com.vn
JIRA_API_TOKEN=your_jira_token
```

> **Lưu ý:** File `.env` đã được thêm vào `.gitignore`. Không commit token lên git.

### Bước 3 — Lấy Personal Access Token

**Confluence:**
1. Đăng nhập vào `https://confluence.zalopay.vn`
2. Vào **Profile → Personal Access Tokens → Create token**

**Jira:**
1. Đăng nhập vào `https://jira.zalopay.vn`
2. Vào **Profile → Personal Access Tokens → Create token**

### Bước 4 — Khởi động Claude Code

```bash
claude
```

MCP Atlassian sẽ được tự động kết nối khi Claude Code khởi động (cấu hình trong `.mcp.json`).

---

## Cách sử dụng

### Skill CE Knowledge Base

Skill được kích hoạt tự động khi hỏi về các chủ đề CE. Không cần gọi lệnh thủ công.

**Ví dụ câu hỏi:**

```
Quy trình xử lý refund của ZaloPay là gì?
SLA cho ticket loại P1 là bao nhiêu?
Chatbot đang support những intent nào trong Help Center?
Service catalog của team CE có những dịch vụ gì?
```

### Tích hợp Confluence/Jira

Claude Code có thể tìm kiếm, đọc và cập nhật tài liệu trực tiếp:

```
Tìm tài liệu về quy trình onboard merchant mới trên Confluence
Xem ticket JIRA-1234 và tóm tắt nội dung
Tìm các issue đang open của project CE trong Jira
```

### Skill Jira CE

Gọi `/jira-ce` hoặc mô tả yêu cầu liên quan đến Jira — skill tự nhận diện ý định.

**Ví dụ:**

```
Tạo bug ticket trong project CE: màn hình thanh toán bị trắng khi chọn ví
Xem các ticket đang In Progress của tôi trong CE
Chuyển CE-456 sang status Done
Thêm CE-789 vào sprint hiện tại
Tìm tất cả bug High priority của CE chưa xử lý
```

**Chức năng hỗ trợ:**

| Nhóm | Mô tả |
|---|---|
| Tạo ticket | `jira_create_issue`, `jira_batch_create_issues` |
| Cập nhật ticket | Assignee, priority, label, description |
| Tìm kiếm | JQL tự động từ ngôn ngữ tự nhiên |
| Transition | Chuyển status qua `jira_transition_issue` |
| Sprint & Board | Xem sprint, thêm issue, xem backlog |

---

### Skill Confluence CE

Gọi `/confluence-ce` hoặc mô tả yêu cầu tra cứu tài liệu — skill tự nhận diện ý định. Chỉ phục vụ tìm kiếm & đọc (không tạo/sửa/xoá trang).

**Ví dụ:**

```
Tìm tài liệu về luồng đóng tài khoản Out-app
Xem nội dung trang [System] CS Ticket
Trong space DOCS có những service nào được document cho CXM?
Ai comment gần nhất trên trang PRD Out-App Ticket Management?
```

**Chức năng hỗ trợ:**

| Nhóm | Mô tả |
|---|---|
| Tìm kiếm trang | `confluence_search` — ưu tiên giới hạn space `PD`/`DOCS` |
| Xem chi tiết trang | `confluence_get_page` (theo `page_id` hoặc `title`+`space_key`) |
| Duyệt cây trang | `confluence_get_space_page_tree`, `confluence_get_page_children` |
| Comment & lịch sử | `confluence_get_comments`, `confluence_get_page_history`, `confluence_get_page_diff` |
| Tìm theo tác giả | `confluence_search_user` |

---

### Skill TestLink CE

Gọi `/testlink-ce` hoặc mô tả yêu cầu liên quan đến TestLink — skill tự nhận diện ý định.

Script backend: `packages/ce_clients/testlink_api.py` (đọc credentials từ `.env`).

**Ví dụ:**

```
Xem danh sách test plan của project CE
Tạo test case mới: kiểm tra refund thất bại khi số dư không đủ
Báo cáo CE-T42 là Pass trong build v2.1
Xem report tỷ lệ pass/fail của plan hiện tại
Audit CI/CD coverage cho plan ID 123
```

**Chức năng hỗ trợ:**

| Nhóm | Lệnh script |
|---|---|
| Tra cứu | `list-projects`, `list-plans`, `list-builds`, `list-cases`, `get-case` |
| Tạo/cập nhật test case | `create-case`, `update-case` |
| Tạo test plan / build | `create-plan`, `create-build` |
| Báo cáo kết quả | `report-result`, `report-bulk` |
| Report & summary | `get-report`, `sync-report` |
| CI/CD audit | `audit-cicd` |

**Status codes:** `p` = Pass · `f` = Fail · `b` = Blocked

---

## Cấu trúc thư mục

```
ai-suport/
├── .claude/
│   └── settings.json          # Cấu hình Claude Code
├── apps/
│   └── ce_workflow_agent/      # Web app "CE Agent" (FastAPI) — kèm docs/features/ riêng của app
├── packages/
│   └── ce_clients/
│       ├── testlink_api.py    # Script backend cho TestLink CE
│       ├── jira_api.py        # Script backend cho Jira CE
│       └── confluence_api.py  # Script backend cho Confluence
├── skills-export/
│   ├── ce-knowledge-base.skill # Custom skill tra cứu KB CE
│   ├── jira-ce.skill           # Custom skill Jira CE
│   ├── confluence-ce.skill     # Custom skill tìm kiếm Confluence CE
│   └── testlink-ce.skill       # Custom skill TestLink CE
├── .mcp.json                  # Cấu hình MCP servers
├── .env                       # Credentials (không commit)
├── .gitignore
└── README.md
```

---

## Bảo mật

- Không commit file `.env` chứa token
- Personal Access Token của Confluence/Jira có thể bị revoke bất cứ lúc nào tại trang quản lý token
- Nếu token bị lộ, revoke ngay và tạo token mới

---

## Liên hệ

Team CE ZaloPay — `trangtt2@vng.com.vn`
