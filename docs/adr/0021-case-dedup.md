# ADR 0021 - Case duplicate detection and explanations

- Ticket T22, DEV implementation.
- Context. Plan sections 6, 7, 8.2, 10 and 11. T20 supplies indexing (ADR 0019).
  T21 supplies the exact read and retry contracts (ADR 0020).

## Decisions

1. **Compare after indexing.** Case extraction commits fields, indexing work and comparison work
   together. A confirmed case vector commits its profile and makes the comparison claimable.
   The case profile records model, space, dimensions, preprocessing, input digest and point
   revision. It uses the unchanged four-field T20 summary. The worker verifies the source
   and peer profiles, the active space, the summary digest and Qdrant point revisions.
   An index revision confirmed after another commit can see the earlier case, including two
   cases extracted from one article. A recovered or refreshed vector opens its own comparison.
   A completed peer dependency also reopens comparisons that were waiting on that peer,
   even when the peer finishes before the comparison records its pending dependencies.
   Older completions without verified profiles require controlled requeue. A fresh installation
   does not scan all historical pairs.
2. **Filter on a PostgreSQL snapshot.** Eligible statuses are to_be_reviewed, in_progress and
   approved. A catalog of monitored substances, brands and synonyms produces resolved,
   ambiguous, missing or uninterpretable inputs. Version the effective catalog by fingerprint.
   Only resolved canonical sets can contribute positive substance evidence. Match structured
   lists or complete catalog entries. An unrecognized combined string remains unclassified
   pending approved clinical splitting rules. The primary policy includes an overlap or at
   least one uncertain side. The extended policy includes disjoint resolved sets as well.
   Use the included PostgreSQL IDs as the substance-filtered allowlist in exact Qdrant queries,
   so stale point metadata cannot hide an eligible result. Query bounded batches with the
   full batch result limit. Ignore quantization and validate each score and revision.
   Keep included/excluded counts and fingerprints of the ordered populations. The source
   cannot match itself. Sharing an article, source or run has no score contribution.
3. **Score deterministically.** Canonical inputs use the operator value when set. An explicit
   blank masks the AI value. Preserve conservative event text including negation, punctuation and
   qualifiers. The initial age parser accepts explicit day/month/year expressions, with a
   365.25-day normalization year and a month of one twelfth of that year. Compare age and ISO
   onset dates with versioned inclusive distance tolerances. The initial sex map accepts the
   literal categories female and male. Ranges, partial or ambiguous dates, and unknown
   categories remain gaps. MedDRA suggestions have no independent weight. Use Jaccard for
   resolved substance sets and max(0, cosine) for the semantic term. Preserve the raw cosine.
   Interpret finite JSON policy numbers by their decimal spelling and calculate the ratios
   exactly before formatting the stored display values. This preserves even tiny positive
   comparable weights and avoids applying the threshold to a rounded display score.
   Normalize the weighted sum by the positive weight of the comparable signals. Enforce both
   a comparable-count floor and a weighted-coverage floor. Missing or uninterpretable values
   have no contribution to the denominator. Observed discordance can contribute zero with
   its weight retained. Zero denominator yields no score. The threshold is inclusive and
   applies before display rounding. The score is a similarity, without probability semantics.
4. **Separate coverage, retry and clinical evidence.** Classify the entire PostgreSQL population
   before Qdrant access, retaining pending and invalid profile diagnostics even when an early
   Qdrant request fails permanently. A later deferred/partial job can reopen when its policy
   changes. A replay under the same policy uses bounded retries and cannot reopen a terminal
   job indefinitely. Save observed diagnostics across attempts. Track insufficient evidence
   separately from below-threshold results. Without a verified vector the pair is a coverage
   gap. Bounded network work can produce a partial result. Ready evidence is committed even
   when other pairs are unavailable. The comparison and explanation workers release the
   database session before remote I/O and reject stale leases, including expiration while
   finalizing. Recheck the case summary before publishing a vector and before confirming it
   in PostgreSQL. Rechecking cannot roll back a Qdrant write already accepted by the service.
   A late overwrite is detected by point revision and can require targeted reindexing. They can finish after a run
   closes and preserve the originating run when available.
