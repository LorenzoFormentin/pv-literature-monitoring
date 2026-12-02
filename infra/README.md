# infra

DEV stack. Run everything from the repo root.

## Services (T02)

| Service | Image | Host port | Healthcheck | Memory limit |
|---|---|---|---|---|
| postgres | `postgres:17` | 5432 | `pg_isready` | 512m |
| qdrant | `qdrant/qdrant:v1.20.3` | 6333 | `/readyz` | 512m |
| redis | `redis:7-alpine` | 6379 | `redis-cli ping` | 128m |
| ocr | `quay.io/docling-project/docling-serve-cpu:v1.41.0` | 5001 | `/health` | 4g (`OCR_MEM_LIMIT`) |

All images are multi-arch (amd64 + arm64): `infra/scripts/check-multiarch.sh` verifies it, locally and in CI.
Ports are bound to `127.0.0.1` only. Memory limits are explained in ADR 0002. backend, worker, scraper and frontend join the
compose file in T04, T07, T08 and T10.

## Usage

```sh
cp infra/.env.example infra/.env
infra/scripts/init-storage.sh
docker compose -f infra/docker-compose.yml up -d --wait
docker compose -f infra/docker-compose.yml ps
infra/scripts/reset.sh          # wipes postgres/qdrant/redis volumes, asks first
```

## Machine requirements

Give Docker at least **10 GB of RAM** (host with 16 GB): the limits above add up to about 5.1 GiB and backend,
worker, scraper and frontend still have to fit. The first start downloads about 8 GB (22 minutes on the test PC).

- **Windows (WSL2):** the default VM gets half of the host RAM. Create `%UserProfile%\.wslconfig` with the lines
  below, then run `wsl --shutdown` and restart Docker Desktop.

  ```ini
  [wsl2]
  memory=10GB
  ```

- **macOS (Apple Silicon):** Docker Desktop > Settings > Resources > Memory limit: 10 GB.

## Platform check (T03)

Run from Git Bash (Windows) or a terminal (macOS), after the Usage steps above:

1. `docker compose -f infra/docker-compose.yml ps`: all four services are `healthy`.
2. `infra/scripts/check-multiarch.sh`: every line is `OK`.
3. `infra/scripts/measure-ocr-memory.sh native.pdf scanned.pdf` with one text PDF and one scanned PDF:
   `status=success` and `oom_killed=false`. Add the figures to ADR 0002.
4. `git ls-files --eol infra`: the shell scripts show `i/lf w/lf`.
5. `storage/` exists at the repo root and you can create and delete a file in it.

Windows 11 + Docker Desktop (WSL2): steps 1-5 passed from Git Bash. macOS: **not run yet**.
Bind mount permissions inside a container can only be checked once a service mounts `storage/` (T04/T07).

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

`docker-compose.yml` · `.env.example` · `postgres/init/` · `scripts/` (`init-storage.sh`, `seed.sh` placeholder, `reset.sh`,
`check-multiarch.sh`, `measure-ocr-memory.sh`).
