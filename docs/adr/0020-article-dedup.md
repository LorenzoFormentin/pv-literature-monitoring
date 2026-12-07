# ADR 0020 - Article duplicate candidates

- Ticket T21, DEV implementation.
- Context. Plan sections 6, 7.1, 7.3 and 8.1. T09 verifies the original bytes. T20 indexes articles and cases asynchronously (ADR 0019). Article matches require human review.

## Decisions

1. **Run exact matching after extraction.** The article node runs before the keyword prefilter and proceeds when a match is found. Queries use the PostgreSQL archive across sources and search runs, including articles discovered in the current run. Comparisons skip the current ID. Search and case statuses have no duplicate transition in T21.
2. **Preserve source metadata.** DOI keys use case-insensitive equality and recognize bare identifiers, the DOI label and HTTP(S) resolver URLs. Only resolver paths are URL-decoded, once. Query strings and fragments are separate from paths. Significant suffix punctuation is preserved. Titles use NFC, Unicode case folding, punctuation as a separator and whitespace collapse, preserving accents and digits. IL-6 matches IL 6, whereas IL6 retains a different key. SHA-256 must be 64 hex digits. T09 verifies and records the original file digest, including when extraction reads the HTML-derived Markdown. A stored hash only participates after successful text extraction. Missing or unusable keys provide no positive evidence. Migration 0012 and ORM writes use the same frozen v1 routines. DOI and title indexes use a fixed-size hash to bound B-tree entry size and confirm equality on the complete key.
3. **Record each unordered pair once.** PostgreSQL enforces ordered IDs and uniqueness. A conflict-safe insert and a row lock serialize enrichment; writers visit candidate IDs in order. Evidence identities are independent of comparison direction. Exact evidence is keyed by criterion, key fingerprint and rule version. Semantic evidence is keyed by policy version, threshold and both indexed revisions in canonical order. Evidence retains its first origin article and run, while subsequent matching criteria and indexed revisions append evidence. The candidate ID is stable. A transaction writes both the evidence and its event. Identical replay emits no new detection event.
4. **Defer semantic comparisons to a persistent worker job.** Graph execution can proceed while both vectors are pending, Qdrant is down, or indexing is off. An eligible job is claimed only after its own confirmed index commit. The comparison snapshots PostgreSQL after the claim. When two index commits overlap, the comparison for the later commit can see the earlier result, even if the earlier comparison had finished with partial coverage. Jobs retain their origin run and can finish after the run closes and the article reaches a final status. Polling while indexing is enabled uses three attempts, a one-minute retry delay and a ten-minute lease for interrupted attempts. Database sessions close before embedding or Qdrant network I/O.
5. **Account for the search population.** Start with PostgreSQL IDs and index profiles, then fetch the query vector with its expected revision. Query exact cosine with quantization ignored, in bounded ID batches of 128 and with a result limit equal to each batch's size. Validate the returned IDs, revisions and scores, and compare against an inclusive threshold in the worker. A missing, extra or malformed result is observable even below the threshold. This avoids an approximate or global top-K cutoff. Coverage is complete for the snapshot only when every other article is covered by a compatible indexed point and an active threshold for its mode. Pending, missing, incompatible, unverified or malformed records produce partial coverage or a job error. Qdrant points outside the PostgreSQL allowlist cannot contribute results. Retry transient errors and retain valid evidence already recovered. The work per comparison grows with the archive and each task has a hard time limit. If profiling on the golden set requires a different retrieval strategy, preserve explicit coverage semantics.
6. **Version profile and policy independently.** An article index profile records schema version, model returned by the provider, dimension, preprocessing, text composition, input hash and revision. Its space identity includes a fingerprint of endpoint, deployment and the configured deployment revision. Qdrant must return the same revision as PostgreSQL. Older T20 points have no verified profile and require controlled reindexing. A model change behind an unchanged alias requires the operator to bump the deployment revision. The three composition modes are title and abstract on both sides, mixed, and title only on both sides. All shipped thresholds are null. Synthetic thresholds belong to fixtures and have no operational meaning. Cosine is a score, with no probabilistic interpretation. A new approved policy gets a new version. Stored evidence retains the effective threshold and profiles for interpretation after changes. Reindexing overwrites the point, so recomputing a historical score exactly requires the original embedding inputs and model revision.
7. **Explain from evidence.** Match details distinguish exact criteria, missing inputs, observed differences and semantic scores with mode, threshold and rule version. T21 creates deterministic explanations. The general LLM wording in plan section 2 is interpreted in light of sections 8.1 and 8.2, subject to functional team confirmation if still outstanding. T22 owns the LLM explanation for case matches. T21 emits article.dedup_checked for exact and semantic outcomes and article.duplicate_detected for new pairs or evidence. Audit contains identifiers, versions, hashes, durations, counters and fixed diagnostic codes. Article text, abstracts, patient data and vectors stay out of it.

