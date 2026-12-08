# ADR 0023 — Clinical review and case reports

Requester-approved DEV prototype. Functional ratification by the PV team is pending.

## Decisions

- Opening a draft is read-only. The first explicit save moves an eligible case to
  `in_progress`. Partial updates use a monotonic revision and a replay key. Confirm
  can save final edits and approve in the same transaction. Approval and rejection
  are terminal. Both require a trimmed justification of at most 2,000 characters.
- The 16 T16 fields remain provisional. Capture their available definitions in the
  revision. Explicit correction states preserve the AI value and passage while
  distinguishing inheritance, replacement, removal, unknown and not applicable.
  Store citation edits on the sheet. Keep acquisition identity and day zero intact.
  Operator references may select the source blocks exposed on that draft.
- T23 remains authoritative for operational impediments. Save, approve and reject
  recheck it under the case lock. Rejection of an otherwise eligible retained case
  preserves all T23 decisions and excluded records. Residual obligations can resolve
  technically. Exclude both terminal exclusion states from operational projections.
- Alternative A applies only in the synthetic DEV environment and is disabled by default.
  The backend requires attestation and returns a coverage disclosure bound by an HMAC
  to the case, proposed command and observed coverage. The UI asks for explicit
  acknowledgement before resubmitting. A changed proposal or coverage requires another
  disclosure. A trained or calibrated comparison is a separate PV decision.
- Save relevant edits and reset affected PostgreSQL jobs in one transaction. Rebuild the
  vector when the canonical document or preprocessing changes. For structured or
  provenance changes, keep the compatible vector and rotate the comparison input
  revision and lease. Historical evidence and decisions remain available. No result
  may be inferred from the absence of a new positive. The late Qdrant write limitation
  and targeted indexing recovery in ADR 0021 still apply.
- Approval freezes the sheet revision, records decision facts, and inserts the report
  work in the same commit. Render the `prototype-v1` Word document asynchronously from
  that revision. Include revised citation and source locations. The document omits full
  motivation text and source excerpts. A published binary is associated with its
  digest, size, template identity and attempt-specific key. Storage and PostgreSQL have
  separate commit boundaries. A retry or replacement never modifies the approval.
- Download checks case and report ownership and verifies the file before committing
  `case.report_downloaded`. The event attests to an authorized request with a verified
  file. The cookie session attests to the demo role. The HTTP response uses a controlled
  attachment filename and private, no-store caching.
- New graph invocations carry flow version 2. Existing checkpoints without that marker
  keep the T23 continuation. A clinical pause uses a fixed case cohort and separate
  obligation kind in the existing durable pause mechanism. Approved, rejected and
  duplicate-excluded cases satisfy their clinical obligations. A Word failure does
  not prevent resume. Checkpoint ownership, retries and the single-worker topology
  remain as in ADR 0022.
- Count approvals by decision timestamp, from Monday 00:00 UTC up to the next Monday.
  Lists use the original article identity for grouping and provide per-case report access.
  The event search and its status counts use the same per-case title and DOI projections.
  Article and journal views and their counts search the acquisition metadata.

## Alternatives and future changes

Coverage sufficiency would require a current population and policy contract.
An authorized waiver would additionally require individual identity, permissions and
an auditable exception. Reevaluation outcomes for previously known pairs remain a
separate decision. A synchronous report would extend the request and still require
filesystem reconciliation. Keeping reporting asynchronous isolates that recovery from
clinical decisions and graph execution.

Schema labels, ordering, existing value types and simple validation can evolve through
versioned definitions. The decision policy, transition guards, chronology and renderer
are localized code changes. Repeated clinical groups, follow-up, decision corrections
and individual operator identity require their own contracts and possible migrations.

