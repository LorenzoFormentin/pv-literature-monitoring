# T26 verification

The DEV design is provisional pending PV-team ratification.

## Baseline

- Local and remote main were at `ae3d2e79e6173fc80e4bf70be5c739dfca304f52`, the merge of PR #26. The working tree was clean before creating `feat/T26-activity-log`.
- The operator confirmed CI #78 and #79 passed all four jobs. The T25 baseline is 598 backend passes with two POSIX skips, nine separate nonprivileged Linux checks, 64 Vitest passes, and 548 passes with 52 skips in the CI #79 backend job.

## Phase 1 in progress

- The initial SQL projection has explicit categories for the 57 existing audit actions. Administrative events are available only in the Super admin activity view. Notification reads are limited to the recorded role. Internal payloads and entity identifiers are excluded from the projection. Case and article references on case events depend on current clinical visibility.
- The initial provenance query distinguishes a recorded article origin from case creation evidence. Conflicting case creation references yield an ambiguous origin. The event SQL projection distinguishes execution references from selected job references.
- Eleven focused tests passed on an isolated migrated PostgreSQL 17 instance. They exercised the role/channel matrix with synthetic sentinels, filtering on projected references, ambiguous origins, and existing tests for owner and application DML, timestamp assignment and audit insertion. Ruff and format checks passed for the new backend files.
- The first provenance fixture incorrectly left two search runs open and triggered the existing unique index. Setting the fixture's finish timestamps resolved the setup error. No domain rule changed.
- Pending in Phase 1: complete result and reference projections, pair and later-activity relationships, API queries and signed cursors, direct-access and disclosure tests through API routes, and an explicit membership/ACL review. No export code is present.
- Phases 2–5 remain open, including snapshot and artifact migrations, worker and downloads, browser and T24/T25 integration, load measurement, and full regression verification.

## Phase 1 continuation

- Added the authenticated mixed registry, run metadata and paginated run events. The registry uses a single row per run. Filters apply to projected columns. Cursors authenticate the scope, direction, filter set and an opaque tie-breaker. The API does not expose a raw audit-event ID or an overall count.
- Added relational projection for typed article and case pairs, context from recorded jobs and pauses, and resource relationships from visible article/case references. Historical pair rows omit pair identifiers. Case pair relationships are withheld if an endpoint is currently hidden. Clinical and report events retain their own insertion time and can relate to a run by case creation evidence. Current report state comes from the newest T24 report row for a visible case.
- Regenerated OpenAPI and TypeScript types using the local frontend image with networking disabled. Prettier confirmed generated file formatting. Ruff and format checks passed on the new backend files.
- The final focused run passed 14 tests on an isolated migrated PostgreSQL 17 database, with 38 tests deselected. Methods included real SQL ACL and membership introspection, real DML tests using the owner and application, real FastAPI route execution with JWT sessions and test-injected transaction scopes, and synthetic database fixtures. The route checks covered case and article decisions across runs, historic pair identifiers, contextual report recovery events, approval and pending T24 report state, restricted case IDs, protected text search, administrator-only events, identical run timestamps, invalid and replayed cursor scopes, missing runs and duplicate rows. The recovery event was a fixture, not a worker recovery test.
- A PostgreSQL route test identified a mixed boolean/text CASE expression in the projected outcome columns. The predicates were moved into the result expression. The focused run is the regression. A separate local comparison found materially higher focused test time with PostgreSQL JIT enabled on the inlined policy query (25.76 s versus 3.32 s with JIT disabled in the test connection). The route applies `SET LOCAL jit = off` inside the read transaction. This is a local synthetic observation, with workload profiling still pending.
- Phase 1 remains open. Pending checks include the full matrix for pending/decided/hidden pair variants, notification reads and protected identifiers through all query combinations, cursor boundaries with multiple equal audit timestamps, and more comprehensive observed job and source coverage on the run detail. The tests exercise selected disclosure paths. They do not establish coverage for all combinations.
- Phase 2 has not started. The isolated `lm-t26-policy` PostgreSQL container, network and synthetic volume were removed after verification.

## Phase 1 gate

