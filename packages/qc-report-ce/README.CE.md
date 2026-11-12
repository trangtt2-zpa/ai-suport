# qc-report-ce — bản CE (User Operation) của qc-report-cli

Clone từ `reference/qc-report-cli-master` (qc-report-cli của team Payment Core, `gitlab.zalopay.vn/paymentcoretest/agent/qc-report-cli`,
phiên bản gốc 0.1.0) rồi chỉnh cho ticket PCPOP. **Luồng giữ nguyên**: ticket phải đang `In Test` → chọn plan theo sprint → tạo/dùng lại build
→ tạo/dùng lại test case từ summary ticket → execute Passed → đặt `SBQC Status = PASSED` và đồng bộ Jira → chuyển Test Run liên kết sang
`Ready For Testing QC`. STG/PRD vẫn có trong code nhưng team CE tự làm, không dùng ở đây.

## Khác bản gốc

| | Payment Core | Bản CE |
|---|---|---|
| Tên plan (`src/shared/config.ts`) | `[PC][Payment Core] - Regression - Sprint …` | `[OPF][UO] - Regression - Sprint …` |
| Vị trí test case mới | suite `Squad PCP Payment Engine > TC-<năm>` | `--suite="A > B"` — đường dẫn suite dưới `Zalopay 2025 > 63 ES Product - Customer Experience` (CE chia suite theo tính năng) |
| Tên build | `<KEY> QC R`, `STG R`, `PRD R` | `<KEY> QC F`, `STG R`, `PRD F` (khớp 3 build skill `ce-ticket-test-flow` tạo ở giai đoạn 0) |
| Tạo build | tự tạo nếu thiếu | **không tạo** — báo lỗi nếu thiếu build (plan cũng chỉ chọn, không tạo) |
| `--test-case=TEST-xxx` | chỉ STG/PRD | **cả QC**: execute thêm các case có sẵn bên cạnh case tạo từ summary |
| Step của test case mới | không có | tạo case trước bằng `packages/ce_clients/testlink_api.py create-case --steps …` (skill `ce-ticket-report` làm), CLI tìm thấy trong cây suite và dùng lại |

Dấu phân cách `>` trong `--suite` vì tên suite có thể chứa `/` (vd `ZPA/ZPI`).

## Chạy

```bash
cd packages/qc-report-ce
bun install                      # lần đầu (cần Bun ≥ 1.3, Chrome)
cp .env.example .env             # điền QC_USER, QC_PASS, QC_OTP_SECRET, QC_JIRA_TOKEN, TESTLINK_BASE_URL, đường dẫn Chrome
bun run src/commands/run-testlink-qc.ts --environment=QC PCPOP-163765 2026.11.A \
  --suite="CXM & CSToolv4 > Thu hồi" --test-case=TEST-134000
```

Đóng cửa sổ Chrome dùng profile `TESTLINK_USER_DATA_DIR` trước khi chạy (profile không mở được hai lần).

## Trạng thái kiểm chứng

- ✅ `bun run typecheck` sạch; `bun test tests` 31 test pass (gồm test mới cho `--suite` và `--test-case` ở QC).
- ⚠️ **Chưa chạy thật trên TestLink**: phần điều khiển giao diện (`openSuite` trong `src/testlink/browser.ts`, mở cây suite theo đường dẫn)
  mới được viết, selector kế thừa từ bản Payment Core và chưa thử trên cây suite CE. Lần đầu chạy nên để `TESTLINK_HEADLESS` tắt, quan sát
  từng bước trên một ticket đã pass.
- Cần `.env` riêng cho CLI (không dùng `TESTLINK_API_KEY` của webapp) và tài khoản TestLink có label tester trên Jira Story.

`node_modules/` không commit: tạo bằng `bun install`.
