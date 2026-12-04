# ADR 0002 – DEV infrastructure (docker compose)

- Status: accepted
- Date: 2026-12-02
- Ticket: T02, updated by T03 and by the T03/T04 review (T05 branch)

## Decisions

- **Single compose file** `infra/docker-compose.yml`, project name `literature-monitoring`, launched from the repo
  root with `-f`. Variables come from `infra/.env` (template: `infra/.env.example`, as in plan §5). Required variables
  use `${VAR:?}` so a missing `.env` fails loudly.
- **Pinned multi-arch images** (amd64 + arm64 verified with `docker buildx imagetools inspect`): `postgres:17`,
  `redis:7-alpine`, `qdrant/qdrant:v1.20.3`, `quay.io/docling-project/docling-serve-cpu:v1.41.0`. No `latest`.
  Bump deliberately, one image per PR.
- **Healthchecks** on every service; consumers will use `depends_on: condition: service_healthy`.
  Qdrant's image has no curl/wget, so its check uses bash `/dev/tcp`.
- **Ports bound to 127.0.0.1**; the host port of each service is overridable from `.env`.
- **Memory limits** (`mem_limit`): backend 512m (idle about 73 MiB), migrate 256m, postgres 512m, qdrant 512m, redis 128m, ocr 4g. See "Measurements (T03)".
- **Database roles**: the image's initial user is the owner (migrations); `postgres/init/01-roles.sh` creates a
  non-superuser app role with default DML privileges on owner-created tables and no DDL. T05 adds the
  `audit_events` revoke and trigger. Verified: app role can INSERT/UPDATE/DELETE but gets
  "permission denied for schema public" on CREATE TABLE.
- **Storage**: bind mount path `STORAGE_PATH` (default `../storage`, relative). No current service mounts it;
  backend, worker and scraper do from T04/T07/T08. `init-storage.sh` creates the plan §7.4 tree.
- **Named volumes** for postgres, qdrant and redis data. `scripts/reset.sh` wipes them after explicit
  confirmation and never touches the storage folder.

## Measurements (T03)

Windows 11, Docker Desktop on WSL2, VM with 8 CPUs and 7.6 GiB (default, no `.wslconfig`), docling-serve CPU
v1.41.0, default OCR engine (RapidOCR), cold container per file, `infra/scripts/measure-ocr-memory.sh`.
Test documents: public arXiv paper 1706.03762 (native, 15 pages), the same paper rendered to 200 dpi grayscale
images (scanned) and that scan repeated three times (45 pages). The 15-page runs had a 7g limit, the 45-page run 4g.

| Document | Time | Peak (cgroup) | OOM killed |
|---|---|---|---|
| native, 15 pages | 59 s | 2.2 GiB | no |
| scanned, 15 pages | 123 s | 2.7 GiB | no |
| scanned, 45 pages | 339 s | 3.0 GiB | no |

Idle: ocr 793 MiB, qdrant 114 MiB, postgres 49 MiB, redis 5 MiB. Only idle use was measured for the last three,
so their limits are a margin over idle, to be revisited when they carry data.

macOS Apple Silicon, Docker Desktop VM with 10 CPUs and 7.7 GiB, same image, script and documents, 4g limit:

| Document | Time | Peak (cgroup) | OOM killed |
|---|---|---|---|
| native, 15 pages | 25 s | 2.5 GiB | no |
| scanned, 15 pages | 55 s | 3.0 GiB | no |
| scanned, 45 pages | 173 s | 3.4 GiB | no |

Idle: ocr 853 MiB, qdrant 248 MiB, backend 73 MiB, postgres 21 MiB, redis 10 MiB.

- `ocr` stays at **4g**: the highest peak is about 85% of it (macOS).
- **Not measured**: documents over 45 pages, concurrent conversions, OCR text quality.
- **For T09**: use the asynchronous API. The 15-page scan took longer than docling-serve's default synchronous wait
  (120 s). Send one document at a time to `ocr`.
- Multi-arch also verified for the later base images: `unclecode/crawl4ai:0.9.6` and `python:3.12-slim`. T08 can
  build the scraper on the official Crawl4AI image.

**Superseded by ADR 0008 (T09):** `ocr` is now limited to 3g and PDFs are converted a few pages at a time.

## Plan B for OCR (not triggered)

Switch if docling is OOM-killed at its limit on real articles on either platform, or if its time per page is not
acceptable. The change stays behind `OcrClient`: a second implementation reads the text layer with PyMuPDF and
sends pages without one to Tesseract; it must return the same page and position references. It drops the layout
and table models, and needs approval first (new libraries; PyMuPDF is AGPL or commercially licensed).

## Consequences

The first start pulls about 8 GB, mostly the docling image (7.4 GB). Password changes in `.env` need a reset because
the roles are created only on an empty volume.
