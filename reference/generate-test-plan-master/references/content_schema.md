# Schema của `content.json`

Đây là nội dung Claude cần tự soạn (đọc dữ liệu Jira ticket + epic doc rồi
suy nghĩ như một QA lead) trước khi gọi `create_draft.py`. Tất cả field đều
optional theo nghĩa: field nào không đưa vào sẽ giữ nguyên placeholder gốc
của template (xem `template_sections.md` để biết field nào NÊN bỏ qua vì là
dữ liệu tiến độ thực thi, không phải phân tích).

```json
{
  "project_overview": {
    "summary": [
      "Bullet 1: epic đang test cái gì (thay đổi/tính năng chính)",
      "Bullet 2: vì sao cần thay đổi này (vấn đề/động lực)",
      "Bullet 3: phạm vi tổng quan (các luồng/thành phần chính bị ảnh hưởng)"
    ],
    "references": [
      {"label": "Tech spec (dev) - <tên trang>", "url": "https://confluence.zalopay.vn/..."},
      {"label": "Requirement (PO) - <tên trang>", "url": "https://confluence.zalopay.vn/..."}
    ]
  },

  "quality_evaluation": "Thường để nguyên TBD ở bản draft đầu tiên — chỉ điền nếu đã có kết quả test.",

  "features": [
    {
      "no": 1,
      "feature": "Tên feature lớn (thường lấy từ epic hoặc nhóm ticket)",
      "sub_l1": "Sub-feature cấp 1 (thường lấy từ summary của 1 Jira ticket)",
      "sub_l2": "Sub-feature cấp 2 nếu có (vd: từ subtask)",
      "status": "TODO",
      "quality_summary": "",
      "description": "Mô tả ngắn scenario cần test, dựa trên summary/description/AC của ticket",
      "docs": "Link Jira ticket, vd: https://jira.zalopay.vn/browse/ABC-101"
    }
  ],

  "regression_candidates": [
    {
      "no": 1,
      "impacted_feature": "Tên tính năng hiện có có khả năng bị ảnh hưởng",
      "description": "Vì sao tính năng mới có thể ảnh hưởng tới tính năng này"
    }
  ],

  "non_functional_tests": "Đoạn văn: có cần test hiệu năng/bảo mật/tải không, vì sao.",

  "other_scopes": "Đoạn văn: môi trường test, platform, tool đặc thù cho epic này.",

  "not_to_be_tested": [
    {"feature": "Tên tính năng KHÔNG test trong lần này", "reason": "Lý do"}
  ],

  "test_approach": "Đoạn văn: cách tiếp cận test (manual/automation, loại môi trường cần setup).",

  "test_design": [
    {
      "feature": "Tên feature lớn — PHẢI khớp giá trị `feature` dùng trong mảng `features` ở trên. Mỗi phần tử ở đây thành 1 mục đánh số D2.1, D2.2, ... theo đúng thứ tự trong mảng",
      "requirement_overview": ["Bullet 1: tóm tắt yêu cầu của feature này (dựa trên epic doc + ticket liên quan)", "Bullet 2: ..."],
      "requirement_analysis": ["Bullet: logic/điều kiện chính, input-output, luồng cần chú ý — không lặp lại nguyên văn overview", "Nếu mô tả 1 luồng xử lý tuần tự, có thể dùng \"-->\" ngay trong bullet, vd: \"BC log --> Filter rule --> Transformer rule --> napas_transfer_detail\""],
      "happy_case": [
        {"test_case": "Mô tả test case mức high-level (1 dòng = 1 ý cần verify, không phải bước thực thi chi tiết)", "status": "TODO", "note": ""}
      ],
      "unhappy_case": [
        {"test_case": "...", "status": "TODO", "note": ""}
      ]
    }
  ],

  "entry_criteria": [
    "Build đã deploy lên môi trường test",
    "Có đủ tài khoản/test data cần thiết"
  ],

  "exit_criteria": [
    "Toàn bộ test case đã chạy, không còn bug mức Critical/Blocker",
    "Regression liên quan đã pass"
  ],

  "risks": [
    {"risk": "...", "mitigation": "...", "contingency": "..."}
  ],

  "assumptions": [
    {"assumption": "...", "impact": "..."}
  ],

  "dependencies": [
    {"dependency": "...", "description": "...", "tool": "Jira / TestLink / ..."}
  ]
}
```

## Lưu ý khi soạn nội dung

- `project_overview.summary`: viết dạng checklist (mỗi bullet 1 ý), KHÔNG
  viết đoạn văn dài — 3-5 bullet ngắn là đủ, để người đọc lướt nhanh nắm được
  epic đang test cái gì/vì sao/phạm vi.
