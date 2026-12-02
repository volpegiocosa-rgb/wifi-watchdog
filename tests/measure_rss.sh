#!/bin/bash
# Uso: measure_rss.sh <pattern>  -> RSS e PSS (memoria reale, librerie condivise divise) in MB
pid=$(pgrep -f "^[^ ]*python3 .*/$1" | head -1)
[ -n "$pid" ] || { echo "processo non trovato: $1" >&2; exit 1; }
awk '/^Pss:/ {p=$2} END{printf "%s: PSS %.1f MB\n", "'"$1"'", p/1024}' /proc/"$pid"/smaps_rollup
awk '/VmRSS/ {printf "%s: RSS %.1f MB (include librerie condivise)\n", "'"$1"'", $2/1024}' /proc/"$pid"/status
