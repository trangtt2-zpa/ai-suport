# Link Bank cho user test — Data Test tab

## Problem

Trang "Data Test" (`apps/ce_workflow_agent/templates/data_test.html` + `/data-test/*` routes trong
`app.py`) hiện cho phép tạo user gRPC, set KYC, set NFC, nạp tiền ví/MMF — nhưng không có cách nào
liên kết (link) 1 tài khoản ngân hàng ảo vào user test. Nhiều kịch bản QC (Freeze Balance, Thu hồi
tiền, TPE Transaction...) cần user đã có sẵn 1 bank/card liên kết mới test được, và hiện phải làm
thủ công qua CS Tool/app thật.

Project `flexauto` (repo riêng, `/Users/lap15188/Documents/Automation/flexauto`) đã có sẵn luồng
này (`services/BankServices.py`, dùng cho bank-simulator health check). Yêu cầu: port luồng đó vào
`ai-suport`'s Data Test tab, ở dạng đơn giản nhất — không cần cài gì thêm ở máy user, gọi thẳng API
QC thật.

## Non-goals

- **Không xử lý NAPAS/CyberSource redirect.** Các bank type `ACCOUNT` cần xác thực qua OTP redirect
  Napas hoặc CyberSource enroll/3DS — logic đó phức tạp (parse HTML form, submit trans nhiều bước)
  và không cần thiết cho phạm vi lần này. Chỉ hỗ trợ bank type `CARD`, xác thực bằng OTP giả lập cố
  định (đã xác nhận với user lúc brainstorm).
- **Không port lại `bank_gen_config.csv` làm file cấu hình.** Chỉ hardcode danh sách bank `CARD`
  thành dropdown cố định trong template — đơn giản hơn, tránh phải đọc/parse CSV lúc runtime cho
  một danh sách gần như không đổi.
- **Không thêm cơ chế login bằng Phone+PIN.** Phát hiện lúc brainstorm: `zlp_token` (session token)
  lấy được trực tiếp từ gRPC `SessionService.CreateSession(zalopay_id, meta)` — không cần đăng nhập
  bằng PIN. Vì vậy form không có trường PIN.
- **Không tự tạo user mới.** Action này chỉ *link bank cho 1 user đã tồn tại* (user_id nhập tay,
  thường lấy từ form "Tạo user qua gRPC" đã có sẵn trên cùng trang) — không gộp chung với action
  tạo user.

## Luồng tham chiếu ở flexauto (để đối chiếu khi implement)

File tham chiếu, KHÔNG copy nguyên văn code (khác codebase, khác cách gọi gRPC/HTTP):

- `services/GrpcServices.py:190-197` (`get_zlp_token`) — gọi gRPC `SessionService.CreateSession`,
  lấy field `id` của response làm `zlp_token`.
- `templates/grpc_templates/um/session_service_v1/CreateSession.json` — request cần
  `zalopay_id`, `meta{device_id,device_os,device_model,platform,app_version,user_agent,user_ip}`,
  `dur_expire_second`. Chỉ `zalopay_id` bắt buộc có giá trị thật; các field `meta` có thể để giá trị
  mock cố định (flexauto để trống/không set tường minh).
- `settings/ServicesConstants.py:70` — host thật của session gRPC:
  `internal-socialdev.zalopay.vn:443` (TLS).
- `services/BankServices.py:93-98` (`gen_bank_to_success`) + template
  `templates/rest_templates/ZalopayServices/bank_binding/bank_token.json` +
  `.../gen_banks.json` — luồng sinh thẻ ảo:
  1. `POST https://qcsm-adm.zalopay.vn/api/login` (Basic Auth cố định, xem file template — giá trị
     thật lấy trực tiếp từ file này lúc implement, KHÔNG copy secret vào spec) → response
     `data.token` = `bank_token`.
  2. `POST https://qcsm-adm.zalopay.vn/api/rest/account/generate`, header
     `Authorization: Bearer {bank_token}`, payload `{type, length, bcc, prefix, quantity, createdBy,
     modifiedBy}` (giá trị theo từng bank, xem bảng bên dưới) → response `accountNo`.
