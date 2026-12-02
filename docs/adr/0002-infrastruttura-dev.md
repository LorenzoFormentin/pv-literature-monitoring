# ADR 0002 – DEV infrastructure (docker compose)

- Status: accepted
- Date: 2026-12-02
- Ticket: T02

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
- **Provisional memory limits** (`mem_limit`): postgres 1g, qdrant 1g, redis 256m, ocr 4g. T03 replaces them with
  measured values. Idle docling uses about 0.85 GiB on macOS.
- **Database roles**: the image's initial user is the owner (migrations); `postgres/init/01-roles.sh` creates a
  non-superuser app role with default DML privileges on owner-created tables and no DDL. T05 adds the
  `audit_events` revoke and trigger. Verified: app role can INSERT/UPDATE/DELETE but gets
  "permission denied for schema public" on CREATE TABLE.
- **Storage**: bind mount path `STORAGE_PATH` (default `../storage`, relative). No current service mounts it;
  backend, worker and scraper do from T04/T07/T08. `init-storage.sh` creates the plan §7.4 tree.
- **Named volumes** for postgres, qdrant and redis data. `scripts/reset.sh` wipes them after explicit
  confirmation and never touches the storage folder.

## Consequences

The first start pulls about 8 GB, mostly the docling image (7.4 GB). Password changes in `.env` need a reset because
the roles are created only on an empty volume.