- The run detail now distinguishes recorded closing counts and classified closure errors from observed source consultations and work. It recognizes partial source consultations and selected sources without a recorded outcome. It groups indexing, deduplication, pauses and obligations while excluding work attached to hidden case references. Pipeline, clinical decisions and current T24 report states are available through the scoped events endpoint.
- The pair matrix covered article and case candidates with equal numeric IDs, pending/dismissed/confirmed scenarios, an excluded endpoint, two hidden endpoints and T23-blocked cases across two runs. PostgreSQL projection was exercised for both roles and both configured projection channels. Real FastAPI requests verified both role sessions, link eligibility, suppressed references, filtered list membership and run detail membership.
- End-to-end T25 tests used the real single and collective read routes and then queried T26. Both roles were tested with actor/role, action, text, run and resource filters, pagination, replay and direct URLs. The activity API exposes page membership and continuation, without a total count or an individual event retrieval endpoint.
- A rolled-back database transaction inserted seven synthetic events at exactly the same timestamp as a run. Traversal matched the unpaged result without omission or duplication. The fixture temporarily suspended only the timestamp trigger inside its isolated transaction and modified no prior row. A separate concurrent PostgreSQL transaction delayed its commit until after the live feed reached the end. Refresh revealed the late event. The API contract is forward-only. Live traversal has no snapshot membership guarantee.
- The combined focused regression run passed 42 tests on PostgreSQL 17, including T26, OpenAPI and existing T23/T25 suites. Ruff and formatting passed. TypeScript generation, Prettier and typecheck passed using branch sources. An initial typecheck used stale application files from the cached frontend image. Rerunning against the workspace corrected the test setup.

## Phase 2 in progress

- Migration 0017 and ORM mappings add versioned capture jobs, role-bound request aliases and immutable snapshot payloads. The downgrade is guarded when T26 history exists. PostgreSQL application grants on snapshots are SELECT and INSERT. The ordinary owner DML guard was exercised with a real rejected DELETE.
- The internal submission service serializes same-role request admission, supports replay and ordinary reuse, and allocates a new version on explicit refresh. It validates UTC civil date ranges and rejects individual exports of open runs. The internal capture materializes the export projection in a fresh PostgreSQL REPEATABLE READ transaction, with a transaction timeout and row and byte bounds. A retry retrieves an already committed capture.
- The PostgreSQL capture test exercised genuinely concurrent submissions with the same idempotency key and a smaller audit ID held in a separate transaction. The first snapshot excluded it, the second included it after the late commit, and replay retrieved the original payload. A row-budget failure rolled back without a persisted snapshot. These are capture tests, with no Word, JSON file, worker or browser involved.
- ORM/migration parity and health passed in a separate two-test run. The latest focused run passed 14 tests on PostgreSQL 17 for T26 and OpenAPI. This run overlaps the earlier 42-test run. Ruff and format checks passed for the changed backend sources. Test fixtures now scope live reads from their own start time so rows committed by earlier concurrency and regression tests in the same disposable database do not influence their assertions.
- Pending before closing Phase 2: artifact persistence and version links, phase-specific migration rehearsal including guarded downgrade and populated 0016 upgrade comparison, explicit interval boundaries and volume/time tests, request admission and status API wiring with policy-aware reuse, and capture recovery checks. Phase 3 rendering and downloads and phases 4–5 remain open.
- All mutations and checks used the isolated synthetic PostgreSQL project `lm-t26-policy`. Its container, network and synthetic volume were removed at the checkpoint.

## Phase 2 gate

