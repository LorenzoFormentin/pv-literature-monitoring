# ADR 0026 — DEV Help and technical support

Status: approved for local implementation. Functional, privacy and operational decisions await PV-team ratification.

| Decision | DEV implementation |
|---|---|
| Guide format | Five static TypeScript guides, in the order and wording of design export 14. The rows expand inline. |
| Clinical behavior | Guide text follows current duplicate and synthetic clinical approval controls for both demo roles. The criteria workflow is visibly unavailable when expanded. |
| Ticket form | Subject, Page and Description. Both demo roles may submit. Settings is available as a category to Super admin. Confirmation is an ID and acquisition receipt. |
| Durable delivery | One PostgreSQL table and the existing Celery/Beat worker at concurrency 1. Redis contains wakeups. Each poll claims at most one mail attempt. |
| SMTP outcomes | Bounded attempts and retries for known safe failures. Uncertain outcomes require reconciliation or explicit authorized resend. |
| Recipients and privacy | Fixed synthetic addresses. Isolated DEV Mailpit. Access and retention require team ratification. |
| Audit and visibility | T05 records minimized events in the same transactions as state changes. T27 events stay out of T25 and T26. The T26 API action catalogue, projection, schemas and renderer keep their existing contract. |
| Operational limits | Default disabled. 16 KiB HTTP cap, five new tickets per role per ten minutes and 20 active tickets globally, configurable. |

POST /support-tickets requires the demo session and same-origin JSON plus a canonical UUID Idempotency-Key. The server validates Subject (120 characters, single line), Page (enumerated and role-scoped) and Description (2,000 characters, multiline plain text). It responds with 202, the ticket ID, UTC acquisition time and the state recorded after commit. Replay returns that receipt regardless of current delivery state. A different payload under the same role and key returns 409. T27 exposes no read endpoints.

Migration 0018 adds support_tickets and protects acquired rows from downgrade. The table stores the text fields, role and timestamps, idempotency key and canonical digest, transmission state, attempt count, schedule, lease/token, stable Message-ID, acceptance timestamp and controlled diagnostic. A PostgreSQL advisory transaction lock serializes new admissions and recovery capacity checks. Row locks and attempt tokens protect claim and finalization. Mail transport happens outside the PostgreSQL transaction.

Pending and sending occupy queue slots. The worker commits the attempt before SMTP. Expired claims lead to uncertain. Explicit transient rejection or a known failure before DATA permits up to three attempts with bounded backoff and jitter. A lost final response, DATA interruption, process deadline or positive SMTP reply followed by a failed commit requires conservative reconciliation. The stable Message-ID correlates attempts. It provides no deduplication guarantee.

The bounded child process uses the numeric Mailpit endpoint on the isolated Compose network, fixed envelope addresses and standard-library SMTP. It receives the message over standard input, with fixed diagnostic codes as output. A monotonic five-second budget starts before subprocess creation and reserves 150 ms for termination and reaping. A watchdog inside the child enforces the same deadline if the parent exits. Timing is subject to OS scheduling. The transport uses no DNS lookup for the destination and Celery independently limits task duration.

The numeric IP and synthetic envelope recipient do not authenticate the SMTP
server. A different peer can answer at that address if the worker runs with
the wrong network or route. Before enabling support, check the reserved
172.30.27.0/28 subnet for Docker and VPN overlaps, verify the connected route
to 172.30.27.2 and confirm worker membership on the project's internal
support-mail network. Confirm the peer's operational identity through Docker
inspection of the expected project, Mailpit service, pinned image, address
and internal-only network membership, then check local readiness. Support is
disabled by default. The fixed subnet is accepted provisionally only for
isolated DEV with synthetic data. Real data and activation outside that
authorized DEV scope are excluded. Keep support disabled if any check fails.
The alternate-peer risk is tracked under Technical backlog in PROGRESS.md.

## Guide maintenance

Review the TypeScript catalog alongside changes to case details, duplicate review, clinical review and versioned Activity exports. The criteria row retains its design title and states that the workflow is unavailable. These guides describe a prototype. Settings visibility is applied to the support form separately from clinical eligibility. Keep the two panes, responsive stacking and existing Help navigation. Additional visual states are reserved for guide disclosure and form feedback.
