# ADR 0025 — Activity log and versioned exports

Status: DEV implementation, pending PV ratification.

## Projection

Both demo roles see the operational projection. Administrative and session events are reserved
for Super admin in the registry. Notification reads stay within the recorded recipient role.
Export lifecycle audit is internal. Current clinical visibility governs case references, links,
relations and aggregates. Decided pairs have no direct Activity log destination. Protected text,
diagnostics, session identifiers and raw payloads stay internal. Demo attribution records the role.

Relations identify execution, work context, resource origin, related resources or ambiguous origin.
Case creation is independent of article origin. Decisions and subsequent reports retain their
original audit times. Event time is the database insertion timestamp. Closure counters retain
their original scope. A succeeded run can contain partial errors. Live cursors can miss commits
that become visible after the boundary has passed.

## Requests, capture and authorization

A role-bound idempotency key and canonical command identify a submission. Ordinary requests can
reuse the latest matching version. Explicit refresh allocates another version. Run exports require
a closed run. Interval exports use UTC event time, inclusive at the first midnight and exclusive
at midnight after the last requested date.

The worker materializes the export projection in a bounded PostgreSQL REPEATABLE READ transaction.
Schema, role, projection version, ordering and authorized rows persist in the immutable snapshot.
Word and JSON for the same run version use that snapshot. Interval exports generate Word only.
Replay and physical artifact recovery reuse the snapshot. Migration 0017 preserves existing data.

Status, version listing, reuse and download re-evaluate access. The service denies access if the
projection version, captured authorized rows or run summary cannot be matched. This conservative
rule can require a new capture after harmless changes to current observations. A future policy
could distinguish obsolete observations from current disclosures with finer field checks.

## Rendering and operations

The single Celery worker polls PostgreSQL through Beat. Durable claims use a token and bounded
lease. Each format has its own lifecycle, renderer version and physical artifact version. Writes
use an attempt-isolated temporary file and rename. A crash before SQL commit can leave an orphan.
Recovery replaces only the selected artifact, or retries a failed capture with no snapshot.

Exact-version downloads verify current authorization, path, regular-file status, size and SHA-256.
After buffering, a fresh database view revalidates the projection and exact artifact metadata.
The audit commits before buffered bytes are served. Transfer completion remains unknown. T24 report
links use the existing report route. The T25 footer navigates without a read action.

Initial configurable DEV budgets are 31 civil days, 2,000 rows, 2,000,000 snapshot bytes, 10 seconds
per capture and 8 pending exports per role across capture and rendering. Physical artifacts
have a 16 MiB ceiling. Capture
and artifact jobs have three attempts. Retention and deletion require approved policy. Copies
already downloaded remain outside application control.
