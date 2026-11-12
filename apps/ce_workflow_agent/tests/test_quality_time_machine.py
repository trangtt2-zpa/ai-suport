import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jinja2 import Environment, FileSystemLoader


APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))

from services import service_quality_time_machine as qtm  # noqa: E402


class QualityTimeMachineServiceTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_cache_path = qtm.CACHE_PATH
        qtm.CACHE_PATH = Path(self.temp_dir.name) / "qtm-test.sqlite3"
        self.issue = {
            "key": "PCPOP-100",
            "summary": "Retry payment after timeout",
            "description": "Add retry while preserving idempotency.",
            "url": "https://jira.example/browse/PCPOP-100",
        }
        self.catalog = [{
            "id": "E1",
            "kind": "Jira",
            "title": "PCPOP-9 — Duplicate debit",
            "source": "https://jira.example/browse/PCPOP-9",
            "date": "2026-01-01",
            "body": "A delayed callback produced a duplicate debit.",
        }]
        self.valid_llm_report = """{
          "summary": "Review retry risk.",
          "change_fingerprint": ["retry", "callback"],
          "risks": [{
            "id": "R-old",
            "hypothesis": "Delayed callback may duplicate a debit.",
            "likelihood": 4,
            "impact": 4,
            "detectability": 4,
            "confidence": "medium",
            "coverage": "missing",
            "evidence_ids": ["E1"]
          }],
          "tests": [{
            "id": "T-old",
            "risk_ids": ["R-old"],
            "title": "Delayed callback",
            "preconditions": ["Pending transaction"],
            "steps": ["Send callback"],
            "expected": ["One terminal state"],
            "side_effects": ["One debit"],
            "mutation_caught": "Duplicate debit"
          }],
          "evidence": [{
            "id": "E1",
            "classification": "analogous",
            "claim": "Historical duplicate debit."
          }],
          "open_questions": []
        }"""

    def tearDown(self):
        qtm.CACHE_PATH = self.original_cache_path
        self.temp_dir.cleanup()

    def test_extract_json_from_fence(self):
        parsed = qtm._extract_json('```json\n{"summary":"ok"}\n```')
        self.assertEqual(parsed["summary"], "ok")

    def test_normalize_recomputes_risk_and_locks_evidence_source(self):
        raw = {
            "summary": "Review retry risk.",
            "change_fingerprint": ["retry", "callback", "idempotency"],
            "risks": [{
                "id": "OLD-R1",
                "hypothesis": "Delayed callback may duplicate a debit.",
                "likelihood": 4,
                "impact": 4,
                "detectability": 4,
                "confidence": "medium",
                "coverage": "missing",
                "evidence_ids": ["E1", "FAKE"],
                "observed_evidence": "A past issue had a duplicate debit.",
                "change_connection": "The change modifies retry handling.",
                "mitigation": "",
                "business_impact": "Customer balance may be incorrect.",
                "open_questions": [],
            }, {
                "id": "OLD-R2",
                "hypothesis": "Unsupported uncited risk.",
                "evidence_ids": ["FAKE"],
            }],
            "tests": [{
                "id": "OLD-T1",
                "risk_ids": ["OLD-R1"],
                "title": "Delayed callback after timeout",
                "preconditions": ["Pending transaction"],
                "steps": ["Send a delayed callback"],
                "expected": ["One terminal state"],
                "side_effects": ["One debit"],
                "mutation_caught": "Duplicate debit",
            }],
            "evidence": [{
                "id": "E1",
                "source": "https://fabricated.example",
                "classification": "direct",
                "claim": "Historical duplicate debit.",
            }],
            "open_questions": [],
        }

        report = qtm._normalize_report(raw, self.issue, self.catalog, ["Jira"], [])

        self.assertEqual(report["verdict"], "FAIL")
        self.assertEqual(len(report["risks"]), 1)
        self.assertEqual(report["risks"][0]["risk_score"], 64)
        self.assertEqual(report["risks"][0]["priority"], "P0")
        self.assertEqual(report["tests"][0]["risk_ids"], ["R1"])
        self.assertEqual(report["evidence"][0]["source"], self.catalog[0]["source"])
        qtm._validate_report(report)

    def test_invalid_jira_key_is_rejected(self):
        with self.assertRaises(qtm.QualityTimeMachineError):
            qtm._jira_jql("bad key", ["retry"])

    @patch.object(qtm.llm, "_run_claude")
    def test_premortem_retries_with_compact_prompt_after_timeout(self, run_claude):
        run_claude.side_effect = [
            qtm.llm.LLMTimeoutError("first timeout"),
            '{"summary":"ok","risks":[],"tests":[],"evidence":[],"open_questions":[]}',
        ]

        result = qtm.llm.generate_release_premortem(
            self.issue,
            self.catalog * 3,
            ["TestLink unavailable"],
        )

        self.assertIn('"summary":"ok"', result)
        self.assertEqual(run_claude.call_count, 2)
        first_prompt = run_claude.call_args_list[0].args[0]
        retry_prompt = run_claude.call_args_list[1].args[0]
        self.assertLess(len(retry_prompt), len(first_prompt))
        self.assertEqual(
            run_claude.call_args_list[1].kwargs["timeout"],
            qtm.llm.PREMORTEM_RETRY_TIMEOUT_SECONDS,
        )

    @patch.object(qtm.llm, "_run_claude")
    def test_premortem_returns_safe_report_after_two_timeouts(self, run_claude):
        run_claude.side_effect = qtm.llm.LLMTimeoutError("timeout")

        result = qtm.llm.generate_release_premortem(
            self.issue,
            self.catalog,
            ["TestLink unavailable"],
        )
        parsed = qtm._extract_json(result)

        self.assertEqual(parsed["risks"], [])
        self.assertIn("quá thời gian", parsed["open_questions"][0])
        self.assertEqual(run_claude.call_count, 2)

    @patch.object(qtm.llm, "generate_release_premortem")
    @patch.object(qtm, "_collect_evidence")
    @patch.object(qtm.jsvc, "get_issue")
    def test_analyze_runs_end_to_end_with_locked_sources(
        self,
        get_issue,
        collect_evidence,
        generate_release_premortem,
    ):
        get_issue.return_value = self.issue
        collect_evidence.return_value = (self.catalog, ["Jira"], ["TestLink unavailable"])
        generate_release_premortem.return_value = self.valid_llm_report

        issue, report = qtm.analyze("pcpop-100")

        self.assertEqual(issue["key"], "PCPOP-100")
        self.assertEqual(report["verdict"], "FAIL")
        self.assertIn("T1 [P0]", report["regression_copy_text"])
        self.assertFalse(report["analysis_meta"]["cache_hit"])
        self.assertEqual(report["analysis_meta"]["version"], 1)
        get_issue.assert_called_once_with("PCPOP-100")

    @patch.object(qtm.llm, "generate_release_premortem")
    @patch.object(qtm, "_collect_evidence")
    @patch.object(qtm.jsvc, "get_issue")
    def test_same_snapshot_returns_identical_cached_report(
        self,
        get_issue,
        collect_evidence,
        generate_release_premortem,
    ):
        get_issue.return_value = self.issue
        collect_evidence.return_value = (self.catalog, ["Jira"], ["TestLink unavailable"])
        generate_release_premortem.return_value = self.valid_llm_report

        _, first = qtm.analyze("PCPOP-100")
        _, second = qtm.analyze("PCPOP-100")
        loaded = qtm.get_report_by_version("PCPOP-100", 1)

        self.assertEqual(generate_release_premortem.call_count, 1)
        self.assertFalse(first["analysis_meta"]["cache_hit"])
        self.assertTrue(second["analysis_meta"]["cache_hit"])
        self.assertEqual(first["analysis_meta"]["fingerprint"], second["analysis_meta"]["fingerprint"])
        self.assertEqual(first["verdict"], second["verdict"])
        self.assertEqual(first["risks"], second["risks"])
        self.assertEqual(first["tests"], second["tests"])
        self.assertEqual(loaded["risks"], first["risks"])
        self.assertEqual(loaded["analysis_meta"]["version"], 1)

    @patch.object(qtm.llm, "generate_release_premortem")
    @patch.object(qtm, "_collect_evidence")
    @patch.object(qtm.jsvc, "get_issue")
    def test_changed_jira_snapshot_creates_new_version(
        self,
        get_issue,
        collect_evidence,
        generate_release_premortem,
    ):
        changed_issue = dict(self.issue, description="Changed acceptance criteria.", updated="2026-02-01")
        get_issue.side_effect = [self.issue, changed_issue]
        collect_evidence.return_value = (self.catalog, ["Jira"], ["TestLink unavailable"])
        generate_release_premortem.return_value = self.valid_llm_report

        _, first = qtm.analyze("PCPOP-100")
        _, second = qtm.analyze("PCPOP-100")

        self.assertEqual(generate_release_premortem.call_count, 2)
        self.assertNotEqual(first["analysis_meta"]["fingerprint"], second["analysis_meta"]["fingerprint"])
        self.assertEqual(second["analysis_meta"]["version"], 2)

    @patch.object(qtm.llm, "generate_release_premortem")
    @patch.object(qtm, "_collect_evidence")
    @patch.object(qtm.jsvc, "get_issue")
    def test_force_refresh_creates_new_version_for_same_snapshot(
        self,
        get_issue,
        collect_evidence,
        generate_release_premortem,
    ):
        get_issue.return_value = self.issue
        collect_evidence.return_value = (self.catalog, ["Jira"], ["TestLink unavailable"])
        generate_release_premortem.return_value = self.valid_llm_report

        _, first = qtm.analyze("PCPOP-100")
        _, second = qtm.analyze("PCPOP-100", force_refresh=True)

        self.assertEqual(generate_release_premortem.call_count, 2)
        self.assertEqual(first["analysis_meta"]["fingerprint"], second["analysis_meta"]["fingerprint"])
        self.assertEqual(second["analysis_meta"]["version"], 2)
        self.assertFalse(second["analysis_meta"]["cache_hit"])

    @patch.object(qtm.tsvc, "sync_report")
    @patch.object(qtm.tsvc, "list_plans")
    @patch.object(qtm.tsvc, "list_projects")
    def test_collects_bounded_testlink_execution_evidence(
        self,
        list_projects,
        list_plans,
        sync_report,
    ):
        list_projects.return_value = [{"id": "1", "name": "ZaloPay", "active": "1"}]
        list_plans.return_value = [{"id": "20", "name": "[OPF][UO] Retry payment"}]
        sync_report.return_value = {
            "details": [{
                "id": "42",
                "external_id": "CE-T42",
                "name": "Retry payment after timeout",
                "suite": "Payment callback",
                "status": "f",
            }]
        }

        evidence, searched, gaps = qtm._collect_testlink_evidence(
            self.issue,
            ["retry", "payment", "timeout"],
        )

        self.assertTrue(searched)
        self.assertEqual(len(evidence), 1)
        self.assertEqual(evidence[0]["kind"], "TestLink")
        self.assertIn("Fail", evidence[0]["title"])
        self.assertIn("Trạng thái thực thi", evidence[0]["body"])
        self.assertTrue(any("timestamp" in gap for gap in gaps))

    @patch.object(qtm.llm, "generate_release_premortem")
    @patch.object(qtm, "_collect_evidence")
    @patch.object(qtm.jsvc, "get_issue")
    def test_post_release_feedback_updates_learning_metrics(
        self,
        get_issue,
        collect_evidence,
        generate_release_premortem,
    ):
        get_issue.return_value = self.issue
        collect_evidence.return_value = (self.catalog, ["Jira"], ["TestLink unavailable"])
        generate_release_premortem.return_value = self.valid_llm_report
        _, report = qtm.analyze("PCPOP-100")
        meta = report["analysis_meta"]

        saved = qtm.save_feedback(
            issue_key=self.issue["key"],
            fingerprint=meta["fingerprint_full"],
            version=meta["version"],
            outcome="predicted_issue",
            confirmed_risk_ids=["R1", "FAKE"],
            actual_issue_url="https://jira.example/browse/PCPOP-101",
            notes="Duplicate debit reproduced.",
            created_by="qe",
        )
        metrics = qtm.learning_metrics()
        learned, searched = qtm._collect_learned_evidence(
            {**self.issue, "key": "PCPOP-200"},
            ["duplicate", "debit"],
        )

        self.assertEqual(saved["confirmed_risk_ids"], ["R1"])
        self.assertEqual(metrics["evaluated"], 1)
        self.assertEqual(metrics["predicted_matches"], 1)
        self.assertEqual(metrics["learning_rate"], 100.0)
        self.assertTrue(searched)
        self.assertEqual(learned[0]["kind"], "Quality Learning")
        self.assertIn("QE xác nhận", learned[0]["body"])

    @patch.object(qtm.jsvc, "add_comment")
    @patch.object(qtm.llm, "generate_release_premortem")
    @patch.object(qtm, "_collect_evidence")
    @patch.object(qtm.jsvc, "get_issue")
    def test_jira_sync_is_audited_and_not_duplicated(
        self,
        get_issue,
        collect_evidence,
        generate_release_premortem,
        add_comment,
    ):
        get_issue.return_value = self.issue
        collect_evidence.side_effect = lambda _issue: (self.catalog, ["Jira"], [])
        generate_release_premortem.return_value = self.valid_llm_report
        add_comment.return_value = {"id": "comment-1"}
        _, report = qtm.analyze("PCPOP-100")
        meta = report["analysis_meta"]

        first = qtm.sync_report_to_jira(
            issue_key=self.issue["key"],
            fingerprint=meta["fingerprint_full"],
            version=meta["version"],
            created_by="qe",
        )
        second = qtm.sync_report_to_jira(
            issue_key=self.issue["key"],
            fingerprint=meta["fingerprint_full"],
            version=meta["version"],
            created_by="qe",
        )

        self.assertTrue(first["created"])
        self.assertTrue(second["already_synced"])
        add_comment.assert_called_once()

    @patch.object(qtm.tsvc, "create_case")
    @patch.object(qtm.llm, "generate_release_premortem")
    @patch.object(qtm, "_collect_evidence")
    @patch.object(qtm.jsvc, "get_issue")
    def test_testlink_sync_creates_each_recommended_case_once(
        self,
        get_issue,
        collect_evidence,
        generate_release_premortem,
        create_case,
    ):
        get_issue.return_value = self.issue
        collect_evidence.side_effect = lambda _issue: (self.catalog, ["Jira"], [])
        generate_release_premortem.return_value = self.valid_llm_report
        create_case.return_value = {"id": "42", "external_id": "CE-T42"}
        _, report = qtm.analyze("PCPOP-100")
        meta = report["analysis_meta"]

        first = qtm.sync_tests_to_testlink(
            issue_key=self.issue["key"],
            fingerprint=meta["fingerprint_full"],
            version=meta["version"],
            project_id="1",
            suite_id="2",
            created_by="qe",
        )
        second = qtm.sync_tests_to_testlink(
            issue_key=self.issue["key"],
            fingerprint=meta["fingerprint_full"],
            version=meta["version"],
            project_id="1",
            suite_id="2",
            created_by="qe",
        )

        self.assertEqual(len(first["created"]), 1)
        self.assertEqual(second["skipped"], ["T1"])
        create_case.assert_called_once()

    @patch.object(qtm.llm, "generate_release_premortem")
    @patch.object(qtm, "_collect_evidence")
    @patch.object(qtm.jsvc, "get_issue")
    def test_mr_diff_context_is_persisted_and_changes_snapshot(
        self,
        get_issue,
        collect_evidence,
        generate_release_premortem,
    ):
        get_issue.return_value = self.issue
        collect_evidence.side_effect = lambda _issue: (self.catalog, ["Jira"], [])
        generate_release_premortem.return_value = self.valid_llm_report
        context = "Changed files: retry_handler.py\nAdded idempotency guard."
        context_id = qtm.save_change_context(self.issue["key"], context, "qe")

        self.assertEqual(qtm.get_change_context(self.issue["key"], context_id), context)
        _, without_context = qtm.analyze("PCPOP-100")
        _, with_context = qtm.analyze("PCPOP-100", change_context=context)

        without_context_gaps = generate_release_premortem.call_args_list[0].args[2]
        with_context_gaps = generate_release_premortem.call_args_list[1].args[2]
        self.assertIn(
            "Chưa có thông tin kỹ thuật từ Merge Request hoặc code thay đổi.",
            without_context_gaps,
        )
        self.assertNotIn(
            "Chưa có thông tin kỹ thuật từ Merge Request hoặc code thay đổi.",
            with_context_gaps,
        )
        self.assertNotEqual(
            without_context["analysis_meta"]["fingerprint"],
            with_context["analysis_meta"]["fingerprint"],
        )
        self.assertTrue(with_context["analysis_meta"]["has_change_context"])
        self.assertEqual(
            generate_release_premortem.call_args.kwargs["change_context"],
            context,
        )

    @patch.object(qtm.llm, "generate_release_premortem")
    @patch.object(qtm, "_collect_evidence")
    @patch.object(qtm.jsvc, "get_issue")
    def test_gitlab_context_is_recorded_as_current_change_source(
        self,
        get_issue,
        collect_evidence,
        generate_release_premortem,
    ):
        get_issue.return_value = self.issue
        collect_evidence.return_value = (self.catalog, ["Jira"], [])
        generate_release_premortem.return_value = self.valid_llm_report
        context = "\n".join([
            qtm.gitsvc.CONTEXT_MARKER,
            "MR URL: https://gitlab.example/group/project/-/merge_requests/7",
            "Project: group/project",
            "MR IID: !7",
            "Title: Add retry guard",
            "State: opened",
            "Branches: feature/retry -> main",
            "Head SHA: abc123",
            "Merge status: mergeable",
            "Changed files reported: 1",
            "Diff files collected: 1",
            "Diffs unavailable: 0",
            "Files truncated by QTM limit: 0",
            "File names omitted by context limit: 0",
            "Diff excerpts omitted by context limit: 0",
            "",
            "Changed files:",
            "- [modified] retry.py",
        ])

        _, report = qtm.analyze("PCPOP-100", change_context=context)

        self.assertIn(
            "GitLab MR (current change)",
            report["source_coverage"]["searched"],
        )
        self.assertIn(
            "https://gitlab.example/group/project/-/merge_requests/7",
            report["change"]["sources"],
        )

    @patch.object(qtm.llm, "generate_release_premortem")
    @patch.object(qtm, "_collect_evidence")
    @patch.object(qtm.jsvc, "get_issue")
    def test_analyze_reuses_preloaded_jira_snapshot(
        self,
        get_issue,
        collect_evidence,
        generate_release_premortem,
    ):
        collect_evidence.return_value = (self.catalog, ["Jira"], [])
        generate_release_premortem.return_value = self.valid_llm_report

        issue, _report = qtm.analyze("PCPOP-100", issue=self.issue)

        self.assertEqual(issue, self.issue)
        get_issue.assert_not_called()

    def test_risk_aware_checklist_auto_fills_material_coverage(self):
        report = qtm._normalize_report({
            "summary": "Review retry risk.",
            "change_fingerprint": ["retry"],
            "risks": [{
                "id": "R-old",
                "hypothesis": "Delayed callback may duplicate a debit.",
                "likelihood": 4,
                "impact": 4,
                "detectability": 4,
                "confidence": "medium",
                "coverage": "missing",
                "evidence_ids": ["E1"],
            }],
            "tests": [{
                "id": "T-old",
                "risk_ids": ["R-old"],
                "title": "Delayed callback",
                "preconditions": ["Pending transaction"],
                "steps": ["Send delayed callback"],
                "expected": ["One terminal state"],
                "side_effects": ["One debit"],
                "mutation_caught": "Duplicate debit",
            }],
            "evidence": [{
                "id": "E1",
                "classification": "analogous",
                "claim": "Historical duplicate debit.",
            }],
            "open_questions": [],
        }, self.issue, self.catalog, ["Jira"], [])

        checklist, coverage = qtm.ensure_checklist_risk_coverage(
            "**1/ Feature test**\n- Verify AC\n\n**2/ Regression test**\n- Existing flow",
            report,
        )

        self.assertIn("[R1]", checklist)
        self.assertEqual(coverage["material_covered"], 1)
        self.assertEqual(coverage["material_total"], 1)
        self.assertEqual(coverage["auto_added_tests"], 1)
        self.assertEqual(coverage["release_gate"], "PENDING_EXECUTION")

    @patch.object(qtm.llm, "_run_claude")
    def test_test_design_prompt_includes_versioned_risk_context(self, run_claude):
        run_claude.return_value = (
            "**1/ Feature test**\n- AC\n\n**2/ Regression test**\n- [R1] Retry\n"
            f"{qtm.llm.SOURCES_MARKER}\nKhông có"
        )
        checklist, _ = qtm.llm.generate_test_checklist(
            self.issue,
            [],
            risk_context="[R1] P0 duplicate debit",
        )

        prompt = run_claude.call_args.args[0]
        self.assertIn("Quality Time Machine risk context", prompt)
        self.assertIn("[R1] P0 duplicate debit", prompt)
        self.assertIn("[R1] Retry", checklist)

    def test_change_impact_graph_links_files_mechanisms_risks_and_tests(self):
        report = qtm._normalize_report(
            qtm._extract_json(self.valid_llm_report),
            self.issue,
            self.catalog,
            ["Jira"],
            [],
        )
        context = "\n".join([
            qtm.gitsvc.CONTEXT_MARKER,
            "MR URL: https://gitlab.example/group/project/-/merge_requests/7",
            "Project: group/project",
            "MR IID: !7",
            "Title: Add retry guard",
            "State: opened",
            "Branches: feature/retry -> main",
            "Head SHA: abc123",
            "Merge status: mergeable",
            "Changed files reported: 1",
            "Diff files collected: 1",
            "Diffs unavailable: 0",
            "Files truncated by QTM limit: 0",
            "File names omitted by context limit: 0",
            "Diff excerpts omitted by context limit: 0",
            "",
            "MR description:",
            "Protect retry with an idempotency guard.",
            "",
            "Changed files:",
            "- [modified] src/retry_handler.py",
            "",
            "Diff excerpts (code context only; not proof of runtime behavior):",
            "### src/retry_handler.py",
            "+ ensure_idempotency_before_retry()",
        ])

        graph = qtm.build_change_impact_graph(report, context)

        self.assertEqual(graph["files"][0]["path"], "src/retry_handler.py")
        self.assertTrue(graph["files"][0]["diff_available"])
        retry = next(
            item for item in graph["mechanisms"]
            if item["key"] == "retry_idempotency"
        )
        self.assertIn("F1", retry["file_ids"])
        self.assertTrue(any(
            edge["from"] == "R1"
            and edge["to"] == "T1"
            and edge["confidence"] == "exact"
            for edge in graph["edges"]
        ))
        self.assertEqual(graph["coverage"]["material_percent"], 100)
        self.assertEqual(graph["coverage"]["status"], "READY_FOR_QE_REVIEW")

    def test_change_impact_graph_exposes_context_gaps(self):
        report = qtm._normalize_report(
            qtm._extract_json(self.valid_llm_report),
            self.issue,
            self.catalog,
            ["Jira"],
            [],
        )
        context = "\n".join([
            qtm.gitsvc.CONTEXT_MARKER,
            "MR URL: https://gitlab.example/group/project/-/merge_requests/7",
            "Project: group/project",
            "MR IID: !7",
            "Diffs unavailable: 1",
            "Files truncated by QTM limit: 2",
            "File names omitted by context limit: 0",
            "Diff excerpts omitted by context limit: 1",
            "",
            "Changed files:",
            "- [modified] src/retry_handler.py",
        ])

        graph = qtm.build_change_impact_graph(report, context)

        self.assertEqual(graph["coverage"]["diff_gap_count"], 4)
        self.assertEqual(graph["coverage"]["status"], "REVIEW_GAPS")

    def test_change_impact_graph_without_files_is_insufficient_context(self):
        report = qtm._normalize_report(
            qtm._extract_json(self.valid_llm_report),
            self.issue,
            self.catalog,
            ["Jira"],
            [],
        )
        report["impact_graph"] = qtm.build_change_impact_graph(report, "")

        self.assertEqual(
            report["impact_graph"]["coverage"]["status"],
            "INSUFFICIENT_CONTEXT",
        )
        test_design_context = qtm.risk_context_for_test_design(report)
        self.assertIn("Change Impact & Coverage Graph", test_design_context)
        self.assertIn("design coverage only", test_design_context)

    def test_result_template_renders(self):
        report = qtm._normalize_report({
            "summary": "Review retry risk.",
            "change_fingerprint": ["retry"],
            "risks": [{
                "id": "R1",
                "hypothesis": "Delayed callback may duplicate a debit.",
                "likelihood": 4,
                "impact": 4,
                "detectability": 4,
                "confidence": "medium",
                "coverage": "missing",
                "evidence_ids": ["E1"],
            }],
            "tests": [{
                "id": "T1",
                "risk_ids": ["R1"],
                "title": "Delayed callback",
                "preconditions": ["Pending transaction"],
                "steps": ["Send callback"],
                "expected": ["One terminal state"],
                "side_effects": ["One debit"],
                "mutation_caught": "Duplicate debit",
            }],
            "evidence": [{
                "id": "E1",
                "classification": "analogous",
                "claim": "Historical duplicate debit.",
            }],
            "open_questions": [],
        }, self.issue, self.catalog, ["Jira"], ["TestLink unavailable"])
        report["impact_graph"] = qtm.build_change_impact_graph(
            report,
            "\n".join([
                "Changed files:",
                "- [modified] retry_handler.py",
                "",
                "Diff excerpts (code context only; not proof of runtime behavior):",
                "### retry_handler.py",
                "+ apply idempotency guard before retry",
            ]),
        )
        report["regression_copy_text"] = qtm.regression_copy_text(report)
        report["analysis_meta"] = {
            "fingerprint": "abc123def456",
            "fingerprint_full": "abc123def456-full",
            "version": 1,
            "created_display": "30/07/2026 10:00",
            "cache_hit": True,
            "jira_updated_display": "30/07/2026 09:30",
            "source_count": 1,
        }
        env = Environment(loader=FileSystemLoader(str(APP_DIR / "templates")))
        html = env.get_template("quality_time_machine.html").render(
            user="qe",
            section="quality-time-machine",
            slug=None,
            flashes=[],
            key=self.issue["key"],
            issue=self.issue,
            report=report,
            feedback=None,
            learning_metrics={
                "evaluated": 1,
                "predicted_matches": 1,
                "missed": 0,
                "clean": 0,
                "learning_rate": 100.0,
            },
            context_id="",
            change_context="",
            gitlab_status={
                "configured": True,
                "url": "https://gitlab.example.internal",
                "max_diff_files": 50,
            },
            gitlab_mr={
                "url": "https://gitlab.example.internal/group/project/-/merge_requests/7",
                "project": "group/project",
                "iid": 7,
                "title": "Add retry guard",
                "state": "opened",
                "source_branch": "feature/retry",
                "target_branch": "main",
                "head_sha": "abc1234567890",
                "changed_count": "2",
                "collected_files": "2",
                "unavailable_diffs": "0",
                "truncated_files": "0",
                "file_names_omitted": "0",
                "context_diffs_omitted": "0",
            },
            gitlab_auto_detected=True,
            gitlab_auto_source="impact_analysis",
            gitlab_auto_reference_count=1,
            gitlab_auto_error="",
            skip_auto_mr=False,
        )
        self.assertIn("Quality Time Machine", html)
        self.assertIn('<span aria-hidden="true">📖</span> Guide', html)
        self.assertIn("Cách đọc kết quả trong 60 giây", html)
        self.assertIn("Rủi ro không phải bug đã tồn tại.", html)
        self.assertIn("Delayed callback may duplicate a debit", html)
        self.assertIn("Bộ kiểm thử được đề xuất", html)
        self.assertIn("Phiên bản #1", html)
        self.assertIn("Kết quả ổn định từ lần phân tích trước", html)
        self.assertIn("Phân tích lại", html)
        self.assertIn("Post-release learning", html)
        self.assertIn("Hệ thống học từ kết quả sau phát hành", html)
        self.assertIn("Đây không phải tỷ lệ test pass hay quyết định release.", html)
        self.assertIn("Tỷ lệ bắt trúng khi có issue", html)
        self.assertIn("Đăng lên Jira", html)
        self.assertIn("Tạo test case trong TestLink", html)
        self.assertNotIn("GitLab Merge Request · Change intelligence", html)
        self.assertNotIn("Tự phát hiện từ Impact Analysis", html)
        self.assertIn("Thêm MR hoặc mô tả kỹ thuật", html)
        self.assertIn("GitLab Merge Request URL", html)
        self.assertIn('action="/quality-time-machine/analyze"', html)
        self.assertNotIn("Đọc MR và phân tích", html)
        self.assertNotIn("Áp dụng context thủ công", html)
        self.assertIn("Change Impact &amp; Coverage Graph", html)
        self.assertIn("File đã nối với cơ chế", html)
        self.assertIn("Liên kết suy luận — cần QE xác nhận", html)
        self.assertIn("Graph đo độ bao phủ ở bước thiết kế", html)

    def test_risk_aware_test_design_template_renders_flow_and_gates(self):
        env = Environment(loader=FileSystemLoader(str(APP_DIR / "templates")))
        html = env.get_template("test_design.html").render(
            user="qe",
            section="test-design",
            slug=None,
            flashes=[],
            key=self.issue["key"],
            issue={**self.issue, "issue_type": "Story"},
            checklist_raw=(
                "**1/ Feature test**\n- Verify AC\n\n"
                "**2/ Regression test**\n- [R1] Delayed callback"
            ),
            checklist_html="<p>Checklist</p>",
            confluence_used=[{
                "url": "https://confluence.example/page",
                "title": "Payment retry",
                "space": "PD",
            }],
            qtm_version=1,
            risk_report={"verdict": "REVIEW"},
            coverage={
                "design_gate": "REVIEW",
                "release_gate": "PENDING_EXECUTION",
                "material_total": 1,
                "material_covered": 1,
                "auto_added_tests": 0,
                "missing_risk_ids": [],
                "open_questions": ["Expected retry limit?"],
                "qtm_verdict": "REVIEW",
            },
        )

        self.assertIn("Risk-aware coverage gate", html)
        self.assertIn("1/1", html)
        self.assertIn("Chờ execution", html)
        self.assertIn("QE review &amp; execution", html)
        self.assertIn('data-loading-container-id="test-design-results-workspace"', html)
        self.assertIn('id="test-design-results-workspace" data-loading-container', html)

    def test_ce_knowledge_template_uses_scoped_bot_loading(self):
        env = Environment(loader=FileSystemLoader(str(APP_DIR / "templates")))
        html = env.get_template("kb.html").render(
            user="qe",
            section="kb",
            slug=None,
            flashes=[],
            q="",
            answer_html=None,
            confluence_used=[],
        )

        self.assertIn('data-loading-container-id="kb-results-workspace"', html)
        self.assertIn('data-cancel-label="Hủy tra cứu"', html)
        self.assertIn('id="kb-results-workspace" data-loading-container', html)
        self.assertIn("Câu trả lời sẽ hiển thị tại đây", html)


if __name__ == "__main__":
    unittest.main()
