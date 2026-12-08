# ADR 0022 – Duplicate review and clinical routing

Status: prototype decisions approved by the requester, subject to functional team ratification.

## Decisions

1. **One queue, two pair types.** PostgreSQL projects T21 and T22 with UNION ALL. Level and
   candidate ID identify the pair. Order by detection time descending, with unknown dates last
   and a stable level and ID tie break. T21 records times on new candidates and evidence.
   Historical dates use detection audit when available.
2. **Evidence and decisions have independent lifecycles.** T21 displays exact criteria and semantic
   cosine separately. T22 shows the weighted score, parameters, contributions, gaps, discordance,
   coverage and the explanation tied to the selected evidence. The side-by-side records show current
   fields. Historical values are available only when recorded. Compatibility is bounded by the
   indicated scope, such as a recorded index profile or exact rule. It establishes no new algorithmic
   outcome. Record-level job coverage is distinct from a pair-specific match or negative outcome.
3. **Manual exclusion for clinical confirmations.** The operator selects one eligible case, with
   the other retained. No default derives from ID, creation date, origin or score. One transaction
   leaves both cases and their originals, fields, vectors, drafts and evidence intact and changes the
   eligible selected case to excluded_duplicate. The decision records the previous status and type.
   Approved cases cannot be excluded. If neither endpoint can be excluded, confirmation conflicts.
   A retained reference under an existing confirmation is protected from a competing exclusion.
   Article confirmation records a decision on the pair of publications.
4. **Clinical eligibility is derived.** The predicates in app/duplicate_rules.py are shared by all
   case views, direct operative detail and the Dashboard. The hybrid responsibility rule below
   assigns pending reviews independently of comparison origin. Origin grants no precedence in
   the exclusion choice. Dismissal resolves one pair and preserves the
   actual state, including in_progress or approved. Once all pertinent blocking candidates have
   been resolved, the eligible case returns to the operative views. Excluded duplicates stay out.
5. **Residual pairs.** A pending pair with a clinically excluded endpoint is technically
   unavailable. It retains its evidence and history. A corresponding pause obligation resolves
   as endpoint_excluded with separate audit. No synthetic human decision, transitive equivalence,
   merge, transfer or cascade. Reconnecting these pairs is a team decision.
6. **Append-only decisions.** One decision per pair and review cycle. Store the role, request
   provenance, idempotency key and payload hash, review and rule versions, evidence manifest and
   justification (trimmed, maximum 2,000 characters). Replay returns the original decision.
   Concurrent evidence and review writers share the candidate or case lock. Case locks are
   acquired in ascending ID order. Keep exclusion, decision, audit and resume work atomic.
   The audit references the original motivation without a second copy of the free text.
   The manifest records what was presented or selected. Actual reading is outside its guarantees.
7. **Fixed cutoff.** At the end of article processing, including exits after T21, a single SQL
   statement captures pending article and case pairs and the cutoff. Late means recorded detection
   after the origin article cutoff for the provenance run or after that run closed. The label
   requires recorded dates. The single DEV worker usually compares newly extracted cases in a
   later task. New pairs may affect clinical eligibility independently of the checkpoint.
8. **Durable pause and resume.** Use the existing article thread, persist the generation and one
   obligation per admitted pair, and interrupt with identifiers only. A complete generation may
   resume even when the originating run has closed. Async comparisons and explanations continue.
   New pairs leave the fixed obligations intact. Post-decision evidence raises a signal without
   auto-opening a cycle, and late LLM text remains attached to its evidence.
9. **Checkpoint execution ownership.** Register the PID and start time of the PostgreSQL
   checkpointer connection for an article before any entry. The advisory transaction lock ends
   with registration. No DB lock is held during external work. A second checkpointer cannot enter
   the same thread while that session exists. After session loss a stale worker cannot write
   checkpoints through its closed connection. Existing pre-interrupt external effects retain their
   replay contracts. FIFO run closure still requires the supported single Celery worker.
10. **Recoverable resume.** PostgreSQL holds the work and Redis transports periodic polling tasks.
    Decision commits do not publish to Redis. Check the generation, checkpoint, expected
    interrupt and every obligation, then resume outside the transaction. A generation marker in
    the checkpoint disambiguates a completed resume from a missing finalization. Record bounded
    retries and diagnostic outcomes. Delivery is at least once.
11. **Design and history.** The operational list only shows pending pairs. Confirmed and dismissed
    history is available by typed authorized detail or decision references for T26. Add level,
    timestamp, evidence provenance, late status and explicit exclusion to the available Figma
    exports. The export design's three tabs and High/Medium/Low labels give way to the approved
    pending-only queue and separate measured metrics. The live design still needs review.
    The Dashboard counts candidate pairs and distinct blocked or excluded cases separately.