- `project_overview.references`: liệt kê lại đúng các link Confluence dev
  (tech spec) và PO (requirement) mà user đã cung cấp khi giao việc — mục
  đích để người đọc test plan trace ngược lại tài liệu gốc, không phải để
  Claude tự tìm thêm link khác. Nếu chỉ có 1 link (hoặc chỉ có 1 trong 2
  loại dev/PO), liệt kê đúng số link thực có, không bịa thêm cho đủ cặp.
- `features`: mỗi Jira ticket đầu vào nên thành ít nhất 1 dòng. Nếu một
  ticket có nhiều acceptance criteria khác biệt rõ rệt, có thể tách thành
  nhiều dòng (khác `sub_l2`) — nhưng đừng tách quá vụn, mục tiêu là người đọc
  hình dung được phạm vi test, không phải liệt kê lại toàn bộ AC.
- `features[].description`: viết NGẮN GỌN — 1 câu duy nhất (khoảng 15-25 từ),
  nêu đúng cái sẽ verify. Không liệt kê lại toàn bộ chi tiết kỹ thuật hay
  từng field/case nhỏ trong 1 câu — bảng C1 chỉ cần đủ để người đọc hình dung
  phạm vi, chi tiết test case cụ thể đã có ở D2 (Test design).
- `regression_candidates`: suy luận từ nội dung epic doc + component/label
  của ticket xem tính năng nào hiện có dùng chung logic/data với epic này.
  Nếu epic mô tả rõ tính năng liên quan, ưu tiên dùng thông tin đó hơn đoán
  mò.
- Những mảng để trống (`[]`) sẽ được điền một dòng mặc định kiểu "None
  identified" — không để trống hoàn toàn gây mất cấu trúc bảng.
- Không tự bịa số liệu tiến độ (ngày tháng, % hoàn thành, PiC thật) nếu không
  có trong dữ liệu Jira/epic doc — để nguyên `TODO`/`TBD` còn hơn bịa sai.
- `test_design`: một phần tử = một feature lớn (nhóm feature, không phải từng
  ticket riêng lẻ) — group theo đúng cách đã nhóm trong `features`, và theo
  đúng thứ tự đó vì thứ tự trong mảng quyết định số D2.1/D2.2/... Với mỗi
  feature: viết `requirement_overview` (yêu cầu tổng quan) và
  `requirement_analysis` (phân tích — logic/điều kiện chính cần chú ý, không
  diễn giải lại overview) — cả 2 đều là **list string** (checklist), KHÔNG
  phải đoạn văn, mỗi bullet 1 ý ngắn. Nếu một bullet cần mô tả 1 luồng xử lý
  tuần tự (A dẫn tới B dẫn tới C), dùng `"-->"` ngay trong text của bullet đó
  (vd `"BC log --> Filter rule --> Transformer rule --> napas_transfer_detail"`)
  để người đọc hình dung flow nhanh hơn là viết câu văn xuôi.
- `test_design[].happy_case` / `unhappy_case`: đây là bước **thiết kế** test
  case — vẫn phải tư duy bằng các kỹ thuật black-box ISTQB (Equivalence
  Partitioning, Boundary Value Analysis, Decision Table, State Transition,
  Error Guessing) để đảm bảo bao phủ đủ góc độ, nhưng khi ghi vào JSON/hiển
  thị trên Confluence CHỈ gom theo 2 nhóm — `happy_case` (luồng chính, input
  hợp lệ — thường ra từ Equivalence Partitioning/Decision Table/State
  Transition ở nhánh đúng, biên hợp lệ của Boundary Value Analysis) và
  `unhappy_case` (input không hợp lệ, lỗi, biên sai, trạng thái bất thường —
  thường ra từ Error Guessing, nhánh sai của Decision Table/State Transition,
  biên vượt ngưỡng của Boundary Value Analysis). KHÔNG hiển thị lại tên kỹ
  thuật trong output — kỹ thuật chỉ là công cụ tư duy khi thiết kế, không phải
  cột hiển thị.
  - Mỗi test case là 1 object `{test_case, status, note}` — `test_case` viết
    ở mức **high-level** (1 dòng = 1 ý cần verify, không phải bước thực thi
    chi tiết step-by-step). `status` để `"TODO"` (đây là dữ liệu tiến độ thực
    thi chưa tồn tại ở bước tạo draft, không tự bịa kết quả). `note` để trống
    `""` trừ khi có ghi chú thực sự cần thiết (vd. phụ thuộc môi trường/data
    đặc biệt).
  - Không ép feature nào cũng phải có cả `happy_case` lẫn `unhappy_case` —
    nếu một nhóm thực sự không có case nào phù hợp, bỏ trống mảng đó (bảng
    tương ứng sẽ không được render) thay vì bịa case cho có.
