# infra

## In-app notifications (T25)

T25 is a DEV prototype. Before first activation, stop the backend and worker and
stop any separate domain writers against the same database. Keep them stopped
until the baseline succeeds. From the repository root, against the intended DEV
project:

```sh
docker compose -f infra/docker-compose.yml stop backend worker
docker compose -f infra/docker-compose.yml build backend frontend
docker compose -f infra/docker-compose.yml run --rm migrate
docker compose -f infra/docker-compose.yml run --rm --no-deps backend python -m app.activate_notifications
docker compose -f infra/docker-compose.yml up -d --wait
```

The activation command can resume after interruption while writers are still
stopped. After activation it reports completion without backfilling existing
records. The application inbox and read state live in PostgreSQL. Redis and Beat
wake the supported single Celery worker at concurrency 1. A broker outage delays
publication and PostgreSQL retains the pending work.

Monitor pending and exhausted work by status and diagnostic class in
`notification_work`. After resolving the diagnosed cause, requeue the one
exhausted row by its ID:

```sh
docker compose -f infra/docker-compose.yml run --rm --no-deps backend python -m app.requeue_notification WORK_ID
```

This preserves reconciliation progress. The worker's bounded repair scan logs
the number of cases observed at debug level. No automatic deletion is configured.
Migration 0016 refuses to downgrade once T25 data or activation state exists.
See ADR 0024 for read sharing and the observed eligibility guarantee.

DEV stack. Run everything from the repo root.

## Services

| Service | Image | Host port | Healthcheck | Memory limit |
|---|---|---|---|---|
| postgres | `postgres:17` | 5432 | `pg_isready` | 512m |
| migrate | Local backend build | — | Exits after Alembic upgrade | 256m |
| backend | Local backend build | 8000 | `/health` (includes PostgreSQL) | 512m |
| worker | Local backend build | — | `celery inspect ping` | 512m |
| frontend | Local build on `node:22-slim` | 5173 | `/` | 256m |
| scraper | Local build on `unclecode/crawl4ai:0.9.6` | 8001 | `/health` | 2g |
| qdrant | `qdrant/qdrant:v1.20.3` | 6333 | `/readyz` | 512m |
| redis | `redis:7-alpine` | 6379 | `redis-cli ping` | 128m |
| ocr | `quay.io/docling-project/docling-serve-cpu:v1.41.0` | 5001 | `/health` | 3g (`OCR_MEM_LIMIT`) |

All images are multi-arch (amd64 + arm64): `infra/scripts/check-multiarch.sh` verifies it, locally and in CI.
Ports are bound to `127.0.0.1` only. Memory limits are explained in ADR 0002.
The app is at http://localhost:5173. The first scraper build downloads about 2.3 GB more.

## Usage

```sh
cp infra/.env.example infra/.env
infra/scripts/init-storage.sh
docker compose -f infra/docker-compose.yml up -d --wait
docker compose -f infra/docker-compose.yml ps
infra/scripts/reset.sh          # wipes postgres/qdrant/redis volumes, asks first
```

To start only PostgreSQL, migrations and the API from Windows PowerShell, run from
the repository root. Copy the example only when creating your initial configuration.

```powershell
Copy-Item infra/.env.example infra/.env
New-Item -ItemType Directory -Force storage
docker compose -f infra/docker-compose.yml up -d --wait --build backend
Invoke-RestMethod http://localhost:8000/health
```

For a custom `STORAGE_PATH`, create that directory before starting Compose. The
backend must be able to write to the bind mount from its container user.

## Machine requirements

Give Docker at least **10 GB of RAM** (host with 16 GB): the limits above add up to about 7.7 GiB (they are
ceilings, not reservations) and the frontend is included. The first start downloads about 8 GB (22 minutes on the test PC).

- **Windows (WSL2):** the default VM gets half of the host RAM. Create `%UserProfile%\.wslconfig` with the lines
  below, then run `wsl --shutdown` and restart Docker Desktop.

  ```ini
  [wsl2]
  memory=10GB
  ```

- **macOS (Apple Silicon):** Docker Desktop > Settings > Resources > Memory limit: 10 GB.

## Platform check (T03)

Run from Git Bash (Windows) or a terminal (macOS), after the Usage steps above:

1. `docker compose -f infra/docker-compose.yml ps -a`: all long-running services are `healthy` and `migrate` has exited with code 0.
2. `infra/scripts/check-multiarch.sh`: every line is `OK`.
3. `infra/scripts/measure-ocr-memory.sh native.pdf scanned.pdf` with one text PDF and one scanned PDF:
   `status=success` and `oom_killed=false`. Add the figures to ADR 0002.
4. `git ls-files --eol infra`: the shell scripts show `i/lf w/lf`.
5. `storage/` exists at the repo root and you can create and delete a file in it.

Windows 11 + Docker Desktop (WSL2): steps 1-5 passed from Git Bash. macOS Apple Silicon: passed.
To check the bind mount as the backend container user, run:

```sh
docker compose -f infra/docker-compose.yml exec backend python -c "from tempfile import NamedTemporaryFile; from app.config import Settings; NamedTemporaryFile(dir=Settings().storage_path).close()"
```

## Database roles

