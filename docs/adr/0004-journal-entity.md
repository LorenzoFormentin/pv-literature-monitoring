# ADR 0004 – Journal as an entity

- Status: accepted
- Date: 2026-12-03
- Changes: plan v1.2, section 7.1

## Decision

`journals` (id, name) replaces the free-text `articles.journal`; the adverse events list can be grouped by journal.
An article has at most one journal (optional: it may be impossible to determine) and 0..n cases. Journals are
independent from sources: one website can host several journals. Names are unique ignoring case and extra whitespace.

## Limits

Real variants of a name (abbreviated and full title) stay separate. Add ISSN or aliases once the pilot sources show
what they expose. Journals are not seeded.
