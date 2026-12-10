# ADR 0003 – Append-only audit trail

- Status: accepted
- Date: 2026-12-03
- Ticket: T05

## Context

The Activity log (T26) must show what happened to each record (a possible adverse case) and what the agent did:
which sources it consulted and why, which articles it selected or discarded and why. Technical logs do not belong in it.

## Decisions

- **One table `audit_events`.** Case events reference the case and its article (composite foreign key, so they
  cannot disagree); article events reference the article. The journal is reached through the article.
- **Two protections.** The application role has SELECT and INSERT only. Triggers block UPDATE, DELETE and TRUNCATE
  for every role, owner included.
- **The database sets `occurred_at`** (trigger), so the application cannot backdate an event.
- **Downgrading migration 0004 is refused** while the table has rows.
- **Internal API only:** `app.audit.record_event(session, event)`. It does not commit: the change and its event
  succeed or fail together. Reading and exporting the log is T26.
- **Closed catalogue.** `Action` and `RULES` in `app/audit.py` define the actions and what each one requires
  (e.g. a rejection needs a reason and the old and new status; a screening needs model and prompt version).
  The column is plain text: adding an action needs no migration.
- `agent_details` (JSON): model, prompt version, input and output hash, duration, outcome.

## Added later

- T14: `article.fetch_failed` (reason required), so a failed download leaves a trace (ADR 0013).
- T16: `article.extracted` and `article.extraction_failed`; the values of the fields are never recorded (ADR 0015).
- T15: `article.screening_failed` (reason and `new_value` required), so a call that did not judge is visible (ADR 0014).
- T28: optional `agent_details.input_tokens` and `.output_tokens` in the events of a model call, so the cost per
  article can be measured. No new action; older events stay valid; the Activity log projection does not read them
  (ADR 0030, ADR 0025).

## Limits

- Events are emitted by the tickets that implement the actions (T06 onwards); nothing writes any yet.
- The rules are enforced in `record_event`; the database enforces actor, role, run and references only.
- The owner role can still drop the triggers: this protects against the application, not a database administrator.
- With the shared demo passphrase an event records the role, not the person (plan 12).
- `scripts/reset.sh` wipes the DEV volumes, audit trail included, after confirmation.
