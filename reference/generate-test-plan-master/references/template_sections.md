# Cấu trúc template "Test Plan - Template"

Trích từ `confluence.zalopay.vn/display/~trinhltt2/Test+Plan+-+Template`
(người dùng đã export và gửi kèm). Đây là bản đồ đầy đủ các heading, bảng và
cột — dùng để biết chính xác cần điền nội dung gì vào đâu khi gọi
`scripts/fill_template.py`. Không dùng file này làm nguồn storage-format thật
để tạo page — storage-format thật (kèm macro Confluence) phải lấy bằng
`scripts/fetch_and_cache_template.py` trước khi build page lần đầu.

## A. Introduction
- **A1. Project overview** — không còn là 1 đoạn văn. Gồm: bullet list tóm
  tắt tính năng được test (`project_overview.summary` — checklist ngắn, mỗi
  bullet 1 ý, dễ lướt đọc), rồi bullet list link tham khảo
  (`project_overview.references` — link Confluence dev/PO đã cung cấp, để
  user trace ngược tài liệu gốc). Xem cấu trúc trong `content_schema.md`.
  `fill_template.py` dựng `<ul>` + link `<a>` riêng cho mục này, không chỉ
  thay text 1 đoạn văn.
- **A2. Summary status** — các bảng trạng thái (Project Status, Feature
  Health, Testing Activities), bảng vai trò PO/DEV/QE, bảng feature/status,
  bảng regression, bảng activities (estimate vs actual). Phần này thường vẫn
  để `TODO` ở lần tạo draft đầu tiên vì chưa có ai thực thi — không cần Claude
  tự bịa số liệu.
- **A3. Quality evaluation** — đoạn văn đánh giá chất lượng + khuyến nghị.
  Ở bản draft đầu tiên, để `TBD` vì đánh giá chỉ có sau khi test xong.

## B. Timelines and Test Deliverables
- **B1. Timelines** — bảng cột: From, To, Activities, Status, Objectives,
  Result, Notes. Để trống/TBD nếu Jira ticket không có ngày cụ thể.
- **B2. Test deliverables** — bảng cột: No., Artifact, Detailed. 3 dòng cố
  định: Quality evaluation (trỏ về mục A3), Test cases and test execution
  (link TestLink/Xray nếu có), Bug report (ghi rõ "Bug sẽ được report trên
  Jira và link tới story liên quan").

## C. Scope of Features Under Test
- **C1. New features to be tested** — bảng cột: No, Feature, Sub-feature L1,
  Sub-feature L2, Status, Quality Summary, Description, Docs. Đây là bảng
  chính build từ danh sách Jira ticket đầu vào — mỗi ticket (hoặc mỗi
  sub-task/AC quan trọng của ticket) là một dòng. Cột Description viết NGẮN
  GỌN (1 câu, ~15-25 từ) — chi tiết test case cụ thể đã có ở D2, không nhắc
  lại ở đây.
- **C2. Regression test on impacted features** — bảng cột: No, Impacted
  feature, Description. Suy luận từ nội dung epic + ticket xem tính năng nào
  hiện có khả năng bị ảnh hưởng.
- **C3. Non functional tests** — đoạn văn (performance, security... nếu liên
  quan).
- **C4. Other scopes** — đoạn văn (môi trường test, platform, tool...).
- **C5. Features/functions NOT to be tested** — bảng cột: Feature NOT to be
  tested, Reason. Có thể là "None" nếu không có.

## D. Test Approach and Test Design
- **D1. Test approach** — đoạn văn: cách tiếp cận test, môi trường cần setup.
- **D2. Test design** — không còn là 1 đoạn văn chung chung. Mỗi feature lớn
  (khớp cách nhóm trong C1) là 1 mục riêng đánh số D2.1, D2.2, ... theo thứ
  tự trong `test_design`, gồm: overview yêu cầu và phân tích yêu cầu — cả 2
  đều viết dạng **checklist** (bullet list), không phải đoạn văn; bullet nào
  mô tả 1 luồng xử lý tuần tự có thể dùng `-->` trong câu (vd "BC log -->
  Filter rule --> napas_transfer_detail") để thể hiện flow dễ hình dung hơn.
  Sau đó là 2 bảng test case — **Happy case** và **Unhappy case** (cột: No,
  Test Case, Status, Note). Test case bên trong 2 bảng vẫn được thiết kế dựa
  trên các kỹ thuật black-box ISTQB (Equivalence Partitioning, Boundary
  Value Analysis, Decision Table, State Transition, Error Guessing) nhưng
  KHÔNG hiển thị tên kỹ thuật trên Confluence — chỉ gom theo 2 nhóm
  happy/unhappy. Xem cấu trúc `test_design` trong `content_schema.md`.
  `fill_template.py` dựng heading/bullet-list/bảng riêng cho từng feature ở
  đây (`no` trong bảng được đánh số tự động), không chỉ thay text 1 đoạn văn
  như các mục paragraph khác.
- **D3. Traceability matrix** — mô tả cách map test case với requirement;
  bản thân ma trận chi tiết thường nằm ở tool khác (TestLink/Xray), phần này
  trong Confluence chỉ mô tả cách tiếp cận, không cần bảng đầy đủ.

## E. Entry and Exit Criteria
- **E1. Entry criteria** — danh sách bullet (built đã deploy lên môi trường
  test, resource sẵn sàng...).
- **E2. Exit criteria** — danh sách bullet (test case đã chạy xong, không còn
  bug critical, regression đã chạy...).

## F. Risk, Dependencies and Assumptions
- **F1. Risk** — bảng cột: Risk, Mitigation Strategy, Contingency.
- **F2. Assumption** — bảng cột: Assumption to be proven, Impact of
  assumption being incorrect.
- **F3. Dependencies** — bảng cột: Dependencies, Description, Tool.

## Nguyên tắc điền nội dung

Không phải mọi ô đều nên do Claude "sáng tác" đầy đủ. Những phần mang tính
**sự thật/tiến độ** (A2 Summary status, B1 Timelines, A3 Quality evaluation)
nên giữ nguyên placeholder (`TODO`/`TBD`) ở bản draft đầu tiên, vì Claude
không có dữ liệu thật về tiến độ thực thi. Những phần mang tính **phân tích
QA dựa trên nội dung epic + ticket** (A1, C1, C2, C3, C4, D1, D2, E1, E2, F1,
F2, F3) là nơi Claude nên vận dụng hiểu biết domain để viết nội dung có giá
trị thật, không phải điền cho có.
