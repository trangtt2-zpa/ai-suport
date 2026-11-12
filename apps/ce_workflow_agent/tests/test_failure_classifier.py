"""Hàm JS classifyFailure() trong feature_detail.html (quyết định case Fail nào được hiện nút
"🐞 Xác nhận lỗi") chạy qua Node với mẫu kết quả lấy từ lịch sử chạy thật."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
TEMPLATE = APP_DIR / "templates" / "feature_detail.html"


def _classifier_source():
    t = TEMPLATE.read_text(encoding="utf-8")
    start = t.index("// <failure-classifier>")
    end = t.index("// </failure-classifier>")
    return t[start:end]


def classify(texts):
    script = _classifier_source() + "\nconst inp = JSON.parse(require('fs').readFileSync(0, 'utf8'));\n" \
        "process.stdout.write(JSON.stringify(inp.map(classifyFailure)));\n"
    out = subprocess.run(["node", "-e", script], input=json.dumps(texts), capture_output=True,
                         text=True, check=True)
    return json.loads(out.stdout)


@unittest.skipUnless(shutil.which("node"), "cần Node để chạy JS")
class ClassifyFailureTest(unittest.TestCase):
    def test_kinds_from_real_run_history(self):
        samples = {
            # TC-MR-017: sai so với mong đợi, có mã bug đã biết
            "✅ Có 23 phòng ban dạng Mã - Tên: 23\n❌ Không có option rác (BUG-MR-08 nếu có \"Vui lòng chọn\"): "
            "['Vui lòng chọn'] (mong đợi: không có)\n✅ Option đầu: BC": ("bug", ["BUG-MR-08"]),
            # TC-FB-026: mất mạng
            "❌ Lỗi automation (không phải kết quả nghiệp vụ): Page.goto: net::ERR_INTERNET_DISCONNECTED "
            "at https://qc-support.zalopay.vn/ce/master/v4": ("automation", []),
            # TC-MR-059: locator — đã có dòng ✅ trước đó nhưng không có dòng sai nghiệp vụ nào
            "✅ Loại 1 có TransID: Mô tả chi tiết: x\n❌ Lỗi automation (không phải kết quả nghiệp vụ): "
            "Locator.input_value: Timeout 30000ms exceeded": ("automation", []),
            # TC-MR-044: nạp tiền lỗi
            "❌ Chuẩn bị dữ liệu thất bại ở bước nạp 100000đ: bookkeeping trả returncode=0, "
            "returnmessage=MapDirectoryException: ZasId not found": ("data", []),
            # TC-FB-028: gRPC tạo user lỗi (có chữ "timeout"-giống nhưng vẫn là dữ liệu)
            "❌ Chuẩn bị dữ liệu thất bại ở bước tạo user (RegisterByPhone): StatusCode.UNAVAILABLE — "
            "failed to connect to all addresses; Timeout": ("data", []),
            # Có cả dòng sai nghiệp vụ lẫn lỗi automation → vẫn nghi lỗi sản phẩm
            "❌ Giá trị sau khi rời ô (BUG-MR-01 nếu ra 10,005): 10,005 (mong đợi: 1,000)\n"
            "❌ Lỗi automation (không phải kết quả nghiệp vụ): Locator.click: Timeout": ("bug", ["BUG-MR-01"]),
            # Sai nghiệp vụ không có mã bug; nhiều mã bug trùng chỉ lấy 1 lần
            "❌ Ngày giao dịch trống (BUG-MR-06): x (mong đợi: )\n❌ Ngày nhập lại được (BUG-MR-06): True "
            "(mong đợi: False)\n❌ Tạo yêu cầu thành công: lỗi (mong đợi: tạo được)": ("bug", ["BUG-MR-06"]),
            # Case kiểu cũ: lỗi request từ trình duyệt
            "Lỗi: Failed to fetch": ("automation", []),
            "Lỗi: TimeoutError: Timeout 300000ms exceeded": ("automation", []),
            # Case kiểu cũ: lỗi khác không theo mẫu → để QE xem
            "Trạng thái ticket sau duyệt: Từ chối": ("review", []),
        }
        got = classify(list(samples))
        for (text, (kind, bugs)), g in zip(samples.items(), got):
            self.assertEqual((g["kind"], g["bugs"]), (kind, bugs), text[:60])

    def test_labels_and_bug_button_rule(self):
        got = classify(["❌ a (BUG-FB-05 nếu trống): x (mong đợi: y)", "❌ Lỗi automation (không phải kết quả nghiệp vụ): z",
                        "❌ Chuẩn bị dữ liệu thất bại: z", "khác"])
        self.assertEqual([g["reportable"] for g in got], [True, False, False, True])
        self.assertIn("BUG-FB-05", got[0]["label"])
        self.assertIn("Nghi lỗi sản phẩm", got[0]["label"])
        self.assertIn("Lỗi automation", got[1]["label"])
        self.assertIn("Lỗi dữ liệu test", got[2]["label"])
        self.assertIn("Cần QE xem", got[3]["label"])


class TemplateWiringTest(unittest.TestCase):
    def test_button_follows_classification(self):
        t = TEMPLATE.read_text(encoding="utf-8")
        pill = t[t.index("function setStatusPill"):]
        self.assertIn("classifyFailure(", pill[:900])
        self.assertIn('id="tc-failkind-{{ tc.id }}"', t)
        # Description bug ghi phân loại để người đọc đối chiếu.
        desc = t[t.index("function buildBugDescription"):]
        self.assertIn("Phân loại", desc[:3000])


if __name__ == "__main__":
    unittest.main()
