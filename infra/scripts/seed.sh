#!/bin/sh
# Register the DEV pilot sources and the example products through the API (stack must be up).
# Run from anywhere; needs python3 and infra/.env. Safe to run again.
exec python3 "$(dirname "$0")/seed.py"
