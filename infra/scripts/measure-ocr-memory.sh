#!/bin/sh
# Measure the peak memory of the ocr service (docling-serve) while it converts PDF files. Ticket T03.
# Same command on Windows (Git Bash or WSL2 shell) and macOS.
#
# Usage: infra/scripts/measure-ocr-memory.sh file.pdf [more.pdf ...]
# Needs the stack running (see infra/README.md) and curl. The ocr container is RESTARTED before each
# file so that every peak is measured from a cold start (the first conversion also loads the models).
# Reported per file:
#   stats peak  highest "docker stats" sample (about one every 2 s, can miss short spikes)
#   cgroup peak kernel high-water mark since the restart (includes file cache; "n/a" if unsupported)
set -eu
# awk must read "2.5" as a decimal, also on machines with a comma-decimal locale.
export LC_ALL=C
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
[ "$#" -gt 0 ] || { echo "usage: $0 file.pdf [more.pdf ...]" >&2; exit 2; }

compose() { docker compose -f "$ROOT/docker-compose.yml" "$@"; }
container="$(compose ps -q ocr)"
[ -n "$container" ] || { echo "ocr is not running: start the stack first" >&2; exit 1; }
base="http://$(compose port ocr 5001)"

samples="$(mktemp)"
sampler=""
cleanup() { [ -z "$sampler" ] || kill "$sampler" 2>/dev/null || true; rm -f "$samples"; }
trap cleanup EXIT INT TERM

to_mib() { awk '{ v = $1 + 0; if ($1 ~ /GiB/) v *= 1024; else if ($1 ~ /KiB/) v /= 1024; if (v > m) m = v } END { printf "%d", m }'; }
json_field() { sed -n "s/.*\"$1\": *\"\([^\"]*\)\".*/\1/p"; }

failed=0
for pdf in "$@"; do
  [ -f "$pdf" ] || { echo "not a file: $pdf" >&2; exit 2; }
  compose restart ocr >/dev/null 2>&1
  compose up -d --wait ocr >/dev/null 2>&1

  : > "$samples"
  ( while :; do docker stats --no-stream --format '{{.MemUsage}}' "$container" >> "$samples" 2>/dev/null || true; done ) &
  sampler=$!

  started=$(date +%s)
  task="$(curl -sS -F "files=@$pdf;type=application/pdf" -F "to_formats=md" -F "do_ocr=true" \
    "$base/v1/convert/file/async" | json_field task_id)"
  status="not_submitted"
  while [ -n "$task" ]; do
    status="$(curl -sS "$base/v1/status/poll/$task?wait=5" 2>/dev/null | json_field task_status)" || status=""
    case "$status" in
      pending | started) sleep 2 ;;
      *) break ;;
    esac
  done
  seconds=$(($(date +%s) - started))
  chars=0
  [ "$status" != "success" ] || chars="$(curl -sS "$base/v1/result/$task" | wc -c | tr -d ' ')"

  kill "$sampler" 2>/dev/null || true
  wait "$sampler" 2>/dev/null || true
  sampler=""

  stats_peak="$(to_mib < "$samples")"
  cgroup="$(docker exec "$container" sh -c 'cat /sys/fs/cgroup/memory.peak' 2>/dev/null || true)"
  [ -z "$cgroup" ] && cgroup="n/a" || cgroup="$((cgroup / 1048576)) MiB"
  oom="$(docker inspect --format '{{.State.OOMKilled}}' "$container")"

  printf '%s: status=%s time=%ss stats_peak=%s MiB cgroup_peak=%s oom_killed=%s result_bytes=%s\n' \
    "$(basename "$pdf")" "${status:-connection_lost}" "$seconds" "$stats_peak" "$cgroup" "$oom" "$chars"
  [ "$status" = "success" ] || failed=1
done
exit "$failed"
