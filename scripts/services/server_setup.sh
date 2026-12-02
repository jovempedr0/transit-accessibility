#!/usr/bin/env bash
# Unattended acquisition on a Linux server — Toulouse + Brno (systemd user units).
#
# Single entry point for the server. Replaces linux_collector_setup.sh, which
# only knew about the Vélô collector and about Toulouse.
#
# Installs, per city, three templated units:
#   pt-rt@<city>          every 60s   one GTFS-RT snapshot
#   pt-alerts@<city>      every 5min  service alerts, written only when they change
#   pt-archive@<city>     daily       archive a distinct static GTFS version (deduped)
#   pt-consolidate@<city> daily       merge yesterday's snapshots into one parquet
# plus, for Toulouse only:
#   pt-velo               every 60s   VéloToulouse GBFS snapshot
#
# Timers fire in **UTC** deliberately: the server's own timezone is irrelevant
# and may differ from either city's. The scripts decide what a "local day" is
# from the city (Europe/Paris, Europe/Prague), not from the process clock.
#
# Daily timers are Persistent=true — after a reboot or downtime a missed run
# fires on the next boot. For the Tisséo archive that is the whole point: each
# published feed version is ephemeral (rolling ~5-week window, replaced daily),
# so a silently skipped day is a timetable lost for good.
#
# Usage (on the server, inside the project):
#   ./scripts/services/server_setup.sh install      # write units, enable lingering
#   ./scripts/services/server_setup.sh start        # start everything
#   ./scripts/services/server_setup.sh status       # timers, next runs, data counts
#   ./scripts/services/server_setup.sh logs [unit]  # journald output
#   ./scripts/services/server_setup.sh stop         # stop everything
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"          # scripts/services
SCRIPTS="$(cd "$HERE/.." && pwd)"              # scripts
ROOT="$(cd "$SCRIPTS/.." && pwd)"              # repo root
PY="$ROOT/.venv/bin/python"
UDIR="$HOME/.config/systemd/user"

CITIES=(Toulouse Brno)
RT_UNITS=()
for c in "${CITIES[@]}"; do
  RT_UNITS+=("pt-rt@$c" "pt-alerts@$c" "pt-archive@$c" "pt-consolidate@$c")
done
ALL_UNITS=("${RT_UNITS[@]}" "pt-velo")

