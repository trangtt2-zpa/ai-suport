# Merchant Ops Agent

Web app nội bộ cho team Merchant Operation — trợ lý tri thức (Knowledge/KB) tra
cứu Confluence cây con "[Merchant] Merchant Platform" (ancestor page id
`67704481`, space PD). Kiến trúc mirror `apps/ce_workflow_agent`'s `/kb` 1-1 (xem
`docs/superpowers/specs/2026-12-14-merchant-operation-knowledge-assistant-design.md`),
scope khác: CQL `ancestor = 67704481` thay vì `space in (PD, DOCS)`.

v1 chỉ có Knowledge assistant — không có TestLink/Jira/automation.

## Chạy

```bash
cd /Users/lap15188/Documents/ai-suport
source .venv/bin/activate
.venv/bin/uvicorn app:app --host 0.0.0.0 --port 8801 --app-dir apps/merchant_workflow_agent
```

Dùng chung `.env` ở repo root với `ce_workflow_agent` (`WEB_USER`/`WEB_PASSWORD`/
`WEB_SECRET_KEY`/`CONFLUENCE_URL`/`CONFLUENCE_API_TOKEN`).

## Test

```bash
.venv/bin/python -m unittest discover -s apps/merchant_workflow_agent -p 'test_*.py'
```
