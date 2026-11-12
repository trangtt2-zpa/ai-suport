"""Browser automation cho regression test "Thông tin tài khoản" (User Query) — điều khiển 1
cửa sổ Chromium THẬT (headed) để tra cứu profile 1 user trên CS Tool. KHÁC 2 module trước
(Freeze Balance/Money Recovery): đây là hành động ĐỌC thuần (không tạo ticket, không side
effect thật nào trên hệ thống) nên rủi ro thấp hơn hẳn.

Dùng CHUNG 1 browser Chromium với các module khác qua browser_shared_session.py (tab riêng
tên "userquery") — không tự launch Chromium/context riêng nữa. Mọi hàm điều hướng vào 1 trang
đích (Thông tin tài khoản, danh sách Yêu cầu, Hậu kiểm KYC, Hậu kiểm Face Authen) đều bắt đầu từ
`goto(CS_ROOT_URL)` rồi bấm qua menu sidebar thật giống 1 operator thật, thay vì `goto()` thẳng
deep-link — xem các hàm `_navigate_to_*()`. Verify DOM thật 2026-07-31: sau khi hoàn tất SSO
login, trang có thể redirect về URL GỐC của CS Tool (`.../v4`) — hành vi này giờ được xử lý tự
nhiên bởi vòng lặp retry sẵn có (goto lại root rồi bấm menu lại), không còn là 1 nhánh `goto()`
lại URL đích riêng biệt nữa (xem từng `_ensure_logged_in*()`)."""

import asyncio
import os
import re
from pathlib import Path

from playwright.async_api import TimeoutError as PlaywrightTimeoutError

import browser_shared_session as shared_session
import browser_trace

CS_ROOT_URL = os.getenv("CS_URL", "https://qc-support.zalopay.vn/ce/master/v4")
USER_QUERY_CS_URL = CS_ROOT_URL.rstrip("/") + "/apps/ce_user_information"
LOGIN_WAIT_TIMEOUT_MS = 5 * 60 * 1000
SEARCH_TIMEOUT_S = 360  # xem lý do ở browser_freeze.py (cửa sổ mất focus có thể treo)

# "Loại thông tin" — verify thật 2026-07-31, dropdown có đúng 5 option: Số điện thoại,
# ZALOPAY_ID, ZALO_ID, Số giấy tờ, Số điện thoại Zalo. Khác Freeze Balance/Money Recovery, 5
# option này text RÕ NGHĨA và phân biệt được nên chọn theo TEXT thay vì index.
DEFAULT_INFO_TYPE = os.getenv("USER_QUERY_TEST_INFO_TYPE", "ZALOPAY_ID")


class BrowserUserQueryError(Exception):
    pass


_session = shared_session.make_session("userquery")


async def _navigate_to_user_query(page):
    """Click qua menu thật từ trang gốc CS Tool tới Thông tin tài khoản — giống cách 1 operator
    thật vào tay, thay vì goto() thẳng deep-link. Verify sống 2026-08-22: "Phong toả & Thu hồi"
    là 1 group mà text chứa cả substring "Thu hồi" của item con ở feature khác (xem
    browser_recovery.py._navigate_to_money_recovery() cho ví dụ THẬT gặp bug này) — LUÔN dùng
    exact=True, non-exact match có thể trúng nhầm header group (đóng lại group thay vì mở đúng
    item). Kiểm tra leaf đã hiển thị sẵn trước khi bấm group header — group có thể đã mở sẵn từ 1
    lần gọi trước trong cùng tab/session (vd retry loop gọi lại hàm này), bấm lại group header
    lúc đó sẽ ĐÓNG group thay vì mở (không idempotent), khiến click leaf kế tiếp thất bại."""
    leaf = page.get_by_text("Thông tin", exact=True).first
    if not await leaf.is_visible():
        await page.get_by_text("TÀI KHOẢN", exact=True).first.click(timeout=5000)
        await page.wait_for_timeout(500)
    await leaf.click(timeout=5000)


async def _ensure_logged_in(page):
    """Điều hướng tới trang Thông tin tài khoản qua menu thật (xem _navigate_to_user_query());
    nếu session hết hạn thì lái qua Login + account picker. QUAN TRỌNG (verify thật 2026-07-31):
    sau khi login xong, trang có thể redirect về URL GỐC CS Tool (`.../v4`) — phải tự `goto()`
    lại trang gốc rồi click qua menu lần nữa, lặp lại tối đa 15 lần x 20s (~5 phút) để chờ user
    thao tác Face/PIN/security key xong.

    Fast path (thêm 2026-08-24, theo yêu cầu người vận hành): nếu `page.url` đã đúng
    USER_QUERY_CS_URL rồi (VD action ngay trước đó cũng ở màn này, như chạy liên tiếp nhiều TC
    tra cứu TC-01..06/TC-07..10/TC-20), bỏ qua HẲN goto(root) + click menu — return luôn, để hàm
    gọi (search_profile()/create_account_request()/...) tự làm tiếp phần thao tác riêng của nó
    (đổi filter, điền giá trị, bấm Tìm kiếm) ngay trên trang hiện tại, không phải tải lại từ đầu.
    So khớp `page.url` (không phải 1 DOM marker như `[id="type"]`) vì marker đó lại trùng id với
    field "Yêu cầu" ở trang danh sách Yêu cầu — dùng URL SPA thật (verify thật đã đổi đúng URL
    sau mỗi lần click menu, xem docs/superpowers/specs/2026-08-22-menu-navigation-design.md) mới
    phân biệt được chắc chắn 2 trang, tránh false-positive "tưởng đã ở đúng trang" trong khi thật
    ra đang ở trang khác có cùng id."""
    if page.url.startswith(USER_QUERY_CS_URL):
        return
    await page.goto(CS_ROOT_URL, wait_until="load")
    try:
        await _navigate_to_user_query(page)
        await page.locator('[id="type"]').wait_for(timeout=4000)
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
        account_tile = page.get_by_text(sso_email.split("@")[0], exact=False).first
        await account_tile.wait_for(timeout=6000)
        await account_tile.click()
    except Exception:
        pass

    deadline_polls = LOGIN_WAIT_TIMEOUT_MS // 20000
    for _ in range(deadline_polls):
        try:
            await _navigate_to_user_query(page)
            await page.locator('[id="type"]').wait_for(timeout=20000)
            await _session.save_state()
            return
        except Exception:
            try:
                if shared_session.on_cs_host(page, CS_ROOT_URL):
                    await page.goto(CS_ROOT_URL, wait_until="load", timeout=10000)
            except Exception:
                pass

    raise BrowserUserQueryError(
        "Không thấy màn hình Thông tin tài khoản sau khi chờ đăng nhập — kiểm tra lại thao tác "
        "đăng nhập trong cửa sổ vừa mở."
    )


async def _dismiss_stray_modal(page):
    """`_session.page` dùng chung giữa nhiều lần gọi (search_profile/create_account_request) —
    nếu lần gọi trước lỡ để modal xác nhận của create_account_request() mở (nút "OK", xem
    docstring hàm đó), MỌI action ở lần gọi sau đều bị che, gây "đứng yên" giả — dọn trước khi
    bắt đầu mỗi lần, không lỗi nếu không có modal nào đang mở."""
    try:
        ok_button = page.locator(".ant-modal:visible").get_by_role("button", name="OK", exact=True)
        if await ok_button.count() and await ok_button.first.is_visible():
            await ok_button.first.click()
            await page.wait_for_timeout(300)
    except Exception:
        pass


async def _read_all_description_fields(page):
    """Đọc toàn bộ cặp label/value trong khối antd Descriptions ("Thông tin khách hàng") — dùng
    class `ant-descriptions-item-label`/`-content` chung của antd, không cần biết trước danh
    sách field cụ thể (tool có thể thêm/đổi field theo thời gian).

    QUAN TRỌNG (verify thật 2026-07-31, bug thật gặp): dòng "Tên" hiển thị KHÔNG có label kèm
    theo (chỉ có `.ant-descriptions-item-content`, không có `.ant-descriptions-item-label` cùng
    hàng) — nếu query 2 class riêng rồi zip() theo vị trí, thiếu 1 label sẽ làm lệch toàn bộ
    cặp label/value về sau (VD "UserID" bị khớp nhầm với giá trị của "Tên"). Phải đọc theo từng
    `.ant-descriptions-item-container` (label+value luôn cùng 1 container), bỏ qua container
    không có label thay vì zip 2 danh sách tách rời."""
    containers = page.locator(".ant-descriptions-item-container")
    count = await containers.count()
    fields = {}
    for i in range(count):
        container = containers.nth(i)
        label_el = container.locator(".ant-descriptions-item-label")
        if await label_el.count() == 0:
            continue
        label = (await label_el.inner_text()).strip()
        value = (await container.locator(".ant-descriptions-item-content").inner_text()).strip()
        fields[label] = value
    return fields


async def _read_table_row_fields(page, row):
    """Đọc 1 dòng bảng liệt kê kết quả (xem docstring `search_profile`) thành dict theo header
    text của bảng — không hard-code tên/thứ tự cột vì antd Table có thể đổi cột theo thời gian."""
    headers = page.locator(".ant-table-thead .ant-table-cell")
    header_count = await headers.count()
    header_texts = [(await headers.nth(i).inner_text()).strip() for i in range(header_count)]
    cells = row.locator(".ant-table-cell")
    cell_count = await cells.count()
    fields = {}
    for i in range(min(header_count, cell_count)):
        fields[header_texts[i]] = (await cells.nth(i).inner_text()).strip()
    return fields


async def _find_table_row_by_user_id(page, user_id):
    """Tìm dòng trong bảng liệt kê có cột UserID khớp đúng `user_id`. Trả về `None` nếu không
    có dòng nào khớp (KHÔNG raise — để caller tự quyết định đó là lỗi hay kết quả hợp lệ khi
    `expect_not_found=True`)."""
    headers = page.locator(".ant-table-thead .ant-table-cell")
    header_texts = [(await headers.nth(i).inner_text()).strip() for i in range(await headers.count())]
    try:
        userid_col = header_texts.index("UserID")
    except ValueError:
        userid_col = 1  # fallback quan sát thật 2026-07-31: cột UserID luôn đứng thứ 2 (sau ảnh)

    rows = page.locator(".ant-table-tbody tr.ant-table-row")
    for i in range(await rows.count()):
        row = rows.nth(i)
        cell_text = (await row.locator(".ant-table-cell").nth(userid_col).inner_text()).strip()
        if cell_text == str(user_id):
            return row
    return None


async def _verify_kyc_detail_modal(page, expected_user_id):
    """Field "KYC Level" trong card "Thông tin khách hàng" có kèm 1 tag "Chi tiết" (verify thật
    2026-08-11: `<span class="ant-tag">` nằm trong `.ant-descriptions-item-container` chứa text
    "KYC Level") — bấm vào mở 1 MODAL "Thông tin định danh" liệt kê bảng tiêu chí KYC0/KYC1/KYC
    Condition (số điện thoại, PIN, liên kết bank, định danh CCCD...) kèm ảnh preview + phân trang.

    Bỏ qua (không lỗi) nếu field "KYC Level" không có tag "Chi tiết" — user KYC level thấp/chưa
    định danh có thể không có link này. Đóng modal qua `.ant-modal-close` sau khi verify — verify
    thật: modal KHÔNG bị gỡ khỏi DOM khi đóng (chỉ ẩn qua CSS, giống pattern
    `.ant-select-dropdown-hidden` ở nơi khác trong CS Tool này), nên phải dùng locator `:visible`
    để kiểm tra trạng thái đóng, không phải đếm số lượng phần tử.

    Trả về `None` nếu không có tag "Chi tiết" để bấm, hoặc dict `{"opened", "closed", "detail"}`."""
    kyc_container = page.locator(".ant-descriptions-item-container", has_text="KYC Level")
    if await kyc_container.count() == 0:
        return None
    chi_tiet = kyc_container.locator("text=Chi tiết")
    if await chi_tiet.count() == 0:
        return None

    await chi_tiet.first.click(force=True)
    modal = page.locator(".ant-modal-content:visible")
    await modal.first.wait_for(state="visible", timeout=8000)
    detail_text = (await modal.first.inner_text())[:2000]
    error_markers = modal.locator(".ant-alert-error, .ant-result-error")
    if await error_markers.count() > 0:
        error_detail = (await error_markers.first.inner_text()).strip()
        raise BrowserUserQueryError(f"Modal 'Thông tin định danh' hiện alert lỗi: {error_detail}")
    if str(expected_user_id) not in detail_text:
        raise BrowserUserQueryError(
            f"Modal 'Thông tin định danh' không thấy UserId {expected_user_id!r} trong nội dung."
        )

    await page.locator(".ant-modal-close").first.click()
    await page.locator(".ant-modal-content:visible").first.wait_for(state="hidden", timeout=5000)
    return {"opened": True, "closed": True, "detail": detail_text}


async def _verify_expandable_sections(page):
    """Bên dưới card "Thông tin khách hàng" còn nhiều section dạng antd Collapse (Yêu cầu từ
    người dùng/Thông tin liên kết/Thông tin dịch vụ tài chính/Hạn mức giao dịch/Thông tin giao
    dịch tính phí tháng/Lịch sử tài khoản v2/Hoạt động/Promotion Abuse - Trạng thái Risk/Thông
    tin thẻ Tap2pay — verify thật 2026-08-11, 9 section trên account test). Mỗi section load dữ
    liệu riêng (bất đồng bộ) — verify thật gặp race thật: có lúc đọc trúng lúc bảng đang hiện
    "No data" thoáng qua TRƯỚC khi dữ liệu thật kịp render, KHÔNG phải section đó thật sự trống.
    Định vị mỗi header theo TEXT (không theo index) vì mở section này có thể làm lệch vị trí DOM
    của section khác. KHÔNG coi ".ant-empty"/"No data" là lỗi — đó là trạng thái hợp lệ (section
    thật sự không có dữ liệu, VD "Thông tin liên kết" khi user chưa liên kết ngân hàng nào).

    Trả về list `{"title", "ok", "detail"}` — `ok=False` chỉ khi: không mở được section, xuất
    hiện alert lỗi antd thật (`.ant-alert-error`/`.ant-result-error`), hoặc bản thân thao tác mở
    ném exception (timeout, element bị che...)."""
    sections = []
    headers = page.locator(".ant-collapse-header")
    titles = [(await headers.nth(i).inner_text()).strip() for i in range(await headers.count())]

    for title in titles:
        header = page.locator(".ant-collapse-header", has_text=title).first
        panel = header.locator("xpath=ancestor::div[contains(@class,'ant-collapse-item')][1]")
        try:
            class_attr = await panel.get_attribute("class") or ""
            if "ant-collapse-item-active" not in class_attr:
                await header.click()
            content = panel.locator(".ant-collapse-content").first
            await content.wait_for(state="visible", timeout=8000)
            # Chờ nội dung ổn định (không đổi giữa 2 lần đọc cách nhau 500ms) thay vì chờ cứng —
            # tránh đọc trúng placeholder "No data" thoáng qua trước khi API trả dữ liệu thật.
            previous = None
            for _ in range(8):
                current = await content.inner_text()
                if current == previous:
                    break
                previous = current
                await page.wait_for_timeout(500)
            error_markers = panel.locator(".ant-alert-error, .ant-result-error")
            if await error_markers.count() > 0:
                detail = (await error_markers.first.inner_text()).strip()
                sections.append({"title": title, "ok": False, "detail": f"Alert lỗi: {detail}"})
            else:
                sections.append({"title": title, "ok": True, "detail": None})
        except Exception as e:
            sections.append({"title": title, "ok": False, "detail": str(e)})
    return sections


