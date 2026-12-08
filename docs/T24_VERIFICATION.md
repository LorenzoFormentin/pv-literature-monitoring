# T24 verification register

Baseline is the local diff on `feat/T24-clinical-review` against `526276bb`.
Previous evidence comes from ADR 0023, the implementation and critical-review
reports, and the associated PostgreSQL, Word, graph and frontend tests.

| Block | Existing evidence | Remaining scenario and method | Expected result |
|---|---|---|---|
| 1 | Eight observed clinical writer lock waits, sequential late-pair API tests | Real locks in both orders for Save/Approve/Reject versus T22 publication and T23 decisions | First committer controls eligibility; committed decisions and drafts survive later publication |
| 1 | Real Qdrant worker integration and input revision checks | Interrupt index/comparison around clinical edits; exercise origin and peer changes, leases, cursors, repeated saves and targeted repair | Stale workers cannot certify the revised input; historical evidence survives |
| 1/3 | Two-case clinical cohort test | Independent transactions for terminal decisions and obligation polling | Exactly one eligible resume for the unchanged cohort |
| 2 | DOCX opened, download hash/audit and publication-before-commit fault tested | Claim/render/commit interruption, expired lease, competing attempt, storage errors, exhausted retry, versioned repair, audit failure and service restart | Only the verified current artifact is offered; decision remains immutable |
| 2 | Nonblocking open and path validation reviewed | Linux FIFO, regular-file, symlink and traversal tests; exercise inspection of referenced, leased, expired and unreferenced files | Unsafe input is rejected promptly; inspection never deletes a file |
| 3 | Real PostgreSQL checkpointer with pre-interrupt and consumed-resume faults | Disconnect session, exhaust claim, interrupt invoke, commit without Redis, restart services, reconcile failed/incompatible checkpoints and T23 exclusion | Coherent recovery without a duplicate resume or altered cutoff |
| 3 | Real T23 duplicate checkpoint resumed using T24 | Generate additional T23 checkpoints at preparation, consumed, failed and complete boundaries | Legacy execution finishes along its original path |
| 4 | Legacy correction, gate, token, rollback and Edge evidence from prior rounds | Expand schema/source/citation/replay and rollback cases. Rerun Edge with two roles, stale/late actions, failed/pending reports, navigation, network, keyboard and narrow viewport | No lost edits, invalid sources or write bypass; reports reflect real availability |
| 5 | Final integrated run below | Complete backend and frontend suites, migration/ORM/OpenAPI, Compose and Edge smoke | 570 backend passes, 2 Windows POSIX skips covered separately on Linux, and 54 frontend passes |

No functional policy changes are in scope. Each result below distinguishes
real concurrent sessions, fault injection, real process interruption, and code review.

## Evidence recovered after the interruption

- Block 1 passed six additional PostgreSQL lock-wait cases at the T22 publication
  boundary. Save, approve and reject each ran in both orders against the real
  evidence persistence function. This does not cover the remote scoring phase,
  T23 confirmation races, or the remaining job and pause concurrency matrix.
- Block 2 passed five Linux filesystem checks, including a FIFO tested in a
  subprocess with a timeout. The orphan exercise classified referenced, active,
  expired and unreferenced examples without deleting files. A damaged synthetic
  DOCX was requeued as artifact version 2. A restarted real Celery worker
  generated the replacement after PostgreSQL and Redis restarted, preserving
  the approval and confirmed Word content.
- Block 3 was interrupted before creating the clinical checkpoint for the Redis
  outage exercise. Automatic approval review could not complete because of a
  usage limit. The command did not run.
- Block 4 passed a new Edge exercise with both demo roles in independent
  sessions, real API writes, stale version with edits preserved, renewed
  disclosure after a patch change, approval, real Celery DOCX download and
  superadmin rejection. PostgreSQL contained the download audit event. The
  remaining browser interaction matrix is open.
- Block 5 passed 488 backend tests with one Windows-only skip for the POSIX
  FIFO test, which passed separately in Linux. Frontend lint, typecheck,
  build and 53 Vitest tests passed.

## Resumed work

- The original branch and HEAD were intact, with no Git index lock or API/Edge
  verification listener. The three isolated Docker services, their network
  and volumes had survived the interruption.
- Block 3 outage exercise passed after a fresh authorized attempt. A real
  clinical checkpoint was created in PostgreSQL. With the isolated Redis
  container stopped and its port unreachable, a clinical rejection and
  runnable resume were committed. After Redis restarted, a new real Celery
  worker at concurrency 1 resumed and finalized the clinical checkpoint.
