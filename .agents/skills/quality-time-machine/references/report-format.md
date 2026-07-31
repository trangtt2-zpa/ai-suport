# Release Pre-mortem Report Format

## 1. Executive verdict

- Verdict: PASS, REVIEW, FAIL, or INSUFFICIENT_EVIDENCE
- One-sentence rationale
- Sources and time range searched
- Important source gaps

## 2. Change fingerprint

Summarize journeys, state transitions, side effects, dependencies, rollout dimensions, and changed mechanisms.

## 3. Risk heatmap

| Priority | Failure hypothesis | L | I | D | Confidence | Coverage |
|---|---|---:|---:|---:|---|---|

`Coverage` must be `covered`, `partial`, `missing`, or `unknown`.

## 4. Failure cards

For each P0/P1 risk:

- Hypothesis
- Observed historical evidence
- Connection to current change
- Existing mitigation or disconfirming evidence
- Customer/business impact
- Open questions
- Source citations

## 5. Risk-targeted regression pack

For each recommendation:

- ID and priority
- Preconditions/test data
- Steps or event sequence
- Expected observable behavior
- Side effects to verify
- Mutation/failure caught
- Evidence links

## 6. Blind spots

List inaccessible sources, missing acceptance criteria, unverified configurations, unsupported platforms, and untested rollout cohorts.

## 7. Evidence ledger

| Evidence ID | Source | Date/version | Relevance | Classification |
|---|---|---|---|---|

Classification must be `direct`, `analogous`, or `contextual`.

## Machine-readable JSON

Use this top-level shape:

```json
{
  "report_version": "1.0",
  "change": {
    "title": "Feature or release name",
    "sources": ["source URL or local path"]
  },
  "verdict": "REVIEW",
  "source_coverage": {
    "searched": ["Jira", "Confluence"],
    "gaps": ["Test execution history unavailable"]
  },
  "risks": [
    {
      "id": "R1",
      "hypothesis": "A delayed callback may overwrite a terminal state",
      "likelihood": 4,
      "impact": 4,
      "detectability": 4,
      "risk_score": 64,
      "priority": "P0",
      "confidence": "medium",
      "coverage": "missing",
      "evidence_ids": ["E1"]
    }
  ],
  "tests": [
    {
      "id": "T1",
      "risk_ids": ["R1"],
      "priority": "P0",
      "preconditions": ["Transaction is pending"],
      "steps": ["Deliver callback after client timeout"],
      "expected": ["Terminal state is preserved exactly once"],
      "side_effects": ["One balance mutation"],
      "mutation_caught": "Late callback creates a duplicate side effect"
    }
  ],
  "evidence": [
    {
      "id": "E1",
      "source": "https://source.example/issue",
      "classification": "analogous",
      "claim": "A prior delayed callback produced a duplicate update"
    }
  ],
  "open_questions": []
}
```
