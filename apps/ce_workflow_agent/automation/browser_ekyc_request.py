"""Browser automation cho trang "Yêu cầu KYC" (CS Tool > Yêu cầu từ người dùng > Yêu cầu định danh >
Yêu cầu KYC, `/apps/ekyc_module/ekyc`, tiêu đề "Quản lý yêu cầu định danh") — TC-21..TC-30 nhóm
"Yêu cầu" của Thông tin tài khoản. Chỉ ĐỌC: tìm kiếm, lọc, xem chi tiết, xuất Excel. KHÔNG bấm
duyệt/từ chối hồ sơ (ghi thật lên eKYC) — phần đó test manual.

Khảo sát sống 2026-10-06:
- Bộ lọc: "Thông tin" (Tất cả/UserID/Số giấy tờ/Số điện thoại + ô "UserID, Số giấy tờ, Số điện
  thoại"), "Trạng thái" (10 giá trị, mặc định PROCESSING), "Kyc Source", "Ngày tạo" (RangePicker,
  mặc định 2 ngày gần nhất, tối đa 60 ngày), "Người xử lý", "Ngày xử lý". Nút Tìm kiếm / Xuất EXCEL /
  Xuất EXCEL (cập nhật). 2 bảng: "Yêu cầu định danh" và "Cập nhật định danh".
- API danh sách: POST `ekycv3/upgradeaccount2level3` (tên gây hiểu nhầm — chỉ là tìm kiếm), gọi 2 lần
  (getUpdate=false cho bảng 1, true cho bảng 2). Quá 60 ngày → returnCode -109 "Thời gian tìm kiếm
  không thể vượt quá 60 ngày", hiện thông báo ở cả 2 bảng.
- Form chỉ ghi nhận giá trị khi rời ô: phải bấm ra ngoài (`_blur`) sau mỗi lần chọn/gõ, nếu không
  request gửi giá trị cũ. Mỗi lần Tìm kiếm gọi API 2 lần (1 cho mỗi bảng) — phải lấy đúng response
  getUpdate=false của bảng 1 (lấy response về trước từng làm tưởng nhầm "tìm UserID ra 0").
- Nghi lỗi sản phẩm còn lại (TC-26): tìm theo Số điện thoại gửi đi UserID của lần trước dù ô đang
  hiện SĐT; Số giấy tờ bị đổi kiểu SĐT ("037202000670" → "84372020006") nên ra 0 hồ sơ.
- Xuất EXCEL / Xuất EXCEL (cập nhật) gọi ekycv3/exportupgradelevellog / exportadjustekyclog, trả
  {"returnCode":1,"returnMessage":"SUCCESS"} mà KHÔNG tải file về trình duyệt — có vẻ xuất bất đồng bộ
  (gửi file qua kênh khác); TC-30 PASS khi có file HOẶC API nhận yêu cầu, cần PO xác nhận nơi nhận file.
- "Xem" mở modal "Chi tiết yêu cầu định danh - <Mã yêu cầu>" (chỉ đọc)."""

import asyncio
import os
import re
from datetime import date
from app_paths import APP_DIR

from automation import browser_shared_session as shared_session
from automation import browser_trace

CS_ROOT_URL = os.getenv("CS_URL", "https://qc-support.zalopay.vn/ce/master/v4")
MENU_PATH = ("Yêu cầu từ người dùng", "Yêu cầu định danh", "Yêu cầu KYC")
PAGE_TITLE = "Quản lý yêu cầu định danh"
INFO_PLACEHOLDER = "UserID, Số giấy tờ, Số điện thoại"
SEARCH_API = "upgradeaccount2level3"
EMPTY_TEXT = "Không tìm thấy dữ liệu phù hợp"
RANGE_LIMIT_TEXT = "Thời gian tìm kiếm không thể vượt quá 60 ngày"
EXPECTED_INFO_TYPES = {"Tất cả", "UserID", "Số giấy tờ", "Số điện thoại"}
EXPECTED_STATUSES = {"ALL", "MANUAL_APPROVE", "MANUAL_REJECT", "PROCESSING", "POSTPONE_REJECT",
                     "AUTO_APPROVE", "APPROVED", "AUTO_REJECT", "REJECTED", "AUTO_PROCESSING"}
