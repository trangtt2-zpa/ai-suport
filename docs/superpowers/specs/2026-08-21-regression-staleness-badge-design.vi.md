# Staleness badge cho regression case

*(Bản tiếng Việt của [2026-08-21-regression-staleness-badge-design.md](2026-08-21-regression-staleness-badge-design.md) — bản tiếng Anh là bản chính thức khi có khác biệt.)*

## Vấn đề

Các entry trong `REGRESSION_CASES` (`apps/ce_workflow_agent/app.py`) hiện không có ghi nhận
có cấu trúc nào về lần cuối automation của test case đó được xác nhận đúng trên CS Tool thật.
Thông tin này — nếu có — chỉ nằm dạng comment tự do "verify thật (ngày)" rải rác trong docstring
`browser_*.py` và các đoạn văn `docs/features/*.md` (theo đúng quy ước CLAUDE.md đã ghi), không
gắn với bất kỳ `TC-xx` cụ thể nào theo cách máy đọc được. Operator hay kỹ sư nhìn vào 1 dòng
regression case hôm nay không có cách nào biết ngay automation phía sau nó được verify tuần
trước hay 8 tháng trước. Cơ chế staleness hiện có (`_check_staleness()`) chỉ so sánh 1 *doc*
Main Feature với nguồn Confluence của nó, hoàn toàn không biết gì về từng regression case riêng
lẻ.

## Phạm vi

Thêm 1 field "verify lần cuối" có cấu trúc cho từng test case, và 1 staleness badge trong tab
regression của `feature_detail.html` cảnh báo khi automation của case đó chưa được verify quá
60 ngày. Chỉ làm cơ chế — dự án này **không** backfill ngày lịch sử cho các test case đã có
(việc nhập liệu, không phải việc code, cố tình để ngoài phạm vi theo lựa chọn rõ ràng của user
lúc thiết kế); kỹ sư tự điền `"verified"` từ giờ về sau mỗi khi verify thật 1 case.

## Thiết kế

**Field mới trên dict test case của `REGRESSION_CASES`**: `"verified": "YYYY-MM-DD"` (string
thường, optional — hầu hết entry sẽ chưa có field này cho tới khi ai đó verify đúng case đó từ
giờ về sau). Chỉ có ý nghĩa với case nào cũng có key `"automated"` (`True` hoặc `"single"`) —
case không có key này là demo/simulate (`Math.random()` phía client theo quy ước hiện có),
không có automation thật nên không áp dụng staleness.

**Hằng số mới**, cạnh `_STALENESS_CACHE_TTL` hiện có:

```python
REGRESSION_STALENESS_DAYS = 60
```

**Helper mới**, tính staleness không cần gọi API ngoài (khác `_check_staleness()` — hàm đó gọi
Confluence; hàm này chỉ so ngày hôm nay với 1 string đã lưu sẵn, nên không cần cache):

```python
def _regression_case_staleness(tc):
    verified = tc.get("verified")
    if not tc.get("automated") or not verified:
        return None
    verified_date = date.fromisoformat(verified)
    days_since = (date.today() - verified_date).days
    return {
        "verified": verified,
        "days_since": days_since,
        "stale": days_since > REGRESSION_STALENESS_DAYS,
    }
```

Trả `None` (im lặng, không badge gì cả) cho: case không automated, và case automated nhưng
chưa có `"verified"` — đúng theo lựa chọn không tự tạo cảnh báo giả cho case chưa kịp backfill.

**Wiring**: merge kết quả vào từng dict test case ngay trong `_grouped_regression_cases(slug)`
(`app.py`) hiện có — đúng hàm đang merge `group`/`group_key` — không cần đổi route, vì handler
GET `/features/{slug}` đã gọi hàm này và truyền kết quả cho template rồi.

**Template** (`feature_detail.html`): thêm 1 dòng ngay dưới dòng "Lần chạy gần nhất: ..." hiện
có của mỗi test case, chỉ render khi `{% if tc.staleness %}`:
- Không stale: `Verify thật lần cuối: {{ tc.staleness.verified }}` — chữ mờ, cùng trọng lượng
  hình ảnh với "Lần chạy gần nhất".
- Stale (`tc.staleness.stale`): `⚠️ Verify thật lần cuối: {{ tc.staleness.verified }} ({{
  tc.staleness.days_since }} ngày trước) — có thể đã lỗi thời` — dùng đúng màu warning mà banner
  staleness cấp trang hiện có đang dùng (`var(--danger)` hoặc token tương đương — xác nhận
  chính xác lúc viết plan).

## Testing

Khác mọi thay đổi `browser_*.py` trong repo này, `_regression_case_staleness()` là Python thuần,
không phụ thuộc Playwright/browser thật — unit test được hoàn toàn bằng `unittest.TestCase`
thường:
- Case không automated → `None`.
- Case automated, chưa có `"verified"` → `None`.
- Case automated, `"verified"` cách đây `<= 60` ngày → `stale: False`.
- Case automated, `"verified"` cách đây `> 60` ngày → `stale: True`.
- Biên: đúng 60 ngày → `stale: False` (dùng `>`, không phải `>=`, theo code ở trên).

Phần render template (dòng mới hiện/không hiện, đúng style) kiểm tra được theo đúng cách repo
này đang kiểm tra nội dung template khác: 1 `unittest.TestCase` đọc file template thô, assert
các đoạn string mong đợi có nằm trong khối `{% if tc.staleness %}` hay không — verify trực quan
thật (có đẹp không, màu đúng không) để lại cho 1 lần xem nhanh trên app đang chạy, khớp với quy
ước repo này (chỉ tương tác CS Tool thật mới cần verify tay) — đây là Jinja/CSS thuần, không
phải browser automation.

## Ngoài phạm vi

- Không backfill ngày `"verified"` lịch sử cho các test case đã có — lựa chọn rõ ràng của user.
- Không đổi `_check_staleness()` hay banner staleness Main Feature doc-vs-Confluence hiện có —
  2 cơ chế độc lập trả lời 2 câu hỏi khác nhau (nội dung doc vs nguồn Confluence; automation
  test case vs CS Tool thật), nên giữ tách biệt.
- Không thêm UI để *đặt* ngày `"verified"` từ browser (vd nút "đánh dấu đã verify hôm nay") —
  sửa tay giống mọi field khác của `REGRESSION_CASES` hiện tại.
- Không có ngưỡng riêng theo slug/case — chỉ 1 `REGRESSION_STALENESS_DAYS` chung.
