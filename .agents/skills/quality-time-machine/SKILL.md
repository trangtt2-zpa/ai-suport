---
name: quality-time-machine
description: Run evidence-backed release pre-mortems by connecting a proposed feature, Jira issue, PRD, merge request, or code change to historical bugs, production incidents, RCAs, test results, and known failure patterns. Use when a QE, QA, developer, or release owner wants to predict regression risks before release, identify similar past failures, find quality blind spots, or produce a prioritized regression plan with traceable evidence.
---

# Quality Time Machine

Turn historical failures into a pre-release risk assessment. Produce hypotheses and test recommendations; never present an inferred failure as a confirmed fact.

## Required inputs

Obtain at least one current-change source:

- Jira feature, epic, or bug link
- PRD or acceptance criteria
- Merge request, diff, or changed-file list
- A user-provided change description

Ask for missing information only when it materially changes the analysis. Otherwise continue and list the gap under **Open questions**.

## Workflow

### 1. Resolve the current change

Read the supplied sources. If a link targets Jira, Confluence, TestLink, or a code host, use the corresponding connected tool when available.

Extract a **change fingerprint**:

- actors and customer segments
- entry points and business journeys
- state transitions and invariants
- money, balance, entitlement, or identity side effects
- retries, timeouts, callbacks, concurrency, and idempotency
- dependencies, storage, events, caches, and external partners
- rollout dimensions such as app version, platform, merchant, bank, or feature flag

Do not invent unavailable Jira, PRD, MR, or test content.

### 2. Search historical evidence

Read [references/search-playbook.md](references/search-playbook.md) before searching connected systems.

Search in this order when sources are available:

1. production bugs and incidents
2. RCA and post-mortem documents
3. resolved defects and support tickets
4. regression tests and execution results
5. related merge requests and code changes

Search both literal terms and behavioral analogues. A retry change may relate to duplicate effects, delayed callbacks, stale states, race conditions, or partial failure even when the word `retry` is absent.

Stop when additional searches no longer add a distinct failure mechanism, or when the user-specified time/source budget is reached.

### 3. Qualify every item

Classify retrieved evidence:

- **Direct**: same journey and same failure mechanism.
- **Analogous**: different journey but shared mechanism, invariant, dependency, or state transition.
- **Contextual**: useful background without evidence of the predicted failure.
- **Rejected**: keyword match without a meaningful causal connection.

Exclude rejected evidence from risk scoring. Cite the source beside every source-derived claim.

### 4. Build failure hypotheses

For each candidate risk, separate:

- **Observed evidence**: what a source explicitly establishes.
- **Change connection**: why the current change touches the same mechanism.
- **Hypothesis**: what could fail in the new release.
- **Disconfirming evidence**: controls or tests that may already mitigate it.
- **Unknowns**: information required to raise confidence.

Never claim that the current release contains a bug solely because an older incident looks similar.

### 5. Score and prioritize

Read [references/risk-model.md](references/risk-model.md) and apply it consistently.

Assign:

- likelihood: 1–5
- impact: 1–5
- detectability difficulty: 1–5
- evidence confidence: low, medium, or high

Use the numeric score for prioritization, not as a probability. A high score with low evidence confidence must remain a hypothesis.

### 6. Design regression recommendations

For each P0/P1 risk, recommend a test containing:

- preconditions and test data
- action or event sequence
- observable expected behavior
- side effects to verify
- the exact failure or mutation it would catch
- linked historical evidence

Prefer a small risk-targeted pack over a large generic regression list. Put unresolved expected behavior under **Open questions** instead of inventing it.

### 7. Deliver the pre-mortem

Follow [references/report-format.md](references/report-format.md). Lead with a release verdict:

- **PASS**: no material evidence-backed risk remains unmitigated
- **REVIEW**: material unknowns or medium risks require owner review
- **FAIL**: an evidence-backed high-impact risk lacks mitigation or coverage
- **INSUFFICIENT_EVIDENCE**: source access or change context is inadequate

Save JSON only when the user asks for a machine-readable artifact. Validate it with:

```bash
python3 scripts/validate_report.py report.json
```

## Post-release learning

When asked to close the loop:

1. Compare predicted risks with actual test and production outcomes.
2. Record confirmed, disproved, and missed failure patterns.
3. Propose reusable quality rules with source links.
4. Do not write to Jira, Confluence, or test management systems without explicit user authorization.

## Guardrails

- Default to read-only access.
- Preserve source confidentiality and avoid copying secrets or personal data.
- State source coverage and inaccessible systems.
- Distinguish missing evidence from evidence of absence.
- Require human review for release decisions and external writes.
- Never fabricate citations, test results, incident history, or code behavior.
