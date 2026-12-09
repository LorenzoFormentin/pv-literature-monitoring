# T27 verification

## Baseline and checkpoint

- Local branch feat/T27-help-support-tickets from T26 merge 0c49ab928a499f4ea6b7d7b762e1679c63604c58. Local main, cached origin/main and GitHub main compared equal at start. The working tree was clean. Migration 0018 and ADR 0026 were available.
- T26 CI post-merge #82 passed all four jobs. Its backend log reports 572 passes and 54 skips and its frontend log reports 64 passes. T26 local evidence is in T26_VERIFICATION.md.
- T27 catalog, acquisition, transport, recovery and Help integration are present in the local diff. The verification results and remaining limits follow. The Figma comparison uses the supplied design and docs/design/14-help.png. Figma live was unavailable.

## Guide evidence and roles

Both demo roles see the five guides, in the Figma order. The first uses case_routes.py, case_queries.py and case_detail.py. The second uses duplicate_routes.py and ADR 0022. The third uses case_routes.py, clinical_decisions.py and ADR 0023, including the synthetic approval gate. The fourth uses activity_routes.py, activity_export_routes.py and ADR 0025. The fifth reports the current limitation reflected in SampleCriteria.tsx. The support form exposes Settings as a Page choice to Super admin. The server repeats that check.

## Verification method

Use disposable services and synthetic sentinels. Do not copy the shared DEV .env. Record actual service captures, subprocess crashes, simulated faults and browser observations independently. Run API and admission regressions from tests/test_support_tickets.py, with PostgreSQL owner and app credentials for an isolated database. For Mailpit integration, use the internal support-mail network at 172.30.27.0/28, then set TEST_SUPPORT_MAILPIT=1 in a runner that can reach 172.30.27.2. The opt-in suite uses synthetic content and fixed invalid-domain addresses.


## Results obtained during initial implementation

| Check | Result |
|---|---|
| Final Windows backend, CI-equivalent PostgreSQL configuration | 586 passed, 59 skipped, zero failures. Includes final OpenAPI, migration, ORM, API and existing regression assertions. Real-service opt-ins were covered in the separate runs below. |
| Windows backend with PostgreSQL, Redis and Qdrant | Clean isolated run before the last contract and test refinements, 636 passed and 7 skipped. The earlier run reused a database with committed fixtures and was discarded as evidence. A subsequent run started before OpenAPI regeneration and finished with 637 passes, 7 skips and only the schema comparison failure from the mixed versions. The final schema passed again in the separate Linux run. |
| Linux unprivileged integration | 28 passed with UID 1000, including the final support contract, PostgreSQL, real Mailpit, actual subprocess exits and POSIX file tests. A separate unprivileged POSIX permissions case for Word reports passed. |
| Frontend | 67 Vitest passed. ESLint, Prettier, TypeScript, build and byte-identical regeneration of OpenAPI-derived types passed. |
| Static and topology | Ruff, Ruff format, Compose validation with and without support-mail, and image manifests for amd64 and arm64 passed. The added GitHub Actions step was verified locally using the same fixed Mailpit endpoint. A T27 GitHub Actions run requires publication. |

The browser check used Microsoft Edge with an actual Vite production build and
real API, separate User and Super admin profiles, and synthetic records. It
verified breadcrumb, five titles in order, default Page, Settings visibility,
guide expansion and search, empty search, inline validation and focus, duplicate
click, a deliberately dropped HTTP response after a real 202, the same key on
retry, receipt, a new blank form, HTTP 409 and 422, and a delayed response ignored
after sign-out. The real API also returned 429 at quota and the same receipt on replay. A route test against the isolated database returned 401 without a session and 503 with the feature disabled, with the expected private, no-store policy. The production build retained the same two-pane
composition and the narrower viewport stacked Guides above Report a problem.

- [Desktop, rendered at the export scale](verification/t27-help-desktop.png)
- [Narrow viewport](verification/t27-help-narrow.png)
- [Versioned design reference](design/14-help.png)