- Block 1 added six T23 confirmation races against save, approve and reject.
  Independent sessions verified a real PostgreSQL wait with `pg_blocking_pids`
  in both orders. The fixture establishes historical responsibility through
  separate creation runs. Tests verify that the exclusion or the terminal
  clinical decision is respected after the competing transaction.
- Block 2 added an authenticated HTTP check with an injected failure at the
  download audit commit. The API returns a server error without attachment
  headers or bytes, and the audit savepoint rolls back.
- Block 4 fixed native Escape handling while a reject request is pending.
  Previously the browser could close the dialog before the busy guard in
  the close callback ran, hiding both the form and subsequent feedback.
  Edge passed at 420 px with a focused native dialog. Escape closed the idle
  dialog and left the busy dialog open while the harness held the request.
  Releasing the real request completed rejection. Initial harness attempts
  failed before the wait for the reopened dialog and held request were made
  deterministic. The final implementation uses native close control and a
  cancel-event guard.
- Block 5 ran the updated backend suite from empty PostgreSQL and reported
  494 passed and one POSIX-only skip on Windows. The separate Linux run
  passed all five file tests. After the modal fix, frontend lint, typecheck,
  build and 53 Vitest tests passed.

## Open before PR

- Block 1 is covered by the focused follow-up below.
- Block 2 is covered by the focused follow-up below.
- Block 3 results and any outstanding verification are listed in the focused
  follow-up below.
- Block 4 results are listed in the focused follow-up below. Figma live and
  PV ratification remain open.
- Block 5 is technically complete. Publication awaits the requester's review.

## Block 1 focused follow-up

The previously verified T22-publication and T23-confirmation races were carried
forward. The follow-up exercises actual T20/T22 workers and the clinical draft
service in independent committing PostgreSQL sessions. It uses deterministic
thread barriers around the real Qdrant worker calls and FakeEmbeddings.

| Scenario | Method and assertion |
|---|---|
| T20 during embedding, before Qdrant publication and after publication before SQL finalization | `test_t24_edit_supersedes_running_t20` makes two relevant saves while the old worker is paused. The old lease cannot complete the job. A single subsequent claim publishes the latest summary and preprocessing and binds the comparison to its new vector revision. |
| T22 origin and peer edits at the end of scoring | `test_t24_edit_during_t22_comparison` covers structured edits, provenance-only changes and vector changes on each endpoint. The edited job loses its old lease, coverage and cursor. Structured changes preserve the vector. A superseded origin cannot finalize. A superseded peer yields historical evidence with partial coverage. A subsequent comparison, including the reverse direction, processes the new revision. |
| T22 finalizer wins the peer lock | `test_t24_matched_peer_waits_for_t22_finalization` observes the PostgreSQL waiter while the real finalizer holds the peer lock. The completed publication blocks the subsequent draft command. The opposite commit order is covered by the peer edit during scoring. |
| Peer removed from the eligible population during finalization | `test_t24_t22_peer_rejected_after_scoring_is_obsolete` reproduced a false `completed` outcome, a medium-severity defect in the synthetic prototype. The finalizer now treats a missing peer as obsolete as well as a changed input revision. The old positive evidence is preserved, coverage is partial, and the rejection remains terminal. |
| Atomic draft and job rollback | `test_t24_draft_rollback_restores_index_and_comparison` injects an audit failure after scheduling. The SQL rollback preserves the old vector profile and comparison revision and leaves no new sheet or status change. |
| Late Qdrant write after clinical save and new publication | `test_t24_late_qdrant_write_requires_targeted_repair` releases the old real upsert only after the new indexing job commits. PostgreSQL keeps the new revision, comparison detects the Qdrant mismatch, and targeted reindexing lets the reverse comparison proceed. The original approval, adjudication and evidence are retained. External Qdrant writes remain unfenced. |
| Concurrent terminal decisions during an obligation poll | `test_t24_terminal_decisions_during_clinical_poll` observes approval, rejection and T23 exclusion waiting on the same real PostgreSQL pause lock. The first poll sees the old cohort state. All decisions then commit, all obligations resolve and a single durable resume lease is claimable. This checks the queue boundary, with checkpoint crashes reserved for Block 3. |