- Migration 0017 now persists independent physical artifact versions with same-snapshot, same-format replacement references, constrained publication state, leases, attempt tokens and integrity metadata. Both run formats are queued in the snapshot commit. An interval queues Word only.
- The authenticated APIs support request/replay/reuse, explicit refresh, exact export status and bounded authorized version browsing. Metadata retrieval rechecks the current authorized projection. Old policy versions, cross-role reads and incompatibilities produce a uniform 404 for direct requests. A rejected same-role reuse can request a new capture with a fresh idempotency key.
- Revalidation uses conservative equality for historically projected rows and run summaries. A changed live report or aggregate may require a new capture even when access could be established by a finer-grained proof. Version lists and revalidation scans are bounded. No snapshot is rewritten.
- Seven focused PostgreSQL 17 tests passed, with 41 deselected. Coverage included concurrent HTTP submissions, cross-role and direct ID checks, policy change, a case newly excluded, revocation through a pair-derived run reference, historical reuse, physical artifact constraints, UTC interval boundaries, row/byte/queue/period limits and retry. A separate PostgreSQL connection held a row lock until the capture reached the real transaction timeout. The same export version then captured successfully.
- Migration verification used a fresh database and a separate populated 0016 database in the same isolated PostgreSQL container. The populated test compared audit, duplicate review, clinical revisions/decision/report, and notification/delivery records before and after upgrade and empty T26 downgrade. It also checked refusal with T26 history present. ORM parity passed. OpenAPI, generated TypeScript, typecheck and Ruff passed.

## Phase 3 gate

- The existing worker and Beat process durable capture and artifact claims. Word and JSON render from the same authorized snapshot. Run Word organizes source and closure facts, observed pipeline, clinical decisions, reports and related activity. Interval Word includes event time bounds and applied filter indicators. Search text and unverified identifier inputs remain outside the exported snapshot.
- File publication uses a temporary file and rename with isolated keys. A stale attempt cannot publish its database metadata. Operational recovery can queue a new physical version for the affected format or retry an exhausted capture without changing a committed snapshot. Download uses exact format/version, current authorization, regular-file and size checks, SHA-256, and commits audit before serving the verified bytes.
- The focused run passed 10 tests with one POSIX skip. Actual subprocess exits after snapshot commit and after rename left durable recoverable work and an orphan respectively. An isolated Redis broker and real Celery solo worker at concurrency 1 published both formats after restart. A reserved non-listening port exercised broker unavailability while the original work remained durable.
- Fault injection exercised Word/JSON independent failure, recovery of one format, replacement, stale finalizer after publication, and audit commit failure without attachment. Actual files exercised corruption, missing file, and exact version selection. Separate Linux nonprivileged checks exercised permission denial, symlink and FIFO; these are not included in the pytest count.

## Phase 4

- The frontend uses the real activity and run detail endpoints for both roles. It includes URL
  filters, cursor navigation, the interval dialog, format statuses, version browsing and exact
  downloads. The old Activity log mock and its sample banner were removed. The T25 footer
  opens the registry without reading notifications. Clinical report links open the existing
  approved-case view.
- TypeScript, ESLint, Prettier, build and the 64-test Vitest suite passed. In Edge headless with
  isolated User and Super admin profiles, the compiled frontend used a real loopback FastAPI,
  PostgreSQL and synthetic fixtures. Both paths verified the unchanged unread count on footer
  click, real search detail, Word and JSON downloads, Escape, and T24 Word download. Separate
  passes added a 700 px viewport, search/URL/reset, and Word-only interval download. The browser
  harness polled the worker service directly. The real Celery test is recorded in Phase 3.
- The first Edge run used a sandboxed API process and an unsandboxed worker. The API received
  a Windows permission error for a file published into the worker's protected directory. A
  same-context loopback server and worker downloaded successfully with the existing ACL checks.

## Phase 5 initial integrated run

- A 1,000-row synthetic run tested the configured pipeline. Under Python allocation tracing,
  capture took 6.619 s for 441,864 bytes with a 13.33 MB Python allocation peak. Word took 0.602 s
  for 41,188 bytes and a 15.71 MB Python allocation peak. JSON took 0.007 s for 653,064 bytes and
  a 15.18 MB Python allocation peak. This is a local isolated sample. The memory figures are
  Python allocations, and the sample does not quantify contention with T20–T25.
- The first complete backend run reported 575 passes, 44 failures and three skips. Committed T26
  concurrency fixtures had contaminated the shared database, including old tests which assume
  an empty case catalog, and the equal-ID pair fixture collided with a previously committed ID.
  The new committed-fixture tests now use a dedicated ephemeral PostgreSQL database. The pair
  fixture explicitly reserves matching IDs. The subsequent focused run passed 20 tests with one
  POSIX skip. The subsequent clean checkpoint run completed with 619 passes, zero failures
  and three Windows skips.

