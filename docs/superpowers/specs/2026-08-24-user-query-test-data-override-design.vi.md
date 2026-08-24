# Editable, persisted test data per testcase — "Thông tin tài khoản" (user-query)

## Problem

Mọi testcase automation cho feature "Thông tin tài khoản" hiện đang đọc giá trị input từ các
hằng số Python hardcode (`USER_QUERY_TC_CONFIG` trong `app.py`, cộng thêm vài hằng số rải rác
được backing bởi env var như `USER_QUERY_LOCK_DESCRIPTION`). Tab "🧬 Data Test" sẵn có của web app
(`service_test_data_factory.py`) nhìn qua thì tưởng cho phép operator đổi các giá trị này, nhưng
thực ra không — điền form đó chỉ lưu một record "spec pack" vào SQLite để ghi lại intent, chứ
không có route nào thực sự chạy testcase (`user_query_regression_run()`) đọc lại pack đó. Operator
không có cách nào chỉnh giá trị mà một TC cụ thể sẽ dùng nếu không sửa source Python.

Điều user muốn: giữ nguyên mọi giá trị hardcode hiện tại làm default (không bao giờ mất), nhưng
cho operator đổi được giá trị mà một TC cụ thể thực sự dùng, ngay trên tab Data Test, và thay đổi
đó phải được lưu lại (không mất khi reload/restart) cho tới khi được reset về default một cách
rõ ràng.

## Non-goals

- **Không phải Test Data Factory hiện có.** Cơ chế pack của `service_test_data_factory.py` được
  thiết kế chủ ý là `SPEC_ONLY` (field `disclaimer` của chính nó đã nói rõ không có automation
  thật nào đọc nó) và phục vụ một mục đích khác — ghi lại việc chuẩn bị cho các scenario cần setup
  thủ công thật. Feature này không đụng vào table, route, hay UI đó. Nó thêm một cơ chế mới, hoàn
  toàn riêng biệt.
- **Không phải nhiều bộ data được đặt tên cho mỗi TC.** Mỗi TC chỉ có đúng một "giá trị hiện tại"
  cho mỗi field có thể override — hoặc là default ở mức code, hoặc là override đã lưu. Không có
  scenario library, không cho chọn giữa nhiều bộ đã lưu. (Đã confirm với user trong buổi
  brainstorming.)
- **Chưa áp dụng cho các feature CSTool khác.** Chỉ scope trong `user-query`. Nếu thấy hữu ích, cơ
  chế tương tự có thể mở rộng sang `outapp-ticket`/`freeze-balance`/`money-recovery`/
  `tpe-transaction` như một follow-up riêng.
- **Không bao gồm TC-14/15/16 hay TC-17/18/19.** TC-14/15/16 (Hậu kiểm KYC/Face Authen) tác động
  lên bất kỳ row nào đang đứng đầu/cuối trong một queue khách hàng thật đang live — không có
  "test data" nào để override. TC-17/18/19 chủ ý sinh mới một UserID + số điện thoại qua gRPC ở
  mỗi lần Run (một thiết kế đã quyết định từ trước trong session này, chính là để không còn phụ
  thuộc vào bất kỳ giá trị cố định/chia sẻ nào) — thêm override ở đây sẽ đi ngược lại thiết kế đó.
  Cả hai đều bị loại trừ rõ ràng.

## Scope: which TCs, which fields

14 TC được hỗ trợ override. Giá trị default của mỗi field được *đọc từ*, không phải copy lại từ,
các hằng số hiện có — bảng field-schema dưới đây lưu lại default của mỗi field đến từ hằng số nào,
để chỉ có đúng một nơi mỗi default được viết ra.