5. **Keep persistent evidence independent of review.** Migration 0013 adds separate case
   candidate, evidence, comparison and explanation tables. The unordered pair has an ordered
   uniqueness constraint and stable ID. A new input revision, clinical input or policy can add
   evidence with an independent, direction-neutral identity. Existing evidence is immutable.
   Store scores, both coverage checks, individual contributions, reasons, field references,
   profile revisions, effective policy and catalog version. Inserting a result, evidence,
   explanation job and detection audit is atomic. An identical replay has no detection audit
   side effect. T23 can join levels by typed identity and read late evidence without
   overwriting review decisions. T24 needs to refresh indexing and requeue comparison when
   matching inputs change, and must preserve explicit operator blanks.
6. **Let the LLM select validated findings.** The versioned prompt receives parameter codes,
   outcomes, scores, contributions and gap classifications. Local references to the original
   field and passage positions stay in PostgreSQL. The LLM selects and orders reference codes;
   the backend validates them and renders a short explanation using a closed set of phrases.
   Every available outcome class must be represented in the model output. Rendering also adds
   every omitted gap, discordance and partial finding. A crash between the provider response
   and the commit can cause another request under the durable attempt budget. Paths through text from a source or
   through free-form model prose are excluded from this prompt and output. Each job is tied
   to one evidence revision and prompt digest. Only the durable job retries, with two attempts
   and one provider request per attempt, a 512-token output cap, and no wait for provider
   retries in the task. Requeue a failed job or request a new released prompt without replacing
   a previous successful explanation. Evidence and score survive explanation failure.

## Limits and alternatives

- The inactive v1 file intentionally contains no operational weights, thresholds, tolerances
  or coverage floors. Compare primary and extended retrieval on the golden set. A primary
  filter may miss a true duplicate when both extractions appear resolved but disagree.
  Measure retrieval recall, score quality and end-to-end precision/recall independently.
  Group related cases before splitting calibration and validation to avoid data leakage.
- Evaluate alternate substance overlap measures for incompletely reported sets, wordings and
  translations of adverse events, clinically validated age and date rules, and the risk
  that the embedding duplicates structured evidence. Recalibrate when comparing positive
  cosine with the affine (cosine + 1) / 2 transform. Thresholds and weights need not transfer.
  A verified mode for structured-only scoring, essential signals, vetoes and review of
  low-coverage pairs are future decisions. T22 records contradictions without automatic vetoes.
- Exact ID batches protect coverage against a semantic top-K cutoff. The snapshot and
  comparisons grow with the eligible archive. The current network budget can produce explicit
  partial coverage. Measure memory, provider time and queue latency before considering
  persistent batch continuation or mathematically safe pruning. Never count an incomplete
  comparison as a negative. Qdrant loss, exhausted attempts and unverifiable legacy vectors
  need controlled, targeted recovery. Copy all new policy settings consistently across workers.
- Raw clinical values, article passages and vectors are omitted from technical logs and audit.
  Application-level evidence and explanations follow case access restrictions when exposed
  through T23. Access, retention, erasure and any operational data processing remain open.
  Real Azure deployment, region or EU Data Zone, actual dimensions, the agreement, full DEV
  stack, macOS/arm64, source authorization and products remain open along with T20/T21 calibration
  and all other points in PROGRESS.md.

## Integration and change boundaries

- T24 must commit case edits and invalidate or reschedule the relevant work as a unit.
  If the T20 summary changes, invalidate its profile and reindex; an edit to a structured
  field such as onset can reuse the vector and needs only a fresh comparison. Status changes
  can change population membership. Comparisons describe the committed snapshot they read.
  T24 must supersede any in-flight work for an edited case when scheduling the new revision.
  The manual CLI intentionally refuses requeue during a live lease.
- The evidence fingerprint uses canonically ordered vector revisions, the applicable policy,
  catalog fingerprint and normalized enabled structured inputs with field provenance.
  Changes that alter a vector revision create new provenance, including when a signal has
  zero structured weight. Equivalent normalized structured values can replay without
  generating new evidence. A catalog change applies on the next attempt; requeue a completed
  case explicitly when it should be reassessed against the new catalog.
- Changes to weights, thresholds, tolerances, coverage and retrieval are policy releases.
  A new normalization rule, transformation or locale needs localized code and a policy
  revision. Changing summary construction or model space requires a new profile and
  controlled reindexing. A new prompt can be queued on the same immutable evidence.
  Changes to case identity, retention or review decision modeling may need an additive
  migration or a separate design. Primary retrieval can miss a clinically related pair with
  two conflicting resolved substances. Age plausibility bounds and approved clinical
  categories remain functional decisions. The parser rejects unsupported syntax and units.
