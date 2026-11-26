"""Cấu hình case theo từng TC của Quản lý chứng từ và Thu hồi tiền."""
from automation import browser_outapp as bosvc


# Cấu hình automation riêng từng TC cho 7 request type của Out-App Ticket (đều dùng chung 1
# modal/luồng tạo ticket theo docs/features/outapp_ticket.md) — dùng bởi cả routes automation
# (app.py, phía dưới) lẫn REGRESSION_CASES scaffold cho TC-02..07 ngay dưới đây, để không lặp
# lại request_type_label/expected_final_status ở 2 chỗ dễ lệch nhau.
#
# request_type_label phải khớp ĐÚNG text option trong dropdown "Loại yêu cầu" của CS Tool thật
# (chỉ "Xác minh chính chủ"/"Reset PIN" đã verify khớp, 2026-07-30). bank_source_label="Lịch sử
# giao dịch ngân hàng" cho TẤT CẢ (verify thật 2026-07-30 qua TC-02: bước "Cung cấp chứng từ →
# Xác minh nguồn gốc số dư Ví" là màn hình CHUNG của mọi request type, không riêng gì Xác minh
# chính chủ như suy đoán ban đầu — chỉnh lại nếu 1 loại nào đó hoá ra KHÔNG có bước này khi verify).
# expected_final_status là trạng thái ticket sau khi CS bấm "Chấp thuận" — mặc định đoán "Hoàn
# thành" giống Reset PIN/Xác minh chính chủ (2 loại được docs xác nhận không gọi API khi hoàn
# tất), TRỪ Thanh lý số dư ví (đi qua "Chờ Thanh lý số dư" theo docs) — các giá trị "đoán" còn
# lại (TC-03,04,06,07) CHƯA verify thật, cần chỉnh lại sau khi chạy live qua UI.
OUTAPP_TC_CONFIG = {
    "TC-01": {
        "reuse_user": True,  # Xác minh chính chủ: tạo user 1 lần theo hồ sơ rồi tái dùng (outapp_fixture.get_or_create_user)
        "ui_expect": {"bank_frames": 3, "device_field": True, "id_and_selfie": True},
        "request_type_label": "Xác minh chính chủ",
        "request_type_enum": "VERIFY_IDENTITY",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Hoàn thành",
        # pre_condition không cần ở đây — TC-01 tự khai trong REGRESSION_CASES (dữ liệu đã verify
        # thật, không sinh từ scaffold như TC-02..07).
    },
    "TC-02": {
        "user_profile": {"bank_count": 1},  # chỉ cần user đã eKYC link 1 bank (ví mặc định 300.000đ)
        "request_type_label": "Reset PIN",
        "request_type_enum": "RESET_PIN",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Hoàn thành",
        "pre_condition": "1 account Zalopay đã có sẵn, cần Reset PIN",
    },
    "TC-03": {
        "user_profile": {"bank_count": 1},  # chỉ cần user đã eKYC link 1 bank (ví mặc định 300.000đ)
        "request_type_label": "Tái sử dụng số điện thoại",
        "request_type_enum": "PHONE_RECYCLING",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Hoàn thành",
        "pre_condition": "1 account Zalopay đã có sẵn, cần tái sử dụng số điện thoại đã đổi",
        # Verify thật 2026-07-30: giai đoạn upload ảnh của loại này có THÊM 1 field text bắt
        # buộc "Số điện thoại cần đăng ký Zalopay" (không có ở TC-01/02) — thiếu field này thì
        # 'Tiếp tục' bị validate chặn, không gửi request nào. Xem _fill_extra_text_fields().
        "extra_fields": {"Nhập thông tin số điện thoại": bosvc.DEFAULT_TEST_PHONE_NUMBER},
    },
    "TC-04": {
        "user_profile": {"bank_count": 1},  # chỉ cần user đã eKYC link 1 bank (ví mặc định 300.000đ)
        "request_type_label": "Mở khóa tài khoản",
        "request_type_enum": "UNLOCK_ACCOUNT",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Hoàn thành",
        "pre_condition": "1 account Zalopay đã có sẵn đang bị khoá, cần mở khoá tài khoản",
        # Thêm 2026-08-11: OUTAPP_TICKET_TEST_USER_ID dùng chung cho MỌI TC khác nên trước đây
        # không thể verify hết TC-04 (account không thực sự bị khoá — xem docs/features/
        # outapp_ticket.md mục D). Tự động khoá account qua trang "Thông tin tài khoản" (TÀI
        # KHOẢN > Thông tin > "Tạo yêu cầu" > Yêu cầu = "Khóa tài khoản") NGAY TRƯỚC bước ①, rồi
        # tự tạo lại yêu cầu "Mở khóa tài khoản" qua CHÍNH trang đó SAU bước ③ (bất kể ③ pass hay
        # fail) để luôn trả account dùng chung về trạng thái hoạt động cho các TC khác chạy sau —
        # xem browser_userquery.py::create_account_request().
        "lock_before_create": True,
        "unlock_after_approve": True,
    },
    "TC-05": {
        # User tạo 1 lần (KYC + NFC + link 1 bank + ví 300.000đ) rồi tái dùng; mỗi lần chạy sau chỉ
        # nạp thêm 300.000đ vào Ví (Thanh lý về Bank làm hao số dư).
        "reuse_user": True,
        # ③ từng báo OTE_LIQUIDATE_BALANCE_FAIL ("Liquidate balance fail") ở phía backend ngày 2026-10-12;
        # dev đã sửa (xác nhận của người vận hành 2026-10-13) nên không cần điều kiện đặc biệt nào của user
        # (tuổi/tên eKYC chỉ là phỏng đoán sai lúc dò lỗi) — chỉ cần user KYC + NFC + 1 bank + ví.
        "user_profile": {"bank_count": 1, "amount": 300000},
        "topup_on_reuse": 300000,
        "liquidate_bank": "Bản Việt",
        "liquidate_full_name": "NGUYEN VAN THU",
        "liquidate_account_no": "40273704308050",
        "approve_settle_seconds": 10,  # IBFT bất đồng bộ: chờ 10s rồi tải lại chi tiết để lấy Trạng thái
        "request_type_label": "Thanh lý số dư",  # verify thật 2026-07-30 — dropdown KHÔNG có chữ "ví"
        "request_type_enum": "LIQUIDATE_BALANCE",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Hoàn thành",  # phương án "Bank" → IBFT trực tiếp → "Hoàn thành"
        "liquidate_option": "Thanh lý về Bank",
        "pre_condition": "User tạo 1 lần (KYC + NFC + link 1 bank + ví 300.000đ), tái dùng ở các lần chạy sau "
                          "và chỉ nạp thêm 300.000đ vào Ví; Thanh lý về ngân hàng Bản Việt (STK "
                          "40273704308050, chủ TK NGUYEN VAN THU); verify sống 2026-10-12.",
    },
    "TC-06": {
        "request_type_label": "Đóng tài khoản",
        "request_type_enum": "CLOSE_ACCOUNT",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Hoàn thành",  # phương án "Bank" → IBFT trực tiếp → "Hoàn thành"
        "liquidate_option": "Thanh lý về Bank",
        "pre_condition": "1 account Zalopay đã có sẵn, cần đóng tài khoản — verify thật "
                          "2026-08-14: \"Đóng tài khoản\" đi qua ĐÚNG sub-flow \"Xác minh nguồn "
                          "gốc số dư Ví\" giống hệt \"Thanh lý số dư\" (cùng màn hình, cùng 3 "
                          "phương án Bank/Ví mới/Từ bỏ — xem TC-10/TC-11 cho 2 phương án còn "
                          "lại), nên rất có thể cùng điều kiện + cùng bị chặn ở check-low-balance/"
                          "check-map-bank như TC-05/08/09 (eKYC dưới 16 tuổi + balance > 0) — "
                          "CHƯA verify hết tới cuối để xác nhận chắc chắn.",
    },
    "TC-07": {
        "user_profile": {"bank_count": 1},  # chỉ cần user đã eKYC link 1 bank (ví mặc định 300.000đ)
        "request_type_label": "Trust Thẻ",  # verify thật 2026-07-30 — dropdown ghi "Trust Thẻ", không phải "Xác thực thẻ"
        "request_type_enum": "TRUST_CARD",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Hoàn thành",
        "pre_condition": "1 account Zalopay đã có sẵn, cần xác thực thẻ",
    },
    "TC-08": {
        # User tạo 1 lần (KYC + NFC + link 1 bank + ví 1.000đ) rồi tái dùng; mỗi lần chạy sau chỉ nạp
        # thêm 1.000đ vào Ví. Thanh lý về Ví mới (SĐT bên dưới) → ticket "Chờ Thanh lý số dư" + link
        # sang ticket Thu hồi, duyệt thu hồi xong thì ticket Thanh lý chuyển "Hoàn thành".
        "reuse_user": True,
        "user_profile": {"bank_count": 1, "amount": 1000},
        "topup_on_reuse": 1000,
        "liquidate_phone": "0388838362",
        "request_type_label": "Thanh lý số dư",
        "request_type_enum": "LIQUIDATE_BALANCE",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Chờ thanh lý số dư",  # phương án "Ví mới" → tạo link Thu hồi nối tiếp
        "recovery_approve": True,  # duyệt ticket Thu hồi nối tiếp rồi verify ticket Thanh lý "Hoàn thành"
        "liquidate_option": "Thanh lý về Ví mới",
        "pre_condition": "Cùng điều kiện/giới hạn automation với TC-05 (eKYC dưới 16 tuổi + "
                          "balance > 0), chỉ khác phương án chọn ở bước xử lý — xem ghi chú ở "
                          "TC-05.",
    },
    "TC-09": {
        "request_type_label": "Thanh lý số dư",
        "request_type_enum": "LIQUIDATE_BALANCE",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Chờ thanh lý số dư",  # phương án "Từ bỏ" → tạo link Thu hồi nối tiếp
        "liquidate_option": "Từ bỏ số dư",
        "pre_condition": "Cùng điều kiện/giới hạn automation với TC-05 (eKYC dưới 16 tuổi + "
                          "balance > 0), chỉ khác phương án chọn ở bước xử lý — xem ghi chú ở "
                          "TC-05.",
    },
    "TC-10": {
        "request_type_label": "Đóng tài khoản",
        "request_type_enum": "CLOSE_ACCOUNT",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Chờ Thanh lý số dư",  # phương án "Ví mới" → tạo link Thu hồi nối tiếp
        "liquidate_option": "Thanh lý về Ví mới",
        "pre_condition": "Cùng điều kiện/giới hạn automation với TC-06 (đi qua sub-flow Thanh lý "
                          "số dư trước khi đóng tài khoản), chỉ khác phương án chọn — xem ghi chú "
                          "ở TC-06.",
    },
    "TC-11": {
        "request_type_label": "Đóng tài khoản",
        "request_type_enum": "CLOSE_ACCOUNT",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Chờ Thanh lý số dư",  # phương án "Từ bỏ" → tạo link Thu hồi nối tiếp
        "liquidate_option": "Từ bỏ số dư",
        "pre_condition": "Cùng điều kiện/giới hạn automation với TC-06 (đi qua sub-flow Thanh lý "
                          "số dư trước khi đóng tài khoản), chỉ khác phương án chọn — xem ghi chú "
                          "ở TC-06.",
    },
    "TC-12": {
        "reuse_user": True,  # Xác minh chính chủ: tạo user 1 lần theo hồ sơ rồi tái dùng (outapp_fixture.get_or_create_user)
        "ui_expect": {"bank_frames": 3, "device_field": True, "id_and_selfie": True},
        # ③ của TC-12 là TỪ CHỐI (không phải Chấp thuận): chọn lý do rồi verify hệ thống tạo ticket
        # mới "Tạo mới" có thông tin giống ticket vừa bị từ chối — xem browser_outapp.reject_ticket().
        "final_action": "reject",
        "reject_reason": "cung cấp sai thông tin CMND/CCCD/Hộ chiếu của chủ tài khoản",
        # Cùng request type/flow với TC-01 — KHÔNG cần automation riêng, chỉ tách TC để track
        # riêng 1 điều kiện tiền đề cụ thể (account ĐÃ có bank liên kết) mà Confluence không ghi
        # rõ cho "Xác minh chính chủ" (xem TEST_DATA_GUIDE["outapp-ticket"] TC-01, "documented":
        # False). Verify thật 2026-08-18 (READ-ONLY qua browser_userquery.search_profile(), xem
        # REGRESSION_CASES bên dưới): OUTAPP_TICKET_TEST_USER_ID (dùng chung mọi TC) đã có
        # "KYC Condition: Đang liên kết ngân hàng = Có" — nghĩa là TC-01 (chạy cùng account) trên
        # thực tế ĐÃ verify path "Lịch sử giao dịch ngân hàng" cho 1 user có bank liên kết, dù
        # trước đây không ghi rõ điều kiện này.
        "request_type_label": "Xác minh chính chủ",
        "request_type_enum": "VERIFY_IDENTITY",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "expected_final_status": "Hoàn thành",
        "pre_condition": "1 account Zalopay ĐÃ CÓ bank liên kết (KYC Condition 'Đang liên kết "
                          "ngân hàng' = Có) — khác TC-01 (không ghi rõ điều kiện bank), tách "
                          "riêng để track precondition này trong regression suite.",
    },
    "TC-13": {
        # PCPOP-119250: rule đếm ảnh chứng từ bank theo số lượng bank liên kết (<=3 -> tối thiểu
        # 1 khung, >3 -> tối thiểu 3 khung) + field "Thiết bị từng giao dịch hoặc đăng nhập" mới.
        # Verify thật 2026-08-18: OUTAPP_TICKET_TEST_USER_ID có 6 bank liên kết (>3, xem "Thông
        # tin liên kết" qua Thông tin tài khoản) — LẦN CHẠY ĐẦU TIÊN ra đúng 3 khung "Chọn hình"
        # khớp rule, nhưng các lần chạy SAU ĐÓ (cùng account, cách nhau vài phút) chỉ ra 1 khung
        # — hành vi KHÔNG NHẤT QUÁN, nghi ngờ check-map-bank có cache/rate-limit trả nhầm giá trị
        # cũ/mặc định thay vì đếm lại — CHƯA xác nhận chắc chắn nguyên nhân, cần dev team xem lại.
        # Field "Thiết bị..." xác nhận placeholder thật "Nhập thông tin thiết bị (VD: Iphone 17,
        # ...)" — dùng được ngay qua extra_fields (cơ chế chung, xem _fill_extra_text_fields()).
        # BLOCKER khác phát hiện được: ảnh test dùng chung (BANK_TEST_IMAGE_PATH) bị validate
        # CHẶN CỨNG ngay client-side ("Không thể trích xuất thông tin từ ảnh, vui lòng thử lại
        # với ảnh khác") — khác Trust Thẻ (OCR fail vẫn cho qua, chỉ pan=null) — CHƯA thể pass
        # trọn vẹn end-to-end với ảnh test hiện tại, cần 1 ảnh trông giống thẻ ngân hàng thật hơn.
        "request_type_label": "Xác minh chính chủ",
        "request_type_enum": "VERIFY_IDENTITY",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "bank_binding_evidence_choice": "Có",
        "extra_fields": {"Nhập thông tin thiết bị (VD: Iphone 17, ...)": "iPhone 15 Pro Max (test)"},
        "expected_final_status": "Hoàn thành",
        # >3 bank → tối thiểu 3 khung ảnh bank (PCPOP-119250). Chưa tạo được user mới có >3 bank:
        # verify sống 2026-10-12 chỉ link được 3 bank CARD trên QC (TCB/EXIM -275 chữ ký, SCB cần
        # actiontype 2, OCEAN 429, VCB lỗi extra_info) — tạm dùng user dùng chung (6 bank).
        "user_profile": {"shared_user": True},
        "pre_condition": "1 account Zalopay có >3 bank liên kết (OUTAPP_TICKET_TEST_USER_ID có "
                          "6 bank, xem 'Thông tin liên kết') — theo rule PCPOP-119250 phải hiện "
                          "tối thiểu 3 khung upload ảnh bank.",
    },
    "TC-14": {
        "reuse_user": True,  # Xác minh chính chủ: tạo user 1 lần theo hồ sơ rồi tái dùng (outapp_fixture.get_or_create_user)
        "ui_expect": {"bank_frames": 1, "device_field": True, "id_and_selfie": True},
        # PCPOP-119250 — nhánh còn lại của rule (<=3 bank -> tối thiểu 1 khung). CHƯA có account
        # test nào xác nhận có <=3 bank liên kết (OUTAPP_TICKET_TEST_USER_ID hiện có 6) — cần 1
        # account riêng để verify nhánh này, KHÔNG đoán mù.
        "request_type_label": "Xác minh chính chủ",
        "request_type_enum": "VERIFY_IDENTITY",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",
        "bank_binding_evidence_choice": "Có",
        "extra_fields": {"Nhập thông tin thiết bị (VD: Iphone 17, ...)": "iPhone 15 Pro Max (test)"},
        "expected_final_status": "Hoàn thành",
        "user_profile": {"bank_count": 2},  # <=3 bank → tối thiểu 1 khung ảnh bank (PCPOP-119250)
        "pre_condition": "1 account Zalopay có <=3 bank liên kết (CHƯA có account test nào xác "
                          "nhận điều kiện này — OUTAPP_TICKET_TEST_USER_ID hiện có 6 bank) — theo "
                          "rule PCPOP-119250 phải hiện tối thiểu 1 khung upload ảnh bank.",
    },
    "TC-15": {
        "reuse_user": True,  # Xác minh chính chủ: tạo user 1 lần theo hồ sơ rồi tái dùng (outapp_fixture.get_or_create_user)
        "ui_expect": {"bank_frames": 0, "device_field": False, "id_and_selfie": True},
        # Rule Low balance (ví + MMF < 200.000đ) cho "Xác minh chính chủ" — mô tả từ người vận
        # hành, CHƯA thấy ghi trong Confluence. Verify thật 2026-09-11 (ticket 8501789119990184,
        # UserID 260911000000012): form "Submit chứng từ" đúng là BỎ HẲN màn "Xác minh nguồn gốc
        # số dư Ví" (không câu hỏi Có/Không PCPOP-119250, không 3-option nguồn cũ), khác
        # TC-01/12/13/14 luôn có thêm giai đoạn này — nhưng CHỈ CÒN ĐÚNG 1 giai đoạn "Cung cấp
        # đầy đủ hình ảnh" với ĐỦ 3 ô (2 mặt CCCD/VNEID + 1 ảnh chân dung), KHÔNG giảm xuống 2
        # ảnh như giả định ban đầu — điểm khác biệt thật sự là BỎ giai đoạn xác minh nguồn gốc số
        # dư, không phải giảm số ảnh CCCD/chân dung. Không cần sửa automation:
        # submit_documents() đã tự bỏ qua _select_bank_binding_evidence_choice()/bank_source_label
        # nếu không tìm thấy (xem docstring 2 hàm này), và _run_document_stages() tự đọc đúng số
        # khung form thật hiển thị — chạy đúng ngay không cần chỉnh gì.
        # Verify lại lần 2 (2026-09-11, ticket 8351789122212671) riêng cho field "Thiết bị từng
        # giao dịch hoặc đăng nhập" — dùng snapshot chụp NGAY TRƯỚC _run_document_stages() (xem
        # browser_outapp.py::submit_documents(), _debug_outapp_before_upload.html/.png), KHÔNG
        # phải _debug_outapp.html cũ (chụp SAU khi hết giai đoạn, dễ đọc nhầm màn xác nhận cuối
        # thành màn upload — bài học từ lần đọc sai của TC-16). Kết quả: field này KHÔNG xuất
        # hiện cho account đã eKYC — khác TC-16 (chưa eKYC) CÓ field này. Kết luận: field "Thiết
        # bị..." gắn với điều kiện eKYC (chưa eKYC → có field), không phải Low balance/
        # PCPOP-119250 thuần tuý.
        "request_type_label": "Xác minh chính chủ",
        "request_type_enum": "VERIFY_IDENTITY",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",  # giữ nguyên mặc định — dự kiến sẽ tự bỏ qua (không tìm thấy) với user low-balance
        "bank_binding_evidence_choice": "Có",  # không ảnh hưởng nếu câu hỏi này không xuất hiện (dự kiến)
        "expected_final_status": "Hoàn thành",
        # Từ 2026-10-12 ① tự tạo user mới đúng điều kiện này (outapp_fixture): đã eKYC, chưa link
        # bank, ví 2.000đ (<200.000, chưa có MMF) — không cần đổi OUTAPP_TICKET_TEST_USER_ID nữa.
        "user_profile": {"ekyc": True, "bank_count": 0, "amount": 2000},
        # Chuẩn bị account THẬT qua trang /data-test (2026-09-11) — repo này CÓ automation thật
        # (gRPC UserLifeCycle/UserEkycNfc + HTTP bookkeeping-proxy, xem
        # service_grpc_user_life_cycle.py/service_grpc_user_ekyc_nfc.py/
        # service_http_bookkeeping.py). Đã tạo UserID 260911000000012 (SĐT 84317073730) qua
        # RegisterByPhone, Set KYC (SetIdentityProfile, số giấy tờ 107241865224), Set NFC
        # (SetUserNFC), rồi nạp ví 2.000đ qua /data-test/push-money — CẢ 4 BƯỚC ĐÃ THÀNH CÔNG
        # THẬT (response cuối: returncode=1, returnmessage=Successful, currentBalance=2000 trên
        # ledger ví USER:260911000000012). Bước nạp ví ban đầu bị chặn bởi 2 lỗi cùng lúc: (1)
        # BOOKKEEPING_HASH_KEY sai trong .env (đã sửa sang key thật), và (2) bug trong
        # add_cash()/_compute_sig() ký nhầm bằng data["appTransID"] (có tiền tố "ceagent_") thay
        # vì data["transID"] (timestamp thô) — đã sửa, xem docstring service_http_bookkeeping.py
        # "Bug tìm ra 2026-09-11". Account này giờ đã ĐỦ điều kiện Low balance (ví 2.000đ, chưa có
        # MMF) để chạy TC-15 thật.
        "pre_condition": "UserID 260911000000012 (SĐT 84317073730, số giấy tờ 107241865224) — đã "
                          "tạo + Set KYC + Set NFC + nạp ví 2.000đ THẬT qua /data-test "
                          "(2026-09-11), đủ điều kiện Low balance (ví + MMF < 200.000đ). LƯU Ý: "
                          "outapp-ticket chưa có cơ chế override UserID theo từng TC (khác "
                          "freeze-balance/money-recovery/tpe-transaction) — cần TẠM ĐỔI "
                          "OUTAPP_TICKET_TEST_USER_ID trong .env sang 260911000000012 trước khi "
                          "bấm ①②③ chạy TC này, rồi đổi lại giá trị cũ sau khi xong.",
    },
    "TC-16": {
        "reuse_user": True,  # Xác minh chính chủ: tạo user 1 lần theo hồ sơ rồi tái dùng (outapp_fixture.get_or_create_user)
        "ui_expect": {"bank_frames": 0, "device_field": True, "id_and_selfie": True},
        # ③ của TC-16: Xử lý → "Chờ khách hàng" → "Tạo link cập nhật" (Nhóm thông tin ngẫu nhiên),
        # verify Lịch sử có "Link update: ..." — xem browser_outapp.wait_customer_and_create_update_link().
        "final_action": "wait_customer_update_link",
        "update_group": "Hình chân dung rõ mặt",  # chỉ chọn nhóm Hình chân dung (1 ảnh); lý do vẫn ngẫu nhiên
        "update_slots": 1,
        # Biến thể của rule Low balance (TC-15) — mô tả từ người vận hành, CHƯA thấy ghi trong
        # Confluence. Verify thật 2026-09-11 (ticket 8211789120938417, UserID 260911000000013 —
        # Low balance, CHƯA eKYC): giống TC-15 ở phần chỉ 1 giai đoạn "Cung cấp đầy đủ hình ảnh"
        # với đúng 3 ảnh (CCCD 2 mặt + chân dung) — nhưng CÓ THÊM field "Thiết bị từng giao dịch
        # hoặc đăng nhập" xuất hiện trên màn hình đó (xác nhận qua quan sát trực tiếp cửa sổ
        # Chromium lúc chạy, ĐÚNG như giả thuyết ban đầu), điền thành công "Iphone 18" qua
        # extra_fields. (Kết luận trước đó "field không xuất hiện" là SAI, dựa nhầm vào
        # _debug_outapp.html — file này chụp SAU KHI hết giai đoạn upload, tức màn xác nhận cuối,
        # không phải màn upload còn field này — đã sửa lại comment/test_steps.) Verify lại TC-15
        # (đã eKYC, snapshot đúng thời điểm — xem OUTAPP_TC_CONFIG["TC-15"]) xác nhận field này
        # KHÔNG xuất hiện ở đó — kết luận: field "Thiết bị..." gắn với điều kiện eKYC (chưa eKYC
        # → có field), không phải Low balance/PCPOP-119250 thuần tuý.
        "request_type_label": "Xác minh chính chủ",
        "request_type_enum": "VERIFY_IDENTITY",
        "bank_source_label": "Lịch sử giao dịch ngân hàng",  # giữ mặc định — tự bỏ qua (không tìm thấy), xác nhận thật 2026-09-11
        "bank_binding_evidence_choice": "Có",  # không ảnh hưởng — câu hỏi này không xuất hiện (xác nhận thật 2026-09-11)
        "extra_fields": {"Nhập thông tin thiết bị (VD: Iphone 17, ...)": "Iphone 18"},  # field CÓ xuất hiện, điền thành công (xác nhận thật 2026-09-11)
        "expected_final_status": "Hoàn thành",
        # Từ 2026-10-12 ① tự tạo user mới đúng điều kiện này: CHƯA eKYC, ví 2.000đ, không bank.
        "user_profile": {"ekyc": False, "bank_count": 0, "amount": 2000},
        "pre_condition": "UserID 260911000000013 (SĐT 84900100382) — đã tạo + nạp ví 2.000đ THẬT "
                          "qua /data-test (2026-09-11), KHÔNG Set KYC/Set NFC (chưa eKYC), đủ "
                          "điều kiện Low balance. outapp-ticket chưa có cơ chế override UserID "
                          "theo từng TC — cần TẠM ĐỔI OUTAPP_TICKET_TEST_USER_ID trong .env sang "
                          "260911000000013 trước khi bấm ①②③, rồi đổi lại giá trị cũ sau khi xong.",
    },
}

