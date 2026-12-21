#!/bin/sh

set -eu

project="${1:?Usage: project-running.sh PROJECT [METRICS_DIRECTORY]}"
metrics="${2:-/metrics}/host-health.prom"
if [ ! -r "$metrics" ]; then
  exit 2
fi

awk -v project="$project" -v now="$(date +%s)" '
  /^prodenv_health_last_run_timestamp_seconds / { stamp = $NF }
  /^prodenv_health_collector_success\{/ && /collector="system"/ { collected = $NF }
  /^prodenv_health_container_running\{/ {
    if (!match($0, /project="[^"]*"/)) next
    name = substr($0, RSTART + 9, RLENGTH - 10)
    if (name != project || /service="postgres-export"/) next
    if ($NF == 1) running = 1
  }
  END {
    if (collected != 1 || stamp <= 0 || now < stamp || now - stamp >= 600) exit 2
    exit running ? 0 : 1
  }
' "$metrics"
