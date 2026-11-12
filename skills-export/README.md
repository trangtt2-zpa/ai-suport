# skills-export — bản sao lưu các skill của dự án

Nguồn thật của skill nằm ở `~/.claude/skills/<tên>/` (nơi Claude Code đọc). Thư mục này chỉ là **bản đóng gói
để lưu trong git** — đổi máy hoặc mất máy thì cài lại từ đây. File `.skill` là file zip, bên trong có thư mục
`<tên>/SKILL.md` (+ `references/`, `scripts/` nếu có).

| Skill | Dùng để |
|---|---|
| `ce-ticket-test-flow` | Luồng test trọn vẹn cho 1 ticket PCPOP: chuẩn bị, checklist, comment round, bug, verify, pass |
| `ce-ticket-report` | Sau khi test pass: execute case có sẵn trong plan là Passed trên build QC của TestLink, đặt SBQC Status, báo kết quả |
| `testaz-fast-work` | Làm việc với TestAZ tiết kiệm token (đối chiếu, đổi tên, gắn run profile hàng loạt) |
| `ce-knowledge-base` | Tra cứu kiến thức domain CE (KB cục bộ rồi Confluence/Jira) |
| `jira-ce` | Tạo/sửa/tìm/chuyển trạng thái ticket Jira của CE |
| `testlink-ce` | Plan, build, case, báo cáo kết quả TestLink (gọi `packages/ce_clients/testlink_api.py`) |
| `confluence-ce` | Tìm và đọc Confluence (chỉ đọc) |
| `release-readiness` | Phân tích project, rủi ro, test strategy, traceability |
| `automating-antd-apps` | Kỹ thuật Playwright cho giao diện Ant Design (dùng khi thêm module CS Tool) |
| `prompt-master` | Viết prompt tối ưu cho các công cụ AI |

## Cài lên máy mới

```bash
mkdir -p ~/.claude/skills
for f in skills-export/*.skill; do unzip -o -q "$f" -d ~/.claude/skills; done
```

Sau đó mở lại Claude Code. Skill `testlink-ce` ghi cứng đường dẫn `packages/ce_clients/testlink_api.py`, nên chạy Claude Code
từ thư mục gốc của repo này.

## Cập nhật bản sao lưu sau khi sửa skill

```bash
cd ~/.claude/skills
for n in ce-ticket-test-flow ce-ticket-report testaz-fast-work automating-antd-apps release-readiness prompt-master \
         ce-knowledge-base jira-ce testlink-ce confluence-ce; do
  rm -f <repo>/skills-export/$n.skill
  zip -q -r -X <repo>/skills-export/$n.skill "$n" -x "*.DS_Store" -x "*/__pycache__/*"
done
```

Không bỏ token/mật khẩu vào skill — các file này được commit lên GitLab.