# Đính chính 2026-09-16 (theo yêu cầu người vận hành, live-verify sống): "Mô tả chi tiết giao
# dịch" LUÔN có sẵn default text thật của CS Tool (khác nhau theo Loại yêu cầu, dù TransID để
# trống) — TẤT CẢ TC tạo ticket đơn lẻ (TC-01, TC-16..25) dùng description=None để KHÔNG tự điền
# đè lên giá trị mặc định này (người vận hành muốn giữ nguyên, không sửa); create_request() chỉ
# điền fallback nếu field THẬT SỰ còn rỗng (an toàn, xem code). TC-02 vẫn dùng description=None
# như trước, cùng lý do — để QUAN SÁT hành vi tự điền "Diễn giải" khi có TransID.
MONEY_RECOVERY_TC_CONFIG = {
    "TC-01": {"trans_id": None, "description": None},
    # Đính chính 2026-09-15 (PRD Confluence "[CXM][Recall] Phase 2", pageId 316882385 + live-
    # verify sống): KHÔNG còn cần cố định request_type_index=8 nữa — field TransID giờ ENABLED ở
    # MỌI Loại yêu cầu (không phải chỉ RecallType 9 "Người dùng chuyển nhầm" như ghi nhận
    # 2026-09-10, đoạn ghi nhận đó đã lỗi thời). Cố tình BỎ key này để TC-02 rơi về
    # brsvc.DEFAULT_REQUEST_TYPE_INDEX (3, "Xử lý giao dịch lỗi do nội bộ") — chính là Loại yêu
    # cầu từng bị coi là "disabled" sai lầm ở lần verify 2026-07-31 — để TC-02 tự chứng minh field
    # hoạt động đúng ở 1 Loại yêu cầu KHÁC 9, không chỉ dựa vào trường hợp đặc biệt cũ. Xem
    # browser_recovery.py::create_request() docstring cho chi tiết live-verify.
    # trans_id đổi sang giao dịch THẬT 2026-09-16 (người vận hành cung cấp, source_type=Ví —
    # khớp money_source mặc định module) — trước đó dùng "123456789" (giá trị giả) khiến submit
    # LUÔN bị backend chặn ở bước validate ES (transactionLogsV2). Live-verify với giá trị THẬT
    # này lộ ra 1 lỗi KHÁC (userFrom bị CS Tool reset về rỗng — đã sửa trong create_request()) rồi
    # 1 lỗi thứ hai CHƯA GIẢI QUYẾT ĐƯỢC (bấm "Tạo mới" đóng modal ngay, không gửi request nào,
    # không tạo được ticket) — TC-02 VẪN CHƯA pass thật được. Xem
    # browser_recovery.py::create_request() docstring ("HAI PHÁT HIỆN THẬT KHÁC") và
    # test_data/test_steps bên dưới cho chi tiết đầy đủ.
    # QE 18/11: loại 2 "chuyển nhầm tiền" + TransID chuyển tiền thật, KHÔNG điền User ID (tự điền từ TransID).
    "TC-02": {"trans_id": "261125000003816", "description": None, "request_type_index": 1, "trans_only": True},
    # TC-16..25 — 1 case per RecallType (1-10), index xác nhận live-verify 2026-09-16 (xem Task 1 của
    # docs/superpowers/plans/2026-09-16-money-recovery-tc16-25-automation.md). Không overridable —
    # mỗi TC định nghĩa bởi đúng 1 request_type_index cố định, đó chính là điều đang được test.
    # "expected_recall_type" = request_type_index + 1 (RecallType is 1-based, dropdown index is
    # 0-based) — dùng để chấm pass/fail bước "create" đúng theo RecallType thật submit lên, không
    # chỉ dựa vào có ticket id hay không (xem money_recovery_regression_run()). KHÔNG thêm key
    # này cho TC-01/TC-02 — 2 case đó không test 1 RecallType cụ thể.
    "TC-16": {"trans_id": None, "description": None, "request_type_index": 0, "expected_recall_type": 1},
    "TC-17": {"trans_id": None, "description": None, "request_type_index": 1, "expected_recall_type": 2},
    "TC-18": {"trans_id": None, "description": None, "request_type_index": 2, "expected_recall_type": 3},
    "TC-19": {"trans_id": None, "description": None, "request_type_index": 3, "expected_recall_type": 4},
    "TC-20": {"trans_id": None, "description": None, "request_type_index": 4, "expected_recall_type": 5},
    # TC-21 cần thêm "issue_by" — RecallType 6 bắt buộc field "Phòng ban / Merchant / Bank gây
    # lỗi" mà 9 RecallType khác không cần (xem create_request() docstring). Live-verify 2026-09-16
    # (ticket id 10069) xác nhận "CS" (khớp DEFAULT_DEPARTMENT, đơn giản, không có yêu cầu nghiệp
    # vụ cụ thể nào cho giá trị này) chọn được và tạo ticket thành công, request_type=6 đúng.
    "TC-21": {"trans_id": None, "description": None, "request_type_index": 5, "expected_recall_type": 6, "issue_by": "CS"},
    "TC-22": {"trans_id": None, "description": None, "request_type_index": 6, "expected_recall_type": 7},
    "TC-23": {"trans_id": None, "description": None, "request_type_index": 7, "expected_recall_type": 8},
    "TC-24": {"trans_id": None, "description": None, "request_type_index": 8, "expected_recall_type": 9},
    "TC-25": {"trans_id": None, "description": None, "request_type_index": 9, "expected_recall_type": 10},
}