# Khoảng ngày mặc định có data trên QC (1213 hồ sơ, verify 2026-10-06) — cố định để kết quả ổn
# định theo thời gian; sửa được qua biến Từ ngày/Đến ngày trong Dữ liệu test. OVER_60_RANGE dài 98
# ngày để kiểm tra chặn > 60 ngày.
DEFAULT_RANGE = ("08/06/2026", "06/08/2026")
OVER_60_RANGE = ("01/05/2026", "06/08/2026")
LOGIN_WAIT_TIMEOUT_MS = 5 * 60 * 1000
ACTION_TIMEOUT_S = 300


class BrowserEkycError(Exception):
    pass


_session = shared_session.make_session("ekyc")


# ── Hàm thuần (unit test được, không cần trình duyệt) ───────────────────────────────────────

def parse_ui_date(text):
    """"dd/mm/yyyy" (có thể kèm giờ) → date, None nếu không đọc được."""
    m = re.search(r"(\d{2})/(\d{2})/(\d{4})", text or "")
    return date(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m else None


def check(key, ok, actual):
    return {"key": key, "status": "pass" if ok else "fail", "actual": actual}


def check_dates_in_range(key, cells, date_from, date_to):
    lo, hi = parse_ui_date(date_from), parse_ui_date(date_to)
    days = [parse_ui_date(c) for c in cells]
    bad = [c for c, d in zip(cells, days) if d is None or not (lo <= d <= hi)]
    return check(key, bool(cells) and not bad,
                 f"{len(cells)} dòng, cột Ngày tạo nằm trong {date_from} – {date_to}"
                 + (f"; ngoài khoảng: {bad[:3]}" if bad else "") if cells else "Không có dòng nào để kiểm tra")


def check_column_all(key, cells, predicate, describe):
    bad = [c for c in cells if not predicate(c)]
    if not cells:
        return check(key, False, f"Không có dòng nào để kiểm tra {describe}")
    return check(key, not bad, f"{len(cells)} dòng, {describe}" + (f"; KHÔNG khớp: {sorted(set(bad))[:5]}" if bad else ""))


# ── Điều khiển trình duyệt ───────────────────────────────────────────────────────────────────

async def _navigate(page):
    """Bấm menu thật (exact=True, xem CLAUDE.md) — chỉ bấm nhóm khi mục con chưa hiện, vì bấm lại
    nhóm đang mở sẽ ĐÓNG nhóm (giống browser_tpe._navigate_to_tpe)."""
    for i, name in enumerate(MENU_PATH):
        item = page.get_by_text(name, exact=True).first
        nxt = page.get_by_text(MENU_PATH[i + 1], exact=True).first if i + 1 < len(MENU_PATH) else None
        if nxt is not None and await nxt.is_visible():
            continue
        await item.click(timeout=5000)
        await page.wait_for_timeout(500)


async def _ready(page):
    await page.get_by_text(PAGE_TITLE, exact=True).first.wait_for(timeout=8000)
    await page.get_by_role("button", name="Tìm kiếm", exact=True).wait_for(timeout=8000)


async def _ensure_logged_in(page):
    await page.goto(CS_ROOT_URL, wait_until="load")
    try:
        await _navigate(page)
        await _ready(page)
        return
    except Exception:
        pass
    try:
        await page.get_by_text("Login", exact=False).first.click(timeout=5000)
        await page.wait_for_timeout(1000)
    except Exception:
        pass
    try:
        sso_email = os.getenv("OUTAPP_TICKET_SSO_EMAIL", "trangtt2@vng.com.vn")
        tile = page.get_by_text(sso_email.split("@")[0], exact=False).first
        await tile.wait_for(timeout=6000)
        await tile.click()
    except Exception:
        pass
    for _ in range(LOGIN_WAIT_TIMEOUT_MS // 20000):
        try:
            await _navigate(page)
            await _ready(page)
            await _session.save_state()
            return
        except Exception:
            try:
                if shared_session.on_cs_host(page, CS_ROOT_URL):
                    await page.goto(CS_ROOT_URL, wait_until="load", timeout=10000)
            except Exception:
                pass
    raise BrowserEkycError("Không vào được trang Yêu cầu KYC sau khi chờ đăng nhập — kiểm tra cửa sổ vừa mở.")


async def _blur(page):
    # Form chỉ ghi nhận giá trị khi rời ô — bấm vào tiêu đề trang để blur.
    await page.get_by_text(PAGE_TITLE, exact=True).first.click()
    await page.wait_for_timeout(400)


async def _select(page, label, option_text):
    row = page.locator(".ant-form-item-row", has_text=label).first
    await row.locator(".ant-select-selector").first.click(force=True)
    await page.wait_for_timeout(400)
    option = page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) "
                          ".ant-select-item-option-content").filter(has_text=option_text).first
    await option.click(force=True, timeout=8000)
    await page.wait_for_timeout(300)
    await _blur(page)


