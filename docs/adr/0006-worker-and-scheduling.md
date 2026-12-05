# ADR 0006 – Worker and search scheduling

- Status: accepted
- Date: 2026-12-03
- Ticket: T07

## Decisions

- **One `worker` container**, backend image, running Celery with beat inside, concurrency 1, 512m (idle about
  155 MiB). Redis is the broker; there is no result backend: `search_runs` holds the state.
- **One search at a time**, enforced by a partial unique index (migration 0005). This is stricter than plan 6.3
  (no two on the same source); relax it if runs per source are ever needed in parallel.
- **Manual start:** `POST /search-runs` (super admin) commits the run, queues the job and answers 202; 409 while one
  is in progress; 503 if it cannot be queued, and the run is closed as failed.
- **Schedule:** beat checks every hour, and the worker also checks at startup, whether
  `app_settings.search_frequency_days` (default 7) has passed since the last scheduled run that did not fail.
  Manual runs do not reset the interval.
- **Stale runs:** a run still open after one hour is closed as failed at the next check or start request.
- **Audit:** `search_run.started` (operator or system) and `search_run.completed` (system).

## Replaced in T14 (ADR 0013)

The placeholder job, the one hour stale rule and the long transaction below are gone; a run can also end as
`interrupted`, which like `failed` does not count for the schedule.

## Limits

- The job is a placeholder that consults no source; T14 replaces it. It keeps the run row locked and its
  transaction open while it works: T14 should shorten that once the work takes real time. The lock is
  `FOR NO KEY UPDATE`, so other sessions can still insert articles and audit events that reference the run.
- The one hour limit has to be revisited when real searches are measured.
- Beat inside the worker is fine for a single DEV worker only: a second worker would duplicate the checks.
