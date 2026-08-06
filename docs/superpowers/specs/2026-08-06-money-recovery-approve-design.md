# Auto-approve Money Recovery request to completion

## Problem

`browser_recovery.py` (TC-01 "Thu hồi tiền", `apps/ce_workflow_agent`) currently only
automates the **create** step of a recall request. The multi-level approval chain
(`INIT → WAITING_FOR_HEAD_CS_APPROVE → WAITING_FOR_HEAD_DEP_APPROVE →
WAITING_FOR_HEAD_OP_APPROVE → WAITING_FOR_CHIEF_ACCOUNTANT_APPROVE →
WAITING_FOR_CEO_APPROVE → REGAIN_SUCCESSFUL/CLOSED`, per
`docs/features/money_recovery.md`) has to be clicked through by hand in the test
account's own web session — the regression test case never reaches an actual
"thu hồi tiền thành công" (money recovered) end state.

Confirmed during brainstorming: the QC test account (`trangtt2@vng.com.vn`, the
SSO identity `browser_recovery.py` already logs in as) holds **every** approval
role in the QC environment — one automated session can click through all 5
levels itself, no second test account needed.

## Scope

Extend `browser_recovery.py` and the money-recovery regression case UI so the
operator can drive the full create → approve-to-completion flow, matching the
existing Out-App Ticket (①②③ + "Run all") button pattern rather than the
current single-button pattern used by the other 4 CS Tool modules.

### New button layout for TC-01 (money-recovery), replacing today's single "▶ Run"

- **"▶ Run tất cả"** — runs ① then ② in sequence automatically.
- **"① Tạo yêu cầu"** — existing `create_request()`, unchanged behavior, now also
  captures the created request's real identifier from the create API response
  (exact response field name not yet confirmed against the real API — resolved
  during the live-verification pass, see Verification below).
- **"② Duyệt đến khi thành công"** — new `approve_until_success(request_id)`,
  takes the identifier captured by ①, loops the approval action until the
  ticket reaches `REGAIN_SUCCESSFUL`/`CLOSED`.

### `approve_until_success(request_id)` flow (per loop iteration)

1. Navigate to "Danh sách cần phê duyệt".
2. Filter by Mô tả chi tiết (the fixed test description) — **do not** rely on
   description text alone to pick the right row: match the row to `request_id`
   captured from ①'s real create response, so a leftover ticket from a prior
   test run with the same description is never mistaken for the current one.
3. Open that ticket's **detail page** (a click into the row — not an inline
   in-list action; this is where the actual "Chấp nhận" action lives, matching
   how Out-App Ticket's step ③ opens a detail page rather than acting inline
   in its list).
4. On the detail page: read back the current status/step to confirm this is
   still the right ticket at an actionable step, then click "Chấp nhận".
5. Handle the conditional "xác nhận" (confirm) dialog if it appears — this
   shows up specifically on the "thu hồi thiếu tiền" branch (actual
   recoverable amount < requested amount) per `money_recovery.md` section C.
6. Verify the approval actually went through via the real response (not by
   re-reading the page optimistically), then re-check status.
7. Stop when status is `REGAIN_SUCCESSFUL` or `CLOSED`. Otherwise repeat from
   step 1 (the ticket is now at the next approval level).
8. Cap at `MAX_APPROVE_STEPS = 6` iterations (same runaway-loop-guard value
   used as `MAX_DOCUMENT_STAGES` for Out-App Ticket) — raise
   `BrowserRecoveryError` with a debug screenshot+HTML dump (same pattern as
   the rest of `browser_recovery.py`) if the cap is hit without reaching a
   terminal status.

### Route + template wiring

- New route: `POST /features/money-recovery/regression/{tc_id}/approve` in
  `app.py`, calling `brsvc.approve_until_success(request_id)`, mapping
  `BrowserRecoveryError` to HTTP 400 (same pattern as the existing `/run`
  route for this feature).
- `feature_detail.html`: money-recovery's `REGRESSION_CASES` entry moves off
  the generic `"automated": "single"` branch onto its own money-recovery-
  specific 3-button block (mirroring the existing outapp-ticket-specific
  block, not the generic `runSingleAutomatedCase()` path used by the other 3
  "single" modules). New JS functions (`recoveryRunAll`, `recoveryCreateRequest`,
  `recoveryApprove`) hold the captured `request_id` client-side between ① and
  ②, the same way outapp-ticket's JS holds `ticket_id` between its steps.

## Bugfix folded into this work: "Bộ phận tạo yêu cầu" field

Root-caused during this same session: `create_request()` treats
`createdByDepartment` as a text input (`.fill(department)`), but the field is
actually an antd Select dropdown — `.fill()` has no real effect on it, so the
department silently never gets set. Already fixed in
`browser_recovery.py`: added `_select_by_text(page, field_id, text)`
(sibling to the existing `_select_by_index()`, matches an option by visible
text instead of position since the department's option order/index hasn't
been verified live), and `create_request()` now calls it for
`createdByDepartment`. Docstring corrected to record this as a live-verified
correction, matching the codebase's existing convention of documenting
DOM-reality-vs-original-assumption mismatches.

## Verification (unavoidable — no browser tool available to the assistant)

This assistant has no live browser/computer-use access to CS Tool, so — same
as every other module in this file/repo (all carry "Verify qua browser
automation thật (ngày)..." notes) — the following are best-guess-from-docs
and MUST be confirmed against a real run before considered done:

- The exact response field name holding the created request's identifier
  (candidates: `id`, `requestId` — confirm from the real
  `POST .../requests:create` response body).
- Whether "Danh sách cần phê duyệt" exposes that identifier as a visible
  column/attribute to filter/match on, or whether row-matching needs a
  different real strategy.
- The exact detail-page selector for the "Chấp nhận" button, and the labeled
  fields worth reading back before approving (mirroring `_read_labeled_value()`
  used by Out-App Ticket's step ③).
- The exact selector/copy for the "xác nhận" confirm dialog on the
  short-recovery branch, and whether it's reliably reproducible in the QC
  test environment (may require a specific test amount/account balance
  combination to trigger).

Expected workflow: implement against the documented flow and existing
patterns, then the operator runs it once in the visible Chromium window and
reports back what actually happened (or the debug screenshot/HTML dump on
failure); the assistant adjusts selectors from that real evidence. This
mirrors how every other browser automation module in this repo was actually
built — it is not a one-shot task.

## Out of scope

- No second test account / role for approval — confirmed one account holds
  every level in QC.
- No change to the other 4 CS Tool modules' single-button pattern — this is
  money-recovery-specific, following the precedent already set by
  Out-App Ticket being its own special multi-button case.