- `services/BankServices.py:117-181` (`linking_bank_to_success`) + templates
  `binding_bank.json` / `binding_bank_status.json` / `binding_verify_otp.json` — luồng bind:
  1. `POST https://socialdev.zalopay.vn/v2/bank-mapping-pci/web/link`, header
     `Cookie: zlp_token=<token>`, payload gồm `bank_code`, `link_info{binding_number=accountNo,
     card_valid_from, card_valid_to, cvv, holder_name, phone}`, `kyc{dob, full_name, zalo_phone,
     id_type, id_value, gender}`, `os`, `platform`, `app_version`, `linking_type=1` (CARD).
  2. Poll `GET .../v2/bank-mapping-pci/web/link-status` (payload `bank_code, zp_trans_id, os,
     link_step=1, platform, app_version, linking_type`) tới khi có `extra_info.match` → parse JSON,
     lấy `actiontype`. Với bank `CARD`, `actiontype == 1` (cần OTP).
  3. `GET https://socialdev.zalopay.vn/v2.1/bank-mapping/banks/verify-otp`, payload
     `{bank_code, zp_trans_id, os, link_step=1, platform, app_version, authen_type="otp",
     authen_value="111111", linking_type}` — `"111111"` là OTP giả lập cố định của QC sandbox
     (`settings/CommonConstants.py:74`, `QCSB_BANK_OTP`).
  4. Poll lại `link-status` tới khi `status` = success.
- `configs/bank_gen_config.csv` (19 dòng có `LINK_TYPE=CARD`) — nguồn cho bảng bank CARD hardcode
  bên dưới.

## Danh sách bank CARD (hardcode trong `data_test.html` + service Python)

| CARD_NAME (hiển thị) | bank_code | bank_connector_code | length | prefix |
|---|---|---|---|---|
| VIETIN_CARD | VTB | ZPCTG | 16 | 970415 |
| EXIM_CARD | EIB | ZPEIB | 16 | 970431 |
| BANVIET_CARD | VCCB | ZPVCCB | 16 | 970454 |
| OCEAN_CARD | OJB | ZPOJB | 19 | 970414 |
| SCB_CARD | SCB | ZPSTB2 | 16 | 970403 |
| MB_CARD | MB | ZPMB2 | 16 | 970422 |
| AGB_CARD | VARB | ZPAGB | 16 | 970405 |
| VIB_CARD | VIB | ZPVIB | 19 | 970441 |
| TCB_CARD | TCB | ZPTCB | 16 | 970407 |
| PVCB_CARD | PVCB | ZPPVCB | 16 | 970412 |
| HDB_CARD | HDB | ZPHDB | 16 | 970437 |
| VCB_CARD | VCB | ZPPVCB | 19 | 970436 |
| VCB_CARD_10 | VCB | ZPPVCB | 10 | 9704 |
| TPB_CARD | TPB | ZPPTPB | 16 | 970423 |
| SEA_CARD | SEAB | ZPSEAB | 19 | 970440 |
| SGB_CARD | SGB | ZPSGB | 16 | 970400 |
| SGCB_CARD | SGCB | ZPSGCB | 16 | 970429 |
| VIB_MASTER_INTERNATIONAL_CARD_1 | VIB | ZPVIB | 16 | 531828 |
| TCB_VISA_INTERNATIONAL_CARD | CC | ZPTCBC | 16 | 422149 |

## Kiến trúc

Hai module Python mới trong `apps/ce_workflow_agent/`, cùng pattern các `service_grpc_*.py` /
`service_http_*.py` hiện có, cộng 1 route + 1 form mới trên `data_test.html`.

### 1. `service_grpc_session.py` (mới)