write_units() {
  mkdir -p "$UDIR"

  # --- GTFS-RT collector (templated on the city) ----------------------------
  cat > "$UDIR/pt-rt@.service" <<EOF
[Unit]
Description=GTFS-RT snapshot (%i)

[Service]
Type=oneshot
WorkingDirectory=$ROOT
ExecStart=$PY $SCRIPTS/acquisition/collect_gtfs_rt.py --city %i
EOF
  cat > "$UDIR/pt-rt@.timer" <<EOF
[Unit]
Description=Collect GTFS-RT for %i every 60s

[Timer]
Unit=pt-rt@%i.service
OnBootSec=30
OnUnitActiveSec=60
AccuracySec=5

[Install]
WantedBy=timers.target
EOF

  # --- Service alerts -------------------------------------------------------
  # Every 5 min, not every 60s: the collector only writes when the alert set
  # actually changes, and disruptions move on the scale of hours. Polling faster
  # would just cost requests to learn nothing.
  cat > "$UDIR/pt-alerts@.service" <<EOF
[Unit]
Description=Service alerts snapshot (%i)

[Service]
Type=oneshot
WorkingDirectory=$ROOT
ExecStart=$PY $SCRIPTS/acquisition/collect_alerts.py --city %i
EOF
  cat > "$UDIR/pt-alerts@.timer" <<EOF
[Unit]
Description=Collect service alerts for %i every 5 min

[Timer]
Unit=pt-alerts@%i.service
OnBootSec=90
OnUnitActiveSec=300
AccuracySec=30

[Install]
WantedBy=timers.target
EOF

  # --- Static GTFS archiver -------------------------------------------------
  # 06:00 UTC = 08:00 Paris / Prague in summer: after Tisséo's 04:15 republish,
  # and harmless for Brno (weekly feed, deduped by hash, so extra runs no-op).
  cat > "$UDIR/pt-archive@.service" <<EOF
[Unit]
Description=Archive a distinct static GTFS version (%i)

[Service]
Type=oneshot
WorkingDirectory=$ROOT
ExecStart=$PY $SCRIPTS/acquisition/archive_gtfs_static.py --city %i
EOF
  cat > "$UDIR/pt-archive@.timer" <<EOF
[Unit]
Description=Daily static GTFS archive for %i

[Timer]
Unit=pt-archive@%i.service
OnCalendar=*-*-* 06:00:00 UTC
Persistent=true
RandomizedDelaySec=300

[Install]
WantedBy=timers.target
EOF

  # --- Daily consolidation --------------------------------------------------
  # 01:30 UTC = 03:30 local in both cities (CEST), so the local day being
  # consolidated is always already closed. The script never touches today.
  cat > "$UDIR/pt-consolidate@.service" <<EOF
[Unit]
Description=Consolidate completed local days of GTFS-RT (%i)

[Service]
Type=oneshot
WorkingDirectory=$ROOT
ExecStart=$PY $SCRIPTS/processing/consolidate_daily.py --city %i
EOF
  cat > "$UDIR/pt-consolidate@.timer" <<EOF
[Unit]
Description=Daily GTFS-RT consolidation for %i

[Timer]
Unit=pt-consolidate@%i.service
OnCalendar=*-*-* 01:30:00 UTC
Persistent=true

[Install]
WantedBy=timers.target
EOF

  # --- VéloToulouse (no Brno equivalent configured) -------------------------
  cat > "$UDIR/pt-velo.service" <<EOF
[Unit]
Description=VeloToulouse GBFS snapshot

[Service]
Type=oneshot
WorkingDirectory=$ROOT
ExecStart=$PY $SCRIPTS/acquisition/collect_velo.py
EOF
  cat > "$UDIR/pt-velo.timer" <<EOF
[Unit]
Description=Collect VeloToulouse every 60s

[Timer]
OnBootSec=30
OnUnitActiveSec=60
AccuracySec=5

[Install]
WantedBy=timers.target
EOF

  echo "wrote units to $UDIR"
}

case "${1:-status}" in
  install)
    [ -x "$PY" ] || { echo "missing venv at $PY — see docs/deploy_server.md"; exit 1; }
    write_units
    # Without lingering, user timers stop the moment the SSH session ends.
    loginctl enable-linger "$USER" 2>/dev/null || true
    systemctl --user daemon-reload
    echo "installed. now run: $0 start"
    ;;
  start)
    for u in "${ALL_UNITS[@]}"; do
      systemctl --user enable --now "$u.timer"
      echo "  started $u.timer"
    done
    ;;
  stop)
    for u in "${ALL_UNITS[@]}"; do
      systemctl --user disable --now "$u.timer" 2>/dev/null && echo "  stopped $u.timer" || true
    done
    ;;
  status)
    systemctl --user list-timers 'pt-*' --all --no-pager 2>/dev/null || echo "no timers installed"
    echo
    for c in "${CITIES[@]}"; do
      d="$ROOT/data/$c"
      live=$(find "$d/raw/gtfs_rt" -name '*.parquet' 2>/dev/null | wc -l | tr -d ' ')
      days=$(find "$d/gtfs_rt_daily" -name '*.parquet' 2>/dev/null | wc -l | tr -d ' ')
      vers=$(find "$d/raw/gtfs_archive" -name '*_GTFS_*.zip' 2>/dev/null | wc -l | tr -d ' ')
      alrt=$(find "$d/raw/gtfs_rt_alerts" -name 'alerts_*.parquet' 2>/dev/null | wc -l | tr -d ' ')
      printf "%-9s %5s live snapshots | %3s consolidated day(s) | %2s feed version(s) | %3s alert state(s)\n" \
        "$c" "$live" "$days" "$vers" "$alrt"
    done
    ;;
  logs)
    u="${2:-pt-rt@Toulouse}"
    journalctl --user -u "$u.service" -n 30 --no-pager 2>/dev/null || echo "no logs for $u"
    ;;
  *)
    echo "usage: $0 {install|start|stop|status|logs [unit]}"; exit 1 ;;
esac