## Changes requiring team decisions

| Change | Implementation boundary |
|---|---|
| Choose the newest case automatically or change eligibility | Local rule, API affordances and version in duplicate_rules.py and duplicate_decisions.py. Preserve existing decisions. |
| Two approved cases, approved follow-up, or integrating information | New clinical contract and authorization. Integrating information needs its own provenance design. |
| Change residual pairs or publication confirmations | Queue and eligibility predicates, decision service, obligation resolution and tests. Publication-wide exclusion needs a separate state and propagation design. |
| Async grace period | Add a persisted deadline and scheduling state at the admission boundary. |
| Reopen or correct a decision | The schema supports additional append-only cycles. Approve trigger, authorization, workflow and history before enabling. |
| Approve with incomplete comparison | Functional T24 decision. Verify pending-pair and case state in the same clinical write as approval. |
| Persist a negative outcome for an explicitly reevaluated pair | Additive schema and a writer with input versions, policy, coverage and a distinction between negative and unevaluated. |
| Change weights, thresholds, coverage or providers | Calibrate and release T21/T22 policies. A new vector space or preprocessing can require controlled reindexing. |
| Identify a person or change historical access and retention | Authentication and authorization changes, retention policy, and potentially additive schema. The demo records a role. |
| Multiple workers or a different checkpoint store | Revisit FIFO search completion, connection ownership, recovery and fencing together. |

## Integration and migration

- T24 must lock and recheck the case under the same protocol as the T22 writer and T23 decisions.
  An edit and reschedule commit together. Changes to the vector summary or preprocessing require
  reindexing. Structured signals or provenance can reuse the vector. Preserve explicit operator blanks,
  approvals, drafts and historical evidence, and supersede clinical work in flight when necessary.
  Include the authoritative clinical revision in the review version when edit operations are added,
  even if a changed input renders identically in a comparison column.
- T25 can consume typed pair, evidence, decision, transition and resume event references.
  T26 can read the referenced decision, justification, manifest and transition with approved access.
- Migration 0014 adds decision history, obligations, job and coordination tables without altering
  library-owned checkpoints. Its downgrade refuses review history. Test the metadata with the
  application-owned table filter documented for T22.
- Earlier operational points in PROGRESS remain open, including Qdrant late writes, Azure,
  pilot sources, case units and fields, calibration, retention, macOS/arm64 and the full DEV stack.

## Verification

- After the critical review on Windows, 427 backend tests passed using PostgreSQL 17 and Qdrant 1.20.3 in an isolated
  project, with zero failures and zero skips. Fixtures used synthetic records, FakeEmbeddings,
  simulated LLM output and the real PostgreSQL checkpointer. The migration tests cover an
  empty install, preservation of T21/T22 history through 0014, and the downgrade guard.
- Ruff, format checks, Git whitespace checks, Compose configuration, OpenAPI matching,
  frontend lint, typecheck, build and all 53 Vitest tests passed.
- Application ORM metadata matches the migrations. Standalone Alembic check returned 1
  for the existing LangGraph-owned checkpoint tables and indexes outside that metadata.
- Edge with the isolated API exercised both roles, typed routes, explicit exclusion, approval
  protection, dismissal, keyboard focus, narrow comparison, Dashboard and conflict draft recovery.
  A delayed-response check also covered peer-only filtering and removal of the preceding results.
- With the test Redis and worker stopped, the API committed a synthetic decision. Restarting
  PostgreSQL, Redis and Celery led to resume on the original checkpoint through periodic polling.

## Critical review before publication

- A committed cutoff closes admission for the originating run even when the checkpoint did not
  persist the return value of the preparation node. Replaying a clear or completed cutoff
  preserves cohort membership. A finished pause ignores a second finalization.
- Orphan recovery compares the scanned run, backend PID and backend start with the row under the
  registration lock. It cannot consume a newer orphan registration. The lock ends at commit.
  Exceptions preserve the registration for recovery when the owning checkpoint session closes.
  Hard timeout and connection loss end its protection when PostgreSQL observes session loss.
  An old process can still complete an external call or an application transaction through a
  separate connection. Strong fencing of those effects would need a separate design.
- Verify text before writing it to PostgreSQL. Null characters and unpaired Unicode surrogates
  in a justification are invalid. The browser prevents a second submission while the first
  is running, keeps the request inputs stable, and shows loading when a new filter replaces
  the list. API idempotency remains authoritative. Duplicate search checks substance and
  reported term on both clinical endpoints using existence predicates, so a pair matching
  both endpoints still appears once.
