# ADR 0019 - Article and case indexing in Qdrant

- Status: implemented for DEV, with indexing off by default
- Ticket: T20
- Scope: plan 7.3. T21 and T22 add candidate selection and matching.

## Inputs and points

| Collection | Embedding input | Payload |
| --- | --- | --- |
| `articles` | Title plus explicitly marked abstract from the OJS article page. A missing or blank abstract uses the title. | `article_id`, `source_id`, `publication_date`, `publication_year`, `has_abstract` |
| `cases` | Provisional summary in this order: active substance, reported event, age, sex. Use the operator value when set and otherwise the extracted value. Omit blank fields. Preserve the age unit as written. | `case_id`, `article_id`, `active_substance`, `reported_term`, `patient_age`, `patient_sex`, `status` |

The OJS adapter prefers `citation_abstract`. The HTML fallback requires an `item abstract`
section headed Abstract or Riassunto. Plain Language Summary and Riassunto divulgativo are
skipped, including when they share the technical abstract's CSS classes. Migration 0011
leaves the abstract null on existing articles. An article without a full publication date keeps
its known year separately. Each case uses the current PostgreSQL status (typically
`to_be_reviewed` at creation). A case with no usable summary fields gets `no_embedding_input`
and stays unavailable for matching. The audit trail contains identifiers and outcomes.
Qdrant contains case metadata and vectors, which require the same access and retention
considerations as the case data. Before real model calls, confirm the data processing agreement
and the EU region or Data Zone, and verify the Azure deployment with synthetic input (ADR 0012).

## Transaction and recovery

- Successful text extraction creates the article job before prefiltering. Successful case
  extraction creates one job per case, and zero jobs when the result is `no_case_found`. Each
  job is committed with the originating change. Jobs accumulate while processing is disabled.
- Celery beat polls PostgreSQL independently of graph status, one job per tick. The worker
  reserves an attempt before making network calls. Automatic attempts are capped at three.
  Known failures become eligible after one minute. A crash leaves the attempt counted and the
  job eligible again after its ten-minute reservation, if attempts remain.
- The worker uses one unnamed cosine vector per point. It creates collections on first use
  and checks the configured size and distance of existing collections. Use the PostgreSQL
  record ID as the point ID within its collection. Replaying a job overwrites the same point,
  including when Qdrant applied the write and the PostgreSQL completion commit was interrupted.
- **Ready for T21 or T22:** the corresponding job has `completed_at` set after Qdrant confirms
  `completed` for the upsert with `wait=true`. While pending or exhausted, the record is
  unavailable for similarity comparison. T21 and T22 must use matching model and vector
  settings, skip the query record itself, and handle records whose index is still pending.
  After a Qdrant volume loss, reindex records before relying on old completion markers.
- Use the single-record requeue command in the infrastructure README for older records or
  exhausted jobs. There is no bulk historical indexing. T24 needs to refresh the point when
  indexed fields or case status change. A different embedding model requires rebuilding
  the vectors even if its dimensions match.

## T21 read contract

Article indexing now saves a vector profile and revision with the confirmed completion. A reader verifies both
PostgreSQL completion and the matching Qdrant point revision. Old completions without a profile remain unverified
until controlled reindexing. The deferred comparison queue and coverage rules are in ADR 0020.

## Verification (2026-12-07)

On Windows with Docker, 323 backend tests passed against an isolated PostgreSQL and Qdrant
1.20.3. The indexing flow also passed with a simulated Qdrant transport. Synthetic articles
and cases used FakeEmbeddings. Both real collections returned the expected payloads and
similarity results after replay. The 32 scraper tests passed locally. The real Azure
deployment, the full DEV stack and a live source crawl still need verification.

References: [Qdrant collection configuration](https://api.qdrant.tech/api-reference/collections/get-collection),
[Qdrant upsert confirmation](https://api.qdrant.tech/api-reference/points/upsert-points).

## Later changes

- T32 (ADR 0032): when T22 detection creates a case pair, the values of up to 16 case fields go to the
  embeddings service for the "Similarity" column. The case document of this ADR (4 fields) is unchanged.