Coverage describes the compared snapshot. The finalizer checks for changes it
can observe before committing. A later change may supersede that snapshot.
Neither SQL leases nor this comparison guarantee fencing of an HTTP write
already accepted by Qdrant.

The focused file passed 56 tests with zero failures and zero skips on
isolated PostgreSQL 17 and Qdrant 1.20.3. Ruff, Ruff format check, and
`git diff --check` passed. The integrated suite and other verification
blocks are outside this follow-up.

## Block 2 focused follow-up

The earlier integrity, download audit, FIFO, unsafe path, orphan inspection,
damaged file and service restart results remain applicable. The follow-up
uses synthetic approvals and per-test databases on isolated PostgreSQL 17.

| Scenario | Method and result |
|---|---|
| Termination after claim, before renderer, during rendering, during temporary write and after publication | `test_report_process_killed_at_worker_boundary` starts the actual Celery task entry point in a child process. Hooks signal after the claim transaction closes, on template validation, after the first Word heading, after the first ZIP entry is flushed, or after the real filesystem rename. The parent kills the parked process. Only the write and publication cases leave an attempt file. No report is downloadable until a new lease renders and finalizes a separate artifact. |
| PostgreSQL rejects commit after physical publication | `test_report_commit_rejected_by_deferred_postgres_trigger` installs a deferred constraint trigger in the test database. Commit fails with SQLSTATE 23514 after the available state and generated audit were flushed. Both roll back. The orphan has the previous lease basename and the new attempt publishes to another path. |
| Concurrent claims and expired overlapping leases | `test_concurrent_report_claim_skips_locked_row` holds the claim row before commit and verifies the other session skips it. `test_reclaimed_report_fences_obsolete_attempt` pauses real publication with two independent sessions and expires the old lease. Both finalization orders preserve the replacement metadata and event. Attempt files are separate. |
| Retry budget and storage | `test_storage_failure_is_bounded_and_report_is_recoverable` uses an actual unavailable path, injected write and rename permission errors, and a real POSIX denial in a separate run as an unprivileged user. It checks all three attempts, the one-minute retry delay, lease release, safe diagnostics, terminal status, audit, and recovery after the cause is removed. Test time advances by adjusting only the synthetic schedule. |
| Exhausted lease without terminal audit | `test_expired_last_claim_records_terminal_failure` reproduced a missing failure audit on the last expired generating lease. The transition now records `case.report_failed` in the same PostgreSQL transaction as the terminal state. Subsequent polls do not repeat it. |
| Recovery command and artifact history | `test_requeue_cli_serializes_recovery_and_preserves_history` runs the CLI as separate processes. It checks malformed ID, missing report, live lease, intact file, concurrent retry and repeated retry. The contenders both wait on PostgreSQL before one succeeds. Missing and corrupt source files are separately tested. The replacement links to the same decision and template. The renderer uses the original revision despite a changed current article title. |
| Real Redis and Celery | `test_real_celery_publishes_queued_report` uses an isolated Redis queue and a real worker at concurrency 1. The overlapping attempts above are fault tests, not a supported worker topology. |
| Legacy text | `test_report_recovers_after_publication_before_finalization` opens the DOCX and checks both XML character replacement and preservation of valid Unicode. The database retains the original article and the exact approved snapshot. |

PostgreSQL and filesystem publication retain separate commit boundaries.
Interrupted attempts can leave identifiable files. Only artifacts referenced
by an available report and verified by size and SHA-256 are downloadable.

The focused Windows Word and PostgreSQL run passed 19 tests with one
POSIX-only skip and no failures. The unprivileged Linux permissions test
passed separately. The final Unicode and snapshot assertions passed in a
targeted rerun. Ruff, Ruff format check, and `git diff --check` passed.

## Block 3 focused follow-up

- Completed five real worker terminations in `test_real_process_killed_after_clinical_resume_claim`: after claim, after checkpoint read, before Command, inside the clinical review node before its output was persisted, and after the synchronous checkpoint write before application finalization. Recovery preserved the generation, cohort and cutoff. When the marker was persisted, the final checkpoint ID remained unchanged.
- Completed both real PostgreSQL session loss cases in `test_real_checkpoint_disconnect_recovers_current_orphan`. The test verifies PID, backend_start and database ownership before terminating the registered test session. A second connection is refused while the owner is live. A stale orphan observation cannot replace a newer registration. Recovery continues from the persisted clinical preparation node and registers the expected obligation and interrupt.
- The exhaustion scenario initially hit an unintended duplicate pause because synthetic articles shared a title. The fixture now assigns the focal article a unique title. The targeted rerun passed the retry, late decision and CLI scenario.
- A confirmed medium-severity defect allowed a superseded duplicate lease to run clinical preparation after the duplicate resume marker already existed. `test_obsolete_duplicate_lease_cannot_start_clinical_continuation` reproduced the changed checkpoint with the old lease. The continuation now passes through the normal lease-aware checkpoint action. This check covers a claimant that has already been superseded at reconciliation. It cannot fence other connections or external work already in progress.