The select has its native affordance and the expanded privacy wording increases
the height of Report a problem. The prototype kept the shared top bar and
sidebar. The notification badge and initials reflect the test session.
Separate keyboard checks in Edge moved focus from search to the first guide with Tab and expanded the guide with Space in both roles.

## SMTP evidence and measurement

An API request made with the isolated Redis and Mailpit suspended persisted as
pending with zero attempts. Only Redis was resumed at first. The worker recorded
a pre-acceptance failure and scheduled a retry. The full slow support poll took
2.322 seconds on the single worker. Resuming Mailpit yielded smtp_accepted on
attempt 2. A separate successful poll took 1.502 seconds. Logs showed the pending
case deduplication poll wait approximately 2.31 seconds before finishing, and report,
notification, article deduplication and indexing polls progress. Activity export
polling was also observed on the shared worker. A repeat produced an actual T26 Word date-range export at schema and renderer v2, with a 1.242 second export poll and a 3.892 second slow support poll in the same interval. Indexing, deduplication, notifications and report observations covered scheduler and empty-poller behavior. Their populated queues were not benchmarked together.

Linux tests executed actual subprocess exits after the committed claim, before
SMTP and after positive Mailpit acceptance but before the PostgreSQL
finalization. The expired leases became uncertain. The accepted capture was
matched by Message-ID and reconciled with no automatic resubmission. Tests
separately exercised simulated SMTP errors, a lost final response represented by
fault injection, audit failure on acquisition, stale finalization, retry
exhaustion and explicit requeue. The HTTP lost-response browser test is distinct
from SMTP fault injection.

The internal Mailpit API returned the browser ticket IDs and the expected fixed
addresses. A direct SMTP RCPT for a different synthetic address was rejected
with 550. The network was internal and Mailpit had no relay, forwarding or
external SMTP configuration. Linux host-network readiness returned 200. This
Docker Desktop engine retained the requested loopback binding in configuration
but did not publish it on the internal-only network. The worker-side inspection
and capture reconciliation paths were verified. A Windows browser UI for Mailpit
would need a separately approved way to expose only HTTP on loopback. Keep the
SMTP endpoint on the internal network.

## Review and remaining limits at the initial checkpoint

Review corrected a case-insensitive TypeScript filename clash, the Figma search
width, the required OpenAPI idempotency header, fixture isolation, and the final
SMTP reply and database error boundaries. T27 events have a separate internal
audit enum so the T26 OpenAPI action catalogue stays unchanged. Projection,
snapshot schema and renderer versions remain 2. Verification includes tests that
T27 events are absent from both activity channels for both roles and do not stage
T25 work, plus existing T26 history and access regressions.

For the populated upgrade check, a disposable clone containing a real T26 capture was taken from the stopped browser database, reset to revision 0017 and upgraded to 0018. Before and after fingerprints matched for one T26 snapshot and 49 audit rows. Migration tests also covered the empty downgrade and the refusal to downgrade with acquired tickets.

Formal PV ratification of the guide wording and DEV operations, operator access
and retention remain open. No external recipients, Azure calls or clinical
validation were used. The CI change has no T27 GitHub run. Load measurements
with populated T20–T26 queues, live Figma and a separate browser-driven role
switch during the same outstanding request were not verified.

## Cleanup

Removed the dedicated Compose containers, networks and volumes, the temporary
backend image, the browser and Linux test containers, and the known local
workspace test profiles, scripts and generated build directories. A final
Docker query found no remaining T27 containers, Compose networks or Compose
volumes. The pinned Mailpit dependency may remain in the image cache. The
local feature diff and the two synthetic screenshots are retained for review.

## Pre-publication review

### Provenance of the results

The 636-pass Windows run predated several refinements. No immutable copy of its
working tree was recorded at that point. The session history records these
subsequent changes by category:

