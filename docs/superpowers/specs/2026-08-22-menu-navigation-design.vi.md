# Điều hướng vào feature CS Tool bằng click menu thật thay vì goto() deep-link

*(Bản tiếng Việt của [2026-08-22-menu-navigation-design.md](2026-08-22-menu-navigation-design.md) — bản tiếng Anh là bản chính thức khi có khác biệt.)*

## Vấn đề

Người dùng nhận thấy khi chạy 1 testcase, tool "mở 2 link theo cách dán URL", và muốn thay bằng:
vào trang gốc CS Tool (`https://qc-support.zalopay.vn/ce/master/v4`) rồi click qua menu thật của
tool tới feature đích — giống cách 1 operator thật làm, thay vì `page.goto()` thẳng tới 1 URL sâu
gán cứng.

Hiện tại, cả 5 module browser automation
(`browser_outapp.py`/`browser_freeze.py`/`browser_recovery.py`/`browser_userquery.py`/
`browser_tpe.py`) đều điều hướng theo cùng 1 cách trong `_ensure_logged_in(page)`:
`page.goto(<FEATURE_DEEP_LINK>)`, với `<FEATURE_DEEP_LINK>` = `CS_ROOT_URL` (biến env `CS_URL`,
mặc định `https://qc-support.zalopay.vn/ce/master/v4`) cộng thêm 1 path gán cứng riêng của
feature (vd `/apps/ce_user_information`). Đây chính là hành vi "dán URL" người dùng đang nói tới.

## Phạm vi

- **Cả 5 module** đều áp dụng (người dùng đã xác nhận — để nhất quán).
- **Chỉ đổi điểm vào đầu tiên** trong `_ensure_logged_in()` của mỗi module. Các `page.goto()`
  nội bộ khác trong 1 module (vd `browser_userquery.py`'s `_query_request_row()` gọi lại
  `USER_REQUEST_LIST_URL` giữa 1 hành động để refresh/search lại) **ngoài phạm vi** — vẫn giữ
  nguyên hoàn toàn. Phàn nàn của người dùng cụ thể về điều hướng LÚC BẮT ĐẦU 1 tab/session, không
  phải điều hướng nội bộ giữa 1 hành động đang chạy.
- **Freeze Balance và Money Recovery sẽ có thêm vòng lặp poll+retry mà hiện chưa có** (xem mục
  "Đồng nhất cấu trúc retry" dưới đây) — người dùng đã xác nhận phần này.

## Đường click thật (đã verify sống, 2026-08-22)

Dùng session state còn hạn của shared session (`apps/ce_workflow_agent/.playwright_outapp_state.json`),
1 script Playwright tạm đã điều khiển trang gốc CS Tool thật và xác nhận mỗi đường click đều tới
đúng URL mà module tương ứng hiện đang deep-link tới:

| Feature | Module | Chuỗi click từ trang gốc | Xác nhận tới đúng |
|---|---|---|---|
| Thông tin tài khoản | `browser_userquery.py` | Click `"TÀI KHOẢN"` (exact) → click `"Thông tin"` (exact) | `.../apps/ce_user_information` |
| TPE - Thông tin giao dịch | `browser_tpe.py` | Click `"Thông tin giao dịch"` (exact) → click `"TPE - Thông tin giao dịch"` (exact) | `.../ce_loopup/tpe` |
| Phong tỏa số dư | `browser_freeze.py` | Click `"Phong toả & Thu hồi"` (exact) → click `"Đóng băng số dư"` (exact) | `.../apps/freeze_balance_module/ticket-list` |
| Thu hồi tiền | `browser_recovery.py` | Click `"Phong toả & Thu hồi"` (exact) → click `"Thu hồi"` (exact) | `.../apps/cxm_regain_money_module/requests` |
| Quản lý chứng từ | `browser_outapp.py` | Click icon thứ 2 trong `<header>` (mở modal search — feature NÀY không có mục trong sidebar, chỉ tìm được qua search chung) → điền vào input hiện ra `"chứng từ"` → click kết quả `"Outapp - Quản lý chứng từ"` (exact) | `.../apps/out_app_ticket` |