## Alternatives and follow-up

- Waiting in LangGraph would stall the shared worker and prevent an indexing job from running promptly. Regenerating a query embedding would add model calls and could compare different vector revisions. An approximate top-K would need an explicit partial-coverage contract.
- Historical articles participate in new comparisons. An archive-wide historical pair scan, bulk reindexing, and automatic reevaluation of fully evaluated jobs under new threshold versions are future work. A controlled single-article requeue can inspect one historical article.
- T22 should cover intra-run and inter-run pairs, including cases extracted from the same article and cases from different articles. Extend candidate storage with case foreign keys and its own score evidence.
- T23 must include late-arriving candidates in the review list even for closed runs and define how to surface new evidence after a review decision. Keep review decisions independent of candidate enrichment. Pause/resume, operator decisions and exclusion behavior belong to T23.
- Operational follow-up remains open for all three thresholds on the golden set and real embedding deployment, provider dimensions, agreement and EU location, full DEV stack, macOS/arm64, source terms and authorization, and products to monitor.

## Final review corrections

- The comparison job stores the policy fingerprint and whether a compatible pair was deferred
  because its mode had no threshold. With no active thresholds, the worker leaves jobs pending.
  A policy change automatically recovers deferred modes with fresh attempts and the existing
  vectors. Comparisons previously completed without deferred modes can be explicitly requeued.
  Deploy one policy version across the worker pool.
- A Qdrant point with a different revision than the PostgreSQL snapshot is a retryable race.
  A different vector space is a persistent incompatibility. Each comparison reuses one REST
  connection pool and checks each bounded batch against its expected IDs and revisions. The
  remaining archive profile snapshot is linear in archive size and held in memory. PostgreSQL
  connections close before calling Qdrant.
- Candidate enrichment refreshes the ORM object under its row lock, including when a session
  already cached it. Existing uppercase SHA-256 digests are accepted by the integrity check
  when their value matches the original bytes. Incompatible collection dimensions can be
  migrated to a separate endpoint and volume while preserving the previous Qdrant instance.

## Verification

On Windows, the backend suite passed against isolated PostgreSQL 17 and Qdrant 1.20.3 with
FakeEmbeddings and synthetic articles. The initial implementation run of `python -m pytest -q -p no:cacheprovider`
reported 359 passed, zero failed and zero skipped. It exercised the 0011-to-0012 backfill,
graph checkpoints, concurrent indexing and concurrent candidate writes, semantic-only matches,
partial coverage, recovery and replay. Ruff lint and format checks, git diff --check and Compose
configuration validation with infra/.env.example passed. The full DEV stack was not started.

The final review reran the full suite with the same isolated services and reported 363 passed,
zero failed and zero skipped. Additional regressions cover policy activation without reindexing,
a Qdrant revision change between snapshot and query, a stale ORM identity during enrichment,
concurrent metadata updates, uppercase SHA-256 and unverifiable embedding spaces. Ruff lint,
format checks, Git whitespace checks and Compose validation with a synthetic Qdrant endpoint
override passed.

### Pre-merge follow-up

When Qdrant interrupts a comparison, the worker finishes classifying the PostgreSQL
snapshot without making further Qdrant requests. The job preserves deferred modes
independently of its outcome, including permanent errors and exhausted attempts.
Deferred modes found by an earlier attempt under the same policy are retained.
Permanent Qdrant errors stop the current attempt sequence. Transient errors use the
existing bounded retries. A changed policy fingerprint can reopen the deferred work
with a fresh budget. The same fingerprint cannot reopen a terminal job.

The three follow-up regressions exercise a failed source lookup, a retryable failure
in the first batch and a permanent failure in that batch. The full isolated backend
suite passed with 366 passed, zero failed and zero skipped.