| Category | Changes after that run |
|---|---|
| Application | Timeout exception classification, direct internal HTTP capture lookup for recovery, explicit UTC receipt normalization, the required idempotency header in OpenAPI, and browser autocomplete disabled for the support form. The last review also corrected the SMTP wall-clock deadline and added the independent child watchdog. |
| Runtime | Durable Mailpit capture volume, synthetic recipient allowlist and reverse-DNS disabled. The isolation and port bindings were preserved in this review. |
| Tests | Separate T27 databases per test, streamed body-cap, retry and recovery cases, both Edge role transitions, phase-by-phase SMTP timing, populated shared-queue timing, CLI recovery and T26 snapshot assertions. |
| Generated contracts | The required UUID idempotency header and updated TypeScript contract. Regeneration produces byte-identical JSON and TypeScript input/output on the reviewed frontend build. The SMTP watchdog makes no HTTP contract change. |
| Documentation and evidence | Verification results, ADR and runbook, T26/T27 progress, and recaptured Edge images. The design export is unchanged. |

The initial review run before the deadline fix completed with **638 passed,
7 skipped** using real isolated PostgreSQL, Redis and Qdrant. The final complete
run was launched after the application correction on clean, separately named
databases. Its result is recorded below. Later test-only refinements have their
own targeted results. Counts from different runs overlap and are reported
independently.

### Edge and design

Microsoft Edge 158.0.4370.61 used the actual Vite 8.4.1 production build
(index-DO8n_k_7.js and index-DqLgYmVG.css) and the isolated real API. Both User
to Super admin and Super admin to User passed. The browser held the resolved
fetch after receiving a real HTTP 202. Logout aborted the old signal. After
sign-in, the test released the old promise; the new role retained a blank draft
and showed no receipt, old UUID or error. Its next intentional click was
intercepted before the network and produced a distinct idempotency key and the
new role header. PostgreSQL gained exactly two records for the two real submits.
Browser abort does not roll back an already committed acquisition.

The screenshots above are from this build and the initial User state. Desktop
used a 1429 × 893 CSS viewport and narrow used 705 × 1350, both at device scale
0.85. The PNGs are 1215 × 759 and 599 × 1148 respectively. The five guide
titles and the existing desktop split and narrow stacking were preserved.
The native Page selector and the longer privacy text are the approved visual
differences. The avatar and notification badge reflect the synthetic session.
The shared top bar and card proportions show minor geometric differences
against the export at the same scale. In the desktop evidence, for example,
the Guides card spans roughly 592 px compared with roughly 577 px in the
export. No redesign or export edit was made. Figma live was unavailable.

### SMTP and populated shared worker

Before the correction, two phase delays exhausted the timeout at 5.078 s and
5.016 s wall time because process startup preceded the old timeout. The
corrected path starts the monotonic deadline before spawning, reserves 150 ms
for termination/reaping, and gives the child the same cutoff if the parent
stops unexpectedly. The loopback server exercised EHLO, envelope, DATA, and
the final reply. Windows reported 4.859 s and 4.843 s at the aggregate deadline
and 3.312 s for a lost final reply. Unprivileged Linux reproduced deadlines
around 4.85 s and the independently enforced child cutoff. The handler observed
socket closure, and the launcher reaped the process. This is measured behavior
on a non-real-time operating system.

The populated benchmark used a single real Celery solo consumer and Redis,
isolated PostgreSQL and Qdrant, deterministic local embeddings, a synthetic
clinical approval, and a loopback SMTP peer that held the final response after
DATA. Every domain task below was sent while the support attempt was pending.
Wait is producer submission to task start. Work is task start to finish.

| Task | Wait (s) | Work (s) | Persisted result |
|---|---:|---:|---|
| Support | 0.047 | 4.906 | Uncertain, aggregate deadline after DATA |
| Indexing, first article | 4.922 | 0.140 | Indexed with vector profile |
| Indexing, second article | 5.062 | 0.078 | Indexed with vector profile |
| Article deduplication | 5.140 | 0.094 | Completed comparison and stored candidate |
| Notifications | 5.219 | 0.125 | Published synthetic case notification |
| Clinical report | 5.360 | 0.140 | Available Word report on disk |
| T26 export | 5.500 | 1.141 | Published versioned artifact on disk |