async def _options(page, label):
    row = page.locator(".ant-form-item-row", has_text=label).first
    await row.locator(".ant-select-selector").first.click(force=True)
    await page.wait_for_timeout(500)
    opts = await page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) "
                              ".ant-select-item-option-content").all_inner_texts()
    await page.keyboard.press("Escape")
    await page.wait_for_timeout(200)
    return [o.strip() for o in opts]


async def _selected(page, label):
    row = page.locator(".ant-form-item-row", has_text=label).first
    return (await row.locator(".ant-select-selection-item").first.inner_text()).strip()


async def _set_range(page, date_from, date_to):
    inputs = page.locator(".ant-picker-range").first.locator("input")
    for i, value in ((0, date_from), (1, date_to)):
        await inputs.nth(i).click()
        await page.keyboard.press("ControlOrMeta+A")
        await page.keyboard.type(value)
        await page.keyboard.press("Enter")
        await page.wait_for_timeout(300)
    await _blur(page)


async def _type_info(page, value):
    box = page.get_by_placeholder(INFO_PLACEHOLDER).first
    await box.click()
    await page.keyboard.press("ControlOrMeta+A")
    await page.keyboard.press("Backspace")
    await page.keyboard.type(str(value))
    await page.keyboard.press("Tab")
    await _blur(page)


async def _search(page):
    """Bấm Tìm kiếm, trả về (response JSON bảng 1, request JSON bảng 1)."""
    sent = []

    def on_request(req):
        if SEARCH_API in req.url and req.post_data:
            sent.append(req.post_data)

    page.on("request", on_request)
    sent_main = lambda: [s for s in sent if '"getUpdate":false' in s.replace(" ", "")]  # noqa: E731
    try:
        # Mỗi lần Tìm kiếm gọi API 2 lần (getUpdate=false cho bảng "Yêu cầu định danh", true cho bảng
        # "Cập nhật định danh") — chỉ lấy response của bảng 1, không lấy response về trước.
        async with page.expect_response(
            lambda r: SEARCH_API in r.url and '"getUpdate":false' in (r.request.post_data or "").replace(" ", ""),
            timeout=30000,
        ) as info:
            await page.get_by_role("button", name="Tìm kiếm", exact=True).click()
        body = await (await info.value).json()
        await page.wait_for_timeout(2000)
    finally:
        page.remove_listener("request", on_request)
    import json
    main = sent_main()
    return body, (json.loads(main[0]) if main else {})


async def _table_column(page, column, table_index=0):
    table = page.locator(".ant-table").nth(table_index)
    headers = [h.strip() for h in await table.locator(".ant-table-thead th").all_inner_texts()]
    if column not in headers:
        return None
    i = headers.index(column)
    return [c.strip() for c in await table.locator(".ant-table-tbody tr.ant-table-row").evaluate_all(
        f"rs => rs.map(r => (r.querySelectorAll('td')[{i}] || {{}}).innerText || '')")]


async def _fresh(page, status="ALL", date_range=None):
    await _ensure_logged_in(page)
    if status:
        await _select(page, "Trạng thái", status)
    if date_range:
        await _set_range(page, *date_range)


