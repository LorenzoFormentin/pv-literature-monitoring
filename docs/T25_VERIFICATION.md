# T25 verification

DEV prototype. Functional ratification by the PV team is pending.

## Phase 1 — Persistence and concurrency

- Local and remote main started at `0a37335a2a9c2485d78ed30784e33cb144040c8a` with a clean working tree. Work is on local branch `feat/T25-notifications`.
- The integration fixture migrated isolated PostgreSQL 17 to revision 0015 for the initial reproduction. The project was `lm-t25-verify`, with the sample environment and port 55435.
- The initial PostgreSQL run of `tests/test_notification_clearance.py` passed four tests. Independent transactions use a barrier after their clearance checks. A third connection observes the case between commits and after completion. Both commit orders and rollback of the second transaction are covered. With two commits the case is visible and the old clearance event is absent.
- Migration from the existing 0015 scratch database and ORM comparison passed. The focused run passed 11 tests covering both commit orders, polling between or after commits, rollback, concurrent PostgreSQL consumers, replay, independent deliveries, baseline rollback/restart and a writer committing during an earlier observation. The consumption rollback is fault injection, without killing a Celery process.
- The first projection run exposed a test fixture defect. Later parameter cases were seeded after the first baseline and were therefore correctly classified as new by the service. The fixture now identifies those synthetic targets as preexisting for the return assertions. The corrected PostgreSQL run passed.
- A separate PostgreSQL database passed clean installation, upgrade from a populated 0015 with a duplicate pair and published report, empty downgrade, silent activation as the app role, and guarded downgrade after activation. The migration and ORM compare passed.

## Phase 2 — Producers and worker

| Producer | Work and boundary |
|---|---|
| Case extraction | One case signal per inserted case, with case and provenance in the extraction commit. |
| T21/T22 positive | Pair publication work only on canonical insertion. T22 also signals the two endpoints. Existing writers retain their lock protocol. |
| T23 decision | Each case already computed in the decision's affected set has independent work. Replay returns before adding work. |
| T24 approval and rejection | One peer reconciliation reference in the clinical transaction. Expand the affected cases and peers in the worker. |
| Explicit draft save | One case signal on the actual transition to in progress. |
| Search | Record enrollment when a run starts after activation. Close enqueues provenance reconciliation and, for enrolled runs, publication work. The projection groups committed consultation facts. |
| Word | After terminal SQL finalization, stage an artifact-specific publication or failure signal in the same commit as the audit event. |

- One focused run passed 20 tests on PostgreSQL, including concurrency, source grouping, initial availability, returns, report attempts and replacement, and ORM alignment. Two invalid synthetic fixtures were corrected. The fixtures now supply a rejection reason and honor the approval/revision foreign keys before creating a report.
- A child notification process exited after flushing publication and before commit. PostgreSQL exposed no delivery from that transaction. A real Windows Celery worker at concurrency 1 published the pending work through the isolated Redis broker. The recovery command was exercised against an exhausted row.
- A separate operational check stopped Redis, committed and reread the durable work in PostgreSQL, restarted Redis and observed the publication from a real Celery task. This was an actual broker outage, separate from the fault-injection exercises.
- A Linux container also ran the actual Beat schedule and one Celery worker. The scheduled poll published a staged case without sending a task manually.
- Supplemental PostgreSQL integration exercised run closure changing responsibility, identical pair IDs at the two levels, suppression for an unavailable pair, and an append-only historical Word `failed/pending` event leaving the inbox unchanged.
- The real T24 rejection service and PostgreSQL confirmed that rejecting an eligible historical reference returns its blocked draft peer without advancing the peer's clinical status.
- A separate PostgreSQL race held a T25 observation while the actual T22 pair/evidence writer committed. Subsequent work published the pair once, retained its audit and evidence references, and moved both observed case states to blocked.
- The final source matrix includes a classified source access failure with a missing consultation. The administrator receives a distinct failure in addition to the source summary when the summary cannot account for the whole run.

## Phase 3 — API and authorization

- Three focused PostgreSQL API tests passed. They cover independent role delivery, role-bound cursors, cross-origin rejection, direct ID access, a superseded case link, read replay, and a read rolled back after an injected audit error. Two independently authenticated sessions raced the same collective action. A transaction which allocated a lower ID before the page was read and committed after the page was loaded stayed unread.
- OpenAPI was regenerated from FastAPI. The packaged frontend tooling produced identical generated types on regeneration.

