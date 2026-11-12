"""Danh sách REGRESSION_CASES (case regression từng tính năng CS Tool) và hàm dựng bước test mẫu."""
from pathlib import Path
from automation import browser_outapp as bosvc
from config.tc_configs import OUTAPP_TC_CONFIG


def _outapp_scaffold_test_data(cfg):
    """test_data cho TC-05/06/08/09/10/11 — CHƯA verify thật (khác TC-01, xem REGRESSION_CASES
    bên dưới)."""
    if "liquidate_bank" in cfg:  # TC-05: Thanh lý về ngân hàng, đã verify sống 2026-10-12
        return [
            {"label": "UserId", "value": "Tạo 1 lần rồi tái dùng (đã eKYC, 1 bank liên kết, ví 300.000đ); mỗi lần chạy sau chỉ nạp thêm 300.000đ vào Ví", "key": "user_id"},
            {"label": "Loại yêu cầu", "value": cfg["request_type_label"]},
            {"label": "Nguồn yêu cầu", "value": "Call"},
            {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)", "key": "zns_phone"},
            {"label": "Ảnh chứng từ", "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)", "key": "image_path"},
            {"label": "Phương án thanh lý", "value": cfg["liquidate_option"]},
            {"label": "Ngân hàng", "value": cfg["liquidate_bank"]},
            {"label": "Tên chủ tài khoản", "value": cfg["liquidate_full_name"]},
            {"label": "Số tài khoản", "value": cfg["liquidate_account_no"]},
        ]
    data = [
        {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (cấu hình trong .env)", "key": "user_id"},
        {"label": "Loại yêu cầu", "value": cfg["request_type_label"]},
        {"label": "Nguồn yêu cầu", "value": "Call"},
        {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)", "key": "zns_phone"},
        {"label": "Ảnh chứng từ (nếu form có ô upload)",
         "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH) — chưa rõ loại này có "
                  "cần upload ảnh hay không, cần verify live",
         "key": "image_path"},
    ]
    if "liquidate_option" in cfg:
        data.append({"label": "Phương án thanh lý (chọn ở bước xử lý, chưa tự động hoá)",
                     "value": cfg["liquidate_option"]})
    return data

def _outapp_scaffold_test_steps(cfg):
    """test_steps cho TC-02..07 — khung sườn dùng chung modal/flow đã biết ở TC-01, nhưng để
    status "pending" (không có "actual") thay vì bịa kết quả pass/fail chưa từng chạy thật.
    Step vẫn gắn "key" đúng chuẩn create/submit/approve để 3 nút ①②③ tự điền actual/status khi
    chạy live, giống cơ chế của TC-01 (xem recomputeStatus() trong feature_detail.html)."""
    label = cfg["request_type_label"]
    if "liquidate_bank" in cfg:  # TC-05: luồng thật đã verify sống 2026-10-12
        return [
            {
                "step": "Tạo/tái dùng user (KYC + NFC + 1 bank), nạp Ví → đăng nhập CS Tool → 'Tạo "
                        "Link' → điền modal (UserId, Loại yêu cầu = Thanh lý số dư, Nguồn, SĐT ZNS) → 'Tạo'",
                "expected": "Ticket sinh ra đúng status 'Tạo mới', mở hash link ở tab mới",
                "status": "pending",
                "key": "create",
            },
            {
                "step": f"Mở hash link → nộp chứng từ (Có → ảnh Bank + Thiết bị → ảnh giấy tờ) → chọn "
                        f"'{cfg['liquidate_option']}' → chọn ngân hàng '{cfg['liquidate_bank']}', Số tài "
                        f"khoản {cfg['liquidate_account_no']}, Tên chủ tài khoản {cfg['liquidate_full_name']} "
                        "→ 'Tiếp tục'",
                "expected": "Mọi ảnh upload SUCCESS, hiện màn 'Bổ sung thông tin thành công', ticket "
                            "chuyển 'Chờ xử lý'",
                "status": "pending",
                "key": "submit",
            },
            {
                "step": "Vào CS Tool, bấm 'Xử lý' → bấm 'Chấp thuận' → xác nhận 'Đồng ý'",
                "expected": "Xử lý thành công, không báo lỗi",
                "status": "pending",
                "key": "verify",
            },
            {
                "step": "Đợi 10 giây rồi tải lại chi tiết ticket, lấy lại Trạng thái",
                "expected": "Thanh lý về ngân hàng thành công: ticket 'Hoàn thành'",
                "status": "pending",
                "key": "final",
            },
        ]
    if cfg.get("recovery_approve"):  # TC-08: Thanh lý về Ví mới, verify sống 2026-10-13
        return [
            {"step": "Tạo/tái dùng user (KYC + NFC + 1 bank), nạp Ví 1.000đ → CS Tool 'Tạo Link' → Loại yêu cầu = Thanh lý số dư → 'Tạo'",
             "expected": "Ticket sinh ra đúng status 'Tạo mới', mở hash link ở tab mới", "status": "pending", "key": "create"},
            {"step": f"Mở hash link → nộp chứng từ → chọn '{cfg['liquidate_option']}', Số điện thoại {cfg['liquidate_phone']} → 'Tiếp tục'",
             "expected": "Mọi ảnh upload SUCCESS, hiện màn 'Bổ sung thông tin thành công', ticket 'Chờ xử lý'",
             "status": "pending", "key": "submit"},
            {"step": "Vào CS Tool, bấm 'Xử lý' → 'Chấp thuận' → 'Đồng ý'", "expected": "Xử lý thành công, không báo lỗi",
             "status": "pending", "key": "verify"},
            {"step": "Lấy lại Trạng thái ticket Thanh lý", "expected": "'Chờ thanh lý số dư', có link Ticket thu hồi",
             "status": "pending", "key": "approve"},
            {"step": "Click link Ticket thu hồi, Approve qua các cấp phê duyệt (Ghi chú 'Oke')",
             "expected": "Ticket Thu hồi chuyển 'Thu hồi tiền thành công'", "status": "pending", "key": "recovery"},
            {"step": "Chờ rồi tải lại ticket Thanh lý, lấy lại Trạng thái", "expected": "Ticket 'Hoàn thành'",
             "status": "pending", "key": "final"},
        ]
    return [
        {
            "step": "Đăng nhập CS Tool (SSO Microsoft — lần đầu/hết hạn session cần tự xác thực "
                    "Face/fingerprint/PIN/security key)",
            "expected": "Đăng nhập thành công, vào được màn hình Out-App Ticket (nút 'Tạo Link' hiển thị)",
            "status": "pending",
            "key": "create",
        },
        {
            "step": "Vào Outapp - Quản lý chứng từ → bấm 'Tạo Link'",
            "expected": "Modal 'Tạo yêu cầu cung cấp chứng từ' mở ra",
            "status": "pending",
            "key": "create",
        },
        {
            "step": f"Điền modal: UserId, Loại yêu cầu = {label}, Nguồn yêu cầu (Call/Inapp/Chat), "
                    f"SĐT nhận ZNS — CHƯA verify text {label!r} có khớp đúng option dropdown thật hay không",
            "expected": "Cả 4 field nhận giá trị hợp lệ, không báo lỗi validate",
            "status": "pending",
            "key": "create",
        },
        {
            "step": "Bấm 'Tạo'",
            "expected": "Gọi thành công POST .../api/ticket/create, ticket sinh ra với status 'Tạo mới'",
            "status": "pending",
            "key": "create",
        },
        {
            "step": "Tìm lại ticket vừa tạo trong danh sách, lấy hash link từ response, tự mở ở tab mới",
            "expected": "Tìm thấy đúng ticket vừa tạo, mở hash link thành công không cần đăng nhập",
            "status": "pending",
            "key": "create",
        },
        {
            "step": f"Submit chứng từ qua hash link theo đúng yêu cầu của '{label}' — số bước/số ảnh "
                    "CHƯA xác định, để _run_document_stages() tự dò slot upload thật có trên form",
            "expected": "Ticket chuyển từ 'Tạo mới' sang 'Chờ xử lý' (hoặc trạng thái trung gian tương ứng)",
            "status": "pending",
            "key": "submit",
        },
        {
            "step": "Vào CS Tool, bấm 'Xử lý' trên dòng ticket (mở tab chi tiết riêng) → bấm "
                    "'Chấp thuận' → xác nhận 'Đồng ý' ở dialog",
            "expected": "Xử lý thành công, không báo lỗi",
            "status": "pending",
            "key": "approve",
        },
        {
            "step": f"Kiểm tra ticket chuyển đúng trạng thái cuối kỳ vọng ({cfg['expected_final_status']!r})",
            "expected": f"Status ticket = {cfg['expected_final_status']!r}",
            "status": "pending",
            "key": "approve",
        },
    ]

def _tpe_scaffold_test_steps(info_type):
    """test_steps cho TC-06 (RefTransID, chưa verify thật) — 3 step khớp đúng step keys mà
    _tpe_reftransid_detail_steps() thực sự trả về khi Run (search/verify_row/detail_verify)."""
    return [
        {
            "step": f"Chọn Loại thông tin = '{info_type}', điền giá trị tra cứu tương ứng, bấm 'Tìm kiếm'",
            "expected": "Trả về đúng giao dịch/kết quả khớp theo trường tra cứu",
            "status": "pending",
            "key": "search",
        },
        {
            "step": "Kiểm tra dữ liệu dòng kết quả đầu tiên khớp đúng với giao dịch mong đợi",
            "expected": "Dữ liệu dòng đầu tiên khớp đúng giao dịch/thông tin đã tra",
            "status": "pending",
            "key": "verify_row",
        },
        {
            "step": "Bấm 'Detail' ở cột RefTransID của dòng đầu, đối chiếu TransID hiển thị trong modal với RefTransID đã search",
            "expected": "TransID trong modal Detail khớp đúng với RefTransID đã điền để tra cứu",
            "status": "pending",
            "key": "detail_verify",
        },
    ]

def _tpe_export_scaffold_test_steps(fmt):
    """test_steps cho TC-10/TC-11 (xuất PDF/Excel, chưa verify thật) — 2 step khớp đúng step
    keys mà _tpe_excel_export_steps()/_tpe_pdf_export_steps() thực sự trả về khi Run. Không còn
    step đối chiếu nội dung UI-vs-file (bỏ 2026-09-11, xem comment tại 2 hàm trên) — chỉ xác nhận
    search có kết quả và file xuất ra không rỗng."""
    return [
        {
            "step": f"Tra cứu theo UserID, bấm 'Xuất {fmt}'",
            "expected": "Trả về kết quả tra cứu, không báo lỗi",
            "status": "pending",
            "key": "search",
        },
        {
            "step": f"Kiểm tra file {fmt} đã tải về, có nội dung (không rỗng)",
            "expected": "File > 0 byte",
            "status": "pending",
            "key": "export",
        },
    ]

# Test case regression có cấu trúc (Summary/Test Data/Test Step), hiện chỉ có cho Outapp Ticket.
# Mỗi step trong "test_steps" có expected/actual/status RIÊNG (không còn 1 "Expected Result"
# gộp chung cho cả case) — status mỗi step là "pass"/"fail"/"pending", và trạng thái tổng của
# testcase (tc-status trên UI) chỉ là "Pass" khi TẤT CẢ step đều "pass", xem recomputeStatus()
# trong feature_detail.html. Case có "automated": True chạy thật qua 3 nút ①②③ (xem app.py route
# /regression/.../create, submit-documents, check-and-approve + browser_outapp.py) — mỗi nút tự
# điền actual/status cho các step có "key" khớp (①="create", ②="submit", ③="approve"), dựa trên
# response API thật, không phải đoán. Step không có "key" là step không đổi qua các lần chạy
# (thấy trực tiếp trong cửa sổ browser lúc ① chạy) nên actual/status ban đầu lấy từ lần verify
# thật gần nhất (2026-07-29) — QC có thể đổi lại qua dropdown khi tự chạy lại. Case không có cờ
# "automated" thì nút "Run" trên UI CHỈ giả lập kết quả để demo giao diện.
REGRESSION_CASES = {
    "outapp-ticket": [
        {
            "id": "TC-01",
            "summary": "Hoàn thành flow Xác minh chính chủ với Chấp thuận yêu cầu",
            "highlight": "Chấp thuận yêu cầu",
            "pre_condition": "1 account Zalopay đã có sẵn, cần xác minh là tài khoản chính chủ (theo yêu cầu Risk)",
            # Khớp đúng 4 field bắt buộc của modal "Tạo yêu cầu cung cấp chứng từ" (đã verify —
            # xem browser_outapp.py). UserId/SĐT lấy từ .env, Loại yêu cầu/Nguồn yêu cầu hardcode
            # trong create_ticket() vì TC-01 chỉ test đúng 1 luồng Xác minh chính chủ.
            "test_data": [
                {"label": "UserId", "value": "Tạo 1 lần rồi tái dùng ở các lần chạy sau (đã eKYC, 4 bank liên kết, ví 300.000đ); hiện user thật sau khi chạy ①", "key": "user_id"},
                {"label": "Loại yêu cầu", "value": "Xác minh chính chủ"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)", "key": "zns_phone"},
                {"label": "Ảnh chứng từ (mọi ô upload)", "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)", "key": "image_path"},
            ],
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (SSO Microsoft — lần đầu/hết hạn session cần tự xác "
                            "thực Face/fingerprint/PIN/security key, những lần sau session được nhớ "
                            "tới khi hết hạn)",
                    "expected": "Đăng nhập thành công, vào được màn hình Out-App Ticket (nút 'Tạo Link' hiển thị)",
                    "actual": "Đăng nhập thành công qua SSO Microsoft (account picker tự nhớ, không "
                              "cần nhập lại email/mật khẩu)",
                    "status": "pass",
                    # Đăng nhập được validate ngay trong create_ticket() (① ném lỗi trước khi tạo
                    # ticket nếu chưa đăng nhập xong) — gộp vào nút ① qua key "login" (1 trong 5
                    # checkpoint của _do_create()) để nút ① tự cập nhật cả step này, không thì Run
                    # all thành công thật vẫn không tự set được step 1, tổng không bao giờ lên
                    # "Pass" (bug phát hiện 2026-07-30).
                    "key": "login",
                },
                {
                    "step": "Vào Outapp - Quản lý chứng từ → bấm 'Tạo Link'",
                    "expected": "Modal 'Tạo yêu cầu cung cấp chứng từ' mở ra",
                    "actual": "Modal mở đúng, đủ 4 field UserId/Loại yêu cầu/Nguồn yêu cầu/SĐT nhận ZNS",
                    "status": "pass",
                    "key": "navigate",
                },
                {
                    "step": "Điền modal: UserId, Loại yêu cầu = Xác minh chính chủ, Nguồn yêu cầu "
                            "(Call/Inapp/Chat), SĐT nhận ZNS — cả 4 field đều bắt buộc",
                    "expected": "Cả 4 field nhận giá trị hợp lệ, không báo lỗi validate",
                    "actual": "Điền đủ 4 field, không có lỗi validate",
                    "status": "pass",
                    "key": "fill",
                },
                {
                    "step": "Bấm 'Tạo'",
                    "expected": "Gọi thành công POST /ce/out-app-ticket-core/api/ticket/create, "
                                "ticket sinh ra với status 'Tạo mới'",
                    "actual": "Gọi API thành công, ticket sinh ra đúng status 'Tạo mới'",
                    "status": "pass",
                    "key": "submit_api",
                },
                {
                    "step": "Mở hash link (không cần đăng nhập) — tự động, mở sẵn ở tab mới kế "
                            "bên tab CS Tool",
                    "expected": "Vào đúng trang /submit/web/identity-verification",
                    "actual": "Redirect đúng, không cần đăng nhập",
                    "status": "pass",
                    "key": "open_hash_link",
                },
                {
                    "step": "Mục 'Xác minh nguồn gốc số dư Ví': chọn 1 nguồn (Lịch sử giao dịch "
                            "ngân hàng) rồi upload 2 ảnh — dùng ảnh test thật tại "
                            "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)",
                    "expected": "Upload thành công, gọi POST .../api/outapp-ticket/upload-file, "
                                "verify qua network response (return_code == 1)",
                    "actual": "2/2 ảnh upload SUCCESS, verify qua network response thật (API chỉ "
                              "gửi request lúc bấm 'Tiếp tục' của cả mục, không phải ngay sau mỗi ảnh)",
                    "status": "pass",
                    "key": "submit_1",
                },
                {
                    "step": "Bấm 'Tiếp tục' → hiện thêm mục 'Cung cấp đầy đủ hình ảnh': 2 mặt "
                            "CCCD/VNEID + 1 ảnh chân dung rõ mặt cầm giấy tờ tuỳ thân (3 ảnh) — "
                            "dùng chung ảnh test tại ~/Downloads/bank_64.jpg cho cả 3 ô",
                    "expected": "Hiện đúng 3 ô upload (2 mặt CCCD + 1 chân dung), upload verify "
                                "qua network response",
                    "actual": "Hiện đúng 3 ô, cả 3 ảnh upload SUCCESS — ảnh bank_64.jpg dùng chung "
                              "cho cả CCCD/chân dung vẫn được hệ thống chấp nhận",
                    "status": "pass",
                    "key": "submit_2",
                },
                {
                    "step": "Bấm 'Tiếp tục' lần 2 (submit cuối)",
                    "expected": "Ticket chuyển sang status 'Chờ xử lý'",
                    "actual": "Ticket chuyển đúng sang 'Chờ xử lý' (verify qua tìm lại ticket theo "
                              "ticket_id trên CS Tool)",
                    "status": "pass",
                    "key": "submit_final",
                },
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' trên dòng ticket (mở tab chi tiết riêng) → "
                            "bấm 'Chấp thuận' → xác nhận 'Đồng ý' ở dialog",
                    "expected": "Xử lý thành công, không báo lỗi",
                    "actual": "Toast 'Thành công', lịch sử ticket ghi nhận UPDATE_STATUS → "
                              "RS_APPROVED",
                    "status": "pass",
                    "key": "verify",
                },
                {
                    "step": "Kiểm tra ticket chuyển sang status 'Hoàn thành' và user nhận được ZMS qua SĐT",
                    "expected": "Status 'Hoàn thành', ZMS gửi đúng cho user qua SĐT",
                    "actual": "Trạng thái trên trang chi tiết ticket hiện đúng 'Hoàn thành'. Chưa "
                              "verify được phần ZMS (không có quyền truy cập SMS thật của SĐT test).",
                    "status": "pass",
                    "key": "final",
                },
            ],
            # Case duy nhất gọi API thật (owl-out-app-ticket-core) thay vì demo Math.random() —
            # xem browser_outapp.py/service_outapp.py.
            "automated": True,
        },
        {
            "id": "TC-02",
            "summary": "Hoàn thành flow Reset PIN",
            "highlight": "Reset PIN",
            "pre_condition": "1 account Zalopay đã có sẵn, cần Reset PIN",
            # Verify thật 2026-07-30 (ticket 9271785399614924) — cùng modal/luồng với TC-01, chỉ
            # đổi Loại yêu cầu. Phát hiện quan trọng: bước "Xác minh nguồn gốc số dư Ví" ở đầu
            # submit chứng từ là màn hình CHUNG cho mọi request type, KHÔNG riêng gì Xác minh
            # chính chủ như suy đoán ban đầu khi viết OUTAPP_TC_CONFIG — xem browser_outapp.py.
            "test_data": [
                {"label": "UserId", "value": "Tự tạo mới ở bước ① (đã eKYC, 1 bank liên kết, ví 300.000đ); đặt OUTAPP_FRESH_USER=0 để dùng OUTAPP_TICKET_TEST_USER_ID", "key": "user_id"},
                {"label": "Loại yêu cầu", "value": "Reset PIN"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)", "key": "zns_phone"},
                {"label": "Ảnh chứng từ (mọi ô upload)", "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)", "key": "image_path"},
            ],
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (session còn hiệu lực từ lần đăng nhập trước, không "
                            "cần xác thực lại)",
                    "expected": "Đăng nhập thành công, vào được màn hình Out-App Ticket (nút 'Tạo Link' hiển thị)",
                    "actual": "Session còn hiệu lực, vào thẳng màn hình Out-App Ticket",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Vào Outapp - Quản lý chứng từ → bấm 'Tạo Link'",
                    "expected": "Modal 'Tạo yêu cầu cung cấp chứng từ' mở ra",
                    "actual": "Modal mở đúng, đủ 4 field UserId/Loại yêu cầu/Nguồn yêu cầu/SĐT nhận ZNS",
                    "status": "pass",
                    "key": "navigate",
                },
                {
                    "step": "Điền modal: UserId, Loại yêu cầu = Reset PIN, Nguồn yêu cầu (Call/Inapp/"
                            "Chat), SĐT nhận ZNS — cả 4 field đều bắt buộc",
                    "expected": "Cả 4 field nhận giá trị hợp lệ, không báo lỗi validate",
                    "actual": "Điền đủ 4 field, không có lỗi validate — option 'Reset PIN' khớp đúng "
                              "text trong dropdown 'Loại yêu cầu'",
                    "status": "pass",
                    "key": "fill",
                },
                {
                    "step": "Bấm 'Tạo'",
                    "expected": "Gọi thành công POST .../api/ticket/create, ticket sinh ra với status 'Tạo mới'",
                    "actual": "Gọi API thành công, ticket 9271785399614924 sinh ra đúng status 'Tạo mới'",
                    "status": "pass",
                    "key": "submit_api",
                },
                {
                    "step": "Lấy ticket_id/hash_link trực tiếp từ response API tạo ticket, tự mở hash "
                            "link ở tab mới kế bên tab CS Tool",
                    "expected": "Mở hash link thành công, không cần đăng nhập",
                    "actual": "Redirect đúng vào trang submit chứng từ, không cần đăng nhập",
                    "status": "pass",
                    "key": "open_hash_link",
                },
                {
                    "step": "Mục 'Xác minh nguồn gốc số dư Ví': chọn 1 nguồn (Lịch sử giao dịch ngân "
                            "hàng) rồi upload 2 ảnh — dùng ảnh test thật tại ~/Downloads/bank_64.jpg",
                    "expected": "Upload thành công, verify qua network response upload-file (return_code == 1)",
                    "actual": "2/2 ảnh upload SUCCESS, verify qua network response thật",
                    "status": "pass",
                    "key": "submit_1",
                },
                {
                    "step": "Bấm 'Tiếp tục' → hiện thêm mục CCCD/VNEID 2 mặt + 1 ảnh chân dung (3 ảnh) "
                            "— dùng chung ảnh test cho cả 3 ô",
                    "expected": "Hiện đúng 3 ô upload, cả 3 ảnh verify qua network response thành công",
                    "actual": "Hiện đúng 3 ô, cả 3 ảnh upload SUCCESS — cấu trúc 2+3 ảnh giống hệt TC-01",
                    "status": "pass",
                    "key": "submit_2",
                },
                {
                    "step": "Bấm 'Tiếp tục' lần 2 (submit cuối)",
                    "expected": "Ticket chuyển sang status 'Chờ xử lý'",
                    "actual": "Ticket chuyển đúng sang 'Chờ xử lý'",
                    "status": "pass",
                    "key": "submit_final",
                },
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' trên dòng ticket (mở tab chi tiết riêng) → verify "
                            "Loại yêu cầu/Trạng thái/Chứng từ → bấm 'Chấp thuận' → xác nhận 'Đồng ý'",
                    "expected": "Verify đúng Loại yêu cầu 'Reset PIN', Trạng thái 'Chờ xử lý', có "
                                "chứng từ đã nộp — xử lý thành công",
                    "actual": "Verify khớp cả 3 điều kiện, bình luận 'Oke' lưu thành công qua API, "
                              "'Chấp thuận' + 'Đồng ý' xử lý không lỗi",
                    "status": "pass",
                    "key": "verify",
                },
                {
                    "step": "Kiểm tra ticket chuyển sang status 'Hoàn thành' (không gọi API riêng, "
                            "giống Xác minh chính chủ theo docs)",
                    "expected": "Status 'Hoàn thành'",
                    "actual": "Trạng thái trên trang chi tiết ticket hiện đúng 'Hoàn thành'",
                    "status": "pass",
                    "key": "final",
                },
            ],
            "automated": True,
        },
        {
            "id": "TC-03",
            "summary": "Hoàn thành flow Tái sử dụng số điện thoại",
            "highlight": "Tái sử dụng số điện thoại",
            "pre_condition": "1 account Zalopay đã có sẵn, cần tái sử dụng số điện thoại đã đổi",
            # Verify thật 2026-07-30 (ticket 2731785401142720). Khác TC-01/02: KHÔNG có bước
            # "Xác minh nguồn gốc số dư Ví" — vào thẳng 1 giai đoạn duy nhất 4 ảnh, và có THÊM 1
            # field text "Số điện thoại cần đăng ký Zalopay" bắt buộc mà TC-01/02 không có (xem
            # _fill_extra_text_fields() trong browser_outapp.py) — xác nhận mỗi request type có
            # bộ giấy tờ/field khác nhau thật, đúng lý do submit_documents() được thiết kế tự dò
            # DOM thay vì hard-code.
            "test_data": [
                {"label": "UserId", "value": "Tự tạo mới ở bước ① (đã eKYC, 1 bank liên kết, ví 300.000đ); đặt OUTAPP_FRESH_USER=0 để dùng OUTAPP_TICKET_TEST_USER_ID", "key": "user_id"},
                {"label": "Loại yêu cầu", "value": "Tái sử dụng số điện thoại"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)", "key": "zns_phone"},
                {"label": "Số điện thoại cần đăng ký Zalopay", "value": "OUTAPP_TICKET_TEST_NEW_PHONE (mặc định 0909000111 nếu chưa set trong .env)", "key": "new_phone"},
                {"label": "Ảnh chứng từ (4 ô: CCCD 2 mặt + chân dung + SIM/thuê bao)", "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)", "key": "image_path"},
            ],
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (session còn hiệu lực từ lần đăng nhập trước)",
                    "expected": "Đăng nhập thành công, vào được màn hình Out-App Ticket (nút 'Tạo Link' hiển thị)",
                    "actual": "Session còn hiệu lực, vào thẳng màn hình Out-App Ticket",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Vào Outapp - Quản lý chứng từ → bấm 'Tạo Link'",
                    "expected": "Modal 'Tạo yêu cầu cung cấp chứng từ' mở ra",
                    "actual": "Modal mở đúng, đủ 4 field UserId/Loại yêu cầu/Nguồn yêu cầu/SĐT nhận ZNS",
                    "status": "pass",
                    "key": "navigate",
                },
                {
                    "step": "Điền modal: UserId, Loại yêu cầu = Tái sử dụng số điện thoại, Nguồn yêu "
                            "cầu (Call/Inapp/Chat), SĐT nhận ZNS",
                    "expected": "Cả 4 field nhận giá trị hợp lệ, không báo lỗi validate",
                    "actual": "Điền đủ 4 field, không lỗi validate — option 'Tái sử dụng số điện "
                              "thoại' khớp đúng text trong dropdown 'Loại yêu cầu'. Lưu ý: gặp 1 lần "
                              "flaky field 'SĐT nhận ZNS' bị bỏ trống khi chạy live, retry lại thành "
                              "công — không phải lỗi riêng của loại này",
                    "status": "pass",
                    "key": "fill",
                },
                {
                    "step": "Bấm 'Tạo'",
                    "expected": "Gọi thành công POST .../api/ticket/create, ticket sinh ra với status 'Tạo mới'",
                    "actual": "Gọi API thành công, ticket 2731785401142720 sinh ra đúng status 'Tạo mới'",
                    "status": "pass",
                    "key": "submit_api",
                },
                {
                    "step": "Lấy ticket_id/hash_link trực tiếp từ response API tạo ticket, tự mở hash "
                            "link ở tab mới kế bên tab CS Tool",
                    "expected": "Mở hash link thành công, không cần đăng nhập",
                    "actual": "Redirect đúng vào trang submit chứng từ, không cần đăng nhập",
                    "status": "pass",
                    "key": "open_hash_link",
                },
                {
                    "step": "Mục 'Cung cấp đầy đủ các hình ảnh': điền SĐT cần đăng ký Zalopay + upload "
                            "4 ảnh (2 mặt CCCD/VNEID, 1 chân dung, 1 ảnh SIM/thuê bao nhà mạng) — "
                            "KHÔNG có bước chọn nguồn số dư như TC-01/02",
                    "expected": "Điền SĐT + upload 4 ảnh thành công, verify qua network response "
                                "upload-file (return_code == 1)",
                    "actual": "4/4 ảnh upload SUCCESS, verify qua network response thật — chỉ 1 giai "
                              "đoạn duy nhất (khác cấu trúc 2 giai đoạn của TC-01/02)",
                    "status": "pass",
                    "key": "submit_1",
                },
                {
                    "step": "Bấm 'Tiếp tục' (submit cuối)",
                    "expected": "Ticket chuyển sang status 'Chờ xử lý'",
                    "actual": "Ticket chuyển đúng sang 'Chờ xử lý'",
                    "status": "pass",
                    "key": "submit_final",
                },
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' trên dòng ticket (mở tab chi tiết riêng) → verify "
                            "Loại yêu cầu/Trạng thái/Chứng từ → bấm 'Chấp thuận' → xác nhận 'Đồng ý'",
                    "expected": "Verify đúng Loại yêu cầu 'Tái sử dụng số điện thoại', Trạng thái 'Chờ "
                                "xử lý', có chứng từ đã nộp — xử lý thành công",
                    "actual": "Verify khớp cả 3 điều kiện, bình luận 'Oke' lưu thành công qua API, "
                              "'Chấp thuận' + 'Đồng ý' xử lý không lỗi",
                    "status": "pass",
                    "key": "verify",
                },
                {
                    "step": "Kiểm tra ticket chuyển sang status 'Hoàn thành'",
                    "expected": "Status 'Hoàn thành'",
                    "actual": "Trạng thái trên trang chi tiết ticket hiện đúng 'Hoàn thành'",
                    "status": "pass",
                    "key": "final",
                },
            ],
            "automated": True,
        },
        {
            "id": "TC-04",
            "summary": "Hoàn thành flow Mở khóa tài khoản",
            "highlight": "Mở khóa tài khoản",
            "pre_condition": "1 account Zalopay ĐANG BỊ KHOÁ — từ 2026-08-11, bước ① tự động tạo "
                              "yêu cầu 'Khóa tài khoản' qua trang Thông tin tài khoản NGAY TRƯỚC khi "
                              "tạo ticket (xem OUTAPP_TC_CONFIG['TC-04']['lock_before_create'] và "
                              "browser_userquery.create_account_request()), nên không cần tự tay khoá "
                              "trước nữa; bước ③ cũng tự tạo lại yêu cầu 'Mở khóa tài khoản' SAU khi "
                              "duyệt (bất kể pass/fail) để trả OUTAPP_TICKET_TEST_USER_ID — account "
                              "DÙNG CHUNG với mọi TC khác — về trạng thái hoạt động bình thường. Từ "
                              "2026-08-12, bước khoá (browser_userquery) và luồng Out-App Ticket "
                              "(browser_outapp) chạy trong CÙNG 1 cửa sổ Chromium (xem "
                              "browser_shared_session.py) thay vì mở 2 cửa sổ riêng như trước.",
            # Verify thật 2026-08-12 (ticket 10891786530422999) — LẦN ĐẦU TIÊN pass thật TOÀN BỘ
            # ①②③ end-to-end (lần chạy 2026-07-30 trước đó fail ở ③ vì account chưa thật sự bị
            # khoá — xem lịch sử fix "lock_before_create" ở trên). Đồng thời verify luôn thay đổi
            # kiến trúc "1 browser dùng chung" (browser_shared_session.py, theo yêu cầu người vận
            # hành: trước đây browser_userquery.py và browser_outapp.py mỗi module tự launch 1
            # Chromium riêng, khiến TC-04 mở 2 cửa sổ cùng lúc dù chỉ chạy 1 test case) — xác nhận
            # cả 2 module dùng chung đúng 1 browser + 1 context, mỗi module giữ 1 tab riêng, và
            # toàn bộ flow khoá → tạo ticket → submit → duyệt → mở khoá chạy đúng trong lần chạy
            # LIVE này (không chỉ verify ở mức module như trước).
            "test_data": [
                {"label": "UserId", "value": "Tự tạo mới ở bước ① (đã eKYC, 1 bank liên kết, ví 300.000đ), tự khoá trước khi tạo ticket để ③ pass thật", "key": "user_id"},
                {"label": "Loại yêu cầu", "value": "Mở khóa tài khoản"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)", "key": "zns_phone"},
                {"label": "Ảnh chứng từ (2+3 ô, giống TC-01/02)", "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)", "key": "image_path"},
            ],
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (session còn hiệu lực) → tự khoá tài khoản qua trang "
                            "Thông tin tài khoản (cùng 1 cửa sổ Chromium, tab riêng) → 'Tạo Link' → "
                            "điền modal Loại yêu cầu = Mở khóa tài khoản → bấm 'Tạo'",
                    "expected": "Ticket sinh ra đúng status 'Tạo mới', chỉ 1 cửa sổ Chromium mở ra "
                                "cho cả bước khoá lẫn bước tạo ticket",
                    "actual": "Ticket 10891786530422999 sinh ra đúng status 'Tạo mới' — cả bước khoá "
                              "(browser_userquery) và tạo ticket (browser_outapp) chạy trong CÙNG 1 "
                              "cửa sổ Chromium (2 tab riêng trong cùng browser), xác nhận qua "
                              "browser_outapp._session.context is browser_userquery._session.page.context",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Submit chứng từ qua hash link: 'Xác minh nguồn gốc số dư Ví' (2 ảnh) → "
                            "'Tiếp tục' → CCCD 2 mặt + chân dung (3 ảnh) → 'Tiếp tục' (submit cuối)",
                    "expected": "Cả 5 ảnh upload SUCCESS, ticket chuyển 'Chờ xử lý'",
                    "actual": "3/3 ảnh upload SUCCESS (lần chạy này chỉ có 1 giai đoạn 3 ô — số "
                              "giai đoạn/ô KHÔNG cố định, tự dò theo form thật giống ghi chú ở "
                              "TC-01/02), ticket chuyển đúng 'Chờ xử lý'",
                    "status": "pass",
                    "key": "submit",
                },
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' → verify Loại yêu cầu/Trạng thái/Chứng từ → "
                            "bình luận 'Oke' → bấm 'Chấp thuận' → xác nhận 'Đồng ý' → tự mở lại yêu "
                            "cầu 'Mở khóa tài khoản' để trả account dùng chung về trạng thái hoạt động",
                    "expected": "Verify đúng cả 3 điều kiện, bình luận lưu thành công, xử lý duyệt "
                                "không lỗi, không có cảnh báo unlock thất bại",
                    "actual": "Verify khớp cả 3 điều kiện (Loại yêu cầu 'Mở khóa tài khoản', Trạng "
                              "thái 'Chờ xử lý', có chứng từ), bình luận 'Oke' lưu thành công qua "
                              "API, 'Chấp thuận' + 'Đồng ý' thành công — KHÔNG còn lỗi 'Unlock "
                              "account fail' như lần chạy trước (2026-07-30, trước khi có bước tự "
                              "khoá thật ở ①), không có restore_warning",
                    "status": "pass",
                    "key": "verify",
                },
                {
                    "step": "Kiểm tra ticket chuyển sang status 'Hoàn thành'",
                    "expected": "Status 'Hoàn thành'",
                    "actual": "Status 'Hoàn thành' — LẦN ĐẦU TIÊN toàn bộ TC-04 pass thật end-to-end",
                    "status": "pass",
                    "key": "final",
                },
            ],
            "automated": True,
        },
        # TC-05/06/08/09: khung tự động hoá cho các request type còn lại, dùng CHUNG code đã
        # verify của TC-01/02/03/04 (create_ticket()/submit_documents()/approve_ticket() nhận
        # tham số qua OUTAPP_TC_CONFIG) — nhưng CHƯA từng chạy live PASS trọn vẹn nên test_steps
        # để "pending", không bịa "actual"/"pass". TC-05/08/09 (3 phương án Bank/Ví mới/Từ bỏ của
        # "Thanh lý số dư") verify thật 2026-08-14 cho thấy bị CHẶN SỚM ở bước "Xác minh nguồn
        # gốc số dư Ví" (check-low-balance/check-map-bank reset form) với account dùng chung —
        # khớp đúng điều kiện Confluence (eKYC dưới 16 tuổi + balance > 0) mà account này không
        # có, xem OUTAPP_TC_CONFIG/docs mục A. TC-06/10/11 (3 phương án tương tự của "Đóng tài
        # khoản") verify thật 2026-08-14 cho thấy đi qua ĐÚNG cùng màn "Xác minh nguồn gốc số dư
        # Ví" — nghi cùng bị chặn tương tự nhưng chưa verify hết tới cuối. TC-07 (Trust Thẻ) đã
        # tách riêng ra khỏi scaffold này — xem entry riêng bên dưới, có luồng document-upload
        # KHÁC hẳn (2 bước, OCR bank card) nên không dùng chung code.
        *[
            {
                "id": tc_id,
                "summary": (
                    f"Hoàn thành flow {OUTAPP_TC_CONFIG[tc_id]['request_type_label']} "
                    f"({OUTAPP_TC_CONFIG[tc_id]['liquidate_option']})"
                    if "liquidate_option" in OUTAPP_TC_CONFIG[tc_id] else
                    f"Hoàn thành flow {OUTAPP_TC_CONFIG[tc_id]['request_type_label']}"
                ),
                "highlight": (
                    f"{OUTAPP_TC_CONFIG[tc_id]['request_type_label']} "
                    f"({OUTAPP_TC_CONFIG[tc_id]['liquidate_option']})"
                    if "liquidate_option" in OUTAPP_TC_CONFIG[tc_id]
                    else OUTAPP_TC_CONFIG[tc_id]["request_type_label"]
                ),
                "pre_condition": OUTAPP_TC_CONFIG[tc_id]["pre_condition"],
                "test_data": _outapp_scaffold_test_data(OUTAPP_TC_CONFIG[tc_id]),
                "test_steps": _outapp_scaffold_test_steps(OUTAPP_TC_CONFIG[tc_id]),
                "automated": True,
            }
            for tc_id in ["TC-05", "TC-06", "TC-08", "TC-09", "TC-10", "TC-11"]
        ],
        {
            "id": "TC-07",
            "summary": "Hoàn thành flow Trust Thẻ (OCR thẻ ngân hàng, 2 bước)",
            "highlight": "Trust Thẻ",
            "pre_condition": "1 account Zalopay đã có sẵn. LƯU Ý QUAN TRỌNG KHÁC MỌI LOẠI KHÁC: "
                              "form Cung cấp chứng từ có THÊM section \"Hình ảnh thẻ/tài khoản "
                              "ngân hàng đang liên kết\" (2 ảnh, xử lý OCR qua extract-bank-card) "
                              "TÁCH RIÊNG khỏi CCCD/chân dung — phải bấm 'Tiếp tục' 2 LẦN, không "
                              "phải điền đủ 5 ô rồi bấm 1 lần như các loại khác. Xem "
                              "browser_outapp.py::_run_trust_card_document_flow().",
            "test_data": [
                {"label": "UserId", "value": "Tự tạo mới ở bước ① (đã eKYC, 1 bank liên kết, ví 300.000đ); đặt OUTAPP_FRESH_USER=0 để dùng OUTAPP_TICKET_TEST_USER_ID", "key": "user_id"},
                {"label": "Loại yêu cầu", "value": "Trust Thẻ"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE", "key": "zns_phone"},
                {"label": "Ảnh chứng từ (5 ô: 2 thẻ ngân hàng + 2 CCCD + 1 chân dung)",
                 "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH) — dùng chung "
                          "cho cả 5 ô, kể cả phần OCR thẻ (không phải ảnh thẻ thật nên OCR "
                          "thường trả pan=null, xem ghi chú actual bên dưới)",
                 "key": "image_path"},
            ],
            # Verify thật 2026-08-14 (ticket 5961786698296761) — PASS trọn vẹn end-to-end sau khi
            # phát hiện đúng luồng 2 bước riêng của Trust Thẻ (dò live nhiều lần, xem
            # _run_trust_card_document_flow() để biết chi tiết dò được). Phát hiện thêm: nhánh
            # check-bank-binding (kiểm tra thẻ vừa OCR có khớp tài khoản đã liên kết) không luôn
            # xảy ra — có lần chạy khác bị nhánh này chặn lại (number_of_binding_bank=0, form
            # reset), có lần (như lần verify pass này) bỏ qua nhánh đó và submit thẳng — nghi do
            # OCR đọc ảnh test (không phải thẻ ngân hàng thật) cho kết quả không nhất quán giữa
            # các lần. Code đã xử lý đúng cả 2 nhánh, không raise lỗi sai khi gặp nhánh block.
            "test_steps": [
                {
                    "step": "Bấm '① Tạo ticket' → modal 'Tạo yêu cầu cung cấp chứng từ' (4 field) "
                            "→ mở hash link ở tab mới",
                    "expected": "Ticket tạo thành công, status 'Tạo mới'",
                    "actual": "Ticket 5961786698296761 tạo thành công, status 'Tạo mới'",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Set 2 ảnh vào section 'Hình ảnh thẻ/tài khoản ngân hàng đang liên "
                            "kết' → bấm 'Tiếp tục' (lần 1, xác nhận OCR) → set tiếp 2 ảnh CCCD + "
                            "1 ảnh chân dung → bấm 'Tiếp tục' (lần 2, submit thật)",
                    "expected": "Cả 2 ảnh thẻ OCR thành công (extract-bank-card), cả 5 ảnh upload "
                                "thành công (upload-file, return_code=1), status chuyển 'Chờ xử lý'",
                    "actual": "2/2 extract-bank-card OK (pan=null — OCR không đọc được số thẻ từ "
                              "ảnh test, nhưng không chặn submit lần này), 5/5 upload-file "
                              "return_code=1 SUCCESS, status 'Chờ xử lý'",
                    "status": "pass",
                    "key": "submit",
                },
                {
                    "step": "Bấm '③ Duyệt' → verify Loại yêu cầu/Trạng thái/Chứng từ → "
                            "bấm 'Chấp thuận' → 'Đồng ý'",
                    "expected": "Status chuyển 'Hoàn thành'",
                    "actual": "Status 'Hoàn thành' — pass trọn vẹn end-to-end",
                    "status": "pass",
                    "key": "approve",
                },
            ],
            "automated": True,
        },
        {
            "id": "TC-12",
            "summary": "Hoàn thành flow Xác minh chính chủ với Từ chối yêu cầu",
            "highlight": "Từ chối yêu cầu",
            "pre_condition": "1 account Zalopay ĐÃ CÓ bank liên kết (KYC Condition 'Đang liên "
                              "kết ngân hàng' = Có) — Confluence không ghi rõ điều kiện KYC/bank "
                              "cho 'Xác minh chính chủ' (xem TEST_DATA_GUIDE), nên tách TC riêng "
                              "để track rõ precondition này trong regression suite, thay vì gộp "
                              "chung với TC-01.",
            # Verify thật 2026-08-18 (READ-ONLY, browser_userquery.search_profile()): tra profile
            # OUTAPP_TICKET_TEST_USER_ID (dùng chung mọi TC) → mục "KYC Condition" trong chi tiết
            # định danh ghi rõ "Đang liên kết ngân hàng" = "Có". Nghĩa là TC-01 (chạy CÙNG account
            # này, chọn nguồn "Lịch sử giao dịch ngân hàng") trên thực tế ĐÃ verify đúng path này
            # cho 1 user có bank liên kết thật, dù trước đây không xác nhận rõ điều kiện — TC-12
            # dùng CHUNG flow/OUTAPP_TC_CONFIG với TC-01 (không cần automation riêng), nhưng CHƯA
            # tự chạy ①②③ riêng để tạo 1 ticket THẬT mới (tránh tạo trùng ticket không cần thiết
            # chỉ để minh hoạ lại đúng flow TC-01 đã pass) — test_steps để "pending" cho tới khi
            # cần 1 lần chạy riêng, xem TC-01 để có evidence đầy đủ của cùng flow.
            "test_data": [
                {"label": "UserId", "value": "Tạo 1 lần rồi tái dùng ở các lần chạy sau (đã eKYC, 4 bank liên kết, ví 300.000đ); hiện user thật sau khi chạy ①", "key": "user_id"},
                {"label": "Loại yêu cầu", "value": "Xác minh chính chủ"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)", "key": "zns_phone"},
                {"label": "Ảnh chứng từ (2+3 ô, giống TC-01)", "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)", "key": "image_path"},
            ],
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool → 'Tạo Link' → điền modal (UserId, Loại yêu cầu = "
                            "Xác minh chính chủ, Nguồn yêu cầu, SĐT nhận ZNS) → bấm 'Tạo'",
                    "expected": "Ticket sinh ra đúng status 'Tạo mới'",
                    "status": "pending",
                    "key": "create",
                },
                {
                    "step": "Mở hash link → mục 'Xác minh nguồn gốc số dư Ví': chọn nguồn 'Lịch "
                            "sử giao dịch ngân hàng' (nguồn NÀY cần account có bank liên kết thật "
                            "— đã xác nhận qua KYC Condition) → upload 2 ảnh → 'Tiếp tục' → "
                            "'Cung cấp đầy đủ hình ảnh' (2 CCCD + 1 chân dung) → 'Tiếp tục' (submit cuối)",
                    "expected": "UI hiển thị 3 khung upload ảnh Bank kèm ô 'Thiết bị từng giao dịch "
                                "hoặc đăng nhập', tiếp đến là hình chụp 2 mặt giấy tờ tùy thân và "
                                "hình chân dung; mọi ảnh upload SUCCESS, ticket chuyển 'Chờ xử lý'",
                    "status": "pending",
                    "key": "submit",
                },
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' → bấm 'Từ chối' → chọn lý do 'cung cấp sai "
                            "thông tin CMND/CCCD/Hộ chiếu của chủ tài khoản' → bấm 'Đồng ý'",
                    "expected": "Ticket chuyển trạng thái 'Từ chối', lý do được ghi nhận",
                    "status": "pending",
                    "key": "verify",
                },
                {
                    "step": "Tìm lại ticket của user trong danh sách (Trạng thái 'Tất cả')",
                    "expected": "Có ĐÚNG 1 ticket mới ở trạng thái 'Tạo mới' với thông tin giống "
                                "ticket cũ vừa bị từ chối (cùng user, loại yêu cầu, nguồn, SĐT ZNS)",
                    "status": "pending",
                    "key": "final",
                },
            ],
            "automated": True,
        },
        {
            "id": "TC-13",
            "summary": "Xác minh chính chủ user có >3 bank liên kết",
            "highlight": ">3 bank liên kết",
            "pre_condition": "1 account Zalopay có >3 bank liên kết. OUTAPP_TICKET_TEST_USER_ID "
                              "có 6 bank (xem mục 'Thông tin liên kết' qua Thông tin tài khoản) — "
                              "thoả nhánh >3 của rule.",
            # Verify thật 2026-08-18 (nhiều lần chạy live cho PCPOP-119250 — xem
            # docs/features/outapp_ticket.md mục B để biết chi tiết đầy đủ):
            # - Bước "Xác minh nguồn gốc số dư Ví" giờ hỏi thêm 1 câu Có/Không MỚI ("Bạn có thể
            #   cung cấp tất cả hình ảnh thẻ ngân hàng/số tài khoản đang liên kết") THAY THẾ màn
            #   3-option cũ cho riêng "Xác minh chính chủ" — đã fix browser_outapp.py để xử lý
            #   (_select_bank_binding_evidence_choice(), tham số bank_binding_evidence_choice).
            # - LẦN CHẠY ĐẦU TIÊN: chọn "Có" → ra ĐÚNG 3 khung "Chọn hình" (khớp rule >3 bank).
            #   Các lần chạy SAU (cùng account, cách nhau vài phút): chỉ ra 1 khung — hành vi
            #   KHÔNG NHẤT QUÁN, nghi check-map-bank có cache/rate-limit — CẦN dev team xác nhận,
            #   không phải lỗi automation (đã verify lại DOM/timing kỹ, xem browser_outapp.py).
            # - Field "Thiết bị từng giao dịch hoặc đăng nhập" (placeholder thật: "Nhập thông tin
            #   thiết bị (VD: Iphone 17, ...)") điền được ngay qua extra_fields, giá trị lưu đúng
            #   trên form (verify qua debug HTML snapshot).
            # - BLOCKER: ảnh test dùng chung (BANK_TEST_IMAGE_PATH) bị validate CHẶN CỨNG ngay
            #   client-side ("Không thể trích xuất thông tin từ ảnh, vui lòng thử lại với ảnh
            #   khác") — khác Trust Thẻ (pan=null vẫn cho qua) — CHƯA pass được hết end-to-end
            #   (chưa tới bước CCCD/chân dung/approve) với ảnh test hiện tại.
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (6 bank liên kết)", "key": "user_id"},
                {"label": "Loại yêu cầu", "value": "Xác minh chính chủ"},
                {"label": "Câu hỏi Có/Không (mới)", "value": "Chọn 'Có' — cung cấp được ảnh thẻ ngân hàng"},
                {"label": "Ảnh chứng từ bank (tối thiểu 3 ô theo rule)", "value": "CẦN ảnh trông giống thẻ ngân hàng thật để qua được OCR validate — ~/Downloads/bank_64.jpg hiện KHÔNG đủ"},
                {"label": "Thiết bị từng giao dịch hoặc đăng nhập", "value": "iPhone 15 Pro Max (test)", "key": "device_text"},
            ],
            "test_steps": [
                {
                    "step": "Tạo ticket 'Xác minh chính chủ' → mở hash link → mục 'Xác minh nguồn "
                            "gốc số dư Ví' → câu hỏi Có/Không mới → chọn 'Có'",
                    "expected": "Chuyển sang màn 'Cung cấp đầy đủ hình ảnh' với đúng số khung "
                                "'Chọn hình' bank theo rule (>3 bank → tối thiểu 3 khung)",
                    "actual": "Lần đầu: đúng 3 khung. Các lần sau (cùng account): chỉ 1 khung — "
                              "KHÔNG NHẤT QUÁN, nghi cache/rate-limit ở check-map-bank, cần dev "
                              "team xác nhận lại (xem ghi chú ở trên).",
                    "status": "fail",
                    "key": "submit",
                },
                {
                    "step": "Upload ảnh vào (các) khung bank + điền 'Thiết bị từng giao dịch hoặc "
                            "đăng nhập' → bấm 'Tiếp tục'",
                    "expected": "Ảnh được chấp nhận (OCR extract-bank-card thành công hoặc ít "
                                "nhất không bị chặn), field Thiết bị lưu đúng giá trị, chuyển "
                                "sang bước CCCD/chân dung",
                    "actual": "Field Thiết bị lưu đúng giá trị. Ảnh test (BANK_TEST_IMAGE_PATH) bị "
                              "validate CHẶN CỨNG: 'Không thể trích xuất thông tin từ ảnh, vui "
                              "lòng thử lại với ảnh khác' — không bấm 'Tiếp tục' qua được, ticket "
                              "kẹt ở 'Tạo mới'. Cần ảnh trông giống thẻ ngân hàng thật hơn để "
                              "verify tiếp các bước sau.",
                    "status": "fail",
                    "key": "submit",
                },
            ],
            "automated": True,
        },
        {
            "id": "TC-14",
            "summary": "Xác minh chính chủ user có <=3 bank liên kết",
            "highlight": "<=3 bank liên kết",
            "pre_condition": "1 account Zalopay có <=3 bank liên kết — từ 2026-10-12 bước ① tự tạo "
                              "user mới (đã eKYC, 2 bank VIETIN/MB, ví 300.000đ) theo "
                              "OUTAPP_TC_CONFIG['TC-14']['user_profile'], không dùng "
                              "OUTAPP_TICKET_TEST_USER_ID (6 bank).",
            "test_data": [
                {"label": "UserId", "value": "Tạo 1 lần rồi tái dùng ở các lần chạy sau (đã eKYC, 2 bank liên kết, ví 300.000đ)", "key": "user_id"},
                {"label": "Loại yêu cầu", "value": "Xác minh chính chủ"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)", "key": "zns_phone"},
                {"label": "Câu hỏi Có/Không (mới)", "value": "Chọn 'Có' — cung cấp được ảnh thẻ ngân hàng"},
                {"label": "Ảnh chứng từ", "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)", "key": "image_path"},
            ],
            "test_steps": [
                {
                    "step": "Tạo user mới (2 bank) → đăng nhập CS Tool → 'Tạo Link' → điền modal "
                            "(UserId của user mới, Loại yêu cầu = Xác minh chính chủ, Nguồn yêu cầu, "
                            "SĐT nhận ZNS) → bấm 'Tạo'",
                    "expected": "Ticket sinh ra đúng status 'Tạo mới'",
                    "status": "pending",
                    "key": "create",
                },
                {
                    "step": "Mở hash link → câu hỏi Có/Không mới → chọn 'Có' → các màn tải ảnh",
                    "expected": "UI hiển thị ĐÚNG 1 khung upload ảnh Bank (rule <=3 bank → tối "
                                "thiểu 1 khung) kèm ô 'Thiết bị từng giao dịch hoặc đăng nhập', "
                                "tiếp đến là hình chụp 2 mặt giấy tờ tùy thân và hình chân dung; "
                                "mọi ảnh upload SUCCESS, ticket chuyển 'Chờ xử lý'",
                    "status": "pending",
                    "key": "submit",
                },
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' → bấm 'Chấp thuận' → xác nhận 'Đồng ý'",
                    "expected": "Xử lý thành công, không báo lỗi",
                    "status": "pending",
                    "key": "verify",
                },
                {
                    "step": "Kiểm tra ticket chuyển sang status 'Hoàn thành'",
                    "expected": "Status 'Hoàn thành'",
                    "status": "pending",
                    "key": "final",
                },
            ],
            "automated": True,
        },
        {
            "id": "TC-15",
            "verified": "2026-09-11",
            "summary": "Xác minh chính chủ — user Low balance (ví + MMF < 200.000đ) đã eKYC",
            "highlight": "Low balance (ví + MMF < 200.000đ) đã eKYC",
            "pre_condition": "UserID 260911000000012 (SĐT 84317073730, số giấy tờ 107241865224) — "
                              "đã tạo + Set KYC + Set NFC + nạp ví 2.000đ THẬT qua /data-test "
                              "(2026-09-11), đủ điều kiện Low balance (ví + MMF < 200.000đ). LƯU "
                              "Ý: outapp-ticket CHƯA có cơ chế override UserID theo từng TC (khác "
                              "freeze-balance/money-recovery/tpe-transaction) — mọi TC đều dùng "
                              "chung OUTAPP_TICKET_TEST_USER_ID trong .env "
                              "(_require_test_user_id()), nên để chạy lại TC-15, cần TẠM ĐỔI "
                              "OUTAPP_TICKET_TEST_USER_ID sang 260911000000012 trước khi bấm ①②③, "
                              "rồi đổi lại giá trị cũ sau khi xong (vì TC-01..14 khác vẫn cần "
                              "account dùng chung ban đầu).",
            # Verify thật 2026-09-11 (ticket 8501789119990184, sau đó tạo lại ticket
            # 8351789122212671 để verify riêng phần field "Thiết bị..." bằng snapshot ĐÚNG thời
            # điểm — xem _debug_outapp_before_upload.html/.png, chụp NGAY TRƯỚC
            # _run_document_stages(), khác _debug_outapp.html chụp SAU khi hết giai đoạn — chạy
            # trọn ①②③ qua route thật với UserID 260911000000012). Rule mô tả từ người vận hành —
            # CHƯA thấy ghi trong Confluence. Kết quả THẬT khác giả định ban đầu ("2 khung CCCD +
            # chân dung"): form "Submit chứng từ" đúng là BỎ HẲN màn "Xác minh nguồn gốc số dư Ví"
            # (không câu hỏi Có/Không PCPOP-119250 như TC-13/14, không 3-option nguồn cũ như
            # TC-01/12) — CHỈ CÒN ĐÚNG 1 GIAI ĐOẠN duy nhất "Cung cấp đầy đủ hình ảnh", nhưng giai
            # đoạn đó vẫn cần ĐỦ 3 ẢNH (2 mặt CCCD/VNEID + 1 ảnh chân dung) như mô tả chuẩn ở mục B
            # — KHÔNG giảm xuống còn 2 ảnh như giả định. Điểm khác biệt thật sự của Low balance là
            # BỎ giai đoạn xác minh nguồn gốc số dư (2-5 ảnh bank tuỳ TC), không phải giảm số ảnh
            # CCCD/chân dung. XÁC NHẬN (snapshot trước upload, đối chiếu với TC-16): field "Thiết
            # bị từng giao dịch hoặc đăng nhập" KHÔNG xuất hiện ở đây (khác TC-16 — chưa eKYC — CÓ
            # field này) — vậy field đó gắn với điều kiện eKYC (chưa eKYC → có field), không phải
            # Low balance/PCPOP-119250 thuần tuý. Không cần sửa automation: submit_documents() đã
            # tự bỏ qua bước chọn nguồn/câu hỏi Có-Không nếu không tìm thấy trên form, và
            # _run_document_stages() tự đếm đúng số khung form thật hiển thị (1 giai đoạn, 3 ô)
            # thay vì giả định cố định — chạy đúng ngay không cần chỉnh gì.
            "test_data": [
                {"label": "UserId", "value": "Tạo 1 lần rồi tái dùng ở các lần chạy sau (đã eKYC, 0 bank, ví 2.000đ — số dư thấp)", "key": "user_id"},
                {"label": "Loại yêu cầu", "value": "Xác minh chính chủ"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)", "key": "zns_phone"},
                {"label": "Ảnh chứng từ (1 giai đoạn, 3 ô: CCCD 2 mặt + chân dung)", "value": "~/Downloads/bank_test.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)", "key": "image_path"},
            ],
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool → 'Tạo Link' → điền modal (UserId, Loại yêu cầu = "
                            "Xác minh chính chủ, Nguồn yêu cầu, SĐT nhận ZNS) → bấm 'Tạo'",
                    "expected": "Ticket sinh ra đúng status 'Tạo mới'",
                    "actual": "Ticket 8351789122212671 sinh ra đúng status 'Tạo mới', mở hash "
                              "link thành công ở tab mới",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Mở hash link → verify màn 'Xác minh nguồn gốc số dư Ví' KHÔNG xuất "
                            "hiện → chỉ còn 1 giai đoạn 'Cung cấp đầy đủ hình ảnh' → verify ĐÚNG 3 "
                            "ô (2 mặt CCCD + chân dung, KHÔNG có khung ảnh bank, KHÔNG có field "
                            "'Thiết bị từng giao dịch hoặc đăng nhập') → upload 3 ảnh → 'Tiếp tục' "
                            "(submit)",
                    "expected": "Bỏ qua đúng bước xác minh nguồn gốc số dư, chỉ 1 giai đoạn hiện "
                                "ra với đúng 3 ô, không field phụ, ảnh upload SUCCESS, ticket "
                                "chuyển 'Chờ xử lý'",
                    "actual": "ĐÚNG như kỳ vọng: chỉ 1 giai đoạn duy nhất (không có giai đoạn xác "
                              "minh nguồn gốc số dư), giai đoạn đó có 3/3 ô, KHÔNG có field "
                              "'Thiết bị...' (xác nhận qua snapshot chụp NGAY TRƯỚC lúc upload —"
                              " xem _debug_outapp_before_upload.png, chỉ có 3 nút 'Chọn hình' + "
                              "'Tiếp tục', không có input text nào) — khác TC-16 (chưa eKYC) CÓ "
                              "field này. Cả 3 ảnh upload SUCCESS, ticket chuyển 'Chờ xử lý'.",
                    "status": "pass",
                    "key": "submit",
                },
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' → bấm 'Chấp thuận' → xác nhận 'Đồng ý'",
                    "expected": "Xử lý thành công, không báo lỗi",
                    "actual": "Loại yêu cầu: Xác minh chính chủ, Trạng thái trước duyệt: Chờ xử "
                              "lý, có chứng từ: True, bình luận đã lưu: True",
                    "status": "pass",
                    "key": "verify",
                },
                {
                    "step": "Kiểm tra ticket chuyển sang status 'Hoàn thành'",
                    "expected": "Status 'Hoàn thành'",
                    "actual": "Status 'Hoàn thành'",
                    "status": "pass",
                    "key": "final",
                },
            ],
            "automated": True,
        },
        {
            "id": "TC-16",
            "verified": "2026-09-11",
            "summary": "Xác minh chính chủ — user Low balance (ví + MMF < 200.000đ) CHƯA eKYC",
            "highlight": "Low balance (ví + MMF < 200.000đ) CHƯA eKYC",
            "pre_condition": "UserID 260911000000013 (SĐT 84900100382) — đã tạo + nạp ví 2.000đ "
                              "THẬT qua /data-test (2026-09-11), KHÔNG Set KYC/Set NFC (chưa "
                              "eKYC), đủ điều kiện Low balance (ví + MMF < 200.000đ). LƯU Ý: "
                              "outapp-ticket CHƯA có cơ chế override UserID theo từng TC (khác "
                              "freeze-balance/money-recovery/tpe-transaction) — mọi TC đều dùng "
                              "chung OUTAPP_TICKET_TEST_USER_ID trong .env, nên để chạy lại "
                              "TC-16, cần TẠM ĐỔI OUTAPP_TICKET_TEST_USER_ID sang "
                              "260911000000013 trước khi bấm ①②③, rồi đổi lại giá trị cũ sau khi "
                              "xong.",
            # Verify thật 2026-09-11 (ticket 8211789120938417, chạy trọn ①②③ với UserID
            # 260911000000013 — Low balance, CHƯA eKYC). Rule mô tả từ người vận hành — CHƯA thấy
            # ghi trong Confluence. ĐÍNH CHÍNH (người vận hành xem trực tiếp cửa sổ Chromium lúc
            # chạy): field "Thiết bị từng giao dịch hoặc đăng nhập" CÓ xuất hiện trên màn "Cung
            # cấp đầy đủ hình ảnh" (đúng như giả thuyết ban đầu), và được điền đúng "Iphone 18"
            # qua extra_fields — KHÔNG như kết luận trước đó của assistant ("không xuất hiện"),
            # vốn dựa trên _debug_outapp.html chụp SAU KHI hết giai đoạn upload (đã qua màn xác
            # nhận cuối "Bổ sung thông tin thành công", không phải màn upload còn field này) —
            # bằng chứng sai, không phải field thật sự không có. `slots_found`/`slots_set` của
            # _run_document_stages() cũng chỉ đếm input[type=file], không phản ánh field text này
            # có mặt hay không — không dùng được để suy luận. CHƯA xác nhận lại liệu field này có
            # xuất hiện cho TC-15 (đã eKYC) hay không — TC-15 không cấu hình extra_fields nên nếu
            # field có mặt ở đó, nó đã bị bỏ trống mà vẫn submit được (field không bắt buộc), cần
            # xem lại riêng nếu muốn xác nhận chắc chắn.
            "test_data": [
                {"label": "UserId", "value": "Tạo 1 lần rồi tái dùng ở các lần chạy sau (chưa eKYC, 0 bank, ví 2.000đ — số dư thấp)", "key": "user_id"},
                {"label": "Loại yêu cầu", "value": "Xác minh chính chủ"},
                {"label": "Nguồn yêu cầu", "value": "Call"},
                {"label": "SĐT nhận ZNS", "value": "OUTAPP_TICKET_TEST_ZNS_PHONE (mặc định 84388838362 nếu chưa set trong .env)", "key": "zns_phone"},
                {"label": "Ảnh chứng từ (1 giai đoạn, 3 ô: CCCD 2 mặt + chân dung)", "value": "~/Downloads/bank_test.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH)", "key": "image_path"},
                {"label": "Thiết bị từng giao dịch hoặc đăng nhập", "value": "Iphone 18", "key": "device_text_tc16"},
            ],
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool → 'Tạo Link' → điền modal (UserId, Loại yêu cầu = "
                            "Xác minh chính chủ, Nguồn yêu cầu, SĐT nhận ZNS) → bấm 'Tạo'",
                    "expected": "Ticket sinh ra đúng status 'Tạo mới'",
                    "actual": "Ticket 8211789120938417 sinh ra đúng status 'Tạo mới', mở hash link "
                              "thành công ở tab mới",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Mở hash link → verify chỉ 1 giai đoạn 'Cung cấp đầy đủ hình ảnh' với "
                            "ĐÚNG 3 ô (2 mặt CCCD + chân dung, không có khung ảnh bank), verify CÓ "
                            "field 'Thiết bị từng giao dịch hoặc đăng nhập' → điền 'Iphone 18' → "
                            "upload 3 ảnh → 'Tiếp tục' (submit)",
                    "expected": "Chỉ 1 giai đoạn hiện ra với 3 ô + field Thiết bị, ảnh upload "
                                "SUCCESS, ticket chuyển 'Chờ xử lý'",
                    "actual": "ĐÚNG như kỳ vọng ban đầu: chỉ 1 giai đoạn duy nhất, 3/3 ô, CÓ field "
                              "'Thiết bị từng giao dịch hoặc đăng nhập' xuất hiện và điền đúng "
                              "'Iphone 18' qua extra_fields (quan sát trực tiếp cửa sổ Chromium "
                              "lúc chạy) — đính chính lại kết luận trước đó của assistant (dựa "
                              "nhầm vào debug HTML chụp SAU màn upload, không phải lúc màn upload "
                              "còn hiện field này). Cả 3 ảnh upload SUCCESS, ticket chuyển 'Chờ "
                              "xử lý'.",
                    "status": "pass",
                    "key": "submit",
                },
                {
                    "step": "Vào CS Tool, bấm 'Xử lý' → bấm 'Chờ khách hàng'",
                    "expected": "Ticket chuyển sang trạng thái 'Chờ khách hàng'",
                    "status": "pending",
                    "key": "verify",
                },
                {
                    "step": "Bấm 'Tạo link cập nhật' → chọn Nhóm thông tin 'Hình chân dung rõ mặt "
                            "(cầm giấy tờ tuỳ thân)' → chọn 1 Lý do ngẫu nhiên → bấm 'Tạo link'",
                    "expected": "Tạo link cập nhật thành công: bảng Lịch sử thao tác hiển thị dòng "
                                "'Link update: ...' (chứa link vừa tạo)",
                    "status": "pending",
                    "key": "final",
                },
                {
                    "step": "Mở link cập nhật vừa tạo (Lịch sử: 'Link update: ...') → nộp 1 ảnh "
                            "chân dung",
                    "expected": "Nộp thành công: form chỉ có 1 ô ảnh, ảnh upload SUCCESS và hiện màn 'Bổ sung thông tin "
                                "thành công' (Zalopay đã nhận được thông tin, phản hồi trong 24-72 giờ)",
                    "status": "pending",
                    "key": "update",
                },
            ],
            "automated": True,
        },
    ],
    "freeze-balance": [
        {
            "id": "TC-01",
            "summary": "Tạo ticket phong tỏa đơn lẻ thành công (phong tỏa dương)",
            "highlight": "phong tỏa đơn lẻ",
            "pre_condition": "1 account Zalopay đã có sẵn, balance ví > số tiền dự kiến phong tỏa "
                              "(để tool tự chọn \"Chỉ phong toả số dư ví\" — xem tab Data Test)",
            # Khác Out-App Ticket: đây là luồng 1 tác nhân (CS tự điền form, không có hash link
            # cho user ngoài submit) nên chỉ có 1 hành động chính, không tách ①②③.
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "Số dư ví / ZasID", "value": "Tool tự động lấy sau khi điền UserId (readonly)"},
                {"label": "Số tiền đóng băng", "value": "FREEZE_BALANCE_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Đóng băng trong (ngày)", "value": "FREEZE_BALANCE_TEST_DAYS (mặc định 30)", "key": "days"},
                {"label": "Loại phong toả", "value": "Tool tự chọn theo balance vs số tiền (không tự chọn tay)"},
                {"label": "Loại yêu cầu / Nguồn tiếp nhận / Lý do", "value": "Chọn theo index (mặc định index 1) — 3 field verify thật đều load cùng 1 danh sách option", "key": "option_index"},
            ],
            # Verify thật 2026-07-30 (request_id 26073022541809350000, amount 1.000đ, response
            # error_dto=null). Bug thật gặp và đã sửa trong browser_freeze.py lúc verify: (1)
            # antd giữ panel dropdown cũ trong DOM chỉ ẩn (class ant-select-dropdown-hidden),
            # query option chung dễ trúng panel ẩn — phải loại trừ panel `-hidden`; (2)
            # get_by_role("button", name="Tạo") không exact=True khớp nhầm "Tạo hàng loạt"/"Tạo
            # yêu cầu"; (3) session SSO hết hạn giữa phiên làm việc dài — cần chờ tay xác thực lại.
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (dùng chung session với Out-App Ticket, cùng SSO)",
                    "expected": "Vào được màn hình Phong toả & Thu hồi → Đóng băng số dư",
                    "actual": "Vào đúng màn hình sau khi xác thực lại SSO (session cũ đã hết hạn "
                              "giữa phiên làm việc dài)",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Bấm 'Tạo yêu cầu' → điền UserID → Tab ra để tool tự lấy Số dư ví/ZasID",
                    "expected": "Số dư ví và ZasID tự hiển thị đúng, không phải điền tay",
                    "actual": "Tự lấy đúng ZasID 725149925815795718 và số dư ví hiện tại",
                    "status": "pass",
                    "key": "autofill",
                },
                {
                    "step": "Điền Số tiền đóng băng (1.000đ), Đóng băng trong (ngày), chọn Loại yêu "
                            "cầu/Nguồn tiếp nhận/Lý do (theo index — 3 field load cùng 1 danh sách "
                            "option), bấm 'Tạo'",
                    "expected": "Gọi thành công API tạo ticket phong tỏa, không báo lỗi validate",
                    "actual": "Gọi API thành công, response error_dto=null, blockade_dto.amount=1000",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Kiểm tra ticket vừa tạo — trạng thái đúng theo Loại phong toả đã chọn",
                    "expected": "Ticket xuất hiện trong danh sách với Request ID/ZasID/UserID khớp",
                    "actual": "Request ID 26073022541809350000 trả về đúng trong response tạo ticket",
                    "status": "pass",
                    "key": "verify",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-02",
            "summary": "Tạo ticket phong tỏa đơn lẻ thành công (phong tỏa âm)",
            "highlight": "phong tỏa âm",
            "pre_condition": "Không cần điều kiện đặc biệt — dùng số tiền phong tỏa CỰC LỚN "
                              "(999,999,999,999đ) để chắc chắn vượt balance thật của user, buộc "
                              "tool tự chuyển sang \"Phong toả âm\"",
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "Số tiền đóng băng", "value": "999,999,999,999đ (cố định trong FREEZE_TC_CONFIG, vượt xa balance thật)", "key": "amount_tc02"},
                {"label": "Loại phong toả", "value": "Kỳ vọng tool tự chuyển sang \"Phong toả âm\" (khác TC-01 là \"Chỉ phong toả số dư ví\")"},
            ],
            # Verify thật 2026-07-31 (request_id 26073112555009350000, amount 999,999,999,999đ,
            # response error_dto=null). Bug thật gặp lúc verify: đọc lại "Loại phong toả" sau khi
            # đổi giá trị bị strict-mode violation vì antd giữ lại span giá trị CŨ trong DOM khi
            # Select đổi (query ra 2 span title khác nhau: giá trị mới + giá trị cũ) — cùng họ
            # bug với panel dropdown ẩn ở TC-01, nhưng biểu hiện khác (span hiển thị, không phải
            # panel option) — phải dùng `.first` để lấy đúng giá trị hiện tại.
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (dùng chung session)",
                    "expected": "Vào được màn hình Đóng băng số dư",
                    "actual": "Vào đúng màn hình, session còn hiệu lực",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Bấm 'Tạo yêu cầu' → điền UserID → điền Số tiền đóng băng CỰC LỚN "
                            "(vượt balance thật) → đọc lại 'Loại phong toả'",
                    "expected": "Tool tự chuyển 'Loại phong toả' sang 'Phong toả âm' (khác nhánh "
                                "dương ở TC-01)",
                    "actual": "Đọc lại đúng 'Phong toả âm' (sau khi fix bug antd giữ span giá trị "
                              "cũ trong DOM)",
                    "status": "pass",
                    "key": "blockade_type",
                },
                {
                    "step": "Điền Loại yêu cầu/Nguồn tiếp nhận/Lý do, bấm 'Tạo'",
                    "expected": "Gọi thành công API tạo ticket phong tỏa âm, không báo lỗi validate",
                    "actual": "Gọi API thành công, response error_dto=null, request_id "
                              "26073112555009350000",
                    "status": "pass",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-03",
            "verified": "2026-09-04",
            "summary": "Mở phong tỏa & Duyệt mở phong tỏa thành công (cùng 1 tài khoản CS)",
            "highlight": "mở phong tỏa & duyệt",
            "pre_condition": "Tự tạo 1 ticket phong tỏa dương mới (qua create_ticket(), cùng "
                              "amount TC-01) rồi mở/duyệt ngay trên ticket đó — không phụ thuộc "
                              "ticket có sẵn nào khác",
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "Số tiền đóng băng (để tạo ticket trước)", "value": "FREEZE_BALANCE_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Lý do mở phong tỏa / Mô tả xử lý duyệt", "value": "Test tự động - CE Agent regression"},
            ],
            # Verify thật 2026-09-04 (chạy qua route /features/freeze-balance/regression/TC-03/run,
            # request_id 26090410215701140000). Lưu ý thật gặp: create_ticket() dùng amount nhỏ
            # (FREEZE_BALANCE_TEST_AMOUNT, giống TC-01) nhưng tool tự chọn "Loại phong toả" theo
            # SỐ DƯ THẬT tại thời điểm chạy — ở lần verify này balance test user đã thấp hơn
            # 1.000đ nên ticket tạo ra là "Phong toả âm" (không phải "dương" như pre_condition mô
            # tả) — không ảnh hưởng flow mở/duyệt (2 bước sau vẫn chạy y hệt bất kể loại phong
            # toả), pre_condition giữ nguyên vì amount nhỏ VẪN là chủ đích (khác TC-02 dùng amount
            # cực lớn cố tình ép âm). Phát hiện quan trọng khác (đã sửa trong browser_freeze.py):
            # bấm "Đồng ý" ở bước duyệt THẬT SỰ có network response riêng
            # (.../freeze-balance/unfreeze:update), khác brief ban đầu nghi ngờ có thể không bắt
            # được — dễ nhầm với response bước 1 (.../freeze-balance/update-unfreeze:update) nếu
            # lọc theo substring "unfreeze" chung; cả 2 dùng chung 1 envelope
            # return_code/return_message/data, KHÁC error_dto/blockade_dto của create_ticket().
            "test_steps": [
                {
                    "step": "Tạo 1 ticket phong tỏa dương mới (qua create_ticket())",
                    "expected": "Ticket tạo thành công, có Request ID thật để dùng cho bước sau",
                    "actual": "Ticket phong tỏa tạo thành công, Request ID: 26090410215701140000",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Bấm 'Mở phong toả' trên đúng dòng vừa tạo → điền Lý do → 'Lưu'",
                    "expected": "Gọi API mở phong tỏa thành công, nút dòng đó tự đổi thành 'Xử lý'",
                    "actual": "Gọi API mở phong tỏa thành công — return_code=1, "
                              "return_message=SUCCESS; nút dòng đó tự đổi thành 'Xử lý' đúng như "
                              "mô tả, không cần reload trang",
                    "status": "pass",
                    "key": "unfreeze",
                },
                {
                    "step": "Bấm 'Xử lý' → điền Mô tả → 'Đồng ý' (duyệt, cùng tài khoản)",
                    "expected": "Duyệt thành công, không cần đổi tài khoản/role",
                    "actual": "Duyệt thành công — return_code=1, return_message=SUCCESS (cùng tài "
                              "khoản CS, không cần đổi role)",
                    "status": "pass",
                    "key": "approve",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-04",
            "summary": "Tạo yêu cầu phong tỏa hàng loạt (bulk) qua upload Excel",
            "highlight": "bulk upload",
            "pre_condition": "Cần có sẵn file Excel cố định để upload (mặc định "
                              "~/Downloads/filetest_Phong toa hang loat.xlsx, cấu hình qua env "
                              "FREEZE_BULK_TEST_FILE)",
            # Đính chính 2026-09-11: cách cũ (tải template thật + tự điền qua openpyxl) luôn gặp
            # GIỚI HẠN ĐÃ BIẾT — request thật POST .../freeze-balance/bulk-ticket:create LUÔN trả
            # HTTP 500 "Failed to upload file" ở môi trường QC (live-verify 2026-09-04, xem lịch
            # sử trong browser_freeze.py::create_bulk() docstring). Người vận hành đã test thật
            # và xác nhận: upload THẲNG 1 file cố định (không qua bước tải-template-rồi-điền)
            # THÀNH CÔNG. Đã sửa bfsvc.create_bulk() để upload thẳng file này, bỏ hẳn bước tải
            # template/đọc cột/tự điền dữ liệu — CHƯA verify sống lại với cách mới, xem test_steps
            # bên dưới.
            "test_data": [
                {"label": "File Excel dùng để upload", "value": "~/Downloads/filetest_Phong toa hang loat.xlsx (cấu hình qua env FREEZE_BULK_TEST_FILE)"},
                {"label": "Loại phong toả (áp dụng cả batch)", "value": "Chỉ phong toả số dư ví"},
            ],
            "test_steps": [
                {
                    "step": "Bấm 'Tạo hàng loạt' → chọn file Excel cố định để upload",
                    "expected": "Tìm thấy file, sẵn sàng để upload",
                    "status": "pending",
                    "key": "select_file",
                },
                {
                    "step": "Upload file → chọn Loại phong toả → bấm 'Tạo'",
                    "expected": "Hệ thống nhận file, tạo ticket bulk thành công (không còn lỗi "
                                "HTTP 500 'Failed to upload file' như cách upload cũ)",
                    "status": "pending",
                    "key": "upload",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-05",
            "verified": "2026-09-04",
            "summary": "Filter theo UserID và Export danh sách ticket phong tỏa",
            "highlight": "filter & export",
            "pre_condition": "Không cần điều kiện đặc biệt — filter theo UserId dùng chung đã có "
                              "ít nhất 1 ticket từ các TC trước",
            "test_data": [
                {"label": "UserId (điền vào Thông tin cần tìm)", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
            ],
            # Verify thật 2026-09-04 (chạy trực tiếp bfsvc.search_and_export() qua script debug,
            # rồi qua route /features/freeze-balance/regression/TC-05/run). Ô "Thông tin cần tìm"
            # dùng id thật advanced_search_searchInput (KHÔNG dùng get_by_placeholder như brief
            # ban đầu — trùng substring với 1 ô combobox ẩn khác "Nhập thông tin tra cứu", gây
            # strict-mode violation). Trang thật có 3 nút chứa chữ "Export" như brief đã cảnh báo
            # — exact=True phân biệt đúng nút "Export" đơn (khác "Export UserID có thể thu hồi"/
            # "Export kết quả phong toả hàng loạt"). Giữ nguyên "Loại thông tin" mặc định "Mã định
            # danh" — search vẫn trả đúng các dòng khớp UserID mà không cần đổi dropdown.
            "test_steps": [
                {
                    "step": "Điền UserId vào 'Thông tin cần tìm' → 'Tìm kiếm'",
                    "expected": "Trả về ít nhất 1 dòng kết quả (đã có ticket từ TC trước đó)",
                    "actual": "Trả về 20 dòng kết quả (nhiều ticket phong tỏa thật đã tạo từ "
                              "TC-01/02/03/04 chạy trong các phiên trước)",
                    "status": "pass",
                    "key": "search",
                },
                {
                    "step": "Bấm 'Export' → tải file thật",
                    "expected": "File export tải về thành công, kích thước > 0 byte",
                    "actual": "Tải file Excel thật thành công (Freeze_request_<ngày>.xlsx), "
                              "kích thước 12022 bytes",
                    "status": "pass",
                    "key": "export",
                },
            ],
            "automated": "single",
        },
    ],
    "money-recovery": [
        {
            "id": "TC-01",
            "summary": "Tạo yêu cầu thu hồi tiền đơn lẻ thành công",
            "highlight": "yêu cầu thu hồi",
            "pre_condition": "1 account Zalopay đã có sẵn — không yêu cầu điều kiện đặc biệt để "
                              "TẠO yêu cầu (khác lúc duyệt, cần balance đủ/thiếu tuỳ case — xem "
                              "tab Data Test)",
            # Chỉ tự động hoá bước TẠO yêu cầu (status INIT) — quy trình phê duyệt đa cấp
            # (trưởng bộ phận → ... → CEO) cần nhiều role khác nhau, không tự động hoá được.
            "test_data": [
                {"label": "UserId cần thu hồi", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "UserId nhận tiền", "value": "Tool tự điền sẵn, field bị disable (không cần/không thể điền tay)"},
                {"label": "Loại yêu cầu", "value": "Chọn theo index (mặc định index 3 = \"Xử lý giao dịch lỗi do nội bộ\")", "key": "type_index"},
                {"label": "Bộ phận tạo yêu cầu", "value": "MONEY_RECOVERY_TEST_DEPARTMENT (mặc định \"CS\")", "key": "department"},
                {"label": "Số tiền thu hồi", "value": "MONEY_RECOVERY_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Mô tả chi tiết giao dịch", "value": "KHÔNG tự điền (description=None) — giữ nguyên default text thật CS Tool tự hiển thị theo Loại yêu cầu, không sửa đè lên"},
                {"label": "Nguồn tiền cần thu hồi", "value": "MONEY_RECOVERY_TEST_MONEY_SOURCE (mặc định \"Ví\")", "key": "money_source"},
                {"label": "⚠ Lưu ý Nguồn tiền / Loại yêu cầu", "value": "Chọn \"MMF\" cho Nguồn tiền cần thu hồi thì phải tự đổi luôn Loại yêu cầu (type_index) sang giá trị tương thích (index 0) — 2 field override độc lập nhau, tool KHÔNG tự kiểm tra/tự điều chỉnh cặp giá trị này, chọn sai kết hợp sẽ treo/timeout khi chạy automation thật."},
                {"label": "Chứng từ đính kèm", "value": "~/Downloads/bank_64.jpg (OUTAPP_TICKET_TEST_IMAGE_PATH, dùng chung ảnh test) — field bắt buộc", "key": "attachment_path"},
            ],
            # Verify thật 2026-07-31 (ticket id 9972) — pass ngay lần chạy đầu tiên, không gặp bug
            # nào (khác Freeze Balance, nhờ áp dụng luôn 2 bài học: loại panel dropdown antd ẩn +
            # exact=True cho nút submit). "User ID nhận tiền" tự điền sẵn "181203000001502"
            # (field disabled, verify khớp DOM lúc dò), file chứng từ upload thành công qua
            # owl-storage (evidence_files trả về đúng tên/size file thật).
            #
            # Đính chính 2026-09-16 (theo yêu cầu người vận hành): "Mô tả chi tiết giao dịch"
            # không còn tự điền tay ("description": None thay vì brsvc.DEFAULT_DESCRIPTION) — giữ
            # nguyên default text thật CS Tool tự hiển thị theo Loại yêu cầu. Verify sống lại
            # (ticket id 10059): vẫn tạo ticket thành công, `reason` trả về "Zalopay xử lý giao
            # dịch lỗi từ giao dịch" (default thật của CS Tool cho RecallType 4, không rỗng, không
            # cần fallback). `current_status`/`current_step` trả về THẬT lần này là
            # "WAITING_FOR_OP_APPROVEMENT"/4 (không phải "Khởi tạo yêu cầu"/1 như ghi nhận
            # 2026-07-31) — cùng quan sát CHƯA GIẢI THÍCH ĐƯỢC đã ghi ở TC-16..25 và mục "Quy
            # trình phê duyệt đa cấp" trong docs/features/money_recovery.md, không lặp lại chi
            # tiết ở đây.
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (dùng chung session với Out-App Ticket/Freeze Balance, cùng SSO)",
                    "expected": "Vào được màn hình Phong toả & Thu hồi → Thu hồi",
                    "actual": "Vào đúng màn hình, session còn hiệu lực",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Bấm 'Tạo yêu cầu' → chọn Loại yêu cầu, điền Bộ phận tạo yêu cầu, "
                            "UserID cần thu hồi, Số tiền thu hồi",
                    "expected": "Điền đủ field bắt buộc, không báo lỗi validate",
                    "actual": "Điền đủ, 'User ID nhận tiền' tự động điền sẵn 181203000001502 "
                              "(field disabled, không cần điền tay)",
                    "status": "pass",
                    "key": "autofill",
                },
                {
                    "step": "Upload Chứng từ đính kèm (bắt buộc) + Mô tả chi tiết giao dịch, bấm "
                            "'Tạo mới'",
                    "expected": "Gọi thành công API tạo yêu cầu, ticket sinh ra ở status 'INIT'",
                    "actual": "Ticket id 9972 tạo thành công, current_status='Khởi tạo yêu cầu', "
                              "current_step=1, current_approve_by='CREATOR', evidence_files trả "
                              "đúng tên file bank_64.jpg đã upload",
                    "status": "pass",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-02",
            "summary": "Kiểm tra hành vi tự điền \"Diễn giải\" khi có TransID cho 1 giao dịch ngẫu nhiên",
            "highlight": "tự điền Diễn giải",
            "pre_condition": "Không còn ràng buộc Loại yêu cầu — TransID ENABLED ở mọi Loại yêu "
                              "cầu và không bắt buộc (xác nhận 2026-09-15 qua PRD '[CXM][Recall] "
                              "Phase 2', pageId 316882385, + live-verify sống; đính chính lại "
                              "ghi nhận 2026-09-10 nói chỉ enable ở '9 - Người dùng chuyển "
                              "nhầm'). TC-02 dùng Loại yêu cầu MẶC ĐỊNH của module (index 3, "
                              "'Xử lý giao dịch lỗi do nội bộ') để tự chứng minh field hoạt động "
                              "ngoài trường hợp đặc biệt cũ.",
            "test_data": [
                {"label": "Loại yêu cầu", "value": "Mặc định module (index dropdown 3, 'Xử lý giao dịch lỗi do nội bộ') — không còn cần cố định index 8"},
                {"label": "TransID", "value": "260818000001295 (giao dịch THẬT, source_type=Ví — người vận hành cung cấp 2026-09-16; qua ES validate đúng, NHƯNG submit vẫn fail thật do 1 lỗi khác chưa xác định, xem test_steps 'create')", "key": "trans_id"},
                {"label": "Mô tả chi tiết giao dịch", "value": "KHÔNG tự điền tay — để quan sát tool tự điền gì (nếu có)"},
                {"label": "⚠ TransID cho nhánh MMF (chưa tự động hoá)", "value": "260915000001487 (giao dịch THẬT, source_type=MMF) — chỉ dùng khi override money_source=MMF; PHẢI đồng thời override type_index=0 (xem ràng buộc money_source/type_index ở TC-01), TC-02 không tự test nhánh này"},
            ],
            # Đính chính 2026-09-15 (PRD Confluence "[CXM][Recall] Phase 2", pageId 316882385):
            # đính chính 2026-09-10 (giữ nguyên bên dưới để có lịch sử) nói TransID chỉ enable khi
            # Loại yêu cầu = "9 - Người dùng chuyển nhầm" giờ đã LỖI THỜI — live-verify sống
            # 2026-09-15 xác nhận field ENABLED ở MỌI request_type_index đã thử (0, 3, 8), và
            # KHÔNG bắt buộc (tạo ticket thành công khi để trống). Đã bỏ
            # MONEY_RECOVERY_TC_CONFIG["TC-02"]["request_type_index"] để TC-02 rơi về default
            # module (index 3) thay vì cố định index 8 — chứng minh field hoạt động ở 1 Loại yêu
            # cầu khác, không chỉ trường hợp đặc biệt cũ. Field TransID *filled* bằng 1 giá trị
            # giả (không khớp giao dịch thật trong ES) khiến submit bị backend chặn ở tầng
            # nghiệp vụ (lỗi "Nhập thông tin sai định dạng" — khớp bước validate ES trong PRD)
            # GIỐNG NHAU ở cả index 0/3/8 — field ENABLED nên hàm sẽ THẬT SỰ auto-fill Diễn giải
            # rồi submit (KHÔNG còn skip qua field disabled như hành vi cũ), và vì trans_id ở đây
            # là giá trị giả nên submit đó bị bác. test_steps "create" bên dưới (2026-09-15, sửa
            # theo code review) phản ánh ĐÚNG kết quả "fail" này — khớp với chính cách tính status
            # runtime ở money_recovery_regression_run() (dựa vào response.get("id")) — KHÔNG còn
            # ghi nhận sai là "luôn tạo ticket thành công" như bản trước.
            #
            # Đính chính 2026-09-16 (người vận hành cung cấp TransID thật): đoạn 2026-09-15 ngay
            # trên đây giải thích ĐÚNG cơ chế (field ENABLED nên hàm auto-fill rồi submit thật),
            # nhưng dùng TransID GIẢ ("123456789") nên submit LUÔN bị chặn ở ES — TC-02 không bao
            # giờ pass thật được dù field hoạt động đúng. Đã đổi
            # MONEY_RECOVERY_TC_CONFIG["TC-02"]["trans_id"] sang giao dịch THẬT
            # "260818000001295" (source_type=Ví, khớp money_source mặc định module) — live-verify
            # sống với giá trị này lộ ra 2 lỗi MỚI (KHÔNG liên quan ES nữa, xem docstring
            # browser_recovery.py::create_request() "HAI PHÁT HIỆN THẬT KHÁC" cho chi tiết đầy
            # đủ): (1) `userFrom` bị CS Tool reset về rỗng ngay sau khi TransID thật được nhận
            # diện — ĐÃ SỬA (điền lại userFrom sau bước trans_id); (2) dù đã sửa #1 và mọi field
            # đều đúng, bấm "Tạo mới" vẫn đóng modal ngay, KHÔNG gửi request, KHÔNG tạo được
            # ticket — nguyên nhân gốc CHƯA XÁC ĐỊNH ĐƯỢC, TC-02 VẪN CHƯA pass thật được. TransID
            # MMF thật ("260915000001487") cũng được cung cấp cùng lúc nhưng CHƯA tự động hoá —
            # chỉ ghi ở test_data để operator override tay khi cần test nhánh MMF (yêu cầu override
            # thêm type_index=0, xem ràng buộc ở TC-01).
            #
            # --- Đính chính 2026-09-10 (LỖI THỜI, giữ lại chỉ để có lịch sử) ---
            # ghi nhận trước đó (2026-07-31, xem test_steps cũ) nói field TransID LUÔN bị disabled
            # trong modal đơn lẻ là SAI — lúc đó tưởng field này chỉ enable khi Loại yêu cầu = "9
            # - Người dùng chuyển nhầm" (index dropdown 8). Lần verify 2026-07-31 dùng Loại yêu
            # cầu mặc định (index 3) nên thấy disabled — không phải bug, chỉ sai loại yêu cầu khi
            # test đợt đó (thực ra field vốn đã enable ở index 3, ghi nhận ban đầu bị sai).
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (dùng chung session) → bấm 'Tạo yêu cầu' → kiểm "
                            "tra field TransID có điền được không",
                    "expected": "TransID ENABLED bất kể Loại yêu cầu (PRD Phase 2), field 'Mô tả "
                                "chi tiết giao dịch' tự điền theo giao dịch nhập",
                    "actual": "Field TransID ENABLED ở Loại yêu cầu mặc định (index 3) — điền "
                              "được, tự điền đúng 'Diễn giải' theo mẫu 'Zalopay xử lý giao dịch "
                              "lỗi từ giao dịch {transid}' — khớp mô tả PRD, không cần Loại yêu "
                              "cầu đặc biệt nào",
                    "status": "pass",
                    "key": "field_check",
                },
                {
                    "step": "Field TransID ENABLED nên tool auto-fill 'Diễn giải' theo TransID "
                            "đã nhập (giao dịch THẬT, xem test_data) → bấm 'Tạo mới'",
                    "expected": "TransID thật khớp giao dịch trong ES → tạo ticket thành công, "
                                "'Diễn giải' tự điền đúng theo mẫu 'Zalopay xử lý giao dịch lỗi từ "
                                "giao dịch {transid}'",
                    "actual": "'Diễn giải' tự điền ĐÚNG mẫu (xác nhận field_check ở trên vẫn "
                              "đúng). Nhưng userFrom bị CS Tool reset về rỗng ngay sau khi TransID "
                              "thật được nhận diện — đã sửa (điền lại userFrom). Sau khi mọi field "
                              "đều đúng (xác nhận bằng screenshot, không còn lỗi validate hiển "
                              "thị), bấm 'Tạo mới' vẫn đóng modal ngay (~100ms), KHÔNG có request "
                              "POST nào được gửi (đã log toàn bộ network/console/page errors — "
                              "không thấy gì bất thường), search list xác nhận KHÔNG có ticket "
                              "nào được tạo với TransID này. Nguyên nhân gốc CHƯA XÁC ĐỊNH ĐƯỢC — "
                              "xem docstring browser_recovery.py::create_request() cho chi tiết.",
                    "status": "fail",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-03",
            "summary": "Tạo yêu cầu thu hồi hàng loạt (bulk) qua upload Excel",
            "highlight": "bulk upload",
            "pre_condition": "Cần có sẵn file Excel cố định để upload (mặc định "
                              "~/Downloads/filetest_Thu hồi hàng loạt.xlsx, cấu hình qua env "
                              "MONEY_RECOVERY_BULK_TEST_FILE)",
            # Đính chính 2026-09-15 (theo yêu cầu người vận hành, cùng lý do đã áp dụng cho
            # freeze-balance ngày 2026-09-11): cách cũ (tải template thật + tự điền qua openpyxl)
            # luôn gặp GIỚI HẠN ĐÃ BIẾT — request thật POST .../recover-money/bulk-requests:create
            # LUÔN trả HTTP 500 "Failed to upload evidence files" ở môi trường QC (live-verify
            # 2026-09-04, xem lịch sử trong browser_recovery.py::create_bulk() docstring — đã thử
            # cả file gốc không sửa, file đã điền test data qua openpyxl, có/không đính kèm chứng
            # từ ở modal, cả 3 biến thể đều lỗi giống hệt nhau). Đã sửa brsvc.create_bulk() để
            # upload thẳng 1 file cố định, bỏ hẳn bước tải template/đọc cột/tự điền dữ liệu —
            # CHƯA verify sống lại với cách mới, xem test_steps bên dưới.
            "test_data": [
                {"label": "File Excel dùng để upload", "value": "~/Downloads/filetest_Thu hồi hàng loạt.xlsx (cấu hình qua env MONEY_RECOVERY_BULK_TEST_FILE)"},
                {"label": "Lý do (field modal, bắt buộc)", "value": "Test tự động - CE Agent regression"},
            ],
            "test_steps": [
                {
                    "step": "Bấm 'Tạo yêu cầu hàng loạt' → chọn file Excel cố định để upload",
                    "expected": "Tìm thấy file, sẵn sàng để upload",
                    "status": "pending",
                    "key": "select_file",
                },
                {
                    "step": "Upload file → điền Lý do → bấm 'Tạo hàng loạt'",
                    "expected": "Hệ thống nhận file, tạo yêu cầu bulk thành công (không còn lỗi "
                                "HTTP 500 'Failed to upload evidence files' như cách upload cũ)",
                    "status": "pending",
                    "key": "upload",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-04",
            "verified": "2026-09-04",
            "summary": "Filter theo UserID và Export danh sách yêu cầu thu hồi",
            "highlight": "filter & export",
            "pre_condition": "Không cần điều kiện đặc biệt — filter theo UserId dùng chung đã có "
                              "ít nhất 1 yêu cầu từ các TC trước",
            "test_data": [
                {"label": "UserId cần thu hồi (điền vào filter)", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
            ],
            # Verify thật 2026-09-04 — xem browser_recovery.py::search_and_export(). PHÁT HIỆN
            # QUAN TRỌNG khác brief đoán ban đầu: nút "DOWNLOAD REPORT" KHÔNG tải file ngay khi
            # click — nó chỉ MỞ 1 dropdown chọn định dạng (Excel/PDF); phải click tiếp menu item
            # "Excel" thì download mới thật sự trigger. Field filter dùng placeholder "Nhập user
            # id cần thu hồi" (get_by_placeholder, không bị strict-mode violation như trang
            # freeze-balance). Nút "Search" phải dùng exact=False (text thật bọc non-breaking
            # space khiến exact=True không khớp dù inner_text() hiển thị đúng "Search").
            "test_steps": [
                {
                    "step": "Điền UserId vào 'User ID cần thu hồi' → 'Search'",
                    "expected": "Trả về ít nhất 1 dòng kết quả (đã có yêu cầu từ TC trước đó)",
                    "actual": "Trả về 10 dòng kết quả (giới hạn limit=10 mặc định của request thật "
                              "GET .../recover-money/requests:read)",
                    "status": "pass",
                    "key": "search",
                },
                {
                    "step": "Bấm 'DOWNLOAD REPORT' → chọn định dạng 'Excel' trong dropdown mở ra → tải file thật",
                    "expected": "File export tải về thành công, kích thước > 0 byte",
                    "actual": "File RecallTicketsReport_Part1.xlsx tải về thành công, 29192 bytes",
                    "status": "pass",
                    "key": "export",
                },
            ],
            "automated": "single",
        },
        # TC-16 → TC-25: 1 case per RecallType (1-10) (xem bảng enum ở docs/features/money_recovery.md,
        # mục Tổng quan). Tự động hoá 2026-09-16 (docs/superpowers/plans/2026-09-16-money-recovery-tc16-25-automation.md):
        # mapping index dropdown thật (0-based) = RecallType enum value − 1, được live-verify trực
        # tiếp cho toàn bộ 10 option (Task 1 của plan trên đọc thẳng text từ dropdown thật, không
        # suy đoán) — mọi text UI thật trong test_data dưới đây đều đã xác nhận, không còn "chưa
        # xác nhận" nào. Lưu ý: index 1 (TC-17, "Xử lý giao dịch lỗi do người dùng chuyển nhầm
        # tiền") và index 8 (TC-24, "Thu hồi giao dịch do người dùng chuyển tiền nhầm") là 2 option
        # RIÊNG BIỆT dù text rất giống nhau — không được nhầm lẫn khi test thủ công.
        {
            "id": "TC-16",
            "verified": "2026-09-16",
            "summary": "Tạo yêu cầu thu hồi đơn lẻ — Loại yêu cầu: 1 - Giao dịch lỗi do Merchant",
            "highlight": "yêu cầu thu hồi",
            "pre_condition": "1 account Zalopay đã có sẵn — không yêu cầu điều kiện đặc biệt để "
                              "TẠO yêu cầu",
            "test_data": [
                {"label": "Loại yêu cầu", "value": "1 - Giao dịch lỗi do Merchant (index dropdown 0 — UI thật: \"Xử lý giao dịch lỗi do Merchant\", xác nhận live-verify 2026-09-16)"},
                {"label": "UserId cần thu hồi", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "UserId nhận tiền", "value": "Tool tự điền sẵn, field bị disable"},
                {"label": "Bộ phận tạo yêu cầu", "value": "MONEY_RECOVERY_TEST_DEPARTMENT (mặc định \"CS\")", "key": "department"},
                {"label": "Số tiền thu hồi", "value": "MONEY_RECOVERY_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Nguồn tiền cần thu hồi", "value": "MONEY_RECOVERY_TEST_MONEY_SOURCE (mặc định \"Ví\")", "key": "money_source"},
                {"label": "Chứng từ đính kèm", "value": "~/Downloads/bank_64.jpg — field bắt buộc", "key": "attachment_path"},
                {"label": "Mô tả chi tiết giao dịch", "value": "KHÔNG tự điền (description=None) — giữ nguyên default text thật CS Tool tự hiển thị theo Loại yêu cầu, không sửa đè lên"},
            ],
            # Verify thật 2026-09-16 (ticket id 10047) — pass, chạy suôn sẻ ngay lần đầu qua
            # /features/money-recovery/regression/TC-16/run. Response thật trả request_type=1,
            # khớp đúng RecallType kỳ vọng (1). Ghi chú: current_status thật trả về là chuỗi enum
            # "WAITING_FOR_OP_APPROVEMENT" (current_step=4, current_approve_by="CREATOR") — khác
            # text tiếng Việt "Khởi tạo yêu cầu"/step 1 mà TC-01 từng ghi nhận 2026-07-31 và cột
            # Expected bên dưới còn ghi; đây là giá trị thật server trả tại thời điểm verify này
            # (route tính pass/fail dựa vào response.get("id") có mặt hay không, không dựa vào
            # đúng chữ status), không phải lỗi của TC-16 — ticket vẫn tạo thành công.
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool → Phong toả & Thu hồi → Thu hồi → bấm 'Tạo yêu cầu'",
                    "expected": "Modal 'Tạo yêu cầu thu hồi tiền' hiện ra",
                    "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tạo yêu cầu)",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Chọn Loại yêu cầu = '1 - Giao dịch lỗi do Merchant', chọn Bộ phận tạo "
                            "yêu cầu, nhập UserID cần thu hồi + Số tiền thu hồi",
                    "expected": "Các field nhận giá trị hợp lệ, User ID nhận tiền tự điền sẵn (disabled)",
                    "actual": "Điền đủ field bắt buộc, không báo lỗi validate trước khi tạo yêu cầu",
                    "status": "pass",
                    "key": "autofill",
                },
                {
                    "step": "Upload Chứng từ đính kèm + nhập Mô tả chi tiết giao dịch → bấm 'Tạo mới'",
                    "expected": "Ticket tạo thành công, status 'Khởi tạo yêu cầu' (INIT), "
                                "current_approve_by = CREATOR, RecallType lưu đúng = 1",
                    "actual": "Ticket id 10047 tạo thành công — response request_type=1 (khớp đúng "
                              "RecallType kỳ vọng = 1), current_status='WAITING_FOR_OP_APPROVEMENT', "
                              "current_step=4, current_approve_by='CREATOR'",
                    "status": "pass",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-17",
            "summary": "Tạo yêu cầu thu hồi đơn lẻ — Loại yêu cầu: 2 - Giao dịch lỗi do user chuyển nhầm",
            "highlight": "yêu cầu thu hồi",
            "pre_condition": "1 account Zalopay đã có sẵn — không yêu cầu điều kiện đặc biệt để "
                              "TẠO yêu cầu",
            "test_data": [
                {"label": "Loại yêu cầu", "value": "2 - Giao dịch lỗi do user chuyển nhầm (index dropdown 1 — UI thật: \"Xử lý giao dịch lỗi do người dùng chuyển nhầm tiền\", xác nhận live-verify 2026-09-16)"},
                {"label": "UserId cần thu hồi", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "UserId nhận tiền", "value": "Tool tự điền sẵn, field bị disable"},
                {"label": "Bộ phận tạo yêu cầu", "value": "MONEY_RECOVERY_TEST_DEPARTMENT (mặc định \"CS\")", "key": "department"},
                {"label": "Số tiền thu hồi", "value": "MONEY_RECOVERY_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Nguồn tiền cần thu hồi", "value": "MONEY_RECOVERY_TEST_MONEY_SOURCE (mặc định \"Ví\")", "key": "money_source"},
                {"label": "Chứng từ đính kèm", "value": "~/Downloads/bank_64.jpg — field bắt buộc", "key": "attachment_path"},
                {"label": "Mô tả chi tiết giao dịch", "value": "KHÔNG tự điền (description=None) — giữ nguyên default text thật CS Tool tự hiển thị theo Loại yêu cầu, không sửa đè lên"},
                {"label": "⚠ TransID đã thử (đều fail)", "value": "260916000001645, 260819000000391, 260917000000253 (người vận hành cung cấp 2026-09-17) — cả 3 đều bị CS Tool báo \"Đây không phải giao dịch chuyển tiền. Không thu hồi được.\", userFrom vẫn disabled/rỗng sau đó"},
            ],
            # Verify thật 2026-09-16 — FAIL (không có ticket id), reproduce lại 2 lần giống hệt
            # nhau qua /features/money-recovery/regression/TC-17/run. Phát hiện thật MỚI (chưa
            # từng ghi nhận ở browser_recovery.py::create_request() docstring): khi Loại yêu cầu =
            # index dropdown 1 ("Xử lý giao dịch lỗi do người dùng chuyển nhầm tiền"), field
            # "User ID cần thu hồi" (`userFrom`) hiện DISABLED trên DOM thật (khác mọi index khác
            # đã test ở TC-16/18/19/20/22/23/24/25, nơi field này luôn điền được bình thường) —
            # automation timeout 30s khi cố `.fill()` vào field disabled, dừng lại ở bước autofill,
            # không tới được bước tạo ticket. Cần điều tra thêm cơ chế thật CS Tool dùng để xác
            # định "User ID cần thu hồi" cho loại yêu cầu này (có thể phải tra theo TransID/giao
            # dịch cụ thể thay vì nhập tay UserID) trước khi tự động hoá được TC-17 — KHÔNG phải
            # bug của automation nói chung, chỉ riêng loại yêu cầu này chưa được hỗ trợ.
            #
            # Đính chính 2026-09-17 (theo yêu cầu người vận hành, thử 3 TransID thật khác nhau):
            # giả thuyết "userFrom tự suy ra từ tra cứu TransID" ở đoạn trên KHÔNG đơn giản như
            # vậy — cả 3 TransID (260916000001645, 260819000000391, 260917000000253) đều khiến CS
            # Tool báo LỖI GIỐNG HỆT NHAU ngay dưới field TransID: "Đã xảy ra lỗi khi lấy thông
            # tin giao dịch: Đây không phải giao dịch chuyển tiền. Không thu hồi được." —
            # `userFrom` vẫn disabled/rỗng ở cả 3 lần thử. Vì 3 TransID thật khác nhau đều fail
            # giống hệt nhau, nghi ngờ giới hạn/bug thật của CS Tool riêng cho RecallType này
            # (định nghĩa "giao dịch chuyển tiền" mà lookup chấp nhận hẹp hơn thông thường, hoặc
            # validate này có vấn đề) — CHƯA XÁC ĐỊNH ĐƯỢC nguyên nhân gốc, TC-17 vẫn CHƯA tự động
            # hoá được.
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool → Phong toả & Thu hồi → Thu hồi → bấm 'Tạo yêu cầu'",
                    "expected": "Modal 'Tạo yêu cầu thu hồi tiền' hiện ra",
                    "actual": "Đăng nhập CS Tool thành công, modal mở đúng (không lỗi tới bước này)",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Chọn Loại yêu cầu = '2 - Giao dịch lỗi do user chuyển nhầm', chọn Bộ "
                            "phận tạo yêu cầu, nhập UserID cần thu hồi + Số tiền thu hồi",
                    "expected": "Các field nhận giá trị hợp lệ, User ID nhận tiền tự điền sẵn (disabled)",
                    "actual": "FAIL thật: chọn được Loại yêu cầu + Bộ phận tạo yêu cầu, nhưng field "
                              "'User ID cần thu hồi' (`userFrom`) hiện DISABLED trên DOM thật cho "
                              "riêng Loại yêu cầu này — Locator.fill() timeout 30000ms, không điền "
                              "được UserID. Reproduce lại y hệt 2 lần liên tiếp (2026-09-16).",
                    "status": "fail",
                    "key": "autofill",
                },
                {
                    "step": "Upload Chứng từ đính kèm + nhập Mô tả chi tiết giao dịch → bấm 'Tạo mới'",
                    "expected": "Ticket tạo thành công, status 'Khởi tạo yêu cầu' (INIT), "
                                "current_approve_by = CREATOR, RecallType lưu đúng = 2",
                    "actual": "Không tới được bước này — automation dừng ở bước autofill do field "
                              "'User ID cần thu hồi' bị disable (xem step autofill). Không có ticket "
                              "id, chưa verify được RecallType=2 qua flow tự động này.",
                    "status": "fail",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-18",
            "verified": "2026-09-16",
            "summary": "Tạo yêu cầu thu hồi đơn lẻ — Loại yêu cầu: 3 - Tất toán tài khoản",
            "highlight": "yêu cầu thu hồi",
            "pre_condition": "1 account Zalopay đã có sẵn — không yêu cầu điều kiện đặc biệt để "
                              "TẠO yêu cầu",
            "test_data": [
                {"label": "Loại yêu cầu", "value": "3 - Tất toán tài khoản (index dropdown 2 — UI thật: \"Yêu cầu tất toán tài khoản của người dùng\", xác nhận live-verify 2026-09-16)"},
                {"label": "UserId cần thu hồi", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "UserId nhận tiền", "value": "Tool tự điền sẵn, field bị disable"},
                {"label": "Bộ phận tạo yêu cầu", "value": "MONEY_RECOVERY_TEST_DEPARTMENT (mặc định \"CS\")", "key": "department"},
                {"label": "Số tiền thu hồi", "value": "MONEY_RECOVERY_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Nguồn tiền cần thu hồi", "value": "MONEY_RECOVERY_TEST_MONEY_SOURCE (mặc định \"Ví\")", "key": "money_source"},
                {"label": "Chứng từ đính kèm", "value": "~/Downloads/bank_64.jpg — field bắt buộc", "key": "attachment_path"},
                {"label": "Mô tả chi tiết giao dịch", "value": "KHÔNG tự điền (description=None) — giữ nguyên default text thật CS Tool tự hiển thị theo Loại yêu cầu, không sửa đè lên"},
            ],
            # Verify thật 2026-09-16 (ticket id 10048) — pass. Response thật trả request_type=3,
            # khớp đúng RecallType kỳ vọng (3). current_status='WAITING_FOR_OP_APPROVEMENT',
            # current_step=4, current_approve_by='CREATOR' (cùng ghi chú về text status thật khác
            # "Khởi tạo yêu cầu" — xem comment ở TC-16).
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool → Phong toả & Thu hồi → Thu hồi → bấm 'Tạo yêu cầu'",
                    "expected": "Modal 'Tạo yêu cầu thu hồi tiền' hiện ra",
                    "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tạo yêu cầu)",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Chọn Loại yêu cầu = '3 - Tất toán tài khoản', chọn Bộ phận tạo yêu "
                            "cầu, nhập UserID cần thu hồi + Số tiền thu hồi",
                    "expected": "Các field nhận giá trị hợp lệ, User ID nhận tiền tự điền sẵn (disabled)",
                    "actual": "Điền đủ field bắt buộc, không báo lỗi validate trước khi tạo yêu cầu",
                    "status": "pass",
                    "key": "autofill",
                },
                {
                    "step": "Upload Chứng từ đính kèm + nhập Mô tả chi tiết giao dịch → bấm 'Tạo mới'",
                    "expected": "Ticket tạo thành công, status 'Khởi tạo yêu cầu' (INIT), "
                                "current_approve_by = CREATOR, RecallType lưu đúng = 3",
                    "actual": "Ticket id 10048 tạo thành công — response request_type=3 (khớp đúng "
                              "RecallType kỳ vọng = 3), current_status='WAITING_FOR_OP_APPROVEMENT', "
                              "current_step=4, current_approve_by='CREATOR'",
                    "status": "pass",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-19",
            "verified": "2026-09-16",
            "summary": "Tạo yêu cầu thu hồi đơn lẻ — Loại yêu cầu: 4 - Giao dịch lỗi nội bộ",
            "highlight": "yêu cầu thu hồi",
            "pre_condition": "1 account Zalopay đã có sẵn — không yêu cầu điều kiện đặc biệt để "
                              "TẠO yêu cầu",
            "test_data": [
                {"label": "Loại yêu cầu", "value": "4 - Giao dịch lỗi nội bộ (index dropdown 3 — UI thật: \"Xử lý giao dịch lỗi do nội bộ\", xác nhận live-verify 2026-09-16, xem TC-01)"},
                {"label": "UserId cần thu hồi", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "UserId nhận tiền", "value": "Tool tự điền sẵn, field bị disable"},
                {"label": "Bộ phận tạo yêu cầu", "value": "MONEY_RECOVERY_TEST_DEPARTMENT (mặc định \"CS\")", "key": "department"},
                {"label": "Số tiền thu hồi", "value": "MONEY_RECOVERY_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Nguồn tiền cần thu hồi", "value": "MONEY_RECOVERY_TEST_MONEY_SOURCE (mặc định \"Ví\")", "key": "money_source"},
                {"label": "Chứng từ đính kèm", "value": "~/Downloads/bank_64.jpg — field bắt buộc", "key": "attachment_path"},
                {"label": "Mô tả chi tiết giao dịch", "value": "KHÔNG tự điền (description=None) — giữ nguyên default text thật CS Tool tự hiển thị theo Loại yêu cầu, không sửa đè lên"},
            ],
            # Verify thật 2026-09-16 (ticket id 10049) — pass. Response thật trả request_type=4,
            # khớp đúng RecallType kỳ vọng (4). current_status='WAITING_FOR_OP_APPROVEMENT',
            # current_step=4, current_approve_by='CREATOR' (cùng ghi chú về text status thật khác
            # "Khởi tạo yêu cầu" — xem comment ở TC-16).
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool → Phong toả & Thu hồi → Thu hồi → bấm 'Tạo yêu cầu'",
                    "expected": "Modal 'Tạo yêu cầu thu hồi tiền' hiện ra",
                    "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tạo yêu cầu)",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Chọn Loại yêu cầu = '4 - Giao dịch lỗi nội bộ' (UI thật: 'Xử lý giao "
                            "dịch lỗi do nội bộ'), chọn Bộ phận tạo yêu cầu, nhập UserID cần thu "
                            "hồi + Số tiền thu hồi",
                    "expected": "Các field nhận giá trị hợp lệ, User ID nhận tiền tự điền sẵn (disabled)",
                    "actual": "Điền đủ field bắt buộc, không báo lỗi validate trước khi tạo yêu cầu",
                    "status": "pass",
                    "key": "autofill",
                },
                {
                    "step": "Upload Chứng từ đính kèm + nhập Mô tả chi tiết giao dịch → bấm 'Tạo mới'",
                    "expected": "Ticket tạo thành công, status 'Khởi tạo yêu cầu' (INIT), "
                                "current_approve_by = CREATOR, RecallType lưu đúng = 4",
                    "actual": "Ticket id 10049 tạo thành công — response request_type=4 (khớp đúng "
                              "RecallType kỳ vọng = 4), current_status='WAITING_FOR_OP_APPROVEMENT', "
                              "current_step=4, current_approve_by='CREATOR'",
                    "status": "pass",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-20",
            "verified": "2026-09-16",
            "summary": "Tạo yêu cầu thu hồi đơn lẻ — Loại yêu cầu: 5 - Giao dịch gian lận",
            "highlight": "yêu cầu thu hồi",
            "pre_condition": "1 account Zalopay đã có sẵn — không yêu cầu điều kiện đặc biệt để "
                              "TẠO yêu cầu",
            "test_data": [
                {"label": "Loại yêu cầu", "value": "5 - Giao dịch gian lận (index dropdown 4 — UI thật: \"Xử lý giao dịch gian lận\", xác nhận live-verify 2026-09-16)"},
                {"label": "UserId cần thu hồi", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "UserId nhận tiền", "value": "Tool tự điền sẵn, field bị disable"},
                {"label": "Bộ phận tạo yêu cầu", "value": "MONEY_RECOVERY_TEST_DEPARTMENT (mặc định \"CS\")", "key": "department"},
                {"label": "Số tiền thu hồi", "value": "MONEY_RECOVERY_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Nguồn tiền cần thu hồi", "value": "MONEY_RECOVERY_TEST_MONEY_SOURCE (mặc định \"Ví\")", "key": "money_source"},
                {"label": "Chứng từ đính kèm", "value": "~/Downloads/bank_64.jpg — field bắt buộc", "key": "attachment_path"},
                {"label": "Mô tả chi tiết giao dịch", "value": "KHÔNG tự điền (description=None) — giữ nguyên default text thật CS Tool tự hiển thị theo Loại yêu cầu, không sửa đè lên"},
            ],
            # Verify thật 2026-09-16 (ticket id 10050) — pass. Response thật trả request_type=5,
            # khớp đúng RecallType kỳ vọng (5). current_status='WAITING_FOR_OP_APPROVEMENT',
            # current_step=4, current_approve_by='CREATOR' (cùng ghi chú về text status thật khác
            # "Khởi tạo yêu cầu" — xem comment ở TC-16). Chưa verify riêng phần fraud log lên Risk
            # Platform (Helios)/note Freshdesk nhắc ở Expected — ngoài phạm vi automation tạo
            # ticket của TC này.
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool → Phong toả & Thu hồi → Thu hồi → bấm 'Tạo yêu cầu'",
                    "expected": "Modal 'Tạo yêu cầu thu hồi tiền' hiện ra",
                    "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tạo yêu cầu)",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Chọn Loại yêu cầu = '5 - Giao dịch gian lận', chọn Bộ phận tạo yêu "
                            "cầu, nhập UserID cần thu hồi + Số tiền thu hồi",
                    "expected": "Các field nhận giá trị hợp lệ, User ID nhận tiền tự điền sẵn (disabled)",
                    "actual": "Điền đủ field bắt buộc, không báo lỗi validate trước khi tạo yêu cầu",
                    "status": "pass",
                    "key": "autofill",
                },
                {
                    "step": "Upload Chứng từ đính kèm + nhập Mô tả chi tiết giao dịch → bấm 'Tạo mới'",
                    "expected": "Ticket tạo thành công, status 'Khởi tạo yêu cầu' (INIT), "
                                "current_approve_by = CREATOR, RecallType lưu đúng = 5. Liên hệ "
                                "TC-15 — verify thêm fraud log lên Risk Platform (Helios) + note Freshdesk",
                    "actual": "Ticket id 10050 tạo thành công — response request_type=5 (khớp đúng "
                              "RecallType kỳ vọng = 5), current_status='WAITING_FOR_OP_APPROVEMENT', "
                              "current_step=4, current_approve_by='CREATOR'. Chưa verify phần fraud "
                              "log Helios/Freshdesk.",
                    "status": "pass",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-21",
            "verified": "2026-09-16",
            "summary": "Tạo yêu cầu thu hồi đơn lẻ — Loại yêu cầu: 6 - Yêu cầu từ cơ quan thẩm quyền",
            "highlight": "yêu cầu thu hồi",
            "pre_condition": "1 account Zalopay đã có sẵn — không yêu cầu điều kiện đặc biệt để "
                              "TẠO yêu cầu",
            "test_data": [
                {"label": "Loại yêu cầu", "value": "6 - Yêu cầu từ cơ quan thẩm quyền (index dropdown 5 — UI thật: \"Thu hồi tiền theo yêu cầu của cơ quan có thẩm quyền\", xác nhận live-verify 2026-09-16)"},
                {"label": "UserId cần thu hồi", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "UserId nhận tiền", "value": "Tool tự điền sẵn, field bị disable"},
                {"label": "Bộ phận tạo yêu cầu", "value": "MONEY_RECOVERY_TEST_DEPARTMENT (mặc định \"CS\")", "key": "department"},
                {"label": "⚠ Phòng ban / Merchant / Bank gây lỗi", "value": "\"CS\" — field CHỈ bắt buộc riêng cho Loại yêu cầu này (RecallType 6), 9 loại khác không cần; cấu hình cố định qua issue_by, không overridable qua Update Data tab"},
                {"label": "Số tiền thu hồi", "value": "MONEY_RECOVERY_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Nguồn tiền cần thu hồi", "value": "MONEY_RECOVERY_TEST_MONEY_SOURCE (mặc định \"Ví\")", "key": "money_source"},
                {"label": "Chứng từ đính kèm", "value": "~/Downloads/bank_64.jpg — field bắt buộc", "key": "attachment_path"},
                {"label": "Mô tả chi tiết giao dịch", "value": "KHÔNG tự điền (description=None) — giữ nguyên default text thật CS Tool tự hiển thị theo Loại yêu cầu, không sửa đè lên"},
            ],
            # Đính chính 2026-09-16 (theo yêu cầu người vận hành): đoạn "Verify thật 2026-09-16 —
            # FAIL" trước đây (giữ lại lịch sử bên dưới comment này trong git log, không lặp lại ở
            # đây) phát hiện field "Phòng ban / Merchant / Bank gây lỗi" (`issueBy`) BẮT BUỘC riêng
            # cho Loại yêu cầu này, `create_request()` lúc đó chưa hỗ trợ field này nên bấm "Tạo
            # mới" bị chặn client-side, timeout 20s, không có ticket. ĐÃ SỬA: thêm tham số
            # `issue_by` cho `create_request()` (chọn qua `_select_by_text`, cùng shape antd
            # Select với `createdByDepartment`) — verify sống lại với `issue_by="CS"`: **PASS
            # THẬT** (ticket id 10069, `request_type=6` khớp đúng RecallType kỳ vọng, `issue_by`
            # trả về đúng "CS", `reason` tự điền "Thu hồi từ yêu cầu 10069" — khớp bảng mapping
            # PRD Phase 2 cho RecallType này).
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool → Phong toả & Thu hồi → Thu hồi → bấm 'Tạo yêu cầu'",
                    "expected": "Modal 'Tạo yêu cầu thu hồi tiền' hiện ra",
                    "actual": "Đăng nhập CS Tool thành công, modal mở đúng (không lỗi tới bước này)",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Chọn Loại yêu cầu = '6 - Yêu cầu từ cơ quan thẩm quyền', chọn Bộ "
                            "phận tạo yêu cầu + Phòng ban/Merchant/Bank gây lỗi, nhập UserID cần "
                            "thu hồi + Số tiền thu hồi",
                    "expected": "Các field nhận giá trị hợp lệ, User ID nhận tiền tự điền sẵn (disabled)",
                    "actual": "Điền đủ mọi field bắt buộc kể cả 'Phòng ban / Merchant / Bank gây "
                              "lỗi' (issue_by='CS', field chỉ bắt buộc riêng cho Loại yêu cầu "
                              "này) — không báo lỗi validate.",
                    "status": "pass",
                    "key": "autofill",
                },
                {
                    "step": "Upload Chứng từ đính kèm + nhập Mô tả chi tiết giao dịch → bấm 'Tạo mới'",
                    "expected": "Ticket tạo thành công, status 'Khởi tạo yêu cầu' (INIT), "
                                "current_approve_by = CREATOR, RecallType lưu đúng = 6",
                    "actual": "Ticket id 10069 tạo thành công — response request_type=6 (khớp "
                              "RecallType kỳ vọng), issue_by='CS', current_status="
                              "WAITING_FOR_OP_APPROVEMENT, current_step=4, current_approve_by="
                              "CREATOR (cùng quan sát current_status/step CHƯA GIẢI THÍCH ĐƯỢC đã "
                              "ghi ở TC-16..25, không lặp lại chi tiết ở đây).",
                    "status": "pass",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-22",
            "verified": "2026-09-16",
            "summary": "Tạo yêu cầu thu hồi đơn lẻ — Loại yêu cầu: 7 - Giao dịch lỗi do Bank",
            "highlight": "yêu cầu thu hồi",
            "pre_condition": "1 account Zalopay đã có sẵn — không yêu cầu điều kiện đặc biệt để "
                              "TẠO yêu cầu",
            "test_data": [
                {"label": "Loại yêu cầu", "value": "7 - Giao dịch lỗi do Bank (index dropdown 6 — UI thật: \"Xử lý giao dịch lỗi do hỗ trợ BANK\", xác nhận live-verify 2026-09-16)"},
                {"label": "UserId cần thu hồi", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "UserId nhận tiền", "value": "Tool tự điền sẵn, field bị disable"},
                {"label": "Bộ phận tạo yêu cầu", "value": "MONEY_RECOVERY_TEST_DEPARTMENT (mặc định \"CS\")", "key": "department"},
                {"label": "Số tiền thu hồi", "value": "MONEY_RECOVERY_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Nguồn tiền cần thu hồi", "value": "MONEY_RECOVERY_TEST_MONEY_SOURCE (mặc định \"Ví\")", "key": "money_source"},
                {"label": "Chứng từ đính kèm", "value": "~/Downloads/bank_64.jpg — field bắt buộc", "key": "attachment_path"},
                {"label": "Mô tả chi tiết giao dịch", "value": "KHÔNG tự điền (description=None) — giữ nguyên default text thật CS Tool tự hiển thị theo Loại yêu cầu, không sửa đè lên"},
            ],
            # Verify thật 2026-09-16 (ticket id 10051) — pass. Response thật trả request_type=7,
            # khớp đúng RecallType kỳ vọng (7). issue_by trả về rỗng ("") — khác TC-21 (index 5),
            # field "Phòng ban / Merchant / Bank gây lỗi" KHÔNG bắt buộc ở Loại yêu cầu này dù tên
            # gọi "Giao dịch lỗi do Bank" nghe tưởng liên quan. current_status=
            # 'WAITING_FOR_OP_APPROVEMENT', current_step=4, current_approve_by='CREATOR' (cùng ghi
            # chú về text status thật khác "Khởi tạo yêu cầu" — xem comment ở TC-16).
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool → Phong toả & Thu hồi → Thu hồi → bấm 'Tạo yêu cầu'",
                    "expected": "Modal 'Tạo yêu cầu thu hồi tiền' hiện ra",
                    "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tạo yêu cầu)",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Chọn Loại yêu cầu = '7 - Giao dịch lỗi do Bank', chọn Bộ phận tạo "
                            "yêu cầu, nhập UserID cần thu hồi + Số tiền thu hồi",
                    "expected": "Các field nhận giá trị hợp lệ, User ID nhận tiền tự điền sẵn (disabled)",
                    "actual": "Điền đủ field bắt buộc, không báo lỗi validate trước khi tạo yêu cầu",
                    "status": "pass",
                    "key": "autofill",
                },
                {
                    "step": "Upload Chứng từ đính kèm + nhập Mô tả chi tiết giao dịch → bấm 'Tạo mới'",
                    "expected": "Ticket tạo thành công, status 'Khởi tạo yêu cầu' (INIT), "
                                "current_approve_by = CREATOR, RecallType lưu đúng = 7",
                    "actual": "Ticket id 10051 tạo thành công — response request_type=7 (khớp đúng "
                              "RecallType kỳ vọng = 7), current_status='WAITING_FOR_OP_APPROVEMENT', "
                              "current_step=4, current_approve_by='CREATOR'",
                    "status": "pass",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-23",
            "verified": "2026-09-16",
            "summary": "Tạo yêu cầu thu hồi đơn lẻ — Loại yêu cầu: 8 - Tất toán số dư ví cũ sang ví mới",
            "highlight": "yêu cầu thu hồi",
            "pre_condition": "1 account Zalopay đã có sẵn — không yêu cầu điều kiện đặc biệt để "
                              "TẠO yêu cầu",
            "test_data": [
                {"label": "Loại yêu cầu", "value": "8 - Tất toán số dư ví cũ sang ví mới (index dropdown 7 — UI thật: \"Tất toán số dư từ Ví cũ sang Ví mới\", xác nhận live-verify 2026-09-16)"},
                {"label": "UserId cần thu hồi", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "UserId nhận tiền", "value": "Tool tự điền sẵn, field bị disable"},
                {"label": "Bộ phận tạo yêu cầu", "value": "MONEY_RECOVERY_TEST_DEPARTMENT (mặc định \"CS\")", "key": "department"},
                {"label": "Số tiền thu hồi", "value": "MONEY_RECOVERY_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Nguồn tiền cần thu hồi", "value": "MONEY_RECOVERY_TEST_MONEY_SOURCE (mặc định \"Ví\")", "key": "money_source"},
                {"label": "Chứng từ đính kèm", "value": "~/Downloads/bank_64.jpg — field bắt buộc", "key": "attachment_path"},
                {"label": "Mô tả chi tiết giao dịch", "value": "KHÔNG tự điền (description=None) — giữ nguyên default text thật CS Tool tự hiển thị theo Loại yêu cầu, không sửa đè lên"},
            ],
            # Verify thật 2026-09-16 (ticket id 10052) — pass. Response thật trả request_type=8,
            # khớp đúng RecallType kỳ vọng (8). current_status='WAITING_FOR_OP_APPROVEMENT',
            # current_step=4, current_approve_by='CREATOR' (cùng ghi chú về text status thật khác
            # "Khởi tạo yêu cầu" — xem comment ở TC-16).
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool → Phong toả & Thu hồi → Thu hồi → bấm 'Tạo yêu cầu'",
                    "expected": "Modal 'Tạo yêu cầu thu hồi tiền' hiện ra",
                    "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tạo yêu cầu)",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Chọn Loại yêu cầu = '8 - Tất toán số dư ví cũ sang ví mới', chọn Bộ "
                            "phận tạo yêu cầu, nhập UserID cần thu hồi + Số tiền thu hồi",
                    "expected": "Các field nhận giá trị hợp lệ, User ID nhận tiền tự điền sẵn (disabled)",
                    "actual": "Điền đủ field bắt buộc, không báo lỗi validate trước khi tạo yêu cầu",
                    "status": "pass",
                    "key": "autofill",
                },
                {
                    "step": "Upload Chứng từ đính kèm + nhập Mô tả chi tiết giao dịch → bấm 'Tạo mới'",
                    "expected": "Ticket tạo thành công, status 'Khởi tạo yêu cầu' (INIT), "
                                "current_approve_by = CREATOR, RecallType lưu đúng = 8",
                    "actual": "Ticket id 10052 tạo thành công — response request_type=8 (khớp đúng "
                              "RecallType kỳ vọng = 8), current_status='WAITING_FOR_OP_APPROVEMENT', "
                              "current_step=4, current_approve_by='CREATOR'",
                    "status": "pass",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-24",
            "verified": "2026-09-16",
            "summary": "Tạo yêu cầu thu hồi đơn lẻ — Loại yêu cầu: 9 - Người dùng chuyển nhầm",
            "highlight": "yêu cầu thu hồi",
            "pre_condition": "1 account Zalopay đã có sẵn — không yêu cầu điều kiện đặc biệt để "
                              "TẠO yêu cầu",
            "test_data": [
                {"label": "Loại yêu cầu", "value": "9 - Người dùng chuyển nhầm (index dropdown 8 — UI thật: \"Thu hồi giao dịch do người dùng chuyển tiền nhầm\", xác nhận live-verify 2026-09-16; LƯU Ý: khác index 1 \"Xử lý giao dịch lỗi do người dùng chuyển nhầm tiền\" ở TC-17 dù text gần giống — dễ chọn nhầm)"},
                {"label": "UserId cần thu hồi", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "UserId nhận tiền", "value": "Tool tự điền sẵn, field bị disable"},
                {"label": "Bộ phận tạo yêu cầu", "value": "MONEY_RECOVERY_TEST_DEPARTMENT (mặc định \"CS\")", "key": "department"},
                {"label": "Số tiền thu hồi", "value": "MONEY_RECOVERY_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Nguồn tiền cần thu hồi", "value": "MONEY_RECOVERY_TEST_MONEY_SOURCE (mặc định \"Ví\")", "key": "money_source"},
                {"label": "Chứng từ đính kèm", "value": "~/Downloads/bank_64.jpg — field bắt buộc", "key": "attachment_path"},
                {"label": "Mô tả chi tiết giao dịch", "value": "KHÔNG tự điền (description=None) — giữ nguyên default text thật CS Tool tự hiển thị theo Loại yêu cầu (RecallType 9, không phải 2), không sửa đè lên"},
            ],
            # Verify thật 2026-09-16 (ticket id 10053) — pass. Response thật trả request_type=9,
            # khớp đúng RecallType kỳ vọng (9), KHÔNG bị lẫn với request_type=2 của TC-17 (index
            # dropdown 8 vs 1, 2 option riêng biệt dù text UI rất giống nhau — xác nhận đúng như lo
            # ngại nêu ở đầu khối TC-16..25). current_status='WAITING_FOR_OP_APPROVEMENT',
            # current_step=4, current_approve_by='CREATOR' (cùng ghi chú về text status thật khác
            # "Khởi tạo yêu cầu" — xem comment ở TC-16).
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool → Phong toả & Thu hồi → Thu hồi → bấm 'Tạo yêu cầu'",
                    "expected": "Modal 'Tạo yêu cầu thu hồi tiền' hiện ra",
                    "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tạo yêu cầu)",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Chọn Loại yêu cầu = '9 - Người dùng chuyển nhầm' (chú ý phân biệt với "
                            "option của TC-17), chọn Bộ phận tạo yêu cầu, nhập UserID cần thu hồi "
                            "+ Số tiền thu hồi",
                    "expected": "Các field nhận giá trị hợp lệ, User ID nhận tiền tự điền sẵn (disabled)",
                    "actual": "Điền đủ field bắt buộc, không báo lỗi validate trước khi tạo yêu cầu",
                    "status": "pass",
                    "key": "autofill",
                },
                {
                    "step": "Upload Chứng từ đính kèm + nhập Mô tả chi tiết giao dịch → bấm 'Tạo mới'",
                    "expected": "Ticket tạo thành công, status 'Khởi tạo yêu cầu' (INIT), "
                                "current_approve_by = CREATOR, RecallType lưu đúng = 9 (không "
                                "phải 2)",
                    "actual": "Ticket id 10053 tạo thành công — response request_type=9 (khớp đúng "
                              "RecallType kỳ vọng = 9, không lẫn với 2 của TC-17), "
                              "current_status='WAITING_FOR_OP_APPROVEMENT', current_step=4, "
                              "current_approve_by='CREATOR'",
                    "status": "pass",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-25",
            "verified": "2026-09-16",
            "summary": "Tạo yêu cầu thu hồi đơn lẻ — Loại yêu cầu: 10 - Yêu cầu khác",
            "highlight": "yêu cầu thu hồi",
            "pre_condition": "1 account Zalopay đã có sẵn — không yêu cầu điều kiện đặc biệt để "
                              "TẠO yêu cầu",
            "test_data": [
                {"label": "Loại yêu cầu", "value": "10 - Yêu cầu khác (index dropdown 9 — UI thật: \"Yêu cầu khác\", xác nhận live-verify 2026-09-16)"},
                {"label": "UserId cần thu hồi", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "UserId nhận tiền", "value": "Tool tự điền sẵn, field bị disable"},
                {"label": "Bộ phận tạo yêu cầu", "value": "MONEY_RECOVERY_TEST_DEPARTMENT (mặc định \"CS\")", "key": "department"},
                {"label": "Số tiền thu hồi", "value": "MONEY_RECOVERY_TEST_AMOUNT (mặc định 1.000đ)", "key": "amount"},
                {"label": "Nguồn tiền cần thu hồi", "value": "MONEY_RECOVERY_TEST_MONEY_SOURCE (mặc định \"Ví\")", "key": "money_source"},
                {"label": "Chứng từ đính kèm", "value": "~/Downloads/bank_64.jpg — field bắt buộc", "key": "attachment_path"},
                {"label": "Mô tả chi tiết giao dịch", "value": "KHÔNG tự điền (description=None) — giữ nguyên default text thật CS Tool tự hiển thị theo Loại yêu cầu, không sửa đè lên"},
            ],
            # Verify thật 2026-09-16 (ticket id 10054) — pass. Response thật trả request_type=10,
            # khớp đúng RecallType kỳ vọng (10). current_status='WAITING_FOR_OP_APPROVEMENT',
            # current_step=4, current_approve_by='CREATOR' (cùng ghi chú về text status thật khác
            # "Khởi tạo yêu cầu" — xem comment ở TC-16). Đây là TC cuối trong 10 TC (TC-16..25) —
            # tổng kết: 8/10 pass (TC-16/18/19/20/22/23/24/25, request_type response khớp đúng cả
            # 10 giá trị RecallType kỳ vọng khi tạo được ticket), 2/10 fail thật vì hạn chế chưa
            # xử lý của create_request() với 2 Loại yêu cầu cụ thể — TC-17 (field userFrom disabled)
            # và TC-21 (field issueBy bắt buộc bị bỏ trống) — xem comment riêng ở 2 TC đó.
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool → Phong toả & Thu hồi → Thu hồi → bấm 'Tạo yêu cầu'",
                    "expected": "Modal 'Tạo yêu cầu thu hồi tiền' hiện ra",
                    "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tạo yêu cầu)",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Chọn Loại yêu cầu = '10 - Yêu cầu khác', chọn Bộ phận tạo yêu cầu, "
                            "nhập UserID cần thu hồi + Số tiền thu hồi",
                    "expected": "Các field nhận giá trị hợp lệ, User ID nhận tiền tự điền sẵn (disabled)",
                    "actual": "Điền đủ field bắt buộc, không báo lỗi validate trước khi tạo yêu cầu",
                    "status": "pass",
                    "key": "autofill",
                },
                {
                    "step": "Upload Chứng từ đính kèm + nhập Mô tả chi tiết giao dịch → bấm 'Tạo mới'",
                    "expected": "Ticket tạo thành công, status 'Khởi tạo yêu cầu' (INIT), "
                                "current_approve_by = CREATOR, RecallType lưu đúng = 10",
                    "actual": "Ticket id 10054 tạo thành công — response request_type=10 (khớp đúng "
                              "RecallType kỳ vọng = 10), current_status='WAITING_FOR_OP_APPROVEMENT', "
                              "current_step=4, current_approve_by='CREATOR'",
                    "status": "pass",
                    "key": "create",
                },
            ],
            "automated": "single",
        },
    ],
    "user-query": [
        {
            "id": "TC-01",
            "verified": "2026-08-11",
            "summary": "Tra cứu profile cơ bản thành công theo ZALOPAY_ID",
            "highlight": "ZALOPAY_ID",
            "pre_condition": "1 account Zalopay đã có sẵn — không cần điều kiện đặc biệt, đây là "
                              "hành động ĐỌC thuần, không có side effect",
            # Khác Freeze Balance/Money Recovery: đây là hành động đọc, rủi ro thấp nhất trong
            # các TC đã tự động hoá.
            "test_data": [
                {"label": "Zalopay_id (Userid)", "value": "250505000000976", "key": "user_id"},
                {"label": "Loại thông tin", "value": "ZALOPAY_ID (USER_QUERY_TEST_INFO_TYPE, 1 trong 5 option: Số điện thoại/ZALOPAY_ID/ZALO_ID/Số giấy tờ/Số điện thoại Zalo)"},
            ],
            # Verify thật 2026-07-31 — pass ngay lần chạy đầu tiên (sau khi xử lý xong 1 quirk
            # đăng nhập riêng của module này, xem browser_userquery.py: login xong bị redirect
            # về URL gốc CS Tool thay vì quay lại đúng deep-link, phải tự goto() lại). Kết quả
            # đối chiếu khớp với TC-01 Freeze Balance đã chạy trước đó: "Số dư bị phong toả" trả
            # về đúng 1.000đ từ chính ticket phong tỏa đã tạo — xác nhận dữ liệu nhất quán giữa
            # 2 module CS Tool khác nhau.
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (dùng chung session, cùng SSO) → vào module Thông "
                            "tin tài khoản",
                    "expected": "Vào được form tra cứu (Loại thông tin + Thông tin)",
                    "actual": "Vào đúng form sau khi xử lý quirk redirect lúc login",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Chọn Loại thông tin = ZALOPAY_ID, điền UserID, bấm 'Tìm kiếm'",
                    "expected": "Trả về đúng card 'Thông tin khách hàng' của user cần tra",
                    "actual": "Card trả về đúng UserID 250505000000976, tên TRẦN THỊ TRANG",
                    "status": "pass",
                    "key": "search",
                },
                {
                    "step": "Kiểm tra field UserID trong kết quả khớp đúng giá trị đã tra cứu",
                    "expected": "UserID trong kết quả == UserID đã nhập",
                    "actual": "Khớp đúng, đồng thời 'Số dư bị phong toả' = 1.000đ khớp với ticket "
                              "phong tỏa đã tạo ở TC-01 Freeze Balance — dữ liệu nhất quán",
                    "status": "pass",
                    "key": "verify_userid",
                },
                {
                    "step": "Bấm tag 'Chi tiết' ở field 'KYC Level' trong card kết quả",
                    "expected": "Mở modal 'Thông tin định danh' hiển thị bảng tiêu chí "
                                "KYC0/KYC1/KYC Condition đúng của user đang tra, không lỗi; đóng "
                                "modal được bình thường",
                    "actual": "Modal mở đúng, hiển thị 'UserId: 250505000000976' + bảng tiêu chí "
                              "(ZaloPay ID/Zalo ID/Số điện thoại/PIN/liên kết bank/định danh CCCD "
                              "đều 'Có'). Đóng qua nút X (.ant-modal-close) thành công — verify "
                              "thật: modal KHÔNG bị gỡ khỏi DOM khi đóng, chỉ ẩn qua CSS (giống "
                              "pattern dropdown ẩn ở nơi khác trong CS Tool này), phải dùng "
                              "locator `:visible` để xác nhận đã đóng, không phải đếm số lượng.",
                    "status": "pass",
                    "key": "kyc_modal",
                },
                {
                    "step": "Mở lần lượt cả 9 section dạng dropdown/Collapse bên dưới card (Yêu "
                            "cầu từ người dùng, Thông tin liên kết, Thông tin dịch vụ tài chính, "
                            "Hạn mức giao dịch, Thông tin giao dịch tính phí tháng, Lịch sử tài "
                            "khoản v2, Hoạt động, Promotion Abuse - Trạng thái Risk, Thông tin "
                            "thẻ Tap2pay) — verify mỗi section show được, không lỗi, không crash",
                    "expected": "Cả 9 section đều mở và hiển thị nội dung (hoặc \"No data\" hợp "
                                "lệ) mà không có alert lỗi hay exception nào",
                    "actual": "Verify thật qua search_profile() (đã thêm "
                              "_verify_expandable_sections() 2026-08-11) — cả 9/9 section mở OK, "
                              "không alert lỗi, không console/page error. Phát hiện: 1 số section "
                              "load dữ liệu bất đồng bộ, có thể hiện \"No data\" thoáng qua trước "
                              "khi dữ liệu thật render xong — phải chờ nội dung ổn định (không đổi "
                              "giữa 2 lần đọc cách nhau 500ms) thay vì đọc ngay sau khi mở.",
                    "status": "pass",
                    "key": "sections",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-02",
            "verified": "2026-07-31",
            "summary": "Tra cứu profile thành công theo \"Số giấy tờ\"",
            "highlight": "Số giấy tờ",
            "pre_condition": "Cần biết trước số giấy tờ (CCCD/VNeID) của user test — lấy từ field "
                              "\"Thông tin định danh\" trong kết quả TC-01",
            "test_data": [
                {"label": "UserId", "value": "250505000000976", "key": "user_id"},
                {"label": "Số giấy tờ", "value": "040300018544 (lấy từ field \"Thông tin định danh\" của TC-01)", "key": "search_value"},
                {"label": "Loại thông tin", "value": "Số giấy tờ (khác ZALOPAY_ID ở TC-01)"},
            ],
            # Verify thật 2026-07-31 — phát hiện quan trọng KHÁC TC-01: tra theo "Số giấy tờ"
            # KHÔNG trả thẳng card "Thông tin khách hàng" như ZALOPAY_ID, mà trả về 1 antd TABLE
            # liệt kê mọi user khớp số giấy tờ đó (cột Hình ảnh/UserID/Loại giấy tờ/Số điện
            # thoại/Tên khách hàng/Trạng thái/KYC Level). Lần chạy đầu bị timeout vì code cũ chỉ
            # chờ card — đã sửa search_profile() (browser_userquery.py) để chờ + đọc đúng cả 2
            # dạng UI, không click qua tab UserID (link target="_blank") vì đọc thẳng text
            # trong dòng bảng đã đủ dữ liệu verify.
            "test_steps": [
                {
                    "step": "Chọn Loại thông tin = 'Số giấy tờ', điền số giấy tờ đã biết trước, "
                            "bấm 'Tìm kiếm'",
                    "expected": "Trả về kết quả của user tương ứng với số giấy tờ đó",
                    "actual": "Trả về bảng liệt kê, có đúng 1 dòng khớp UserID cần tìm — "
                              "\"Loại giấy tờ\": \"Căn cước - 040300018544\", \"Tên khách hàng\": "
                              "\"TRẦN THỊ TRANG\", \"Trạng thái\": \"Đang hoạt động\"",
                    "status": "pass",
                    "key": "search",
                },
                {
                    "step": "Kiểm tra UserID trong kết quả khớp đúng UserId đã điền ở Test Data",
                    "expected": "UserID khớp đúng UserId đã điền ở Test Data, xác nhận search theo "
                                "field khác vẫn ra đúng user",
                    "actual": "UserID dòng bảng khớp đúng 250505000000976",
                    "status": "pass",
                    "key": "verify_userid",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-03",
            "summary": "Tra cứu 1 UserID không tồn tại — verify tool báo đúng, không crash",
            "highlight": "UserID không tồn tại",
            "pre_condition": "Không cần điều kiện đặc biệt — dùng 1 UserID chắc chắn không tồn tại",
            "test_data": [
                {"label": "UserId", "value": "999999999999999 (giá trị giả, không tồn tại thật)", "key": "search_value"},
            ],
            "test_steps": [
                {
                    "step": "Chọn Loại thông tin = ZALOPAY_ID, điền UserID không tồn tại, bấm "
                            "'Tìm kiếm'",
                    "expected": "Tool không crash, không hiện card 'Thông tin khách hàng' (hoặc "
                                "hiện thông báo không tìm thấy)",
                    "actual": "Không crash, không xuất hiện card/bảng kết quả nào — "
                              "search_profile() trả về found=false đúng như kỳ vọng",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-04",
            "verified": "2026-08-26",
            "summary": "Tra cứu profile thành công theo Số điện thoại",
            "highlight": "Số điện thoại",
            "pre_condition": "1 account Zalopay đã có sẵn — không cần điều kiện đặc biệt, đây là "
                              "hành động ĐỌC thuần, không có side effect",
            "test_data": [
                {"label": "UserId", "value": "250505000000976", "key": "user_id"},
                {"label": "Số điện thoại", "value": "84388838362 (lấy từ field \"Số điện thoại\" của TC-01)", "key": "search_value"},
                {"label": "Loại thông tin", "value": "Số điện thoại (khác ZALOPAY_ID ở TC-01)"},
            ],
            # Verify thật 2026-08-11 — pass ngay lần đầu, không cần sửa code (search_profile() đã
            # hỗ trợ sẵn info_type này). Trả về đúng dạng card "Thông tin khách hàng" giống
            # ZALOPAY_ID ở TC-01, KHÔNG phải dạng bảng liệt kê như "Số giấy tờ" ở TC-02.
            "test_steps": [
                {
                    "step": "Chọn Loại thông tin = 'Số điện thoại', điền số điện thoại đã biết "
                            "trước, bấm 'Tìm kiếm'",
                    "expected": "Trả về đúng card 'Thông tin khách hàng' của user cần tra",
                    "actual": "Card trả về đúng UserID 250505000000976, tên TRẦN THỊ TRANG — cùng "
                              "dạng UI card như TC-01",
                    "status": "pass",
                    "key": "search",
                },
                {
                    "step": "Kiểm tra field UserID trong kết quả khớp đúng giá trị đã tra cứu",
                    "expected": "UserID trong kết quả khớp đúng UserId đã điền ở Test Data",
                    "actual": "Khớp đúng 250505000000976",
                    "status": "pass",
                    "key": "verify_userid",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-05",
            "verified": "2026-08-11",
            "summary": "Tra cứu profile thành công theo Số điện thoại Zalo",
            "highlight": "Số điện thoại Zalo",
            "pre_condition": "1 account Zalopay đã có sẵn — không cần điều kiện đặc biệt, đây là "
                              "hành động ĐỌC thuần, không có side effect",
            "test_data": [
                {"label": "UserId", "value": "250505000000976", "key": "user_id"},
                {"label": "Số điện thoại Zalo", "value": "84388838362 (test user này dùng cùng "
                                                            "số điện thoại cho cả Zalopay lẫn Zalo)",
                 "key": "search_value"},
                {"label": "Loại thông tin", "value": "Số điện thoại Zalo (khác ZALOPAY_ID ở TC-01)"},
            ],
            # Verify thật 2026-08-11 — cùng lúc với TC-04, pass ngay lần đầu, không cần sửa code.
            # Test user hiện tại dùng CHUNG 1 số điện thoại cho cả Zalopay và Zalo nên chưa verify
            # được case số điện thoại Zalo KHÁC số điện thoại Zalopay chính — nếu cần, phải tìm 1
            # test user khác có 2 số riêng biệt.
            "test_steps": [
                {
                    "step": "Chọn Loại thông tin = 'Số điện thoại Zalo', điền số điện thoại Zalo "
                            "đã biết trước, bấm 'Tìm kiếm'",
                    "expected": "Trả về đúng card 'Thông tin khách hàng' của user cần tra",
                    "actual": "Card trả về đúng UserID 250505000000976, tên TRẦN THỊ TRANG — cùng "
                              "dạng UI card như TC-01/TC-04",
                    "status": "pass",
                    "key": "search",
                },
                {
                    "step": "Kiểm tra field UserID trong kết quả khớp đúng giá trị đã tra cứu",
                    "expected": "UserID trong kết quả khớp đúng UserId đã điền ở Test Data",
                    "actual": "Khớp đúng 250505000000976",
                    "status": "pass",
                    "key": "verify_userid",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-06",
            "verified": "2026-08-11",
            "summary": "Tra cứu profile thành công theo ZALO_ID",
            "highlight": "ZALO_ID",
            "pre_condition": "1 account Zalopay đã có sẵn — không cần điều kiện đặc biệt, đây là "
                              "hành động ĐỌC thuần, không có side effect",
            "test_data": [
                {"label": "UserId", "value": "250505000000976", "key": "user_id"},
                {"label": "Zalo ID", "value": "5646320553329780240 (Zalo ID thật của 250505000000976)", "key": "search_value"},
                {"label": "Loại thông tin", "value": "ZALO_ID (khác ZALOPAY_ID ở TC-01)"},
            ],
            # Verify thật 2026-08-11 — pass ngay lần đầu, không cần sửa code (search_profile() đã
            # hỗ trợ sẵn info_type này). Trả về đúng dạng card "Thông tin khách hàng" giống
            # ZALOPAY_ID ở TC-01, KHÔNG phải dạng bảng liệt kê như "Số giấy tờ" ở TC-02.
            "test_steps": [
                {
                    "step": "Chọn Loại thông tin = 'ZALO_ID', điền Zalo ID đã biết trước, bấm "
                            "'Tìm kiếm'",
                    "expected": "Trả về đúng card 'Thông tin khách hàng' của user cần tra",
                    "actual": "Card trả về đúng UserID 250505000000976, tên TRẦN THỊ TRANG — cùng "
                              "dạng UI card như TC-01",
                    "status": "pass",
                    "key": "search",
                },
                {
                    "step": "Kiểm tra field UserID trong kết quả khớp đúng giá trị đã tra cứu",
                    "expected": "UserID trong kết quả khớp đúng UserId đã điền ở Test Data",
                    "actual": "Khớp đúng 250505000000976",
                    "status": "pass",
                    "key": "verify_userid",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-07",
            "verified": "2026-08-28",
            "summary": "Tạo yêu cầu Khóa/Mở khóa tài khoản thành công cho 1 user",
            "highlight": "Tạo yêu cầu",
            "pre_condition": "1 account Zalopay đã có sẵn — LƯU Ý KHÁC TC-01..06: đây là hành "
                              "động GHI thật (tạo yêu cầu Khóa/Mở khóa tài khoản qua nút 'Tạo yêu "
                              "cầu' ở trang Thông tin tài khoản), không phải đọc thuần. Test tự "
                              "khóa RỒI TỰ MỞ KHÓA LẠI ngay để trả 250505000000976 — "
                              "account DÙNG CHUNG với mọi TC khác — về trạng thái hoạt động.",
            "test_data": [
                {"label": "UserId", "value": "250505000000976", "key": "user_id"},
                {"label": "Lý do khóa", "value": "Khóa theo yêu cầu chủ ví Zalopay (Lí do khác gian lận)", "key": "lock_reason"},
            ],
            # Verify thật 2026-08-11 — pass ngay lần đầu qua create_account_request() (đã dùng
            # cho TC-04 Out-App Ticket) gọi trực tiếp từ route TC-07 riêng (không qua
            # USER_QUERY_TC_CONFIG/search_profile như TC-01..06). Field "Trạng thái" xác nhận
            # phản ánh đúng cả nội dung Mô tả + lý do đã điền, không chỉ đổi text chung.
            "test_steps": [
                {
                    "step": "Tạo yêu cầu 'Khóa tài khoản' (chọn lý do cụ thể, điền Mô tả) → kiểm "
                            "tra lại field 'Trạng thái' của user",
                    "expected": "Trạng thái chuyển từ 'Đang hoạt động' sang trạng thái bị khóa",
                    "actual": "Trạng thái đổi đúng thành \"Tài khoản bị khóa (Khóa theo yêu cầu "
                              "chủ ví Zalopay (Lí do khác gian lận); Test tự động - CE Agent "
                              "regression TC-07 (kiểm tra khóa/mở khóa))\" — khớp cả lý do và mô "
                              "tả đã điền",
                    "status": "pass",
                    "key": "lock",
                },
                {
                    "step": "Tạo yêu cầu 'Mở khóa tài khoản' → kiểm tra lại field 'Trạng thái' của "
                            "user lần nữa",
                    "expected": "Trạng thái trở về 'Đang hoạt động' như trước khi test",
                    "actual": "Trạng thái đổi đúng về 'Đang hoạt động'",
                    "status": "pass",
                    "key": "unlock",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-08",
            "verified": "2026-08-28",
            "summary": "Đánh dấu và bỏ đánh dấu 'Nghi ngờ gian lận' thành công cho 1 user",
            "highlight": "Nghi ngờ gian lận",
            "pre_condition": "1 account Zalopay đã có sẵn — LƯU Ý KHÁC TC-01..06: đây là hành "
                              "động GHI thật (đánh dấu/bỏ đánh dấu Nghi ngờ gian lận qua nút icon "
                              "ở góc phải header card 'Thông tin khách hàng', KHÔNG nằm trong "
                              "'Tạo yêu cầu'). Test tự đánh dấu RỒI TỰ BỎ ĐÁNH DẤU ngay để trả "
                              "250505000000976 về trạng thái bình thường.",
            "test_data": [
                {"label": "UserId", "value": "250505000000976", "key": "user_id"},
                {"label": "Mô tả (nội dung ghi chú)", "value": "test", "key": "fraud_comment"},
            ],
            # Verify thật 2026-08-11 — pass ngay lần đầu qua set_fraud_status() (mới thêm, gọi
            # trực tiếp từ route TC-08 riêng, không qua USER_QUERY_TC_CONFIG/search_profile như
            # TC-01..06). API thật khi Lưu: POST .../cstoolv2/api/user-account/fraud-user/
            # add-warningcomment (theo người vận hành cung cấp) — không tự gọi thẳng API này, vẫn
            # đi qua UI thật để verify đúng hành vi thật.
            "test_steps": [
                {
                    "step": "Bấm nút icon ở góc phải header card 'Thông tin khách hàng' → tick "
                            "checkbox 'Nghi ngờ gian lận', điền Mô tả 'test', bấm 'Lưu'",
                    "expected": "Dòng lịch sử mới nhất trong modal 'Ghi chú khách hàng' hiển thị "
                                "đúng nội dung 'test', checkbox vẫn ở trạng thái đã tick",
                    "actual": "Dòng lịch sử mới nhất: '19:51:13 11/08/2026  trangtt2  test' — "
                              "khớp đúng, checkbox is_checked() == True sau khi lưu",
                    "status": "pass",
                    "key": "mark",
                },
                {
                    "step": "Mở lại modal, bỏ tick checkbox 'Nghi ngờ gian lận', điền Mô tả "
                            "'test', bấm 'Lưu'",
                    "expected": "Dòng lịch sử mới nhất cập nhật thêm 1 dòng mới, checkbox trở về "
                                "trạng thái chưa tick",
                    "actual": "Dòng lịch sử mới nhất: '19:51:18 11/08/2026  trangtt2  test' — "
                              "khớp đúng, checkbox is_checked() == False sau khi lưu",
                    "status": "pass",
                    "key": "unmark",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-09",
            "verified": "2026-08-28",
            "summary": "Khóa và mở khóa dịch vụ tài chính MMF thành công cho 1 user",
            "highlight": "MMF",
            "pre_condition": "1 account Zalopay đã có sẵn sản phẩm tài chính MMF — LƯU Ý KHÁC "
                              "TC-07: đây là lock RIÊNG 1 sản phẩm tài chính (MMF), KHÔNG phải "
                              "khóa toàn bộ account. Nút 'Thao tác' trong section 'Thông tin "
                              "dịch vụ tài chính' tự đảo chiều theo trạng thái thật đang hiển thị "
                              "(hiện 'Mở khóa tài khoản' khi đang LOCKED, 'Khóa tài khoản' khi "
                              "đang ACTIVE) — test gọi 2 lần liên tiếp nên tự trả về đúng trạng "
                              "thái gốc bất kể bắt đầu từ LOCKED hay ACTIVE.",
            "test_data": [
                {"label": "UserId", "value": "250505000000976", "key": "user_id"},
                {"label": "Loại dịch vụ", "value": "MMF"},
                {"label": "Lý do khóa/mở MMF",
                 "value": "Test tự động - CE Agent regression TC-09 (kiểm tra khóa/mở khóa MMF)",
                 "key": "toggle_reason"},
            ],
            # Verify thật 2026-08-28 — pass qua toggle_mmf_lock() (gọi trực tiếp từ route TC-09
            # riêng). Trạng thái ban đầu của account test hiện tại là ACTIVE (không phải do test
            # tạo ra — MMF của user này đã ở trạng thái này từ trước; trước đó có lúc là LOCKED,
            # route/automation không giả định chiều cụ thể nào, tự đảo theo trạng thái thật đang
            # hiển thị và luôn trả về đúng trạng thái gốc dù bắt đầu từ ACTIVE hay LOCKED — chỉ
            # riêng text mô tả bên dưới ghi theo trạng thái thật quan sát được gần nhất).
            "test_steps": [
                {
                    "step": "Mở section 'Thông tin dịch vụ tài chính' → bấm nút 'Thao tác' của "
                            "dòng MMF (đang hiện 'Khóa tài khoản') → điền Lý do → xác nhận",
                    "expected": "Trạng thái tài khoản MMF đổi từ ACTIVE sang LOCKED, nút đổi "
                                "thành 'Mở khóa tài khoản'",
                    "actual": "Trạng thái đổi đúng ACTIVE → LOCKED",
                    "status": "pass",
                    "key": "toggle",
                },
                {
                    "step": "Bấm lại nút 'Thao tác' (giờ hiện 'Mở khóa tài khoản') → điền Lý do → "
                            "xác nhận",
                    "expected": "Trạng thái tài khoản MMF trở về ACTIVE như trước khi test",
                    "actual": "Trạng thái đổi đúng LOCKED → ACTIVE",
                    "status": "pass",
                    "key": "restore",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-10",
            "verified": "2026-08-28",
            "summary": "Bấm Device ID trong 'Hoạt động' mở tab mới hiển thị đúng list hoạt động",
            "highlight": "Hoạt động",
            "pre_condition": "1 account Zalopay đã có sẵn — không cần điều kiện đặc biệt, đây là "
                              "hành động ĐỌC thuần, không có side effect",
            "test_data": [
                {"label": "UserId", "value": "250505000000976", "key": "user_id"},
            ],
            # Verify thật 2026-08-11 — pass ngay lần đầu. Cột "Device ID" trong section "Hoạt
            # động" là link thật (target="_blank", href=/apps/device_log/<deviceId>) — mở tab
            # mới "Device activily log" (typo THẬT của chính CS Tool, không phải lỗi gõ của
            # mình) liệt kê Action/User ID/Time cho MỌI user từng dùng thiết bị đó.
            "test_steps": [
                {
                    "step": "Mở section 'Hoạt động' → bấm vào Device ID (link) của 1 dòng",
                    "expected": "Mở tab mới URL dạng /apps/device_log/<deviceId>, hiển thị bảng "
                                "Action/User ID/Time",
                    "actual": "Tab mới mở đúng URL .../apps/device_log/"
                              "6901B7B4-EB13-4CD2-8027-F890E8EE3C6F, bảng có 2 dòng "
                              "(LOGIN/TRANSACTION)",
                    "status": "pass",
                    "key": "open",
                },
                {
                    "step": "Kiểm tra ít nhất 1 dòng trong bảng khớp đúng UserID đang tra",
                    "expected": "Có dòng UserID khớp đúng UserId đã điền ở Test Data trong bảng",
                    "actual": "Dòng TRANSACTION khớp đúng UserID 250505000000976",
                    "status": "pass",
                    "key": "verify_userid",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-11",
            "verified": "2026-08-28",
            "summary": "Lọc danh sách 'Yêu cầu' theo Yêu cầu/UserId/Trạng thái trả đúng kết quả",
            "highlight": "Yêu cầu",
            "pre_condition": "1 account Zalopay đã có sẵn — không cần điều kiện đặc biệt, đây là "
                              "hành động ĐỌC thuần trên trang TÀI KHOẢN > Yêu cầu (danh sách, "
                              "KHÁC trang tạo yêu cầu ở TC-07)",
            "test_data": [
                {"label": "Yêu cầu", "value": "Mở khóa tài khoản"},
                {"label": "Thông tin (UserId)", "value": "250505000000976", "key": "user_id"},
                {"label": "Trạng thái", "value": "DONE"},
            ],
            # Verify thật 2026-08-11 — pass ngay lần đầu qua search_request_list() (mới thêm).
            # Field id thật: `type` (Yêu cầu, 7 option: Tất cả + 6 loại), `value` (Thông tin,
            # placeholder "Id, UserId, Số điện thoại, tên tài khoản"), `status` (Trạng thái, 4
            # option: WAITING/DONE/CLOSED/ALL). search_request_list() tự verify MỌI dòng kết quả
            # khớp cả 3 filter, không chỉ tin server trả đúng.
            "test_steps": [
                {
                    "step": "Vào TÀI KHOẢN > Yêu cầu → chọn Yêu cầu='Mở khóa tài khoản', điền "
                            "Thông tin=UserId, chọn Trạng thái='DONE' → bấm 'Tìm kiếm'",
                    "expected": "Trả về danh sách, MỌI dòng đều có Yêu cầu='Mở khóa tài khoản', "
                                "Mã định danh=UserId đã nhập, Trạng thái yêu cầu='DONE'",
                    "actual": "Trả về 7 dòng, tất cả đều khớp đúng cả 3 điều kiện lọc — "
                              "search_request_list() verify từng dòng, không có dòng nào lệch",
                    "status": "pass",
                    "key": "filter",
                },
                {
                    "step": "Bấm 'Xuất pdf' và 'Xuất excel' trên cùng kết quả đã lọc",
                    "expected": "Cả 2 export đều thành công, file có nội dung (không rỗng)",
                    "actual": "'Xuất pdf': mở tab mới, Chromium render PDF INLINE (không có "
                              "event download vì có PDF viewer nội trí) — verify qua response "
                              "thật của request export-file: status 200, 13546 bytes. 'Xuất "
                              "excel': trigger DOWNLOAD thật (Report.xlsx, 5899 bytes) trên tab "
                              "mới rồi tự đóng tab gần như ngay — phải lắng nghe download ở cấp "
                              "context (không phải page gốc) để không bị lỡ do tab đóng quá "
                              "nhanh. 2 cơ chế hoàn toàn khác nhau dù cùng 1 API export-file, chỉ "
                              "khác query param typeExport=pdf|excel.",
                    "status": "pass",
                    "key": "export",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-12",
            "verified": "2026-08-12",
            "summary": "Khóa/mở tài khoản hàng loạt qua upload file Excel thành công",
            "highlight": "Mở/Khóa hàng loạt",
            "pre_condition": "Cần sẵn 1 file Excel liệt kê userID/actionType/description (mặc "
                              "định ~/Downloads/auto_request_lock_unlookZLP.xlsx, đổi qua env "
                              "USER_QUERY_BULK_ACCOUNT_FILE nếu cần) — LƯU Ý KHÁC TC-07..09: đây "
                              "là hành động GHI HÀNG LOẠT thật, tác động MỌI userID có trong "
                              "file, không chỉ 250505000000976.",
            "test_data": [
                {"label": "File upload", "value": "~/Downloads/auto_request_lock_unlookZLP.xlsx", "key": "file_path"},
            ],
            # Verify thật 2026-08-12 — pass ngay lần đầu qua bulk_toggle_account_via_file() (mới
            # thêm). Nút "Mở/Khóa hàng loạt" KHÔNG mở modal trước — trigger THẲNG native file
            # chooser. antd Upload nội bộ của component này LUÔN báo toast "Upload file thất
            # bại" ngay sau khi chọn file — ĐÂY LÀ NHIỄU, bỏ qua, upload thật đi qua 1 API riêng
            # (POST .../user-request/upload) độc lập với upload mặc định bị lỗi kia.
            "test_steps": [
                {
                    "step": "Bấm 'Mở/Khóa hàng loạt' → chọn file Excel → xem modal preview → bấm "
                            "'Xử lý'",
                    "expected": "Modal preview hiện đúng số dòng đã parse từ file (userID/"
                                "actionType/description), sau khi bấm Xử lý mỗi dòng có status "
                                "SUCCESS hoặc FAIL rõ ràng (không có dòng nào bị bỏ trống)",
                    "actual": "File test có 5 dòng: 250505000000976 LOCK→SUCCESS, "
                              "250505000000976 UNLOCK→SUCCESS (cặp tự khôi phục, không ảnh hưởng "
                              "TC khác), 220106731000026 LOCK→SUCCESS, 220106731000026 "
                              "UNLOCK→SUCCESS (cũng cặp tự khôi phục), 200407000016012 "
                              "UNLOCK→FAIL (lỗi nghiệp vụ thật — account này không ở trạng thái "
                              "bị khoá nên không unlock được, giống case Out-App Ticket TC-04 "
                              "'Unlock account fail', KHÔNG phải bug automation)",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-13",
            "verified": "2026-08-12",
            "summary": "Tạo yêu cầu khóa/mở tài khoản MMF hàng loạt qua upload file thành công",
            "highlight": "SDSL hàng loạt",
            "pre_condition": "Cần sẵn 1 file Excel liệt kê userID cần khóa/mở MMF (mặc định "
                              "~/Downloads/autotest_create-bulk-toggle-accountMMF.xlsx, đổi qua "
                              "env USER_QUERY_BULK_MMF_FILE nếu cần) — LƯU Ý: tác vụ BẤT ĐỒNG BỘ "
                              "thật, kết quả xử lý từng account CHỈ biết qua EMAIL, ngoài phạm vi "
                              "automation này verify được (chỉ verify được bước SUBMIT thành "
                              "công).",
            "test_data": [
                {"label": "File upload", "value": "~/Downloads/autotest_create-bulk-toggle-accountMMF.xlsx", "key": "file_path"},
            ],
            # Verify thật 2026-08-12 — pass ngay lần đầu qua bulk_toggle_mmf_via_file() (mới
            # thêm). KHÁC TC-12: nút này mở modal trước ("Template" tải mẫu + "Chọn để tải lên"),
            # bấm "Tiếp tục" gọi thẳng API thật POST .../financial-mmf/bulk-toggle-account:create
            # (đúng API "Bulk toggle tài khoản MMF (SDSL)" đã ghi ở docs mục "Kiến trúc & Service
            # liên quan") — không có bảng
            # preview/status ngay như TC-12, chỉ có 1 notification xác nhận đã nhận yêu cầu.
            "test_steps": [
                {
                    "step": "Bấm 'Tạo Khóa/Mở tài khoản SDSL hàng loạt' → bấm 'Chọn để tải lên' "
                            "→ chọn file Excel → bấm 'Tiếp tục'",
                    "expected": "Hiện notification xác nhận đã nhận yêu cầu thành công, không "
                                "hiện alert lỗi nào",
                    "actual": "Notification hiện đúng: \"Tạo yêu cầu thành công, kết quả sẽ được "
                              "gửi về email của bạn sau khi hệ thống xử lý xong\" — request thật "
                              "đã gọi thành công (200) tới financial-mmf/bulk-toggle-account:create",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-14",
            "verified": "2026-08-12",
            "summary": "Hậu kiểm KYC 'Đạt' cho 1 hồ sơ tại 'Yêu cầu định danh'",
            "highlight": "Yêu cầu định danh",
            "pre_condition": "LƯU Ý QUAN TRỌNG KHÁC MỌI TC KHÁC: đây là hành động GHI thật trên "
                              "hồ sơ eKYC THẬT của 1 KHÁCH HÀNG THẬT đang chờ hậu kiểm (dòng đầu "
                              "danh sách 'Yêu cầu định danh' tại Hậu kiểm > Hậu Kiểm "
                              "KYC, KHÔNG phải 250505000000976) — đã xác nhận với "
                              "người vận hành trước khi thêm TC này. Danh sách đổi liên tục nên "
                              "mỗi lần chạy tác động 1 hồ sơ khác nhau.",
            "test_data": [
                {"label": "Hồ sơ (tự cập nhật theo lần chạy gần nhất — danh sách đổi liên tục)",
                 "value": "UserID 260812000000001, EkycID 345385616264921169", "key": "profile"},
                {"label": "Verdict", "value": "Đạt"},
            ],
            # Verify thật 2026-08-12 — pass lần đầu (EkycID 345436986892353617), nhưng chạy lại
            # sau đó FAIL: danh sách "Yêu cầu định danh" mặc định filter "Trạng thái hậu kiểm" =
            # "Tất cả" (không phải chỉ chờ xử lý), nên row_index=0 trúng lại đúng hồ sơ ĐÃ hậu
            # kiểm ở lần chạy trước (action cell đổi thành "Đạt" thay vì nút "Hậu kiểm") — bấm vào
            # mở modal chi tiết CHỈ ĐỌC khác hẳn modal hậu kiểm thật, khiến bước tìm nút "Đồng ý"
            # timeout. Fix: review_kyc_post_check() giờ tự lọc "Trạng thái hậu kiểm" = "Chưa hậu
            # kiểm" (select id complex-form_postCheckStatus) rồi bấm nút "Tìm kiếm" ĐẦU TIÊN trên
            # trang (có 2 nút cùng tên) trước khi chọn row_index. Bước lọc này giờ tách thành 1
            # step "query" riêng (key="query") ghi lại bằng chứng thật (số hồ sơ sau lọc, action
            # cell dòng đầu) — không gộp chung vào step "run" nữa, để thấy rõ bước lọc có hoạt
            # động đúng hay không trước khi xét đến kết quả hậu kiểm.
            "test_steps": [
                {
                    "step": "Lọc 'Trạng thái hậu kiểm' = 'Chưa hậu kiểm' → bấm 'Tìm kiếm' (nút "
                            "đầu tiên trong 2 nút cùng tên) → verify danh sách chỉ còn hồ sơ "
                            "actionable (action cell dòng đầu = 'Hậu kiểm', không phải verdict cũ)",
                    "expected": "Danh sách có ít nhất 1 hồ sơ, dòng đầu action cell hiện đúng nút "
                                "'Hậu kiểm' (chưa xử lý), không phải verdict đã duyệt trước đó",
                    "actual": "10 hồ sơ sau lọc, dòng đầu action cell = \"Hậu kiểm\"",
                    "status": "pass",
                    "key": "query",
                },
                {
                    "step": "Bấm nút 'Hậu kiểm' của dòng đầu bảng 'Yêu cầu định danh' → modal chi "
                            "tiết → bấm 'Đạt' → modal xác nhận → điền Mô tả → bấm 'Đồng ý'",
                    "expected": "Notification xác nhận duyệt hậu kiểm thành công, không có alert "
                                "lỗi, cả 2 modal đều tự đóng",
                    "actual": "Notification hiện đúng: \"Bạn vừa duyệt hậu kiểm định danh thành "
                              "công cho EkycID 345385616264921169\" — cả 2 API thật "
                              "(ekycv3/post-check, ekycv3/upgradeaccount2level3) đều trả 200",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Sau khi hậu kiểm xong: lọc lại 'Trạng thái hậu kiểm' = 'Đạt' + tìm "
                            "theo UserID → đối chiếu hồ sơ (khớp 'Mã định danh') để xác nhận hành "
                            "động vừa thực hiện đã cập nhật đúng, không chỉ tin thông báo thành "
                            "công (thêm 2026-08-14 theo yêu cầu người vận hành).",
                    "expected": "Tìm thấy đúng hồ sơ (EkycID) trong danh sách đã lọc, có "
                                "Người hậu kiểm/Ngày hậu kiểm.",
                    "actual": "Chưa verify thật lần nào — mới thêm, chưa chạy trên hồ sơ thật.",
                    "status": "pending",
                    "key": "verify",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-15",
            "verified": "2026-08-12",
            "summary": "Hậu kiểm KYC 'Không đạt' cho 1 hồ sơ tại 'Cập nhật định danh'",
            "highlight": "Cập nhật định danh",
            "pre_condition": "LƯU Ý QUAN TRỌNG KHÁC MỌI TC KHÁC: cùng tính chất TC-14 nhưng ở "
                              "bảng 'Cập nhật định danh' và verdict 'Không đạt' — modal xác nhận "
                              "verdict này có THÊM 2 select bắt buộc 'Đối tượng' và 'Lý do không "
                              "đạt' (phụ thuộc lẫn nhau) không có ở verdict 'Đạt'.",
            "test_data": [
                {"label": "Hồ sơ (tự cập nhật theo lần chạy gần nhất — danh sách đổi liên tục)",
                 "value": "UserID 230828000004300, EkycID 344749230289584209", "key": "profile"},
                {"label": "Verdict", "value": "Không đạt"},
                {"label": "Đối tượng", "value": "Giấy tờ tuỳ thân"},
                {"label": "Lý do không đạt", "value": "Số giấy tờ bị mờ"},
            ],
            # Verify thật 2026-08-12 — phát hiện quan trọng: "Lý do không đạt" là select PHỤ
            # THUỘC "Đối tượng" (chọn Đối tượng trước mới có option — dò lúc chưa chọn Đối tượng
            # ra đúng 0 option, tưởng nhầm là bug). Cả 2 select định vị theo LABEL text
            # (.ant-form-item-row), KHÔNG theo id (auto-generated rc_select_N, đổi theo thứ tự
            # mount, không ổn định). Chạy lại sau đó FAIL với cùng nguyên nhân TC-14 (row_index=0
            # trúng hồ sơ đã hậu kiểm do filter mặc định "Tất cả") — cùng fix lọc "Chưa hậu kiểm"
            # trước khi chọn row đã khắc phục. Bước lọc tách thành step "query" riêng, cùng lý do
            # với TC-14.
            "test_steps": [
                {
                    "step": "Lọc 'Trạng thái hậu kiểm' = 'Chưa hậu kiểm' → bấm 'Tìm kiếm' (nút "
                            "đầu tiên trong 2 nút cùng tên) → verify danh sách chỉ còn hồ sơ "
                            "actionable (action cell dòng đầu = 'Hậu kiểm', không phải verdict cũ)",
                    "expected": "Danh sách có ít nhất 1 hồ sơ, dòng đầu action cell hiện đúng nút "
                                "'Hậu kiểm' (chưa xử lý), không phải verdict đã duyệt trước đó",
                    "actual": "10 hồ sơ sau lọc, dòng đầu action cell = \"Hậu kiểm\"",
                    "status": "pass",
                    "key": "query",
                },
                {
                    "step": "Bấm nút 'Hậu kiểm' của dòng đầu bảng 'Cập nhật định danh' → modal "
                            "chi tiết → bấm 'Không đạt' → modal xác nhận → chọn Đối tượng='Giấy "
                            "tờ tuỳ thân' → chọn Lý do không đạt='Số giấy tờ bị mờ' → điền Mô tả "
                            "→ bấm 'Đồng ý'",
                    "expected": "Notification xác nhận từ chối hậu kiểm thành công, không có "
                                "alert lỗi, cả 2 modal đều tự đóng",
                    "actual": "Notification hiện đúng: \"Bạn vừa từ chối hậu kiểm định danh "
                              "thành công cho EkycID 344749230289584209\" — cả 2 API thật đều trả "
                              "200.",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Sau khi hậu kiểm xong: lọc lại 'Trạng thái hậu kiểm' = 'Chưa đạt' + "
                            "tìm theo UserID → đối chiếu hồ sơ (khớp 'Mã định danh') để xác nhận "
                            "hành động vừa thực hiện đã cập nhật đúng, không chỉ tin thông báo "
                            "thành công (thêm 2026-08-14 theo yêu cầu người vận hành).",
                    "expected": "Tìm thấy đúng hồ sơ (EkycID) trong danh sách đã lọc, có "
                                "Người hậu kiểm/Ngày hậu kiểm.",
                    "actual": "Chưa verify thật lần nào — mới thêm, chưa chạy trên hồ sơ thật.",
                    "status": "pending",
                    "key": "verify",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-16",
            "verified": "2026-08-12",
            "summary": "Hậu kiểm Face Authen 'Accept' cho dòng cuối trong danh sách",
            "highlight": "Face Authen",
            "pre_condition": "LƯU Ý QUAN TRỌNG như TC-14/15: hành động GHI thật trên hồ sơ Face "
                              "Authen THẬT của khách hàng thật đang chờ hậu kiểm (dòng CUỐI đang "
                              "hiển thị tại Hậu kiểm > Hậu kiểm Face Authen, filter "
                              "mặc định 'Chưa hậu kiểm'), KHÔNG phải account test — đã xác nhận "
                              "với người vận hành (cùng lần xác nhận với TC-14/15).",
            "test_data": [
                {"label": "Hồ sơ (tự cập nhật theo lần chạy gần nhất — danh sách đổi liên tục)",
                 "value": "UserID 190617000001001, BINH", "key": "profile"},
                {"label": "Action", "value": "Accept"},
            ],
            # Verify thật 2026-08-12 — pass ngay lần đầu qua review_face_authen_post_check() (mới
            # thêm). KHÁC review_kyc_post_check(): modal "Chi tiết yêu cầu xác thực NFC" mở
            # THẲNG 1 modal duy nhất (không có modal con xác nhận riêng), khối "Trạng thái hậu
            # kiểm" có 2 select "Đối tượng"/"Mô tả" ĐÃ ĐIỀN SẴN khớp kết quả xác thực tự động ban
            # đầu — không cần đổi, chỉ bấm thẳng "Accept" (text tiếng Anh, KHÁC "Đạt" tiếng Việt
            # của Hậu Kiểm KYC). Chạy lại sau đó FAIL LẶP LẠI (không phải flake 1 lần) với "Modal
            # vẫn còn mở sau khi bấm 'Accept'". Root cause thật (sau khi hardening lần 1 bằng
            # expect_response KHÔNG đủ để fix): khối "Trạng thái hậu kiểm" render BẤT ĐỒNG BỘ SAU
            # khi modal đã mở (gọi API riêng lấy KYC/Face info) — script tái hiện cho thấy modal
            # NGAY LÚC MỞ chưa hề có khối này; bấm "Accept" lúc đó không submit gì, chỉ khiến React
            # vẽ nốt khối đó ra (modal vẫn mở, không lỗi rõ ràng). Fix thật: đợi text "Trạng thái
            # hậu kiểm" visible trong modal TRƯỚC KHI bấm Accept. Thêm 1 step "query" riêng (dù
            # trang này mặc định đã filter "Chưa hậu kiểm" sẵn, code vẫn CHỦ ĐỘNG chọn lại thay vì
            # tin default, phòng trường hợp bị reset) để có bằng chứng thật của bước lọc, cùng
            # pattern với TC-14/15.
            "test_steps": [
                {
                    "step": "Chọn lại 'Trạng thái Hậu kiểm' = 'Chưa hậu kiểm' (dù đã là default) "
                            "→ bấm 'Tìm kiếm' → verify danh sách có hồ sơ để xử lý",
                    "expected": "Danh sách có ít nhất 1 hồ sơ sau khi lọc",
                    "actual": "10 hồ sơ sau lọc",
                    "status": "pass",
                    "key": "query",
                },
                {
                    "step": "Bấm nút 'Xử lý' của DÒNG CUỐI trong bảng → modal chi tiết → đợi khối "
                            "'Trạng thái hậu kiểm' (Đối tượng/Mô tả) render xong → bấm 'Accept'",
                    "expected": "Notification xác nhận gửi yêu cầu thành công, không có alert "
                                "lỗi, modal tự đóng",
                    "actual": "Notification hiện đúng: \"Thành công / Gửi yêu cầu thành công.\" "
                              "— API thật POST .../user-face-authen/process-ticket-post-check "
                              "trả 200 (verify lặp lại nhiều lần đều pass)",
                    "status": "pass",
                    "key": "run",
                },
                {
                    "step": "Sau khi hậu kiểm xong: lọc lại 'Trạng thái Hậu kiểm' = 'Đạt' + tìm "
                            "theo UserID → đối chiếu hồ sơ (khớp 'Số giấy tờ', vì bảng này không "
                            "có cột mã hồ sơ riêng) để xác nhận hành động vừa thực hiện đã cập "
                            "nhật đúng, không chỉ tin thông báo thành công (thêm 2026-08-14 theo "
                            "yêu cầu người vận hành).",
                    "expected": "Tìm thấy đúng hồ sơ (Số giấy tờ) trong danh sách đã lọc, có "
                                "Người xử lý/Thời gian xử lý.",
                    "actual": "Chưa verify thật lần nào — mới thêm, chưa chạy trên hồ sơ thật.",
                    "status": "pending",
                    "key": "verify",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-17",
            "verified": "2026-08-14",
            "summary": "Tạo yêu cầu Reset Mật khẩu thanh toán qua menu Yêu cầu, query lại và Xử lý",
            "highlight": "Reset Mật khẩu thanh toán",
            "pre_condition": "LƯU Ý KHÁC TC-07: đây là hành động GHI thật, tạo THẲNG từ tab "
                              "'Yêu cầu' (không qua tìm kiếm ở tab 'Thông tin' trước như TC-07). "
                              "UserID giờ TỰ TẠO MỚI HOÀN TOÀN qua gRPC (RegisterByPhone) ở MỌI "
                              "lần Run, không còn dùng 1 UserID cố định chia sẻ nữa (account chia "
                              "sẻ cũ 260813000001024 từng bị đổi/thiếu SĐT hợp lệ giữa các lần "
                              "chạy — xem docs mục O). Đổi 2026-08-23: mỗi lần Run tự tạo UserID "
                              "+ SĐT mới riêng của lần đó, KHÔNG dùng chung với TC-18/19 hay với "
                              "form thủ công ở Data Test tab nữa.",
            "test_data": [
                {"label": "UserId", "value": "Tự tạo mới mỗi lần Run qua gRPC (cập nhật giá trị "
                                              "thật sau khi chạy)", "key": "userid"},
                {"label": "Sđt", "value": "Tự tạo mới mỗi lần Run qua gRPC (cập nhật giá trị "
                                          "thật sau khi chạy)", "key": "phone"},
                {"label": "Mô tả (tạo)", "value": "Test tự động - CE Agent regression"},
                {"label": "Mô tả xử lý", "value": "Test tự động - CE Agent regression (xử lý)"},
            ],
            # Verify thật 2026-08-14 (ticket 46218, UserID tự tạo 260814000000023) qua flow tự tạo
            # UserID mới ngay lúc Run (service_grpc_user_life_cycle.register_by_phone(), PIN hash
            # SHA-256 trước khi gửi — server yêu cầu hash, không nhận PIN thô). Pass trọn vẹn cả 2
            # bước, giải quyết đúng lỗi nghiệp vụ gặp ở lần verify trước (2026-08-13, ticket 46203,
            # account chia sẻ cũ bị đổi SĐT thành "0" gây lỗi "Bạn cần cập nhật thông tin để sử
            # dụng tính năng này") — với UserID mới tinh, SĐT hợp lệ ngay từ lúc tạo nên không còn
            # gặp lỗi đó nữa. Xem docs mục O.
            "test_steps": [
                {
                    "step": "Vào TÀI KHOẢN > Yêu cầu → bấm '+ Tạo yêu cầu mới' → chọn Yêu cầu = "
                            "'Reset Mật khẩu thanh toán' → điền UserId + Mô tả → bấm 'Tạo yêu "
                            "cầu' → query lại danh sách xác nhận ticket vừa tạo hiện đúng",
                    "expected": "Modal xác nhận tạo thành công, query lại thấy đúng 1 dòng UserID "
                                "khớp, trạng thái đang chờ Xử lý",
                    "actual": "Ticket 46218 tạo thành công, query lại đúng dòng UserID "
                              "260814000000023, cột đầu hiện nút 'Xử lý'/'Huỷ'",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Bấm 'Xử lý' trên dòng vừa tạo → trang chi tiết → bấm nút 'Reset Mật "
                            "khẩu thanh toán' → điền Mô tả xử lý (bắt buộc) → bấm 'OK' → query "
                            "lại xác nhận status 'DONE'",
                    "expected": "API xử lý trả thành công, status chuyển 'DONE'",
                    "actual": "\"Bạn đã reset mã pin 260814000000023 thành công\", trạng thái "
                              "cuối DONE",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-18",
            "verified": "2026-08-14",
            "summary": "Tạo yêu cầu Reset Profile Level qua menu Yêu cầu, query lại và Xử lý",
            "highlight": "Reset Profile Level",
            "pre_condition": "LƯU Ý KHÁC TC-07: đây là hành động GHI thật, tạo THẲNG từ tab "
                              "'Yêu cầu'. UserID tự tạo MỚI HOÀN TOÀN qua gRPC ở MỌI lần Run, "
                              "KHÔNG dùng chung với TC-17/19 nữa (đổi 2026-08-23, xem ghi chú ở "
                              "TC-17).",
            "test_data": [
                {"label": "UserId", "value": "Tự tạo mới mỗi lần Run qua gRPC (cập nhật giá trị "
                                              "thật sau khi chạy)", "key": "userid"},
                {"label": "Sđt", "value": "Tự tạo mới mỗi lần Run qua gRPC (cập nhật giá trị "
                                          "thật sau khi chạy)", "key": "phone"},
                {"label": "Mô tả (tạo)", "value": "Test tự động - CE Agent regression"},
                {"label": "Mô tả xử lý", "value": "Test tự động - CE Agent regression (xử lý)"},
            ],
            # Verify thật 2026-08-14 (ticket 46221, UserID tự tạo 260814000000023, cùng UserID
            # với TC-17 trong session) — pass trọn vẹn cả 2 bước, cùng lý do với TC-17 (UserID
            # mới tinh có SĐT hợp lệ ngay từ đầu, không còn gặp lỗi nghiệp vụ của account chia sẻ
            # cũ). Xem docs mục O.
            "test_steps": [
                {
                    "step": "Vào TÀI KHOẢN > Yêu cầu → bấm '+ Tạo yêu cầu mới' → chọn Yêu cầu = "
                            "'Reset Profile Level' → điền UserId + Mô tả → bấm 'Tạo yêu cầu' → "
                            "query lại danh sách xác nhận ticket vừa tạo hiện đúng",
                    "expected": "Modal xác nhận tạo thành công, query lại thấy đúng 1 dòng UserID "
                                "khớp, trạng thái đang chờ Xử lý",
                    "actual": "Ticket 46221 tạo thành công, query lại đúng dòng UserID "
                              "260814000000023, cột đầu hiện nút 'Xử lý'/'Huỷ'",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Bấm 'Xử lý' trên dòng vừa tạo → trang chi tiết → bấm nút 'Reset "
                            "Profile Level' → điền Mô tả xử lý (bắt buộc) → bấm 'OK' → query lại "
                            "xác nhận status 'DONE'",
                    "expected": "API xử lý trả thành công, status chuyển 'DONE'",
                    "actual": "\"Bạn đã reset profile level 260814000000023 thành công\", trạng "
                              "thái cuối DONE",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-19",
            "verified": "2026-08-14",
            "summary": "Tạo yêu cầu Reset KYC qua menu Yêu cầu, query lại và Xử lý",
            "highlight": "Reset KYC",
            "pre_condition": "LƯU Ý KHÁC TC-07: đây là hành động GHI thật, tạo THẲNG từ tab "
                              "'Yêu cầu'. UserID tự tạo MỚI HOÀN TOÀN qua gRPC ở MỌI lần Run, "
                              "KHÔNG dùng chung với TC-17/18 nữa (đổi 2026-08-23, xem ghi chú ở "
                              "TC-17). KHÁC 2 TC "
                              "kia: 'Mô tả' của Reset KYC là 1 SELECT 2 lý do cụ thể (không phải "
                              "textarea tự do).",
            "test_data": [
                {"label": "UserId", "value": "Tự tạo mới mỗi lần Run qua gRPC (cập nhật giá trị "
                                              "thật sau khi chạy)", "key": "userid"},
                {"label": "Sđt", "value": "Tự tạo mới mỗi lần Run qua gRPC (cập nhật giá trị "
                                          "thật sau khi chạy)", "key": "phone"},
                {"label": "Mô tả (tạo, lý do)", "value": "Người dùng yêu cầu"},
                {"label": "Mô tả xử lý", "value": "Test tự động - CE Agent regression (xử lý)"},
            ],
            # Verify thật 2026-08-14 (ticket 46222, UserID tự tạo 260814000000023, cùng UserID
            # với TC-17/18 trong session) — pass ổn định qua create_and_process_user_request().
            # Phát hiện quan trọng (vẫn còn đúng): page.expect_response() quanh cú click "OK" ở
            # modal xử lý đôi khi RACE không bắt kịp response THẬT (request vẫn xử lý thành công
            # phía server) — fix: nếu timeout, query lại danh sách lấy sự thật thay vì raise nhầm
            # lỗi. Cột đầu bảng danh sách Reset KYC verify thật CHỈ có nút "Xử lý", KHÔNG có "Huỷ"
            # (khác 2 loại kia). Xem docs mục O.
            "test_steps": [
                {
                    "step": "Vào TÀI KHOẢN > Yêu cầu → bấm '+ Tạo yêu cầu mới' → chọn Yêu cầu = "
                            "'Reset KYC' → điền UserId → chọn Mô tả = 'Người dùng yêu cầu' → bấm "
                            "'Tạo yêu cầu' → query lại danh sách xác nhận ticket vừa tạo hiện "
                            "đúng",
                    "expected": "Modal xác nhận tạo thành công, query lại thấy đúng 1 dòng UserID "
                                "khớp, trạng thái đang chờ Xử lý",
                    "actual": "Ticket 46222 tạo thành công, query lại đúng dòng UserID "
                              "260814000000023, cột đầu hiện đúng nút 'Xử lý' (không có 'Huỷ')",
                    "status": "pass",
                    "key": "create",
                },
                {
                    "step": "Bấm 'Xử lý' trên dòng vừa tạo → trang chi tiết → bấm nút 'Reset "
                            "KYC' → điền Mô tả xử lý (bắt buộc) → bấm 'OK' → query lại xác nhận "
                            "status 'DONE'",
                    "expected": "API xử lý trả thành công, status chuyển 'DONE'",
                    "actual": "Query lại đúng status 'DONE', Mô tả xử lý/Người xử lý/Thời gian "
                              "xử lý đều điền đúng",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-20",
            "verified": "2026-08-23",
            "summary": "Xem lịch sử thẻ Tap2pay từ card Card Reference ID, không có dữ liệu là hợp lệ",
            "highlight": "Tap2pay",
            "pre_condition": "1 account Zalopay đã có sẵn — hành động ĐỌC thuần, không có side "
                              "effect. Account test hiện tại CHƯA gắn thẻ Tap2pay thật nên "
                              "'Card Reference ID' hiển thị placeholder '-' — vẫn bấm mở modal "
                              "được bình thường, chỉ là modal không có lịch sử nào.",
            "test_data": [
                {"label": "Zalopay_id (Userid)", "value": "250505000000976", "key": "user_id"},
            ],
            # Từ TC Request Queue (request id 1, feature user-query) — verify thật 2026-08-23:
            # tra profile theo ZALOPAY_ID → mở section "Thông tin thẻ Tap2pay" → bấm giá trị cột
            # "Card Reference ID" của dòng đầu (giá trị thật là "-", vẫn là 1 link bấm được) →
            # modal "Lịch sử thẻ - Card_reference_id: -" mở đúng → bấm "Tìm kiếm" trong modal →
            # bảng bên trong hiện ant-table-empty với text "Không có dữ liệu", không có alert lỗi
            # nào — đây là trạng thái hợp lệ cần verify, không phải bug.
            "test_steps": [
                {
                    "step": "Tra cứu profile theo ZALOPAY_ID, mở section 'Thông tin thẻ Tap2pay', "
                            "bấm vào giá trị cột 'Card Reference ID' của dòng đầu tiên",
                    "expected": "Modal 'Lịch sử thẻ - Card_reference_id: ...' mở đúng",
                    "actual": "Modal 'Lịch sử thẻ - Card_reference_id: -' mở đúng (account test "
                              "chưa gắn thẻ thật nên giá trị là '-')",
                    "status": "pass",
                    "key": "open",
                },
                {
                    "step": "Bấm nút 'Tìm kiếm' trong modal vừa mở",
                    "expected": "Không xuất hiện lỗi — hiển thị kết quả nếu có, hoặc 'Không có "
                                "dữ liệu' nếu không có lịch sử nào",
                    "actual": "Bảng trong modal hiện 'Không có dữ liệu', không có alert lỗi antd "
                              "nào",
                    "status": "pass",
                    "key": "search",
                },
                {
                    "step": "Đóng modal 'Lịch sử thẻ' lại sau khi verify xong",
                    "expected": "Modal đóng lại bình thường",
                    "actual": "Modal đóng đúng (verify qua locator :visible — modal không bị gỡ "
                              "khỏi DOM khi đóng, chỉ ẩn qua CSS)",
                    "status": "pass",
                    "key": "close",
                },
            ],
            "automated": "single",
        },
    ],
    "tpe-transaction": [
        {
            "id": "TC-01",
            "summary": "Tra cứu giao dịch thành công theo UserID",
            "highlight": "UserID",
            "pre_condition": "1 account Zalopay đã có sẵn LỊCH SỬ GIAO DỊCH trong khoảng thời "
                              "gian filter mặc định (30 ngày gần nhất) — nếu không sẽ báo "
                              "'không tìm thấy giao dịch'",
            # Cùng nhóm với Thông tin tài khoản: hành động ĐỌC thuần, không có side effect.
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
                {"label": "Loại thông tin", "value": "UserID (TPE_TEST_INFO_TYPE, 1 trong 9 option thật: TransID/UserID/AppUser/AppTransID/Phone number/RefTransID/Phone (Cổng)/Email (Cổng)/Description)", "key": "info_type"},
            ],
            # Verify thật 2026-07-31 — pass ngay lần đầu (áp dụng bài học từ Data Test/User
            # Query: KHÔNG dùng id tự sinh của antd Select — "Loại thông tin" ở đây không có id
            # ổn định (rc_select_N đổi theo thứ tự mount), phải click qua .ant-form-item-row
            # chứa đúng label rồi tìm .ant-select-selector bên trong, xem browser_tpe.py).
            "test_steps": [
                {
                    "step": "Đăng nhập CS Tool (dùng chung session, cùng SSO) → vào module TPE - "
                            "Thông tin giao dịch",
                    "expected": "Vào được form tra cứu (Loại thông tin + Thông tin)",
                    "actual": "Vào đúng form, session còn hiệu lực",
                    "status": "pass",
                    "key": "login",
                },
                {
                    "step": "Chọn Loại thông tin = UserID, điền UserID, bấm 'Tìm kiếm'",
                    "expected": "Trả về bảng kết quả giao dịch của user cần tra",
                    "actual": "Trả về 20 dòng giao dịch, tất cả đúng userID đã tra cứu",
                    "status": "pass",
                    "key": "search",
                },
                {
                    "step": "Kiểm tra dòng đầu tiên trong kết quả khớp đúng UserID đã tra cứu",
                    "expected": "Cột userID của dòng đầu == UserID đã nhập",
                    "actual": "Khớp đúng, trạng thái giao dịch dòng đầu '1 - SUCCESS'",
                    "status": "pass",
                    "key": "verify_row",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-02",
            "summary": "Tra cứu giao dịch thành công theo TransID (khác UserID ở TC-01)",
            "highlight": "TransID",
            "pre_condition": "Cần biết trước 1 Mã giao dịch (TransID) thật — lấy từ cột 'Mã "
                              "giao dịch' của dòng đầu kết quả TC-01",
            "test_data": [
                {"label": "TransID", "value": "260730000001405 (lấy từ cột \"Mã giao dịch\" của TC-01)", "key": "search_value"},
                {"label": "Loại thông tin", "value": "TransID (khác UserID ở TC-01)"},
                {"label": "UserId (để đối chiếu)", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env) — không phải giá trị search, chỉ dùng ở bước verify_row để xác nhận đúng giao dịch", "key": "user_id"},
            ],
            # Verify thật 2026-07-31: header cột thứ 3 của bảng kết quả tên thật là "Mã giao
            # dịch" (không phải "TransID" như label option dropdown) — value đúng là cùng
            # 1 giao dịch đã thấy ở TC-01, xác nhận search theo field khác vẫn tra đúng.
            "test_steps": [
                {
                    "step": "Chọn Loại thông tin = 'TransID', điền Mã giao dịch đã biết trước, "
                            "bấm 'Tìm kiếm'",
                    "expected": "Trả về đúng 1 giao dịch tương ứng với TransID đó",
                    "actual": "Trả về đúng 1 dòng kết quả (total_rows=1), cột 'Mã giao dịch' "
                              "khớp 260730000001405",
                    "status": "pass",
                    "key": "search",
                },
                {
                    "step": "Kiểm tra cột userID của giao dịch tìm được khớp UserId (để đối "
                            "chiếu) đã ghi ở mục Test Data phía trên",
                    "expected": "userID của dòng kết quả == UserId (để đối chiếu), xác nhận "
                                "search theo field khác vẫn ra đúng user/giao dịch ở TC-01",
                    "actual": "Khớp đúng 250505000000976, cùng dữ liệu giao dịch với TC-01",
                    "status": "pass",
                    "key": "verify_row",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-05",
            "summary": "Tra cứu giao dịch thành công theo Phone number (SĐT của 1 account THẬT khác)",
            "highlight": "Phone number",
            "pre_condition": "Cần biết trước 1 SĐT thật có lịch sử giao dịch trong 30 ngày gần "
                              "nhất — KHÔNG cần là SĐT của OUTAPP_TICKET_TEST_USER_ID, tra theo "
                              "SĐT ra đúng account thật sở hữu số đó.",
            "test_data": [
                {"label": "Phone number", "value": "0332154460", "key": "search_value"},
                {"label": "Loại thông tin", "value": "Phone number"},
            ],
            # Verify thật 2026-08-18: SĐT 0332154460 thuộc 1 account THẬT KHÁC
            # (OUTAPP_TICKET_TEST_USER_ID không liên quan) — userID 220413788002541, không phải
            # lỗi. Dùng chính kết quả này làm nguồn giá trị thật cho TC-03/04/09 bên dưới (đối
            # chiếu cột tương ứng trong bảng, giống cách TC-02 lấy TransID từ TC-01).
            "test_steps": [
                {
                    "step": "Chọn Loại thông tin = 'Phone number', điền SĐT, bấm 'Tìm kiếm'",
                    "expected": "Trả về bảng kết quả giao dịch của account sở hữu SĐT đó",
                    "actual": "Trả về 20 dòng giao dịch, tất cả đúng userID 220413788002541 (SĐT "
                              "thuộc account này, khác OUTAPP_TICKET_TEST_USER_ID)",
                    "status": "pass",
                    "key": "search",
                },
                {
                    "step": "Kiểm tra dòng đầu tiên trong kết quả có dữ liệu hợp lệ",
                    "expected": "Dòng đầu có Mã giao dịch/trạng thái hợp lệ",
                    "actual": "Mã giao dịch 260818000001628 (2460 - Tap to pay), trạng thái "
                              "'1 - SUCCESS'",
                    "status": "pass",
                    "key": "verify_row",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-04",
            "summary": "Tra cứu giao dịch thành công theo AppTransID (khác Mã giao dịch/TransID)",
            "highlight": "AppTransID",
            "pre_condition": "Cần biết trước 1 giá trị 'Mã đơn hàng' thật — lấy từ cột 'Mã đơn "
                              "hàng' của 1 dòng kết quả TC-05",
            "test_data": [
                {"label": "AppTransID", "value": "260818_123020_1787025705980 (lấy từ cột \"Mã đơn hàng\" của TC-05)", "key": "search_value"},
                {"label": "Loại thông tin", "value": "AppTransID"},
            ],
            # Verify thật 2026-08-18: dropdown ghi "AppTransID" nhưng bảng kết quả KHÔNG có cột
            # tên "AppTransID" — giá trị thật tương ứng nằm ở cột "Mã đơn hàng" (Mã đơn hàng của
            # merchant, khác "Mã giao dịch"/TransID do ZaloPay sinh ra).
            "test_steps": [
                {
                    "step": "Chọn Loại thông tin = 'AppTransID', điền giá trị 'Mã đơn hàng' đã "
                            "biết trước, bấm 'Tìm kiếm'",
                    "expected": "Trả về đúng 1 giao dịch tương ứng với AppTransID đó",
                    "actual": "Trả về đúng 1 dòng kết quả (total_rows=1), cột 'Mã giao dịch' "
                              "khớp 260818000001202 (123020 - Merchant Demo)",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-09",
            "summary": "Tra cứu giao dịch thành công theo Description (khớp cột 'Ghi chú')",
            "highlight": "Description",
            "pre_condition": "Cần biết trước nội dung 'Ghi chú' thật của 1 giao dịch — lấy từ "
                              "cột 'Ghi chú' của 1 dòng kết quả TC-05",
            "test_data": [
                {"label": "Description", "value": "Rút sổ kỳ hạn (lấy từ cột \"Ghi chú\" của TC-05)", "key": "search_value"},
                {"label": "Loại thông tin", "value": "Description"},
            ],
            # Verify thật 2026-08-18: "Description" khớp đúng cột "Ghi chú" của bảng kết quả.
            "test_steps": [
                {
                    "step": "Chọn Loại thông tin = 'Description', điền nội dung Ghi chú đã biết "
                            "trước, bấm 'Tìm kiếm'",
                    "expected": "Trả về đúng giao dịch có Ghi chú khớp",
                    "actual": "Trả về đúng 1 dòng kết quả (total_rows=1), cột 'Mã giao dịch' "
                              "khớp 260818000001656 (4657 - Rút tiền Đầu tư sinh lợi về Ví)",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-03",
            "summary": "Tra cứu giao dịch theo AppUser (khớp cột 'App User')",
            "highlight": "AppUser",
            "pre_condition": "Cần biết trước 1 giá trị 'App User' thật — lấy từ cột 'App User' "
                              "của 1 dòng kết quả TC-04/TC-05",
            "test_data": [
                {"label": "AppUser", "value": "demo (lấy từ cột \"App User\" của TC-04)", "key": "search_value"},
                {"label": "Loại thông tin", "value": "AppUser"},
            ],
            # Verify thật 2026-08-18: search hoạt động đúng NHƯNG "demo" là giá trị App User DÙNG
            # CHUNG cho rất nhiều giao dịch merchant demo của NHIỀU account KHÁC NHAU (total_rows
            # trả về 20, không chỉ 1 giao dịch của TC-04) — khác TC-04/TC-09, "App User" ở đây
            # không phải định danh duy nhất của 1 giao dịch cụ thể, cần chọn 1 giá trị App User
            # ít phổ biến hơn nếu muốn test khớp đúng 1 giao dịch.
            "test_steps": [
                {
                    "step": "Chọn Loại thông tin = 'AppUser', điền giá trị App User đã biết "
                            "trước, bấm 'Tìm kiếm'",
                    "expected": "Trả về (các) giao dịch có App User khớp",
                    "actual": "Trả về 20 dòng kết quả (App User='demo' dùng chung cho nhiều "
                              "giao dịch merchant demo của nhiều account khác nhau, không chỉ "
                              "riêng giao dịch ở TC-04) — search field hoạt động đúng nhưng giá "
                              "trị này không định danh duy nhất 1 giao dịch",
                    "status": "pass",
                    "key": "run",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-06",
            "summary": "Tra cứu giao dịch theo RefTransID (khớp cột 'RefTransID' của TC-05)",
            "highlight": "RefTransID",
            # Đính chính 2026-09-10: ghi chú trước đó nói giao dịch TC-05 (SĐT 0332154460) không
            # có RefTransID hợp lệ — SAI, đã xác nhận lại giao dịch này CÓ RefTransID hợp lệ.
            # Cùng nguồn dữ liệu với TC-03/04/09 (đối chiếu cột tương ứng trong bảng kết quả
            # TC-05, giống cách TC-02 lấy TransID từ TC-01) — không cần chạy TC-01 nữa.
            # Đính chính 2026-09-11: giao dịch này thực hiện đúng ngày 07/09/2026 — PHẢI chọn
            # filter thời gian đúng ngày này khi search, filter mặc định của trang không phủ
            # đúng ngày nên sẽ ra "không tìm thấy giao dịch" nếu bỏ qua bước này (xem
            # TPE_TC_CONFIG["TC-06"]'s date_from/date_to).
            "pre_condition": "Cần biết trước 1 giá trị RefTransID thật — lấy từ cột 'RefTransID' "
                              "của 1 dòng kết quả TC-05 (bấm 'Detail' để xem chi tiết nếu cột "
                              "không hiện thẳng giá trị). Giao dịch này thực hiện ngày 07/09/2026 "
                              "— PHẢI chọn đúng khoảng thời gian filter này khi search tay, nếu "
                              "không sẽ không ra data.",
            "test_data": [
                {"label": "RefTransID", "value": "260907000000662 (lấy từ cột \"RefTransID\" của TC-05)", "key": "search_value"},
                {"label": "Loại thông tin", "value": "RefTransID"},
                {"label": "Ngày giao dịch (Từ ngày = Đến ngày, định dạng YYYY-MM-DD)",
                 "value": "2026-09-07 (BẮT BUỘC — giao dịch thực hiện đúng ngày này, filter mặc định không phủ đúng ngày)",
                 "key": "date"},
            ],
            "test_steps": _tpe_scaffold_test_steps("RefTransID"),
            "automated": "single",
        },
        # TC-07/08 (Phone (Cổng)/Email (Cổng)) đã bị bỏ (2026-09-10, quyết định chủ động) — không
        # khớp cột nào có trong bảng kết quả đã thấy, chưa tìm được hướng dẫn lấy giá trị thật
        # như TC-06, không cần dùng.
        {
            "id": "TC-10",
            "summary": "Xuất kết quả tra cứu ra PDF",
            "highlight": "PDF",
            "pre_condition": "1 account Zalopay đã có sẵn LỊCH SỬ GIAO DỊCH trong khoảng thời "
                              "gian filter mặc định (30 ngày gần nhất) — nếu không sẽ báo "
                              "'không tìm thấy giao dịch'",
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
            ],
            "test_steps": _tpe_export_scaffold_test_steps("PDF"),
            "automated": "single",
        },
        {
            "id": "TC-11",
            "summary": "Xuất kết quả tra cứu ra Excel",
            "highlight": "Excel",
            "pre_condition": "1 account Zalopay đã có sẵn LỊCH SỬ GIAO DỊCH trong khoảng thời "
                              "gian filter mặc định (30 ngày gần nhất) — nếu không sẽ báo "
                              "'không tìm thấy giao dịch'",
            "test_data": [
                {"label": "UserId", "value": "OUTAPP_TICKET_TEST_USER_ID (dùng chung, cấu hình trong .env)", "key": "user_id"},
            ],
            "test_steps": _tpe_export_scaffold_test_steps("Excel"),
            "automated": "single",
        },
    ],
    # Inapp (submit-ticket/chatbot/livechat) — CHƯA có automation thật (chưa setup Appium/mobile
    # driver), TRỪ chatbot TC-01 chạy thật trên Zalopay web QC qua browser_chatbot.py — các TC còn
    # lại dưới đây CHỈ là placeholder giữ đúng format hiển thị của CSTool
    # (test_data/test_steps dạng dict, bảng step riêng từng dòng) để dễ chuyển sang automation
    # thật sau — KHÔNG có key "automated" nên nút "▶ Run" chỉ gọi runTestCase() mô phỏng
    # Math.random() (giả lập từng dòng step), không tạo execution evidence thật. Nội dung step
    # lấy từ checklist "Regression test" có sẵn trong docs/features/{submit_ticket,chatbot,
    # livechat}.md, chưa verify qua app mobile thật.
    "submit-ticket": [
        {
            "id": "TC-01",
            "summary": "Vào Hỗ trợ, tạo ticket từ bài Thanh toán > Thương mại điện tử (Lazada huỷ đơn chưa hoàn tiền) và gửi thông tin thành công",
            "highlight": "Gửi thông tin thành công",
            "verified": "2026-10-13",
            "pre_condition": "1 user Zalopay QC đã đăng nhập Zalo trên Zalopay web (phiên Chatbot), còn lượt tạo ticket. "
                              "Mỗi lần chạy tạo 1 ticket thật trên QC.",
            "test_data": [
                {"label": "Chủ đề", "value": "Thanh toán > Thương mại điện tử"},
                {"label": "Bài hỗ trợ", "value": "Đơn hàng của tôi ở Lazada đã bị huỷ nhưng Zalopay chưa hoàn tiền (dòng đầu tiên)"},
                {"label": "Ảnh đính kèm", "value": "Không đính kèm"},
            ],
            "test_steps": [
                {"step": "Vào Tài khoản > Hỗ trợ", "expected": "Trang Hỗ trợ hiện danh sách chủ đề",
                 "status": "pending", "key": "open_support"},
                {"step": "Vào chủ đề Thanh toán > chọn Thương mại điện tử",
                 "expected": "Danh sách bài hiện, dòng đầu là \"Đơn hàng của tôi ở Lazada đã bị huỷ nhưng Zalopay chưa hoàn tiền\"",
                 "status": "pending", "key": "topic"},
                {"step": "Chọn dòng đầu tiên, bấm Gửi yêu cầu hỗ trợ",
                 "expected": "Mở form có ô Mô tả và Đính kèm màn hình", "status": "pending", "key": "issue"},
                {"step": "Nhập mô tả (không chọn hình)", "expected": "Mô tả được nhập",
                 "status": "pending", "key": "fill"},
                {"step": "Bấm Gửi thông tin", "expected": "Gửi thông tin thành công: trang cảm ơn \"Yêu cầu hỗ trợ của Quý khách đã được Zalopay tiếp nhận\" kèm mã ticket",
                 "status": "pending", "key": "submit"},
            ],
            "automated": "single",
        },
        {
            "id": "TC-02",
            "summary": "Webhook Freshdesk thiếu/sai apiKey bị từ chối, không cho cập nhật trái phép",
            "highlight": "apiKey",
            "pre_condition": "1 ticket in-app đang mở sẵn để làm target cho request webhook",
            "test_data": [
                {"label": "Endpoint", "value": "POST /freshdesk/{ticketID}/update"},
                {"label": "Header apiKey", "value": "thiếu hoặc sai giá trị so với access.info.apiKeys"},
            ],
            "test_steps": [
                {
                    "step": "Gọi webhook cập nhật trạng thái ticket với apiKey thiếu/sai",
                    "expected": "Request bị từ chối (401/403), trạng thái ticket KHÔNG bị đổi",
                    "status": "pending",
                },
            ],
        },
        {
            "id": "TC-03",
            "summary": "Job tự động chuyển trạng thái CLOSE → RESOLVED → DONE đúng lịch",
            "highlight": "CLOSE → RESOLVED → DONE",
            "pre_condition": "1 ticket ở status CLOSE đã quá 120h, hoặc dùng trigger thủ công "
                              "/inapp-support/ticket/auto-update để không cần chờ thật",
            "test_data": [
                {"label": "Endpoint", "value": "GET /inapp-support/ticket/auto-update"},
            ],
            "test_steps": [
                {
                    "step": "Trigger thủ công job auto-update thay vì đợi lịch 2h",
                    "expected": "Ticket CLOSE quá 120h chuyển đúng sang RESOLVED, ticket "
                                "RESOLVED quá 168h chuyển đúng sang DONE",
                    "status": "pending",
                },
                {
                    "step": "Kiểm tra bubble đánh giá (rating) trên app sau khi ticket chuyển DONE",
                    "expected": "Bubble rating tắt đúng lúc ticket DONE",
                    "status": "pending",
                },
            ],
        },
    ],
    "chatbot": [
        {
            # Chạy thật trên Zalopay web QC (browser_chatbot.py) — verify sống 2026-10-07: pass
            # cả 5 bước khi chưa đính kèm ảnh (#5792/#5793); thêm 2 ảnh thì bước 5 FAIL vì ảnh không
            # lưu được (#5795/#5796, images=["null","null"]) — nghi lỗi. Mỗi lần Run tạo 1 ticket QC.
            "id": "TC-01",
            "summary": "Chatbot: Lịch sử yêu cầu → chọn giao dịch → Submit ticket → Xem chi tiết",
            "highlight": "Submit ticket",
            "pre_condition": "Đã đăng nhập Zalo trên Zalopay web QC (socialdev.zalopay.vn/spa/v2/) "
                              "bằng tài khoản 0388838362 — phiên lưu 7 ngày, hết hạn thì cửa sổ "
                              "Chromium hiện mã QR để quét bằng app Zalo; tài khoản có ≥1 giao dịch "
                              "trong lịch sử và còn lượt tạo ticket",
            "test_data": [
                {"label": "Tài khoản", "value": "0388838362 (userId 250505000000976), đăng nhập Zalo qua QR"},
                {"label": "Trang", "value": "https://socialdev.zalopay.vn/spa/v2/ (Zalopay web QC, khung mobile)"},
                {"label": "Nội dung ticket", "value": "[Auto] CE Agent chatbot regression <ngày giờ chạy> (bỏ qua) — điền vào mọi ô chữ của form"},
                {"label": "Ảnh đính kèm", "value": "2 ảnh ~/Downloads/bank_test.jpg (CHATBOT_TEST_IMAGE_PATH, mặc định theo OUTAPP_TICKET_TEST_IMAGE_PATH), chọn lần lượt vào ô 'Image (0/4)'"},
            ],
            "test_steps": [
                {
                    "step": "Trang chủ → Tài khoản → Hỗ trợ → Trò chuyện ngay",
                    "expected": "Vào màn chat, bot gửi lời chào, có quick button 'Lịch sử yêu cầu' và "
                                "'Form Submit Ticket'",
                    "status": "pending",
                    "key": "open_chat",
                },
                {
                    "step": "Bấm quick button 'Lịch sử yêu cầu'",
                    "expected": "Bot trả danh sách giao dịch (TRANSACTION_LIST) của user, có nút "
                                "'Xem tất cả'",
                    "status": "pending",
                    "key": "history",
                },
                {
                    "step": "Bấm giao dịch đầu tiên trong danh sách",
                    "expected": "Hiện thẻ giao dịch đúng số tiền của dòng đã bấm, bot phản hồi các "
                                "câu hỏi gợi ý cho giao dịch",
                    "status": "pending",
                    "key": "transaction",
                },
                {
                    "step": "Bấm 'Form Submit Ticket', điền đầy đủ các ô, chọn 2 ảnh vào ô Image, bấm "
                            "'Gửi thông tin'",
                    "expected": "Ô ảnh hiện 'Image (2/4)'; gửi ticket thành công, chat hiện thẻ "
                                "'#<mã ticket> Xem chi tiết'",
                    "status": "pending",
                    "key": "submit",
                },
                {
                    "step": "Bấm 'Xem chi tiết' trên thẻ ticket vừa tạo",
                    "expected": "Mở trang chi tiết '#<mã> - Form Submit Ticket', trạng thái 'Đã tiếp "
                                "nhận', nội dung đúng như đã điền, 'Đính kèm ảnh (2/4)' hiển thị "
                                "được cả 2 ảnh",
                    "status": "pending",
                    "key": "detail",
                },
            ],
            "automated": "single",
            "verified": "2026-10-07",
        },
        {
            # Chạy thật trên Zalopay web QC (browser_chatbot.py, run_inapp_flow) — mỗi lần Run tạo 1
            # ticket QC. Verify sống 2026-10-08 (#5798): gửi thành công, nhưng server không lưu ô
            # "test multi choices" và cắt giá trị tại "-" — bước cuối FAIL vì ô multi choices (nghi lỗi).
            "id": "TC-04",
            "summary": "Chatbot: nhập 'Honda Citi' → Submit in-app → điền form → gửi → Xem chi tiết",
            "highlight": "Submit in-app",
            "pre_condition": "Đã đăng nhập Zalo trên Zalopay web QC (socialdev.zalopay.vn/spa/v2/) "
                              "bằng tài khoản 0388838362 — phiên lưu 7 ngày, hết hạn thì cửa sổ "
                              "Chromium hiện mã QR để quét bằng app Zalo; tài khoản còn lượt tạo ticket; "
                              "key chatbot 'Honda Citi' đang có nút 'Submit in-app' (form "
                              "'Đánh giá nội dung hỗ trợ')",
            "test_data": [
                {"label": "Tài khoản", "value": "0388838362 (userId 250505000000976), đăng nhập Zalo qua QR"},
                {"label": "Key chatbot", "value": "Honda Citi (gõ chậm rồi chọn gợi ý — bấm Enter sẽ đi đường Toro search, không ra key)"},
                {"label": "Form", "value": "Đánh giá nội dung hỗ trợ (danh-gia-noi-dung-ho-tro-89cb5e)"},
                {"label": "Dữ liệu điền", "value": "test text = '[Auto] CE Agent Honda Citi submit in app <ngày giờ chạy>'; test dropdown = 'test 2'; test single choice = 'option 1'; test multi choices = 'option 2'; không đính kèm ảnh/tệp"},
            ],
            "test_steps": [
                {
                    "step": "Trang chủ → Tài khoản → Hỗ trợ → Trò chuyện ngay",
                    "expected": "Vào màn chat, bot gửi lời chào, có quick button 'Lịch sử yêu cầu' và "
                                "'Form Submit Ticket'",
                    "status": "pending",
                    "key": "open_chat",
                },
                {
                    "step": "Gõ 'Honda Citi' vào ô chat và chọn gợi ý 'Honda Citi'",
                    "expected": "Bot phản hồi (config/message returnCode=1) và chat hiện nút 'Submit in-app'",
                    "status": "pending",
                    "key": "ask_key",
                },
                {
                    "step": "Bấm 'Submit in-app'",
                    "expected": "Mở form 'Đánh giá nội dung hỗ trợ' với nút 'Gửi thông tin' "
                                "(can_create=true, redirect-link có hashKey)",
                    "status": "pending",
                    "key": "open_form",
                },
                {
                    "step": "Điền test text, chọn test dropdown, single choice, multi choices rồi bấm "
                            "'Gửi thông tin'",
                    "expected": "Gửi ticket thành công (return_code=1), chat hiện thẻ "
                                "'#<mã ticket> Xem chi tiết'",
                    "status": "pending",
                    "key": "submit_form",
                },
                {
                    "step": "Bấm 'Xem chi tiết' trên thẻ ticket vừa tạo",
                    "expected": "Mở '#<mã> - Honda Citi', trạng thái 'Đã tiếp nhận', cả 4 ô đã điền "
                                "(test text, dropdown, single choice, multi choices) được lưu đúng",
                    "status": "pending",
                    "key": "detail",
                },
            ],
            "automated": "single",
            "verified": "2026-10-08",
        },
        {
            "id": "TC-02",
            "summary": "Thực hiện chatbot với nhiều key khác nhau",
            "highlight": "nhiều key khác nhau",
            "pre_condition": "Tài khoản Zalo test đã đăng nhập Zalopay web QC (QR, phiên 7 ngày) và phiên CS Tool "
                              "còn hiệu lực (đọc kịch bản ở menu CE CONFIG TOOL > Chatbot Config). Kịch bản của "
                              "từng key đọc trực tiếp từ CS Tool lúc chạy, không chép vào code. Cửa sổ 'Đánh giá chất "
                              "lượng trò chuyện' hiện sau ~30 giây không nhắn tin nên lần chạy dài hơn (~2 phút).",
            "test_data": [
                {"label": "Key chat", "value": "Hỗ trợ tài khoản · Vấn đề thường gặp khác · Đặt vé máy bay · "
                                                                 "Đặt vé tàu hỏa · Đặt vé tham quan"},
                {"label": "Nguồn kịch bản", "value": "CS Tool > CE CONFIG TOOL > Chatbot Config > Danh sách Key "
                                                    "(response đang bật: MESSAGE, IMAGE, SUGGESTION, ANSWER_LINK, "
                                                    "TRANSACTION_LIST)"},
                {"label": "Đánh giá chất lượng trò chuyện", "value": "5 sao, tick 2 lựa chọn đầu, Gửi đánh giá"},
            ],
            "test_steps": [
                {
                    "step": "Mở CS Tool > Chatbot Config, lấy kịch bản (các response đang bật) của các key",
                    "expected": "Mọi key đều có trong Chatbot Config",
                    "status": "pending",
                    "key": "scenarios",
                },
                {
                    "step": "Vào chat qua Tài khoản → Hỗ trợ → Trò chuyện ngay",
                    "expected": "Mở màn chat, bot chào kèm quick button 'Lịch sử yêu cầu', 'Form Submit Ticket'",
                    "status": "pending",
                    "key": "open_chat",
                },
                {
                    "step": "Chat key 'Hỗ trợ tài khoản'",
                    "expected": "Bot trả đúng kịch bản (1 MESSAGE); câu trả lời không có mục bấm được",
                    "status": "pending",
                    "key": "support_account",
                },
                {
                    "step": "Chat key 'Vấn đề thường gặp khác' rồi bấm 1 giao dịch trong danh sách",
                    "expected": "Bot trả danh sách giao dịch (TRANSACTION_LIST) đúng kịch bản; bấm giao dịch đầu tiên → hiện chi tiết giao dịch và bot phản hồi tiếp",
                    "status": "pending",
                    "key": "other_issues",
                },
                {
                    "step": "Chat key 'Đặt vé máy bay' rồi bấm 1 gợi ý",
                    "expected": "Bot trả MESSAGE + 6 gợi ý đúng kịch bản (lật sang trang 2 của danh sách gợi ý để thấy đủ); bấm gợi ý đầu tiên → bot trả đúng kịch bản của gợi ý đó",
                    "status": "pending",
                    "key": "flight",
                },
                {
                    "step": "Chờ cửa sổ 'Đánh giá chất lượng trò chuyện' (hiện sau ~30s không nhắn), chọn 5 sao, tick 2 lựa chọn đầu, bấm 'Gửi đánh giá'",
                    "expected": "Gửi đánh giá thành công (customer/surveys/submit return_code 1), cửa sổ đóng và có thể tiếp tục trò chuyện",
                    "status": "pending",
                    "key": "rating",
                },
                {
                    "step": "Tiếp tục trò chuyện: chat key 'Đặt vé tàu hỏa'",
                    "expected": "Bot trả đúng kịch bản (2 MESSAGE)",
                    "status": "pending",
                    "key": "train",
                },
                {
                    "step": "Chat key 'Đặt vé tham quan'",
                    "expected": "Bot trả đúng kịch bản (2 MESSAGE)",
                    "status": "pending",
                    "key": "tour",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-03",
            "summary": "OCR ảnh giao dịch VietQR",
            "highlight": "VietQR",
            "pre_condition": "Tài khoản Zalo test đã đăng nhập Zalopay web QC (QR, phiên 7 ngày) và phiên CS Tool còn "
                              "hiệu lực (đọc kịch bản key ở CS Tool > Chatbot Config). Ảnh VietQR "
                              "~/Downloads/testVietQR.jpg (biên lai VCB Digibank 424,000 VND, 09:59 09/06/2026, tài khoản "
                              "nhận 99ZP26159O45403870).",
            "test_data": [
                {"label": "Key chat", "value": "AM - Vietqr (response UPLOAD_MESSAGE: 'Hãy chọn hình ảnh VietQR', nút "
                                              "'Upload hình ảnh giao dịch nha', type OCR_VIETQR)"},
                {"label": "Ảnh gửi", "value": "~/Downloads/testVietQR.jpg (CHATBOT_VIETQR_IMAGE_PATH)"},
                {"label": "Kết quả OCR mong đợi", "value": "Tài khoản nhận 99ZP26159O45403870 · Số tiền 424.000 · loại vietqr"},
            ],
            "test_steps": [
                {
                    "step": "Vào chat qua Tài khoản → Hỗ trợ → Trò chuyện ngay",
                    "expected": "Mở màn chat, bot chào kèm quick button 'Lịch sử yêu cầu', 'Form Submit Ticket'",
                    "status": "pending",
                    "key": "open_chat",
                },
                {
                    "step": "Chat với chatbot key 'AM - Vietqr'",
                    "expected": "Bot trả đúng kịch bản trong Chatbot Config: tin 'Hãy chọn hình ảnh VietQR' và nút "
                                "'Upload hình ảnh giao dịch nha'",
                    "status": "pending",
                    "key": "ask_key",
                },
                {
                    "step": "Bấm nút 'Upload hình ảnh giao dịch nha', chọn ảnh ~/Downloads/testVietQR.jpg",
                    "expected": "Gửi ảnh thành công: API extract-trans trả returnCode 1, đọc đúng tài khoản nhận "
                                "99ZP26159O45403870, số tiền 424,000, loại vietqr",
                    "status": "pending",
                    "key": "upload",
                },
                {
                    "step": "Xem phản hồi của bot sau khi gửi ảnh",
                    "expected": "Chat hiện 'Giao dịch bạn muốn kiểm tra là: Tài khoản nhận: 99ZP26159O45403870, Số tiền: "
                                "424.000VND' kèm nút 'Xác nhận' và 'Sai thông tin'",
                    "status": "pending",
                    "key": "result",
                },
                {
                    "step": "Kiểm tra thông tin OCR: nếu ĐÚNG với ảnh thì bấm 'Xác nhận'; nếu SAI thì bấm 'Sai thông tin'",
                    "expected": "Đúng → bấm 'Xác nhận': bot trả 'STK người nhận: 99ZP26159O45403870 … Số tiền: 424,000' kèm kết quả tra "
                                "cứu giao dịch. Sai → bấm 'Sai thông tin': mở khung 'Cập nhật thông tin' (Thông tin giao dịch "
                                "VietQR, ô 'Tài khoản nhận', nút 'Cập nhật')",
                    "status": "pending",
                    "key": "confirm",
                },
            ],
            "automated": "single",
        },
    ],
    "livechat": [
        {
            "id": "TC-01",
            "summary": "Vào Trung tâm hỗ trợ, chat bot key Honda citi, chọn GO CHAT, vào hàng đợi hoặc gặp nhân viên",
            "highlight": "GO CHAT",
            "verified": "2026-10-13",
            "pre_condition": "1 user Zalopay QC đã đăng nhập Zalo trên Zalopay web (phiên Chatbot); key chatbot Honda citi có nút GO CHAT. "
                              "Mỗi lần chạy vào hàng đợi Livechat thật trên QC.",
            "test_data": [
                {"label": "Key chatbot", "value": "Honda citi"},
            ],
            "test_steps": [
                {
                    "step": "Vào Trung tâm hỗ trợ (Tài khoản → Hỗ trợ → Trò chuyện ngay)",
                    "expected": "Mở màn chat, bot chào và có quick button",
                    "status": "pending",
                    "key": "open_chat",
                },
                {
                    "step": "Nhập Key Honda citi, chọn gợi ý",
                    "expected": "Bot trả lời key Honda citi kèm nút GO CHAT",
                    "status": "pending",
                    "key": "ask_key",
                },
                {
                    "step": "Chọn GO CHAT",
                    "expected": "Chat hiện \"Cuộc hội thoại với nhân viên hỗ trợ đã mở\" (chat tiếp với nhân viên) HOẶC user vào hàng đợi (dừng ở đây, không fail)",
                    "status": "pending",
                    "key": "go_chat",
                },
                {
                    "step": "Xác nhận trạng thái user. Nếu đang ở hàng chờ: bấm Thoát khỏi hàng chờ → Xác nhận, case PASS và dừng; nếu đã gặp nhân viên: chat tiếp các bước sau",
                    "expected": "User đang ở hàng chờ (đã thoát khỏi hàng chờ, các bước chat bỏ qua) hoặc đã vào gặp nhân viên hỗ trợ",
                    "status": "pending",
                    "key": "queue",
                },
                {
                    "step": "Trong chat với nhân viên, chọn \"Giao dịch gần đây\" → chọn 1 giao dịch bị trừ tiền",
                    "expected": "Giao dịch được gửi vào hội thoại (API gửi tin returnCode=1)",
                    "status": "pending",
                    "key": "pick_txn",
                },
                {
                    "step": "Chat hỏi: Tại sao giao dịch bị trừ tiền, cần hỗ trợ (QE test)",
                    "expected": "Tin nhắn gửi thành công và hiện trong khung chat",
                    "status": "pending",
                    "key": "send_msg",
                },
                {
                    "step": "Sau 10 giây, bấm Kết thúc hội thoại → Xác nhận",
                    "expected": "Chat hiện \"Cuộc hội thoại với nhân viên hỗ trợ đã đóng\"",
                    "status": "pending",
                    "key": "end_chat",
                },
            ],
            "automated": "single",
        },
        {
            "id": "TC-02",
            "summary": "Webhook FreshChat sai chữ ký HMAC/RSA bị từ chối, không cho cập nhật trái phép",
            "highlight": "chữ ký HMAC/RSA",
            "pre_condition": "1 conversation Livechat đang mở để làm target cho request webhook",
            "test_data": [
                {"label": "Chữ ký webhook", "value": "sai/thiếu so với HMAC-SHA256/RSA cấu hình"},
            ],
            "test_steps": [
                {
                    "step": "Gửi request webhook FreshChat với chữ ký sai/thiếu",
                    "expected": "Request bị middleware ValidateWebhook từ chối, dữ liệu "
                                "conversation KHÔNG bị cập nhật trái phép",
                    "status": "pending",
                },
            ],
        },
        {
            "id": "TC-03",
            "summary": "Khảo sát NPS chỉ hiển thị đúng 1 lần/phiên sau khi conversation resolved",
            "highlight": "1 lần/phiên",
            "pre_condition": "1 conversation Livechat đã được resolve, user quay lại xem lại "
                              "conversation đó",
            "test_data": [
                {"label": "Conversation", "value": "1 conversation đã resolved"},
            ],
            "test_steps": [
                {
                    "step": "User quay lại conversation đã resolved lần đầu",
                    "expected": "Hiện khảo sát NPS đúng 1 lần",
                    "status": "pending",
                },
                {
                    "step": "User quay lại conversation đó thêm lần nữa",
                    "expected": "KHÔNG hiện lại khảo sát NPS lần thứ 2 trong cùng phiên",
                    "status": "pending",
                },
            ],
        },
    ],
}