These figures describe one local workload. The shared-worker run plus deadline
and ticket regressions returned 22 passes. A separate opt-in Linux run exercised
the real Mailpit crash and CLI paths, deadline and OpenAPI. There is no new
deployed worker and no service-level guarantee.

### Final critical checks

The PostgreSQL regression races two roles and an explicit recovery for one
remaining slot. Exactly one operation wins; replay preserves its receipt at
capacity. The ASGI cap test sends chunks without Content-Length and asserts
that input stops being consumed after the cap. The existing validation tests
check header injection and rejected content redaction. T27 audit and
notification assertions check the internal event, live and export projections
for both roles, and absence of T25 work. The snapshot test also checks access to
a non-empty previously authorized capture after T27 acquisition and equality
of the event rows in a fresh capture.

Mailpit keeps the same isolated network, no SMTP host publication, and the
fixed synthetic envelope. The Docker Desktop loopback UI limitation remains.
The reviewed runbook stops all senders, checks their absence, searches the
internal Mailpit API by exact Message-ID, and uses the CLI to reconcile or
authorize a targeted recovery. Real Mailpit tests check a positive capture
after a process exit, the raw message and envelope, refusal while a lease is
active, successful reconciliation, refusal to resend a reconciled ticket, and
targeted requeue with unchanged Message-ID when no capture exists. A lease is
not proof that an external operation has stopped.

## Publication fingerprints

Working-tree material relative to HEAD: 20 additions, 24 modifications, 1 deletions. The verification report is included in the addition count.
Tracked Git patch SHA-256: 2c50202da8ec4674d03bc5babe9dc225d37541514e840029c98fbddaac3fe6b2
Tracked bytes were produced by git diff --binary --full-index --no-ext-diff --no-renames --no-color HEAD --, without PowerShell output transcoding.
The table hashes raw file bytes. The verification report excludes its own digest to avoid self-reference; its final SHA-256 is recorded in the handoff.

| Added file | SHA-256 |
|---|---|
| backend/app/recover_support_ticket.py | 1b41ef952b6b6d8971b55fe516334bd39c8f755ac8d77cc18e341fc2c8ed9097 |
| backend/app/support_queue.py | 1cef8f9308705362e59b787db908a6b9e3dd2d68953e3338d0e1ad696afc014d |
| backend/app/support_routes.py | a0724a5100e78e3bf48623d27805e907d42ba0e3d089277e90381226626e5dda |
| backend/app/support_smtp.py | ecce4583c5c0e7491d8434fd18c322777414a74c051696309a1fd74a9b822357 |
| backend/app/support_work.py | 34616ffc99bebacf99b3cb5be108745c2b969157debe1d047ab4c8e27872d17f |
| backend/migrations/versions/0018_support_tickets.py | 1b9fe2cc24f122e0f5743c070116b16fc9fa2ea51333d6d5251677792f95da02 |
| backend/tests/test_support_deadline.py | c9b1d85acb74333bc555ffaaf14c105b9ad862e426ab73fcb7453d7677af41bd |
| backend/tests/test_support_edge.py | 6704f7daf4e62051698cfd9db583b18783824045a928737623c6b0ec752e930b |
| backend/tests/test_support_mailpit.py | 411c8da18e13de26af739c6335e2221cb297b7a95bad43ceb094d9792666c895 |
| backend/tests/test_support_shared_worker.py | f5d1555027f3b532bbd4915305efec528a9380490b864c09daaa50fc4505331f |
| backend/tests/test_support_tickets.py | 486009e4a04410ae33742cdd5a8be615acbe99c1ba2b70ffb77bb68a7c9dfba5 |
| docs/adr/0026-help-support-tickets.md | 0c78b3968d90d4c57284e2502a16d34e5669e08ac6076c6af214b76e3f666ef7 |
| docs/verification/t27-help-desktop.png | e8a23cf0e3149f4dcd4e5a9f885756c4aa95a703eaca9807b58c57cd9e50bee9 |
| docs/verification/t27-help-narrow.png | 52b45e4848fd1057a4aca1d4db8718b2f86f62a12fffa967f6fc4402296b3593 |
| frontend/src/features/help/guideCatalog.ts | 7f4b83aef9c3c8b4418b8e0583d1a45dcae7a94294719a126e0702fac967ffab |
| frontend/src/features/help/Help.module.css | 2c1679e3a5a106012ba71f0e727a2e78eb33128e0cade8d600a1b4d1aa8024fe |
| frontend/src/features/help/useSupportRequest.ts | 4a36e1c4eec05ba39d56f959905c424264e53635ebbff91d8e74804fc8aa5840 |
| frontend/src/lib/supportTicket.test.ts | 72f86e1488e53feb6b5b856956d392edbecd7c2ff2705111deb2a94a8a50da9c |
| frontend/src/lib/supportTicket.ts | 3b394bc7f00eb4266864b2047848d1abc661567ecbcf245f3457300703d48c46 |