## Phase 4 — Frontend

- Node 22 checks passed with lint, Prettier, typecheck, production build and 58 Vitest tests. The three added logic tests exercise source outcome terminology, a superseded link and distinct typed duplicate routes.
- Initial Edge measurements identified a clipped left edge at 420 px. The actions were aligned to the end of the wrapping top bar and the panel reserves the action width and scrollbar in its maximum width.
- The final Edge smoke used two isolated browser contexts with real FastAPI and a dedicated synthetic PostgreSQL database. The test exercised paging, All and Unread, explicit and collective reads, linked read, role isolation, an injected failed fetch and recovery on focus, an intentionally delayed obsolete response, cookie role change and logout. The 420 px panel stayed in the viewport and Escape returned focus to the bell.
- Figma live could not be opened. The design comparison uses the export dated 2026-12-04. The footer is disabled and the collective button names its loaded scope.

## Phase 5 — Integrated verification

- The first Windows attempt could not access the default pytest temporary directory. A dedicated path resolved setup.
- The first complete Windows run reported 592 passes, 3 failures and 2 POSIX skips. The three failures were historical migration harnesses invoking 0012, 0013 or 0015 directly from the 0016 schema. The new foreign keys correctly rejected those out-of-order table drops. The harnesses now remove the T25 tables inside the transaction already rolled back by each test. Production migrations and downgrade protections remain intact.
- A separate Linux run with an unprivileged UID passed 9 filesystem and Word recovery tests on the final diff, including both Windows skips.
- The final Windows run passed 598 tests, with zero failures and two POSIX skips. It used a fresh PostgreSQL 17 database and real Qdrant 1.20.3, Redis, Celery and the PostgreSQL checkpointer. Fixtures used synthetic data, FakeEmbeddings and simulated LLM output. This count includes the migration harness corrections and the final source summary regression.
- Ruff and Ruff format check passed for 126 backend files. Compose validation used the sample environment. The frontend build, lint, typecheck, Prettier, 58 Vitest tests and byte-identical regenerated TypeScript contract passed on the final frontend diff.
- The dedicated API, frontend, Celery, Beat and Edge processes exited. The isolated databases, containers, networks, volumes, backend verification image and temporary test directories were removed. The final Git diff checks passed.

## PR #26 frontend review follow-up

The published baseline was `5cc309da6b0431185e0220153bcbbd938d442329`.
CI #77 passed its four jobs. Its backend job reported 548 passes, zero failures
and 52 skips. This follow-up changes frontend source, tests and documentation.
The backend, migrations and API contract are unchanged. The prior backend suite
and matrices were retained as evidence.

| Finding | Original behavior in Edge with the real API | Review fix and verification |
|---|---|---|
| Collective read disabled, medium | Loading 101 signed pages disabled the action, which stayed disabled after switching filters. | The current view is bounded to 100 pages and tokens are replaced with their page. Edge verified collective availability at the bound, individual read, filter changes and close/reopen. The logic regression replaces a page's token more than 100 times. |
| Lost link read, medium | With A held, clicking B generated no read request for B. | The client serializes reads and signals failure or queue overflow. Edge verified the second link write after a held single or collective read, a failed write visible after closing the panel, and abort and queue cancellation on role change and logout. Logic tests cover duplicate IDs, continuation after failure, cancellation and overflow recovery. |
| Polling fan-out, medium-low | One ordinary refresh with three pages loaded requested all three pages. | Polling requests the count and first page. Edge confirmed one list request, a labeled older snapshot, and invalidation on a changed boundary. A real PostgreSQL insertion between the bulk click and commit stayed unread until its separate link read. |

Edge used two isolated browser contexts, unchanged FastAPI, and 2,526 synthetic
rows in PostgreSQL 17 plus one row inserted during the test. Delays and network
failure were injected at the browser fetch boundary. An additional Edge check
confirmed that a delayed All response could not replace Unread and that a queued
link read survived navigation from Adverse events to the Dashboard. Node 22 passed **64 Vitest
tests**, including six targeted regressions. ESLint, Prettier, typecheck,
production build and Git diff check passed.

## Remaining phases

DEV rollout, Figma live access and PV-team ratification remain pending. The suite does
not validate clinical eligibility policy, calibrated comparisons, real data handling,
or a service-level latency guarantee. The isolated test modes above do not substitute
for those validations.