| Scenario | Method and result |
|---|---|
| Retry, backoff and terminal failure | `test_exhausted_clinical_pause_accepts_decisions_and_recovers_via_cli` repeats a fault after the cohort commit, checks the 30-second backoff and four attempts, and waits for one terminal audit. `test_expired_clinical_final_claim_fails_once` abandons each actual claim and advances only its synthetic schedule. Old tokens cannot update or defer the pause. The last expired claim produces one failure event and no more automatic retries. |
| Interrupt registration and consumed resume | `test_clinical_checkpoint_recovers_after_application_update_failure` injects one fault after PostgreSQL stores the interrupt and before its identifiers reach the pause row. A separate case fails finalization after the persisted marker until the budget is exhausted. CLI recovery uses that marker and leaves the checkpoint ID unchanged. |
| Late decisions and operational recovery | The real CLI refuses nonexistent, leased, completed, already queued, busy and incompatible work. Concurrent calls can queue a single recovery. The exhausted clinical pause accepts approval, rejection and T23 exclusion while failed. The requeue audit and new budget belong to the same generation. The original cutoff and the three resolved obligations remain. `test_cli_refuses_incompatible_clinical_checkpoint` checks that the original LangGraph checkpoint stays intact and records no requeue. |
| Actual T23 checkpoints | `test_t23_checkpoint_matrix` reads `graph.py` and `duplicate_pause.py` from Git object `526276bb5849885e243827881dc7e60731bb0fae` and compiles the original topology against the real saver in an isolated upgraded database. It covers committed preparation, consumed resume, exhausted final claim, mismatched application metadata, orphan and closed thread. Faults and synthetic timing affect the application tables or node callbacks. No checkpoint library rows are edited. The closed and recovered orphan paths keep the T23 topology and allow authenticated draft review for the legacy case. |
| Duplicate and clinical sequencing | `test_duplicate_then_clinical_keeps_cohort_at_cutoff` checks distinct interrupts and markers, an already terminal case, a late candidate that blocks a decision, and a case added after the cutoff. The later case stays outside the existing cohort. `test_no_clinical_pause_without_open_cases` covers an empty case list and an already terminal only case. |
| Word independence | `test_clinical_resume_does_not_wait_for_word` checks pending, generating, failed, exhausted and requeued reports. The approval is real, the first four report states are set up in the synthetic database, and the replacement uses the actual report requeue service. The clinical resume completes without an available file and preserves the approval. |
| Search run closure and subsequent searches | `test_new_searches_leave_clinical_threads_to_resume_worker` runs the real search handlers with a synthetic scraper and model. Subsequent runs succeed with the original thread waiting, failed, due for resume, and closed. Only the resume worker advances the old checkpoint. |
| Redis and Celery | `test_real_celery_consumes_clinical_resume` publishes the actual `duplicates.resume` task through an isolated Redis queue and waits for the real solo Celery worker. The earlier Redis outage and restart evidence remains applicable. |

The focused graph, recovery and duplicate-review regression run passed 122
tests with no failures or skips after the lease correction, with real Redis
and Celery enabled. A follow-up run passed all six T23 cases after extending
the closed and orphan checks to authenticated HTTP draft reads and edits.
The additional clinical incompatible-checkpoint CLI case also passed in a
separate run. These figures are separate from the earlier integrated suite.
Ruff, Ruff format check and `git diff --check` passed.

The `lm-t24-b3` containers, network and three volumes were removed and
the Docker label queries returned no resources. The verification processes
exited and no Git lock files were found. The earlier unexecuted command
remains recorded under interruption evidence. The focused run used ordinary
Compose lifecycle commands scoped to the synthetic project.