async def search_profile(user_id, info_type=DEFAULT_INFO_TYPE, search_value=None,
                          expect_not_found=False):
    """Mở/điều khiển cửa sổ thật, tra cứu profile theo `info_type` (mặc định ZALOPAY_ID), trả
    về toàn bộ field hiển thị trong kết quả.

    `search_value` (mặc định = `user_id` nếu không truyền): giá trị THẬT sẽ điền vào ô tra cứu
    — tách riêng khỏi `user_id` để hỗ trợ tra cứu bằng field KHÁC UserID (VD "Số giấy tờ") mà
    vẫn verify đúng kết quả trả về là của `user_id` nào. `expect_not_found=True`: dùng cho case
    user không tồn tại — không coi "không thấy kết quả" là lỗi, mà là kết quả ĐÚNG cần verify
    (tool xử lý gracefully, không crash).

    QUAN TRỌNG (verify thật 2026-07-31): kết quả tra cứu có 2 DẠNG UI KHÁC NHAU tuỳ `info_type`
    — tra theo ZALOPAY_ID trả thẳng 1 card antd Descriptions ("Thông tin khách hàng", field id
    unique). Nhưng tra theo field khác (VD "Số giấy tờ") trả về 1 antd TABLE liệt kê MỌI user
    khớp field đó (cột Hình ảnh/UserID/Loại giấy tờ/Số điện thoại/Tên khách hàng/Trạng thái/KYC
    Level — UserID là link `<a target="_blank">` nhưng KHÔNG cần click qua tab mới, đọc thẳng
    text trong ô là đủ dữ liệu để verify). Code phải chờ và phân biệt cả 2 dạng (`_wait_for_...`
    dùng `Locator.or_()`) thay vì chỉ chờ card như trước — chờ cứng riêng card từng gây timeout
    thật khi tra theo "Số giấy tờ".

    Field id thật (dò DOM 2026-07-31): `type` (select, Loại thông tin), `infoValue` (text, ô
    nhập giá trị tra cứu). Verify khớp: sau khi search, field "UserID" trong kết quả (card HOẶC
    dòng bảng đã tìm đúng) phải khớp `user_id` — nếu không khớp/không thấy (và
    `expect_not_found=False`), coi là tra cứu thất bại (không đoán mù)."""
    await _session.ensure_ready()
    page = _session.page
    if search_value is None:
        search_value = user_id

    async def _do_search():
        await _ensure_logged_in(page)
        await _dismiss_stray_modal(page)

        await page.locator('[id="type"]').click(force=True)
        await page.wait_for_timeout(400)
        option = page.locator(
            ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content",
            has_text=info_type,
        ).first
        await option.wait_for(state="visible", timeout=10000)
        await option.click(force=True)
        await page.wait_for_timeout(200)

        await page.locator('[id="infoValue"]').fill(str(search_value))
        await page.get_by_role("button", name="Tìm kiếm", exact=True).click()

        card_marker = page.locator(".ant-descriptions-item-label", has_text="UserID")
        table_marker = page.locator(".ant-table-tbody tr.ant-table-row")
        either_marker = card_marker.or_(table_marker)

        try:
            await either_marker.first.wait_for(
                state="visible", timeout=8000 if expect_not_found else 15000
            )
        except Exception:
            if expect_not_found:
                await _session.save_state()
                return {"user_id": user_id, "info_type": info_type, "search_value": search_value, "found": False}
            raise

        if await table_marker.count() > 0:
            row = await _find_table_row_by_user_id(page, user_id)
            if row is None:
                if expect_not_found:
                    await _session.save_state()
                    return {"user_id": user_id, "info_type": info_type, "search_value": search_value, "found": False}
                raise BrowserUserQueryError(
                    f"Bảng kết quả tra cứu không có dòng nào khớp UserID {user_id!r}."
                )
            fields = await _read_table_row_fields(page, row)
        else:
            await page.wait_for_timeout(500)  # cho các field còn lại (balance, KYC...) render xong
            fields = await _read_all_description_fields(page)

        found_user_id = fields.get("UserID", "").strip()
        sections = None
        kyc_detail = None
        if not expect_not_found and found_user_id == str(user_id) and await table_marker.count() == 0:
            # Chỉ verify modal KYC + section Collapse ở dạng card (table liệt kê nhiều user
            # không có các phần này riêng theo từng user) — xem docstring các hàm tương ứng.
            kyc_detail = await _verify_kyc_detail_modal(page, user_id)
            sections = await _verify_expandable_sections(page)
            failed = [s for s in sections if not s["ok"]]
            if failed:
                raise BrowserUserQueryError(
                    "Section lỗi/crash khi mở: " + "; ".join(
                        f"{s['title']} ({s['detail']})" for s in failed
                    )
                )

        if expect_not_found:
            # Tìm thấy kết quả dù kỳ vọng không có — vẫn trả về thật (không đoán), để TC tự
            # đánh giá đây là fail hay 1 kết quả bất ngờ cần xem lại.
            await _session.save_state()
            return {"user_id": user_id, "info_type": info_type, "search_value": search_value,
                     "found": True, "fields": fields}

        if found_user_id != str(user_id):
            raise BrowserUserQueryError(
                f"Kết quả tra cứu không khớp UserID — kỳ vọng {user_id!r}, thấy {found_user_id!r} "
                f"(hoặc không tìm thấy user)."
            )

        await _session.save_state()
        return {"user_id": user_id, "info_type": info_type, "fields": fields, "sections": sections,
                 "kyc_detail": kyc_detail}

    try:
        async with browser_trace.traced_action(
            _session.context, name="userquery-search_profile",
            debug_path=Path(__file__).resolve().parent / "_debug_userquery_trace.zip",
        ):
            return await asyncio.wait_for(_do_search(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi tra cứu profile — cửa sổ Chromium có thể đang "
            "bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
    except BrowserUserQueryError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(f"Lỗi khi tra cứu profile qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()


async def view_tap2pay_card_history(user_id, info_type=DEFAULT_INFO_TYPE, search_value=None):
    """Mở/điều khiển cửa sổ thật, tra cứu profile theo `info_type` (mặc định ZALOPAY_ID), mở
    section "Thông tin thẻ Tap2pay", bấm vào giá trị cột "Card Reference ID" của dòng đầu tiên
    để mở modal "Lịch sử thẻ", bấm "Tìm kiếm" trong modal đó và xác nhận KHÔNG có lỗi hiện ra —
    verify thật 2026-08-23.

    QUAN TRỌNG (verify thật với OUTAPP_TICKET_TEST_USER_ID): dòng Tap2pay của account test này
    chưa gắn thẻ thật nên "Card Reference ID" hiển thị placeholder `"-"` — vẫn là 1 link
    (`<a class="ant-typography">`) bấm được và mở đúng modal, chỉ là modal không có lịch sử nào
    (bảng bên trong modal hiện `.ant-table-placeholder` với text "Không có dữ liệu" sau khi bấm
    "Tìm kiếm"). Đây là trạng thái HỢP LỆ cần verify, KHÔNG phải lỗi — chỉ raise nếu xuất hiện
    alert lỗi antd thật (`.ant-alert-error`/`.ant-result-error`/`.ant-notification-notice-error`).

    Modal có title dạng `"Lịch sử thẻ - Card_reference_id: <giá trị>"` và 1 nút "Tìm kiếm" riêng
    trong modal (phân biệt nút "Đặt lại" cùng khu vực bằng `exact=True`). Sau khi verify xong,
    đóng modal lại qua `.ant-modal-close` (cùng pattern đã dùng ở `_verify_kyc_detail_modal()`) —
    verify thật: modal KHÔNG bị gỡ khỏi DOM khi đóng (chỉ ẩn qua CSS), nên phải dùng locator
    `:visible` để xác nhận đã đóng thật, không phải đếm số lượng phần tử.

    Trả về `{"user_id", "modal_title", "empty_text", "row_count", "modal_closed"}`."""
    await _session.ensure_ready()
    page = _session.page
    if search_value is None:
        search_value = user_id

    async def _do_view():
        await _ensure_logged_in(page)
        await _dismiss_stray_modal(page)

        await page.locator('[id="type"]').click(force=True)
        await page.wait_for_timeout(400)
        option = page.locator(
            ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content",
            has_text=info_type,
        ).first
        await option.wait_for(state="visible", timeout=10000)
        await option.click(force=True)
        await page.wait_for_timeout(200)

        await page.locator('[id="infoValue"]').fill(str(search_value))
        await page.get_by_role("button", name="Tìm kiếm", exact=True).click()

        card_marker = page.locator(".ant-descriptions-item-label", has_text="UserID")
        await card_marker.first.wait_for(state="visible", timeout=15000)

        header = page.locator(".ant-collapse-header", has_text="Thông tin thẻ Tap2pay").first
        panel = header.locator("xpath=ancestor::div[contains(@class,'ant-collapse-item')][1]")
        class_attr = await panel.get_attribute("class") or ""
        if "ant-collapse-item-active" not in class_attr:
            await header.click()
        content = panel.locator(".ant-collapse-content").first
        await content.wait_for(state="visible", timeout=8000)

        row = panel.locator("tbody tr.ant-table-row").first
        await row.wait_for(state="visible", timeout=8000)
        cell_link = row.locator(".ant-table-cell").nth(1).locator("a")
        await cell_link.wait_for(state="visible", timeout=8000)
        await cell_link.click(force=True)

        modal = page.locator(".ant-modal-content:visible").first
        await modal.wait_for(state="visible", timeout=8000)
        modal_title = (await modal.locator(".ant-modal-title").inner_text()).strip()

        await modal.get_by_role("button", name="Tìm kiếm", exact=True).first.click(force=True)
        await page.wait_for_timeout(1500)

        # Notification toast antd render qua portal ở cuối <body>, KHÔNG nằm trong subtree của
        # modal — phải check ở page-level, riêng alert/result error thì nằm trong modal thật.
        error_markers = page.locator(".ant-notification-notice-error").or_(
            modal.locator(".ant-alert-error, .ant-result-error")
        )
        if await error_markers.count() > 0:
            detail = (await error_markers.first.inner_text()).strip()
            raise BrowserUserQueryError(f"Xem lịch sử thẻ Tap2pay báo lỗi: {detail}")

        empty_marker = modal.locator(".ant-empty, .ant-table-placeholder")
        empty_text = (
            (await empty_marker.first.inner_text()).strip() if await empty_marker.count() > 0 else None
        )
        row_count = await modal.locator(".ant-table-tbody tr.ant-table-row").count()

        await page.locator(".ant-modal-close").first.click()
        await page.locator(".ant-modal-content:visible").first.wait_for(state="hidden", timeout=5000)

        await _session.save_state()
        return {
            "user_id": user_id, "modal_title": modal_title, "empty_text": empty_text,
            "row_count": row_count, "modal_closed": True,
        }

    try:
        async with browser_trace.traced_action(
            _session.context, name="userquery-view_tap2pay_card_history",
            debug_path=Path(__file__).resolve().parent / "_debug_userquery_trace.zip",
        ):
            return await asyncio.wait_for(_do_view(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi xem lịch sử thẻ Tap2pay — cửa sổ Chromium có "
            "thể đang bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
    except BrowserUserQueryError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(f"Lỗi khi xem lịch sử thẻ Tap2pay qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()


# 1 trong 10 lý do cụ thể của dropdown "Chi tiết" (id thật `detailDesc`, CHỈ xuất hiện khi Yêu
# cầu = "Khóa tài khoản") — theo yêu cầu người vận hành, dùng đúng lý do "Khóa theo yêu cầu chủ
# ví Zalopay (Lí do khác gian lận)" cho hành động automation/test.
DEFAULT_LOCK_REASON = os.getenv(
    "USER_QUERY_TEST_LOCK_REASON", "Khóa theo yêu cầu chủ ví Zalopay (Lí do khác gian lận)"
)


async def create_account_request(user_id, request_type, description, reason=None,
                                  info_type=DEFAULT_INFO_TYPE):
    """Mở/điều khiển cửa sổ thật, tạo 1 "Yêu cầu" (Khóa tài khoản/Mở khóa tài khoản/Reset Mật
    khẩu thanh toán/Reset Profile Level/Reset KYC/Đóng tài khoản) từ trang Thông tin tài khoản.

    QUAN TRỌNG (dò DOM + 1 lần chạy thật 2026-08-11): sau khi tìm kiếm 1 user, nút "Tạo yêu cầu"
    (góc trên phải khối kết quả) điều hướng sang trang riêng
    `.../apps/ce_user_request2/create-request?zalopay_id=...`. Deep-link THẲNG vào URL này (bỏ
    qua bước tìm kiếm) KHÔNG dùng được — trang trắng, SPA cần state client-side từ bước tìm kiếm
    trước đó — nên LUÔN phải tìm kiếm rồi bấm nút, không tự `goto()` thẳng.

    Field id thật trên trang tạo yêu cầu (ĐÍNH CHÍNH 2026-08-11 — bản đầu ghi NGƯỢC 2 field dưới
    đây, gây treo thật ở lần chạy live đầu tiên, xem thêm ở `app.py`): `type` (select "Yêu cầu",
    6 option: Khóa tài khoản/Mở khóa tài khoản/Reset Mật khẩu thanh toán/Reset Profile
    Level/Reset KYC/Đóng tài khoản — mặc định hiển thị "Khóa tài khoản" nhưng KHÔNG được coi là
    đã chọn đúng, phải tự mở dropdown và chọn lại theo `request_type` mỗi lần). `desc` (nhãn hiển
    thị "Mô tả", LUÔN bắt buộc) là field ĐA HÌNH tuỳ `type` đang chọn: khi `type` = "Khóa tài
    khoản", `desc` là 1 antd SELECT 10 lý do khoá cụ thể (input thật bên trong `readonly`, PHẢI
    chọn qua click+dropdown như 1 select bình thường — gọi `.fill()` trên nó sẽ treo vì input
    không bao giờ "editable"); ở MỌI `type` khác (VD "Mở khóa tài khoản"), `desc` lại là 1
    `<textarea>` tự do, `.fill()` bình thường được. `detailDesc` (nhãn "Chi tiết") là 1
    `<textarea>` tự do KHÔNG bắt buộc, CHỈ tồn tại trong DOM khi `type` = "Khóa tài khoản", biến
    mất hoàn toàn khi chọn loại khác — dùng để ghi thêm mô tả automation, không phải nơi chọn lý
    do (khác hoàn toàn giả định sai ban đầu).

    Nút submit trên trang này cũng có TEXT TRÙNG "Tạo yêu cầu" với nút đã bấm để vào trang — không
    xung đột vì đó là 2 lần điều hướng khác nhau, `.first` trên DOM hiện tại (sau khi đã sang
    trang mới) luôn trúng đúng nút submit.

    Verify thật 2026-08-11 (ticket lúc 15:03, request "Khóa tài khoản" cho 250505000000976, lý do
    "Khóa theo yêu cầu chủ ví Zalopay (Lí do khác gian lận)"): submit thành công hiện NGAY 1 modal
    xác nhận ("Bạn đã khóa tài khoản ... thành công...") với đúng 1 nút "OK" — PHẢI bấm "OK" để
    đóng, nếu không modal che hết tương tác của MỌI lần gọi sau (kể cả `search_profile()`, dùng
    chung `_session.page`) — đây chính là nguyên nhân "đứng yên" gặp thật, không phải do
    `_ensure_logged_in`/mạng chậm. Request lên trạng thái "DONE" NGAY (không qua bước duyệt riêng
    ở tab "Yêu cầu") — xác nhận khoá/mở khoá có hiệu lực tức thời."""
    await _session.ensure_ready()
    page = _session.page

    async def _select_antd_option(field_id, option_text):
        await page.locator(f'[id="{field_id}"]').click(force=True)
        await page.wait_for_timeout(400)
        option = page.locator(
            ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content",
            has_text=option_text,
        ).first
        await option.wait_for(state="visible", timeout=10000)
        await option.click(force=True)
        await page.wait_for_timeout(200)

    async def _do_create():
        await _ensure_logged_in(page)
        await _dismiss_stray_modal(page)

        await _select_antd_option("type", info_type)
        await page.locator('[id="infoValue"]').fill(str(user_id))
        await page.get_by_role("button", name="Tìm kiếm", exact=True).click()

        card_marker = page.locator(".ant-descriptions-item-label", has_text="UserID")
        table_marker = page.locator(".ant-table-tbody tr.ant-table-row")
        await card_marker.or_(table_marker).first.wait_for(state="visible", timeout=15000)

        await page.get_by_text("Tạo yêu cầu", exact=True).first.click(force=True)
        await page.locator('[id="desc"]').wait_for(state="visible", timeout=10000)

        await _select_antd_option("type", request_type)

        if request_type == "Khóa tài khoản":
            if not reason:
                raise BrowserUserQueryError(
                    "Yêu cầu 'Khóa tài khoản' bắt buộc chọn 1 lý do cụ thể (tham số reason)."
                )
            await _select_antd_option("desc", reason)
            detail_field = page.locator('[id="detailDesc"]')
            if await detail_field.count() and await detail_field.first.is_visible():
                await detail_field.fill(description)
        else:
            await page.locator('[id="desc"]').fill(description)

        await page.get_by_text("Tạo yêu cầu", exact=True).first.click(force=True)
        await page.wait_for_timeout(1000)

        error_el = page.locator(".ant-form-item-explain-error").first
        if await error_el.count() and await error_el.is_visible():
            error_text = (await error_el.inner_text()).strip()
            raise BrowserUserQueryError(f"Tạo yêu cầu '{request_type}' bị chặn bởi validate: {error_text}")

        try:
            ok_button = page.get_by_role("button", name="OK", exact=True)
            await ok_button.wait_for(state="visible", timeout=8000)
            await ok_button.click()
        except Exception:
            pass  # không thấy modal xác nhận — có thể UI đổi hành vi, không chặn luồng vì lỗi thật đã bắt ở trên

        await _session.save_state()
        return {"user_id": user_id, "request_type": request_type, "description": description, "reason": reason}

    try:
        async with browser_trace.traced_action(
            _session.context, name="userquery-create_account_request",
            debug_path=Path(__file__).resolve().parent / "_debug_userquery_trace.zip",
        ):
            return await asyncio.wait_for(_do_create(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi tạo yêu cầu '{request_type}' — cửa sổ Chromium "
            "có thể đang bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
    except BrowserUserQueryError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(f"Lỗi khi tạo yêu cầu '{request_type}' qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()


async def set_fraud_status(user_id, mark_fraud, comment, info_type=DEFAULT_INFO_TYPE, search_value=None):
    """Mở/điều khiển cửa sổ thật, đánh dấu/bỏ đánh dấu "Nghi ngờ gian lận" cho 1 user qua modal
    "Ghi chú khách hàng" — verify thật 2026-08-11.

    QUAN TRỌNG: nút mở modal này KHÔNG nằm trong "Tạo yêu cầu" (6 loại yêu cầu khác) — đó là 1
    nút icon-only (`.ant-card-extra button`, không có text) ở góc phải HEADER của card "Thông
    tin khách hàng" (`.ant-card-head-wrapper` chứa cả title "Thông tin khách hàng" lẫn
    `.ant-card-extra`). API thật khi Lưu: `POST .../cstoolv2/api/user-account/fraud-user/
    add-warningcomment` (không tự gọi API này trực tiếp — vẫn đi qua UI thật để verify đúng
    hành vi thật, khớp cách các hàm khác trong file này hoạt động).

    Field id thật trong modal: `markFraudStatus` (checkbox "Nghi ngờ gian lận"), `comment`
    (textarea, bắt buộc). Nút submit text "Lưu". Modal KHÔNG tự đóng sau khi lưu — thay vào đó
    tự refresh bảng lịch sử "Thời gian/Người cập nhật/Nội dung" ngay bên dưới form, dòng MỚI
    NHẤT luôn ở TRÊN CÙNG — dùng chính dòng này để verify thay vì đoán network response.
    Checkbox sau khi lưu phản ánh đúng trạng thái THẬT vừa lưu (đã verify: mở lại modal ở lần
    gọi SAU vẫn thấy đúng trạng thái đã lưu lần trước, không phải reset về mặc định).

    QUAN TRỌNG (bug thật gặp 2026-08-12, đặc biệt ở nhánh UNCHECK/mark_fraud=False): checkbox có
    lúc re-render CHẬM HƠN bảng lịch sử sau khi lưu — history_row đã hiện đúng dòng mới nhưng
    checkbox vẫn còn hiện giá trị CŨ trong ~1-2s (payload/API thật đã đúng ngay lúc đó, chỉ là UI
    chưa kịp cập nhật). Đọc checkbox đúng 1 lần ngay sau khi lưu (như bản đầu viết hàm này) có
    lúc báo sai "không khớp" dù lưu thành công thật — phải POLL tới khi ổn định (tối đa 8s) thay
    vì đọc 1 lần."""
    await _session.ensure_ready()
    page = _session.page
    if search_value is None:
        search_value = user_id

    async def _do_set():
        await _ensure_logged_in(page)
        await _dismiss_stray_modal(page)

        await page.locator('[id="type"]').click(force=True)
        await page.wait_for_timeout(400)
        info_option = page.locator(
            ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content",
            has_text=info_type,
        ).first
        await info_option.wait_for(state="visible", timeout=10000)
        await info_option.click(force=True)
        await page.wait_for_timeout(200)

        await page.locator('[id="infoValue"]').fill(str(search_value))
        await page.get_by_role("button", name="Tìm kiếm", exact=True).click()

        card_marker = page.locator(".ant-descriptions-item-label", has_text="UserID")
        await card_marker.first.wait_for(state="visible", timeout=15000)

        heading = page.get_by_text("Thông tin khách hàng", exact=True).first
        note_button = heading.locator(
            "xpath=ancestor::div[contains(@class,'ant-card-head-wrapper')][1]"
            "//div[contains(@class,'ant-card-extra')]//button"
        )
        await note_button.first.click(force=True)

        checkbox = page.locator('[id="markFraudStatus"]')
        await checkbox.wait_for(state="visible", timeout=8000)
        await page.wait_for_timeout(300)  # để modal hết animation mở trước khi click checkbox

        # Verify thật 2026-08-12 — root cause thật của lỗi "Checkbox không khớp" (không phải lag
        # UI như tưởng nhầm lúc đầu): click(force=True) đôi khi KHÔNG toggle được checkbox trước
        # khi Lưu submit — bắt được payload thật lúc lỗi vẫn gửi `markFraudStatus` bằng giá trị
        # CŨ dù đã gọi click(). Phải verify + retry NGAY sau click, trước khi điền
        # comment/bấm Lưu, thay vì chỉ tin click() luôn thành công.
        if await checkbox.is_checked() != bool(mark_fraud):
            for _ in range(5):
                await checkbox.click(force=True)
                await page.wait_for_timeout(300)
                if await checkbox.is_checked() == bool(mark_fraud):
                    break
            else:
                raise BrowserUserQueryError(
                    f"Không thể tick/untick checkbox 'Nghi ngờ gian lận' về đúng trạng thái "
                    f"{bool(mark_fraud)} sau 5 lần thử — có thể checkbox bị che hoặc click "
                    "không tới đúng phần tử."
                )

        await page.locator('[id="comment"]').fill(comment)
        await page.get_by_role("button", name="Lưu", exact=True).click()
        await page.wait_for_timeout(1500)

        modal = page.locator(".ant-modal-content:visible")
        error_markers = modal.locator(".ant-alert-error, .ant-form-item-explain-error")
        if await error_markers.count() > 0:
            error_text = (await error_markers.first.inner_text()).strip()
            raise BrowserUserQueryError(f"Lưu ghi chú khách hàng thất bại: {error_text}")

        history_row = modal.locator("table tbody tr").first
        await history_row.wait_for(state="visible", timeout=8000)
        latest_entry = (await history_row.inner_text()).strip()
        if comment not in latest_entry:
            raise BrowserUserQueryError(
                f"Dòng lịch sử mới nhất không khớp nội dung đã lưu — kỳ vọng chứa {comment!r}, "
                f"thấy {latest_entry!r}."
            )

        # Verify thật 2026-08-12: checkbox đôi khi cập nhật CHẬM HƠN bảng lịch sử sau khi lưu
        # (race — history_row đã đúng dữ liệu mới nhưng checkbox có lúc vẫn còn hiện giá trị CŨ
        # trong ~1-2s), gây báo lỗi "không khớp" SAI dù lưu thành công thật (payload/API thật đã
        # đúng, chỉ là UI re-render chậm). Poll tới khi ổn định thay vì đọc đúng 1 lần.
        saved_checked = await checkbox.is_checked()
        elapsed_ms = 0
        while saved_checked != bool(mark_fraud) and elapsed_ms < 8000:
            await page.wait_for_timeout(500)
            elapsed_ms += 500
            saved_checked = await checkbox.is_checked()
        if saved_checked != bool(mark_fraud):
            raise BrowserUserQueryError(
                f"Checkbox 'Nghi ngờ gian lận' sau khi lưu không khớp — kỳ vọng "
                f"{bool(mark_fraud)}, thấy {saved_checked}."
            )

        await page.locator(".ant-modal-close").first.click()
        await page.locator(".ant-modal-content:visible").first.wait_for(state="hidden", timeout=5000)

        await _session.save_state()
        return {"user_id": user_id, "mark_fraud": bool(mark_fraud), "comment": comment,
                 "latest_entry": latest_entry}

    try:
        async with browser_trace.traced_action(
            _session.context, name="userquery-set_fraud_status",
            debug_path=Path(__file__).resolve().parent / "_debug_userquery_trace.zip",
        ):
            return await asyncio.wait_for(_do_set(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi đánh dấu/bỏ gian lận — cửa sổ Chromium có thể "
            "đang bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
    except BrowserUserQueryError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(f"Lỗi khi đánh dấu/bỏ gian lận qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()


async def toggle_mmf_lock(user_id, reason, info_type=DEFAULT_INFO_TYPE, search_value=None,
                           service_type="MMF"):
    """Mở/điều khiển cửa sổ thật, bấm nút Khóa/Mở khóa tài khoản dịch vụ tài chính (mặc định
    MMF) trong section Collapse "Thông tin dịch vụ tài chính" — verify thật 2026-08-11.

    QUAN TRỌNG: đây là lock KHÁC HẲN "Khóa/Mở khóa tài khoản" tổng ở TC-07 (đó khoá TOÀN BỘ
    account qua "Tạo yêu cầu"; đây chỉ khoá riêng 1 SẢN PHẨM tài chính cụ thể, VD MMF, qua nút
    "Thao tác" ở cột cuối bảng trong panel này — field "Trạng thái tài khoản" của MMF độc lập
    hoàn toàn với "Trạng thái" tổng account đã dùng ở TC-07/TC-01).

    HÀM TỰ ĐẢO CHIỀU: text nút thật là "Mở khóa tài khoản" khi đang LOCKED, đổi thành "Khóa tài
    khoản" khi đang ACTIVE — hàm luôn bấm ĐÚNG nút đang hiển thị (không giả định trạng thái ban
    đầu), nên gọi hàm này 2 LẦN LIÊN TIẾP luôn trả lại đúng trạng thái gốc bất kể bắt đầu từ
    LOCKED hay ACTIVE.

    Bấm nút mở modal xác nhận thật ("Mở khóa tài khoản MMF khách hàng ... không?" / "Khóa tài
    khoản MMF khách hàng ... không?") có field `id="reason"` (textarea, BẮT BUỘC) + nút xác nhận
    text "Mở khóa" hoặc "Khóa" (khác text nút mở modal ban đầu — đã verify khớp theo từng
    chiều). `service_type`: lọc đúng dòng theo cột "Loại dịch vụ" (mặc định "MMF") — panel có
    thể có nhiều dòng nếu user có nhiều sản phẩm tài chính khác nhau.

    Trả về `{"service_type", "status_before", "status_after", "action"}`."""
    await _session.ensure_ready()
    page = _session.page
    if search_value is None:
        search_value = user_id

    async def _do_toggle():
        await _ensure_logged_in(page)
        await _dismiss_stray_modal(page)

        await page.locator('[id="type"]').click(force=True)
        await page.wait_for_timeout(400)
        info_option = page.locator(
            ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content",
            has_text=info_type,
        ).first
        await info_option.wait_for(state="visible", timeout=10000)
        await info_option.click(force=True)
        await page.wait_for_timeout(200)

        await page.locator('[id="infoValue"]').fill(str(search_value))
        await page.get_by_role("button", name="Tìm kiếm", exact=True).click()

        card_marker = page.locator(".ant-descriptions-item-label", has_text="UserID")
        await card_marker.first.wait_for(state="visible", timeout=15000)

        header = page.locator(".ant-collapse-header", has_text="Thông tin dịch vụ tài chính").first
        panel = header.locator("xpath=ancestor::div[contains(@class,'ant-collapse-item')][1]")
        class_attr = await panel.get_attribute("class") or ""
        if "ant-collapse-item-active" not in class_attr:
            await header.click()
        content = panel.locator(".ant-collapse-content").first

        row = content.locator(".ant-table-tbody tr.ant-table-row", has_text=service_type).first
        # Bảng load bất đồng bộ (cùng race đã gặp ở _verify_expandable_sections) — chờ tới khi
        # đúng dòng service_type xuất hiện thật, không đọc ngay sau khi mở panel.
        await row.wait_for(state="visible", timeout=10000)

        cells = row.locator(".ant-table-cell")
        status_before = (await cells.nth(4).inner_text()).strip()
        action_button = row.locator("button")
        button_text = (await action_button.inner_text()).strip()

        await action_button.click(force=True)
        modal = page.locator(".ant-modal-content:visible")
        await modal.first.wait_for(state="visible", timeout=8000)
        await modal.first.locator('[id="reason"]').fill(reason)

        confirm_text = "Mở khóa" if "Mở khóa" in button_text else "Khóa"
        confirm_button = modal.first.get_by_role("button", name=confirm_text, exact=True)
        await confirm_button.click()
        # Verify thật 2026-08-23 (bug thật gặp, TC-09 fail): API updatelock + reload profile sau
        # khi bấm xác nhận có lúc mất ~3s — chờ CỨNG 1500ms không đủ, code đọc modal "vẫn còn mở"
        # rồi raise fail SAI dù action đã thành công thật ngay sau đó. Chờ modal tự đóng (tối đa
        # 8s) thay vì chờ cứng 1 khoảng thời gian đoán trước; timeout ở đây không lỗi ngay — rơi
        # xuống 2 check dưới (error_markers/modal vẫn mở) để tự quyết định fail thật hay không.
        try:
            await page.locator(".ant-modal-content:visible").wait_for(state="hidden", timeout=8000)
        except Exception:
            pass

        error_markers = page.locator(
            ".ant-modal-content:visible .ant-form-item-explain-error, .ant-message-error"
        )
        if await error_markers.count() > 0:
            error_text = (await error_markers.first.inner_text()).strip()
            raise BrowserUserQueryError(f"Khóa/mở khóa dịch vụ tài chính thất bại: {error_text}")
        if await page.locator(".ant-modal-content:visible").count() > 0:
            raise BrowserUserQueryError(
                "Modal xác nhận vẫn còn mở sau khi bấm nút xác nhận — có thể validate chặn hoặc "
                "action chưa hoàn tất."
            )

        row_after = content.locator(".ant-table-tbody tr.ant-table-row", has_text=service_type).first
        await row_after.wait_for(state="visible", timeout=8000)
        status_cell_after = row_after.locator(".ant-table-cell").nth(4)
        status_after = (await status_cell_after.inner_text()).strip()
        if status_after == status_before:
            raise BrowserUserQueryError(
                f"Trạng thái '{service_type}' không đổi sau khi bấm — vẫn là {status_before!r}."
            )

        # Thêm 2026-08-24 (theo yêu cầu người vận hành): cuộn để đúng Ô "Trạng thái tài khoản"
        # vừa đổi trong panel "Thông tin dịch vụ tài chính" nằm trong khung nhìn — verify thật:
        # panel này chỉ đứng thứ 3/9 section (có thể ngoài viewport theo chiều dọc tuỳ độ dài
        # trang) VÀ bảng bên trong có nhiều cột nên "Trạng thái tài khoản" (cột thứ 5) có thể bị
        # cuộn ra ngoài theo chiều ngang dù panel đã mở đúng trong DOM — cuộn thẳng vào ô này
        # (không phải cả `row_after`, vì row rộng hơn khung nhìn thật nên cuộn cả row chỉ đưa
        # được 1 đầu của row vào view, không chắc là đầu có cột trạng thái) để chắc chắn người
        # xem cửa sổ Chromium thấy ngay trạng thái vừa đổi. Gọi lại ở CẢ 2 lần gọi hàm này (đổi +
        # khôi phục) nên trạng thái CUỐI CÙNG hiển thị luôn là trạng thái thật sau khi TC-09 chạy
        # xong.
        await status_cell_after.scroll_into_view_if_needed()

        await _session.save_state()
        return {"service_type": service_type, "status_before": status_before,
                 "status_after": status_after, "action": button_text}

    try:
        async with browser_trace.traced_action(
            _session.context, name="userquery-toggle_mmf_lock",
            debug_path=Path(__file__).resolve().parent / "_debug_userquery_trace.zip",
        ):
            return await asyncio.wait_for(_do_toggle(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi khóa/mở khóa dịch vụ tài chính — cửa sổ "
            "Chromium có thể đang bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
    except BrowserUserQueryError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(f"Lỗi khi khóa/mở khóa dịch vụ tài chính qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()


async def open_device_activity_log(user_id, info_type=DEFAULT_INFO_TYPE, search_value=None):
    """Mở/điều khiển cửa sổ thật, bấm vào Device ID trong section Collapse "Hoạt động" — verify
    thật 2026-08-11: cột "Device ID" trong bảng của section này là link thật
    (`<a target="_blank" href="/apps/device_log/<deviceId>">`) mở TAB MỚI "Device activily log"
    (typo thật của chính CS Tool — không sửa lại đúng chính tả khi so khớp text) liệt kê bảng
    Action/User ID/Time cho TOÀN BỘ user từng dùng thiết bị đó (không chỉ user đang tra).

    Trả về `{"device_id", "url", "row_count", "rows"}` — raise nếu không thấy dòng nào trong tab
    mới khớp đúng `user_id` (verify thật: user đang tra CHẮC CHẮN có ít nhất 1 dòng Action trong
    log của chính thiết bị đang dùng)."""
    await _session.ensure_ready()
    page = _session.page
    if search_value is None:
        search_value = user_id

    async def _do_open():
        await _ensure_logged_in(page)
        await _dismiss_stray_modal(page)

        await page.locator('[id="type"]').click(force=True)
        await page.wait_for_timeout(400)
        info_option = page.locator(
            ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content",
            has_text=info_type,
        ).first
        await info_option.wait_for(state="visible", timeout=10000)
        await info_option.click(force=True)
        await page.wait_for_timeout(200)

        await page.locator('[id="infoValue"]').fill(str(search_value))
        await page.get_by_role("button", name="Tìm kiếm", exact=True).click()

        card_marker = page.locator(".ant-descriptions-item-label", has_text="UserID")
        await card_marker.first.wait_for(state="visible", timeout=15000)

        header = page.locator(".ant-collapse-header", has_text="Hoạt động").first
        panel = header.locator("xpath=ancestor::div[contains(@class,'ant-collapse-item')][1]")
        class_attr = await panel.get_attribute("class") or ""
        if "ant-collapse-item-active" not in class_attr:
            await header.click()
        content = panel.locator(".ant-collapse-content").first

        link = content.locator("a[href*='device_log']").first
        await link.wait_for(state="visible", timeout=10000)
        device_id = (await link.inner_text()).strip()

        async with page.context.expect_page() as new_page_info:
            await link.click()
        new_page = await new_page_info.value
        await new_page.wait_for_load_state("load", timeout=15000)

        rows = new_page.locator(".ant-table-tbody tr.ant-table-row")
        await rows.first.wait_for(state="visible", timeout=10000)
        count = await rows.count()
        results = []
        for i in range(count):
            cells = rows.nth(i).locator(".ant-table-cell")
            cell_count = await cells.count()
            texts = [(await cells.nth(j).inner_text()).strip() for j in range(cell_count)]
            results.append(texts)

        matched_row = next((texts for texts in results if str(user_id) in texts), None)
        tab_url = new_page.url
        await new_page.close()

        if matched_row is None:
            raise BrowserUserQueryError(
                f"Không thấy dòng nào trong Device activity log khớp UserID {user_id!r}."
            )

        await _session.save_state()
        return {
            "device_id": device_id, "url": tab_url, "row_count": count, "rows": results,
            "matched_row": matched_row,
        }

    try:
        async with browser_trace.traced_action(
            _session.context, name="userquery-open_device_activity_log",
            debug_path=Path(__file__).resolve().parent / "_debug_userquery_trace.zip",
        ):
            return await asyncio.wait_for(_do_open(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi mở Device activity log — cửa sổ Chromium có "
            "thể đang bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
    except BrowserUserQueryError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(f"Lỗi khi mở Device activity log qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()


USER_REQUEST_LIST_URL = CS_ROOT_URL.rstrip("/") + "/apps/ce_user_request2"

# File test cho 2 tính năng bulk (khóa/mở tài khoản hàng loạt, khóa/mở MMF hàng loạt) — người
# vận hành tự chuẩn bị sẵn 2 file này trong ~/Downloads, đổi qua biến env nếu cần dùng file khác.
BULK_ACCOUNT_TEST_FILE = os.getenv(
    "USER_QUERY_BULK_ACCOUNT_FILE",
    str(Path.home() / "Downloads" / "auto_request_lock_unlookZLP.xlsx"),
)
BULK_MMF_TEST_FILE = os.getenv(
    "USER_QUERY_BULK_MMF_FILE",
    str(Path.home() / "Downloads" / "autotest_create-bulk-toggle-accountMMF.xlsx"),
)


async def _navigate_to_request_list(page):
    """Click qua menu thật từ trang gốc CS Tool tới TÀI KHOẢN > Yêu cầu. Verify sống 2026-08-22.
    "Yêu cầu" cũng là substring của 1 mục sidebar top-level KHÁC không liên quan
    ("Yêu cầu từ người dùng") — LUÔN dùng exact=True, xem
    browser_recovery.py._navigate_to_money_recovery() cho ví dụ THẬT gặp bug loại này. Kiểm tra
    leaf đã hiển thị sẵn trước khi bấm group header — group có thể đã mở sẵn từ 1 lần gọi trước
    trong cùng tab/session, bấm lại lúc đó sẽ ĐÓNG group thay vì mở."""
    leaf = page.get_by_text("Yêu cầu", exact=True).first
    if not await leaf.is_visible():
        await page.get_by_text("TÀI KHOẢN", exact=True).first.click(timeout=5000)
        await page.wait_for_timeout(500)
    await leaf.click(timeout=5000)


async def _ensure_logged_in_request_list(page):
    """Giống _ensure_logged_in() nhưng cho trang danh sách Yêu cầu qua menu thật (xem
    _navigate_to_request_list()) — KHÁC trang tạo yêu cầu con `ce_user_request2/create-request`
    (trang đó deep-link thẳng không dùng được, xem create_account_request()).

    Fast path (thêm 2026-08-24): nếu `page.url` đã đúng USER_REQUEST_LIST_URL rồi, bỏ qua goto
    (root) + click menu — xem lý do/chi tiết ở docstring _ensure_logged_in().

    GAP ĐÃ BIẾT (2026-08-22): nhánh retry chưa verify sống được, xem
    browser_userquery.py._ensure_logged_in() cho chi tiết."""
    if page.url.startswith(USER_REQUEST_LIST_URL):
        return
    await page.goto(CS_ROOT_URL, wait_until="load")
    try:
        await _navigate_to_request_list(page)
        await page.locator('[id="type"]').wait_for(timeout=4000)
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
        account_tile = page.get_by_text(sso_email.split("@")[0], exact=False).first
        await account_tile.wait_for(timeout=6000)
        await account_tile.click()
    except Exception:
        pass

    deadline_polls = LOGIN_WAIT_TIMEOUT_MS // 20000
    for _ in range(deadline_polls):
        try:
            await _navigate_to_request_list(page)
            await page.locator('[id="type"]').wait_for(timeout=20000)
            await _session.save_state()
            return
        except Exception:
            try:
                if shared_session.on_cs_host(page, CS_ROOT_URL):
                    await page.goto(CS_ROOT_URL, wait_until="load", timeout=10000)
            except Exception:
                pass

    raise BrowserUserQueryError(
        "Không thấy màn hình danh sách Yêu cầu sau khi chờ đăng nhập — kiểm tra lại thao tác "
        "đăng nhập trong cửa sổ vừa mở."
    )


async def _verify_exports(page):
    """Bấm lần lượt "Xuất pdf"/"Xuất excel" ở trang danh sách Yêu cầu, verify mỗi lần xuất file
    THẬT SỰ thành công — verify thật 2026-08-11, phức tạp hơn nhiều so với 1 download bình
    thường:

    1. Bấm nút mở 1 TAB MỚI (`window.open()`) điều hướng thẳng tới URL API thật
       (`.../cstoolv2/api/request-management/user-request/export-file?...&typeExport=pdf|excel`)
       — không phải form submit trong cùng trang.
    2. "Xuất excel" trả file thật → Chromium coi là DOWNLOAD, tab mới tự đóng gần như ngay khi
       download bắt đầu (page.expect_download() SCOPE THEO PAGE gốc bị miss vì download gắn với
       TAB MỚI, không phải page ban đầu — phải lắng nghe qua context.on("download", ...) chứ
       không phải page.expect_download() để không bị lỡ do tab đóng quá nhanh).
    2b. "Xuất pdf" thì NGƯỢC LẠI: Chromium (chạy headed/headless=False như module này dùng) có
       PDF viewer plugin nội trí, RENDER PDF INLINE trong tab mới thay vì tải về — không có event
       "download" nào cả, phải verify qua chính network response của request export-file đó
       (status 200 + body non-empty) thay vì chờ download.
    3. Vì 2 loại export có 2 cơ chế THẬT KHÁC NHAU (pdf: response, excel: download) và không thể
       biết trước cái nào xảy ra chỉ từ tên nút, hàm này CHẠY ĐUA (asyncio.wait FIRST_COMPLETED)
       giữa 1 Future chờ context-level "download" và 1 Task chờ response khớp "export-file" trên
       chính tab mới — cái nào xảy ra trước thì dùng kết quả đó.
    4. 2 nút "Xuất pdf"/"Xuất excel" cũng gặp lỗi `get_by_role` giống nút "Tạo yêu cầu" ở
       create_account_request() (không tìm thấy dù có text hiển thị rõ) — phải dùng
       `get_by_text(..., exact=True).first.click(force=True)`.
    5. Cần `accept_downloads=True` lúc tạo browser context (xem `browser_shared_session.py`'s
       `_SharedBrowser._ensure_ready()` — module này không còn tự launch context riêng qua
       `_Session`, đã đổi sang dùng chung qua `shared_session.make_session("userquery")`) —
       thiếu cờ này nhánh "Xuất excel" (download thật) sẽ không bao giờ bắt được sự kiện.

    Trả về dict `{label: {"kind": "download"|"response", "size", ...}}` — raise nếu 1 trong 2
    export lỗi, rỗng, hoặc không thấy tín hiệu nào (cả download lẫn response) trong 15s."""
    context = page.context
    results = {}
    for label in ("Xuất pdf", "Xuất excel"):
        loop = asyncio.get_event_loop()
        download_future = loop.create_future()

        def _on_download(download, fut=download_future):
            if not fut.done():
                fut.set_result(download)

        context.on("download", _on_download)
        try:
            try:
                async with context.expect_page(timeout=15000) as new_page_info:
                    await page.get_by_text(label, exact=True).first.click(force=True)
                new_page = await new_page_info.value
            except Exception as e:
                raise BrowserUserQueryError(f"Bấm '{label}' không mở được tab xuất file: {e}")

            response_future = asyncio.ensure_future(
                new_page.wait_for_event(
                    "response", timeout=15000, predicate=lambda r: "export-file" in r.url
                )
            )
            done, pending = await asyncio.wait(
                [download_future, response_future], timeout=16,
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()

            entry = None
            if download_future in done and not download_future.cancelled():
                download = download_future.result()
                failure = await download.failure()
                if failure:
                    raise BrowserUserQueryError(f"Tải file '{label}' thất bại: {failure}")
                path = await download.path()
                size = path.stat().st_size if path else 0
                if not size:
                    raise BrowserUserQueryError(f"Tải file '{label}' trả về file rỗng (0 byte).")
                entry = {"kind": "download", "filename": download.suggested_filename, "size": size}
            elif (
                response_future in done and not response_future.cancelled()
                and response_future.exception() is None
            ):
                response = response_future.result()
                body = await response.body()
                if response.status != 200:
                    raise BrowserUserQueryError(
                        f"Xuất '{label}' trả về HTTP status {response.status}."
                    )
                if not body:
                    raise BrowserUserQueryError(f"Xuất '{label}' trả về nội dung rỗng.")
                entry = {"kind": "response", "status": response.status, "size": len(body)}
            else:
                raise BrowserUserQueryError(
                    f"Bấm '{label}' không thấy download lẫn response export-file nào trong 15s."
                )

            try:
                if not new_page.is_closed():
                    await new_page.close()
            except Exception:
                pass

            results[label] = entry
        finally:
            context.remove_listener("download", _on_download)
        await page.wait_for_timeout(500)
    return results


async def search_request_list(request_type="Tất cả", search_value="", status="ALL",
                               verify_export=False):
    """Mở/điều khiển cửa sổ thật, lọc danh sách "Yêu cầu" (TÀI KHOẢN > Yêu cầu) theo 3 field
    filter thật — verify thật 2026-08-11: `type` (select "Yêu cầu", 7 option: Tất cả + 6 loại
    yêu cầu như create_account_request()), `value` (input "Thông tin" — placeholder thật:
    "Id, UserId, Số điện thoại, tên tài khoản"), `status` (select "Trạng thái", 4 option:
    WAITING/DONE/CLOSED/ALL).

    Verify mọi dòng kết quả THẬT SỰ khớp cả 3 filter đã chọn (không chỉ tin server trả đúng) —
    cột 0=Trạng thái yêu cầu, 1=Yêu cầu, 2=Mã định danh của bảng kết quả. Raise nếu có dòng nào
    không khớp. `verify_export=True`: bấm thêm "Xuất pdf"/"Xuất excel" sau khi lọc, verify cả 2
    tải về thành công — xem `_verify_exports()`. Trả về `{"request_type", "search_value",
    "status", "count", "rows", "exports"}` (`exports=None` nếu `verify_export=False`)."""
    await _session.ensure_ready()
    page = _session.page

    async def _select(field_id, option_text):
        await page.locator(f'[id="{field_id}"]').click(force=True)
        await page.wait_for_timeout(400)
        opt = page.locator(
            ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content",
            has_text=option_text,
        ).first
        await opt.wait_for(state="visible", timeout=10000)
        await opt.click(force=True)
        await page.wait_for_timeout(200)

    async def _do_search():
        await _ensure_logged_in_request_list(page)
        await _dismiss_stray_modal(page)

        await _select("type", request_type)
        if search_value:
            await page.locator('[id="value"]').fill(str(search_value))
        await _select("status", status)
        await page.get_by_role("button", name="Tìm kiếm", exact=True).click()
        await page.wait_for_timeout(2000)

        rows = page.locator(".ant-table-tbody tr.ant-table-row")
        count = await rows.count()
        results = []
        for i in range(count):
            cells = rows.nth(i).locator(".ant-table-cell")
            cell_count = await cells.count()
            texts = [(await cells.nth(j).inner_text()).strip() for j in range(cell_count)]
            results.append(texts)

        mismatches = []
        for texts in results:
            if len(texts) < 3:
                continue
            row_status, row_type, row_id = texts[0], texts[1], texts[2]
            if status != "ALL" and row_status != status:
                mismatches.append(texts)
            elif request_type != "Tất cả" and row_type != request_type:
                mismatches.append(texts)
            elif search_value and str(search_value) not in row_id:
                mismatches.append(texts)
        if mismatches:
            raise BrowserUserQueryError(
                f"Kết quả lọc có dòng KHÔNG khớp filter đã chọn: {mismatches[:3]}"
            )

        exports = None
        if verify_export:
            exports = await _verify_exports(page)

        await _session.save_state()
        return {"request_type": request_type, "search_value": search_value, "status": status,
                 "count": count, "rows": results, "exports": exports}

    try:
        async with browser_trace.traced_action(
            _session.context, name="userquery-search_request_list",
            debug_path=Path(__file__).resolve().parent / "_debug_userquery_trace.zip",
        ):
            return await asyncio.wait_for(_do_search(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi lọc danh sách Yêu cầu — cửa sổ Chromium có thể "
            "đang bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
    except BrowserUserQueryError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(f"Lỗi khi lọc danh sách Yêu cầu qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()


# "Mô tả" của Reset KYC là 1 antd SELECT 2 lý do cụ thể (KHÁC Reset Mật khẩu thanh toán/Reset
# Profile Level, ở đó "Mô tả" là textarea tự do) — verify thật 2026-08-13. Mặc định "Người dùng
# yêu cầu" vì đây là lý do hợp lý nhất khi CS tự tạo yêu cầu thay khách hàng gọi vào.
RESET_KYC_REASONS = ["Hậu kiểm Auto Approval", "Người dùng yêu cầu"]
DEFAULT_RESET_KYC_REASON = os.getenv("USER_QUERY_TEST_RESET_KYC_REASON", "Người dùng yêu cầu")


async def create_and_process_user_request(user_id, request_type, description, process_description,
                                            kyc_reason=DEFAULT_RESET_KYC_REASON):
    """Mở/điều khiển cửa sổ thật, tạo 1 "Yêu cầu" (Reset Mật khẩu thanh toán/Reset Profile
    Level/Reset KYC) từ THẲNG trang TÀI KHOẢN > Yêu cầu (nút "+ Tạo yêu cầu mới"), verify lại
    ticket vừa tạo hiện đúng trong danh sách, rồi Xử lý ngay chính yêu cầu đó — verify thật
    2026-08-13.

    KHÁC create_account_request() (Khóa/Mở khóa tài khoản, đi qua tìm kiếm ở tab "Thông tin"
    trước): nút "+ Tạo yêu cầu mới" ở TAB "Yêu cầu" mở THẲNG cùng 1 trang
    `ce_user_request2/create-request` nhưng KHÔNG pre-fill gì từ 1 lần search trước đó — field
    `userid` (Mã định danh ZaloPay, validate "gồm 15 chữ số") phải tự điền tay. Field `type`/`desc`
    vẫn đa hình y hệt: `desc` là `<textarea>` tự do cho "Reset Mật khẩu thanh toán"/"Reset Profile
    Level", nhưng là 1 antd SELECT 2 option (`RESET_KYC_REASONS`) cho "Reset KYC" — định vị theo
    `desc.tagName` thay vì cứng theo request_type, phòng trường hợp UI đổi hành vi.

    Submit xong hiện modal "Tạo yêu cầu {id} thành công!" (id) — bấm "OK" đóng modal. Quay lại
    trang Yêu cầu, lọc theo `type` + `value` (userid), dòng đầu (mới nhất) LÀ ticket vừa tạo —
    verify UserID trong dòng đó khớp đúng trước khi đi tiếp (không tin mù server trả đúng).

    Cột đầu bảng danh sách hiện nút "Xử lý" (kèm "Huỷ", TRỪ Reset KYC — verify thật CHỈ có "Xử
    lý", không có "Huỷ") khi yêu cầu còn ở trạng thái CHỜ — bấm "Xử lý" điều hướng sang 1 trang
    chi tiết RIÊNG theo loại (`/reset-pin`, `/reset-profile-level`, `/reset-kyc`), có nút hành
    động cuối trang LUÔN trùng tên với `request_type` (vd nút "Reset KYC" cho yêu cầu Reset KYC).
    Bấm nút đó mở modal xác nhận "Xử lý yêu cầu {request_type}[ - {id}]" với `#description` (Mô
    tả xử lý) BẮT BUỘC — gọi thật `POST .../request-management/user-request/process-user-request`
    khi bấm "OK". `returncode != 1` CÓ THỂ là lỗi NGHIỆP VỤ THẬT (vd "Bạn cần cập nhật thông tin
    để sử dụng tính năng này" khi user thiếu số điện thoại hợp lệ — verify thật 2026-08-13) —
    hàm này KHÔNG raise cho case đó (giống approve_ticket() ở browser_outapp.py), chỉ raise cho
    lỗi automation thật. Query lại lần cuối để lấy SỰ THẬT: cột đầu đổi thành "DONE" (pass) hay
    vẫn "Xử lý" (fail nghiệp vụ) — `passed` phản ánh đúng kết quả này, không phải chỉ tin
    `returncode`.

    Trả về `{"user_id", "request_type", "created_ticket_id", "create_message", "query_row",
    "process_message", "detail_url", "final_status", "final_row", "passed"}` (`passed` =
    final_status == "DONE"; `detail_url` = trang danh sách "Yêu cầu" dùng làm evidence link, xem
    ghi chú tại chỗ gán)."""
    await _session.ensure_ready()
    page = _session.page

    async def _select_antd(field_id, option_text):
        await page.locator(f'[id="{field_id}"]').click(force=True)
        await page.wait_for_timeout(400)
        option = page.locator(
            ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content",
            has_text=option_text,
        ).first
        await option.wait_for(state="visible", timeout=10000)
        await option.click(force=True)
        await page.wait_for_timeout(200)

    async def _query_request_row():
        await page.goto(USER_REQUEST_LIST_URL, wait_until="load")
        await page.wait_for_timeout(1000)
        await page.locator('[id="value"]').fill(str(user_id))
        await _select_antd("type", request_type)
        await page.get_by_role("button", name="Tìm kiếm", exact=True).click()
        await page.wait_for_timeout(1500)
        row = page.locator(".ant-table-tbody tr.ant-table-row").first
        await row.wait_for(state="visible", timeout=10000)
        cells = row.locator(".ant-table-cell")
        cell_count = await cells.count()
        snapshot = [(await cells.nth(i).inner_text()).strip() for i in range(cell_count)]
        return row, cells, snapshot

    async def _do_create_and_process():
        await _ensure_logged_in_request_list(page)
        await _dismiss_stray_modal(page)

        await page.get_by_text("Tạo yêu cầu mới", exact=True).click()
        await page.locator('[id="userid"]').wait_for(state="visible", timeout=10000)

        await _select_antd("type", request_type)
        await page.locator('[id="userid"]').fill(str(user_id))

        desc_field = page.locator('[id="desc"]')
        desc_tag = await desc_field.evaluate("e => e.tagName")
        if desc_tag == "TEXTAREA":
            await desc_field.fill(description)
        else:
            await _select_antd("desc", kyc_reason)

        submit_btn = page.get_by_text("Tạo yêu cầu", exact=True).last
        await submit_btn.click(force=True)
        await page.wait_for_timeout(1000)

        error_el = page.locator(".ant-form-item-explain-error").first
        if await error_el.count() and await error_el.is_visible():
            error_text = (await error_el.inner_text()).strip()
            raise BrowserUserQueryError(
                f"Tạo yêu cầu '{request_type}' bị chặn bởi validate: {error_text}"
            )

        create_modal = page.locator(".ant-modal-content:visible").first
        await create_modal.wait_for(state="visible", timeout=10000)
        create_message = (await create_modal.inner_text()).strip()
        ticket_match = re.search(r"Tạo yêu cầu (\d+) thành công", create_message)
        created_ticket_id = ticket_match.group(1) if ticket_match else None
        ok_button = create_modal.get_by_role("button", name="OK", exact=True)
        if await ok_button.count():
            await ok_button.click()
        await page.wait_for_timeout(500)

        _, cells, query_snapshot = await _query_request_row()
        if str(user_id) not in query_snapshot:
            raise BrowserUserQueryError(
                f"Query lại danh sách Yêu cầu không thấy đúng UserID {user_id} trong dòng mới "
                f"nhất — dòng thật: {query_snapshot}"
            )

        xu_ly_button = cells.nth(0).get_by_text("Xử lý", exact=True)
        if await xu_ly_button.count() == 0:
            raise BrowserUserQueryError(
                f"Không thấy nút 'Xử lý' cho yêu cầu vừa tạo — dòng thật: {query_snapshot}"
            )
        await xu_ly_button.click(force=True)
        await page.wait_for_timeout(1200)

        action_button = page.locator(".ant-btn", has_text=request_type).last
        await action_button.wait_for(state="visible", timeout=10000)
        await action_button.click(force=True)
        await page.wait_for_timeout(500)

        process_modal = page.locator(".ant-modal-content:visible").first
        await process_modal.wait_for(state="visible", timeout=10000)
        await process_modal.locator('[id="description"]').fill(process_description)

        # QUAN TRỌNG (verify thật 2026-08-13, gặp thật ở Reset KYC): page.expect_response() quanh
        # cú click "OK" đôi khi RACE và không bắt kịp response — request/xử lý THẬT ra vẫn thành
        # công phía server (query lại thấy đúng "DONE"), nhưng code báo nhầm lỗi Timeout. Không
        # raise ngay khi timeout — fallback query lại danh sách để lấy sự thật, chỉ raise nếu
        # dòng đó THẬT SỰ vẫn còn "Xử lý" (chưa xử lý xong).
        #
        # QUAN TRỌNG THỨ 2 (verify thật 2026-08-13): API process-user-request có thể trả
        # `returncode != 1` vì LỖI NGHIỆP VỤ THẬT (vd "Bạn cần cập nhật thông tin để sử dụng tính
        # năng này" khi user thiếu số điện thoại hợp lệ) — KHÔNG raise cho case này (giống
        # approve_ticket() ở browser_outapp.py không raise khi status cuối không khớp kỳ vọng),
        # chỉ raise cho lỗi AUTOMATION thật (không tìm thấy element, validate chặn...). Để
        # `passed` ở cuối hàm (so `final_status == "DONE"`) tự phản ánh đúng kết quả nghiệp vụ.
        process_body = None
        try:
            async with page.expect_response(
                lambda r: "process-user-request" in r.url and r.request.method == "POST",
                timeout=15000,
            ) as process_resp_info:
                await process_modal.get_by_role("button", name="OK", exact=True).click(force=True)
            process_resp = await process_resp_info.value
            process_body = await process_resp.json()
        except PlaywrightTimeoutError:
            pass
        await page.wait_for_timeout(500)

        _, _, final_snapshot = await _query_request_row()
        final_status = final_snapshot[0] if final_snapshot else None
        if process_body is None and final_status != "DONE":
            raise BrowserUserQueryError(
                f"Timeout khi chờ response 'process-user-request' và dòng vẫn chưa 'DONE' sau "
                f"khi query lại — dòng thật: {final_snapshot}"
            )

        await _session.save_state()
        return {
            "user_id": user_id, "request_type": request_type,
            "created_ticket_id": created_ticket_id, "create_message": create_message,
            "query_row": query_snapshot,
            "process_message": (process_body or {}).get(
                "returnmessage", "Mô tả xử lý: " + (final_snapshot[12] if len(final_snapshot) > 12 else "")
            ),
            # KHÁC browser_outapp.py (mỗi ticket có URL riêng /out_app_ticket/{id}): trang chi
            # tiết Yêu cầu ở đây (`/reset-pin`, `/reset-profile-level`, `/reset-kyc`) không mang
            # id trên URL (điều hướng qua state nội bộ SPA lúc bấm "Xử lý", verify thật
            # 2026-08-13 — query param `?value=...` KHÔNG tự điền/lọc được) — dùng thẳng URL
            # trang danh sách "Yêu cầu" làm evidence link, operator tự search lại UserID để xem.
            "detail_url": USER_REQUEST_LIST_URL,
            "final_status": final_status, "final_row": final_snapshot,
            "passed": final_status == "DONE",
        }

    try:
        async with browser_trace.traced_action(
            _session.context, name="userquery-create_and_process_user_request",
            debug_path=Path(__file__).resolve().parent / "_debug_userquery_trace.zip",
        ):
            return await asyncio.wait_for(_do_create_and_process(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi tạo+xử lý yêu cầu '{request_type}' — cửa sổ "
            "Chromium có thể đang bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
    except BrowserUserQueryError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(
            f"Lỗi khi tạo+xử lý yêu cầu '{request_type}' qua browser: {e}"
        ) from e
    finally:
        _session.schedule_idle_close()


async def bulk_toggle_account_via_file(file_path):
    """Upload file Excel qua nút "Mở/Khóa hàng loạt" (TÀI KHOẢN > Yêu cầu) để khóa/mở khóa
    HÀNG LOẠT account theo danh sách trong file — verify thật 2026-08-12.

    QUAN TRỌNG: nút này KHÔNG mở modal trước — bấm vào trigger THẲNG native file chooser của hệ
    điều hành (`page.expect_file_chooser()`, không phải `set_input_files` trên 1 `<input>` có
    sẵn). Sau khi chọn file, hiện modal antd Table preview "Danh sách đang tiến hành xử lý yêu
    cầu" (cột userID/actionType/description/status — status RỖNG lúc đầu, CHƯA xử lý gì). Bấm
    "Xử lý" mới thật sự chạy — status mỗi dòng cập nhật SUCCESS/FAIL theo kết quả nghiệp vụ THẬT
    (verify thật: 1 dòng UNLOCK cho account đang KHÔNG bị khoá → FAIL, đây là lỗi nghiệp vụ thật
    giống case Out-App Ticket TC-04 "Unlock account fail", không phải bug automation).

    LƯU Ý (verify thật 2026-08-12): antd `Upload` nội bộ của component này có 1 cơ chế upload
    MẶC ĐỊNH riêng LUÔN báo lỗi toast "Upload file thất bại" ngay sau khi chọn file — BỎ QUA toast
    này, không phải lỗi thật. Upload THẬT SỰ đi qua 1 API riêng
    (`POST .../cstoolv2/api/request-management/user-request/upload`) mà component tự gọi qua
    customRequest/onChange, độc lập với upload mặc định bị lỗi kia — xác nhận bằng chính modal
    preview vẫn hiện đúng dữ liệu đã parse từ file dù toast báo lỗi.

    Trả về list `[{"user_id", "action_type", "description", "status"}]` sau khi TOÀN BỘ dòng đã
    có status (poll tối đa 30s) — raise nếu còn dòng nào chưa có status sau thời gian chờ đó
    (KHÔNG raise vì có dòng FAIL — đó là kết quả nghiệp vụ hợp lệ, không phải lỗi automation)."""
    await _session.ensure_ready()
    page = _session.page

    async def _do_bulk():
        await _ensure_logged_in_request_list(page)
        await _dismiss_stray_modal(page)

        async with page.expect_file_chooser(timeout=10000) as file_chooser_info:
            await page.get_by_text("Mở/Khóa hàng loạt", exact=True).first.click(force=True)
        file_chooser = await file_chooser_info.value
        await file_chooser.set_files(str(file_path))

        modal = page.locator(".ant-modal-content:visible")
        await modal.first.wait_for(state="visible", timeout=10000)
        rows = modal.locator(".ant-table-tbody tr.ant-table-row")
        await rows.first.wait_for(state="visible", timeout=10000)
        row_count = await rows.count()
        if row_count == 0:
            raise BrowserUserQueryError("File upload không parse ra dòng nào để xử lý.")

        await modal.get_by_role("button", name="Xử lý", exact=True).click()

        async def _read_rows():
            parsed = []
            for i in range(row_count):
                cells = rows.nth(i).locator(".ant-table-cell")
                cell_count = await cells.count()
                texts = [(await cells.nth(j).inner_text()).strip() for j in range(cell_count)]
                if len(texts) < 4:
                    continue
                parsed.append({
                    "user_id": texts[0], "action_type": texts[1],
                    "description": texts[2], "status": texts[3],
                })
            return parsed

        results = await _read_rows()
        elapsed = 0
        while elapsed < 30 and any(not r["status"] for r in results):
            await page.wait_for_timeout(1000)
            elapsed += 1
            results = await _read_rows()

        if any(not r["status"] for r in results):
            raise BrowserUserQueryError(
                f"Một số dòng chưa có status sau {elapsed}s chờ xử lý: {results}"
            )

        try:
            await page.locator(".ant-modal-close").first.click()
        except Exception:
            pass

        await _session.save_state()
        return results

    try:
        async with browser_trace.traced_action(
            _session.context, name="userquery-bulk_toggle_account_via_file",
            debug_path=Path(__file__).resolve().parent / "_debug_userquery_trace.zip",
        ):
            return await asyncio.wait_for(_do_bulk(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi khóa/mở khóa hàng loạt — cửa sổ Chromium có "
            "thể đang bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
    except BrowserUserQueryError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(f"Lỗi khi khóa/mở khóa hàng loạt qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()


async def bulk_toggle_mmf_via_file(file_path):
    """Upload file Excel qua nút "Tạo Khóa/Mở tài khoản SDSL hàng loạt" (TÀI KHOẢN > Yêu cầu) để
    khóa/mở khóa dịch vụ tài chính MMF HÀNG LOẠT — verify thật 2026-08-12.

    QUAN TRỌNG (KHÁC bulk_toggle_account_via_file): nút này mở 1 MODAL trước ("Tạo khóa/mở tài
    khoản SDSL hàng loạt", 2 field: "Template" — link tải file mẫu, "Danh sách yêu cầu" — nút
    "Chọn để tải lên" MỚI trigger file chooser thật). Sau khi chọn file, bấm "Tiếp tục" gọi thẳng
    API thật `POST .../v1/cxm/collection/api/cxm-user-profile/financial-mmf/bulk-toggle-account:create`
    (khớp đúng API "Bulk toggle tài khoản MMF (SDSL)" đã ghi trong docs/features/user_query.md,
    mục "Kiến trúc & Service liên quan").

    KHÁC bulk_toggle_account_via_file: đây là tác vụ BẤT ĐỒNG BỘ THẬT SỰ (không phải chờ vài
    giây) — verify thật: submit xong hiện NGAY 1 antd notification xác nhận
    ("Tạo yêu cầu thành công, kết quả sẽ được gửi về email của bạn sau khi hệ thống xử lý xong"),
    KHÔNG có bảng preview/status ngay trong UI như bulk 1 — kết quả lock/unlock từng account thật
    sự chỉ biết được qua EMAIL sau đó, ngoài phạm vi automation này verify được.

    Trả về `{"submitted": True, "message": <text thông báo>}` — raise nếu thấy alert lỗi
    (`.ant-notification-notice-error`) thay vì thông báo thành công."""
    await _session.ensure_ready()
    page = _session.page

    async def _do_bulk():
        await _ensure_logged_in_request_list(page)
        await _dismiss_stray_modal(page)

        await page.get_by_text("Tạo Khóa/Mở tài khoản SDSL hàng loạt", exact=True).first.click(force=True)
        modal = page.locator(".ant-modal-content:visible")
        await modal.first.wait_for(state="visible", timeout=8000)

        async with page.expect_file_chooser(timeout=10000) as file_chooser_info:
            await modal.get_by_text("Chọn để tải lên", exact=True).first.click(force=True)
        file_chooser = await file_chooser_info.value
        await file_chooser.set_files(str(file_path))
        await page.wait_for_timeout(1000)

        await modal.get_by_role("button", name="Tiếp tục", exact=True).click()
        await page.wait_for_timeout(2000)

        error_notice = page.locator(".ant-notification-notice-error")
        if await error_notice.count() > 0:
            error_text = (await error_notice.first.inner_text()).strip()
            raise BrowserUserQueryError(f"Tạo yêu cầu hàng loạt MMF thất bại: {error_text}")

        notice = page.locator(".ant-notification-notice")
        await notice.first.wait_for(state="visible", timeout=8000)
        message = (await notice.first.inner_text()).strip()
        if "thành công" not in message.lower():
            raise BrowserUserQueryError(f"Không thấy thông báo thành công rõ ràng: {message!r}")

        try:
            await page.locator(".ant-modal-close").first.click()
        except Exception:
            pass

        await _session.save_state()
        return {"submitted": True, "message": message}

    try:
        async with browser_trace.traced_action(
            _session.context, name="userquery-bulk_toggle_mmf_via_file",
            debug_path=Path(__file__).resolve().parent / "_debug_userquery_trace.zip",
        ):
            return await asyncio.wait_for(_do_bulk(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi tạo yêu cầu khóa/mở MMF hàng loạt — cửa sổ "
            "Chromium có thể đang bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
    except BrowserUserQueryError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(f"Lỗi khi tạo yêu cầu khóa/mở MMF hàng loạt qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()


KYC_POSTCHECK_URL = CS_ROOT_URL.rstrip("/") + "/apps/ekyc_module/post-check"

# 2 bảng thật trên trang "Hậu kiểm KYC" (Hậu kiểm > Hậu Kiểm KYC — "Hậu kiểm" là 1 group riêng ở
# top-level sidebar, KHÔNG nằm trong "TÀI KHOẢN", verify sống 2026-08-22), theo đúng thứ tự xuất
# hiện trên trang — verify thật 2026-08-12.
KYC_POSTCHECK_SECTIONS = {"Yêu cầu định danh": 0, "Cập nhật định danh": 1}


async def _navigate_to_kyc_postcheck(page):
    """Click qua menu thật từ trang gốc CS Tool tới Hậu kiểm KYC. Verify sống 2026-08-22: "Hậu
    kiểm" là 1 group RIÊNG ở top-level sidebar (KHÔNG nằm trong "TÀI KHOẢN" như docstring cũ của
    hàm này từng ghi sai) — group này có 3 item con: "Hậu Kiểm KYC", "Hậu kiểm Face Authen", "Hậu
    kiểm RBA" (RBA chưa dùng trong repo này). Kiểm tra leaf đã hiển thị sẵn trước khi bấm group
    header, cùng lý do idempotency đã ghi ở _navigate_to_user_query()."""
    leaf = page.get_by_text("Hậu Kiểm KYC", exact=True).first
    if not await leaf.is_visible():
        await page.get_by_text("Hậu kiểm", exact=True).first.click(timeout=5000)
        await page.wait_for_timeout(500)
    await leaf.click(timeout=5000)


async def _ensure_logged_in_kyc_postcheck(page):
    """Giống _ensure_logged_in() nhưng cho trang Hậu kiểm KYC qua menu thật (xem
    _navigate_to_kyc_postcheck()). Ready-check: có ít nhất 1 bảng antd Table trên trang (2 bảng
    thật: "Yêu cầu định danh" và "Cập nhật định danh").

    Fast path (thêm 2026-08-24): nếu `page.url` đã đúng KYC_POSTCHECK_URL rồi, bỏ qua goto(root)
    + click menu — xem lý do/chi tiết ở docstring _ensure_logged_in() (dùng URL thay vì marker
    `.ant-table` vì marker đó quá chung, trang nào có bảng cũng khớp).

    GAP ĐÃ BIẾT (2026-08-22): nhánh retry chưa verify sống được, xem
    browser_userquery.py._ensure_logged_in() cho chi tiết."""
    if page.url.startswith(KYC_POSTCHECK_URL):
        return
    await page.goto(CS_ROOT_URL, wait_until="load")
    try:
        await _navigate_to_kyc_postcheck(page)
        await page.locator(".ant-table").first.wait_for(timeout=4000)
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
        account_tile = page.get_by_text(sso_email.split("@")[0], exact=False).first
        await account_tile.wait_for(timeout=6000)
        await account_tile.click()
    except Exception:
        pass

    deadline_polls = LOGIN_WAIT_TIMEOUT_MS // 20000
    for _ in range(deadline_polls):
        try:
            await _navigate_to_kyc_postcheck(page)
            await page.locator(".ant-table").first.wait_for(timeout=20000)
            await _session.save_state()
            return
        except Exception:
            try:
                if shared_session.on_cs_host(page, CS_ROOT_URL):
                    await page.goto(CS_ROOT_URL, wait_until="load", timeout=10000)
            except Exception:
                pass

    raise BrowserUserQueryError(
        "Không thấy bảng Hậu kiểm KYC sau khi chờ đăng nhập — kiểm tra lại thao tác đăng nhập "
        "trong cửa sổ vừa mở."
    )


async def review_kyc_post_check(section, verdict, description, reason=None,
                                 object_type="Giấy tờ tuỳ thân", row_index=0):
    """Mở/điều khiển cửa sổ thật, thực hiện HẬU KIỂM (audit thủ công) 1 dòng eKYC thật trong 1
    trong 2 bảng ("Yêu cầu định danh" hoặc "Cập nhật định danh") của trang Hậu Kiểm KYC — verify
    thật 2026-08-12.

    CẢNH BÁO QUAN TRỌNG (khác mọi automation khác trong file này): 2 bảng này liệt kê hồ sơ eKYC
    THẬT của KHÁCH HÀNG THẬT đang chờ hậu kiểm, KHÔNG phải OUTAPP_TICKET_TEST_USER_ID hay bất kỳ
    account test nào tự kiểm soát được — `row_index` (mặc định 0, tức dòng đầu danh sách) chọn
    NGUYÊN VẸN dòng nào đang hiển thị tại thời điểm chạy (danh sách đổi liên tục theo thời gian
    thật). Hồ sơ được duyệt "Đạt" hiển thị có field "Thông báo gửi khách hàng" trong modal chi
    tiết — verify thật cho thấy hành động này gọi API thật `POST .../ekycv3/post-check` (200)
    kèm `.../ekycv3/upgradeaccount2level3`, tức có khả năng ảnh hưởng thật tới tài khoản/nhận
    thông báo của khách hàng đó. CHỈ gọi hàm này khi đã xác nhận với người vận hành.

    Luồng thật: bấm nút "Hậu kiểm" (cột đầu của dòng) → modal "Chi tiết yêu cầu/cập nhật định
    danh" hiện 2 nút "Đạt"/"Không đạt" (`verdict` phải đúng 1 trong 2 chuỗi này) → bấm 1 trong 2
    mở modal con "Xác nhận kết quả hậu kiểm" (`id="postCheckActionForm"`). Modal con này ĐA HÌNH
    tuỳ verdict: nếu `verdict="Không đạt"`, có thêm 2 select BẮT BUỘC "Đối tượng" (2 option:
    Giấy tờ tuỳ thân/Chân dung) và "Lý do không đạt" (10 option cụ thể, PHỤ THUỘC vào Đối tượng
    đã chọn — chọn Đối tượng trước mới mở được đúng danh sách lý do, chọn "Lý do" khi chưa có
    Đối tượng sẽ ra 0 option). Nếu `verdict="Đạt"`, KHÔNG có 2 field này. Cả 2 verdict đều có
    field `id="postCheckActionForm_description"` (Mô tả, không bắt buộc nhưng luôn điền cho có
    audit trail). Định vị 2 select theo LABEL text (`.ant-form-item-row` chứa label), KHÔNG theo
    id thật (auto-generated `rc_select_N`, đổi theo thứ tự mount — xem
    `~/.claude/skills/automating-antd-apps/`).

    Verify thật: bấm "Đồng ý" xong hiện `.ant-notification-notice` xác nhận rõ ràng
    ("Bạn vừa duyệt/từ chối hậu kiểm định danh thành công cho EkycID ..."), modal tự đóng hết.

    Trả về `{"section", "verdict", "user_id", "ekyc_id", "reason", "message", "query"}` — "query"
    là bằng chứng của bước lọc "Trạng thái hậu kiểm" = "Chưa hậu kiểm" trước khi chọn dòng
    (`{"status_filter", "row_count", "first_action", "passed"}`, "passed" = dòng đầu sau lọc có
    action cell đúng là "Hậu kiểm", không phải verdict cũ)."""
    await _session.ensure_ready()
    page = _session.page

    if section not in KYC_POSTCHECK_SECTIONS:
        raise BrowserUserQueryError(
            f"section không hợp lệ {section!r} — phải là 1 trong {list(KYC_POSTCHECK_SECTIONS)}."
        )
    if verdict not in ("Đạt", "Không đạt"):
        raise BrowserUserQueryError(f"verdict không hợp lệ {verdict!r} — phải là 'Đạt' hoặc 'Không đạt'.")
    if verdict == "Không đạt" and not reason:
        raise BrowserUserQueryError("verdict='Không đạt' bắt buộc truyền reason (Lý do không đạt).")

    async def _select_by_row_label(modal, label, option_text):
        """Verify + retry (thêm 2026-08-14, cùng bug đã gặp/fix ở TC-07
        browser_outapp._select_antd_option()): "Đối tượng" rồi "Lý do không đạt" mở dropdown LIÊN
        TIẾP nhau trong cùng modal — dropdown trước có thể chưa đóng/animation chưa xong khi
        dropdown sau mở, khiến click trúng option cũ hoặc không đăng ký, để lại field chưa chọn
        nhưng code không biết nên vẫn bấm "Đồng ý" → bị validate chặn, modal không đóng (đúng
        triệu chứng người vận hành báo lại ở TC-15). Option render qua portal ở CUỐI DOM nên lấy
        `.last`, không phải `.first` (khớp lý do ở _select_antd_option). Verify lại
        `.ant-select-selection-item` sau khi click, retry tối đa 3 lần nếu chưa khớp."""
        row = modal.locator(".ant-form-item-row", has_text=label).first
        ant_select = row.locator(".ant-select-selector").locator(
            "xpath=ancestor::div[contains(@class,'ant-select')][1]"
        )
        last_error = None
        for _attempt in range(3):
            try:
                await row.locator(".ant-select-selector").click(force=True)
                option = page.locator(
                    ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content",
                    has_text=option_text,
                ).last
                await option.wait_for(state="visible", timeout=8000)
                await page.wait_for_timeout(300)
                await option.click(force=True, timeout=5000)
            except Exception as e:
                last_error = e
                await page.wait_for_timeout(500)
                continue
            selection_item = ant_select.locator(".ant-select-selection-item")
            selected_text = (
                (await selection_item.inner_text()).strip() if await selection_item.count() else ""
            )
            if option_text in selected_text:
                return
            last_error = BrowserUserQueryError(
                f"sau khi click, select box hiện {selected_text!r} thay vì {option_text!r}"
            )
            await page.wait_for_timeout(500)
        raise BrowserUserQueryError(
            f"Không chọn được '{option_text}' cho field '{label}' sau 3 lần thử: {last_error}"
        )

    async def _filter_pending_only():
        """Trang Hậu Kiểm KYC mặc định lọc "Trạng thái hậu kiểm" = "Tất cả", nên row_index=0 có
        thể trúng ngay 1 hồ sơ ĐÃ hậu kiểm rồi (action cell hiện verdict cũ, vd "Đạt", thay vì nút
        "Hậu kiểm") — bấm vào dòng đó mở modal chi tiết CHỈ ĐỌC khác hẳn modal hậu kiểm thật, khiến
        toàn bộ luồng bên dưới fail. Lọc về "Chưa hậu kiểm" trước để chỉ còn dòng thật sự actionable
        — verify thật 2026-08-12 (label "Trạng thái hậu kiểm", select id `complex-form_postCheckStatus`,
        có 2 nút "Tìm kiếm" trên trang, nút đầu tiên mới đúng của filter này)."""
        status_row = page.locator(".ant-form-item-row", has_text="Trạng thái hậu kiểm").first
        await status_row.locator(".ant-select-selector").click(force=True)
        await page.wait_for_timeout(500)
        option = page.locator(
            ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content",
            has_text="Chưa hậu kiểm",
        ).first
        await option.wait_for(state="visible", timeout=8000)
        await option.click(force=True)
        await page.wait_for_timeout(300)
        await page.get_by_role("button", name="Tìm kiếm", exact=True).first.click(force=True)
        await page.wait_for_timeout(1500)

        query_table = page.locator(".ant-table").nth(KYC_POSTCHECK_SECTIONS[section])
        query_rows = query_table.locator("tbody tr.ant-table-row")
        # Danh sách "Chưa hậu kiểm" thật có thể trống (0 dòng) — cùng bug đã fix ở TC-16
        # (review_face_authen_post_check): wait_for(state="visible") không bao giờ thấy dòng nào
        # thì ném PlaywrightTimeoutError trước khi kịp tính row_count, khiến nhánh "row_count == 0"
        # ở _do_review() bên dưới không chạy tới được. Bọc try/except để rơi đúng xuống đó thay vì
        # crash sớm ở đây với lỗi timeout mơ hồ.
        try:
            await query_rows.first.wait_for(state="visible", timeout=10000)
        except Exception:
            pass
        row_count = await query_rows.count()
        first_action = (
            (await query_rows.first.locator(".ant-table-cell").first.inner_text()).strip()
            if row_count > 0 else None
        )
        return {
            "status_filter": "Chưa hậu kiểm", "row_count": row_count, "first_action": first_action,
            "passed": first_action == "Hậu kiểm",
        }

    async def _do_review():
        await _ensure_logged_in_kyc_postcheck(page)
        await _dismiss_stray_modal(page)
        query_result = await _filter_pending_only()
        if query_result["row_count"] == 0:
            raise BrowserUserQueryError(
                f"Danh sách Hậu kiểm KYC ({section}) không có dòng nào để xử lý."
            )

        table = page.locator(".ant-table").nth(KYC_POSTCHECK_SECTIONS[section])
        row = table.locator("tbody tr.ant-table-row").nth(row_index)
        await row.wait_for(state="visible", timeout=10000)
        cells = row.locator(".ant-table-cell")
        cell_count = await cells.count()
        row_snapshot = [(await cells.nth(i).inner_text()).strip() for i in range(cell_count)]
        user_id = row_snapshot[1] if len(row_snapshot) > 1 else None
        ekyc_id = row_snapshot[2] if len(row_snapshot) > 2 else None

        async def _verify_reviewed_row():
            """Sau khi hậu kiểm xong, lọc lại theo đúng verdict vừa chọn + tìm theo UserID để xác
            nhận hồ sơ (khớp "Mã định danh" = ekyc_id) đã thật sự cập nhật đúng, không chỉ tin vào
            `.ant-notification-notice` — thêm 2026-08-14 theo yêu cầu người vận hành (kiểm tra lại
            hành động vừa thực hiện có đúng chưa). Không raise nếu có trục trặc khi verify (hành
            động hậu kiểm chính đã thành công rồi) — chỉ trả về found=False kèm error."""
            filter_verdict = "Đạt" if verdict == "Đạt" else "Chưa đạt"
            try:
                status_row = page.locator(".ant-form-item-row", has_text="Trạng thái hậu kiểm").first
                await status_row.locator(".ant-select-selector").click(force=True)
                await page.wait_for_timeout(500)
                option = page.locator(
                    ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content",
                    has_text=filter_verdict,
                ).first
                await option.wait_for(state="visible", timeout=8000)
                await option.click(force=True)
                await page.wait_for_timeout(300)

                info_row = page.locator(".ant-form-item-row", has_text="Thông tin").first
                await info_row.locator(".ant-select-selector").click(force=True)
                await page.wait_for_timeout(500)
                type_option = page.locator(
                    ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content",
                    has_text="UserID",
                ).first
                await type_option.wait_for(state="visible", timeout=8000)
                await type_option.click(force=True)
                await page.wait_for_timeout(300)
                await info_row.locator("input[placeholder]").fill(str(user_id))

                await page.get_by_role("button", name="Tìm kiếm", exact=True).first.click(force=True)
                await page.wait_for_timeout(1500)

                verify_table = page.locator(".ant-table").nth(KYC_POSTCHECK_SECTIONS[section])
                verify_rows = verify_table.locator("tbody tr.ant-table-row")
                row_count = await verify_rows.count()
                for i in range(row_count):
                    v_cells = verify_rows.nth(i).locator(".ant-table-cell")
                    v_cell_count = await v_cells.count()
                    v_snapshot = [
                        (await v_cells.nth(j).inner_text()).strip() for j in range(v_cell_count)
                    ]
                    if len(v_snapshot) > 2 and v_snapshot[2] == ekyc_id:
                        return {
                            "filter": filter_verdict, "found": True, "row": v_snapshot,
                            "reviewer": v_snapshot[9] if len(v_snapshot) > 9 else None,
                            "reviewed_at": v_snapshot[10] if len(v_snapshot) > 10 else None,
                        }
                return {"filter": filter_verdict, "found": False, "row": None}
            except Exception as e:
                return {"filter": filter_verdict, "found": False, "row": None, "error": str(e)}

        await cells.nth(0).click(force=True)
        detail_modal = page.locator(".ant-modal-content:visible").first
        await detail_modal.wait_for(state="visible", timeout=10000)
        await detail_modal.get_by_text(verdict, exact=True).first.click(force=True)
        await page.wait_for_timeout(1000)

        confirm_modal = page.locator(".ant-modal-content:visible").last
        await confirm_modal.wait_for(state="visible", timeout=8000)

        if verdict == "Không đạt":
            await _select_by_row_label(confirm_modal, "Đối tượng", object_type)
            await _select_by_row_label(confirm_modal, "Lý do không đạt", reason)

        desc_field = confirm_modal.locator('[id="postCheckActionForm_description"]')
        if await desc_field.count() > 0:
            await desc_field.fill(description)

        await confirm_modal.get_by_text("Đồng ý", exact=True).first.click(force=True)
        await page.wait_for_timeout(2500)

        if await page.locator(".ant-modal-content:visible").count() > 0:
            # Đọc trực tiếp text lỗi antd hiện dưới field (`.ant-form-item-explain-error`) thay vì
            # đoán field nào thiếu — thêm 2026-08-14 sau khi TC-14 ("Đạt", KHÔNG đụng
            # _select_by_row_label) cũng báo lỗi này, chứng tỏ nguyên nhân KHÁC hẳn race condition
            # của TC-15 (đã fix ở _select_by_row_label) — nghi vấn field "Thông báo gửi khách
            # hàng" nhắc ở docstring trên nhưng chưa được code xử lý, có thể bắt buộc ở 1 số hồ sơ.
            # Dump screenshot/HTML để xem thật, không đoán mù/test lại trên khách hàng thật.
            field_errors = confirm_modal.locator(".ant-form-item-explain-error")
            field_error_texts = [
                (await field_errors.nth(i).inner_text()).strip()
                for i in range(await field_errors.count())
            ]
            debug_dir = Path(__file__).resolve().parent
            try:
                await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
                (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
            except Exception:
                pass
            detail = f" Field báo lỗi: {field_error_texts}." if field_error_texts else ""
            raise BrowserUserQueryError(
                "Modal vẫn còn mở sau khi bấm 'Đồng ý' — có thể thiếu field bắt buộc bị validate "
                f"chặn.{detail} Đã lưu _debug_userquery.png/.html để xem modal thật lúc lỗi."
            )

        error_notice = page.locator(".ant-notification-notice-error")
        if await error_notice.count() > 0:
            error_text = (await error_notice.first.inner_text()).strip()
            raise BrowserUserQueryError(f"Hậu kiểm KYC thất bại: {error_text}")

        notice = page.locator(".ant-notification-notice")
        message = (await notice.first.inner_text()).strip() if await notice.count() > 0 else ""

        post_verify = await _verify_reviewed_row()

        await _session.save_state()
        return {
            "section": section, "verdict": verdict, "user_id": user_id, "ekyc_id": ekyc_id,
            "reason": reason, "message": message, "query": query_result, "post_verify": post_verify,
        }

    try:
        async with browser_trace.traced_action(
            _session.context, name="userquery-review_kyc_post_check",
            debug_path=Path(__file__).resolve().parent / "_debug_userquery_trace.zip",
        ):
            return await asyncio.wait_for(_do_review(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi hậu kiểm KYC — cửa sổ Chromium có thể đang bị "
            "che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
    except BrowserUserQueryError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(f"Lỗi khi hậu kiểm KYC qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()


FACE_AUTHEN_POSTCHECK_URL = CS_ROOT_URL.rstrip("/") + "/apps/ekyc_module/post-check-face-authen"


async def _navigate_to_face_authen_postcheck(page):
    """Click qua menu thật từ trang gốc CS Tool tới Hậu kiểm Face Authen — cùng group "Hậu kiểm"
    (top-level sidebar, KHÔNG nằm trong "TÀI KHOẢN") đã dùng ở _navigate_to_kyc_postcheck(), chỉ
    khác leaf. Verify sống 2026-08-22. Kiểm tra leaf đã hiển thị sẵn trước khi bấm group header,
    cùng lý do idempotency đã ghi ở _navigate_to_user_query()."""
    leaf = page.get_by_text("Hậu kiểm Face Authen", exact=True).first
    if not await leaf.is_visible():
        await page.get_by_text("Hậu kiểm", exact=True).first.click(timeout=5000)
        await page.wait_for_timeout(500)
    await leaf.click(timeout=5000)


async def _ensure_logged_in_face_authen_postcheck(page):
    """Giống _ensure_logged_in_kyc_postcheck() nhưng cho trang Hậu kiểm Face Authen qua menu thật
    (xem _navigate_to_face_authen_postcheck()) — module RIÊNG, khác hẳn URL/bảng của Hậu Kiểm KYC.

    Fast path (thêm 2026-08-24): nếu `page.url` đã đúng FACE_AUTHEN_POSTCHECK_URL rồi, bỏ qua
    goto(root) + click menu — xem lý do/chi tiết ở docstring _ensure_logged_in().

    GAP ĐÃ BIẾT (2026-08-22): nhánh retry chưa verify sống được, xem
    browser_userquery.py._ensure_logged_in() cho chi tiết."""
    if page.url.startswith(FACE_AUTHEN_POSTCHECK_URL):
        return
    await page.goto(CS_ROOT_URL, wait_until="load")
    try:
        await _navigate_to_face_authen_postcheck(page)
        await page.locator(".ant-table").first.wait_for(timeout=4000)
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
        account_tile = page.get_by_text(sso_email.split("@")[0], exact=False).first
        await account_tile.wait_for(timeout=6000)
        await account_tile.click()
    except Exception:
        pass

    deadline_polls = LOGIN_WAIT_TIMEOUT_MS // 20000
    for _ in range(deadline_polls):
        try:
            await _navigate_to_face_authen_postcheck(page)
            await page.locator(".ant-table").first.wait_for(timeout=20000)
            await _session.save_state()
            return
        except Exception:
            try:
                if shared_session.on_cs_host(page, CS_ROOT_URL):
                    await page.goto(CS_ROOT_URL, wait_until="load", timeout=10000)
            except Exception:
                pass

    raise BrowserUserQueryError(
        "Không thấy bảng Hậu kiểm Face Authen sau khi chờ đăng nhập — kiểm tra lại thao tác "
        "đăng nhập trong cửa sổ vừa mở."
    )


async def review_face_authen_post_check(action="Accept", row_index=-1):
    """Mở/điều khiển cửa sổ thật, xử lý HẬU KIỂM (audit thủ công) 1 dòng Face Authen thật trong
    danh sách "Yêu cầu hậu kiểm Face Authen" (mặc định filter "Trạng thái Hậu kiểm" = "Chưa hậu
    kiểm") — verify thật 2026-08-12.

    CẢNH BÁO giống review_kyc_post_check(): danh sách này liệt kê hồ sơ Face Authen THẬT của
    KHÁCH HÀNG THẬT đang chờ hậu kiểm, KHÔNG phải account test tự kiểm soát được. `row_index`
    dùng chỉ số Python (mặc định `-1` = DÒNG CUỐI đang hiển thị trên trang hiện tại — danh sách
    đổi liên tục theo thời gian thật, không cố định).

    Luồng thật KHÁC review_kyc_post_check(): bấm nút "Xử lý" (cột đầu) mở THẲNG 1 modal duy nhất
    "Chi tiết yêu cầu xác thực NFC" — KHÔNG có modal con xác nhận riêng. Modal có sẵn khối "Trạng
    thái hậu kiểm" với 2 select "Đối tượng"/"Mô tả" đã ĐƯỢC ĐIỀN SẴN khớp đúng kết quả xác thực
    tự động ban đầu (VD "Chân dung"/"Hình selfie hợp lệ" cho 1 request đã tự "Đạt") — hàm này
    KHÔNG đổi 2 giá trị mặc định đó, chỉ bấm thẳng nút `action` ("Accept" hoặc "Reject", text
    tiếng Anh — KHÁC "Đạt"/"Không đạt" tiếng Việt của Hậu Kiểm KYC) ở cuối modal.

    Verify thật: bấm "Accept" gọi API thật
    `POST .../v1/cxm/collection/api/cxm-user-profile/user-face-authen/process-ticket-post-check`
    (200), hiện `.ant-notification-notice` "Thành công / Gửi yêu cầu thành công.", modal tự đóng.

    Trả về `{"action", "user_id", "row", "message", "query"}` — "query" là bằng chứng của bước
    chọn lại filter "Trạng thái Hậu kiểm" = "Chưa hậu kiểm" trước khi chọn dòng
    (`{"status_filter", "row_count"}`)."""
    await _session.ensure_ready()
    page = _session.page

    if action not in ("Accept", "Reject"):
        raise BrowserUserQueryError(f"action không hợp lệ {action!r} — phải là 'Accept' hoặc 'Reject'.")

    async def _filter_pending_only():
        """Trang này mặc định đã filter "Trạng thái Hậu kiểm" = "Chưa hậu kiểm" sẵn (khác Hậu Kiểm
        KYC mặc định "Tất cả"), nhưng vẫn CHỦ ĐỘNG chọn lại giá trị này (không chỉ tin vào default,
        phòng trường hợp filter đổi/reset) rồi bấm "Tìm kiếm" (chỉ 1 nút duy nhất trên trang này,
        không như Hậu Kiểm KYC có 2 nút cùng tên) — verify thật 2026-08-12."""
        status_row = page.locator(".ant-form-item-row", has_text="Trạng thái Hậu kiểm").first
        await status_row.locator(".ant-select-selector").click(force=True)
        await page.wait_for_timeout(500)
        option = page.locator(
            ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content",
            has_text="Chưa hậu kiểm",
        ).first
        await option.wait_for(state="visible", timeout=8000)
        await option.click(force=True)
        await page.wait_for_timeout(300)
        await page.get_by_role("button", name="Tìm kiếm", exact=True).first.click(force=True)
        await page.wait_for_timeout(1500)

        query_table = page.locator(".ant-table").first
        query_rows = query_table.locator("tbody tr.ant-table-row")
        # Cùng bug đã fix ở _do_review() dưới: danh sách thật có thể trống (0 dòng) — wait_for
        # sẽ timeout 10s rồi ném lỗi thay vì để hàm này trả "passed": False như đã tính đúng ở
        # dòng dưới. Bọc try/except để rơi xuống đúng logic "row_count == 0" hiện có, không phải
        # crash sớm ở đây trước khi kịp tính "passed".
        try:
            await query_rows.first.wait_for(state="visible", timeout=10000)
        except Exception:
            pass
        row_count = await query_rows.count()
        return {
            "status_filter": "Chưa hậu kiểm", "row_count": row_count, "passed": row_count > 0,
        }

    async def _do_review():
        await _ensure_logged_in_face_authen_postcheck(page)
        await _dismiss_stray_modal(page)
        query_result = await _filter_pending_only()

        table = page.locator(".ant-table").first
        rows = table.locator("tbody tr.ant-table-row")
        # Verify thật 2026-08-23 (bug thật gặp, TC-16 fail): nếu danh sách "Chưa hậu kiểm" thật
        # sự trống (0 dòng), wait_for(state="visible") KHÔNG BAO GIỜ thấy dòng nào — timeout sau
        # đúng 10s rồi ném PlaywrightTimeoutError, nên nhánh "row_count == 0" phía dưới KHÔNG BAO
        # GIỜ chạy tới được (dead code). Bọc try/except để timeout rơi xuống đúng nhánh đó, cho
        # ra thông báo rõ nghĩa thay vì lỗi generic mơ hồ.
        try:
            await rows.first.wait_for(state="visible", timeout=10000)
        except Exception:
            pass
        row_count = await rows.count()
        if row_count == 0:
            raise BrowserUserQueryError("Danh sách Hậu kiểm Face Authen không có dòng nào để xử lý.")
        query_result["row_count"] = row_count
        target_index = row_index if row_index >= 0 else row_count + row_index
        target_row = rows.nth(target_index)

        cells = target_row.locator(".ant-table-cell")
        cell_count = await cells.count()
        row_snapshot = [(await cells.nth(i).inner_text()).strip() for i in range(cell_count)]
        user_id_value = row_snapshot[2] if len(row_snapshot) > 2 else None
        id_number = row_snapshot[5] if len(row_snapshot) > 5 else None

        async def _verify_reviewed_row():
            """Sau khi hậu kiểm xong, lọc lại theo đúng verdict vừa chọn + tìm theo UserID để xác
            nhận hồ sơ (khớp "Số giấy tờ" — bảng này không có cột mã hồ sơ riêng, UserID có thể
            trùng nhiều hồ sơ nên khớp thêm Số giấy tờ) đã thật sự cập nhật đúng, không chỉ tin vào
            `.ant-notification-notice` — thêm 2026-08-14 theo yêu cầu người vận hành. Không raise
            nếu trục trặc khi verify (hành động hậu kiểm chính đã thành công rồi)."""
            filter_verdict = "Đạt" if action == "Accept" else "Không đạt"
            try:
                status_row = page.locator(".ant-form-item-row", has_text="Trạng thái Hậu kiểm").first
                await status_row.locator(".ant-select-selector").click(force=True)
                await page.wait_for_timeout(500)
                option = page.locator(
                    ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content",
                    has_text=filter_verdict,
                ).first
                await option.wait_for(state="visible", timeout=8000)
                await option.click(force=True)
                await page.wait_for_timeout(300)

                info_row = page.locator(".ant-form-item-row", has_text="Thông tin").first
                await info_row.locator("input[placeholder]").fill(str(user_id_value))

                await page.get_by_role("button", name="Tìm kiếm", exact=True).first.click(force=True)
                await page.wait_for_timeout(1500)

                verify_table = page.locator(".ant-table").first
                verify_rows = verify_table.locator("tbody tr.ant-table-row")
                v_row_count = await verify_rows.count()
                for i in range(v_row_count):
                    v_cells = verify_rows.nth(i).locator(".ant-table-cell")
                    v_cell_count = await v_cells.count()
                    v_snapshot = [
                        (await v_cells.nth(j).inner_text()).strip() for j in range(v_cell_count)
                    ]
                    if id_number and len(v_snapshot) > 5 and v_snapshot[5] == id_number:
                        return {
                            "filter": filter_verdict, "found": True, "row": v_snapshot,
                            "reviewer": v_snapshot[13] if len(v_snapshot) > 13 else None,
                            "reviewed_at": v_snapshot[12] if len(v_snapshot) > 12 else None,
                        }
                return {"filter": filter_verdict, "found": False, "row": None}
            except Exception as e:
                return {"filter": filter_verdict, "found": False, "row": None, "error": str(e)}

        await cells.nth(0).click(force=True)
        modal = page.locator(".ant-modal-content:visible").first
        await modal.wait_for(state="visible", timeout=10000)

        # Khối "Trạng thái hậu kiểm" (Đối tượng/Mô tả điền sẵn) render BẤT ĐỒNG BỘ sau khi modal
        # đã mở (gọi API riêng để lấy KYC/Face info) — bấm Accept trước khi khối này render xong
        # không submit gì cả, chỉ khiến modal tự vẽ thêm khối đó ra (modal vẫn mở, không lỗi rõ
        # ràng) — verify thật 2026-08-12 sau khi TC-16 fail lại, tái hiện bằng script rời cho
        # thấy modal "before click" thiếu hẳn khối này. Đợi khối này visible trước khi bấm Accept.
        await modal.get_by_text("Trạng thái hậu kiểm", exact=True).first.wait_for(
            state="visible", timeout=10000
        )
        await page.wait_for_timeout(300)

        try:
            async with page.expect_response(
                lambda r: "process-ticket-post-check" in r.url, timeout=15000
            ):
                await modal.get_by_text(action, exact=True).first.click(force=True)
        except PlaywrightTimeoutError:
            pass
        await page.wait_for_timeout(1000)

        if await page.locator(".ant-modal-content:visible").count() > 0:
            raise BrowserUserQueryError(
                f"Modal vẫn còn mở sau khi bấm '{action}' — có thể bị validate chặn."
            )

        error_notice = page.locator(".ant-notification-notice-error")
        if await error_notice.count() > 0:
            error_text = (await error_notice.first.inner_text()).strip()
            raise BrowserUserQueryError(f"Hậu kiểm Face Authen thất bại: {error_text}")

        notice = page.locator(".ant-notification-notice")
        message = (await notice.first.inner_text()).strip() if await notice.count() > 0 else ""

        post_verify = await _verify_reviewed_row()

        await _session.save_state()
        return {"action": action, "user_id": user_id_value,
                 "row": row_snapshot, "message": message, "query": query_result,
                 "post_verify": post_verify}

    try:
        async with browser_trace.traced_action(
            _session.context, name="userquery-review_face_authen_post_check",
            debug_path=Path(__file__).resolve().parent / "_debug_userquery_trace.zip",
        ):
            return await asyncio.wait_for(_do_review(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi hậu kiểm Face Authen — cửa sổ Chromium có thể "
            "đang bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
    except BrowserUserQueryError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(f"Lỗi khi hậu kiểm Face Authen qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()


def _money_to_int(text):
    digits = "".join(ch for ch in str(text) if ch.isdigit())
    return int(digits) if digits else None


async def verify_wallet_balance_vs_statement(user_id, info_type=DEFAULT_INFO_TYPE):
    """Tra cứu profile theo `user_id`, bấm vào link "Số dư Ví" (mở TAB MỚI "Sao kê tài khoản" với
    ?value=<userId>, khoảng ngày mặc định 1 tháng gần nhất) rồi đối chiếu: dòng giao dịch CUỐI CÙNG của
    sao kê (trang cuối, danh sách tăng dần theo thời gian) có Số dư bằng đúng Số dư Ví của profile và
    bằng closing_balance của API accountstatement/log. Verify sống 2026-10-13: user 250505000000976,
    Số dư Ví 223,459 = dòng cuối 223.459đ (05/10/2026) = closing_balance 223459.

    Trả {"user_id", "wallet_balance", "statement_url", "last_trans", "last_balance", "closing_balance",
    "total", "checks": [...]}."""
    await _session.ensure_ready()
    page = _session.page

    async def _do():
        await _ensure_logged_in(page)
        await _dismiss_stray_modal(page)
        await page.locator('[id="type"]').click(force=True)
        await page.wait_for_timeout(400)
        option = page.locator(
            ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content",
            has_text=info_type,
        ).first
        await option.wait_for(state="visible", timeout=10000)
        await option.click(force=True)
        await page.locator('[id="infoValue"]').fill(str(user_id))
        await page.get_by_role("button", name="Tìm kiếm", exact=True).click()
        await page.locator(".ant-descriptions-item-label", has_text="UserID").first.wait_for(state="visible", timeout=15000)
        link = page.locator(".ant-descriptions-item", has=page.locator(".ant-descriptions-item-label", has_text="Số dư Ví")
                            ).locator("a").first
        await link.wait_for(state="visible", timeout=15000)  # số dư tải bất đồng bộ, link chỉ hiện khi đã có số
        fields = await _read_all_description_fields(page)
        wallet_text = fields.get("Số dư Ví", "")
        wallet = _money_to_int(wallet_text)
        if wallet is None:
            raise BrowserUserQueryError(f"Không đọc được 'Số dư Ví' của user {user_id} (giá trị: {wallet_text!r})")

        captured = []

        async def _on_resp(r):
            if "accountstatement/log" in r.url and r.request.method == "GET":
                try:
                    captured.append(await r.json())
                except Exception:
                    pass

        def _on_resp_ref(r):
            asyncio.ensure_future(_on_resp(r))

        _session.context.on("response", _on_resp_ref)
        async with _session.context.expect_page(timeout=15000) as page_info:
            await link.click()
        stmt = await page_info.value
        try:
            await stmt.wait_for_load_state("domcontentloaded")
            await stmt.locator(".ant-table-tbody tr.ant-table-row").first.wait_for(timeout=20000)
            pagers = stmt.locator(".ant-pagination-item")
            if await pagers.count() > 1:
                before = len(captured)
                await pagers.last.click()
                for _ in range(40):
                    if len(captured) > before:
                        break
                    await stmt.wait_for_timeout(250)
                await stmt.wait_for_timeout(500)
            if not captured:
                raise BrowserUserQueryError("Không bắt được response accountstatement/log của trang Sao kê.")
            body = captured[-1]
            data = body.get("data") or {}
            logs = data.get("logs") or []
            if not logs:
                raise BrowserUserQueryError("Sao kê tài khoản không có giao dịch nào trong khoảng ngày mặc định — "
                                            "không đối chiếu được số dư cuối.")
            last = logs[-1]
            ui_rows = stmt.locator(".ant-table-tbody tr.ant-table-row")
            ui_last = " ".join((await ui_rows.last.inner_text()).split())
            last_balance = last.get("current_balance")
            closing = data.get("closing_balance")
            ui_ok = _money_to_int(ui_last.split()[-1]) == last_balance if ui_last else False
            url = stmt.url
        finally:
            _session.context.remove_listener("response", _on_resp_ref)
            await stmt.close()
        await _session.save_state()
        checks = [
            {"key": "open", "status": "pass" if "account-statement" in url and str(user_id) in url else "fail",
             "actual": f"Bấm Số dư Ví {wallet:,} mở tab Sao kê tài khoản: {url}"
                       if "account-statement" in url else f"❌ link không mở Sao kê tài khoản, URL: {url}"},
            {"key": "balance", "status": "pass" if last_balance == wallet else "fail",
             "actual": f"Giao dịch cuối {last.get('trans_id')} có số dư {last_balance:,} = Số dư Ví {wallet:,}"
                       if last_balance == wallet else
                       f"❌ giao dịch cuối {last.get('trans_id')} có số dư {last_balance:,} khác Số dư Ví {wallet:,}"},
            {"key": "closing", "status": "pass" if closing == wallet and ui_ok else "fail",
             "actual": f"closing_balance {closing:,} = Số dư Ví; dòng cuối trên bảng hiện \"{ui_last[-14:]}\""
                       if closing == wallet and ui_ok else
                       f"❌ closing_balance={closing}, dòng cuối trên bảng: \"{ui_last}\" (mong đợi số dư {wallet:,})"},
        ]
        return {"user_id": user_id, "wallet_balance": wallet, "statement_url": url, "last_trans": last.get("trans_id"),
                "last_balance": last_balance, "closing_balance": closing, "total": data.get("total"), "checks": checks}

    try:
        async with browser_trace.traced_action(
            _session.context, name="userquery-wallet_vs_statement",
            debug_path=Path(__file__).resolve().parent / "_debug_userquery_trace.zip",
        ):
            return await asyncio.wait_for(_do(), timeout=SEARCH_TIMEOUT_S)
    except BrowserUserQueryError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        kind = "Timeout" if isinstance(e, asyncio.TimeoutError) else "Lỗi"
        raise BrowserUserQueryError(f"{kind} khi đối chiếu số dư Ví với Sao kê tài khoản: {e!r}") from e
    finally:
        _session.schedule_idle_close()