### Definitive test and cleanup results

- The complete Windows run after the SMTP application fix finished with **644
  passed, 8 skipped, zero failures** in 439.10 seconds. It used real isolated
  PostgreSQL, Redis and Qdrant and included the dedicated T26 upgrade and
  Activity worker opt-ins. The skips cover three POSIX cases, two Edge cases,
  two real Mailpit cases and the populated shared-worker opt-in.
- The final support API, historical snapshot, and OpenAPI focused run had
  **19 passes**. Edge had **2 passes**. The Linux opt-in run had **7 passes**
  including both real Mailpit process exits and CLI recovery, the independent
  watchdog, and OpenAPI. POSIX evidence from the initial implementation is
  recorded above. The frontend passed **67 Vitest tests**, lint, format, type
  check and build. Results overlap and are not added together.
- Ruff, Ruff format, Compose validation with and without the Mailpit profile,
  byte-identical type regeneration and git diff --check passed. The added-file
  list and tracked patch were checked for local configuration, temporary
  artifacts and common credential patterns. Only synthetic screenshots and
  test inputs are present in the added evidence.
- The isolated project, benchmark Qdrant, browser and Linux runners, review
  images, project volumes and networks, and local temporary test directories
  were removed. Final Docker queries found no review containers, volumes or
  networks. No SMTP external delivery or Azure calls were made.
- Publication still requires user approval. The review does not certify Figma
  live, the Mailpit browser UI on Windows, production timing, or broader PV
  ratification.

## PR #28 local follow-up

Scope starts at 90758222e08d8ead9d7c3fa8f4474c92ee728528. Publication
fingerprints above describe that commit and its pre-publication material.

| Review topic | Classification | Evidence and correction |
|---|---|---|
| Uncertain HTTP result | Confirmed UI defect | The previous hook cleared the uncertain attempt before a retry response. A 429 or explicit support-disabled 503 left the warning cleared. A generic 503 or repeated network failure could restore it. The hook now retains the original attempt and warning through the retry and clears them after a receipt or explicit new-request action. In this state, ordinary form submission cannot authorize another request. The two buttons distinguish retrying the original unedited payload from sending the edited form as a new request. |
| Fixed Mailpit IP | Confirmed topology assumption and potential misrouting risk | Docker rejected allocating the /28 while a separate synthetic network reserved it. With only that alternative network attached, a probe to the fixed IP reached its synthetic peer. Only the greeting was read. The approved dual-homed topology reached Mailpit from the connected support-mail subnet. The isolated endpoint went away when Mailpit stopped. No transport change was made. |
| Guide wording | Confirmed precision defects | Case lists and the operative detail lookup use clinical_visible or an equivalent exclusion rule. Excluded records persist internally, and authorized historical views can expose minimized facts. The T24 confirmation takes the current edit payload and saves it within the approval transaction. A separate Save draft action is optional. Only the expanded guide text changed. |
| ADR whitespace | Confirmed formatting defect | Removed the extra empty line at EOF. |

