#!/usr/bin/env bash
# Manage the durable GTFS-RT collector (macOS LaunchAgent).
# It runs collect_gtfs_rt.py every 60s, all day, surviving logout/reboot.
#
# Usage:
#   ./collector_service.sh start     # load + start the agent
#   ./collector_service.sh stop      # stop + unload the agent
#   ./collector_service.sh status    # is it running? last exit code?
#   ./collector_service.sh logs      # tail the collector output
#   ./collector_service.sh count     # how many snapshots collected
#   ./collector_service.sh consolidate  # run the daily cut now (past days only)
set -euo pipefail

LABEL="com.toulouse.gtfsrt.collector"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
UID_N="$(id -u)"
HERE="$(cd "$(dirname "$0")" && pwd)"          # scripts/services
ROOT="$(cd "$HERE/../.." && pwd)"
RTDIR="$ROOT/data/Toulouse/raw/gtfs_rt"

case "${1:-status}" in
  start)
    launchctl bootout "gui/$UID_N/$LABEL" 2>/dev/null || true
    launchctl bootstrap "gui/$UID_N" "$PLIST"
    echo "started ($LABEL)"
    ;;
  stop)
    launchctl bootout "gui/$UID_N/$LABEL" 2>/dev/null && echo "stopped" || echo "was not loaded"
    ;;
  status)
    if launchctl print "gui/$UID_N/$LABEL" >/tmp/_col_status 2>/dev/null; then
      echo "LOADED & scheduled (runs every 60s)"
      grep -E "last exit code|runs =" /tmp/_col_status | sed 's/^/  /'
      last=$(ls -t "$RTDIR"/*.parquet 2>/dev/null | head -1)
      [ -n "$last" ] && echo "  last snapshot: $(basename "$last")"
      rm -f /tmp/_col_status
    else
      echo "NOT loaded (stopped). Run: $0 start"
    fi
    ;;
  logs)
    tail -n 15 "$ROOT/data/Toulouse/collector.out.log" 2>/dev/null || echo "no output yet"
    echo "--- errors ---"
    tail -n 15 "$ROOT/data/Toulouse/collector.err.log" 2>/dev/null || echo "(none)"
    ;;
  count)
    n=$(find "$RTDIR" -name 'trip_updates_*.parquet' 2>/dev/null | wc -l | tr -d ' ')
    d=$(find "$ROOT/data/Toulouse/gtfs_rt_daily" -name 'trip_updates_*.parquet' 2>/dev/null | wc -l | tr -d ' ')
    echo "$n live snapshots + $d consolidated day(s)"
    ;;
  consolidate)
    "$ROOT/.venv/bin/python" "$HERE/../processing/consolidate_daily.py"
    ;;
  *)
    echo "usage: $0 {start|stop|status|logs|count|consolidate}"; exit 1 ;;
esac