The time-based tests use database clock checks and advance only synthetic
availability timestamps to avoid waiting through the production intervals.
The T23 matrix runs the actual source for the graph and pause module against
the upgraded schema and installed checkpointer dependency. The tests do not
replay a deployment of the whole historical stack. Run progression uses
inline search handlers and a synthetic scraper and model, with the broker
and real solo Celery worker verified separately for resume delivery.
Checkpoint ownership is not distributed exactly-once execution. The
separate PostgreSQL and filesystem boundaries and the manual process for
reviewing Word attempt files remain as documented in Block 2.

## Block 4 focused follow-up

- Blocks 1–3 are accepted. The initial focused PostgreSQL run passed 98 cases across clinical value and coverage tests, lists, Dashboard and PostgreSQL API contracts. No full Block 5 run was started.
- The new clinical contract tests use migrated PostgreSQL to compare the five correction states in SQL, detail and snapshots, preserve historical definitions and AI provenance, reject a reference from another article, and inject failures at Word template resolution, approval audit and obligation scheduling. They also exercise stale versions, replay role and gate checks and synthetic HMAC secret rotation.
- Confirmed medium-severity list defect. Searching an edited title or DOI yielded the correct event row but the status tabs showed zero. Event counts now use the same search projections as the event list. Grouped views count with original article and journal filters. The OpenAPI contract and generated TypeScript changed with the optional view parameter.
- Confirmed medium-severity browser double submit. Two synchronous clicks on Reject sent two requests before the disabled state painted. The action now has a synchronous request guard, as does draft Save. Reject and Approve also check that the source page is mounted before navigating on success.
- Report polling previously stopped after a rejected fetch if the last successful report was pending or generating. The polling effect now schedules the next read after the preceding one settles and displays generating explicitly.
- A real API conflict exposed misleading network wording for approval and rejection when T23 assigned responsibility to the visible draft. The UI now explains the duplicate block, and separately explains unavailable Word downloads. Vitest covers both structured error codes.
- The focused run on a fresh PostgreSQL database passed 183 tests. An earlier rerun on a database reused for several exercises had residual synthetic fixtures, which invalidated global totals and downgrade preconditions. The fresh database was separate from the browser and restored those preconditions. The UTC Dashboard test verifies both Monday boundaries.
- Edge with compiled React and real FastAPI on loopback passed double Reject submit and navigation during its held response. The report exercise passed pending, generating, one rejected fetch, automatic polling recovery, failed, direct access and a controlled missing-file download. Report lifecycle rows were staged in synthetic PostgreSQL for deterministic UI states. The network fault was injected in the browser fetch boundary.
- Edge also passed the late-candidate scenario with real 409 responses for Save, Approve and Reject. The existing saved draft and local title, justification and rejection reason survived. Direct access after refresh obeyed the backend's 404. The historical case stayed eligible and displayed `pending case candidates`, while the newer case was blocked. Holding the historical approval response during a route change did not send the user back to the old case when PostgreSQL committed it. Double Save and Reject sent one request each. Releasing the original real status-count response last did not overwrite the newer count.
- A separate 15-test run passed the follow-up rollback, decision immutability, authenticated replay and T21 evidence assertions. A separate authenticated API test verified the new event, article and journal count scopes. Frontend lint, Prettier, typecheck, build and all 54 Vitest cases passed. Ruff, Ruff format check and `git diff --check` passed. These counts are separate from the integrated Block 5 run.
- Browser timing and network faults were driven by a temporary Edge harness. Synthetic database fixtures established historical provenance and deterministic report states. The project-specific Docker containers, volumes, network and temporary image were removed. Figma live and PV ratification remain open.

## Block 5 integrated verification