- Direct pair history remains available to both demo roles by known typed pair ID. Operational
  case routes and aggregates enforce clinical visibility. T26 still needs its own publication,
  retention and authentication contract. T21 retains prior values per key through its supported
  append-only merge and detection audit. The decision manifest records IDs, not a reconstruction
  of historical clinical field values.
- A residual pair becoming unavailable may remove the last operational impediment while
  evidence coverage is incomplete. T24 needs an explicit rule for approval under incomplete
  coverage. Also, concurrent exclusions of different peers can clear the final two residual
  impediments of a third case without either transaction observing the final visibility edge.
  The operative projection is correct after both commits. Before T25 uses clearance audit
  as a notification source, choose between reconciling eligibility from the committed
  projection and serializing all cases indirectly affected by a transition.

### Publication checks

- After A is excluded in favor of B, B is absent from the exclusion options for B–C
  because the earlier confirmation retains B. For a current review, selecting B returns
  HTTP 409 with case_not_eligible. A review predating that change can return review_stale.
  The UI disables selection of B. The operator can dismiss B–C or exclude C if C is eligible.
  The shared-case concurrency test covers incompatible confirmations across these two pairs.
- A residual obligation may resolve as endpoint_excluded. C can become visible in the
  clinical queue when that removes its last impediment, independently of algorithmic coverage.
  Each decision, exclusion and pause recheck remains transactional. The possible missing
  clearance event for an indirectly affected case does not drive lists, counters or resume.
  T26 must not treat a missing clearance event as evidence that the case stayed blocked.
  Before using it in T25, prioritize a persistent reconciliation of the committed eligibility.
- Typed history endpoints currently permit direct consultation by both demo roles when
  the pair ID is known. Historical records expose no clinical approval, edit or reactivation.
  A historical pair without an applicable review rejects a new decision. Activity log-only
  navigation and its final access policy remain a T26 decision.

### Earlier follow-up on PR 24

- The first comparison that inserts a canonical pair sets its origin. Reverse matches can add
  evidence without changing the origin. Under V1, with A–B dismissed and A–C pending from C,
  C remained blocked and A became visible if it had no other impediment. The behavior also
  applied to an open draft and to same-run and cross-run pairs. Reversing the first write
  could reverse the blocked case. An approved origin was an exception that shifted the check
  to its open peer.
  Detection provenance is not a reliable clinical ownership signal. Before replacing the
  provisional rule, choose between an explicit review-subject assignment at intake or an
  operator-assigned subject. Blocking both open endpoints avoids replay-order dependence but
  could hide historical open records. A timestamp or job order is insufficient on its own.
- For weighted T22 evidence, matching vector profiles and observed statuses now leave the
  outcome unknown. A known mismatch in those checked attributes still reports changed.
  Structured inputs, provenance, catalog and policy are outside that verification. T24 must
  reschedule changes to scoring inputs even when the indexed summary stays unchanged.
- New decisions snapshot T21 evidence as served and snapshot the cited explanation text,
  timestamp and prompt version. The review version includes T21 evidence content. A merge of
  T21 evidence adds new keys while preserving original values through the normal writer.
  Explanation references must belong to selected evidence and be available at submission.
  This records server-side availability and the client's claimed selection, not actual reading.
  Earlier decisions retain their original manifest format.
- A failed pause remains active for the article. Decisions can still commit while it is failed.
  After the cause is resolved, the operator can requeue the same generation through
  `python -m app.requeue_duplicate_pause <pause_id>`. The command refuses an incompatible
  checkpoint and a live owner. The normal worker reconciles a compatible checkpoint, including
  a consumed but unfinalized resume. Neither automatic retries nor the command edit the cutoff.
- The concurrent clearance-event limitation remains open for T25. Clinical projections use
  committed state, and pause rechecks reference durable obligations and decisions directly.
- The follow-up passed 438 backend tests on fresh PostgreSQL 17 and Qdrant 1.20.3,
  53 frontend tests, and an isolated Edge check of the T22 compatibility message and
  explanation manifest. Real checkpointer regressions cover refusal of an incompatible
  checkpoint and recovery of a consumed, unfinalized pause after attempts are exhausted.

### Hybrid clinical review responsibility (prototype)

The requester approved this rule for the prototype. Functional team ratification is pending.
V1 used the first T22 writer's origin, so the order of comparisons could change case visibility.
V2 retains origin as evidence provenance.

