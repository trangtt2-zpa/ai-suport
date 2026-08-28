# Link Bank (CARD) cho user test — Data Test tab — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a "Link Bank (CARD)" action to the `/data-test` page in `apps/ce_workflow_agent/` that
links a virtual CARD-type bank account to an existing test user, using real QC APIs (gRPC session
creation + HTTP bank-simulator + HTTP bank-binding web-flow), scoped to CARD banks with mock-OTP
auth only (no NAPAS/CyberSource redirect handling).

**Architecture:** Two new stdlib-only service modules (`service_grpc_session.py`,
`service_http_bank_binding.py`) follow the exact pattern of the 5 existing `service_grpc_*.py` /
`service_http_*.py` modules in this directory. A new POST route in `app.py` orchestrates them and a
new form section in `data_test.html` triggers it — identical shape to the existing "Nạp tiền"/"Set
KYC" actions on the same page.

**Tech Stack:** Python 3.11, FastAPI, Jinja2, `grpcio`/`grpcio-tools` (already a repo dependency),
`urllib.request` (stdlib, no `requests`/`httpx`).

**Spec:** `docs/superpowers/specs/2026-08-27-link-bank-data-test-design.md`

## Global Constraints

- Stdlib-only for HTTP (`urllib.request`), matching `service_http_bookkeeping.py` — no new
  dependency.
- Every new function that does real I/O must raise a module-specific `Exception` subclass on
  failure (`SessionServiceError`, `BankBindingError`) — never return `None`/silently swallow.
- Every new config value comes from `os.getenv(...)`, added to `.env.example` with a comment —
  never hardcode a secret (Basic-Auth header, client-id/client-key) in code.
- Route handlers follow the existing `/data-test/*` convention exactly: read fields via
  `form = await request.form()`, validate required fields with `flash(request, "...", "error")` +
  `return RedirectResponse(url="/data-test", status_code=303)` on failure, call service logic via
  `await asyncio.to_thread(...)`, `flash()` success message, redirect to `/data-test`.
- Scope is CARD-type banks with OTP auth only (`linking_type=1`, `actiontype=1`). If the bank
  simulator ever returns a different `actiontype`, raise `BankBindingError` — do not attempt
  NAPAS/CyberSource redirect handling.

---

## Task 1: gRPC SessionService client (`service_grpc_session.py`)

**Files:**
- Modify: `apps/ce_workflow_agent/proto/UM/session_service_20231031.proto`
- Create: `apps/ce_workflow_agent/grpc_stubs/session_service_20231031_pb2.py` (generated, not hand-written)
- Create: `apps/ce_workflow_agent/grpc_stubs/session_service_20231031_pb2_grpc.py` (generated, not hand-written)
- Create: `apps/ce_workflow_agent/service_grpc_session.py`
- Modify: `.env.example`
- Test: `apps/ce_workflow_agent/test_service_grpc_session.py`

**Interfaces:**
- Produces: `create_session(zalopay_id: str, dur_expire_second: int = 3600) -> str` — returns
  `zlp_token` (a session id string). Raises `SessionServiceError` on missing config or RPC failure.

- [ ] **Step 1: Strip the `validate.proto` dependency from the vendored proto**

  The vendored file imports `validate/validate.proto` (protoc-gen-validate), which is **not**
  vendored anywhere in this repo (confirmed: `find . -iname validate.proto` finds nothing, and no
  other `.proto` in the repo imports it) — `protoc` will fail with `File not found` if compiled
  as-is. The `[(validate.rules)...]` annotations are compile-time-only metadata (protoc field
  options); removing them does not change any field name, number, or wire type, so the generated
  Python messages stay 100% wire-compatible with the real server. This is the only proto in the
  repo with this problem, so add a short comment explaining why.

  Open `apps/ce_workflow_agent/proto/UM/session_service_20231031.proto` and make these exact edits:

  1. Directly below the existing imports, replace:
     ```protobuf
     import "google/protobuf/empty.proto";
     import "validate/validate.proto";
     ```
     with:
     ```protobuf
     import "google/protobuf/empty.proto";
     // NOTE (2026-08-27): original vendored file also imported "validate/validate.proto"
     // (protoc-gen-validate) with [(validate.rules)...] field annotations. That file is not
     // vendored anywhere in this repo and no other .proto here needs it, so protoc fails with
     // "File not found" on the unmodified source. The annotations are compile-time-only
     // metadata (they don't affect field numbers/types/wire format), so they're stripped below —
     // safe to remove, does not change wire compatibility with the real server.
     ```

  2. Replace:
     ```protobuf
     message CreateSessionReq {
       string zalopay_id = 1 [(validate.rules).string.min_len = 1];
       string zalo_id = 2;
       Session.Meta meta = 3 [(validate.rules).message.required = true];
       // Duration expire in seconds
       int64 dur_expire_second = 4;
     }

     message GetSessionReq {
       string session_id = 1 [(validate.rules).string.min_len = 1];
     }

     message RemoveSessionReq {
       string session_id = 1 [(validate.rules).string.min_len = 1];
     }

     message RemoveSessionByZalopayIDReq {
       string zalopay_id = 1 [(validate.rules).string.min_len = 1];
     }

     // Only extend ZPA
     message ExtendSessionReq {
       string zalopay_id = 1 [(validate.rules).string.min_len = 1];
       // Time to live in seconds
       int64 ttl = 2 [(validate.rules).int64.gt = 0];
       string requester = 3 [(validate.rules).string.min_len = 1];
     }
     ```
     with:
     ```protobuf
     message CreateSessionReq {
       string zalopay_id = 1;
       string zalo_id = 2;
       Session.Meta meta = 3;
       // Duration expire in seconds
       int64 dur_expire_second = 4;
     }

     message GetSessionReq {
       string session_id = 1;
     }

     message RemoveSessionReq {
       string session_id = 1;
     }

     message RemoveSessionByZalopayIDReq {
       string zalopay_id = 1;
     }

     // Only extend ZPA
     message ExtendSessionReq {
       string zalopay_id = 1;
       // Time to live in seconds
       int64 ttl = 2;
       string requester = 3;
     }
     ```

- [ ] **Step 2: Compile the proto into `grpc_stubs/`**

  Run (from repo root, adjust `.venv` path if different — same command shape as the docstring in
  `service_grpc_user_life_cycle.py:17-20`):

  ```bash
  .venv/bin/python -m grpc_tools.protoc -I apps/ce_workflow_agent/proto/UM \
      --python_out=apps/ce_workflow_agent/grpc_stubs \
      --grpc_python_out=apps/ce_workflow_agent/grpc_stubs \
      apps/ce_workflow_agent/proto/UM/session_service_20231031.proto
  ```

  Expected: two new files appear, `apps/ce_workflow_agent/grpc_stubs/session_service_20231031_pb2.py`
  and `..._pb2_grpc.py`. No errors printed.