- The accepted Blocks 1–4 remain the basis for this run. Local HEAD and remote `refs/heads/main` both reported `526276bb5849885e243827881dc7e60731bb0fae`. No branch base was changed.
- Compose validation passed with the sample environment. The isolated `lm-t24-b5` project started PostgreSQL 17, Redis and Qdrant 1.20.3. Backend suite, migration exercise and browser smoke use separate databases.
- Alembic upgraded the empty smoke database to head. A separate real `0014 -> 0015` exercise preserved legacy AI and operator values, passage and model provenance, the entire confirmed T23 decision row and the exclusion status. The application role read the data. A subsequent clinical correction caused Alembic to refuse downgrade; revision and decision remained intact.
- Frontend build, lint, formatting, typecheck and 54 Vitest tests passed. Ruff, Ruff format check and `git diff --check` passed. The changed paths were inspected for unrelated artifacts and credential signatures.
- The complete Windows backend suite passed 570 tests with zero failures and two POSIX-only skips. The suite used PostgreSQL 17, real checkpointer storage, Qdrant 1.20.3, FakeEmbeddings and simulated model responses. Both optional real Redis/Celery integration tests ran. The ORM comparison excluded library-owned checkpoint tables by design. OpenAPI matched the application and regenerating the TypeScript schema produced identical bytes.
- The skipped FIFO/symlink test and the report write-permission test match the Linux evidence from Block 2. A fresh Linux run as the unprivileged application user on the final code passed five filesystem and recovery cases, including both Windows skips. The Linux result and earlier targeted results are separate from the full suite count.
- Integrated Edge smoke passed against FastAPI, PostgreSQL, Redis and one solo Celery worker. Two synthetic cases shared a real waiting clinical checkpoint. The browser opened the detail, saved a clinical dose and revised citation, acknowledged coverage, approved and downloaded the real DOCX. Both edits appeared in the document and one download audit event committed. After the second case was rejected, the list retained only the approved case and the Dashboard increased weekly approvals by one and reduced open reviews by two. Celery then finalized the original generation, with both obligations resolved and the LangGraph marker persisted. A preliminary harness attempt used a nonexistent Redis settings attribute. The corrected harness passed end to end on two newly seeded cases. No application correction was needed in Block 5.
- The working diff has 74 paths, including 23 new files. Review of the changed paths and contents found source, configuration examples, contracts, documentation and synthetic fixtures. The scan found no forbidden artifacts, binary files or known credential signatures. Real environment files are outside the diff.
- The dedicated API, Edge and worker processes exited. The isolated containers, network, volumes, frontend image, browser profile, downloaded documents and pytest temporary files were removed. The final checks found no matching listener, Docker resource, process or Git lock.
- The synthetic run does not determine clinical eligibility policy, calibrated coverage, individual reviewer identity, production storage/retention guarantees or Figma live fidelity. The risk of approving an eligible historical reference while a pair is pending, the external write and file-orphan boundaries, and the T25/T26 follow-ups remain documented in ADR 0023.

## PR 25 independent review follow-up

Both findings were reproduced against the published implementation. Six
new or updated assertions failed before the corrections, with the POSIX
permission case skipped on Windows.

- `test_approval_discloses_stale_or_unknown_comparison_catalog` persists the
  T22 job contract in PostgreSQL and changes the product catalog through the
  product row. It checks stale and missing historical versions, fresh
  disclosure, invalidation of the earlier HMAC, and the facts in the final
  decision. Comparison input and policy facts remain distinct from current
  facts. The eligibility rules and existing approved decisions are unchanged.
- Word worker tests distinguish the first and second retryable failures,
  the final failure and the expiry of a final lease. Existing CLI tests
  exercise explicit requeue. A new test forces the report audit transaction
  to roll back after flushing an event and then verifies a retry and
  successful publication without a terminal event. Legacy pending events
  remain in the audit trail and are interpreted by their recorded state.
- The frontend renders distinct obsolete and unknown catalog explanations.
  Edge against live FastAPI verified both explanations and that confirmation
  still requires acknowledgement. Vitest passed 55 tests. Frontend lint,
  Prettier, typecheck and build passed.
- The focused Windows backend run passed 56 tests with the unprivileged
  directory permission case skipped. That case and the filesystem checks
  passed separately under Linux as the unprivileged application user
  (five tests). The full Windows backend run uses a separate empty database.
- The audit action catalog is application code. PostgreSQL stores action
  names as text, so the new action needs no schema migration. The existing
  OpenAPI contract and generated TypeScript shape are unchanged.
- GitHub Actions run 74 on the previous PR commit failed the six T23
  checkpoint cases because its depth-one checkout lacked the pinned T23
  commit. A local Git check reproduced the missing objects at depth one
  and confirmed both sources after fetching full history. The Python CI
  checkout now includes history and keeps the original checkpoint tests.
- The final Windows backend suite passed 573 tests with zero failures and
  two POSIX-only skips. It ran with PostgreSQL 17, Qdrant 1.20.3, the real
  PostgreSQL checkpointer and the optional Redis/Celery integration tests.
  Migration, ORM and OpenAPI checks passed as part of this run. The separate
  Linux result covers both skipped cases. Ruff, Ruff format check and
  `git diff --check` passed.
