# ADR 0024 — In-app notifications

Status: requester-approved DEV prototype. Functional ratification by the PV team is pending.
Implementation and verification status are tracked in [T25 verification](../T25_VERIFICATION.md).

## Persistence and activation

Domain writers add a PostgreSQL work row in the same commit as the mutation.
Independent rows preserve later mutations even while a worker is processing an earlier row.
The worker locks ready work and commits observations, publication, role deliveries and work
completion together. Stable domain keys deduplicate facts and delivery keys deduplicate roles.
Redis and Beat wake the existing single worker. PostgreSQL retains the work across broker failures.

The deployment applies migration 0016 and runs the silent baseline with all previous and new
domain writers stopped. The baseline uses committed, bounded batches, persists its cursor and
sets an explicit activation marker. A restart can continue a failed baseline. Once activated,
the command is a no-op. Existing cases, pairs, artifacts and audit rows are preserved.

## Eligibility

Reconciliation reads the shared T23 projection after acquiring a T25-only transaction lock for
the case. Domain mutations do not acquire this lock. The old clearance event keeps its existing
meaning. Each indirect mutation can leave an independent work row, including when neither
transaction observes the final clearance. The repair scan advances by primary key in bounded
batches and persists its position. A state change that persists is observable after service
recovery. Complete cycles between observations can be coalesced.

The first observed availability of a new case and subsequent observed returns use different
keys. Only open cases can return. An observation does not identify a sole causal decision,
authorize a clinical act or reconstruct historical T23 transitions.

Point facts retain the pair or artifact identity. T21, T22 and Word work keeps the
triggering audit reference. The T22 fact also keeps its first evidence reference.
Search closure is scoped to the enrolled run and reads the recorded consultation
facts for selected sources. A selected source without a recorded consultation is
unknown. Disabled and otherwise unselected sources are outside the run aggregate.
The administrative failure is suppressed only when the classified cause is source
access and the summary accounts for every selected source.

## Evolution

Supported categories and recipient rules are localized in versioned policy code. Poll cadence
and limits are technical configuration. Individual recipients need identity and an additive
schema change. Retention and historical access require a separate policy. Exact capture of
transient eligibility fronts requires a different concurrency contract.

## Inbox and audit

Each delivery has its own role-scoped `read_at`. An operator's read applies to
all sessions of the same role. The API signs cursors with their filter and role
and signs the exact IDs returned by each observed page. A collective request
submits observations for the loaded pages in the current view. A newly committed
row is unaffected, including one with an older ID. The view permits up to 100
pages and keeps the collective action available at that limit. Refresh replaces
the first page's token. Changing the filter or closing the panel resets the
loaded scope.

Ordinary polling refreshes the count and first page. Older pages are labeled
with their last-load status while the first page has the same IDs and cursor.
A change to that boundary drops those pages and offers paging from the new
boundary. Users can also reload from the first page. Current case, duplicate
and report authorization gates the destination.

Links can navigate while another read is running. Distinct actions are
serialized per session, with up to 20 waiting reads. A network failure or a
full queue produces visible feedback. Role change and logout abort active
browser requests and clear queued actions. Reads already committed by the
server retain their effect.

`notification.read` records a single effective transition. `notification.read_all`
records a collective transition with its command reference and only the
notification IDs actually changed, scoped by the recorded role. The audit and
read share one commit. Poll and replay do not add events. These events identify
a shared role. T26 retains a separate access and export contract.

The export's activity footer is present and disabled. The dropdown uses
`Mark loaded as read` to make the scope explicit and identifies read state in
text as well as the bell indicator. Account preference controls stay disabled.
