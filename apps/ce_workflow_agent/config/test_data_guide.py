"""Hướng dẫn dữ liệu test hiển thị ở tab Dữ liệu test."""
from pathlib import Path


# Checklist tham chiếu điều kiện user/data cần cho từng case test — cho TẤT CẢ feature thuộc
# nhóm CSTool (outapp-ticket, freeze-balance, money-recovery, user-query, tpe-transaction).
# outapp-ticket tổng hợp từ Confluence "Test Data Centralization > User management/Customer
# Experience" (pageId 305010624, đọc 2026-07-30) + phát hiện thật từ chạy live TC-04
# (browser_outapp.py); 4 feature còn lại tổng hợp từ mục "Case cần lưu ý khi test" trong doc
# feature tương ứng (docs/features/*.md) — CHƯA tra riêng Confluence Test Data Centralization
# cho 4 feature này (trang đó không có mục nào khớp tên). KHÔNG có API/tool tự động tạo user
# theo điều kiện cho bất kỳ feature nào — nơi có ghi (outapp-ticket) chỉ là thao tác THỦ CÔNG
# qua admin tool nội bộ (qc-user-admin.zalopay.vn/resource/cache) hoặc named API riêng của QE,
# nên tab "Data Test" chỉ dừng ở mức tham chiếu/checklist, không tự động hoá việc tạo data.
TEST_DATA_GUIDE = {
    "outapp-ticket": [
        {
            "tc_id": "TC-01", "request_type": "Xác minh chính chủ", "documented": False,
            "condition": "Chưa có tài liệu kỹ thuật cụ thể — Confluence chỉ ghi \"account cần "
                         "xác minh chính chủ theo yêu cầu Risk\", không nêu điều kiện KYC/balance/"
                         "bank cụ thể.",
            "prep": "Chưa có hướng dẫn chuẩn bị — cần hỏi thêm team Risk/QE.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-12", "request_type": "Xác minh chính chủ (có bank liên kết)", "documented": False,
            "condition": "Vẫn CHƯA có tài liệu Confluence riêng — nhưng verify thật 2026-08-18 "
                         "(READ-ONLY qua Thông tin tài khoản) xác nhận OUTAPP_TICKET_TEST_USER_ID "
                         "có \"KYC Condition: Đang liên kết ngân hàng\" = Có, nên nguồn \"Lịch sử "
                         "giao dịch ngân hàng\" ở bước Submit chứng từ dùng được ngay với account "
                         "hiện tại (không cần đổi account khác).",
            "prep": "Dùng chung OUTAPP_TICKET_TEST_USER_ID — không cần chuẩn bị account riêng vì "
                    "đã xác nhận có bank liên kết sẵn.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-02", "request_type": "Reset PIN", "documented": True,
            "condition": "2 case: (a) \"Reset PIN v1 - owner\": ví ZLP > 200k. (b) \"Reset PIN "
                         "v1 - auto unlink/keep bank\": ví < 100k, MỚI liên kết bank — case KBA "
                         "cần đã tạo payment với bank card/account, case unlink thì chưa.",
            "prep": "Chọn account có mức ví đúng 1 trong 2 case trên; case (b)-KBA cần thực hiện "
                    "1 giao dịch qua bank card/account đã liên kết trước khi test.",
            "qe_contact": "nhuvth",
        },
        {
            "tc_id": "TC-03", "request_type": "Tái sử dụng số điện thoại", "documented": False,
            "condition": "Cột \"Test data\" trống trên Confluence — chưa ghi nhận điều kiện cụ thể.",
            "prep": "Chưa có hướng dẫn chuẩn bị.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-04", "request_type": "Mở khóa tài khoản", "documented": False,
            "condition": "Cột \"Test data\" trống trên Confluence, nhưng verify THẬT 2026-07-30 "
                         "xác nhận cần 1 account ĐANG BỊ KHOÁ — dùng chung user không bị khoá "
                         "(OUTAPP_TICKET_TEST_USER_ID) khiến bước ③ Chấp thuận bị backend từ chối "
                         "(toast \"Unlock account fail\").",
            "prep": "Chưa có hướng dẫn khoá 1 test account qua admin tool/API — cần hỏi team "
                    "User management cách đưa 1 account vào trạng thái bị khoá.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-05", "request_type": "Thanh lý số dư (về Bank)", "documented": True,
            "condition": "eKYC ghi ngày sinh DƯỚI 16 TUỔI + ví Zalopay có balance > 0. Chọn "
                         "phương án \"Thanh lý về Bank\" ở bước xử lý → IBFT trực tiếp về Bank, "
                         "đợi ~10s update status → \"Hoàn thành\". Verify thật 2026-08-14 với "
                         "OUTAPP_TICKET_TEST_USER_ID (KHÔNG khớp điều kiện dưới 16 tuổi): bị "
                         "CHẶN SỚM ở bước \"Xác minh nguồn gốc số dư Ví\" — sau khi nộp CCCD/"
                         "chân dung, hệ thống gọi check-low-balance/check-map-bank, fail thì "
                         "RESET VỀ TẬN ĐẦU (lỗi ẩn \"Vui lòng nhập đầy đủ hình ảnh\"), chưa chạm "
                         "được tới bước chọn phương án — khớp đúng điều kiện Confluence đã ghi, "
                         "xác nhận account dùng chung không đủ điều kiện test case này.",
            "prep": "Dùng account đã eKYC với data dưới 16 tuổi, nạp ví > 0 qua giao dịch thật "
                    "(Confluence không có API set balance trực tiếp) — KHÔNG dùng "
                    "OUTAPP_TICKET_TEST_USER_ID dùng chung (đã xác nhận không đủ điều kiện).",
            "qe_contact": "nhuvth",
        },
        {
            "tc_id": "TC-08", "request_type": "Thanh lý số dư (về Ví mới)", "documented": True,
            "condition": "Cùng điều kiện với TC-05 (eKYC dưới 16 tuổi + balance > 0). Chọn phương "
                         "án \"Thanh lý về Ví mới\" → tool tự tạo 1 link Thu hồi nối tiếp → status "
                         "\"Chờ Thanh lý số dư\" → cần xử lý tiếp ticket Thu hồi (xem [[Thu hồi "
                         "tiền]]). Cùng bị chặn sớm như TC-05 với account dùng chung, xem ghi chú "
                         "ở đó.",
            "prep": "Cùng account với TC-05/TC-09 (đã eKYC dưới 16 tuổi + balance > 0).",
            "qe_contact": "nhuvth",
        },
        {
            "tc_id": "TC-09", "request_type": "Thanh lý số dư (Từ bỏ số dư)", "documented": True,
            "condition": "Cùng điều kiện với TC-05 (eKYC dưới 16 tuổi + balance > 0). Chọn phương "
                         "án \"Từ bỏ số dư ví\" → tool tự tạo 1 link Thu hồi nối tiếp → status "
                         "\"Chờ Thanh lý số dư\" → cần xử lý tiếp ticket Thu hồi. Cùng bị chặn sớm "
                         "như TC-05 với account dùng chung, xem ghi chú ở đó.",
            "prep": "Cùng account với TC-05/TC-08 (đã eKYC dưới 16 tuổi + balance > 0).",
            "qe_contact": "nhuvth",
        },
        {
            "tc_id": "TC-06", "request_type": "Đóng tài khoản (Thanh lý về Bank)", "documented": True,
            "condition": "Cột \"Test data\" trống trên Confluence. Verify thật 2026-08-14 (xác "
                         "nhận lại note 2026-07-30): \"Đóng tài khoản\" đi qua ĐÚNG CÙNG màn hình "
                         "\"Xác minh nguồn gốc số dư Ví\" như \"Thanh lý số dư\" (cùng 3 phương án "
                         "Bank/Ví mới/Từ bỏ — xem TC-10/TC-11), nên nghi cùng điều kiện + cùng bị "
                         "chặn ở check-low-balance/check-map-bank như TC-05/08/09 (eKYC dưới 16 "
                         "tuổi + balance > 0) — CHƯA verify hết tới cuối để xác nhận chắc chắn.",
            "prep": "Nghi cần cùng loại account với TC-05 (eKYC dưới 16 tuổi + balance > 0) — "
                    "chưa xác nhận chắc, cần verify thật với account phù hợp.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-10", "request_type": "Đóng tài khoản (Thanh lý về Ví mới)", "documented": True,
            "condition": "Cùng điều kiện/giới hạn với TC-06 (nghi cần eKYC dưới 16 tuổi + balance "
                         "> 0, chưa xác nhận chắc) — chỉ khác phương án chọn ở bước xử lý.",
            "prep": "Cùng account với TC-06/TC-11.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-11", "request_type": "Đóng tài khoản (Từ bỏ số dư)", "documented": True,
            "condition": "Cùng điều kiện/giới hạn với TC-06 (nghi cần eKYC dưới 16 tuổi + balance "
                         "> 0, chưa xác nhận chắc) — chỉ khác phương án chọn ở bước xử lý.",
            "prep": "Cùng account với TC-06/TC-10.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-07", "request_type": "Trust Thẻ", "documented": True,
            "condition": "1 account Zalopay đã có sẵn. Trust Thẻ có luồng RIÊNG khác mọi loại "
                         "yêu cầu khác — verify thật 2026-08-14: form Cung cấp chứng từ có THÊM "
                         "section \"Hình ảnh thẻ/tài khoản ngân hàng đang liên kết\" (2 ảnh), xử "
                         "lý qua API extract-bank-card (OCR đọc số thẻ), TÁCH RIÊNG khỏi CCCD/"
                         "chân dung — phải bấm 'Tiếp tục' 2 LẦN (1: xác nhận OCR thẻ, 2: submit "
                         "CCCD+chân dung), không phải điền 5 ô rồi bấm 1 lần như các loại khác "
                         "(làm vậy sẽ bị RESET 3 ảnh CCCD/chân dung, báo lỗi ẩn \"Vui lòng nhập "
                         "đầy đủ hình ảnh\"). Ảnh test dùng cho phần thẻ ngân hàng có thể khiến "
                         "OCR trả pan=null (không đọc được số thẻ) — quan sát thấy có lần server "
                         "gọi thêm check-bank-binding (kiểm tra thẻ có khớp tài khoản đã liên kết "
                         "không) và reset form nếu number_of_binding_bank=0, có lần bỏ qua bước "
                         "này và pass thẳng — không nhất quán giữa các lần chạy, nghi do OCR đọc "
                         "ảnh test không phải thẻ thật cho kết quả khác nhau.",
            "prep": "Không cần chuẩn bị gì đặc biệt — dùng OUTAPP_TICKET_TEST_USER_ID như thường. "
                    "browser_outapp.py::_run_trust_card_document_flow() tự xử lý đúng luồng 2 "
                    "bước riêng này.",
            "qe_contact": None,
        },
    ],
    "freeze-balance": [
        {
            "tc_id": "Case 1", "request_type": "Phong tỏa dương", "documented": True,
            "condition": "User có balance ví ≥ số tiền dự kiến phong tỏa (số tiền phong tỏa "
                         "trong phạm vi số dư hiện có).",
            "prep": "Tra balance qua module \"Thông tin tài khoản\" trước khi chọn account để test.",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 2", "request_type": "Phong tỏa âm", "documented": True,
            "condition": "User có balance ví THẤP HƠN số tiền dự kiến phong tỏa (hệ thống chỉ "
                         "cho chọn \"Phong tỏa âm\" khi số tiền vượt số dư hiện có).",
            "prep": "Chọn account có balance thấp/gần 0, hoặc set số tiền phong tỏa vượt balance hiện tại.",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 3", "request_type": "Bulk có dòng lỗi", "documented": True,
            "condition": "File Excel bulk cần ≥1 dòng có UID không tồn tại hoặc số tiền sai "
                         "format, xen giữa các dòng hợp lệ.",
            "prep": "Tự chỉnh file template: giữ nguyên đa số dòng hợp lệ, chèn 1-2 dòng lỗi để "
                    "verify không làm crash cả batch.",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 4", "request_type": "Export UserID có thể thu hồi", "documented": True,
            "condition": "Cần ≥1 user ĐANG BỊ PHONG TỎA và có balance ví > 0 tại thời điểm export.",
            "prep": "Chạy xong Case 1 (phong tỏa dương) trên 1 account có balance > 0 trước, rồi "
                    "export ngay khi ticket đang ở trạng thái \"Đã phong tỏa\".",
            "qe_contact": None,
        },
    ],
    "money-recovery": [
        {
            "tc_id": "Case 1", "request_type": "Thu hồi đủ tiền", "documented": True,
            "condition": "Số tiền có thể thu hồi thực tế (balance khả dụng) ≥ số tiền cần thu hồi.",
            "prep": "Chọn user có balance ≥ recallAmount dự kiến — hệ thống thu hồi luôn, không "
                    "cần mở phong tỏa.",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 2", "request_type": "Thu hồi thiếu tiền (luồng phức tạp nhất)", "documented": True,
            "condition": "Balance khả dụng < số tiền cần thu hồi, VÀ user đang có 1 ticket phong "
                         "tỏa liên quan (để test mở toàn bộ phong tỏa → thu hồi đúng số tiền → "
                         "phong tỏa lại phần chênh lệch).",
            "prep": "Tạo trước 1 ticket Phong tỏa (xem tab Data Test của feature Phong tỏa số dư) trên "
                    "cùng user, đảm bảo balance khả dụng sau phong tỏa thấp hơn số tiền sẽ thu hồi.",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 3", "request_type": "Recall fail → rollback", "documented": True,
            "condition": "Cần 1 giao dịch recall trả kết quả ≠ SUCCESS — Confluence/doc không nêu "
                         "cách chủ động tạo lỗi này.",
            "prep": "Chưa có hướng dẫn chuẩn bị chủ động — có thể cần phối hợp team dev để giả lập "
                    "lỗi ở owl-regain-middleware/TPE.",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 4", "request_type": "Bulk approve", "documented": True,
            "condition": "Cần ≥2 ticket CÙNG Bulk ID đang chờ duyệt (nút \"Xử lý\" chỉ enable khi "
                         "tick ≥2 ticket).",
            "prep": "Tạo bulk request trước (mục B trong Test) để có nhiều ticket cùng Bulk ID ở "
                    "trạng thái chờ duyệt.",
            "qe_contact": None,
        },
    ],
    # Viết lại toàn bộ 2026-08-13 — bảng cũ (4 "Case" chung chung) có từ trước khi hầu hết
    # TC-01..19 được xây dựng, không khớp bộ regression thật đang có. 19 dòng dưới đây khớp
    # ĐÚNG TC-01..19 của REGRESSION_CASES["user-query"], điều kiện/chuẩn bị lấy từ chính lần
    # verify thật khi viết automation (không phải tra Confluence) — "documented": True nghĩa là
    # đã tự verify thật qua chạy live, KHÔNG phải có tài liệu Confluence chính thức.
    "user-query": [
        {
            "tc_id": "TC-01", "request_type": "Tra cứu theo ZALOPAY_ID", "documented": True,
            "condition": "1 account Zalopay bất kỳ đã có sẵn — không cần điều kiện đặc biệt, "
                         "hành động ĐỌC thuần.",
            "prep": "Dùng OUTAPP_TICKET_TEST_USER_ID (đã cấu hình sẵn trong .env) hoặc bất kỳ "
                    "UserID hợp lệ khác.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-02", "request_type": "Tra cứu theo Số giấy tờ", "documented": True,
            "condition": "Cần biết trước số giấy tờ (CCCD/VNeID) của user test.",
            "prep": "Tra field \"Thông tin định danh\" của user qua TC-01 (ZALOPAY_ID) trước để "
                    "lấy đúng số giấy tờ, rồi dùng lại cho TC-02.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-03", "request_type": "Tra cứu UserID không tồn tại", "documented": True,
            "condition": "Không cần account thật — cần 1 UserID chắc chắn KHÔNG tồn tại (verify "
                         "tool báo \"không tìm thấy\" gracefully, không crash).",
            "prep": "Dùng 1 chuỗi 15 chữ số không thực tế (vd toàn số 9).",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-04", "request_type": "Tra cứu theo Số điện thoại", "documented": True,
            "condition": "1 account Zalopay bất kỳ đã có sẵn — hành động ĐỌC thuần.",
            "prep": "Dùng số điện thoại đã liên kết với OUTAPP_TICKET_TEST_USER_ID hoặc user test "
                    "khác.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-05", "request_type": "Tra cứu theo Số điện thoại Zalo", "documented": True,
            "condition": "1 account Zalopay bất kỳ đã có sẵn — hành động ĐỌC thuần. Test user "
                         "hiện tại dùng CHUNG 1 số điện thoại cho cả Zalopay lẫn Zalo, chưa verify "
                         "case 2 số KHÁC NHAU.",
            "prep": "Dùng lại cùng account TC-04; muốn verify case 2 số khác nhau cần tìm user "
                    "test khác có Zalo/Zalopay phone riêng biệt.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-06", "request_type": "Tra cứu theo ZALO_ID", "documented": True,
            "condition": "1 account Zalopay bất kỳ đã có sẵn — cần biết trước Zalo ID.",
            "prep": "Tra field Zalo ID của user qua card \"Thông tin định danh\" (mục KYC0) ở "
                    "TC-01 trước, rồi dùng lại cho TC-06.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-07", "request_type": "Tạo yêu cầu Khóa/Mở khóa tài khoản", "documented": True,
            "condition": "LƯU Ý KHÁC TC-01..06: hành động GHI THẬT (khóa rồi tự mở lại ngay). "
                         "Không cần account đặc biệt — chỉ cần KHÔNG dùng account đang có side "
                         "effect quan trọng khác đang chạy dở.",
            "prep": "Dùng OUTAPP_TICKET_TEST_USER_ID (account dùng chung, tự khôi phục về "
                    "\"Đang hoạt động\" ngay sau khi test).",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-08", "request_type": "Đánh dấu/bỏ đánh dấu Nghi ngờ gian lận", "documented": True,
            "condition": "LƯU Ý KHÁC TC-01..06: hành động GHI THẬT (đánh dấu rồi tự bỏ đánh dấu "
                         "ngay).",
            "prep": "Dùng OUTAPP_TICKET_TEST_USER_ID, Mô tả \"test\" — tool tự verify checkbox đã "
                    "đổi đúng trạng thái trước khi lưu (có retry, xem browser_userquery.py).",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-09", "request_type": "Khóa/mở khóa dịch vụ tài chính MMF", "documented": True,
            "condition": "Cần 1 account Zalopay ĐÃ CÓ SẴN sản phẩm tài chính MMF (khác TC-07 — "
                         "đây là lock 1 sản phẩm tài chính riêng, không phải khoá toàn account).",
            "prep": "OUTAPP_TICKET_TEST_USER_ID đã có sẵn MMF — nút tự đảo chiều theo trạng thái "
                    "thật đang hiển thị nên gọi 2 lần liên tiếp luôn tự trả về đúng trạng thái gốc.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-10", "request_type": "Device activity log qua 'Hoạt động'", "documented": True,
            "condition": "1 account Zalopay có lịch sử đăng nhập/hoạt động — hành động ĐỌC thuần.",
            "prep": "Dùng OUTAPP_TICKET_TEST_USER_ID.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-11", "request_type": "Lọc danh sách 'Yêu cầu'", "documented": True,
            "condition": "Cần ÍT NHẤT 1 yêu cầu tồn tại khớp filter test (vd \"Mở khóa tài "
                         "khoản\"/DONE) trong khoảng \"Thời gian\" mặc định của trang — các TC "
                         "khác (TC-07, TC-17..19) đã tự tạo đủ data này.",
            "prep": "Chạy TC-07 (hoặc bất kỳ TC ghi khác) trước ít nhất 1 lần trong ngày để có "
                    "data cho TC-11 filter ra.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-12", "request_type": "Khóa/mở tài khoản hàng loạt qua Excel", "documented": True,
            "condition": "Cần sẵn 1 file Excel liệt kê userID/actionType/description — hành động "
                         "GHI HÀNG LOẠT thật, tác động MỌI userID có trong file (không chỉ "
                         "OUTAPP_TICKET_TEST_USER_ID).",
            "prep": "Mặc định đọc ~/Downloads/auto_request_lock_unlookZLP.xlsx (đổi qua env "
                    "USER_QUERY_BULK_ACCOUNT_FILE nếu cần) — người vận hành tự chuẩn bị file này, "
                    "không có API tự sinh.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-13", "request_type": "Khóa/mở MMF hàng loạt qua Excel", "documented": True,
            "condition": "Cần sẵn 1 file Excel liệt kê userID cần khóa/mở MMF — tác vụ BẤT ĐỒNG "
                         "BỘ thật, kết quả xử lý từng account chỉ biết qua EMAIL (automation chỉ "
                         "verify được bước SUBMIT thành công, không verify được kết quả cuối).",
            "prep": "Mặc định đọc ~/Downloads/autotest_create-bulk-toggle-accountMMF.xlsx (đổi "
                    "qua env USER_QUERY_BULK_MMF_FILE nếu cần).",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-14", "request_type": "Hậu kiểm KYC 'Đạt' (Yêu cầu định danh)", "documented": True,
            "condition": "⚠️ GHI THẬT trên hồ sơ eKYC của KHÁCH HÀNG THẬT đang chờ hậu kiểm — "
                         "KHÔNG dùng account test được. Danh sách đổi liên tục theo thời gian "
                         "thật, mỗi lần chạy tác động 1 hồ sơ khác nhau — CẦN xác nhận với người "
                         "vận hành trước khi chạy.",
            "prep": "Không cần chuẩn bị data — code tự lọc \"Trạng thái hậu kiểm\" = \"Chưa hậu "
                    "kiểm\" rồi chọn dòng đầu danh sách thật tại thời điểm chạy.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-15", "request_type": "Hậu kiểm KYC 'Không đạt' (Cập nhật định danh)", "documented": True,
            "condition": "⚠️ Cùng tính chất TC-14 (GHI thật trên khách hàng thật) nhưng ở bảng "
                         "\"Cập nhật định danh\".",
            "prep": "Không cần chuẩn bị data, giống TC-14 — cần xác nhận với người vận hành "
                    "trước khi chạy.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-16", "request_type": "Hậu kiểm Face Authen 'Accept'", "documented": True,
            "condition": "⚠️ GHI thật trên hồ sơ Face Authen của khách hàng thật đang chờ hậu "
                         "kiểm (dòng CUỐI đang hiển thị, filter mặc định \"Chưa hậu kiểm\").",
            "prep": "Không cần chuẩn bị data, cùng lần xác nhận với TC-14/15.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-17", "request_type": "Tạo yêu cầu Reset Mật khẩu thanh toán qua menu Yêu cầu",
            "documented": True,
            "condition": "Đổi 2026-08-23: MỖI lần Run tự tạo 1 UserID + số điện thoại HOÀN TOÀN "
                         "MỚI qua gRPC (RegisterByPhone), KHÔNG còn dùng chung UserID qua session "
                         "với TC-18/19 hay với form gRPC thủ công ở Data Test tab nữa — giải "
                         "quyết dứt điểm vấn đề account chia sẻ cũ (260813000001024) từng bị đổi/"
                         "mất SĐT hợp lệ giữa các lần chạy.",
            "prep": "Không cần chuẩn bị gì — UserID/SĐT dùng cho lần Run này chỉ có tác dụng 1 "
                    "lần, tự huỷ theo lần chạy đó. Form gRPC thủ công ở Data Test tab (mục "
                    "UserLifeCycle) vẫn còn nhưng KHÔNG còn liên quan gì đến TC này nữa.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-18", "request_type": "Tạo yêu cầu Reset Profile Level qua menu Yêu cầu",
            "documented": True,
            "condition": "Cùng cơ chế với TC-17 (đổi 2026-08-23): mỗi lần Run tự tạo UserID + SĐT "
                         "mới riêng của lần chạy đó qua gRPC, không chia sẻ với TC-17/19.",
            "prep": "Không cần chuẩn bị gì thêm — tự tạo UserID mới mỗi lần Run, độc lập với "
                    "TC-17/19.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-19", "request_type": "Tạo yêu cầu Reset KYC qua menu Yêu cầu", "documented": True,
            "condition": "Cùng cơ chế với TC-17/18 (đổi 2026-08-23): mỗi lần Run tự tạo UserID + "
                         "SĐT mới riêng của lần chạy đó qua gRPC, không chia sẻ với TC-17/18. "
                         "\"Mô tả\" là 1 SELECT lý do (\"Hậu kiểm Auto Approval\"/\"Người dùng "
                         "yêu cầu\"), không phải textarea tự do.",
            "prep": "Không cần chuẩn bị gì thêm — tự tạo UserID mới mỗi lần Run, độc lập với "
                    "TC-17/18.",
            "qe_contact": None,
        },
        {
            "tc_id": "TC-20", "request_type": "Xem lịch sử thẻ Tap2pay", "documented": True,
            "condition": "1 account Zalopay đã có sẵn — hành động ĐỌC thuần, không có side "
                         "effect. Account test hiện tại chưa gắn thẻ Tap2pay thật nên \"Card "
                         "Reference ID\" hiển thị placeholder \"-\", nhưng vẫn bấm mở modal được "
                         "bình thường (chỉ là modal không có lịch sử nào).",
            "prep": "Không cần chuẩn bị gì thêm — dùng chung OUTAPP_TICKET_TEST_USER_ID.",
            "qe_contact": None,
        },
    ],
    "tpe-transaction": [
        {
            "tc_id": "Case 1", "request_type": "Giao dịch Multi-Bill/Bundle", "documented": True,
            "condition": "Cần 1 giao dịch Bundle (TransID chính, List AppID riêng cho Bundle) có "
                         "≥1 giao dịch con (kênh thanh toán = 55 - Multi Bill).",
            "prep": "Xem guideline \"Kiểm tra giao dịch Multi-Bill trên CXM\" (nguồn tài liệu của "
                    "feature này) để tìm/tạo 1 giao dịch Bundle mẫu trên QC.",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 2", "request_type": "Giao dịch Bank Connector + hoàn tiền", "documented": True,
            "condition": "Cần 1 giao dịch có log qua kênh ngân hàng (Bank Connector) VÀ có phát "
                         "sinh hoàn tiền liên quan.",
            "prep": "Chưa có hướng dẫn tạo nhanh — cần thực hiện 1 giao dịch bank thật trên sandbox "
                    "rồi trigger hoàn tiền qua nghiệp vụ liên quan (VD Thu hồi tiền).",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 3", "request_type": "Giao dịch nghi ngờ gian lận", "documented": True,
            "condition": "Cần 1 TransID hợp lệ để test gửi fraud log lên Risk Platform (Helios) + "
                         "ghi note Freshdesk.",
            "prep": "Dùng bất kỳ TransID hợp lệ trên QC — bước gửi fraud log không yêu cầu giao "
                    "dịch phải thật sự đáng ngờ để test kỹ thuật.",
            "qe_contact": None,
        },
    ],
    "submit-ticket": [
        {
            "tc_id": "Case 1", "request_type": "Ticket mới và phản hồi đầu tiên", "documented": True,
            "condition": "User test tạo được ticket NEW; Freshdesk có contact/ticket mirror để "
                         "kiểm tra chuyển START_PROCESSING sau reply đầu tiên.",
            "prep": "Chọn user QC hợp lệ, category có cấu hình và bảo đảm kênh đồng bộ Freshdesk hoạt động.",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 2", "request_type": "Pending và tạo Jira", "documented": True,
            "condition": "Ticket đang xử lý có thể chuyển sang trạng thái chờ kỹ thuật/đối tác/BD.",
            "prep": "Tạo ticket QC, có quyền CS chuyển trạng thái và chuẩn bị project Jira test phù hợp.",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 3", "request_type": "Resolved, survey và reopen", "documented": True,
            "condition": "Ticket RESOLVED còn trong thời gian survey để user đánh giá hoặc reopen.",
            "prep": "Resolve ticket test nhưng chưa submit survey; giữ user/session tạo ticket ban đầu.",
            "qe_contact": None,
        },
    ],
    "chatbot": [
        {
            "tc_id": "Case 1", "request_type": "Key → MESSAGE/SUGGESTION", "documented": True,
            "condition": "Có key active với response MESSAGE và SUGGESTION được cấu hình trên QC.",
            "prep": "Tạo hoặc chọn key test riêng, ghi lại response order và không sửa key dùng chung.",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 2", "request_type": "ANSWER_LINK và dynamic form", "documented": True,
            "condition": "ANSWER_LINK trỏ tới Form ID test còn active và deeplink dùng được trên client test.",
            "prep": "Tạo form QC với field bắt buộc/tùy chọn rồi gắn Form ID vào key test.",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 3", "request_type": "AI Toro / user segment", "documented": True,
            "condition": "User test có segment/CRM label phù hợp và AI assistant được enable trên môi trường test.",
            "prep": "Chọn user test đã gắn label; dùng câu hỏi/ảnh test không chứa dữ liệu khách hàng thật.",
            "qe_contact": None,
        },
    ],
    "livechat": [
        {
            "tc_id": "Case 1", "request_type": "Agent available", "documented": True,
            "condition": "Queue test có ít nhất một agent AVAILABLE để nhận cuộc hội thoại.",
            "prep": "Đăng nhập agent test vào đúng queue/skill trước khi user bắt đầu live chat.",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 2", "request_type": "Waiting queue / agent offline", "documented": True,
            "condition": "Toàn bộ agent trong queue test BUSY/OFFLINE để tạo trạng thái chờ.",
            "prep": "Dùng queue QC riêng hoặc chuyển agent test về offline; không tác động queue vận hành thật.",
            "qe_contact": None,
        },
        {
            "tc_id": "Case 3", "request_type": "Bot handover và resolve", "documented": True,
            "condition": "Conversation bắt đầu ở BOT và có trigger chuyển sang WAITING_AGENT/ASSIGNED.",
            "prep": "Chọn chatbot key có handover, user test và agent test cùng môi trường.",
            "qe_contact": None,
        },
    ],
}