| TC | Overridable fields | Existing default source |
|---|---|---|
| TC-01 | `user_id` | `_require_test_user_id()` |
| TC-02 | `user_id`, `search_value` (Số giấy tờ) | `_require_test_user_id()`, `USER_QUERY_TC_CONFIG["TC-02"]["search_value"]` |
| TC-03 | `user_id` (not-found id) | `USER_QUERY_TC_CONFIG["TC-03"]["search_value"]` |
| TC-04 | `user_id`, `search_value` (Số điện thoại) | `_require_test_user_id()`, `USER_QUERY_TC_CONFIG["TC-04"]["search_value"]` |
| TC-05 | `user_id`, `search_value` (SĐT Zalo) | `_require_test_user_id()`, `USER_QUERY_TC_CONFIG["TC-05"]["search_value"]` |
| TC-06 | `user_id`, `search_value` (ZALO_ID) | `_require_test_user_id()`, `USER_QUERY_TC_CONFIG["TC-06"]["search_value"]` |
| TC-07 | `user_id`, `lock_reason` | `_require_test_user_id()`, `buqsvc.DEFAULT_LOCK_REASON` |
| TC-08 | `user_id`, `fraud_comment` | `_require_test_user_id()`, `USER_QUERY_FRAUD_COMMENT` |
| TC-09 | `user_id`, `toggle_reason` | `_require_test_user_id()`, `USER_QUERY_MMF_TOGGLE_REASON` |
| TC-10 | `user_id` | `_require_test_user_id()` |
| TC-11 | `user_id` | `_require_test_user_id()` |
| TC-12 | `file_path` | `buqsvc.BULK_ACCOUNT_TEST_FILE` |
| TC-13 | `file_path` | `buqsvc.BULK_MMF_TEST_FILE` |
| TC-20 | `user_id` | `_require_test_user_id()` |

`info_type` (loại tra cứu nào trong 5 loại mà TC-01/02/04/05/06 mỗi TC kiểm tra) **không** override
được — nó là identity của chính TC đó, không phải test data. Đổi field mà `search_value` phải
thuộc về (ví dụ số giấy tờ vs số điện thoại) chỉ có ý nghĩa nếu chạy một TC khác.

User đã confirm rõ ràng: `user_id` **có** override theo từng TC (không bị pin theo biến global
chung `OUTAPP_TICKET_TEST_USER_ID`) — override đã lưu của mỗi TC độc lập với nhau, nên TC-02 có
thể trỏ tới một test account khác với TC-07 mà không ảnh hưởng gì. Điều này không cần xử lý đặc
biệt gì thêm: mọi function liên quan đều đã verify kết quả của nó dựa trên đúng `user_id` được
truyền vào, nên truyền một giá trị khác vốn đã là behavior đúng sẵn, không phải một code path mới.

## Data model

Module service mới `apps/ce_workflow_agent/service_test_data_override.py`, theo đúng pattern cấu
trúc như `service_notes.py`/`service_tc_requests.py` (backing bởi SQLite, có file `.sqlite3` riêng,
có env override riêng cho `DB_PATH` — `CE_TEST_DATA_OVERRIDE_DB_PATH`).

Table `test_data_overrides`:

| Column | Type | Notes |
|---|---|---|
| `feature_slug` | TEXT | `user-query` cho hiện tại |
| `tc_id` | TEXT | ví dụ `TC-02` |
| `field_key` | TEXT | ví dụ `search_value` |
| `value` | TEXT | giá trị override, đúng như đã nhập |
| `updated_at` | TEXT (ISO) | ghi đè tại chỗ, không giữ lịch sử — cùng mức đơn giản như Notes/TC Requests |
| `updated_by` | TEXT | `WEB_USER` đang đăng nhập, người thay đổi lần gần nhất |

Primary key `(feature_slug, tc_id, field_key)`. Một row *không tồn tại* nghĩa là "đang dùng
default" — xóa một row (qua reset-to-default) là cách để field đó quay lại default ở mức code;
default bản thân nó không bao giờ được lưu trong table này.