| Future decision | Implementation boundary |
|---|---|
| Require more coverage, allow a waiver, or alter T23 responsibility | The approval coverage policy, its persisted facts and the shared eligibility predicates. A waiver needs identity and permission design. |
| Permit save while blocked, require an earlier draft, disallow rejection of a retained case | Local command guards with corresponding API and UI tests. |
| Change fields, clinical validation, seriousness and priorities | Versioned field and priority definitions for supported types. New typed or cross-field rules need code, and repeating groups or case identity changes need a new representation. |
| Change day zero or add validated MedDRA | Decisions on provenance, authority and historic values, then a targeted schema or service change. |
| Change Word format or retention | Release a new template and retain its renderer and the original published binary. Changes to storage guarantees or erasure policy require a separate design. |
| Change excluded visibility, dashboard calendar or autosave | Shared query projection, calendar boundary calculation or frontend editor and concurrency contract. |
| Reopen or correct a decision, or change graph admission | Add a versioned decision or workflow model with explicit roles, stable history and checkpoint-compatible rollout. |

## Operations and boundaries

Migration 0015 is additive and refuses downgrade when T24 history would be lost.
An older application cannot interpret explicit removals. Keep all bridge settings in
the synthetic environment. Validate permissions, retention, privacy, source access,
Azure and calibration separately before using real data. The Figma exports guide the
form. The prototype uses explicit save, role attribution and async report availability.

The report replacement command is `python -m app.requeue_case_report <report_id>`.
It schedules a new artifact version after an exhausted generation or damaged file.
Retain the original bytes and renderer release. A stale report attempt can leave an
unreferenced file on the storage volume. The supported response is targeted inspection
against the report row and active lease before removing the orphan.

T25 may read stable case and report events. The concurrent T23 omission of
`case.duplicate_review_cleared` remains open. T26 can use case, article, run, revision,
decision, report and download references, with a separate historical access policy.

The approval disclosure keeps the current catalog version and the version
recorded by T22 as separate facts. A completed comparison using an earlier
catalog is disclosed as obsolete. A missing historical catalog is disclosed
as unknown. Persisted coverage input and comparison policy hashes remain
distinguishable from current inputs and policies. These facts are bound by
the disclosure HMAC and stored with new approvals. The synthetic eligibility
rule and existing decisions are preserved.

Word audit records use `case.report_attempt_failed` for a failed attempt
with another retry scheduled, `case.report_failed` for terminal failure,
`case.report_generated` for published artifacts, and `case.report_requeued`
for explicit replacement. State and audit commit together. Historical
events remain append-only. A historical `case.report_failed` with
`new_value.state = "pending"` represents a retryable attempt. T25 and T26
should use the recorded state when interpreting these older events.

## Verification

The critical review found that an eligible historical reference could have a pending
pair without that fact appearing in the approval disclosure. The disclosure now
includes counts of incident pending case and article pairs and a fingerprint of
their evidence. The product catalog version is also bound to the disclosure.
This keeps the T23 responsibility rule intact. The residual risk of approving an
eligible case with a pending pair still requires PV ratification.

The coverage HMAC uses a versioned, approval-specific key derived from the session
secret. A secret rotation invalidates outstanding disclosures. The token carries
no payload and has no independent time expiry. Its scope is the authenticated
role, case, exact command, sheet and observed coverage; any bound change requires
a new acknowledgement. This records a declaration by the authenticated role.

The fixed DOCX MIME is served by the download endpoint. A database column would
duplicate a constant in the current single-format model. Adding another format
would require an artifact format and media type contract. A download opens a
nonblocking file descriptor where supported, rejects nonregular files, verifies
the buffered bytes, and serves those same bytes after the audit commits.
Legacy text can contain characters that PostgreSQL stores but XML cannot encode.
The worker replaces those characters only in the Word presentation, preserving
the exact approved revision. The regression test opens the recovered DOCX and
checks the displayed replacement.

For orphan inspection, stop report workers and take a backup. Compare the exact
basenames under `reports/` with `case_reports.storage_key` and the report ID and
lease pairs in `case_reports`. Preserve all referenced files and all attempts
with a current lease. Inspect any remaining attempt-specific files individually
before deleting them. This procedure does not modify report rows or clinical
decisions.

