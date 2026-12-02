#!/usr/bin/env bash
# Manage the durable VéloToulouse GBFS collector (macOS LaunchAgent).
# It runs collect_velo.py every 60s, all day, surviving logout/reboot.
#
# Usage:
#   ./velo_collector_service.sh install   # (re)write the plist for this machine
#   ./velo_collector_service.sh start     # load + start the agent
#   ./velo_collector_service.sh stop      # stop + unload the agent
#   ./velo_collector_service.sh status    # is it running? last snapshot?
#   ./velo_collector_service.sh logs      # tail the collector output
#   ./velo_collector_service.sh count     # how many snapshots collected
set -euo pipefail

LABEL="com.toulouse.velo.collector"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
UID_N="$(id -u)"
HERE="$(cd "$(dirname "$0")" && pwd)"          # scripts/services
SCRIPTS="$(cd "$HERE/.." && pwd)"              # scripts
ROOT="$(cd "$SCRIPTS/.." && pwd)"
VELODIR="$ROOT/data/Toulouse/raw/velotoulouse"
PY="$ROOT/.venv/bin/python"

write_plist() {
  mkdir -p "$HOME/Library/LaunchAgents" "$ROOT/data/Toulouse"
  cat > "$PLIST" <<PLISTEOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>$LABEL</string>
    <key>ProgramArguments</key>
    <array>
        <string>$PY</string>
        <string>$SCRIPTS/acquisition/collect_velo.py</string>
    </array>
    <key>WorkingDirectory</key><string>$ROOT</string>
    <key>StartInterval</key><integer>60</integer>
    <key>RunAtLoad</key><true/>
    <key>StandardOutPath</key><string>$ROOT/data/Toulouse/velo_collector.out.log</string>
    <key>StandardErrorPath</key><string>$ROOT/data/Toulouse/velo_collector.err.log</string>
</dict>
</plist>
PLISTEOF
  echo "wrote $PLIST"
}

case "${1:-status}" in
  install)
    write_plist
    echo "now run: $0 start"
    ;;
  start)
    [ -f "$PLIST" ] || write_plist
    launchctl bootout "gui/$UID_N/$LABEL" 2>/dev/null || true
    launchctl bootstrap "gui/$UID_N" "$PLIST"
    echo "started ($LABEL)"
    ;;
  stop)
    launchctl bootout "gui/$UID_N/$LABEL" 2>/dev/null && echo "stopped" || echo "was not loaded"
    ;;
  status)
    if launchctl print "gui/$UID_N/$LABEL" >/tmp/_velo_status 2>/dev/null; then
      echo "LOADED & scheduled (runs every 60s)"
      grep -E "last exit code|runs =" /tmp/_velo_status | sed 's/^/  /'
      last=$(ls -t "$VELODIR"/status_*.parquet 2>/dev/null | head -1)
      [ -n "$last" ] && echo "  last snapshot: $(basename "$last")"
      rm -f /tmp/_velo_status
    else
      echo "NOT loaded (stopped). Run: $0 install && $0 start"
    fi
    ;;
  logs)
    tail -n 15 "$ROOT/data/Toulouse/velo_collector.out.log" 2>/dev/null || echo "no output yet"
    echo "--- errors ---"
    tail -n 15 "$ROOT/data/Toulouse/velo_collector.err.log" 2>/dev/null || echo "(none)"
    ;;
  count)
    n=$(find "$VELODIR" -name 'status_2*.parquet' 2>/dev/null | wc -l | tr -d ' ')
    d=$(find "$VELODIR" -name 'status_daily_*.parquet' 2>/dev/null | wc -l | tr -d ' ')
    echo "$n live snapshots + $d consolidated day(s)"
    ;;
  consolidate)
    shift || true
    "$PY" "$SCRIPTS/processing/consolidate_velo.py" "$@"
    ;;
  *)
    echo "usage: $0 {install|start|stop|status|logs|count|consolidate}"; exit 1 ;;
esac
