# infra

DEV stack. Run everything from the repo root.

## Services (T02)

| Service | Image | Host port | Healthcheck | Memory limit |
|---|---|---|---|---|
| postgres | `postgres:17` | 5432 | `pg_isready` | 1g |
| qdrant | `qdrant/qdrant:v1.20.3` | 6333 | `/readyz` | 1g |
| redis | `redis:7-alpine` | 6379 | `redis-cli ping` | 256m |
| ocr | `quay.io/docling-project/docling-serve-cpu:v1.41.0` | 5001 | `/health` | 4g (`OCR_MEM_LIMIT`) |

All images are multi-arch (amd64 + arm64, checked with `docker buildx imagetools inspect`). Ports are bound
to `127.0.0.1` only. Memory limits are provisional until T03. backend, worker, scraper and frontend join the
compose file in T04, T07, T08 and T10.

## Usage

```sh
cp infra/.env.example infra/.env
infra/scripts/init-storage.sh
docker compose -f infra/docker-compose.yml up -d --wait
docker compose -f infra/docker-compose.yml ps
infra/scripts/reset.sh          # wipes postgres/qdrant/redis volumes, asks first
```

## Database roles

`postgres/init/01-roles.sh` runs once on an empty volume. `POSTGRES_OWNER_*` is the owner (Alembic
migrations); `POSTGRES_APP_*` is the application role (backend, worker): not superuser, no DDL, DML on tables
the owner creates. T05 revokes UPDATE/DELETE on `audit_events` and adds the blocking trigger.
Changing the passwords in `.env` after the first start has no effect: run `reset.sh`.

## Storage

`STORAGE_PATH` (default `../storage`, relative to `infra/`) is the bind-mounted folder with the layout of
plan section 7.4. `init-storage.sh` creates it. backend, worker and scraper mount it as `/storage` when they
are added; no current service needs it.

## Files

`docker-compose.yml` · `.env.example` · `postgres/init/` · `scripts/` (`init-storage.sh`, `seed.sh` placeholder, `reset.sh`).