Ba function:
- `get_current_value(feature_slug, tc_id, field_key, default)` → override đã lưu, hoặc `default`
  nếu không có row nào. Mọi call site đều tự truyền giá trị hardcode hiện có của nó làm `default`,
  nên function này không thể nào trả về `None`/rỗng trừ khi chính `default` của caller là như vậy.
- `set_override(feature_slug, tc_id, field_key, value, updated_by)` → upsert.
- `reset_to_default(feature_slug, tc_id, field_key)` → xóa row nếu có (no-op nếu không có).
- `list_overrides(feature_slug)` → toàn bộ row hiện tại của một feature, keyed theo
  `(tc_id, field_key)`, dùng một lần mỗi lượt render trang để tránh N query khi build tab Data
  Test / danh sách test_data.

## Field schema

Một dict mới trong `app.py`, `USER_QUERY_TC_OVERRIDE_FIELDS`, keyed theo `tc_id`, mỗi entry là một
list các `{"key", "label", "default": <callable returning current default>}`. Dùng callable (thay
vì literal) cho `default` là quan trọng vì vài default lấy từ hằng số backing bởi env var mà chỉ
ổn định tại thời điểm gọi (`_require_test_user_id()` raise nếu chưa set, còn giá trị
`USER_QUERY_TC_CONFIG` đã là hằng số ở module-level nên chỉ cần một lambda trả về chúng là đủ):

```python
USER_QUERY_TC_OVERRIDE_FIELDS = {
    "TC-01": [{"key": "user_id", "label": "UserId", "default": _require_test_user_id}],
    "TC-02": [
        {"key": "user_id", "label": "UserId", "default": _require_test_user_id},
        {"key": "search_value", "label": "Số giấy tờ",
         "default": lambda: USER_QUERY_TC_CONFIG["TC-02"]["search_value"]},
    ],
    # ... one entry per row in the table above ...
}
```

## UI: Data Test tab

Một block mới trong `datatest-section` của `feature_detail.html`, đặt dưới form "Tạo test data
pack" hiện có (giữ nguyên không đụng) — một list đơn giản, mỗi row là một field có thể override
trong số 14 TC:

```
🔧 Giá trị đang dùng cho từng testcase

TC-01  UserId            250505000000976                          [Sửa]
TC-02  UserId            250505000000976                          [Sửa]
       Số giấy tờ         040300018544                              [Sửa]
TC-07  UserId            250505000000976                          [Sửa]
       Lý do khóa         Khóa theo yêu cầu chủ ví Zalopay...       [Sửa]
...
```

"Sửa" đổi cell giá trị thành một text input cùng nút "Lưu"/"Hủy" (cùng shape tương tác như
"Chỉnh sửa"/"Lưu chỉnh sửa" của Test Design, nhưng lần này thực sự persist server-side qua
`POST /features/user-query/test-data-override/save`). Một field mà giá trị hiện tại khác với
default sẽ hiện một badge nhỏ "(đã đổi)" cùng nút "Dùng lại mặc định" gọi
`POST /features/user-query/test-data-override/reset`.

Cả hai route đều re-render đúng block này (response là một HTML fragment nhỏ, swap vào qua
`fetch()`), không reload cả trang — nhất quán với pattern `data-loading-*` / cập nhật fragment mà
app này đã dùng ở những nơi khác.

## Keeping the Regression tab honest