- Use the run recorded by exactly one agent `case.created` audit event for each case. Extraction
  emits this event in the case creation transaction. A rerun of an existing article, comparison,
  vector refresh, or reverse positive result cannot replace that provenance. Article discovery
  can predate case extraction and does not establish when the case entered review.
- For two open cases, a run is historical relative to the other when it is different and
  finished at or before the other's start, with no contradictory ordering. Block the case from
  the later creation run. An open historical peer can still be blocked by other pending pairs.
  Two cases from the same creation run both wait. Missing, competing or overlapping provenance
  also makes both open cases wait. Neither IDs, detection times nor T22 job order break ties.
- An open case paired with an approved case waits alone. Two approved cases remain approved
  and visible as a conflict in Duplicates. Existing excluded-endpoint and retained-reference
  protections remain in force. Operational responsibility does not select the excluded record.
- Derive the assignment from existing immutable creation events, run intervals and the current
  clinical state. No migration or backfill is required. The same SQL predicates drive direct
  detail, lists, aggregates and Dashboard counts. The typed detail returns zero, one or two
  blocked case IDs with a reason, rule version and creation-run references. Decisions snapshot
  that assignment with the existing atomic transition and audit. Subsequent clinical status
  changes can change the live projection and must retain their own clinical audit.
- Evidence writers retain their existing case locks and cannot reassign responsibility by
  enriching a candidate. Exclusion rechecks both endpoints of residual pairs for visibility.
  The concurrent clearance-event limitation remains open for T25. T26 should use the versioned
  decision data and committed projection. T24 must verify clinical status and blockers in its
  approval transaction. It still needs a decision on sufficient comparison coverage.
- Late candidates use the same rule and preserve drafts, approvals and completed threads.
  LangGraph's fixed cohort continues to use pending pairs and technical obligation resolution.
  The operational assignment does not expand or replace the cohort.

Blocking both open cases, blocking only the newer case, or redefining historical provenance
would change the SQL rule and its tests locally. Operator assignment would need an additive
persisted assignment and an audited API action. Different treatment of late candidates is
a local projection change if it uses existing data. A waiting window that changes admission
would require an explicit scheduling state and corresponding recovery design.

Verification covered both first-writer directions and reverse evidence enrichment, causally
separate creation and comparison runs, multi-pair dismissal, dual responsibility, residual
clearance independent of origin, and concurrent T22 indexing and detection. The complete
isolated suite passed 438 backend and 53 frontend tests. Edge with the real API verified the
pending queue, historical versus new responsibility, same-run comparison, dismissal, direct
clinical access and the difference between pair and case counts.

### Change map

| Possible team request | Implementation and regression boundary |
|---|---|
| Exclude the newest case automatically | Policy change in duplicate_decisions.decide and duplicate_rules.exclusion_options, with an explicit freshness definition. Update review versions, API contract, DecisionPanel and confirmation tests. |
| Change which record is retained | Local rule change in exclusion_options and decide, plus manifest and concurrency tests. Moving historical references requires an additive correction model and a new authorization contract. |
| Allow an exception for an approved case | Clinical policy and transition model change in exclusion_options, decide, audit and T24 approval history. Add tests for two approved cases and preservation of earlier approval. |
| Change waiting for multiple candidates | Adjust clinical_blocked for clinical visibility and prepare_pause or resolve_obligations for the graph. Those conditions are independent. Verify case aggregates and shared obligations. |
| Change visibility of excluded records | Use clinical_visible in the common case query and operative case_detail loader. Set separate history access in duplicate_routes for T26. Exercise journal, article, event, count and direct URLs. |
| Change residual treatment | Update case_pending, duplicate_detail.view, wake_pauses and resolve_obligations together. If residual state must persist independently of current case status, add a versioned resolution record. |
| Add an asynchronous review window | Persist a scheduling deadline or separate admission state in DuplicatePause, and coordinate prepare_pause, graph entry, Celery polling and run snapshot counts. Requires migration and restart tests. |
| Change the cutoff rule | Local admission change in prepare_pause and detected_late if the existing persisted boundary is sufficient. An extensible cohort needs a new concurrency protocol and migration. |
| Reopen a review after new evidence | Introduce a persisted active cycle and version selection across undecided, decide, view, queries and obligations. Preserve existing cycles and test late evidence racing with replay. |
| Correct a recorded decision | Add an authorized append-only correction linked to the earlier decision, with explicit clinical transition and outcome rules. Update historical projections, audit and recovery tests. |
| Follow up an approved case | Define a T24 workflow and schema for additional information. Keep exclusion_options protective until that policy exists. Coordinate input versioning, reindexing or comparison with approval history. |