`postgres/init/01-roles.sh` runs once on an empty volume. `POSTGRES_OWNER_*` is the owner (Alembic
migrations); `POSTGRES_APP_*` is the application role (backend, worker): not superuser, no DDL, DML on tables
the owner creates, except `audit_events`, where it can only SELECT and INSERT; triggers block UPDATE, DELETE and
TRUNCATE for the owner too (ADR 0003).
Changing the passwords in `.env` after the first start has no effect: run `reset.sh`. After a reset, empty
`storage/raw/` and `storage/extracted/` too: article ids start again and old files would block new downloads (ADR 0013).

The PostgreSQL integration test uses a DEV/test database. From `backend/`, run
`uv run pytest` with `DB_NAME`, `DB_USER`, `DB_PASSWORD` set for the app connection
and `TEST_DB_OWNER_USER`, `TEST_DB_OWNER_PASSWORD` set for migrations. Set
`DB_HOST` and `DB_PORT` when they differ from `localhost:5432`.

## Demo sign-in

Set `DEMO_PASSPHRASE` (same for both roles) and `JWT_SECRET` (at least 32 characters, `openssl rand -hex 32`) in
`infra/.env`, then recreate the backend: `docker compose -f infra/docker-compose.yml up -d --wait backend`.

```sh
curl -i -c /tmp/lm.cookies -H 'Content-Type: application/json' \
  -d '{"passphrase":"<passphrase>","role":"user"}' http://localhost:8000/auth/login
curl -b /tmp/lm.cookies http://localhost:8000/auth/me
```

## Settings

Sources, monitored products and the search frequency are managed by a super admin at
http://localhost:5173/settings (ADR 0010). The backend asks the scraper which adapters exist (`SCRAPER_URL`, set in
the compose file). Sources cannot be deleted and every change stays in the audit trail: try things out on a
throwaway project (`docker compose -p lm-ui ...`, then `down -v`), not on your DEV data.

### Pilot source (T08b, ADR 0011)

There is no seed: on each machine add it by hand in Settings → Sources.

| Field | Value |
|---|---|
| Name | `Rassegna di Patologia dell'Apparato Respiratorio` |
| Access link | `https://www.aiporassegna.it/issue/archive` (the site redirects it to `/issue/archivio`) |
| Type | `journal` |
| Access | `open_access` |
| Adapter | `ojs` |
| Active | **leave it off** until a person has confirmed the terms of use |

The link must keep the `www.` host: the scraper only visits the host of the configured link.

## Searches

The worker runs searches queued on Redis (ADR 0013): it reads the active sources, registers the new articles of the
last `app_settings.search_window_months` months (default 12), then for each article downloads it, extracts the text
and keeps it if a monitored product is named. With `SCREENING_ENABLED=true` a model then screens it and, with `EXTRACTION_ENABLED=true`, extracts its cases (see "Azure OpenAI"). Without products a search started by hand fails at
once and no scheduled one is created (warning in the worker log). A scheduled one starts when the interval in
`app_settings.search_frequency_days` (default 7) has passed, checked at worker start and every hour. Restarting the
worker closes an open search as `interrupted`. **Activate a real source only after its terms of use are confirmed**
(ADR 0011). A super admin can start a search by hand, with the cookie from the sign-in above:

```sh
curl -b /tmp/lm.cookies -X POST http://localhost:8000/search-runs
curl -b /tmp/lm.cookies http://localhost:8000/search-runs/1
```

After changing backend code rebuild both services: `docker compose -f infra/docker-compose.yml up -d --wait --build`.

## Azure OpenAI

Needed only by the screening (ADR 0014): without it the stack runs and a model call fails with `not_configured`. Fill the `AZURE_OPENAI_*`
variables of `infra/.env` (see `.env.example`; endpoint, key and deployment names are never committed), then recreate
the services and run the check:

```sh
docker compose -f infra/docker-compose.yml up -d --wait
docker compose -f infra/docker-compose.yml run --rm --no-deps worker python -m agent.check_azure
```

It makes one LLM call and one embeddings call on invented text (more if a request has to be retried), prints no
endpoint, key or deployment name, and exits with 1 on failure. Never put article text or patient data in it. Run it by
hand only: it costs money and is not part of CI (ADR 0012).

### Enabling the screening

`SCREENING_ENABLED` in `infra/.env` is `false` by default: searches stop at the keyword pre-filter and the selected
articles wait (`awaiting_screening` in the summary of the search). Article text can contain patient data. Set it to
`true` **only after whoever creates the deployment has confirmed the data processing agreement and an EU region or Data
Zone** (plan 12), and after `check_azure` has passed. Then recreate the worker.

`EXTRACTION_ENABLED` (default `false`, needs `SCREENING_ENABLED=true`) turns on the case extraction (ADR 0015): leave it
off until the team has defined the case fields (the 16 in the table `case_schema` are placeholders) and the priority
rules (`backend/agent/priority_rules/`, version in `app_settings.priority_rules_version`). The summary of a search
reports `awaiting_extraction`. The exclusion criteria are in
`backend/agent/criteria/` (set 1 has none, `TODO(info-mancante)`); the active number is
`app_settings.screening_criteria_version`.

## Golden set and real checks (T28)

