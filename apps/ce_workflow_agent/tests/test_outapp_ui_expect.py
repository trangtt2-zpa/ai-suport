import unittest

import app


def _stage(slots, **ui):
    base = {"bank_section": False, "id_section": False, "selfie_section": False, "device_field": False}
    base.update(ui)
    return {"slots_found": slots, "ui": base}


class UiExpectTest(unittest.TestCase):
    def test_tc01_three_bank_frames_device_and_ids_pass(self):
        stages = [_stage(3, bank_section=True, device_field=True),
                  _stage(3, id_section=True, selfie_section=True)]
        checks = app._outapp_ui_expect_checks("TC-01", stages)
        self.assertTrue(checks and all(c[3] for c in checks), checks)

    def test_tc01_wrong_bank_frame_count_fails(self):
        stages = [_stage(1, bank_section=True, device_field=True),
                  _stage(3, id_section=True, selfie_section=True)]
        checks = app._outapp_ui_expect_checks("TC-01", stages)
        bad = [c for c in checks if not c[3]]
        self.assertEqual([c[0] for c in bad], ["Số khung upload ảnh Bank"])

    def test_tc14_one_bank_frame_passes(self):
        stages = [_stage(1, bank_section=True, device_field=True),
                  _stage(3, id_section=True, selfie_section=True)]
        self.assertTrue(all(c[3] for c in app._outapp_ui_expect_checks("TC-14", stages)))

    def test_tc15_no_bank_section_and_no_device_field(self):
        stages = [_stage(3, id_section=True, selfie_section=True)]
        checks = app._outapp_ui_expect_checks("TC-15", stages)
        self.assertTrue(all(c[3] for c in checks))
        device = [c for c in checks if c[0] == "Ô Thiết bị từng giao dịch hoặc đăng nhập"]
        self.assertEqual(device[0][1:3], ("không có", "không có"))

    def test_tc15_device_field_present_fails(self):
        stages = [_stage(3, id_section=True, selfie_section=True, device_field=True)]
        self.assertFalse(all(c[3] for c in app._outapp_ui_expect_checks("TC-15", stages)))

    def test_tc15_bank_section_present_fails(self):
        stages = [_stage(3, bank_section=True), _stage(3, id_section=True, selfie_section=True)]
        self.assertFalse(all(c[3] for c in app._outapp_ui_expect_checks("TC-15", stages)))

    def test_tc16_requires_device_field(self):
        ok = [_stage(3, id_section=True, selfie_section=True, device_field=True)]
        missing = [_stage(3, id_section=True, selfie_section=True)]
        self.assertTrue(all(c[3] for c in app._outapp_ui_expect_checks("TC-16", ok)))
        self.assertFalse(all(c[3] for c in app._outapp_ui_expect_checks("TC-16", missing)))

    def test_submit_steps_fail_when_ui_expectation_not_met(self):
        result = {"stages": [_stage(1, bank_section=True, device_field=True) | {"uploads": [{"ok": True}]},
                             _stage(3, id_section=True, selfie_section=True) | {"uploads": [{"ok": True}]}],
                  "final_status": "Chờ xử lý"}
        steps = app._outapp_submit_steps("TC-12", result)
        self.assertEqual(steps["submit"]["status"], "fail")
        self.assertIn("mong đợi: 3", steps["submit"]["actual"])

    def test_tc_without_ui_expect_unchanged(self):
        self.assertEqual(app._outapp_ui_expect_checks("TC-02", []), [])



class RejectStepsTest(unittest.TestCase):
    OLD = {"id": "1"}

    def _result(self, **kw):
        base = {"rejected": True, "status": "Từ chối", "reason": "lý do", "old_ticket": self.OLD,
                "new_ticket": {"id": "2", "hash_link": "abc"}, "new_ticket_count": 1, "diffs": []}
        base.update(kw)
        return base

    def test_pass_when_rejected_and_one_new_ticket_same_info(self):
        steps = app._outapp_reject_steps(self._result())
        self.assertEqual(steps["verify"]["status"], "pass")
        self.assertEqual(steps["final"]["status"], "pass")

    def test_fail_when_no_new_ticket(self):
        steps = app._outapp_reject_steps(self._result(new_ticket=None, new_ticket_count=0))
        self.assertEqual(steps["final"]["status"], "fail")

    def test_fail_when_info_differs(self):
        steps = app._outapp_reject_steps(self._result(
            diffs=[{"field": "phone_zns", "old": 1, "new": 2}]))
        self.assertEqual(steps["final"]["status"], "fail")
        self.assertIn("phone_zns: 1 → 2", steps["final"]["actual"])

    def test_fail_when_not_rejected(self):
        steps = app._outapp_reject_steps(self._result(rejected=False, status="Chờ xử lý"))
        self.assertEqual(steps["verify"]["status"], "fail")

    def test_fail_when_more_than_one_new_ticket(self):
        steps = app._outapp_reject_steps(self._result(new_ticket_count=2))
        self.assertEqual(steps["final"]["status"], "fail")



