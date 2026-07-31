# Historical Evidence Search Playbook

## Build query families

Create queries from the change fingerprint rather than repeating the feature title.

### Journey queries

Combine the product journey with outcome and state:

- `<journey> timeout pending`
- `<journey> duplicate success`
- `<journey> callback after expired`
- `<journey> wrong balance notification`

### Mechanism queries

Search technical and behavioral synonyms:

| Mechanism | Related terms |
|---|---|
| Retry | replay, duplicate, repeated request, at-least-once |
| Concurrency | race, parallel, double submit, stale update |
| Callback | webhook, delayed response, out-of-order event |
| State | invalid transition, stuck, inconsistent status |
| Cache | stale, invalidation, outdated configuration |
| Money movement | double charge, missing refund, balance mismatch |
| Rollout | app version, platform, cohort, merchant, bank |

### Invariant queries

Turn business rules into failure statements:

- one order must produce at most one debit
- a resolved transaction must not return to pending
- retry must not create a second side effect
- notification status must match transaction status

Search important nouns from each invariant with violation terms such as `duplicate`, `missing`, `mismatch`, `incorrect`, and `inconsistent`.

## Source tactics

### Jira

- Search resolved production bugs and incidents first.
- Combine service, journey, error, status, and date filters.
- Inspect linked issues and comments only when needed to establish mechanism or outcome.
- Treat resolution labels as metadata, not proof of root cause.

### Confluence

- Search RCA, post-mortem, incident review, known issue, and runbook pages.
- Prefer approved or recently updated sources.
- Record conflicts between documents instead of silently choosing one.

### Test management

- Search by journey, risk, state transition, dependency, and linked defect.
- Distinguish a test case definition from evidence that it recently passed.
- Record build, environment, and execution date for test-result claims.

### Code and merge requests

- Use changed code to confirm whether the historical mechanism is touched.
- Look for guards: idempotency keys, unique constraints, locks, retries, compensations, feature flags, and monitoring.
- Do not infer runtime behavior from code alone when configuration or external dependencies control it.

## Search stopping rule

Stop searching when two consecutive query families add no new:

- failure mechanism
- affected state transition
- customer or business impact
- mitigation or regression coverage

Report the sources and time range actually searched.