**Mọi label trên PHẢI dùng `exact=True`.** Phát hiện thật: `"Phong toả & Thu hồi"` bản thân là 1
group mà text HEADER lại CHỨA sẵn substring `"Thu hồi"` của item con — locator `text=Thu hồi`
không exact khớp trúng ngay header group (đóng group lại) thay vì đúng item con, không điều
hướng đi đâu cả. Dùng `exact=True` cho mọi click mới sửa đúng. Khớp với ghi chú sẵn có ở personal
skill `automating-antd-apps` (`~/.claude/skills/automating-antd-apps/`) về việc phải dùng
`exact=True` khi text dễ gây nhầm.

Nút search ở header không có `aria-label`/tên accessible nào để chọn theo — nó là nút thứ 2
trong các `header button.ant-btn-icon-only` (nút đầu là icon help/chat). Chọn theo index này đã
verify sống là mở đúng modal search ổn định.

## Thiết kế

### Pattern (đồng nhất cho cả 5 module)

Mỗi `_ensure_logged_in(page)` hiện có 2 giai đoạn: (1) thử nhanh — `goto` deep-link, chờ ngắn
(~4-5s) 1 marker riêng của trang đó, return sớm nếu thấy; (2) nếu không thấy, bấm "Login" + chọn
account SSO, rồi hoặc chờ 1 lần tối đa 5 phút (`browser_freeze.py`/`browser_recovery.py` hiện
tại) hoặc lặp poll goto lại deep-link mỗi 20s tối đa 5 phút (`browser_outapp.py`/
`browser_userquery.py`/`browser_tpe.py` hiện tại, vì luồng login của các module này có thể
redirect về trang gốc CS Tool thay vì quay lại đúng deep-link).

Thay đổi: đổi `goto(<FEATURE_DEEP_LINK>)` thành `goto(CS_ROOT_URL)` rồi chạy chuỗi click của
module đó (theo bảng trên), ở **cả 2 giai đoạn** (thử nhanh, và trong vòng lặp retry) — không đổi
gì khác ở phần xử lý login (vẫn click "Login" như cũ, vẫn click account tile SSO như cũ, vẫn chờ
đúng marker element như cũ, vẫn đúng class/message lỗi như cũ).

**Đồng nhất cấu trúc retry:** vì cả 5 module giờ đều xuất phát từ `CS_ROOT_URL` trước khi trigger
login, `browser_freeze.py` và `browser_recovery.py` (hiện chỉ chờ 1 lần 5 phút, không retry) sẽ
có thêm cấu trúc poll+goto-root-lại giống 3 module kia đã có — 1 bước đồng nhất mang tính phòng
ngừa, vì không còn lý do để giả định hành vi redirect sau login của freeze/recovery khác 3 module
kia khi cả 5 đều xuất phát từ cùng 1 trang gốc.

### Before/after tiêu biểu — `browser_userquery.py`

**Trước:**
```python
async def _ensure_logged_in(page):
    await page.goto(USER_QUERY_CS_URL, wait_until="load")
    try:
        await page.locator('[id="type"]').wait_for(timeout=4000)
        return
    except Exception:
        pass
    ... click Login, click account tile ...
    deadline_polls = LOGIN_WAIT_TIMEOUT_MS // 20000
    for _ in range(deadline_polls):
        try:
            await page.locator('[id="type"]').wait_for(timeout=20000)
            await _session.save_state()
            return
        except Exception:
            try:
                await page.goto(USER_QUERY_CS_URL, wait_until="load", timeout=10000)
            except Exception:
                pass
    raise BrowserUserQueryError(...)
```

**Sau:**
```python
async def _navigate_to_user_query(page):
    """Click qua menu thật từ trang gốc CS Tool tới Thông tin tài khoản — giống cách 1 operator
    thật vào tay, thay vì goto() thẳng deep-link. Verify thật 2026-08-22: "Phong toả & Thu hồi"
    là 1 group mà text chứa cả substring "Thu hồi" của item con — LUÔN dùng exact=True, non-exact
    match trúng nhầm header group (đóng lại group thay vì mở đúng item)."""
    await page.get_by_text("TÀI KHOẢN", exact=True).first.click()
    await page.wait_for_timeout(500)
    await page.get_by_text("Thông tin", exact=True).first.click()


async def _ensure_logged_in(page):
    await page.goto(CS_ROOT_URL, wait_until="load")
    try:
        await _navigate_to_user_query(page)
        await page.locator('[id="type"]').wait_for(timeout=4000)
        return
    except Exception:
        pass
    ... click Login, click account tile (không đổi) ...
    deadline_polls = LOGIN_WAIT_TIMEOUT_MS // 20000
    for _ in range(deadline_polls):
        try:
            await _navigate_to_user_query(page)
            await page.locator('[id="type"]').wait_for(timeout=20000)
            await _session.save_state()
            return
        except Exception:
            try:
                await page.goto(CS_ROOT_URL, wait_until="load", timeout=10000)
            except Exception:
                pass
    raise BrowserUserQueryError(...)
```

