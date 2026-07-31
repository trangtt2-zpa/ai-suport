#!/usr/bin/env python3
"""Validate a Quality Time Machine JSON report using only the standard library."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


VERDICTS = {"PASS", "REVIEW", "FAIL", "INSUFFICIENT_EVIDENCE"}
PRIORITIES = {"P0", "P1", "P2", "P3"}
CONFIDENCE = {"low", "medium", "high"}
COVERAGE = {"covered", "partial", "missing", "unknown"}
CLASSIFICATIONS = {"direct", "analogous", "contextual"}


def require(condition: bool, message: str, errors: list[str]) -> None:
    if not condition:
        errors.append(message)


def is_nonempty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def is_string_list(value: Any) -> bool:
    return isinstance(value, list) and all(is_nonempty_string(item) for item in value)


def is_nonempty_string_list(value: Any) -> bool:
    return is_string_list(value) and bool(value)


def priority_for(score: int) -> str:
    if score >= 60:
        return "P0"
    if score >= 30:
        return "P1"
    if score >= 12:
        return "P2"
    return "P3"


def validate(report: Any) -> list[str]:
    errors: list[str] = []
    require(isinstance(report, dict), "root must be an object", errors)
    if not isinstance(report, dict):
        return errors

    require(report.get("report_version") == "1.0", "report_version must be '1.0'", errors)
    require(report.get("verdict") in VERDICTS, "verdict is invalid", errors)

    change = report.get("change")
    require(isinstance(change, dict), "change must be an object", errors)
    if isinstance(change, dict):
        require(is_nonempty_string(change.get("title")), "change.title is required", errors)
        require(is_nonempty_string_list(change.get("sources")), "change.sources must be a non-empty string list", errors)

    source_coverage = report.get("source_coverage")
    require(isinstance(source_coverage, dict), "source_coverage must be an object", errors)
    if isinstance(source_coverage, dict):
        require(is_nonempty_string_list(source_coverage.get("searched")), "source_coverage.searched must be a non-empty string list", errors)
        require(is_string_list(source_coverage.get("gaps")), "source_coverage.gaps must be a string list", errors)

    evidence = report.get("evidence")
    require(isinstance(evidence, list), "evidence must be a list", errors)
    evidence_ids: set[str] = set()
    if isinstance(evidence, list):
        for index, item in enumerate(evidence):
            prefix = f"evidence[{index}]"
            require(isinstance(item, dict), f"{prefix} must be an object", errors)
            if not isinstance(item, dict):
                continue
            evidence_id = item.get("id")
            require(is_nonempty_string(evidence_id), f"{prefix}.id is required", errors)
            if is_nonempty_string(evidence_id):
                require(evidence_id not in evidence_ids, f"duplicate evidence id: {evidence_id}", errors)
                evidence_ids.add(evidence_id)
            require(is_nonempty_string(item.get("source")), f"{prefix}.source is required", errors)
            require(item.get("classification") in CLASSIFICATIONS, f"{prefix}.classification is invalid", errors)
            require(is_nonempty_string(item.get("claim")), f"{prefix}.claim is required", errors)

    risks = report.get("risks")
    require(isinstance(risks, list), "risks must be a list", errors)
    risk_ids: set[str] = set()
    if isinstance(risks, list):
        for index, item in enumerate(risks):
            prefix = f"risks[{index}]"
            require(isinstance(item, dict), f"{prefix} must be an object", errors)
            if not isinstance(item, dict):
                continue
            risk_id = item.get("id")
            require(is_nonempty_string(risk_id), f"{prefix}.id is required", errors)
            if is_nonempty_string(risk_id):
                require(risk_id not in risk_ids, f"duplicate risk id: {risk_id}", errors)
                risk_ids.add(risk_id)
            require(is_nonempty_string(item.get("hypothesis")), f"{prefix}.hypothesis is required", errors)
            scores = [item.get("likelihood"), item.get("impact"), item.get("detectability")]
            require(all(isinstance(score, int) and 1 <= score <= 5 for score in scores), f"{prefix} scores must be integers from 1 to 5", errors)
            if all(isinstance(score, int) and 1 <= score <= 5 for score in scores):
                expected_score = scores[0] * scores[1] * scores[2]
                require(item.get("risk_score") == expected_score, f"{prefix}.risk_score is inconsistent", errors)
                require(item.get("priority") == priority_for(expected_score), f"{prefix}.priority is inconsistent with risk_score", errors)
            require(item.get("priority") in PRIORITIES, f"{prefix}.priority is invalid", errors)
            require(item.get("confidence") in CONFIDENCE, f"{prefix}.confidence is invalid", errors)
            require(item.get("coverage") in COVERAGE, f"{prefix}.coverage is invalid", errors)
            linked_evidence = item.get("evidence_ids")
            require(is_nonempty_string_list(linked_evidence), f"{prefix}.evidence_ids must be a non-empty string list", errors)
            if isinstance(linked_evidence, list):
                for evidence_id in linked_evidence:
                    require(evidence_id in evidence_ids, f"{prefix} references unknown evidence id: {evidence_id}", errors)

    tests = report.get("tests")
    require(isinstance(tests, list), "tests must be a list", errors)
    if isinstance(tests, list):
        for index, item in enumerate(tests):
            prefix = f"tests[{index}]"
            require(isinstance(item, dict), f"{prefix} must be an object", errors)
            if not isinstance(item, dict):
                continue
            require(is_nonempty_string(item.get("id")), f"{prefix}.id is required", errors)
            require(item.get("priority") in PRIORITIES, f"{prefix}.priority is invalid", errors)
            linked_risks = item.get("risk_ids")
            require(is_nonempty_string_list(linked_risks), f"{prefix}.risk_ids must be a non-empty string list", errors)
            if isinstance(linked_risks, list):
                for risk_id in linked_risks:
                    require(risk_id in risk_ids, f"{prefix} references unknown risk id: {risk_id}", errors)
            for field in ("preconditions", "steps", "expected", "side_effects"):
                require(is_nonempty_string_list(item.get(field)), f"{prefix}.{field} must be a non-empty string list", errors)
            require(is_nonempty_string(item.get("mutation_caught")), f"{prefix}.mutation_caught is required", errors)

    require(is_string_list(report.get("open_questions")), "open_questions must be a string list", errors)
    return errors


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: validate_report.py REPORT.json", file=sys.stderr)
        return 2

    path = Path(sys.argv[1])
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"INVALID: {exc}", file=sys.stderr)
        return 1

    errors = validate(report)
    if errors:
        print("INVALID")
        for error in errors:
            print(f"- {error}")
        return 1

    print("VALID")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
