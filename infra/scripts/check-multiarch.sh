#!/bin/sh
# Check that every image used by the DEV stack is published for linux/amd64 AND linux/arm64
# (Windows + WSL2 and macOS Apple Silicon). Plan section 3.2, ticket T03.
#
# Usage: infra/scripts/check-multiarch.sh [extra-image ...]
# Images are read from infra/docker-compose.yml (with infra/.env.example, so no .env is needed),
# plus the candidate images below for services not yet in the compose file, plus any argument.
# Needs network access and docker buildx; no image is pulled. Exit code 1 if any image fails.
set -eu
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

# Check the inputs to the local backend build as well as the future scraper image.
BACKEND_IMAGES="$(sed -n -e 's/^FROM \([^ ]*\).*/\1/p' -e 's/^COPY --from=\([^ ]*\).*/\1/p' "$ROOT/../backend/Dockerfile")"
CANDIDATES="unclecode/crawl4ai:0.9.6 $BACKEND_IMAGES"

compose_images="$(docker compose --env-file "$ROOT/.env.example" -f "$ROOT/docker-compose.yml" config --images)"

failed=0
for image in $compose_images $CANDIDATES "$@"; do
  # This image is built locally from the Dockerfile inputs checked above.
  [ "$image" != "literature-monitoring-backend:dev" ] || continue
  if ! raw="$(docker buildx imagetools inspect --raw "$image" 2>&1)"; then
    printf 'FAIL  %-55s cannot inspect: %s\n' "$image" "$(printf '%s' "$raw" | head -n 1)"
    failed=1
    continue
  fi
  missing=""
  for arch in amd64 arm64; do
    printf '%s' "$raw" | grep -Eq "\"architecture\": *\"$arch\"" || missing="$missing $arch"
  done
  if [ -n "$missing" ]; then
    printf 'FAIL  %-55s missing:%s\n' "$image" "$missing"
    failed=1
  else
    printf 'OK    %-55s amd64 arm64\n' "$image"
  fi
done

exit "$failed"