List `test_data` theo từng TC ở tab Regression (cái hiển thị label kiểu "Zalopay_id (Userid):
250505000000976") hiện tại **chỉ để hiển thị**, được build từ các string tĩnh trong
`REGRESSION_CASES`. Nếu để nguyên, nó sẽ hiển thị default cũ mãi mãi ngay cả sau khi một override
đã được lưu ở nơi khác — gây nhầm lẫn, vì Run sẽ âm thầm dùng một giá trị khác với cái đang hiển
thị.

Cách xử lý: khi build `regression_cases` cho template (`_grouped_regression_cases()` hoặc route
render `feature_detail.html`), với mọi TC nằm trong `USER_QUERY_TC_OVERRIDE_FIELDS`, resolve giá
trị hiện tại của mỗi field có thể override qua `get_current_value()` và chèn nó vào các entry
`test_data` đã có sẵn của TC đó, thay cho substring default hardcode, keyed bằng field `"key"`
được thêm vào các dict `test_data` đó (cùng cơ chế `key` đã dùng cho việc hiển thị post-run của
`saveTestDataValue`/`loadTestData` — tái dùng convention có sẵn này cho một mục đích khác: hiển
thị input *hiện tại* trước khi run, không phải một *kết quả* sau khi run).

## Run flow

`user_query_regression_run()`, với mỗi TC trong 14 TC, resolve mỗi field có thể override qua
`get_current_value(...)` trước khi gọi vào `browser_userquery`, thay cho việc đọc trực tiếp
`USER_QUERY_TC_CONFIG`/hằng số backing bởi env var. Để tránh khai báo default của mỗi field ở hai
nơi (một lần trong `USER_QUERY_TC_OVERRIDE_FIELDS` cho UI, một lần nữa inline trong route), route
resolve thông qua cùng dict schema đó — một helper nhỏ làm việc lookup cho bất kỳ TC nào đang chạy:

```python
def _resolve_override_values(tc_id):
    return {
        f["key"]: tdovsvc.get_current_value("user-query", tc_id, f["key"], f["default"]())
        for f in USER_QUERY_TC_OVERRIDE_FIELDS.get(tc_id, [])
    }

# TC-02:
if tc_id == "TC-02":
    values = _resolve_override_values("TC-02")
    result = await buqsvc.search_profile(
        values["user_id"], info_type="Số giấy tờ", search_value=values["search_value"],
    )
    ...
```

Vì vậy các callable `default` của `USER_QUERY_TC_OVERRIDE_FIELDS` là nguồn duy nhất trả lời câu
hỏi "default của `search_value` trong TC-02 là gì" — cả listing của tab Data Test và route Run
đều gọi qua chúng, không bao giờ lặp lại literal đó ở nơi khác.

Không có thay đổi nào ở `browser_userquery.py` — mọi function trong đó đã nhận các giá trị này
như tham số thông thường. Lớp override nằm hoàn toàn trong `app.py`, giữa route và các function
automation hiện có.

## What happens with a bad override

Nếu operator override `search_value` của TC-02 thành một số giấy tờ không thuộc về `user_id`
(dù đã override hay vẫn default), cơ chế verify sẵn có của TC đó (`found UserID != user_id` →
`BrowserUserQueryError`) sẽ fail đúng như hôm nay đối với bất kỳ giá trị thực tế không khớp nào —
đây là behavior đúng, không phải bug mà feature này cần phòng tránh. Không thêm validation mới
ngoài mức nhẹ mà Data Test Factory hiện có đã làm cho form của chính nó (được tái dùng ở cùng mức
đó ở đây — không rỗng, độ dài hợp lý tối đa).

## Testing

Theo convention của repo này (dùng `unittest` thông thường, không cần browser cho lớp
storage/routing):

- `service_test_data_override.py`: unit test cho `get_current_value()` (fallback đúng khi không
  có row), round-trip `set_override()`/`reset_to_default()`, `list_overrides()`.
- Route test: lưu một override qua route POST mới và xác nhận
  `GET /features/user-query?tab=datatest` phản ánh đúng; xác nhận `GET
  /features/user-query?tab=regression` phản ánh cùng giá trị hiện tại trong `test_data`; xác nhận
  `reset` xóa nó đi và cả hai tab quay lại hiển thị default gốc.
- Không cần test browser-automation mới — việc resolve giá trị override-vs-default của
  `user_query_regression_run()` đã được kiểm tra qua các route test mới cộng với 149 test hiện có
  đang cover các function của `browser_userquery.py`, những function này không thay đổi.
