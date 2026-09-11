"""Browser automation cho regression test "TPE - Thông tin giao dịch" — điều khiển 1 cửa sổ
Chromium THẬT (headed) để tra cứu log giao dịch theo UserID trên CS Tool. Giống
browser_userquery.py: đây là hành động ĐỌC thuần, không có side effect.

Dùng CHUNG 1 browser Chromium với các module khác qua browser_shared_session.py (tab riêng
tên "tpe") — không tự launch Chromium/context riêng nữa."""

import asyncio
import os
import tempfile
from pathlib import Path

import openpyxl
import pdfplumber

import browser_shared_session as shared_session
import browser_trace

CS_ROOT_URL = os.getenv("CS_URL", "https://qc-support.zalopay.vn/ce/master/v4")
TPE_CS_URL = CS_ROOT_URL.rstrip("/") + "/ce_loopup/tpe"
LOGIN_WAIT_TIMEOUT_MS = 5 * 60 * 1000
SEARCH_TIMEOUT_S = 360

# "Loại thông tin" verify thật 2026-07-31 — dropdown thật có 9 option (nhiều hơn 4 InfoType
# ghi trong docs/features/tpe_transaction.md: TransID/UserID/AppUser/AppTransID/Phone number/
# RefTransID/Phone (Cổng)/Email (Cổng)/Description). Chọn theo TEXT "UserID" vì rõ nghĩa.
DEFAULT_INFO_TYPE = os.getenv("TPE_TEST_INFO_TYPE", "UserID")


class BrowserTpeError(Exception):
    pass


_session = shared_session.make_session("tpe")


async def _navigate_to_tpe(page):
    """Click qua menu thật từ trang gốc CS Tool tới TPE - Thông tin giao dịch. Verify sống
    2026-08-22: "Thông tin giao dịch" là 1 group cần expand trước, item con thật tên đúng
    "TPE - Thông tin giao dịch" (khớp y hệt title dùng ở MAIN_FEATURES trong app.py) — luôn
    exact=True, xem browser_recovery.py._navigate_to_money_recovery() cho lý do. Kiểm tra leaf đã
    hiển thị sẵn trước khi bấm group header — group có thể đã mở sẵn từ 1 lần gọi trước trong
    cùng tab/session (vd retry loop gọi lại hàm này), bấm lại group header lúc đó sẽ ĐÓNG group
    thay vì mở (không idempotent), khiến click leaf kế tiếp thất bại."""
    leaf = page.get_by_text("TPE - Thông tin giao dịch", exact=True).first
    if not await leaf.is_visible():
        await page.get_by_text("Thông tin giao dịch", exact=True).first.click(timeout=5000)
        await page.wait_for_timeout(500)
    await leaf.click(timeout=5000)


async def _ensure_logged_in(page):
    """Giống browser_userquery.py._ensure_logged_in() — điều hướng qua menu thật (xem
    _navigate_to_tpe()); sau login CÓ THỂ bị redirect về URL gốc CS Tool, nên poll + tự goto()
    lại trang gốc rồi click qua menu lần nữa thay vì chỉ chờ 1 lần.

    GAP ĐÃ BIẾT (2026-08-22): nhánh retry chưa verify sống được, xem
    browser_userquery.py._ensure_logged_in() cho chi tiết."""
    await page.goto(CS_ROOT_URL, wait_until="load")
    try:
        await _navigate_to_tpe(page)
        await page.get_by_role("button", name="Tìm kiếm", exact=True).wait_for(timeout=4000)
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
            await _navigate_to_tpe(page)
            await page.get_by_role("button", name="Tìm kiếm", exact=True).wait_for(timeout=20000)
            await _session.save_state()
            return
        except Exception:
            try:
                await page.goto(CS_ROOT_URL, wait_until="load", timeout=10000)
            except Exception:
                pass

    raise BrowserTpeError(
        "Không thấy màn hình TPE - Thông tin giao dịch sau khi chờ đăng nhập — kiểm tra lại "
        "thao tác đăng nhập trong cửa sổ vừa mở."
    )