These checks are **manual and one at a time, each only with the requester's OK** (ADR 0030). They use the
network, the real sites and Azure. Never commit what they produce. Only counts may go into a report:

- never article text or titles;
- never field values or patient data;
- never the endpoint, keys or deployment names.

### A separate local stack

The real search runs only on a stack of its own, with its own database, vectors and storage. The DEV stack stays
untouched. `infra/.env` still provides the passphrase and the Azure variables. The variables below win over it.
From the repository root, in a POSIX shell (Git Bash on Windows, Terminal on macOS):

```sh
export COMPOSE_PROJECT_NAME=lm-t28 STORAGE_PATH=../storage/t28   POSTGRES_PORT=55433 BACKEND_PORT=58001 FRONTEND_PORT=55174 SCRAPER_PORT=58002   QDRANT_PORT=56334 REDIS_PORT=56380 OCR_PORT=55002 MAILPIT_WEB_PORT=58026
infra/scripts/init-storage.sh          # creates storage/t28 (inside the gitignored storage folder)
lm() { docker compose -f infra/docker-compose.yml "$@"; }
lm up -d --wait --build
infra/scripts/seed.sh                  # sources (active) and the registered active substances
```

`seed.sh` registers the active substances `amiodarone`, `sotalol` and `prednisone`.

- **Products:** use only those, or the ones already in Settings. Add no brand names, synonyms or other products.
- **Sources:** turn off in Settings every source not in the current step.
- **Cases:** **never approve or reject** a case of this stack. Since T30 a real case can be approved.

The tools in `backend/evaluation/` are not in the image. Mount them read-only into a one-off worker. The path is
relative to the current folder (the repository root), not to `infra/`: a wrong path mounts an empty folder.


```sh
ev() { lm run --rm --no-deps -v ./backend/evaluation:/app/evaluation:ro worker python -m "evaluation.$@"; }
ev sheets report --runs 1
```

### A1 – Azure

Run `lm run --rm --no-deps worker python -m agent.check_azure`. Report:

- whether structured output works;
- the embedding dimensions;
- the attempts and the time.

Do not report the `model` line. The context length cannot be measured this way: whoever manages the deployment
must provide it. Until then `MAX_INPUT_CHARACTERS` stays at 200,000.

### A2 – Adapters

For each source (adapters `ojs`, `zadig` and `ars_toscana`), call the scraper on `127.0.0.1:$SCRAPER_PORT`:

1. `POST /toc` on the source address, then on one issue or listing page.
2. `POST /article` on one article.
3. `POST /download` of the same PDF twice, with `"source":"t28-check"` and two different `article_id` values
   (e.g. `900001` and `900002`).

The two `sha256` values must be equal. The same `article_id` twice would only return the saved copy (ADR 0007).

### A3 – First real search, in two phases

1. **Screening and extraction off**, as in `.env.example`.
   - Set `search_window_months` to 1 in Settings. AIPO declares only the year, so the window does not limit
     everything.
   - Run a search with AIPO and one other source.
   - Report how many articles are `selected`: that is how many would reach the model.
   - Run `ev sheets report --runs <id>`.
2. **Only after a new OK**, and only if at most **30** articles are `selected`:
   - Start the worker with `SCREENING_ENABLED=true EXTRACTION_ENABLED=true` exported in the shell, never in a
     committed file.
   - Run the search again: the `selected` articles go to the model.
   - Over 30, narrow the active substances or the sources first, then repeat phase 1.
   - The ceiling is **1.5 million input tokens**: the report gives `per_article_input_tokens`. Report tokens, not
     money.

What to report, from `ev sheets report --runs <ids>`:

- articles by status and model calls by outcome;
- `too_long` and failures;
- the run time and the model time per article;
- input and output tokens per article.

Also report the worker memory peak (`docker stats`; limit 512 MiB, do not raise it).

### A4 – Embeddings and dedup

Start the worker with `INDEXING_ENABLED=true` exported. Report:

- the indexing jobs completed;
- the deterministic article candidates.

With the shipped `null` thresholds there are **no semantic candidates**, and with case dedup inactive there are
**no case candidates**: that is expected. Activate nothing and choose no value (T28b).

### Golden set sheets

Run `ev sheets select --runs <ids>`. It writes the annotation sheets to `storage/t28/golden/<date>-runs-…/`. The
operators annotate them as in `tests/golden/README.md`. Then:

- `ev sheets import /storage/golden/<folder>` writes `golden.json`;
- `ev sheets check` and `ev sheets measure` run on that file.

`ev calibrate …` and `ev prompt_regression …` only **propose** values. Run `prompt_regression` with
`--call-model` only with the requester's OK.

### Where the real data is, and how to delete it

- **Database, vectors and queue:** the volumes of the `lm-t28` project.
- **Originals, extracted text, golden sheets and reports:** `storage/t28/`.

To delete them, with the same `export` as above:

```sh
infra/scripts/reset.sh                 # asks to type 'reset'; COMPOSE_PROJECT_NAME selects lm-t28
rm -r storage/t28                      # only this folder; check the path before running it
```

## Demo data (T33)

A separate local stack filled with **invented** data, so every screen shows real API results in a demo video
(ADR 0033). Never run it on the DEV stack: the script refuses a database that already holds searches, articles or
cases.

