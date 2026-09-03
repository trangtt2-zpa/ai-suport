# Tách step độc lập cho outapp-ticket (Quản lý chứng từ)

## Problem

Cùng lỗi đã tìm và fix cho `user-query`/`freeze-balance`/`money-recovery`/`tpe-transaction`
(xem `docs/superpowers/specs/2026-08-28-*-independent-steps-design.md`), nhưng `outapp-ticket`
có cấu trúc phức tạp hơn hẳn: mỗi TC có **3 nút riêng biệt** — "① Tạo ticket"
(`outappCreateTicket()` → `POST .../create`), "② Submit chứng từ" (`outappSubmitDocuments()` →
`POST .../submit-documents`), "③ Kiểm tra & Duyệt" (`outappCheckAndApprove()` →
`POST .../check-and-approve`) — mỗi nút gộp NHIỀU test_steps dùng chung 1 key (`create`/
`submit`/`approve`). Khác các feature trước, `runSingleAutomatedCase()` (đã có sẵn cơ chế
`data.steps`) **không được dùng cho outapp-ticket** — 3 hàm JS trên hoàn toàn riêng biệt, chưa
hề check `data.steps`, chỉ `setRowsByKey(id, key, status, 1_CHUỖI)` — nên khi bấm ①②③ thật,
mọi dòng cùng key bị ghi đè giống hệt nhau.

## Phạm vi

Chỉ 6 TC: **TC-01, TC-02, TC-03, TC-04, TC-07, TC-12** — đây là các TC không bị block bởi
precondition (khác TC-05/06/08/09/10/11, đang chặn ở "Xác minh nguồn gốc số dư Ví" vì account
dùng chung không đủ điều kiện eKYC dưới 16 tuổi + balance > 0) và có cấu trúc key chuẩn 3-nhóm
(khác TC-13/14, hoàn toàn không có key `create`/`approve`).

Chế độ `mode=api` (chỉ áp dụng cho nút ①③) **giữ nguyên hành vi cũ** — route không build
`"steps"` cho nhánh này, JS tự fallback về broadcast cũ (đã có sẵn cơ chế, xem phần JS bên
dưới). Không cần thay đổi gì cho api mode trong đợt này.

## ① Create — thêm checkpoint thật vào `browser_outapp.py::_do_create()`

Đọc code thật xác nhận: `ticket_id`/`hash_link` lấy TRỰC TIẾP từ response API
`POST .../api/ticket/create`, **không còn** bước "tìm lại ticket qua bảng, bấm icon Copy" (đã bỏ
từ trước, dùng response trực tiếp để tránh đọc nhầm ticket cũ). 5 checkpoint thật hiện có trong
`_do_create()`:

1. `login` — sau `_ensure_logged_in(page)` + `_dismiss_stray_modal(page)`.
2. `navigate` — sau khi bấm "Tạo Link", modal mở.
3. `fill` — sau khi điền xong cả 4 field (UserId, Loại yêu cầu, Nguồn yêu cầu, SĐT nhận ZNS).
4. `submit_api` — sau khi bấm "Tạo", đọc được `ticket_id`/`status` từ response thật.
5. `open_hash_link` — sau khi mở hash link ở tab mới thành công.

**Thay đổi `_do_create()`:** thêm dict cục bộ `checkpoints = {}`, ghi 1 dòng text ngắn vào đúng
5 thời điểm trên (chỉ ghi, không đổi logic/thứ tự action nào), trả thêm
`"checkpoints": checkpoints` trong dict return cuối cùng. Vì hàm raise ngay khi bước nào lỗi
(không return dict), tới được `return` nghĩa là cả 5 checkpoint chắc chắn đã ghi đủ.

**TC-01 hiện có 6 step "create" nhưng step thứ 5 ("tìm lại ticket qua bảng, bấm icon Copy") đã
lỗi thời** — không còn khớp code thật. Gộp lại còn **5 step**, khớp đúng 5 checkpoint, đồng nhất
với TC-02/03 (vốn đã mô tả đúng hành vi 5-bước này).

**Mapping key trong `REGRESSION_CASES`:**
- TC-01/02/03 (5 step "create"): đổi `"key"` thành `login`/`navigate`/`fill`/`submit_api`/
  `open_hash_link` theo đúng thứ tự.
- TC-04/07/12 (1 step "create"): giữ 1 key `create`, actual text gộp cả 5 checkpoint thành 1
  chuỗi nối nhau. TC-04 thêm dòng trạng thái khoá tài khoản (route đã tự khoá trước khi gọi
  `create_ticket()`) vào đầu chuỗi.

**Route (`outapp_regression_create()`):** helper `_outapp_create_steps(tc_id, result, lock_note=None)`
build `"steps"` theo 2 nhánh trên, gắn vào `result["steps"]` trước khi return (chỉ nhánh
`mode="browser"`).

## ② Submit — dùng `stages`/`uploads` đã có sẵn, không đổi `browser_outapp.py`

`submit_documents()` đã trả `{"stages": [...], "final_status", "search_error", "all_uploads_ok",
"passed"}` — `stages[i] = {"stage", "slots_found", "slots_set", "uploads": [{"label","ok","detail"}]}`.
Dữ liệu này ĐÃ ĐỦ chi tiết, chỉ cần route/REGRESSION_CASES tận dụng, không cần capture gì mới.

**Mapping theo index** (quyết định đã chốt): N-1 dòng đầu ↔ `stages[0..N-2]`, dòng cuối ↔ check
final status (`final_status`/`search_error`).