class UpdateLinkTest(unittest.TestCase):
    def test_status_only_strips_adjacent_button_text(self):
        from automation import browser_outapp as bo
        self.assertEqual(bo._status_only("Chờ khách hàngTạo link cập nhật"), "Chờ khách hàng")
        self.assertEqual(bo._status_only("Chờ xử lý"), "Chờ xử lý")
        self.assertEqual(bo._status_only("Chờ bộ phận khác xử lý"), "Chờ bộ phận khác xử lý")
        self.assertEqual(bo._status_only(None), "")

    def test_steps_pass_when_waiting_and_link_update_in_history(self):
        steps = app._outapp_update_link_steps({
            "waiting_customer": True, "status": "Chờ khách hàng", "chosen_group": "Nhóm A",
            "link_update_created": True, "link_update_rows": ["... Link update: https://x?hash_link=1"]})
        self.assertEqual(steps["verify"]["status"], "pass")
        self.assertEqual(steps["final"]["status"], "pass")
        self.assertIn("Link update: https://x", steps["final"]["actual"])

    def test_steps_fail_without_history_row(self):
        steps = app._outapp_update_link_steps({
            "waiting_customer": True, "status": "Chờ khách hàng", "chosen_group": "Nhóm A",
            "link_update_created": False, "link_update_rows": []})
        self.assertEqual(steps["final"]["status"], "fail")

    def test_steps_fail_when_status_not_waiting(self):
        steps = app._outapp_update_link_steps({
            "waiting_customer": False, "status": "Chờ xử lý", "chosen_group": None,
            "link_update_created": False, "link_update_rows": []})
        self.assertEqual(steps["verify"]["status"], "fail")



class UpdateSubmitStepTest(unittest.TestCase):
    def _steps(self, **up):
        base = {"waiting_customer": True, "status": "Chờ khách hàng", "chosen_group": "G",
                "link_update_created": True, "link_update_rows": ["row"],
                "update_submit": {"url": "https://u", "stages": [{"stage": "Giai đoạn 1", "slots_set": 1,
                                  "slots_found": 1, "uploads": [{"label": "ảnh 1", "ok": True}]}],
                                  "all_uploads_ok": True, "success_screen": True,
                                  "success_text": "Bổ sung thông tin thành công", "submitted_ok": True}}
        base["update_submit"].update(up)
        return app._outapp_update_link_steps(base)

    def test_pass_when_uploads_ok_and_success_screen(self):
        self.assertEqual(self._steps()["update"]["status"], "pass")

    def test_fail_without_success_screen(self):
        steps = self._steps(success_screen=False, submitted_ok=False)
        self.assertEqual(steps["update"]["status"], "fail")
        self.assertIn("không thấy màn", steps["update"]["actual"])

    def test_text_only_stage_is_described(self):
        steps = self._steps(stages=[{"stage": "Giai đoạn 1", "slots_set": 0, "slots_found": 0, "uploads": []}])
        self.assertIn("chỉ điền thông tin", steps["update"]["actual"])

    def test_missing_link_fails(self):
        steps = app._outapp_update_link_steps({"waiting_customer": True, "status": "Chờ khách hàng",
                                               "link_update_created": True, "link_update_rows": ["x"],
                                               "update_submit": None})
        self.assertEqual(steps["update"]["status"], "fail")



class UpdateSlotsTest(unittest.TestCase):
    def _result(self, slots, want):
        return {"waiting_customer": True, "status": "Chờ khách hàng", "chosen_group": "Hình chân dung",
                "link_update_created": True, "link_update_rows": ["r"], "expected_update_slots": want,
                "update_submit": {"url": "u", "stages": [{"stage": "Giai đoạn 1", "slots_found": slots,
                                  "slots_set": slots, "uploads": [{"label": "ảnh", "ok": True}] * slots}],
                                  "all_uploads_ok": True, "success_screen": True,
                                  "success_text": "ok", "submitted_ok": True}}

    def test_one_slot_expected_and_found_passes(self):
        self.assertEqual(app._outapp_update_link_steps(self._result(1, 1))["update"]["status"], "pass")

    def test_wrong_slot_count_fails(self):
        steps = app._outapp_update_link_steps(self._result(2, 1))
        self.assertEqual(steps["update"]["status"], "fail")
        self.assertIn("mong đợi 1", steps["update"]["actual"])

    def test_no_expectation_ignores_slot_count(self):
        self.assertEqual(app._outapp_update_link_steps(self._result(3, None))["update"]["status"], "pass")


if __name__ == "__main__":
    unittest.main()