Docker Compose for the example environment excludes Mailpit from the service
list unless the support-mail profile is selected. The worker declares both
default and support-mail networks in either mode, and its support flag defaults
to false. Starting only PostgreSQL did not create Mailpit or the internal
network. If support is manually enabled and configured without Mailpit, the
backend can still record requests and the worker handles bounded connection
failures. A probe on the internal network had no SMTP peer after Mailpit stopped.
The active Mailpit container was attached only to the internal /28 and published
no SMTP port. It accepted the configured synthetic recipient and rejected
another synthetic recipient with SMTP 550. No DATA was issued. The Windows
route inspection showed no overlapping non-default IPv4 prefix at the time of
the test. This is a point-in-time check and does not cover future VPN routes or
Docker Desktop VM changes.

The numeric address and fixed envelope constrain destination selection but are
not peer authentication. The current solution is suitable for the approved DEV
topology when its network and IPAM preconditions are enforced. For broader
operation, options for separate approval include an enforced worker route and
interface check or authenticated TLS peer verification within the same SMTP
deadline. DNS substitution or broader bindings were not introduced. The
Docker Desktop loopback UI limitation remains.

Validated on a built frontend in Edge against the isolated PostgreSQL-backed
API. Two retry cases commit the original request, simulate a lost response,
then inject a delayed 429, support-disabled and generic 503 responses, and a
network failure. Each retry retains the same key and payload despite edits.
Implicit form submits create no additional request. The final actions prove a
replayed receipt and a deliberate new key and edited payload, respectively.
The two existing late-response/change-role cases passed in both directions.
The database held five tickets across these four cases, exactly the intended
commits. The approved screenshots, initial content and collapsed guide
structure, titles, summaries and order remain unchanged.

Checks passed: 4 Edge regressions, 67 Vitest, ESLint, Prettier, typecheck,
production build and byte-identical generated contracts. Ruff and Ruff format
passed. Four focused backend checks covered direct clinical approval, excluded
case detail, duplicate history, and OpenAPI. No backend runtime code or API
contract changed, so the complete backend suite was not repeated.

### Follow-up approval and CI evidence

Support is disabled by default. The fixed subnet 172.30.27.0/28 has provisional
approval for isolated DEV with synthetic data only. Real data and activation
outside the authorized DEV scope are excluded. The fixed IP and synthetic
recipient do not authenticate the SMTP server. Before enabling support, check
Docker IPAM and VPN/host/VM routes for subnet overlaps, verify the worker's
connected route to 172.30.27.2 and its membership on the intended internal
support-mail network, and confirm the operational identity of the Mailpit
container. Check the Compose project and service, pinned image, static address,
internal-only attachment and readiness. Keep support disabled on any mismatch.
The alternate-peer risk is recorded in the technical backlog in PROGRESS.md.

The initial PR #28 [GitHub Actions CI run 48256280543](https://github.com/LorenzoFormentin/pv-literature-monitoring/actions/runs/48256280543)
for commit 90758222e08d8ead9d7c3fa8f4474c92ee728528 was independently checked.
All four jobs succeeded. Backend reported 596 passed, zero failures and 57
skips. The backend job set TEST_SUPPORT_MAILPIT=1 and reported two passes in
tests/test_support_mailpit.py. This is separate evidence from the earlier
local runs and from the CI run triggered by publishing the follow-up. The
follow-up changes no backend runtime behavior or public contract. Its local
results remain four Edge regressions with real APIs, 67 Vitest, four focused
backend checks and passing static checks.