- TC-01/02 (3 dòng "submit", thực tế luôn ra đúng 2 stage): key `submit_1` (stages[0]),
  `submit_2` (stages[1]), `submit_final` (final status check).
- TC-03 (2 dòng, thực tế luôn ra đúng 1 stage — không có bước "Xác minh nguồn gốc"): key
  `submit_1` (stages[0]), `submit_final`.
- TC-04/07/12 (1 dòng): key `submit`, gộp MỌI stage + final status thành 1 chuỗi (không phụ
  thuộc số stage thật — đúng nguyên tắc "số giai đoạn KHÔNG cố định" đã ghi trong code).

**Fallback an toàn:** nếu số `stages` thật trả về KHÁC kỳ vọng (2 cho TC-01/02, 1 cho TC-03 —
có thể xảy ra vì "số giai đoạn phụ thuộc điều kiện thật của user"), route tự động gộp về đúng 1
key `submit` (không index lỗi/crash) thay vì cố ép vào `submit_1`/`submit_2`/`submit_final`.

**Route (`outapp_regression_submit_documents()`):** helper `_outapp_submit_steps(tc_id, result)`
implement đúng logic trên, gắn vào `result["steps"]` trước khi return.

## ③ Duyệt — dùng `verified_before_approve`/`comment_posted`/`status` đã có sẵn

`approve_ticket()` đã trả `{"status","passed","detail","verified_before_approve": {"request_type",
"status_before","has_documents"}, "comment_posted"}`. Dữ liệu tách rõ 2 giai đoạn: verify+bình
luận (TRƯỚC duyệt) và status cuối (SAU duyệt).

- TC-01/02/03/04/12 (2 dòng "approve"): key `verify` (verified_before_approve + comment_posted),
  key `final` (status sau duyệt + `passed`). TC-04 thêm cảnh báo unlock (`result.get(
  "restore_warning")`, nếu có) vào cuối actual text của `final`.
- TC-07 (1 dòng): key `approve`, gộp cả verify + final thành 1 chuỗi.

**Route (`outapp_regression_check_and_approve()`):** helper `_outapp_approve_steps(tc_id, result)`
implement đúng logic trên, gắn vào `result["steps"]` trước khi return (chỉ nhánh
`mode="browser"`).

## JS (`templates/feature_detail.html`)

Thêm nhánh `if (data.steps && typeof data.steps === 'object')` vào CẢ 3 hàm
`outappCreateTicket()`/`outappSubmitDocuments()`/`outappCheckAndApprove()`, đúng pattern đã có
trong `runSingleAutomatedCase()`:

```js
if (data.steps && typeof data.steps === 'object') {
  Object.entries(data.steps).forEach(([key, s]) => setRowsByKey(id, key, s.status, s.actual));
} else {
  setRowsByKey(id, 'create', 'pass', '① Ticket ' + data.ticket_id + ' — status: ' + data.status);
  // (giữ nguyên nhánh cũ cho mode=api hoặc bất kỳ response nào không có "steps")
}
```

Không đổi các dòng `setRowsByKey(id, key, 'pending', ...)` (trước khi fetch) hay nhánh `catch`
(lỗi toàn bộ request) — 2 chỗ này vẫn hợp lý dùng chung 1 text broadcast cho MỌI dòng cùng key,
đúng tinh thần `setAllRows()` đã áp dụng ở đợt trước (nhưng ở đây 3 hàm này chưa từng dùng
`setAllRows()` — có thể áp dụng luôn cho nhất quán, xem phần "Thay đổi code" của plan).

## `test_steps` key changes trong `REGRESSION_CASES`

Đổi `"key"` (và với TC-01, GỘP 2 dòng "create" cuối thành 1 dòng) cho cả 6 TC theo bảng trên —
không đổi `"step"`/`"expected"` nào khác ngoài TC-01's dòng gộp (xoá dòng "tìm lại ticket qua
bảng" đã lỗi thời, giữ nguyên nội dung dòng "mở hash link").

## Error handling

Giữ nguyên hoàn toàn logic raise `HTTPException` hiện có ở mọi route. Nhánh lỗi (catch trong JS)
vẫn broadcast 1 chuỗi lỗi vào MỌI dòng cùng key — đúng trade-off đã chấp nhận ở các đợt trước
("2 step độc lập" chỉ đúng ở happy path).

## Testing

Không có unit test cho browser automation (convention repo). Verify bắt buộc chạy SỐNG qua cả 3
route (①②③, theo đúng thứ tự, dùng chung 1 `ticket_id`) cho cả 6 TC, xác nhận:
- ①: TC-01/02/03 có 5 `steps` phân biệt; TC-04/07/12 có 1 `steps` (nhưng text gộp đủ 5 checkpoint).
- ②: TC-01/02 có 3 `steps` phân biệt (2 stage + final); TC-03 có 2; TC-04/07/12 có 1.
- ③: TC-01/02/03/04/12 có 2 `steps` phân biệt (verify/final); TC-07 có 1.
- TC-04 tạo ticket thật SẼ khoá/mở khoá lại account dùng chung (`OUTAPP_TICKET_TEST_USER_ID`) —
  cần chạy TC-04 CUỐI CÙNG trong đợt live-verify (hoặc chấp nhận account bị khoá tạm thời giữa
  các TC khác, xem cảnh báo có sẵn trong `OUTAPP_TC_CONFIG["TC-04"]`).

Chạy `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'` +
`compileall` + `git diff --check` sau mỗi thay đổi.