## Phase 5 final review

- The previous checkpoint's clean backend run completed with 619 passes, zero failures and three
  skips. It preceded the final diagnostics, queue and refresh changes.
- Critical review found a visibility change could commit while a download still held its earlier
  REPEATABLE READ authorization view. The service now revalidates the current authorized
  projection and exact artifact metadata in a fresh transaction after verification of the bytes.
  A PostgreSQL regression commits a case exclusion during file preparation and verifies 404,
  no attachment, and no new download audit event. Authorization is evaluated at the second
  database snapshot. Subsequent commits and already transferred copies remain outside its reach.
- Foreground export actions abort any background poll. Background polling waits while a foreground
  action is active. Authorization failures clear the displayed export and version metadata.
  A near-limit PostgreSQL race used two simultaneous refresh requests while another export was
  still rendering. One request was accepted and the other received the queue-limit result.
- On the same 1,000-row fixture, with allocation tracing disabled for both measurements, capture
  changed from 1.480 s and 42 SQL statements to 0.777 s and 18 statements. The snapshot stayed
  at 441,864 bytes. The wider internal batch keeps the public page size, authorization and
  transaction bounds. These are local samples, not service targets.
- On a single real Celery solo worker with Redis, PostgreSQL and Qdrant, a queued export of 1,801
  rows took 7.906 s for the poll covering capture and the first format, with allocation tracing
  enabled. The database timestamps from capture start to capture audit spanned 6.256 s.
  The snapshot measured 795,222 bytes and the poll's Python allocation peak was
  39,682,832 bytes. Both formats reached available, at 44,202 bytes for Word and 1,175,526 for
  JSON. The fixture used FakeEmbeddings and an in-process synthetic comparison policy.

  | Task | Baseline wait / execution (s) | Behind export wait / execution (s) |
  | --- | --- | --- |
  | Indexing | 0.009 / 0.379 | 7.923 / 0.094 |
  | Article deduplication | 0.393 / 0.118 | 8.024 / 0.205 |
  | Notifications | 0.515 / 0.159 | 8.238 / 0.123 |
  | Clinical Word report | 0.680 / 0.267 | 8.369 / 0.257 |

  All four operations reached their expected PostgreSQL state. The initial benchmark harness
  aborted its final check by expecting 1,800 rows. The clinical approval contributed the extra
  row. A subsequent real worker poll confirmed availability of the remaining artifact.
- OpenAPI matched the backend; two TypeScript generations compared byte-for-byte after
  formatting. ESLint, Prettier, typecheck, build and 64 Vitest tests passed. A changed-order
  backend selection covering T26, OpenAPI and clinical scope checks passed 17 tests.
- On the final compiled frontend in Edge, User and Super admin passed the real API paths for
  search/reset, paging, manual status refresh, run and interval downloads, T24 download, T25
  footer, a 700 px viewport, Escape, network-error recovery and logout. The test injected only
  the network failure; successful requests used the real API and synthetic store.
- Additional Edge passes checked focus restoration, exact historical downloads after requesting
  a new capture, visibility of an independent failed Word / available JSON state, interval
  limit feedback and refusal of the previous role's artifact after signing in as the other
  role. The partial-format browser input was seeded deliberately. The artifact worker
  transition was exercised in the PostgreSQL regressions.
- A delayed-response test in both Edge profiles held a real polling response and released it
  after a new capture was accepted. The obsolete response did not replace the new version.
- A nonprivileged Linux probe invoked the file-read guards with missing permission and a FIFO
  and confirmed controlled rejection. The T26 probe also checked symlink rejection. The T24
  file helper was extracted from source for this low-level probe, so it is distinct from rerunning
  the full historical POSIX recovery test.
- Separately, all three Windows-skipped pytest cases passed on Linux as UID 65534 with locked
  dependencies. This included the full T24 report filesystem recovery under denied permissions.
