# Release Pre-mortem Risk Model

## Dimensions

### Likelihood

| Score | Evidence |
|---:|---|
| 1 | No relevant historical analogue; mechanism appears isolated |
| 2 | Weak analogue or strong preventive controls |
| 3 | Credible analogue and the change touches a related mechanism |
| 4 | Repeated historical pattern or incomplete mitigation |
| 5 | Same mechanism has repeatedly failed and is directly changed |

### Impact

| Score | Potential outcome |
|---:|---|
| 1 | Cosmetic or negligible operational effect |
| 2 | Limited user inconvenience with easy recovery |
| 3 | Material journey failure or operational intervention |
| 4 | Broad customer impact, money inconsistency, or SLA breach |
| 5 | Severe financial, regulatory, security, or irreversible impact |

### Detectability difficulty

Higher means harder to detect before customer impact.

| Score | Detection |
|---:|---|
| 1 | Deterministic unit or contract test |
| 2 | Existing automated integration test or strong alert |
| 3 | Requires targeted scenario or cross-system verification |
| 4 | Intermittent, cohort-specific, or delayed side effect |
| 5 | Silent corruption or weak observability |

## Priority

Calculate `risk_score = likelihood × impact × detectability_difficulty`.

| Score | Priority |
|---:|---|
| 60–125 | P0 |
| 30–59 | P1 |
| 12–29 | P2 |
| 1–11 | P3 |

Apply judgment when evidence confidence is low. Never represent this score as a statistical probability.

## Evidence confidence

- **High**: direct evidence plus a verified connection to the current change.
- **Medium**: analogous evidence with a credible shared mechanism.
- **Low**: incomplete sources, weak similarity, or an unverified change connection.

## Release verdict

- **FAIL**: at least one unmitigated P0 with medium/high confidence.
- **REVIEW**: P1 risk, low-confidence P0, or material open questions.
- **PASS**: material risks have verified controls or coverage.
- **INSUFFICIENT_EVIDENCE**: a responsible assessment cannot be made.