- The 0013 upgrade creates new application tables only. Downgrade drops the four T22 tables
  and their evidence, job and explanation history. Foreign keys restrict deletion of
  referenced records. T23 and the data policy must define retention and erasure before
  operational use. The application engine hides SQL bind parameters in exception output.

## Independent review follow-up (PR 23)

- **Recovery.** Persist observed pending peer IDs before remote reads. A crashed or exhausted
  comparison retains those dependencies. A confirmed peer completion can grant a fresh
  attempt budget once, including when a reverse comparison is absent. Consume the observed
  completion when claiming the work. An exhausted peer index alone grants no new budget.
  This complements the reverse comparison normally enqueued by confirmed indexing.
- **Late Qdrant write.** The lease and worker/client time limits do not fence writes already
  accepted by Qdrant. A late write can replace a newer point after PostgreSQL commits its
  revision. The comparison rejects the mismatched point. The index job stays completed in
  PostgreSQL and ordinary comparison retries are bounded. Targeted case reindexing rebuilds
  the current summary and opens comparison under a fresh revision. A repeated late write
  can require another targeted repair. Automatic reindexing on mismatch is not enabled.
  Addressing the write race at the index boundary would require a separately designed
  storage contract, such as immutable point IDs per revision with garbage collection.
- **Substance lists.** Extraction v1 emits text or null, but persisted fields and future
  operator values can contain JSON lists. A nonempty list of nonblank strings is represented
  deterministically as a sorted JSON array in the same substance slot, with the
  case-document-v2 preprocessing tag. Text retains case-document-v1 byte for byte.
  Comparisons between the two representations are supported within the same verified
  embedding space, model and dimensions. No chemical combination is split. Empty or malformed
  lists do not provide a substance segment and an explicit operator value masks AI input.
  A legacy v1 profile over a valid list is stale and needs targeted reindexing. Ordinary v1
  text points do not require reindexing.
- **Snapshot provenance.** New evidence stores the snapshot start and observed case statuses.
  The evidence and its references describe the inputs read for the comparison, including the
  captured catalog fingerprint and both point revisions. A peer can change after the score is
  read. Historical evidence remains valid for that snapshot. Its existence does not establish
  that the same pair would match today. T23 must expose new evidence separately and treat
  older evidence without snapshot metadata as historical with unknown snapshot status. T24
  must commit edits and invalidate or reschedule the relevant work together. Changes to
  effective summary or preprocessing require reindexing. Changes confined to structured
  signals or their provenance can keep the vector and require a fresh comparison. A catalog
  or eligibility change can change the population; requeue the affected work. No automatic
  scan of historical pairs is triggered. Status and observation time are provenance, so a
  status-only transition with the same score inputs does not duplicate evidence.

## Verification

On Windows with isolated PostgreSQL 17 and Qdrant 1.20.3, 400 backend tests passed after critical review,
zero failed and zero skipped. This includes the 0012-to-0013 migration, application ORM
metadata comparison and concurrent case indexing and detection. Review regressions also cover
progress beyond 128 real Qdrant targets, cursor invalidation on a changed case snapshot,
a clinical edit during embedding, exact scoring boundaries, false placeholder matches,
Unicode catalog collisions and mandatory display of material explanation findings. Tests used synthetic inputs,
FakeEmbeddings and simulated LLM providers. Ruff lint, format check, Git whitespace checks and
Compose validation with the example configuration passed. Standalone `alembic check` exited with code 1 and reported only the existing library-owned LangGraph checkpoint objects outside application ORM metadata. The application schema comparison passed.
The full DEV stack and real deployment were outside this verification.

Follow-up verification passed 408 backend tests, zero failed and zero skipped, on the same
isolated service versions with synthetic data. The added coverage exercises a crash before
remote completion, a later-batch failure and cursor recovery, late Qdrant overwrite with
targeted reindexing, mixed v1/v2 case vectors, historical evidence during concurrent changes
and the verified-vector requirement at zero semantic weight.

## Later changes

- T32 (ADR 0032) adds an equal-weight field similarity, written once on `case_duplicate_candidates` when
  `persist` inserts a pair. Evidence, weighted score, policy and decisions are unchanged. The test of migration
  0013 now inserts a pair with the columns of that revision only, because the model has the later T32 columns.