- A final-suite attempt encountered a PostgreSQL restart. PostgreSQL logged a backend killed by
  signal 9, and the isolated container's cgroup reported one OOM kill. The first attempt also
  inherited the browser JWT setting, which invalidated one historical configuration test.
  Subsequent clean-suite execution clears that setting and increases only the temporary
  PostgreSQL container's memory budget from 512 MiB to 1 GiB.

## Final status

- The final diff passed 620 backend tests, with zero failures and three Windows POSIX skips.
  The isolated run used a clean PostgreSQL 17 database, Qdrant 1.20.3, Redis and Celery.
  The three skipped cases passed separately on nonprivileged Linux. Counts are separate.
- Verified populated 0016 upgrade, guarded downgrade, ORM parity and OpenAPI. Existing OpenAPI
  paths retained semantic equality with main. TypeScript generation was reproducible. ESLint,
  Prettier, typecheck, build, 64 Vitest tests, Ruff, Ruff format, Compose validation and Git diff
  checks passed. The visible policy and contracts T23–T25 retain their previous behavior.
- Removed the verified T26 Compose containers, network and synthetic volumes, the additional
  temporary Qdrant container, the unattached browser volume, the three FastAPI loopback
  listeners and the browser scratch directory. No temporary T26 resources remained.
- Local DEV verification is complete. PV ratification of visibility, retention and operational
  limits remains open. Figma live fidelity has not been independently verified. No production
  performance target or clinical validation is claimed.

## PR #27 independent review follow-up

| Finding | Evidence and correction |
| --- | --- |
| Pause provenance | Confirmed. An entirely hidden obligation was discoverable by run filters. The pause relation and run aggregates now share the same visibility predicate. PostgreSQL fixtures cover clinical and case pair obligations with excluded endpoints, mixed visibility, a visible article pair, both roles and projection channels, cross-run filtering and snapshot revocation. |
| Version pagination | Confirmed. An authorized older version could disappear behind a page of denied candidates. The bounded scan emits an opaque signed continuation even for an empty authorized page. Tests cover a 24-version scope with an entirely denied window, an older anchor, tampering, anchor mismatch and changing visibility between requests. |
| Download authorization | Independent PostgreSQL transactions exercise case exclusion, indirect obligation revocation and changed artifact metadata during preparation. A commit after the second authorization view permits that response and denies the next request. An injected audit-commit error produces no attachment. The stated guarantee is the second database view. |
| Document completeness | Recorded criteria and prompt release labels and recognized article comparison releases come from the historical event. Internal fingerprints and arbitrary values remain excluded. Schema, renderer and projection advance to version 2. Word distinguishes post-closure recording, mentions recorded motivation and ambiguous origin, and labels minimized filters. Tests open a real DOCX and verify JSON from the same authorized capture. |
| Frontend status | Confirmed. Manual refresh sends an immediate abortable request. Older exports display status at last load. Edge with both roles and real API requests covered manual refresh, an empty authorized page with continuation, a delayed response, network error and recovery, a new capture, logout and denied access on role change. |

The CI of reviewed commit `b60361ab2f706486ecb0fbd427825d70bc9fba3e` passed four jobs
with 569 backend passes, zero failures and 54 skips. The earlier complete local run had
620 passes and three Windows skips. Follow-up results are reported separately.

- Final follow-up on isolated PostgreSQL 17, Qdrant 1.20.3, Redis and Celery had 623 backend
  passes, zero failures and three Windows skips. All three passed separately under a
  nonprivileged Linux UID. The focused run had 8 passes and overlaps the complete suite.
- Ruff, format, migrations, ORM, OpenAPI, generated TypeScript, 64 Vitest tests, ESLint,
  Prettier, typecheck, build and Git diff check passed. The Edge harness used synthetic data
  in separate authenticated profiles. A renderer probe also verified the ambiguity marker,
  motivation marker and distinct post-closure heading in DOCX and JSON.
- Review-only database, Redis, Qdrant, volumes, loopback server and browser files were removed.
  The previously measured performance figures refer to the original T26 checkpoint.