Once, create the demo env file (gitignored) from `.env.example` and change only these lines:

```sh
cp infra/.env.example infra/.env.demo
```

```ini
COMPOSE_PROJECT_NAME=lm-demo
STORAGE_PATH=../storage/demo
POSTGRES_PORT=55440
BACKEND_PORT=58010
FRONTEND_PORT=55180
SCRAPER_PORT=58011
QDRANT_PORT=56340
REDIS_PORT=56390
OCR_PORT=55010
MAILPIT_WEB_PORT=58030
DEMO_PASSPHRASE=<the same as in infra/.env>
JWT_SECRET=<at least 32 characters>
SYNTHETIC_CLINICAL_APPROVAL_ENABLED=true
```

- `COMPOSE_PROJECT_NAME` is a new line; put it at the top.
- `DEMO_PASSPHRASE` must match `infra/.env`, because `seed.sh` signs in with that one.
- Generate `JWT_SECRET` with `openssl rand -hex 32`.
- Set `SYNTHETIC_CLINICAL_APPROVAL_ENABLED=true` only in this file: it lets the video approve a case.
- Leave every other flag `false` and `AZURE_OPENAI_API_KEY` empty: with a key the script refuses to start.

Load it **just before recording**: day zero and priority depend on today's date. From the repository root, in Git
Bash on Windows (`export MSYS_NO_PATHCONV=1` first) or in a macOS terminal:

```sh
export STORAGE_PATH=../storage/demo BACKEND_PORT=58010
demo() { docker compose --env-file infra/.env.demo -f infra/docker-compose.yml -f infra/docker-compose.demo.yml "$@"; }
infra/scripts/init-storage.sh
demo up -d --wait --build postgres migrate backend frontend qdrant redis scraper
infra/scripts/seed.sh            # on Windows, if python3 is not found: python infra/scripts/seed.py
demo rm -sf scraper              # seed.sh needs it to check the adapters; then it stays off
demo run --rm --no-deps backend python -m app.activate_notifications
demo exec backend python -m demo.load --confirm-demo-stack
demo up -d --wait worker         # renders the Word report and publishes the notifications
```

The demo override gives the support-mail network its own subnet, so the worker also starts while the DEV stack is up.
A Word or JSON export of a search takes up to about a minute.

The worker starts last, after the notification baseline. The app is at http://localhost:55180. A second
`demo.load` prints "already loaded" and changes nothing.

What it creates:

- an invented source, inactive;
- 3 search runs, 14, 6 and 0 days ago;
- 10 articles and 8 cases in every state;
- 2 article pairs and 4 case pairs, all with a percentage: where nothing can be computed the value is **invented**
  (`demo/data.py`). To pick up changes of the demo data, wipe the demo volumes and load again.

**During the video:**

- **Do not press "Start search"** (Super admin). The scraper is off, so the search fails after about 10 s. The
  Dashboard then shows it as the last search, with a "source errors" notification. To recover, reset and load again.
- Do not run `seed.sh` again.
- The Adverse events lists show only the cases T23 lets the operator review (4 of 8):
  - cases held by an open pair are reached from Duplicates;
  - the rejected case appears only in the Activity log.

To start again, or to delete everything:

```sh
COMPOSE_PROJECT_NAME=lm-demo infra/scripts/reset.sh   # asks to type 'reset'; only the lm-demo volumes
rm -r storage/demo                                    # originals, extracted text and reports of the demo
```

## Text extraction

A search does this by itself. By hand, for an article already in the database with its original under `storage/raw/`:

```sh
docker compose -f infra/docker-compose.yml exec worker \
  celery -A app.worker.celery_app call article.extract_text --args='[<article_id>]'
```

## Scraper

Internal API on port 8001: `GET /adapters`, `POST /toc`, `POST /article`, `POST /download` (see `scraper/CLAUDE.md`).
Manual check against any Open Journal Systems site you are allowed to crawl:

```sh
curl -H 'Content-Type: application/json' http://localhost:8001/toc \
  -d '{"adapter":"ojs","source_url":"<journal URL>","url":"<journal URL>/issue/current"}'
```

## Storage

`STORAGE_PATH` (default `../storage`, relative to `infra/`) is the bind-mounted folder with the layout of
plan section 7.4. `init-storage.sh` creates it. Backend, worker and scraper mount it as `/storage`.

## Files

`docker-compose.yml` · `.env.example` · `postgres/init/` · `scripts/` (`init-storage.sh`, `seed.sh` placeholder, `reset.sh`,
`check-multiarch.sh`, `measure-ocr-memory.sh`).

## Vector indexing (T20)

The worker processes saved PostgreSQL indexing jobs when `INDEXING_ENABLED=true`. The default
is false. Before enabling for real records, confirm the data processing agreement and the EU
region or Data Zone. Run the existing Azure check with its synthetic text and set
`EMBEDDING_DIMENSIONS` to the verified vector size. The default assumes the full 3072-dimensional
output. Qdrant collections are created on first use. Rebuild and restart the worker and scraper
when deploying the T20 changes.

