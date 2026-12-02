#!/usr/bin/env bash
# Continuously snapshot the GTFS-RT delay feed to build the training time series.
# Usage:  ./run_collector_loop.sh [interval_seconds]   (default 90)
# Stop with Ctrl-C. For unattended runs use cron instead, e.g.:
#   * * * * * cd /path/to/repo && .venv/bin/python scripts/acquisition/collect_gtfs_rt.py >> data/Toulouse/rt.log 2>&1
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
INTERVAL="${1:-90}"
echo "Collecting GTFS-RT every ${INTERVAL}s. Ctrl-C to stop."
while true; do
  .venv/bin/python scripts/acquisition/collect_gtfs_rt.py || echo "fetch failed, retrying next tick"
  sleep "$INTERVAL"
done
