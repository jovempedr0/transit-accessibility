#!/usr/bin/env bash
# Daily archiving of the Tisséo static GTFS (macOS LaunchAgent).
#
# Tisséo republishes the feed every day at 4:15 (Paris) with a rolling window of
# ~5 weeks. Each version is ephemeral: without a daily capture, the rentrée
# timetable passes and vanishes. Runs at 08:30 local time — after publication —
# and deduplicates by hash, so extra runs are harmless.
#
# Usage:
#   ./gtfs_archive_service.sh install   # (re)write the plist for this machine
#   ./gtfs_archive_service.sh start     # load + start
#   ./gtfs_archive_service.sh stop      # stop + unload
#   ./gtfs_archive_service.sh status    # loaded? last archive?
#   ./gtfs_archive_service.sh run       # run now, in the foreground
#   ./gtfs_archive_service.sh logs      # latest output
set -euo pipefail

LABEL="com.toulouse.gtfs.archive"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
UID_N="$(id -u)"
HERE="$(cd "$(dirname "$0")" && pwd)"          # scripts/services
SCRIPTS="$(cd "$HERE/.." && pwd)"              # scripts
ROOT="$(cd "$SCRIPTS/.." && pwd)"
PY="$ROOT/.venv/bin/python"
SCRIPT="$SCRIPTS/acquisition/archive_gtfs_static.py"
ARCHIVE="$ROOT/data/Toulouse/raw/gtfs_archive"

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
        <string>$SCRIPT</string>
    </array>
    <key>WorkingDirectory</key><string>$ROOT</string>
    <key>StartCalendarInterval</key>
    <dict>
        <key>Hour</key><integer>8</integer>
        <key>Minute</key><integer>30</integer>
    </dict>
    <key>RunAtLoad</key><true/>
    <key>StandardOutPath</key><string>$ROOT/data/Toulouse/gtfs_archive.out.log</string>
    <key>StandardErrorPath</key><string>$ROOT/data/Toulouse/gtfs_archive.err.log</string>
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
    echo "started ($LABEL) — daily at 08:30, plus once now"
    ;;
  stop)
    launchctl bootout "gui/$UID_N/$LABEL" 2>/dev/null && echo "stopped" || echo "was not loaded"
    ;;
  run)
    "$PY" "$SCRIPT"
    ;;
  status)
    if launchctl print "gui/$UID_N/$LABEL" >/tmp/_gtfsarch 2>/dev/null; then
      echo "LOADED & scheduled (daily 08:30)"
      grep -E "last exit code|runs =" /tmp/_gtfsarch | sed 's/^/  /'
      rm -f /tmp/_gtfsarch
    else
      echo "NOT loaded. Run: $0 install && $0 start"
    fi
    n=$(find "$ARCHIVE" -name 'Tisseo_GTFS_*.zip' 2>/dev/null | wc -l | tr -d ' ')
    echo "  $n version(s) archived"
    if [ -f "$ARCHIVE/manifest.csv" ]; then
      tail -1 "$ARCHIVE/manifest.csv" | awk -F, '{
        printf "  latest: valid %s -> %s, %s term weekday(s)\n", $3, $4, $7 }'
      awk -F, 'NR>1 && $7+0 >= 5 {found=1} END {
        if (found) print "  *** a usable term-time feed IS archived — reprocess ***"
        else print "  (still no feed with >= 5 term-time weekdays)" }' "$ARCHIVE/manifest.csv"
    fi
    ;;
  logs)
    tail -n 20 "$ROOT/data/Toulouse/gtfs_archive.out.log" 2>/dev/null || echo "no output yet"
    echo "--- errors ---"
    tail -n 10 "$ROOT/data/Toulouse/gtfs_archive.err.log" 2>/dev/null || echo "(none)"
    ;;
  *)
    echo "usage: $0 {install|start|stop|run|status|logs}"; exit 1 ;;
esac