4 module còn lại theo đúng hình dạng này: 1 hàm nhỏ mới `_navigate_to_<feature>(page)` (riêng
từng module, không tách chung — mỗi chuỗi click khác nhau đủ nhiều, và 5 module trong repo này
vốn đã tự trùng lặp logic tương tự-nhưng-không-giống-nhau thay vì tách chung 1 abstraction) chứa
chuỗi click của module đó theo bảng trên, gọi từ cả nhánh thử nhanh và trong vòng lặp retry, với
`goto(CS_ROOT_URL)` thay cho `goto(<deep link>)` ở cả dòng đầu và dòng goto-lại trong vòng lặp.
`browser_freeze.py`/`browser_recovery.py` thêm có cấu trúc poll-loop (theo đúng hình dạng của
`browser_tpe.py`) thay cho việc chỉ chờ 1 lần 5 phút hiện tại.

### Giới hạn đã biết

Các chuỗi click trong bảng chỉ verify được ở trường hợp **session đã login sẵn** (cookie SSO của
shared session còn hạn tính tới 2026-08-22). **Nhánh retry sau khi login lại** — click qua menu
lần nữa sau khi 1 lần login SSO mới redirect về trang gốc — KHÔNG verify được nếu không chủ động
làm session hiện tại hết hạn, việc đó sẽ bắt 1 người thật phải làm lại thao tác SSO tương tác chỉ
để test, không nên tự làm. Đây là gap thật, được ghi nhận rõ: cần ai đó verify nhánh retry vào
lần tới khi session SSO tự hết hạn (theo tài liệu hiện có, khoảng ~hàng ngày) và 1 trong 5 module
này chạy. Khớp với quy ước sẵn có của repo này: browser automation thật luôn cần verify thủ công
đầu-cuối, unit test không thay thế được.

### Cập nhật CLAUDE.md

Phần tài liệu `.env` của `CLAUDE.md` cho `CS_URL` hiện ghi "Each module appends its own hardcoded
feature path on top of this (not env-configurable per feature)" — sau thay đổi này câu đó không
còn chính xác nữa (module điều hướng tới đó qua click menu, không phải nối path rồi `goto()`), cần
sửa lại câu này. Cũng cập nhật phần ghi chú implementation ở mục "4 module CSTool còn lại" để nói
rõ điều hướng lúc vào đầu giờ đi qua menu thật của CS Tool thay vì `goto()` deep-link, và ghi lại
bài học `exact=True` phát hiện được ở `"Phong toả & Thu hồi"` (đặt cạnh chỗ đang trỏ tới skill
`automating-antd-apps` ở mục "When adding a 6th module", vì đúng loại gotcha antd-navigation mà
skill đó thu thập).

## Testing

- Không có unit test nào hiện hữu đang test `_ensure_logged_in()` của 5 module này (đều cần
  browser thật + CS Tool thật) — thay đổi này không tạo thêm gap automated test nào ngoài gap đã
  có sẵn, và không cần thêm unit test mới.
- `.venv/bin/python -m compileall -q apps/ce_workflow_agent` và toàn bộ suite `unittest` phải vẫn
  pass (chỉ là lưới an toàn cú pháp/import — không test được logic này).
- Cần verify thủ công cho mỗi 5 module theo đúng quy ước sẵn có của repo: chạy thật ít nhất 1
  regression case mỗi feature, xác nhận (a) nhánh thử nhanh (đã login sẵn) tới đúng feature qua
  chuỗi click mới, và (b) nếu/khi session SSO đang hết hạn lúc chạy, nhánh retry cũng chạy xong
  đúng (phần này chính là gap đã ghi nhận trên — cố gắng làm nhưng không chặn việc merge).