With `INDEXING_ENABLED=true` and an active case policy, T32 also sends the values of up to 16 case fields to the
embeddings service when a case pair is detected (the "Similarity" column, ADR 0032). Confirm that the data
processing agreement covers them before enabling it for real cases.

Requeue a single existing record from PowerShell after correcting the cause of the failure
(replace `42` with its PostgreSQL ID and use `cases` for a case):

```powershell
docker compose --env-file infra/.env -f infra/docker-compose.yml exec worker python -m app.requeue_indexing articles 42
```

This resets the attempt count and completion marker. Articles must have saved extracted text.
The worker picks up the record on a later beat tick if indexing is enabled. PostgreSQL table
`indexing_jobs` exposes `attempts`, `last_error`, and `completed_at` for diagnosis.

### Verify with a disposable stack from PowerShell

From the repository root:

```powershell
$previousPostgresPort = $env:POSTGRES_PORT
$previousQdrantPort = $env:QDRANT_PORT
try {
  $env:POSTGRES_PORT = '55432'
  $env:QDRANT_PORT = '56333'
  docker compose -p lm-t20-verify --env-file infra/.env.example -f infra/docker-compose.yml up -d --wait postgres qdrant
  if ($LASTEXITCODE -ne 0) { throw 'Could not start the T20 verification stack.' }

  $repo = (Get-Location).Path
  docker run --rm --network lm-t20-verify_default `
    --mount "type=bind,source=$repo,target=/repo,readonly" -w /repo/backend `
    -e UV_PROJECT_ENVIRONMENT=/tmp/venv -e PYTHONDONTWRITEBYTECODE=1 `
    -e DB_HOST=postgres -e DB_NAME=literature_monitoring -e DB_USER=lm_app -e DB_PASSWORD=change-me `
    -e TEST_DB_OWNER_USER=lm_owner -e TEST_DB_OWNER_PASSWORD=change-me `
    -e TEST_QDRANT_URL=http://qdrant:6333 ghcr.io/astral-sh/uv:python3.12-bookworm-slim `
    sh -c 'uv sync --locked -q && uv run pytest -q -p no:cacheprovider'
  if ($LASTEXITCODE -ne 0) { throw 'The T20 backend tests failed.' }
} finally {
  try {
    docker compose -p lm-t20-verify --env-file infra/.env.example -f infra/docker-compose.yml down -v
    if ($LASTEXITCODE -ne 0) { Write-Warning 'Could not remove the T20 verification stack.' }
  } finally {
    $env:POSTGRES_PORT = $previousPostgresPort
    $env:QDRANT_PORT = $previousQdrantPort
  }
}
```

Use a dedicated Qdrant instance for `TEST_QDRANT_URL`. The test writes synthetic vectors with
`FakeEmbeddings` to both collections, verifies payloads and similarity queries, and exercises
replaying the same IDs. The Compose project and its volumes are separate from the DEV stack.

## Article duplicate candidates (T21)

Exact checks run after extraction even with indexing disabled. The semantic worker polls PostgreSQL and
uses confirmed article points only when indexing is enabled and at least one threshold is active.
The backend policy `backend/agent/article_dedup_v1.json` ships with all three thresholds inactive.
Use FakeEmbeddings and an isolated Qdrant instance for synthetic runs. Approve a new version of the
policy after calibration before operating with real data. Deploy the new policy and restart
the workers together so all jobs use the same policy fingerprint.

When every threshold is inactive, pending comparisons stay queued without consuming attempts.
The worker uses existing verified vectors when the first threshold is enabled. If only some modes
are enabled, a job can finish with partial coverage and mark modes as deferred. A policy fingerprint
change makes those deferred jobs eligible again with a fresh retry budget. Jobs that already finished
without deferred modes keep their previous results. Use the single-article comparison requeue below
to reassess a selected record against a changed threshold. This recovery applies to queued and
explicitly requeued records. It does not scan all historical pairs.

Inspect `article_dedup_jobs` for the latest recorded outcome, attempts and next availability.
Audit action `article.dedup_checked` shows the reason for a partial or deferred comparison. The comparison for the later indexed article can find its already indexed peer after
the search closes.

To retry one comparison without regenerating its existing vector:

```sh
docker compose --env-file infra/.env -f infra/docker-compose.yml exec worker python -m app.requeue_indexing articles 42 --comparison-only
```

Omit `--comparison-only` to requeue indexing and comparison together. Wait for any reserved index
attempt to finish or for its lease to expire. Reindex when the point is missing, its provenance predates T21,
or the model, dimensions or preprocessing changed. If a deployment alias is reused for a different model
revision, bump `ARTICLE_EMBEDDING_SPACE_VERSION` in the worker configuration. Pause indexing and matching
during a controlled migration. For incompatible dimensions, provision a separate Qdrant
instance with an independent volume and set the worker's `QDRANT_URL` to its reachable URL.
Keep the previous instance and its volume available during the cutover. Configure the approved
vector dimensions and provider revision, requeue selected articles against the new endpoint,
and verify the new profiles and point revisions. The worker's Qdrant endpoint is shared by
article and case indexing. Plan the case index migration as part of an endpoint switch. There is no bulk historical
operation in T21. The same Azure and data handling prerequisites listed above continue to apply.

## Case duplicate candidates (T22)

The case comparison worker polls committed work when indexing is enabled and a calibrated
backend case policy is active. The shipped agent/case_dedup_v1.json is inactive. Synthetic
test thresholds belong to fixtures. Publish a new version of the policy in the backend for
any approved scoring or retrieval change. The primary policy excludes disjoint resolved
substances. The extended policy includes those pairs. Both modes include uncertain
substances and apply the PostgreSQL status filter before exact Qdrant batches.

Inspect `case_dedup_jobs` for the last population counts, coverage, outcomes, diagnostics and
remaining retry state. When a pending peer confirms its point, comparison work resumes for
the waiting snapshot and for the newly indexed peer. A terminal job under the same policy
needs targeted requeue or a newly confirmed case revision. Jobs and findings may outlive the search run.
A budget-limited comparison can resume from the last fully verified batch if its population,
case inputs, policy, catalog and vector profiles still match. A Qdrant error or exhausted
retry budget can leave partial or failed work. Inspect the recorded diagnostics before requeue.
A retry of an interrupted explanation can repeat a provider request after a crash.

Use the same worker invocation as for T21 with one of these module arguments:

- `python -m app.requeue_indexing cases 42 --comparison-only` requeues one comparison.
- `python -m app.requeue_indexing cases 42` requeues indexing and comparison.
- `python -m app.requeue_indexing case-explanations 17` retries one incomplete explanation.
  Add `--prompt-version N` to queue an existing released prompt for that evidence.

Set `CASE_EXPLANATION_ENABLED` only after the required data handling and provider approvals.
Explanations are generated independently from immutable candidate evidence. The request
contains structured comparison outcomes and references, with no free text from articles.
A failed explanation leaves the candidate available.

Bump `CASE_EMBEDDING_SPACE_VERSION` when a case embedding deployment changes behind its alias.
Pause indexing and comparison for controlled migrations. Case points without a verified
profile, with a stale revision, or from an incompatible space must be reindexed before
they can participate. An endpoint switch affects articles and cases together. Qdrant
collection recreation and bulk historic comparison are separate activities.

Use the isolated PostgreSQL and Qdrant procedure above for the full backend suite. Keep
the DEV secrets and model configuration out of the test process and use FakeEmbeddings
and simulated LLM providers.

### Case comparison recovery

A completed indexing job whose point returns a different revision needs targeted repair.
Use the case command without `--comparison-only` to rebuild the point from the committed
case fields. Comparison retries are bounded and do not rewrite Qdrant. Later peer indexing
can reopen a comparison that recorded the peer as pending, even after an interrupted attempt.

A clinical save can supersede an indexing attempt while its HTTP write is in flight.
Use the targeted repair above if the old write reaches Qdrant after the newer vector.
The Block 1 test exercised this ordering with real Qdrant and retained the clinical
decision and historical evidence throughout. See `docs/T24_VERIFICATION.md`.

Text-based case summaries keep the case-document-v1 profile. Valid structured substance
lists use case-document-v2 in the same embedding space. Reindex a case with a legacy v1
profile that omitted a valid list. Empty or malformed lists provide no substance segment.


## Duplicate review and graph recovery (T23)

The DEV worker polls review work in PostgreSQL. Decisions and exclusions commit independently
of Redis. When Redis and the worker are back, polling rechecks the recorded pause and its
obligations. One Celery worker at concurrency 1 remains the supported setting. The checkpointer
session registration rejects simultaneous starts of the same article even if a second worker
is accidentally started. Keep the existing FIFO search completion topology.

Clinical visibility is independent of pause membership. Inspect the pair detail's versioned
responsibility and the original `case.created` audit events to diagnose blocked cases. With
missing or ambiguous creation runs, both open endpoints remain blocked for the pending pair.
Do not edit comparison origin or run provenance to move a case between queues.

For stuck work, inspect duplicate_pauses, duplicate_obligations, duplicate.pause_updated audit
events and the latest checkpoint of the same article thread. A pause with unresolved obligations
awaits review. For exhausted retries, diagnose the condition first. With the worker stopped and
no live lease or checkpoint connection, run `python -m app.requeue_duplicate_pause <pause_id>`
from the backend environment, or run the same command in the backend container. This is an
operator maintenance command and requires the application's database settings. It accepts a
failed, incomplete pause and verifies the latest checkpoint under the article execution
guard. An incompatible checkpoint is refused and preserved for investigation. For a compatible
checkpoint, the command audits the requeue, resets the bounded attempt budget and schedules
the existing generation. Restart the worker for polling. The command itself invokes no graph
nodes and sends no resume. A checkpoint that already consumed the generation is finalized
without another resume. No manual SQL edits are needed for a compatible pause.

Back up application data and LangGraph checkpoints before upgrading or rolling back.
Stop graph workers before running the migration or a rollback. A preserved execution
registration whose session no longer exists is examined by recovery on the next poll.
Rescheduling a pause must preserve the original cutoff and its obligations.
Migration 0014 refuses downgrade when T23 review or cutoff history exists. Application rollback
after pauses are in use also needs a checkpoint-compatible plan. Use the isolated PostgreSQL and
Qdrant procedure above for verification with synthetic inputs.

## Synthetic clinical review and Word reports

To approve cases in DEV, real ones included (ADR 0029), set
`SYNTHETIC_CLINICAL_APPROVAL_ENABLED=true` on the API. It defaults to false. The name is
historical: approval no longer depends on `cases.synthetic_fixture` nor on the screening and
extraction flags. DEV is the only environment of real use. Keep the
single worker at concurrency 1. The worker polls reports and clinical resumes
independently. See ADR 0023 for the workflow and release boundaries.
Use the isolated API's configured session secret of at least 32 characters.
Rotating it invalidates issued coverage disclosures. Populate the fixture marker
only through synthetic test setup; the API does not expose a setter.

The backend and worker must share the initialized `storage/reports` directory.
The report row distinguishes approval from file availability and records the
published file digest. Generation never requires a second clinical approval.
After diagnosing a failed or damaged report, run
`python -m app.requeue_case_report <report_id>` in the worker environment.
Use the worker's PostgreSQL connection settings and shared storage mount.
Supply the ID of the latest artifact after the storage cause has been resolved.
An intact artifact, work already pending or generating, an older artifact,
and an unknown ID all exit with status 2. Success prints `Queued report <id>`
and exits with status 0. Keep report polling enabled to generate the queued work.
The command schedules a new artifact version. Preserve the backed-up copy of
the original report where required. For expired attempts, inspect the database
row and lease before cleaning unreferenced files from the report directory.
Use `case.report_attempt_failed` to investigate a scheduled retry and
`case.report_failed` to investigate a terminal failure. Older failure events
with `new_value.state` set to `pending` describe retryable attempts. Explicit
recovery records `case.report_requeued` and success records `case.report_generated`.
The synthetic verification exercised one file in each inspection category and
confirmed that a restarted worker generated a new artifact from the original
approval after restarting PostgreSQL and Redis. See `docs/T24_VERIFICATION.md`.

The existing `python -m app.requeue_duplicate_pause <pause_id>` command reconciles
a failed clinical or duplicate generation against its real checkpoint. Use the
backend environment for the affected database and identify the pause ID, kind,
run, diagnostic and last audit event before running the command. The pause must
be incomplete and failed, with no lease or live checkpointer session for its article.
Exit code 0 means the same generation was queued with a fresh retry budget and
a `duplicate.pause_updated` event with outcome `requeued`. The Celery poller
continues preparation, waits for outstanding obligations, resumes a matching
interrupt, or finalizes a generation whose resume marker is already persisted.
The cohort, cutoff and committed decisions remain attached to that generation.
Inspect the worker and subsequent pause audit to confirm completion. Exit code 2
reports a refused recovery, including incompatible checkpoints and completed
generations. Investigate the diagnostic before retrying and keep checkpoint
tables and identifiers intact.

The checkpointer session registry coordinates ownership of the article. Its
PID and backend start time identify the PostgreSQL session. Losing that
session does not fence writes through other connections or external calls
already in progress. Keep the supported Celery worker at concurrency 1.
Migration 0015 refuses downgrade when T24 data cannot
be preserved. Deploying older code against a T24 database can misinterpret a
field explicitly removed by a reviewer.

## Activity log and exports

The existing Celery worker polls activity exports through Beat. Keep concurrency at 1.
Apply migration 0017 as the owner. Mount the same storage root in the API and worker with
permissions that allow both to access its `activity-exports` subdirectory. Files published on
Windows and served by another process also require compatible Windows ACLs.

DEV settings are `ACTIVITY_EXPORT_MAX_INTERVAL_DAYS` (31), `ACTIVITY_EXPORT_MAX_PENDING_PER_ROLE`
(8), `ACTIVITY_EXPORT_MAX_ROWS` (2000), `ACTIVITY_EXPORT_MAX_SNAPSHOT_BYTES` (2000000) and
`ACTIVITY_EXPORT_CAPTURE_TIMEOUT_MS` (10000). The HTTP request queues work in PostgreSQL.
The per-role queue limit covers both pending captures and exports with pending or generating formats.
An unavailable broker delays the worker wake-up. A rejected capture can be retried after its
cause is removed. Use the existing backend environment for the recovery commands.

```text
python -m app.requeue_activity_export 123
python -m app.requeue_activity_export 123 --format word
```

The first command requires an exhausted or expired capture without a committed snapshot.
The second queues a replacement from the existing snapshot when the selected format has failed,
its generation lease expired, or its published file fails verification. The unaffected format
keeps its existing version. Keep sufficient storage for versions and failed attempts.

After an interruption between rename and commit, inspect files that have no matching storage key
in `activity_export_artifacts`. Check generating leases and stop export processing while carrying
out manual storage maintenance. Also inspect temporary files left by interrupted writes.
The prototype has no automatic orphan cleanup or retention. Review retention and permissions with PV.

Download authorization is evaluated at the second database view after the bytes have been
buffered and verified. Later visibility changes affect subsequent requests. Request a new
capture when the current projection cannot attest an earlier snapshot. Operational recovery
checks the renderer and schema version before queuing a physical replacement.

## Help and technical support (T27)

Use a disposable, isolated DEV project with the example environment and
synthetic data only. Real data and activation outside the authorized DEV scope
are excluded. Support is disabled by default. Start Mailpit with the
support-mail profile while SUPPORT_ENABLED=false. After the network and peer
checks below pass, set SUPPORT_ENABLED=true, SUPPORT_SMTP_HOST=mailpit,
SUPPORT_SMTP_SENDER=literature-monitoring@example.invalid and
SUPPORT_SMTP_RECIPIENT=support@example.invalid. Run migration 0018 as owner.
Mailpit is pinned and attached only to the internal support-mail network. Its capture database is on the project mailpit-data volume with automatic message pruning disabled.
The SMTP port stays inside Docker. The inspection UI is configured for loopback at
MAILPIT_WEB_PORT. The worker also keeps the default network for its other services.
The subnet 172.30.27.0/28 is reserved for this DEV transport. Before enabling
support, check Docker IPAM and local/VM/VPN routes for overlaps. Docker rejects
an overlapping Docker network, while a host or VPN route needs a separate
check. Verify the worker's connected route to 172.30.27.2 and its membership
on the project's internal support-mail network. Check the operational identity
of the peer with Docker inspection: the expected Compose project and mailpit
service, pinned image, address 172.30.27.2 on the internal network as its only
network, and local readiness. Keep support disabled if the subnet, routes,
worker membership or Mailpit identity cannot be verified. Do not start a
sending worker outside this Compose topology.

The Linux container normally has a connected route for the /28, so packets to
the fixed IP use that interface even when the worker also has a default route.
With Mailpit stopped and the internal network intact, the attempt has no peer.
A numeric IP and synthetic envelope addresses do not authenticate the SMTP peer.
If the worker is detached from the internal network or put on another network,
the same IP can identify a different reachable service. The network layout,
not the transport process, supplies that isolation.
Keep credentials, forwarding, relay, external SMTP and real recipients out of this profile.

The support-mail profile enables the Mailpit service and does not enable ticket
intake or the poller by itself. With the example environment, support stays
disabled. The API can still accept tickets if support is explicitly enabled and
configured while Mailpit is missing, including when its profile was omitted.
In that case, the worker applies the existing bounded failure/retry behavior
while the configured internal network is intact. Enable support only after
confirming the service and network are present.

The API records a ticket before a worker can send it. Redis or Mailpit downtime
can delay processing while capacity remains available. A receipt is evidence of
acquisition. smtp_accepted is evidence of acceptance by Mailpit.
The five-second budget starts before process creation. The transport reserves
150 ms for termination and reaping. The child has an independent watchdog
against the same monotonic deadline. These bounds depend on OS scheduling. See T27_VERIFICATION.md for verification results.

### Recovery

Inspect the state and diagnostic without printing the stored description.
Stop every worker that can poll this database. In the relevant Compose project run:

    docker compose --profile support-mail stop worker
    docker compose --profile support-mail ps --status running worker

The second command must show no running worker. Confirm there are no other
workers or one-off senders connected to the database. A stopped container leaves
no SMTP processes from its process namespace. A lease expiry alone does not
establish that a send has stopped. Leave Mailpit available for reconciliation.
Run a one-off worker-environment command, with the same database configuration
and network, after the above checks:

    docker compose --profile support-mail run --rm --no-deps worker python -m app.recover_support_ticket UUID --worker-stopped --capture MAILPIT_CAPTURE_ID

Use the stored Message-ID to locate the capture. The command checks the raw
Message-ID against the stored stable identifier.
If evidence is insufficient, keep the ticket uncertain unless an authorized
operator explicitly accepts a possible duplicate. The resend command is:

    docker compose --profile support-mail run --rm --no-deps worker python -m app.recover_support_ticket UUID --worker-stopped --resend-accept-duplicate-risk

The command refuses active leases and already accepted tickets, checks the
global queue budget and preserves the original message content and previous
audit events. Restart the authorized worker after recovery. Missing capture
evidence does not establish failure to accept.

Only authorized DEV operators should access captures, the database or backups.
If restricted content is entered accidentally, restrict access and stop sending
from the affected environment. Notify the authorized PV/privacy owners through
the existing internal procedure and follow their instructions for handling the
ticket, its capture and backups. Keep content out of audit, issue reports and
logs. Retention and disposition of committed tickets and captures require
ratification. The prototype schedules no automatic ticket deletion.

Docker Desktop may suppress the loopback publication on this internal network.
Keep the network isolated. After stopping the worker, use a one-off command in
its environment to look up the exact Message-ID (omit angle brackets):

    docker compose --profile support-mail run --rm --no-deps worker python -c "import json,sys,urllib.parse,urllib.request; key=sys.argv[1]; query=urllib.parse.urlencode({'query':'message-id:'+key}); response=urllib.request.urlopen('http://172.30.27.2:8025/api/v1/search?'+query,timeout=3); print([(m['ID'],m['MessageID']) for m in json.load(response)['messages'] if m['MessageID'].strip('<>')==key])" MESSAGE_ID

This lists capture IDs and matching Message-IDs without printing message bodies.
The internal endpoint /api/v1/message/CAPTURE_ID/raw is available for inspection
by authorized operators. Use the capture ID with the reconciliation command
above. The internal API is sufficient for recovery on Windows without a browser
UI, HTTP proxy or additional port.