- [ ] **Step 3: Verify the generated stub is importable and shaped as expected**

  Run:
  ```bash
  cd apps/ce_workflow_agent && .venv/bin/python -c "
  import sys; sys.path.insert(0, 'grpc_stubs')
  import session_service_20231031_pb2 as pb2
  import session_service_20231031_pb2_grpc as pb2_grpc
  req = pb2.CreateSessionReq(
      zalopay_id='260101000000001',
      meta=pb2.Session.Meta(device_id='x', platform='ZPI'),
      dur_expire_second=3600,
  )
  assert req.zalopay_id == '260101000000001'
  assert pb2_grpc.SessionServiceStub
  print('OK')
  "
  ```
  Expected output: `OK`.

- [ ] **Step 4: Write the failing test for `service_grpc_session.py`**

  Create `apps/ce_workflow_agent/test_service_grpc_session.py`:

  ```python
  import sys
  import unittest
  from pathlib import Path
  from unittest.mock import patch, MagicMock

  APP_DIR = Path(__file__).resolve().parent
  sys.path.insert(0, str(APP_DIR))
  sys.path.insert(0, str(APP_DIR / "grpc_stubs"))

  import service_grpc_session as sessvc  # noqa: E402
  import session_service_20231031_pb2 as pb2  # noqa: E402


  class SessionServiceTest(unittest.TestCase):
      def setUp(self):
          self.addr = sessvc.GRPC_ADDR
          self.client_id = sessvc.GRPC_CLIENT_ID
          self.client_key = sessvc.GRPC_CLIENT_KEY
          sessvc.GRPC_ADDR = "fake-session-host:443"
          sessvc.GRPC_CLIENT_ID = "fake-id"
          sessvc.GRPC_CLIENT_KEY = "fake-key"

      def tearDown(self):
          sessvc.GRPC_ADDR = self.addr
          sessvc.GRPC_CLIENT_ID = self.client_id
          sessvc.GRPC_CLIENT_KEY = self.client_key

      def test_create_session_requires_addr_configured(self):
          sessvc.GRPC_ADDR = ""
          with self.assertRaises(sessvc.SessionServiceError):
              sessvc.create_session("260101000000001")

      def test_create_session_requires_credentials_configured(self):
          sessvc.GRPC_CLIENT_ID = ""
          with self.assertRaises(sessvc.SessionServiceError):
              sessvc.create_session("260101000000001")

      def test_create_session_returns_session_id_as_zlp_token(self):
          fake_response = pb2.Session(id="fake-zlp-token-123", zalopay_id="260101000000001")
          fake_stub = MagicMock()
          fake_stub.CreateSession.return_value = fake_response
          fake_channel = MagicMock()
          fake_channel.__enter__.return_value = fake_channel
          fake_channel.__exit__.return_value = False
          with patch.object(sessvc, "_channel", return_value=fake_channel), \
               patch.object(sessvc.pb2_grpc, "SessionServiceStub", return_value=fake_stub):
              token = sessvc.create_session("260101000000001")
          self.assertEqual(token, "fake-zlp-token-123")
          request_sent = fake_stub.CreateSession.call_args[0][0]
          self.assertEqual(request_sent.zalopay_id, "260101000000001")
          self.assertEqual(request_sent.meta.platform, "ZPI")


  if __name__ == "__main__":
      unittest.main()
  ```

