#!/usr/bin/env bash
# Pre-push guard: fails if private hosts, emails, local paths or secrets are in the tree.
cd "$(dirname "$0")/.." || exit 2
! grep -rInE 'xingu|[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z0-9.-]*[a-z]{2,}|/Users/|/home/[a-z]|TA[ČC]R|fwproject|(api[_-]?key|token|secret|passw(or)?d)[\"'"'"']?\s*[=:]' . \
  --exclude-dir=.git --exclude=leak_scan.sh --exclude='*.png'