async def search_transactions(user_id, info_type=DEFAULT_INFO_TYPE, search_value=None,
                               date_from=None, date_to=None, verify_ref_detail=False):
    """Mở/điều khiển cửa sổ thật, tra cứu log giao dịch theo `info_type` (mặc định UserID), trả
    về tổng số dòng kết quả + dữ liệu dòng đầu tiên.

    `search_value` (mặc định = `user_id` nếu không truyền): giá trị THẬT điền vào ô tra cứu —
    tách riêng khỏi `user_id` để hỗ trợ tra theo field KHÁC UserID (VD "TransID") mà vẫn verify
    được kết quả đúng thuộc `user_id` nào (đối chiếu cột UserID của dòng kết quả).

    `date_from`/`date_to` (tuỳ chọn, định dạng ISO "YYYY-MM-DD", truyền cả 2 hoặc không truyền
    gì): chọn khoảng thời gian filter TRƯỚC khi bấm 'Tìm kiếm'. Cần thiết cho các giao dịch mà
    filter thời gian mặc định của trang KHÔNG phủ đúng ngày giao dịch thật xảy ra — search sẽ ra
    "không tìm thấy giao dịch" dù `search_value` đúng nếu bỏ qua bước này (xem TC-06 trong
    TPE_TC_CONFIG, app.py — xác nhận 2026-09-11 cần filter đúng ngày giao dịch thật). CHƯA verify
    sống cách chọn ngày trên picker thật — xem ghi chú "CHƯA verify sống" ngay trong
    `_do_search()` bên dưới.

    `verify_ref_detail` (mặc định False, chỉ dùng cho TC-06 — xem TPE_TC_CONFIG): nếu True, sau
    khi có kết quả, bấm "Detail" ở cột RefTransID của dòng đầu tiên, đọc field "TransID" trong
    modal hiện ra, trả thêm về `detail_trans_id` (giá trị đọc được, `None` nếu không đọc được)
    để app.py đối chiếu với `search_value` (giao dịch tra bằng RefTransID=X thì TransID hiển thị
    trong Detail cũng phải = X, xác nhận 2026-09-11).

    Đính chính 2026-09-11, lần 2 (verify sống lần 1 trả về `detail_trans_id=None`; đính chính lần
    1 — đoán "1 <td> gộp label+value dạng Label: Value" — CŨNG SAI, xác nhận qua
    `outerHTML` thật của cả modal): modal thật LÀ antd Descriptions (`.ant-descriptions-bordered`
    trong `.ant-modal-content` > `.ant-modal-body`), nhưng KHÔNG có div bọc
    `.ant-descriptions-item-container` như `browser_userquery.py._read_all_description_fields()`
    giả định — mỗi field là 1 `<tr class="ant-descriptions-row">` chứa `<th
    class="ant-descriptions-item-label">` (label, chữ thường VD "transid") và `<td
    class="ant-descriptions-item-content">` (value) làm 2 Ô SIBLING ngay trong `<tr>` đó, không
    cần tìm container cha. Đọc bằng cách duyệt từng `tr.ant-descriptions-row`, lấy label/value
    trực tiếp từ 2 con của nó. Nút đóng modal thật là icon "X" (`.ant-modal-close`) — nút "OK" có
    tồn tại trong DOM nhưng bị ẩn (`style="display:none"`), click vào đó sẽ treo/lỗi, nên KHÔNG
    dùng `get_by_role("button", name="OK")` để đóng.

    "Loại thông tin" không có id ổn định trên DOM thật (antd sinh id tự động `rc_select_N`, đổi
    theo số Select đã mount trước đó trên trang) — click qua `.ant-form-item-row` chứa đúng
    label "Loại thông tin" rồi tìm `.ant-select-selector` bên trong, KHÔNG dùng id trực tiếp."""
    await _session.ensure_ready()
    page = _session.page
    if search_value is None:
        search_value = user_id

    async def _do_search():
        await _ensure_logged_in(page)

        row = page.locator(".ant-row.ant-form-item-row", has_text="Loại thông tin")
        await row.locator(".ant-select-selector").click(force=True)
        await page.wait_for_timeout(400)
        option = page.locator(
            ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content",
            has_text=info_type,
        ).first
        await option.wait_for(state="visible", timeout=10000)
        await option.click(force=True)
        await page.wait_for_timeout(200)

        if date_from and date_to:
            # CHƯA verify sống — giả định theo quy ước antd RangePicker chuẩn (label field
            # "Thời gian", xác nhận qua người vận hành 2026-09-11): click vào field "Thời gian"
            # để mở popup lịch, rồi bấm 2 lần vào cell có title="{date_from}"/"{date_to}" (title
            # antd luôn ở định dạng ISO YYYY-MM-DD dù text hiển thị theo locale khác — đây là
            # chỗ DUY NHẤT trong hàm này chưa được xác nhận qua chạy thật). Người vận hành xác
            # nhận đây là 1 ô range picker (từ ngày - đến ngày) cần bấm chọn ô ngày trên lịch,
            # KHÔNG gõ trực tiếp được vào input. Nếu locator/class thật khác giả định này, cần dò
            # lại DOM sống (xem skill automating-antd-apps) và sửa lại.
            time_row = page.locator(".ant-row.ant-form-item-row", has_text="Thời gian")
            await time_row.locator(".ant-picker").click(force=True)
            await page.wait_for_timeout(300)
            from_cell = page.locator(
                f'td.ant-picker-cell[title="{date_from}"] .ant-picker-cell-inner'
            ).first
            await from_cell.click(force=True)
            await page.wait_for_timeout(200)
            to_cell = page.locator(
                f'td.ant-picker-cell[title="{date_to}"] .ant-picker-cell-inner'
            ).first
            await to_cell.click(force=True)
            await page.wait_for_timeout(200)

        await page.locator('[id="infoValues"]').fill(str(search_value))
        await page.get_by_role("button", name="Tìm kiếm", exact=True).click()

        result_rows = page.locator(".ant-table-tbody tr.ant-table-row")
        try:
            await result_rows.first.wait_for(state="visible", timeout=15000)
        except Exception:
            raise BrowserTpeError(
                f"Không tìm thấy giao dịch nào cho {info_type}={search_value!r} — kiểm tra lại "
                "giá trị tra cứu hoặc khoảng thời gian filter mặc định."
            )
        await page.wait_for_timeout(500)

        total_rows = await result_rows.count()
        first_row_cells = await result_rows.first.locator("td").all_inner_texts()
        header_cells = await page.locator(".ant-table-thead th.ant-table-cell").all_inner_texts()

        detail_trans_id = None
        if verify_ref_detail:
            ref_col_index = next(
                (i for i, h in enumerate(header_cells) if "reftransid" in h.lower()), None,
            )
            if ref_col_index is not None:
                ref_cell = result_rows.first.locator("td").nth(ref_col_index)
                await ref_cell.get_by_text("Detail", exact=False).click(force=True)
                modal = page.locator(".ant-modal:visible")
                await modal.wait_for(state="visible", timeout=8000)
                await page.wait_for_timeout(300)
                # Modal là antd Descriptions — mỗi field là 1 <tr class="ant-descriptions-row">
                # chứa <th class="ant-descriptions-item-label"> (label) và
                # <td class="ant-descriptions-item-content"> (value) làm 2 ô sibling ngay trong
                # <tr> đó (verify sống 2026-09-11 lần 2, xem docstring hàm này).
                detail_rows = modal.locator("tr.ant-descriptions-row")
                detail_row_count = await detail_rows.count()
                for i in range(detail_row_count):
                    row = detail_rows.nth(i)
                    label_el = row.locator(".ant-descriptions-item-label")
                    if await label_el.count() == 0:
                        continue
                    label = (await label_el.inner_text()).strip()
                    if label.lower() == "transid":
                        detail_trans_id = (
                            await row.locator(".ant-descriptions-item-content").inner_text()
                        ).strip()
                        break
                # Nút "OK" tồn tại trong DOM nhưng bị ẩn (display:none) — dùng icon "X"
                # (.ant-modal-close), luôn hiển thị, để đóng modal.
                await modal.locator(".ant-modal-close").click()
                await page.wait_for_timeout(200)

        await _session.save_state()
        return {
            "user_id": user_id,
            "info_type": info_type,
            "search_value": search_value,
            "total_rows": total_rows,
            "headers": header_cells,
            "first_row": first_row_cells,
            "detail_trans_id": detail_trans_id,
        }

    try:
        async with browser_trace.traced_action(
            _session.context, name="tpe-search_transactions",
            debug_path=Path(__file__).resolve().parent / "_debug_tpe_trace.zip",
        ):
            return await asyncio.wait_for(_do_search(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_tpe.png"), full_page=True)
            (debug_dir / "_debug_tpe.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserTpeError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi tra cứu giao dịch — cửa sổ Chromium có thể "
            "đang bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
    except BrowserTpeError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_tpe.png"), full_page=True)
            (debug_dir / "_debug_tpe.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserTpeError(f"Lỗi khi tra cứu giao dịch qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()


async def _tpe_search_ui_data(page, user_id):
    """Shared inline search step for both export functions below — always searches by
    info_type="UserID" (export TCs don't need the info_type flexibility search_transactions()
    has), and returns the same shape of UI data (total_rows/headers/first_row) that
    search_transactions() extracts, so app.py's step-builders can reuse _tpe_find_cell() on it
    identically to how the lookup TCs already do."""
    await _ensure_logged_in(page)

    row = page.locator(".ant-row.ant-form-item-row", has_text="Loại thông tin")
    await row.locator(".ant-select-selector").click(force=True)
    await page.wait_for_timeout(400)
    option = page.locator(
        ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content",
        has_text="UserID",
    ).first
    await option.wait_for(state="visible", timeout=10000)
    await option.click(force=True)
    await page.wait_for_timeout(200)

    await page.locator('[id="infoValues"]').fill(str(user_id))
    await page.get_by_role("button", name="Tìm kiếm", exact=True).click()

    result_rows = page.locator(".ant-table-tbody tr.ant-table-row")
    try:
        await result_rows.first.wait_for(state="visible", timeout=15000)
    except Exception:
        raise BrowserTpeError(
            f"Không tìm thấy giao dịch nào cho UserID={user_id!r} — kiểm tra lại UserID hoặc "
            "khoảng thời gian filter mặc định."
        )
    # Chờ số dòng ỔN ĐỊNH thay vì chờ cố định 500ms — bảng có thể vẫn đang load thêm dòng (phân
    # trang/lazy-load) ngay sau khi dòng đầu hiện ra, khiến total_rows đọc quá sớm bị thiếu so
    # với dữ liệu đầy đủ mà file export (phía server, không bị giới hạn UI) trả về, gây lệch ở
    # bước verify_match (xác nhận 2026-09-11, TC-10/TC-11 — "loading hơi chậm"). Poll count() tối
    # đa 10 lần (~5s), dừng khi 2 lần đọc liên tiếp cho cùng kết quả.
    previous_count = -1
    for _ in range(10):
        await page.wait_for_timeout(500)
        current_count = await result_rows.count()
        if current_count == previous_count:
            break
        previous_count = current_count

    total_rows = await result_rows.count()
    first_row_cells = await result_rows.first.locator("td").all_inner_texts()
    header_cells = await page.locator(".ant-table-thead th.ant-table-cell").all_inner_texts()
    return total_rows, header_cells, first_row_cells


async def search_and_export_excel(user_id):
    """Tra cứu theo UserID (info_type cố định "UserID", xem _tpe_search_ui_data()), bấm 'Xuất
    Excel', tải file, đọc lại bằng openpyxl, trả về cả dữ liệu UI và dữ liệu file để app.py đối
    chiếu (_tpe_excel_export_steps()).

    Xác nhận sống 2026-09-11: nút "Xuất PDF"/"Xuất Excel" nằm cạnh nút "Tìm kiếm", có icon + chữ,
    bị DISABLE cho tới khi có kết quả search — click Excel tải file thật (khác PDF, xem
    search_and_export_pdf()). Locator ban đầu `get_by_role("button", name=..., exact=True)`
    TIMEOUT 30s (0 phần tử khớp) dù nút tồn tại — nghi do icon ảnh hưởng accessible name tính
    toán từ role, nên đổi sang `page.locator("button", has_text=...)` (khớp theo text content
    thật của button, không phụ thuộc accessible-name computation) + chờ tường minh nút chuyển
    sang enabled trước khi click, thay vì click ngay.

    Xác nhận sống thêm 2026-09-11: file export có thể có NHIỀU dòng hơn UI (không giới hạn theo
    trang) — trả về TOÀN BỘ `file_rows` (không chỉ dòng đầu) để app.py tự tìm đúng dòng khớp
    UserID thay vì giả định dòng đầu file = dòng đầu UI."""
    await _session.ensure_ready()
    page = _session.page

    async def _do_search_and_export():
        ui_total_rows, ui_headers, ui_first_row = await _tpe_search_ui_data(page, user_id)

        export_btn = page.locator("button", has_text="Xuất Excel").first
        await export_btn.wait_for(state="visible", timeout=15000)
        try:
            await page.wait_for_function(
                "(btn) => !btn.disabled", arg=await export_btn.element_handle(), timeout=15000,
            )
        except Exception:
            pass
        async with page.expect_download() as download_info:
            await export_btn.click(force=True)
        download = await download_info.value
        export_path = Path(tempfile.gettempdir()) / f"tpe_export_{os.getpid()}.xlsx"
        await download.save_as(str(export_path))
        export_file_size = export_path.stat().st_size

        wb = openpyxl.load_workbook(str(export_path))
        ws = wb.active
        file_headers = [str(c.value) if c.value is not None else "" for c in ws[1]]
        # Trả về TOÀN BỘ các dòng data (không chỉ dòng đầu) — verify sống 2026-09-11: file export
        # có thể có NHIỀU dòng hơn UI (không giới hạn theo trang như bảng UI), nên dòng đầu tiên
        # trong file KHÔNG chắc là cùng giao dịch với dòng đầu tiên trên UI. app.py cần tự tìm
        # đúng dòng khớp UserID thay vì giả định thẳng dòng đầu.
        file_rows = [
            [str(v) if v is not None else "" for v in row]
            for row in ws.iter_rows(min_row=2, values_only=True)
        ]

        await _session.save_state()
        return {
            "ui_total_rows": ui_total_rows, "ui_headers": ui_headers, "ui_first_row": ui_first_row,
            "file_total_rows": len(file_rows), "file_headers": file_headers,
            "file_rows": file_rows, "export_file_size": export_file_size,
        }

    try:
        async with browser_trace.traced_action(
            _session.context, name="tpe-search_and_export_excel",
            debug_path=Path(__file__).resolve().parent / "_debug_tpe_export_trace.zip",
        ):
            return await asyncio.wait_for(_do_search_and_export(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_tpe.png"), full_page=True)
            (debug_dir / "_debug_tpe.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserTpeError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi xuất Excel — cửa sổ Chromium có thể đang bị "
            "che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
    except BrowserTpeError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_tpe.png"), full_page=True)
            (debug_dir / "_debug_tpe.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserTpeError(f"Lỗi khi xuất Excel qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()


async def search_and_export_pdf(user_id):
    """Giống search_and_export_excel() nhưng bấm 'Xuất PDF', đọc lại bằng pdfplumber. Trích bảng
    thật qua `page.extract_table()`, BỎ 3 dòng đầu (header/text phụ — xác nhận sống 2026-09-11,
    xem ghi chú ngay dưới `_do_search_and_export()`'s phần đọc pdfplumber), trả về `file_rows`
    (list of list of str, đã qua str() từng cell) để app.py tự tìm đúng dòng khớp UserID
    (`_tpe_pdf_export_steps()`), giống hệt cách Excel đã làm — không còn chỉ dựa vào substring
    match trên toàn bộ text (dễ khớp nhầm với text phụ không thuộc về giao dịch đang verify). Vẫn
    trả thêm `file_text` (toàn bộ text các trang) làm fallback khi `extract_table()` không trích
    được bảng nào (`file_rows` rỗng, `file_total_rows=None`).

    Xác nhận sống 2026-09-11: KHÁC Excel — bấm "Xuất PDF" KHÔNG tải file trực tiếp, mà MỞ 1 TAB
    MỚI để preview PDF (thường là PDF viewer gốc của Chromium). Vì vậy KHÔNG dùng
    `page.expect_download()` được (không có download event nào xảy ra) — phải chờ tab mới mở
    (`context.expect_page()`), lấy URL của tab đó (chính là URL file PDF), rồi tải lại file bằng
    `context.request.get()` (dùng chung cookie/session đã đăng nhập) để có bytes thật ghi ra file
    tạm cho pdfplumber đọc. Cùng lý do đổi locator nút như `search_and_export_excel()` — xem
    docstring hàm đó."""
    await _session.ensure_ready()
    page = _session.page

    async def _do_search_and_export():
        ui_total_rows, ui_headers, ui_first_row = await _tpe_search_ui_data(page, user_id)

        export_btn = page.locator("button", has_text="Xuất PDF").first
        await export_btn.wait_for(state="visible", timeout=15000)
        try:
            await page.wait_for_function(
                "(btn) => !btn.disabled", arg=await export_btn.element_handle(), timeout=15000,
            )
        except Exception:
            pass
        async with _session.context.expect_page() as new_page_info:
            await export_btn.click(force=True)
        preview_page = await new_page_info.value
        await preview_page.wait_for_load_state("load", timeout=15000)
        pdf_url = preview_page.url
        # PDF có thể vẫn đang được server sinh ra khi tab vừa "load" xong (URL đã có nhưng nội
        # dung file chưa sẵn sàng) — thử lại vài lần nếu response chưa phải PDF thật (magic bytes
        # "%PDF") thay vì tin ngay lần fetch đầu (xác nhận 2026-09-11, "loading hơi chậm").
        pdf_bytes = b""
        for _ in range(5):
            response = await _session.context.request.get(pdf_url)
            pdf_bytes = await response.body()
            if pdf_bytes.startswith(b"%PDF"):
                break
            await preview_page.wait_for_timeout(1000)
        await preview_page.close()

        export_path = Path(tempfile.gettempdir()) / f"tpe_export_{os.getpid()}.pdf"
        export_path.write_bytes(pdf_bytes)
        export_file_size = export_path.stat().st_size

        with pdfplumber.open(str(export_path)) as pdf:
            full_text = "\n".join(p.extract_text() or "" for p in pdf.pages)
            table = pdf.pages[0].extract_table() if pdf.pages else None
        # Xác nhận sống 2026-09-11 (người vận hành): 3 dòng đầu của bảng PDF là tiêu đề/text phụ
        # (VD chú thích các giá trị Trạng thái có thể có) — KHÔNG phải data thật, data thật bắt
        # đầu từ dòng thứ 4 (index 3, 0-indexed) trở đi. Dùng dòng đã bỏ qua header này để so
        # khớp theo TỪNG DÒNG (giống Excel) thay vì chỉ search substring trên toàn bộ text — an
        # toàn hơn vì text phụ ở 3 dòng đầu (VD liệt kê "Giao dịch thành công") có thể VÔ TÌNH
        # khớp search dù không thuộc về giao dịch đang verify.
        file_rows = (
            [[str(cell) if cell is not None else "" for cell in row] for row in table[3:]]
            if table and len(table) > 3 else []
        )
        file_total_rows = len(file_rows) if table else None

        await _session.save_state()
        return {
            "ui_total_rows": ui_total_rows, "ui_headers": ui_headers, "ui_first_row": ui_first_row,
            "file_total_rows": file_total_rows, "file_rows": file_rows, "file_text": full_text,
            "export_file_size": export_file_size,
        }

    try:
        async with browser_trace.traced_action(
            _session.context, name="tpe-search_and_export_pdf",
            debug_path=Path(__file__).resolve().parent / "_debug_tpe_export_trace.zip",
        ):
            return await asyncio.wait_for(_do_search_and_export(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_tpe.png"), full_page=True)
            (debug_dir / "_debug_tpe.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserTpeError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi xuất PDF — cửa sổ Chromium có thể đang bị "
            "che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
    except BrowserTpeError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_tpe.png"), full_page=True)
            (debug_dir / "_debug_tpe.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserTpeError(f"Lỗi khi xuất PDF qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()