Pattern giống hệt `service_grpc_user_life_cycle.py`:
- Compile `proto/UM/session_service_20231031.proto` → `grpc_stubs/session_service_20231031_pb2.py`
  + `_pb2_grpc.py` (đã có sẵn `.proto`, dùng đúng lệnh `protoc` ghi trong
  `service_grpc_user_life_cycle.py`'s docstring / `proto/README.md`, chỉ đổi tên file input).
- Config qua env (mới, thêm vào `.env.example`):
  `SESSION_GRPC_ADDR`, `SESSION_GRPC_USE_TLS` (default `true`), `SESSION_GRPC_TIMEOUT_SECONDS`
  (default `10`), `SESSION_GRPC_CLIENT_ID`, `SESSION_GRPC_CLIENT_KEY`.
  `SESSION_GRPC_ADDR` giá trị QC thật: `internal-socialdev.zalopay.vn:443` (lấy từ
  `settings/ServicesConstants.py:70` của flexauto).
- 1 hàm public: `create_session(zalopay_id: str) -> str` — gọi RPC `CreateSession`, `meta` set giá
  trị mock cố định (`device_id="ai-suport-databank"`, `device_os="ANDROID"`, `device_model="mock"`,
  `platform="ZPI"`, `app_version="9.9.9"`, `user_agent="ai-suport-databank/1.0"`,
  `user_ip="127.0.0.1"`, `dur_expire_second=3600`), trả về `response.id` (dùng làm `zlp_token`).
- Exception `class SessionServiceError(Exception)`, raise khi `grpc.RpcError`.

### 2. `service_http_bank_binding.py` (mới)

Pattern giống `service_http_bookkeeping.py` (stdlib `urllib.request` only, không thêm thư viện).

- Config qua env (mới): `BANK_SIMULATOR_HTTP_URL` (default `https://qcsm-adm.zalopay.vn`),
  `BANK_BINDING_HTTP_URL` (default `https://socialdev.zalopay.vn`),
  `BANK_SIMULATOR_BASIC_AUTH` (giá trị Basic-auth header thật, lấy từ
  `templates/rest_templates/ZalopayServices/bank_binding/bank_token.json` của flexauto lúc
  implement — KHÔNG hardcode trong code, chỉ đọc từ env), `BANK_BINDING_HTTP_TIMEOUT_S` (default
  `20`).
- Hằng số `CARD_BANKS: dict[str, dict]` — bảng bank CARD ở trên (name → bank_code/bcc/length/prefix).
- Hằng số `DEFAULT_FULL_NAME = "VO VAN A"` (đồng bộ convention `service_grpc_user_life_cycle.py`),
  `DEFAULT_IDENTITY_TYPE = 1`, `DEFAULT_GENDER = 1`, `DEFAULT_DOB = "01011990"` — giá trị mock cố
  định cho các field KYC không quan trọng với mục đích link-bank test (bank simulator không xác
  minh chéo với hồ sơ KYC thật của user).
- Hàm public chính: `link_card_bank(user_id: str, phone_number: str, identity_number: str,
  bank_name: str) -> dict` — thực hiện tuần tự 6 bước ở mục "Luồng tham chiếu" (gen token → gen card
  → bind → poll status → verify OTP → poll status), trả về `{"account_no": ..., "bank_code": ...}`
  khi thành công.
- Exception `class BankBindingError(Exception)` — raise ở mọi bước lỗi/timeout poll, message rõ
  bước nào fail (vd `"gen_banks thất bại: {response}"`, `"poll link-status timeout sau N lần thử"`).
- Retry/poll: tối đa 10 lần, nghỉ 1s giữa các lần (mirror `tries=10`/`tries=12` bên flexauto,
  không cần chính xác tuyệt đối).

### 3. Route mới trong `app.py`

```
POST /data-test/link-bank
```
- Form fields: `user_id`, `phone_number`, `identity_number`, `bank` (select, options = key của
  `CARD_BANKS`).
- Validate: cả 4 field bắt buộc → thiếu thì `flash(..., "error")`, redirect `/data-test` (đúng
  pattern các route khác).
- Logic: `zlp_token = sessvc.create_session(user_id)` → `result =
  bankbindsvc.link_card_bank(user_id, phone_number, identity_number, bank)` (chạy trong
  `asyncio.to_thread`, đúng pattern các route khác) → `flash()` báo thành công kèm
  `result["account_no"]`/`bank`.
- Bắt riêng `sessvc.SessionServiceError` và `bankbindsvc.BankBindingError`, message lỗi khác nhau
  cho từng loại để dễ debug bước nào fail.

### 4. Template `data_test.html`

Thêm 1 form mới (section riêng, đặt gần form "Tạo user qua gRPC" vì thường dùng nối tiếp nhau):
tiêu đề "Link Bank (CARD)", input `user_id` + `phone_number` + `identity_number`, dropdown `bank`,
nút submit POST tới `/data-test/link-bank`. Theo đúng style Jinja2 + CSS class hiện có của các form
khác trên trang (không thêm CSS/JS mới).

## Error handling

- Mọi lỗi (gRPC lỗi, HTTP lỗi, poll timeout, thiếu field) → `flash(request, "...", "error")` +
  redirect `/data-test` — không bao giờ để lộ 500 plaintext, đúng convention toàn trang.
- Không retry ở tầng route — retry/poll chỉ nằm trong `service_http_bank_binding.py` (đã giới hạn
  số lần).

## Testing

- `apps/ce_workflow_agent/test_*.py` dùng `unittest` — thêm test cho `service_grpc_session.py`
  (mock gRPC channel, giống style test hiện có của `service_grpc_user_life_cycle.py` nếu có) và
  `service_http_bank_binding.py` (mock `urllib.request.urlopen`, verify từng bước gọi đúng
  URL/payload, verify raise `BankBindingError` đúng chỗ khi 1 bước fail).
- Không có test thật gọi API QC (theo đúng convention repo — service test mock hết I/O ngoài).