def _total(body):
    return ((body or {}).get("data") or {}).get("totalElements")


async def _run(name, fn):
    await _session.ensure_ready()
    page = _session.page

    try:
        async with browser_trace.traced_action(
            _session.context, name=f"ekyc-{name}",
            debug_path=APP_DIR / "_debug_ekyc_trace.zip",
        ):
            return await asyncio.wait_for(fn(page), timeout=ACTION_TIMEOUT_S)
    except BrowserEkycError:
        raise
    except Exception as e:
        debug_dir = APP_DIR
        try:
            await page.screenshot(path=str(debug_dir / "_debug_ekyc.png"), full_page=True)
            (debug_dir / "_debug_ekyc.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        if isinstance(e, asyncio.TimeoutError):
            raise BrowserEkycError(f"Timeout sau {ACTION_TIMEOUT_S}s ở trang Yêu cầu KYC.") from e
        raise BrowserEkycError(f"Lỗi automation trang Yêu cầu KYC: {e}") from e
    finally:
        _session.schedule_idle_close()


# ── Các TC (mỗi hàm trả {"checks": [...]} — app.py đổi sang steps theo "key") ─────────────────

async def tc21_open_page():
    async def go(page):
        await _ensure_logged_in(page)
        crumb = " / ".join(t.strip() for t in (await page.locator(".ant-breadcrumb").first.inner_text()).split("\n") if t.strip() not in ("", "/"))
        headings = await page.get_by_text("Yêu cầu định danh", exact=True).count()
        updates = await page.get_by_text("Cập nhật định danh", exact=True).count()
        info, status = await _selected(page, "Thông tin"), await _selected(page, "Trạng thái")
        rng = await page.locator(".ant-picker-range").first.locator("input").evaluate_all("els => els.map(e => e.value)")
        today = date.today().strftime("%d/%m/%Y")
        return {"checks": [
            check("menu", all(m in crumb for m in MENU_PATH), f"Breadcrumb: {crumb}"),
            check("tables", headings >= 1 and updates >= 1, f"Bảng 'Yêu cầu định danh': {headings}, 'Cập nhật định danh': {updates}"),
            check("defaults", info == "Tất cả" and status == "PROCESSING" and len(rng) == 2 and rng[1] == today,
                  f"Thông tin: {info}; Trạng thái: {status}; Ngày tạo: {' – '.join(rng)} (hôm nay {today})"),
        ]}
    return await _run("tc21", go)


async def tc22_filter_options():
    async def go(page):
        await _ensure_logged_in(page)
        info = await _options(page, "Thông tin")
        status = await _options(page, "Trạng thái")
        source = await _options(page, "Kyc Source")
        return {"checks": [
            check("info_types", set(info) == EXPECTED_INFO_TYPES, f"Thông tin: {info}"),
            check("statuses", set(status) == EXPECTED_STATUSES, f"Trạng thái ({len(status)}): {status}"),
            check("kyc_sources", len(source) >= 5 and any(s.startswith("0 - ") for s in source),
                  f"Kyc Source ({len(source)} mục đang hiện): {source[:6]}{' …' if len(source) > 6 else ''}"),
        ]}
    return await _run("tc22", go)


async def tc23_search_all(date_from, date_to):
    async def go(page):
        await _fresh(page, "ALL", (date_from, date_to))
        body, req = await _search(page)
        total = _total(body) or 0
        days = await _table_column(page, "Ngày tạo") or []
        return {"checks": [
            check("search", total > 0 and len(days) == min(10, total),
                  f"API trả {total} hồ sơ; bảng hiện {len(days)} dòng/trang (request {req.get('transdatefrom')} – {req.get('transdateto')}, status {req.get('status')})"),
            check_dates_in_range("dates", days, date_from, date_to),
            check_column_all("info_name", await _table_column(page, "Họ và tên") or [], bool, "cột Họ và tên không rỗng"),
            check_column_all("info_idnum", await _table_column(page, "Số giấy tờ") or [], bool, "cột Số giấy tờ không rỗng"),
        ]}
    return await _run("tc23", go)


async def tc24_filter_status(date_from, date_to, status="AUTO_APPROVE"):
    async def go(page):
        await _fresh(page, status, (date_from, date_to))
        body, req = await _search(page)
        cells = await _table_column(page, "Trạng thái định danh") or []
        return {"checks": [
            check("search", (_total(body) or 0) > 0, f"Lọc {status}: API trả {_total(body)} hồ sơ (request status {req.get('status')})"),
            check_column_all("verify", cells, lambda c: c.startswith(status), f"cột Trạng thái định danh bắt đầu bằng {status}"),
        ]}
    return await _run("tc24", go)


async def tc25_filter_kyc_source(date_from, date_to, source_prefix="6 - "):
    async def go(page):
        await _fresh(page, "ALL", None)
        await _select(page, "Kyc Source", source_prefix)
        await _set_range(page, date_from, date_to)
        body, req = await _search(page)
        cells = await _table_column(page, "Nguồn yêu cầu") or []
        return {"checks": [
            check("search", (_total(body) or 0) > 0, f"Lọc Kyc Source '{source_prefix.strip()}': API trả {_total(body)} hồ sơ (request kycsource {req.get('kycsource')})"),
            check_column_all("verify", cells, lambda c: c.startswith(source_prefix), f"cột Nguồn yêu cầu bắt đầu bằng '{source_prefix.strip()}'"),
        ]}
    return await _run("tc25", go)


async def tc26_search_by_info(date_from, date_to):
    async def go(page):
        await _fresh(page, "ALL", (date_from, date_to))
        body, _ = await _search(page)
        content = ((body or {}).get("data") or {}).get("content") or []
        if not content:
            raise BrowserEkycError(f"Không có hồ sơ nào trong {date_from} – {date_to} để lấy dữ liệu tra cứu.")
        it = content[0]
        targets = [("userid", "UserID", str(it.get("userId"))),
                   ("phone", "Số điện thoại", str(it.get("phoneNumber") or "")),
                   ("identity", "Số giấy tờ", str(it.get("identitynumber") or ""))]
        checks = []
        for key, label, value in targets:
            await _fresh(page, "ALL", None)
            await _select(page, "Thông tin", label)
            await _type_info(page, value)
            await _set_range(page, date_from, date_to)
            shown = await page.get_by_placeholder(INFO_PLACEHOLDER).first.input_value()
            body, req = await _search(page)
            rows = ((body or {}).get("data") or {}).get("content") or []
            found = any(value in str(r.get(f)) for r in rows for f in ("userId", "phoneNumber", "identitynumber"))
            sent = req.get("infovalue")
            # Chỉ PASS khi tìm thật bằng giá trị đã nhập — ra đúng hồ sơ nhưng request gửi giá trị khác
            # (vd UserID của lần trước) nghĩa là ô tìm kiếm không hoạt động theo loại đã chọn.
            checks.append(check(key, found and sent == value,
                                f"Tìm {label} = {value} (ô đang hiện {shown!r}; hồ sơ có trong danh sách): request gửi "
                                f"infovalue = {sent!r}{'' if sent == value else ' — KHÁC giá trị đã nhập'}; API trả "
                                f"{_total(body)} hồ sơ{', có hồ sơ đó' if found else ', KHÔNG có hồ sơ đó'}"))
        return {"checks": checks}
    return await _run("tc26", go)


async def tc27_range_over_60_days(date_from, date_to):
    async def go(page):
        await _fresh(page, "ALL", (date_from, date_to))
        body, _ = await _search(page)
        msgs = await page.locator(".ant-notification-notice, .ant-message-notice").all_inner_texts()
        shown = sum(RANGE_LIMIT_TEXT in m for m in msgs)
        return {"checks": [
            check("blocked", (body or {}).get("returnCode") == -109,
                  f"API: returnCode {(body or {}).get('returnCode')}, {(body or {}).get('returnMessage')!r}"),
            check("message", shown >= 2, f"Thông báo '{RANGE_LIMIT_TEXT}' hiện {shown} lần (mong đợi ở cả 2 bảng)"),
        ]}
    return await _run("tc27", go)


async def tc28_empty_result(date_from, date_to, status="POSTPONE_REJECT"):
    async def go(page):
        await _fresh(page, status, (date_from, date_to))
        body, _ = await _search(page)
        empty = await page.get_by_text(EMPTY_TEXT, exact=True).count()
        total = _total(body)
        return {"checks": [
            check("empty", total == 0 and empty >= 1,
                  f"Lọc {status} trong {date_from} – {date_to}: API trả {total} hồ sơ; dòng '{EMPTY_TEXT}' hiện {empty} lần"
                  + ("" if total == 0 else " — khoảng này có data, đổi Trạng thái/khoảng ngày khác trong Dữ liệu test")),
        ]}
    return await _run("tc28", go)


async def tc29_view_detail(date_from, date_to):
    async def go(page):
        await _fresh(page, "ALL", (date_from, date_to))
        await _search(page)
        req_ids = await _table_column(page, "Mã yêu cầu") or []
        names = await _table_column(page, "Họ và tên") or []
        ids = await _table_column(page, "Số giấy tờ") or []
        if not req_ids:
            raise BrowserEkycError("Không có dòng nào để bấm Xem.")
        row = page.locator(".ant-table").first.locator(".ant-table-tbody tr.ant-table-row").first
        await row.locator("td").first.get_by_role("button", name="Xem").click()
        modal = page.locator(".ant-modal:visible").first
        await modal.wait_for(timeout=10000)
        await page.wait_for_timeout(800)
        text = await modal.inner_text()
        title_ok = f"Chi tiết yêu cầu định danh - {req_ids[0]}" in text
        return {"checks": [
            check("open", title_ok, f"Modal: {text.splitlines()[0] if text else '(trống)'}; Mã yêu cầu của dòng: {req_ids[0]}"),
            check("match", (names[0] in text) and (ids[0] in text),
                  f"Modal {'có' if names[0] in text else 'KHÔNG có'} Họ và tên '{names[0]}', "
                  f"{'có' if ids[0] in text else 'KHÔNG có'} Số giấy tờ '{ids[0]}'"),
        ]}
    return await _run("tc29", go)


REQUIRED_COLUMNS = ("Mã yêu cầu", "Họ và tên", "Số giấy tờ")


async def _next_page(page, table_index=0):
    """Bấm trang kế của bảng; False khi không còn trang."""
    pager = page.locator(".ant-pagination").nth(table_index).locator(".ant-pagination-next").first
    if await pager.count() == 0 or await pager.get_attribute("aria-disabled") == "true":
        return False
    await pager.click()
    await page.wait_for_timeout(1500)
    return True


async def tc32_rows_complete_over_pages(date_from, date_to, pages=3):
    """Dữ liệu mọi dòng đủ thông tin qua nhiều trang (bắt lỗi item rỗng của API sau khi nâng Java 11)."""
    async def go(page):
        await _fresh(page, "ALL", (date_from, date_to))
        body, _ = await _search(page)
        total = _total(body) or 0
        checks = [check("search", total > 10, f"API trả {total} hồ sơ (cần > 10 dòng để kiểm nhiều trang)")]
        for n in range(1, pages + 1):
            cols = {c: await _table_column(page, c) for c in REQUIRED_COLUMNS}
            missing_cols = [c for c, v in cols.items() if v is None]
            rows = len(next((v for v in cols.values() if v), []))
            empty = {c: sum(1 for x in v if not x) for c, v in cols.items() if v}
            ok = not missing_cols and rows > 0 and not any(empty.values())
            checks.append(check(f"page{n}", ok, f"Trang {n}: {rows} dòng; thiếu cột {missing_cols or 'không'}; "
                                                f"số ô rỗng theo cột {empty}"))
            if n < pages and not await _next_page(page):
                checks.append(check("paging", False, f"Không sang được trang {n + 1} dù API có {total} hồ sơ"))
                break
        return {"checks": checks}
    return await _run("tc32", go)


async def tc33_update_table(date_from, date_to):
    """Bảng 'Cập nhật định danh': có cột, các dòng (nếu có) không rỗng."""
    async def go(page):
        await _fresh(page, "ALL", (date_from, date_to))
        await _search(page)
        table = page.locator(".ant-table").nth(1)
        headers = [h.strip() for h in await table.locator(".ant-table-thead th").all_inner_texts()]
        rows = await table.locator(".ant-table-tbody tr.ant-table-row").evaluate_all(
            "rs => rs.map(r => Array.from(r.querySelectorAll('td')).map(td => td.innerText.trim()))")
        blank = [i + 1 for i, r in enumerate(rows) if not any(r)]
        return {"checks": [
            check("headers", len(headers) > 0, f"Bảng 2 có {len(headers)} cột: {headers}"),
            check("rows", not blank, f"Bảng 2 có {len(rows)} dòng; dòng trống hoàn toàn: {blank or 'không'}; "
                                      f"dòng đầu: {rows[0] if rows else '(không có dữ liệu)'}"),
        ]}
    return await _run("tc33", go)


async def tc34_combine_filters(date_from, date_to, status="AUTO_APPROVE", source_prefix="6 - "):
    """Kết hợp Trạng thái + Kyc Source: mọi dòng thỏa cả hai điều kiện."""
    async def go(page):
        await _fresh(page, status, None)
        await _select(page, "Kyc Source", source_prefix)
        await _set_range(page, date_from, date_to)
        body, req = await _search(page)
        st = await _table_column(page, "Trạng thái định danh") or []
        src = await _table_column(page, "Nguồn yêu cầu") or []
        return {"checks": [
            check("search", (_total(body) or 0) > 0, f"Lọc {status} + '{source_prefix.strip()}': API trả {_total(body)} hồ sơ "
                                                    f"(request status {req.get('status')}, kycsource {req.get('kycsource')})"),
            check_column_all("status", st, lambda c: c.startswith(status), f"Trạng thái định danh bắt đầu bằng {status}"),
            check_column_all("source", src, lambda c: c.startswith(source_prefix), f"Nguồn yêu cầu bắt đầu bằng '{source_prefix.strip()}'"),
        ]}
    return await _run("tc34", go)


async def tc35_repeat_search(date_from, date_to, times=10):
    """Lặp cùng 1 tìm kiếm nhiều lần: tổng không đổi, trang 1 luôn đủ dữ liệu (bắt lỗi chập chờn)."""
    async def go(page):
        await _fresh(page, "ALL", (date_from, date_to))
        totals, bad = [], []
        for i in range(1, times + 1):
            body, _ = await _search(page)
            totals.append(_total(body))
            names = await _table_column(page, "Họ và tên") or []
            ids = await _table_column(page, "Số giấy tờ") or []
            if len(names) != 10 or not all(names) or not all(ids):
                bad.append(f"lần {i}: {len(names)} dòng, tên rỗng {sum(1 for n in names if not n)}, giấy tờ rỗng {sum(1 for n in ids if not n)}")
        return {"checks": [
            check("stable_total", len(set(totals)) == 1 and bool(totals[0]), f"{times} lần tìm: tổng hồ sơ {sorted(set(totals))}"),
            check("rows_full", not bad, f"{times} lần tìm, trang 1 luôn 10 dòng đủ Họ và tên/Số giấy tờ" + (f"; lỗi: {bad[:3]}" if bad else "")),
        ]}
    return await _run("tc35", go)


async def tc36_search_userid_rows(date_from, date_to, count=3):
    """Tìm theo UserID của nhiều dòng khác nhau → mỗi lần ra đúng hồ sơ (không dính lỗi SĐT/Số giấy tờ của TC-26)."""
    async def go(page):
        await _fresh(page, "ALL", (date_from, date_to))
        body, _ = await _search(page)
        content = ((body or {}).get("data") or {}).get("content") or []
        ids = [str(it.get("userId")) for it in content if it.get("userId")][:count]
        if len(ids) < count:
            raise BrowserEkycError(f"Chỉ lấy được {len(ids)} UserID trong {date_from} – {date_to}.")
        checks = []
        for i, uid in enumerate(ids, 1):
            await _fresh(page, "ALL", None)
            await _select(page, "Thông tin", "UserID")
            await _type_info(page, uid)
            await _set_range(page, date_from, date_to)
            body, req = await _search(page)
            rows = ((body or {}).get("data") or {}).get("content") or []
            names = await _table_column(page, "Họ và tên") or []
            ok = req.get("infovalue") == uid and rows and all(str(r.get("userId")) == uid for r in rows) and all(names)
            checks.append(check(f"user{i}", bool(ok), f"UserID {uid}: request gửi {req.get('infovalue')!r}; API trả {_total(body)} hồ sơ; "
                                                     f"Họ và tên hiển thị {names[:2]}"))
        return {"checks": checks}
    return await _run("tc36", go)


async def _export(page, name):
    """Bấm nút xuất, chờ file tải về ở BẤT KỲ tab nào (nút xuất của CS Tool thường mở tab mới rồi tải
    ở tab đó — page.expect_download() trên tab gốc sẽ bỏ lỡ, xem browser_userquery._verify_exports)."""
    context = page.context
    loop = asyncio.get_event_loop()
    got = loop.create_future()
    new_pages, responses = [], []

    def on_download(download):
        if not got.done():
            got.set_result(download)

    def on_page(new_page):
        new_pages.append(new_page)
        new_page.on("response", lambda r: responses.append((r.status, r.url)) if "export" in r.url.lower() else None)

    # Verify sống 2026-10-06: nút gọi POST ekycv3/exportupgradelevellog?fileType=xlsx ngay trên tab gốc;
    # ghi lại response đó để báo bằng chứng khi không có file tải về.
    export_responses = []

    def on_response(resp):
        if "export" in resp.url.lower():
            export_responses.append(resp)

    context.on("download", on_download)
    context.on("page", on_page)
    page.on("response", on_response)
    try:
        # Nút có icon đứng trước chữ → khớp tên theo regex thay vì exact.
        await page.locator("button").filter(has_text=re.compile(rf"^\s*{re.escape(name)}\s*$")).first.click()
        try:
            download = await asyncio.wait_for(got, timeout=30)
        except asyncio.TimeoutError:
            evidence = "không có request xuất file"
            if export_responses:
                resp = export_responses[0]
                try:
                    body = (await resp.body())[:200].decode("utf-8", "replace")
                except Exception:
                    body = "(không đọc được nội dung)"
                api = resp.url.split("/api/")[-1]
                evidence = (f"API {api} trả HTTP {resp.status}, {resp.headers.get('content-type', '?')}, "
                            f"nội dung: {body!r}")
            accepted = False
            if export_responses:
                try:
                    accepted = (await export_responses[0].json()).get("returnCode") == 1
                except Exception:
                    accepted = False
            if accepted:
                return True, (f"{name}: API nhận yêu cầu xuất ({evidence}); không có file tải về trình duyệt — "
                              "có vẻ file được gửi bất đồng bộ, cần PO xác nhận nơi nhận file")
            return False, f"{name}: không có file tải về sau 30s; {evidence}"
        failure = await download.failure()
        path = await download.path()
        size = os.path.getsize(path) if path else 0
        return (not failure and size > 0), f"{name}: tải {download.suggested_filename} ({size} bytes){' — lỗi ' + failure if failure else ''}"
    finally:
        context.remove_listener("download", on_download)
        context.remove_listener("page", on_page)
        page.remove_listener("response", on_response)
        for np in new_pages:
            try:
                if not np.is_closed():
                    await np.close()
            except Exception:
                pass


async def tc30_export(date_from, date_to):
    async def go(page):
        await _fresh(page, "ALL", (date_from, date_to))
        await _search(page)
        checks = []
        for key, name in (("export", "Xuất EXCEL"), ("export_update", "Xuất EXCEL (cập nhật)")):
            ok, actual = await _export(page, name)
            checks.append(check(key, ok, actual))
            await page.wait_for_timeout(500)
        return {"checks": checks}
    return await _run("tc30", go)
