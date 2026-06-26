# AI Support — CE Knowledge Base (ZaloPay)

Workspace Claude Code dành cho team **Customer Experience (CE)** của ZaloPay, tích hợp knowledge base nội bộ và kết nối trực tiếp Confluence/Jira để hỗ trợ nghiệp vụ CE.

---

## Tổng quan

| Thành phần | Mô tả |
|---|---|
| `ce-knowledge-base.skill` | Custom skill tra cứu kiến thức CE domain |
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

---

## Cấu trúc thư mục

```
ai-suport/
├── .claude/
│   └── settings.json          # Cấu hình Claude Code
├── ce-knowledge-base.skill    # Custom skill CE KB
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
