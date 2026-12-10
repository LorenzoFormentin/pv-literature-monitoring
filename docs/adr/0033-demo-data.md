# ADR 0033 – Invented demo data for a separate local stack (T33)

Status: accepted (DEV only). Requester's decisions of 2026-12-10, a request outside plan §10, to record a demo
video where every screen reads real API results.

The ticket number is T33 because T32 is used twice (PR #33 "T31-T32" and PR #34 "Similarity"). Two ADRs carry
number 0030; renumbering one is left to a separate docs PR (CLAUDE.md, Missing information).

## Decision

- **Where.** Only a separate stack, Compose project `lm-demo`, with its own env file `infra/.env.demo` (gitignored,
  copied from `.env.example`), its own ports and the storage folder `storage/demo`. The DEV stack is never touched.
- **Not in the image.** The script is `backend/demo/` (also used by the tests). `infra/docker-compose.demo.yml`
  mounts it read-only into the backend of `lm-demo` and points the backend at the Qdrant of that stack. `Dockerfile`
  and `.dockerignore` are unchanged. It runs with `docker compose exec backend python -m demo.load
  --confirm-demo-stack`, the same on Windows and macOS.
- **The agent part runs through the real code**, with local stand-ins that implement the same interfaces
  (`demo/local.py`). There is no network, no Azure and no real site.
  - The stand-ins: a scraper that lists the invented articles of one run, an OCR that splits the text into blocks on
    page 1, a model that returns the scripted screening and extraction answers, and deterministic bag-of-words
    embeddings.
  - The real code that runs on them:
    - discovery: `discover_source`;
    - the per-article graph: fetch, text, exact article duplicates, pre-filter, screening, extraction, duplicate
      and clinical pauses;
    - the closing of the search: `finish_search`;
    - the indexing in Qdrant: `indexing.process_next`.
  - The model of these calls is recorded as `demo-local`, and the vector space as `demo-local-hash-v1`.
- **The operator part goes through the HTTP API**, signed in as the UI does:
  - the source, as Super admin;
  - an article pair decided "not a duplicate";
  - two drafts with corrections and fields marked unknown;
  - a rejection;
  - an approval with the coverage confirmation, then the Word report from the worker;
  - a case pair decided "not a duplicate".
- **Case pairs** are written with `case_dedup.persist`, as T22 detection writes a match, because the case policy
  stays inactive. The evidence comes from `case_similarity.compare` on the shipped policy, which has no weights, so
  the **weighted score is empty**. The T32 field similarity comes from the real `new_pair_similarities` with the
  local embeddings: no number is written by hand. A failing embeddings stand-in gives "Not computed".
- **Audit.** Every event comes from these paths through `record_event`; the script writes none itself and deletes
  nothing.
- **Dates.** Day zero is the day of discovery (ADR 0015), and the priority is computed on read (ADR 0027). So the
  script moves the discovery of each article and the start and end of its run back 14, 6 or 0 days.
  - Audit events keep the real time of the load.
  - The dates are relative to the day of the load: load just before recording.
  - Shortcut: this is a direct update of `articles.discovered_at` and `search_runs.started_at/finished_at`. It is
    acceptable for invented data only.
- **What it creates:**
  - an invented source, `archive.demo.invalid`, inactive, so no real search consults it;
  - 3 invented journals;
  - 3 search runs, the last one "scheduled", so the scheduler of the stack waits a week before the next one;
  - 10 articles in Italian and English. Outcomes: 1 discarded by the pre-filter, 1 not relevant, 1 safety
    information, 1 screening failure, 6 with cases;
  - 8 cases, all invented: 4 to be reviewed, 2 in progress, 1 approved with its report, 1 rejected;
  - the three seriousness levels, and priorities high, medium and low;
  - 2 article pairs from the graph's exact checks (same DOI, still open; same title, dismissed);
  - 4 case pairs: high similarity, open; low similarity, dismissed; "No fields to compare"; "Not computed".
- **Content.** Only the substances of `seed.sh`. Authors and journals carry "Demo" or placeholder words. Addresses
  end in `.invalid` (RFC 2606) and DOIs start with `10.0000/`, which no registry assigns.
- **Guards.** The script refuses to run:
  - without `--confirm-demo-stack`;
  - with an Azure key set;
  - on a database that already holds search runs, articles or cases;
  - without the products of `seed.sh`, or with notifications not activated.
- **Idempotent.** A marker `demo_data_v1` in `app_settings` (a technical row, not an audit event) makes a second run
  do nothing. A run that stopped half way asks for `reset.sh`.
- **No new flag.** `.env.example` stays false. To approve in the video, set `SYNTHETIC_CLINICAL_APPROVAL_ENABLED=true`
  in `infra/.env.demo` only. Without it the script loads everything except the approval and says so.
- **Unchanged:** thresholds, weights, policies, detection, schema, migrations.

## What the screens show, and limits

- **Adverse events lists and Dashboard.** They show what T23 lets the operator review. A case blocked by an open
  pair, or excluded, is not in the lists, and its detail page answers 404.
  - The Duplicates list and the Activity log show them.
  - With this data the lists show 4 cases (2 to be reviewed, 1 in progress, 1 approved).
  - The Rejected tab counts 0: a rejected case is visible only in the Activity log. This is existing behaviour, not
    changed here.
- **The original of an article is plain text** saved as `.pdf`, not a real PDF. Passages, pages and positions come
  from the stand-in OCR.
- **"Start search" must not be pressed.** It is Super admin only. The scraper is off, so the search fails after
  about 10 s with both active sources in error. The Dashboard then shows that failed search as the last one, and a
  "source errors" notification appears. Recovery: `reset.sh`, then load again.
- **Frontend data.** For a real case (a number in the address), the case pages read the API:
  - Detail with Passages;
  - Approve/Draft;
  - Approved with the report.

  The sample data in `frontend/src/mocks` is used only for the sample ids. Account and Criteria in Settings stay
  frontend mocks.

## To change or undo it

- Delete `backend/demo/`, `backend/tests/test_demo_data.py`, `infra/docker-compose.demo.yml` and the README section.
  Nothing else depends on them.
- To change the data, edit `backend/demo/data.py` and update the test numbers. The articles, cases, pairs and
  operator actions are listed there.
- A real-like weighted score would need a demo policy with weights. That changes the policy (out of scope here) and
  is a requester's decision.