- [ ] **Step 5: Run the test to verify it fails (module doesn't exist yet)**

  Run: `cd apps/ce_workflow_agent && .venv/bin/python -m unittest test_service_grpc_session -v`
  Expected: `ModuleNotFoundError: No module named 'service_grpc_session'`

- [ ] **Step 6: Write `service_grpc_session.py`**

  Create `apps/ce_workflow_agent/service_grpc_session.py`:

  ```python
  """gRPC client cho service `SessionService` (`proto/UM/session_service_20231031.proto`) — tạo
  session THẬT cho 1 user đã tồn tại để lấy `zlp_token` (dùng làm Cookie `zlp_token=...` khi gọi
  các API web-flow khác, vd bank-binding — xem service_http_bank_binding.py). Đây là 1 phần của
  tính năng "Link Bank" trên Data Test — không cần Phone+PIN/đăng nhập: `CreateSessionReq` chỉ cần
  `zalopay_id` đã tồn tại (từ user đã tạo qua service_grpc_user_life_cycle.py) + 1 khối `meta`
  (thông tin thiết bị) là mint được session mới, `Session.id` trong response chính là `zlp_token`.

  Stub Python compile sẵn từ `proto/UM/session_service_20231031.proto` (đã strip
  `validate/validate.proto` — xem comment trong file .proto, không ảnh hưởng wire format), commit
  thẳng vào `grpc_stubs/`, đúng convention `service_grpc_user_life_cycle.py`. Regenerate:

      .venv/bin/python -m grpc_tools.protoc -I apps/ce_workflow_agent/proto/UM \\
          --python_out=apps/ce_workflow_agent/grpc_stubs \\
          --grpc_python_out=apps/ce_workflow_agent/grpc_stubs \\
          apps/ce_workflow_agent/proto/UM/session_service_20231031.proto

  Host thật (chưa verify call thật, chỉ đối chiếu từ flexauto — repo automation nội bộ khác đã
  dùng đúng service này production): `internal-socialdev.zalopay.vn:443` (TLS) — trùng khớp
  ghi chú đã verify thật cho `USER_EKYC_NFC_GRPC_ADDR` trong `.env.example`, cùng 1 gRPC gateway
  nội bộ. Cặp `client-id`/`client-key` CHƯA xác nhận thật cho riêng SessionService — người vận
  hành tự điền `.env`, nếu sai sẽ thấy lỗi UNAUTHENTICATED rõ ràng từ RpcError (giống pattern
  UserLifeCycle)."""

  import os
  import sys
  from pathlib import Path

  import grpc

  sys.path.insert(0, str(Path(__file__).resolve().parent / "grpc_stubs"))
  import session_service_20231031_pb2 as pb2  # noqa: E402
  import session_service_20231031_pb2_grpc as pb2_grpc  # noqa: E402

  GRPC_ADDR = os.getenv("SESSION_GRPC_ADDR", "")
  GRPC_USE_TLS = os.getenv("SESSION_GRPC_USE_TLS", "true").strip().lower() == "true"
  GRPC_TIMEOUT_S = float(os.getenv("SESSION_GRPC_TIMEOUT_S", "10"))
  GRPC_CLIENT_ID = os.getenv("SESSION_GRPC_CLIENT_ID", "")
  GRPC_CLIENT_KEY = os.getenv("SESSION_GRPC_CLIENT_KEY", "")

  # Data thiết bị mock cố định — SessionService chỉ cần 1 khối meta hợp lệ (không rỗng), không
  # cross-check với thiết bị thật nào, nên dùng giá trị cố định cho mọi lần gọi.
  DEFAULT_DEVICE_ID = "ai-suport-databank"
  DEFAULT_DEVICE_OS = "ANDROID"
  DEFAULT_DEVICE_MODEL = "mock"
  DEFAULT_PLATFORM = "ZPI"
  DEFAULT_APP_VERSION = "9.9.9"
  DEFAULT_USER_AGENT = "ai-suport-databank/1.0"
  DEFAULT_USER_IP = "127.0.0.1"


  class SessionServiceError(Exception):
      pass


  def _require_config():
      if not GRPC_ADDR:
          raise SessionServiceError(
              "Chưa cấu hình SESSION_GRPC_ADDR trong .env — cần host:port thật của SessionService "
              "(ví dụ internal-socialdev.zalopay.vn:443)."
          )
      if not GRPC_CLIENT_ID or not GRPC_CLIENT_KEY:
          raise SessionServiceError(
              "Chưa cấu hình SESSION_GRPC_CLIENT_ID / SESSION_GRPC_CLIENT_KEY trong .env — "
              "SessionService yêu cầu cặp credential S2S này cho mọi call."
          )


  def _channel():
      _require_config()
      if GRPC_USE_TLS:
          return grpc.secure_channel(GRPC_ADDR, grpc.ssl_channel_credentials())
      return grpc.insecure_channel(GRPC_ADDR)


  def _metadata():
      return [("client-id", GRPC_CLIENT_ID), ("client-key", GRPC_CLIENT_KEY)]


  def create_session(zalopay_id: str, dur_expire_second: int = 3600) -> str:
      """Tạo session THẬT cho `zalopay_id` đã tồn tại, trả về `zlp_token` (chính là `Session.id`
      của response). Raise SessionServiceError nếu thiếu config hoặc RPC thất bại."""
      request = pb2.CreateSessionReq(
          zalopay_id=zalopay_id,
          meta=pb2.Session.Meta(
              device_id=DEFAULT_DEVICE_ID,
              device_os=DEFAULT_DEVICE_OS,
              device_model=DEFAULT_DEVICE_MODEL,
              platform=DEFAULT_PLATFORM,
              app_version=DEFAULT_APP_VERSION,
              user_agent=DEFAULT_USER_AGENT,
              user_ip=DEFAULT_USER_IP,
          ),
          dur_expire_second=dur_expire_second,
      )
      with _channel() as channel:
          stub = pb2_grpc.SessionServiceStub(channel)
          try:
              response = stub.CreateSession(request, timeout=GRPC_TIMEOUT_S, metadata=_metadata())
          except grpc.RpcError as e:
              raise SessionServiceError(f"CreateSession thất bại: {e.code()} — {e.details()}") from e
      return response.id
  ```

- [ ] **Step 7: Run the test to verify it passes**

  Run: `cd apps/ce_workflow_agent && .venv/bin/python -m unittest test_service_grpc_session -v`
  Expected: `OK` (3 tests pass).

- [ ] **Step 8: Add env vars to `.env.example`**

  In `.env.example`, directly after the `USER_EKYC_NFC_GRPC_*` block (before the "HTTP
  bookkeeping-proxy" comment), insert:

  ```bash
  # Data Test — gRPC SessionService (tạo zlp_token cho user test đã tồn tại, dùng để link bank —
  # xem service_grpc_session.py). Host: internal-socialdev.zalopay.vn:443 — cùng gRPC gateway đã
  # verify thật cho USER_EKYC_NFC_GRPC_ADDR ở trên. Cặp client-id/client-key CHƯA verify thật cho
  # riêng service này — điền giá trị team quản lý gateway cung cấp.
  SESSION_GRPC_ADDR=
  SESSION_GRPC_USE_TLS=true
  SESSION_GRPC_TIMEOUT_S=10
  SESSION_GRPC_CLIENT_ID=
  SESSION_GRPC_CLIENT_KEY=
  ```

- [ ] **Step 9: Commit**

  ```bash
  git add apps/ce_workflow_agent/proto/UM/session_service_20231031.proto \
          apps/ce_workflow_agent/grpc_stubs/session_service_20231031_pb2.py \
          apps/ce_workflow_agent/grpc_stubs/session_service_20231031_pb2_grpc.py \
          apps/ce_workflow_agent/service_grpc_session.py \
          apps/ce_workflow_agent/test_service_grpc_session.py \
          .env.example
  git commit -m "$(cat <<'EOF'
  Add gRPC SessionService client (zlp_token for existing test users)

  Compiles the already-vendored session_service_20231031.proto (stripped
  of the unvendored validate.proto import — compile-only annotations,
  no wire-format change) and adds create_session(), the first step of
  the upcoming Link Bank Data Test action.
  EOF
  )"
  ```

---

## Task 2: HTTP bank-simulator + bank-binding client (`service_http_bank_binding.py`)

**Files:**
- Create: `apps/ce_workflow_agent/service_http_bank_binding.py`
- Modify: `.env.example`
- Test: `apps/ce_workflow_agent/test_service_http_bank_binding.py`

**Interfaces:**
- Consumes: nothing from Task 1 (caller passes `zlp_token` in — this module doesn't import
  `service_grpc_session`).
- Produces:
  - `CARD_BANKS: dict[str, dict]` — keys are bank display names (e.g. `"VIETIN_CARD"`), values are
    `{"bank_code": str, "bank_connector_code": str, "length": str, "prefix": str}`.
  - `link_card_bank(zlp_token: str, phone_number: str, identity_number: str, bank_name: str, full_name: str = DEFAULT_FULL_NAME) -> dict`
    — returns `{"account_no": str, "bank_code": str, "bank_name": str}` on success.
  - `class BankBindingError(Exception)`.

- [ ] **Step 1: Write the failing tests**

  Create `apps/ce_workflow_agent/test_service_http_bank_binding.py`:

  ```python
  import json
  import sys
  import unittest
  from io import BytesIO
  from pathlib import Path
  from unittest.mock import patch, MagicMock
  from urllib.error import HTTPError

  APP_DIR = Path(__file__).resolve().parent
  sys.path.insert(0, str(APP_DIR))

  import service_http_bank_binding as bankbindsvc  # noqa: E402


  def _fake_response(payload: dict):
      resp = MagicMock()
      resp.read.return_value = json.dumps(payload).encode("utf-8")
      resp.__enter__.return_value = resp
      resp.__exit__.return_value = False
      return resp


  class BankBindingConfigTest(unittest.TestCase):
      def setUp(self):
          self.original = bankbindsvc.BANK_SIMULATOR_BASIC_AUTH
          bankbindsvc.BANK_SIMULATOR_BASIC_AUTH = ""

      def tearDown(self):
          bankbindsvc.BANK_SIMULATOR_BASIC_AUTH = self.original

      def test_link_card_bank_requires_basic_auth_configured(self):
          with self.assertRaises(bankbindsvc.BankBindingError):
              bankbindsvc.link_card_bank("zlp-fake", "84900000000", "012345678901", "VIETIN_CARD")

      def test_link_card_bank_rejects_unknown_bank(self):
          bankbindsvc.BANK_SIMULATOR_BASIC_AUTH = "Basic fake"
          with self.assertRaises(bankbindsvc.BankBindingError):
              bankbindsvc.link_card_bank("zlp-fake", "84900000000", "012345678901", "NOT_A_BANK")


  class BankBindingFlowTest(unittest.TestCase):
      def setUp(self):
          self.original = bankbindsvc.BANK_SIMULATOR_BASIC_AUTH
          bankbindsvc.BANK_SIMULATOR_BASIC_AUTH = "Basic fake"

      def tearDown(self):
          bankbindsvc.BANK_SIMULATOR_BASIC_AUTH = self.original

      def test_link_card_bank_success_full_flow(self):
          responses = [
              _fake_response({"data": {"token": "bank-token-1"}}),  # gen bank token
              _fake_response({"accountNo": "9704150000000001"}),  # gen virtual card
              _fake_response({"data": {"zp_trans_id": "trans-1"}}),  # bind
              _fake_response(  # poll link-status -> extra_info with actiontype=1
                  {"data": {"extra_info": {"match": json.dumps({"actiontype": 1})}}}
              ),
              _fake_response({}),  # verify-otp
              _fake_response({"data": {"status": {"code": 1}}}),  # poll link-status -> success
          ]
          with patch.object(bankbindsvc.urllib.request, "urlopen", side_effect=responses), \
               patch.object(bankbindsvc.time, "sleep"):
              result = bankbindsvc.link_card_bank(
                  "zlp-fake", "84900000000", "012345678901", "VIETIN_CARD"
              )
          self.assertEqual(result, {
              "account_no": "9704150000000001", "bank_code": "VTB", "bank_name": "VIETIN_CARD",
          })

      def test_link_card_bank_raises_on_unsupported_actiontype(self):
          responses = [
              _fake_response({"data": {"token": "bank-token-1"}}),
              _fake_response({"accountNo": "9704150000000001"}),
              _fake_response({"data": {"zp_trans_id": "trans-1"}}),
              _fake_response(
                  {"data": {"extra_info": {"match": json.dumps({"actiontype": 2})}}}
              ),
          ]
          with patch.object(bankbindsvc.urllib.request, "urlopen", side_effect=responses), \
               patch.object(bankbindsvc.time, "sleep"):
              with self.assertRaises(bankbindsvc.BankBindingError):
                  bankbindsvc.link_card_bank(
                      "zlp-fake", "84900000000", "012345678901", "VIETIN_CARD"
                  )

      def test_poll_link_status_raises_after_max_tries(self):
          responses = [
              _fake_response({"data": {"token": "bank-token-1"}}),
              _fake_response({"accountNo": "9704150000000001"}),
              _fake_response({"data": {"zp_trans_id": "trans-1"}}),
          ] + [_fake_response({"data": {}})] * bankbindsvc.MAX_POLL_TRIES
          with patch.object(bankbindsvc.urllib.request, "urlopen", side_effect=responses), \
               patch.object(bankbindsvc.time, "sleep"):
              with self.assertRaises(bankbindsvc.BankBindingError):
                  bankbindsvc.link_card_bank(
                      "zlp-fake", "84900000000", "012345678901", "VIETIN_CARD"
                  )

      def test_http_error_raises_bank_binding_error(self):
          http_error = HTTPError(
              url="https://qcsm-adm.zalopay.vn/api/login", code=500, msg="err",
              hdrs=None, fp=BytesIO(b"server error"),
          )
          with patch.object(bankbindsvc.urllib.request, "urlopen", side_effect=http_error):
              with self.assertRaises(bankbindsvc.BankBindingError):
                  bankbindsvc.link_card_bank(
                      "zlp-fake", "84900000000", "012345678901", "VIETIN_CARD"
                  )


  if __name__ == "__main__":
      unittest.main()
  ```

- [ ] **Step 2: Run the tests to verify they fail (module doesn't exist yet)**

  Run: `cd apps/ce_workflow_agent && .venv/bin/python -m unittest test_service_http_bank_binding -v`
  Expected: `ModuleNotFoundError: No module named 'service_http_bank_binding'`

- [ ] **Step 3: Write `service_http_bank_binding.py`**

  Create `apps/ce_workflow_agent/service_http_bank_binding.py`:

  ```python
  """HTTP client cho luồng "Link Bank (CARD)" của Data Test — GHI THẬT, sinh 1 thẻ ngân hàng ảo
  qua bank simulator QC rồi liên kết (bind) vào ví 1 user test qua đúng web-flow app ZaloPay dùng
  (`bank-mapping-pci`), xác thực bằng OTP giả lập cố định của sandbox QC. Port từ luồng
  `services/BankServices.py` của project `flexauto` (repo automation nội bộ khác) — xem
  `docs/superpowers/specs/2026-08-27-link-bank-data-test-design.md` cho chi tiết đối chiếu.

  CHỈ hỗ trợ bank type CARD (xác thực OTP, `linking_type=1`, `actiontype=1`) — banks
  NAPAS/CyberSource cần xử lý redirect HTML nhiều bước, ngoài phạm vi module này (raise
  BankBindingError nếu simulator trả actiontype khác 1).

  2 host thật (chưa verify call thật từ ai-suport, đối chiếu từ flexauto's checked-in REST
  template, `templates/rest_templates/ZalopayServices/bank_binding/*.json`):
    - Bank simulator: `https://qcsm-adm.zalopay.vn` — login lấy `bank_token` (Basic Auth cố định
      của sandbox QC, KHÔNG hardcode ở đây, điền `BANK_SIMULATOR_BASIC_AUTH` trong .env), rồi dùng
      token đó sinh thẻ ảo.
    - Bank binding web-flow: `https://socialdev.zalopay.vn` — POST link → poll link-status → GET
      verify-otp (giá trị OTP cố định "111111" của sandbox QC — xem `settings/CommonConstants.py`
      `QCSB_BANK_OTP` bên flexauto) → poll link-status tới khi thành công. Header `Cookie:
      zlp_token=<token>` là session của user (lấy qua `service_grpc_session.create_session()`,
      module này KHÔNG tự gọi — caller truyền `zlp_token` vào).

  KYC data trong payload bind dùng giá trị mock cố định (`dob="0"`, `gender=10`, thẻ hạn
  `card_valid_from/to`/`cvv`) — copy nguyên văn từ template flexauto (bank simulator QC không xác
  minh chéo với hồ sơ KYC thật của user). `identity_type` (`id_type` trong payload) dùng giá trị
  giả định `DEFAULT_IDENTITY_TYPE=1` — flexauto không hardcode giá trị này trong template (lấy từ
  context KYC lúc chạy), nếu bind thất bại vì lý do `id_type` thì đây là chỗ cần chỉnh."""

  import json
  import os
  import time
  import urllib.error
  import urllib.request

  BANK_SIMULATOR_URL = os.getenv("BANK_SIMULATOR_HTTP_URL", "https://qcsm-adm.zalopay.vn")
  # Basic-Auth header thật của sandbox QC (vd "Basic xxxxx==") — credential, KHÔNG có default,
  # người vận hành tự điền (lấy từ team quản lý bank simulator QC).
  BANK_SIMULATOR_BASIC_AUTH = os.getenv("BANK_SIMULATOR_BASIC_AUTH", "")
  BANK_BINDING_URL = os.getenv("BANK_BINDING_HTTP_URL", "https://socialdev.zalopay.vn")
  BANK_BINDING_TIMEOUT_S = float(os.getenv("BANK_BINDING_HTTP_TIMEOUT_S", "20"))

  # bank display name -> {bank_code, bank_connector_code, length, prefix} — bank type CARD, port
  # từ configs/bank_gen_config.csv (project flexauto), 19 dòng LINK_TYPE=CARD.
  CARD_BANKS = {
      "VIETIN_CARD": {"bank_code": "VTB", "bank_connector_code": "ZPCTG", "length": "16", "prefix": "970415"},
      "EXIM_CARD": {"bank_code": "EIB", "bank_connector_code": "ZPEIB", "length": "16", "prefix": "970431"},
      "BANVIET_CARD": {"bank_code": "VCCB", "bank_connector_code": "ZPVCCB", "length": "16", "prefix": "970454"},
      "OCEAN_CARD": {"bank_code": "OJB", "bank_connector_code": "ZPOJB", "length": "19", "prefix": "970414"},
      "SCB_CARD": {"bank_code": "SCB", "bank_connector_code": "ZPSTB2", "length": "16", "prefix": "970403"},
      "MB_CARD": {"bank_code": "MB", "bank_connector_code": "ZPMB2", "length": "16", "prefix": "970422"},
      "AGB_CARD": {"bank_code": "VARB", "bank_connector_code": "ZPAGB", "length": "16", "prefix": "970405"},
      "VIB_CARD": {"bank_code": "VIB", "bank_connector_code": "ZPVIB", "length": "19", "prefix": "970441"},
      "TCB_CARD": {"bank_code": "TCB", "bank_connector_code": "ZPTCB", "length": "16", "prefix": "970407"},
      "PVCB_CARD": {"bank_code": "PVCB", "bank_connector_code": "ZPPVCB", "length": "16", "prefix": "970412"},
      "HDB_CARD": {"bank_code": "HDB", "bank_connector_code": "ZPHDB", "length": "16", "prefix": "970437"},
      "VCB_CARD": {"bank_code": "VCB", "bank_connector_code": "ZPPVCB", "length": "19", "prefix": "970436"},
      "VCB_CARD_10": {"bank_code": "VCB", "bank_connector_code": "ZPPVCB", "length": "10", "prefix": "9704"},
      "TPB_CARD": {"bank_code": "TPB", "bank_connector_code": "ZPPTPB", "length": "16", "prefix": "970423"},
      "SEA_CARD": {"bank_code": "SEAB", "bank_connector_code": "ZPSEAB", "length": "19", "prefix": "970440"},
      "SGB_CARD": {"bank_code": "SGB", "bank_connector_code": "ZPSGB", "length": "16", "prefix": "970400"},
      "SGCB_CARD": {"bank_code": "SGCB", "bank_connector_code": "ZPSGCB", "length": "16", "prefix": "970429"},
      "VIB_MASTER_INTERNATIONAL_CARD_1": {"bank_code": "VIB", "bank_connector_code": "ZPVIB", "length": "16", "prefix": "531828"},
      "TCB_VISA_INTERNATIONAL_CARD": {"bank_code": "CC", "bank_connector_code": "ZPTCBC", "length": "16", "prefix": "422149"},
  }

  DEFAULT_FULL_NAME = "VO VAN A"
  DEFAULT_IDENTITY_TYPE = 1  # giả định — xem docstring module
  CARD_LINKING_TYPE = 1
  MOCK_OTP = "111111"
  MAX_POLL_TRIES = 10
  POLL_INTERVAL_S = 1


  class BankBindingError(Exception):
      pass


  def _require_config():
      if not BANK_SIMULATOR_BASIC_AUTH:
          raise BankBindingError(
              "Chưa cấu hình BANK_SIMULATOR_BASIC_AUTH trong .env — cần Basic-Auth header thật của "
              "bank simulator QC (xin từ team quản lý bank simulator)."
          )


  def _request(method: str, url: str, headers: dict, payload: dict | None = None) -> dict:
      body = json.dumps(payload).encode("utf-8") if payload is not None else None
      req = urllib.request.Request(url, data=body, method=method, headers=headers)
      try:
          with urllib.request.urlopen(req, timeout=BANK_BINDING_TIMEOUT_S) as resp:
              raw = resp.read()
              return json.loads(raw) if raw else {}
      except urllib.error.HTTPError as e:
          detail = e.read().decode("utf-8", errors="replace")
          raise BankBindingError(f"HTTP {e.code} {method} {url}: {detail[:500]}") from None
      except urllib.error.URLError as e:
          raise BankBindingError(f"Không kết nối được {url}: {e.reason}") from None


  def _gen_bank_token() -> str:
      resp = _request(
          "POST", f"{BANK_SIMULATOR_URL}/api/login",
          {"Content-Type": "application/json", "Authorization": BANK_SIMULATOR_BASIC_AUTH},
          {},
      )
      token = resp.get("data", {}).get("token")
      if not token:
          raise BankBindingError(f"bank_token: không lấy được token, response={resp}")
      return token


  def _gen_virtual_card(bank_token: str, bank_name: str) -> str:
      bank = CARD_BANKS[bank_name]
      payload = {
          "type": "CARD", "length": bank["length"], "bcc": bank["bank_connector_code"],
          "prefix": bank["prefix"], "quantity": 1,
          "createdBy": "ai-suport", "modifiedBy": "ai-suport",
      }
      resp = _request(
          "POST", f"{BANK_SIMULATOR_URL}/api/rest/account/generate",
          {"Content-Type": "application/json", "Authorization": f"Bearer {bank_token}"},
          payload,
      )
      account_no = resp.get("accountNo")
      if not account_no:
          raise BankBindingError(f"gen_banks: không lấy được accountNo, response={resp}")
      return account_no


  def _bind_card(zlp_token, bank_name, account_no, full_name, phone_number, identity_number) -> str:
      bank = CARD_BANKS[bank_name]
      payload = {
          "bank_code": bank["bank_code"],
          "link_info": {
              "binding_number": account_no, "card_valid_from": "0124", "card_valid_to": "0127",
              "cvv": "123", "holder_name": full_name, "phone": phone_number,
          },
          "kyc": {
              "dob": "0", "full_name": full_name, "zalo_phone": phone_number,
              "id_type": DEFAULT_IDENTITY_TYPE, "id_value": identity_number, "gender": 10,
          },
          "os": "ios", "platform": "zpi", "app_version": "9.9.9", "linking_type": CARD_LINKING_TYPE,
      }
      resp = _request(
          "POST", f"{BANK_BINDING_URL}/v2/bank-mapping-pci/web/link",
          {"Content-Type": "application/json", "Cookie": f"zlp_token={zlp_token}"},
          payload,
      )
      zp_trans_id = resp.get("data", {}).get("zp_trans_id")
      if not zp_trans_id:
          raise BankBindingError(f"binding_bank: không lấy được zp_trans_id, response={resp}")
      return zp_trans_id


  def _link_status_payload(bank_name, zp_trans_id):
      bank = CARD_BANKS[bank_name]
      return {
          "bank_code": bank["bank_code"], "zp_trans_id": zp_trans_id, "os": "ios",
          "link_step": 1, "platform": "zpi", "app_version": "9.9.9",
          "linking_type": CARD_LINKING_TYPE,
      }


  def _poll_actiontype(zlp_token, bank_name, zp_trans_id) -> int:
      headers = {"Content-Type": "application/json", "Cookie": f"zlp_token={zlp_token}"}
      payload = _link_status_payload(bank_name, zp_trans_id)
      for _ in range(MAX_POLL_TRIES):
          resp = _request("GET", f"{BANK_BINDING_URL}/v2/bank-mapping-pci/web/link-status", headers, payload)
          match_str = resp.get("data", {}).get("extra_info", {}).get("match")
          if match_str:
              try:
                  extra_info = json.loads(match_str)
              except json.JSONDecodeError as e:
                  raise BankBindingError(f"link-status: 'match' không phải JSON hợp lệ: {match_str}") from e
              return extra_info.get("actiontype")
          time.sleep(POLL_INTERVAL_S)
      raise BankBindingError(f"link-status: không lấy được extra_info sau {MAX_POLL_TRIES} lần thử.")


  def _verify_otp(zlp_token, bank_name, zp_trans_id):
      bank = CARD_BANKS[bank_name]
      payload = {
          "bank_code": bank["bank_code"], "zp_trans_id": zp_trans_id, "os": "ios", "link_step": 1,
          "platform": "zpi", "app_version": "9.9.9", "authen_type": "otp",
          "authen_value": MOCK_OTP, "linking_type": CARD_LINKING_TYPE,
      }
      headers = {"Content-Type": "application/json", "Cookie": f"zlp_token={zlp_token}"}
      _request("GET", f"{BANK_BINDING_URL}/v2.1/bank-mapping/banks/verify-otp", headers, payload)


  def _poll_success(zlp_token, bank_name, zp_trans_id):
      headers = {"Content-Type": "application/json", "Cookie": f"zlp_token={zlp_token}"}
      payload = _link_status_payload(bank_name, zp_trans_id)
      status_code = None
      for _ in range(MAX_POLL_TRIES):
          resp = _request("GET", f"{BANK_BINDING_URL}/v2/bank-mapping-pci/web/link-status", headers, payload)
          status_code = resp.get("data", {}).get("status", {}).get("code")
          if status_code == 1:
              return
          time.sleep(POLL_INTERVAL_S)
      raise BankBindingError(
          f"link-status: link chưa success sau {MAX_POLL_TRIES} lần thử (status_code cuối={status_code})."
      )


  def link_card_bank(
      zlp_token: str, phone_number: str, identity_number: str, bank_name: str,
      full_name: str = DEFAULT_FULL_NAME,
  ) -> dict:
      """Link 1 thẻ CARD ảo vào user test (đã có `zlp_token` từ service_grpc_session.create_session).
      Chỉ hỗ trợ bank trong CARD_BANKS, xác thực OTP giả lập cố định. Raise BankBindingError ở bất
      kỳ bước nào thất bại (thiếu config, bank không hỗ trợ, HTTP lỗi, actiontype không phải OTP,
      poll timeout) — không giả kết quả."""
      if bank_name not in CARD_BANKS:
          raise BankBindingError(
              f"Bank '{bank_name}' không nằm trong danh sách CARD hỗ trợ ({', '.join(CARD_BANKS)})."
          )
      _require_config()
      bank_token = _gen_bank_token()
      account_no = _gen_virtual_card(bank_token, bank_name)
      zp_trans_id = _bind_card(zlp_token, bank_name, account_no, full_name, phone_number, identity_number)
      actiontype = _poll_actiontype(zlp_token, bank_name, zp_trans_id)
      if actiontype != 1:
          raise BankBindingError(
              f"Bank '{bank_name}' yêu cầu actiontype={actiontype} (không phải OTP=1) — ngoài phạm "
              f"vi hỗ trợ hiện tại (chỉ CARD + OTP)."
          )
      _verify_otp(zlp_token, bank_name, zp_trans_id)
      _poll_success(zlp_token, bank_name, zp_trans_id)
      return {
          "account_no": account_no,
          "bank_code": CARD_BANKS[bank_name]["bank_code"],
          "bank_name": bank_name,
      }
  ```

- [ ] **Step 4: Run the tests to verify they pass**

  Run: `cd apps/ce_workflow_agent && .venv/bin/python -m unittest test_service_http_bank_binding -v`
  Expected: `OK` (6 tests pass).

- [ ] **Step 5: Add env vars to `.env.example`**

  Directly after the `MMF_DEPOSIT_GRPC_*` block, insert:

  ```bash
  # Data Test — HTTP bank simulator + bank-binding web-flow (link 1 thẻ CARD ảo vào user test, xem
  # service_http_bank_binding.py). 2 host cố định (đối chiếu từ flexauto's checked-in REST
  # template) — chỉ BANK_SIMULATOR_BASIC_AUTH là credential thật cần điền, xin từ team quản lý
  # bank simulator QC.
  BANK_SIMULATOR_HTTP_URL=https://qcsm-adm.zalopay.vn
  BANK_SIMULATOR_BASIC_AUTH=
  BANK_BINDING_HTTP_URL=https://socialdev.zalopay.vn
  BANK_BINDING_HTTP_TIMEOUT_S=20
  ```

- [ ] **Step 6: Commit**

  ```bash
  git add apps/ce_workflow_agent/service_http_bank_binding.py \
          apps/ce_workflow_agent/test_service_http_bank_binding.py \
          .env.example
  git commit -m "$(cat <<'EOF'
  Add HTTP bank-simulator + bank-binding client (link CARD to test user)

  Ports flexauto's mock-OTP CARD linking flow (gen virtual card -> bind
  -> poll status -> verify OTP -> poll status) as a stdlib urllib
  client, scoped to CARD-type banks only.
  EOF
  )"
  ```

---

## Task 3: Route `/data-test/link-bank` in `app.py`

**Files:**
- Modify: `apps/ce_workflow_agent/app.py`
- Test: `apps/ce_workflow_agent/test_data_test_link_bank_route.py`

**Interfaces:**
- Consumes: `service_grpc_session.create_session(zalopay_id) -> str`,
  `service_grpc_session.SessionServiceError`,
  `service_http_bank_binding.link_card_bank(zlp_token, phone_number, identity_number, bank_name) -> dict`,
  `service_http_bank_binding.BankBindingError`.
- Produces: `POST /data-test/link-bank` route, importable as `webapp.data_test_link_bank`.

- [ ] **Step 1: Write the failing route test**

  Create `apps/ce_workflow_agent/test_data_test_link_bank_route.py`:

  ```python
  import os
  import sys
  import unittest
  from pathlib import Path
  from unittest.mock import patch

  APP_DIR = Path(__file__).resolve().parent
  sys.path.insert(0, str(APP_DIR))
  os.environ.setdefault("WEB_PASSWORD", "test-password")
  os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")

  import app as webapp  # noqa: E402


  class _FormRequestStub:
      def __init__(self, form_data):
          self.session = {}
          self._form_data = form_data

      async def form(self):
          return self._form_data


  class DataTestLinkBankRouteTest(unittest.IsolatedAsyncioTestCase):
      async def test_missing_required_field_flashes_error_and_redirects(self):
          request = _FormRequestStub({"user_id": "", "phone_number": "84900000000",
                                       "identity_number": "012345678901", "bank": "VIETIN_CARD"})
          response = await webapp.data_test_link_bank(request, user="qe")
          self.assertEqual(response.status_code, 303)
          self.assertEqual(response.headers["location"], "/data-test")
          self.assertEqual(request.session["_flashes"][-1]["category"], "error")

      async def test_success_flow_creates_session_then_links_bank(self):
          request = _FormRequestStub({
              "user_id": "260101000000001", "phone_number": "84900000000",
              "identity_number": "012345678901", "bank": "VIETIN_CARD",
          })
          with patch.object(webapp.sessvc, "create_session", return_value="zlp-fake-token") as create_session, \
               patch.object(
                   webapp.bankbindsvc, "link_card_bank",
                   return_value={"account_no": "9704150000000001", "bank_code": "VTB", "bank_name": "VIETIN_CARD"},
               ) as link_card_bank:
              response = await webapp.data_test_link_bank(request, user="qe")
          self.assertEqual(response.status_code, 303)
          self.assertEqual(response.headers["location"], "/data-test")
          create_session.assert_called_once_with("260101000000001")
          link_card_bank.assert_called_once_with(
              "zlp-fake-token", "84900000000", "012345678901", "VIETIN_CARD",
          )
          self.assertEqual(request.session["_flashes"][-1]["category"], "success")
          self.assertIn("9704150000000001", request.session["_flashes"][-1]["message"])

      async def test_session_service_error_flashes_error(self):
          request = _FormRequestStub({
              "user_id": "260101000000001", "phone_number": "84900000000",
              "identity_number": "012345678901", "bank": "VIETIN_CARD",
          })
          with patch.object(
              webapp.sessvc, "create_session",
              side_effect=webapp.sessvc.SessionServiceError("boom"),
          ):
              response = await webapp.data_test_link_bank(request, user="qe")
          self.assertEqual(response.status_code, 303)
          self.assertEqual(request.session["_flashes"][-1]["category"], "error")

      async def test_bank_binding_error_flashes_error(self):
          request = _FormRequestStub({
              "user_id": "260101000000001", "phone_number": "84900000000",
              "identity_number": "012345678901", "bank": "VIETIN_CARD",
          })
          with patch.object(webapp.sessvc, "create_session", return_value="zlp-fake-token"), \
               patch.object(
                   webapp.bankbindsvc, "link_card_bank",
                   side_effect=webapp.bankbindsvc.BankBindingError("boom"),
               ):
              response = await webapp.data_test_link_bank(request, user="qe")
          self.assertEqual(response.status_code, 303)
          self.assertEqual(request.session["_flashes"][-1]["category"], "error")


  if __name__ == "__main__":
      unittest.main()
  ```

- [ ] **Step 2: Run the test to verify it fails**

  Run: `cd apps/ce_workflow_agent && .venv/bin/python -m unittest test_data_test_link_bank_route -v`
  Expected: `AttributeError: module 'app' has no attribute 'sessvc'` (or `data_test_link_bank`).

- [ ] **Step 3: Wire the import and route into `app.py`**

  In `apps/ce_workflow_agent/app.py`, add to the import block (after line 40,
  `import service_http_bookkeeping as bkksvc`):

  ```python
  import service_grpc_session as sessvc
  import service_http_bank_binding as bankbindsvc
  ```

  Then add the new route directly after `data_test_confirm_mmf_deposit()` (after line 5057, before
  the trailing blank line at 5059):

  ```python
  @app.post("/data-test/link-bank")
  async def data_test_link_bank(request: Request, user: str = Depends(require_login)):
      """Link 1 thẻ CARD ảo vào user test THẬT — 2 bước: (1) gRPC SessionService.CreateSession lấy
      zlp_token cho user_id đã tồn tại (service_grpc_session.py, không cần Phone+PIN), (2) HTTP bank
      simulator + bank-mapping-pci web-flow sinh thẻ ảo và bind, xác thực OTP giả lập cố định
      (service_http_bank_binding.py). Chỉ hỗ trợ bank type CARD — xem CARD_BANKS."""
      form = await request.form()
      user_id = str(form.get("user_id") or "").strip()
      phone_number = str(form.get("phone_number") or "").strip()
      identity_number = str(form.get("identity_number") or "").strip()
      bank_name = str(form.get("bank") or "").strip()
      if not user_id or not phone_number or not identity_number or not bank_name:
          flash(request, "Cần điền đủ UserID, Số điện thoại, Số giấy tờ và chọn Bank để link.", "error")
          return RedirectResponse(url="/data-test", status_code=303)
      try:
          zlp_token = await asyncio.to_thread(sessvc.create_session, user_id)
      except sessvc.SessionServiceError as exc:
          flash(request, f"Không thể tạo session cho UserID {user_id}: {exc}", "error")
          return RedirectResponse(url="/data-test", status_code=303)
      try:
          result = await asyncio.to_thread(
              bankbindsvc.link_card_bank, zlp_token, phone_number, identity_number, bank_name,
          )
      except bankbindsvc.BankBindingError as exc:
          flash(request, f"Không thể link bank {bank_name} cho UserID {user_id}: {exc}", "error")
          return RedirectResponse(url="/data-test", status_code=303)
      flash(
          request,
          f"Đã link bank {result['bank_name']} ({result['bank_code']}) cho UserID {user_id}: "
          f"accountNo={result['account_no']}.",
      )
      return RedirectResponse(url="/data-test", status_code=303)
  ```

- [ ] **Step 4: Run the test to verify it passes**

  Run: `cd apps/ce_workflow_agent && .venv/bin/python -m unittest test_data_test_link_bank_route -v`
  Expected: `OK` (4 tests pass).

- [ ] **Step 5: Commit**

  ```bash
  git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/test_data_test_link_bank_route.py
  git commit -m "$(cat <<'EOF'
  Add POST /data-test/link-bank route

  Orchestrates service_grpc_session.create_session() then
  service_http_bank_binding.link_card_bank(), following the same
  form/flash/redirect pattern as every other /data-test/* action.
  EOF
  )"
  ```

---

## Task 4: "Link Bank (CARD)" form on `data_test.html`

**Files:**
- Modify: `apps/ce_workflow_agent/templates/data_test.html`
- Test: `apps/ce_workflow_agent/test_data_test_link_bank_template.py`

**Interfaces:**
- Consumes: `POST /data-test/link-bank` (Task 3), `CARD_BANKS` keys (hardcoded as `<option>`s,
  mirroring how the existing "Deposit flow" `<select>` on this same page hardcodes its options
  rather than receiving them from Python context).

- [ ] **Step 1: Write the failing template contract test**

  Create `apps/ce_workflow_agent/test_data_test_link_bank_template.py`:

  ```python
  import unittest
  from pathlib import Path

  APP_DIR = Path(__file__).resolve().parent


  class DataTestLinkBankTemplateTest(unittest.TestCase):
      def test_link_bank_form_present_with_required_fields(self):
          template = (APP_DIR / "templates" / "data_test.html").read_text(encoding="utf-8")
          self.assertIn('action="/data-test/link-bank"', template)
          self.assertIn('name="user_id"', template)
          self.assertIn('name="phone_number"', template)
          self.assertIn('name="identity_number"', template)
          self.assertIn('name="bank"', template)
          self.assertIn('value="VIETIN_CARD"', template)
          self.assertIn('value="TCB_VISA_INTERNATIONAL_CARD"', template)


  if __name__ == "__main__":
      unittest.main()
  ```

- [ ] **Step 2: Run the test to verify it fails**

  Run: `cd apps/ce_workflow_agent && .venv/bin/python -m unittest test_data_test_link_bank_template -v`
  Expected: `AssertionError` (form not present yet).

- [ ] **Step 3: Add the form section to `data_test.html`**

  In `apps/ce_workflow_agent/templates/data_test.html`, insert a new `<div class="card">` section
  directly after the MMF deposit section's closing `</div>` (after line 228, before line 230's
  `<div id="data-test-results-workspace" ...>`):

  ```html
  <div class="card" style="margin-bottom:16px">
    <div class="qtm-section-label">gRPC SessionService + HTTP bank-binding</div>
    <h2 style="margin:4px 0 8px">🏦 Link Bank (CARD) cho user test</h2>
    <p class="muted" style="font-size:13px; margin-bottom:12px">Sinh 1 thẻ ngân hàng ảo và liên kết
      vào user test, xác thực bằng OTP giả lập cố định. Chỉ hỗ trợ bank type CARD.</p>
    <form method="post" action="/data-test/link-bank" class="test-data-form"
          data-loading-container-id="data-test-results-workspace"
          data-loading-message="Đang sinh thẻ + link bank…"
          data-cancel-label="Hủy link bank">
      <div class="test-data-form-meta">
        <div class="form-row">
          <label for="linkbank-userid">UserID <span class="test-data-recommended">bắt buộc</span></label>
          <input id="linkbank-userid" name="user_id" type="text" placeholder="vd 260814000000023"
                 value="{{ grpc_created_user_id or '' }}" required>
        </div>
        <div class="form-row">
          <label for="linkbank-phone">Số điện thoại <span class="test-data-recommended">bắt buộc</span></label>
          <input id="linkbank-phone" name="phone_number" type="text" placeholder="vd 84900000000" required>
        </div>
      </div>
      <div class="test-data-form-meta">
        <div class="form-row">
          <label for="linkbank-identity">Số giấy tờ <span class="test-data-recommended">bắt buộc</span></label>
          <input id="linkbank-identity" name="identity_number" type="text" placeholder="12 ký tự CCCD" required>
        </div>
        <div class="form-row">
          <label for="linkbank-bank">Bank <span class="test-data-recommended">bắt buộc</span></label>
          <select id="linkbank-bank" name="bank" required>
            <option value="VIETIN_CARD" selected>VIETIN_CARD</option>
            <option value="EXIM_CARD">EXIM_CARD</option>
            <option value="BANVIET_CARD">BANVIET_CARD</option>
            <option value="OCEAN_CARD">OCEAN_CARD</option>
            <option value="SCB_CARD">SCB_CARD</option>
            <option value="MB_CARD">MB_CARD</option>
            <option value="AGB_CARD">AGB_CARD</option>
            <option value="VIB_CARD">VIB_CARD</option>
            <option value="TCB_CARD">TCB_CARD</option>
            <option value="PVCB_CARD">PVCB_CARD</option>
            <option value="HDB_CARD">HDB_CARD</option>
            <option value="VCB_CARD">VCB_CARD</option>
            <option value="VCB_CARD_10">VCB_CARD_10</option>
            <option value="TPB_CARD">TPB_CARD</option>
            <option value="SEA_CARD">SEA_CARD</option>
            <option value="SGB_CARD">SGB_CARD</option>
            <option value="SGCB_CARD">SGCB_CARD</option>
            <option value="VIB_MASTER_INTERNATIONAL_CARD_1">VIB_MASTER_INTERNATIONAL_CARD_1</option>
            <option value="TCB_VISA_INTERNATIONAL_CARD">TCB_VISA_INTERNATIONAL_CARD</option>
          </select>
        </div>
      </div>
      <button type="submit" class="btn">🏦 Link Bank qua gRPC + HTTP</button>
      <p class="test-data-safe-note">Ghi thật, không phải mô phỏng.</p>
    </form>
  </div>
  ```

  Note: the `CARD_BANKS` dict keys in `service_http_bank_binding.py` (Task 2) and these `<option
  value="...">`s must stay in sync manually — both are the same fixed, rarely-changing 19-entry
  list, so no shared-source mechanism is introduced (YAGNI, matches spec's non-goal on not reading
  the CSV at runtime).

- [ ] **Step 4: Run the test to verify it passes**

  Run: `cd apps/ce_workflow_agent && .venv/bin/python -m unittest test_data_test_link_bank_template -v`
  Expected: `OK` (1 test passes).

- [ ] **Step 5: Commit**

  ```bash
  git add apps/ce_workflow_agent/templates/data_test.html \
          apps/ce_workflow_agent/test_data_test_link_bank_template.py
  git commit -m "$(cat <<'EOF'
  Add Link Bank (CARD) form to Data Test page

  Wires the new /data-test/link-bank route into the UI, following the
  same form-section pattern as every other Data Test action.
  EOF
  )"
  ```

---

## Task 5: Full-suite verification

**Files:** none (verification only)

- [ ] **Step 1: Run the full unit test suite**

  Run:
  ```bash
  .venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
  ```
  Expected: `OK`, all tests pass (including the 4 new test files from Tasks 1-4 and every
  pre-existing test).

- [ ] **Step 2: Run the compile check**

  Run:
  ```bash
  .venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
  ```
  Expected: no output (success).

- [ ] **Step 3: Run the whitespace/newline check**

  Run: `git diff --check`
  Expected: no output (success). If it reports trailing whitespace, fix it and re-run.

- [ ] **Step 4: Manually smoke-test in the browser (requires real `.env` credentials)**

  This step needs real values for `SESSION_GRPC_CLIENT_ID`/`SESSION_GRPC_CLIENT_KEY` and
  `BANK_SIMULATOR_BASIC_AUTH` in `.env` — not available to an automated agent. Document in the PR
  description that this step is pending manual verification by the operator: start the app
  (`uvicorn app:app --app-dir apps/ce_workflow_agent`), open `/data-test`, create a test user via
  the existing "Tạo user qua gRPC" form, fill the new "Link Bank (CARD)" form with that UserID +
  a phone number + a 12-char identity number, pick `VIETIN_CARD`, submit, and confirm the flash
  message reports a real `accountNo`.
