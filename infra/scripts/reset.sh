#!/bin/sh
# Wipe the DEV stack: containers and the named volumes (postgres, qdrant, redis).
# The storage bind mount is NOT touched: delete it by hand if you want a clean slate.
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if [ "$1" != "--yes" ]; then
  printf "This deletes ALL database, vector and queue data of the DEV stack. Type 'reset' to continue: "
  read -r answer
  [ "$answer" = "reset" ] || { echo "Aborted."; exit 1; }
fi
docker compose -f "$ROOT/docker-compose.yml" down -v
