#!/bin/sh
# Create the storage folder tree (plan section 7.4). Run from anywhere.
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# A STORAGE_PATH already in the environment wins (a separate local stack, T28); else infra/.env.
if [ -z "$STORAGE_PATH" ] && [ -f "$ROOT/.env" ]; then
  STORAGE_PATH="$(sed -n 's/^STORAGE_PATH=//p' "$ROOT/.env")"
fi
DEST="$ROOT/${STORAGE_PATH:-../storage}"
mkdir -p "$DEST/raw" "$DEST/extracted" "$DEST/reports" "$DEST/exports/runs" "$DEST/exports/logs"
echo "Storage ready: $DEST"