The local suite passed 461 backend tests and 53 frontend tests, with no failures
or skips. Backend integration used isolated PostgreSQL 17 and Qdrant 1.20.3,
simulated LLM responses and FakeEmbeddings. Edge used two independent sessions
against the real API, an isolated Redis and a real Celery worker at concurrency 1.
It covered a stale save with preserved local edits, approval and coverage
acknowledgement, Word generation and download, and rejection. The download event
was verified in PostgreSQL. A checkpoint generated with the graph source at the
PR #24 merge resumed through the legacy continuation with the T24 graph.

The remaining verification includes the complete report and clinical resume
crash matrix, the combination of each clinical writer with each late evidence
writer, and final keyboard and narrow-viewport checks. The Figma live design,
real operational processes and macOS/arm64 were outside this verification.

The critical review ran a full backend pass of 476 tests and a frontend pass of
53 tests, with no failures or skips. Eight backend cases observed a PostgreSQL
lock wait for competing save, approval and rejection commands. Targeted
verification after the full pass covered the clinical checkpoint before the
interrupt and after resume consumption, and the final Word fix and recovery.
The Word fault test interrupts after filesystem publication and before database
finalization. A later attempt publishes a separate artifact.

The resumed verification added observed T22 and T23 lock-wait races, a failed
download audit commit, Linux FIFO rejection, and operational report and clinical
resume recovery after service interruptions. The final backend pass reported
494 passed and one POSIX-only skip. The FIFO passed under Linux. Frontend lint,
typecheck, build and 53 tests passed. Edge verified native dialog focus and
Escape at 420 px, including a held rejection request. See
`docs/T24_VERIFICATION.md` for the evidence and remaining pre-PR checks.

The Block 1 follow-up reproduced a peer leaving the eligible population after
T22 scoring. Finalization now records partial coverage and clears its cursor
when the peer is absent from the current eligible population. The positive
evidence still describes the historical scoring snapshot. No clinical status
or earlier decision is changed by comparison finalization.

Block 2 reproduced a missing failure audit when the final generation lease
expired. Exhaustion now records `case.report_failed` in the same transaction
as the terminal state. The focused verification killed worker processes at
five boundaries and rejected final publication with a deferred PostgreSQL
constraint. It also checked both orders of superseded finalization and
concurrent recovery through the real CLI. See `docs/T24_VERIFICATION.md`.

Block 3 verifies recovery against durable PostgreSQL checkpoints. A lost
checkpointer session is detected using the registered PID and backend start
time. A newer registration takes precedence over an earlier orphan scan.
This coordinates checkpoint ownership and cannot fence application writes
on other connections or external calls already in flight.

At the duplicate-to-clinical boundary, a persisted duplicate resume marker
can leave clinical preparation pending. Continue through the normal lease
check before invoking that node. A superseded claimant can neither create
the clinical cohort at this boundary nor issue a second resume command.
The recovery CLI and poller preserve the existing generation and consult
the latest checkpoint. A consumed clinical generation is finalized from
its marker. The Word queue remains independent of clinical obligations.

The final integrated run passed 570 Windows backend tests and 54 frontend
tests. The two Windows skips covered POSIX FIFO/symlink handling and an
unprivileged directory write denial. Both passed in a separate Linux run
on the final code. A real Alembic upgrade from 0014 preserved legacy fields,
AI provenance and a confirmed T23 decision. A downgrade with a T24
correction was refused.

The integrated Edge smoke used two synthetic cases on one real PostgreSQL
checkpoint. FastAPI committed the clinical and citation edits and approval.
One Celery worker generated the audited downloadable Word report. The
second case's rejection updated lists and Dashboard, and the same worker
reconciled the persisted clinical checkpoint. The results are recorded in
`docs/T24_VERIFICATION.md`.
