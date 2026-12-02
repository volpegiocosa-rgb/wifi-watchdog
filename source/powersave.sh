#!/bin/bash
# Installato come /usr/local/sbin/wifi-monitor-powersave, eseguito via sudo dal daemon.
# on: no_turbo, bluetooth bloccato, qbittorrent-nox fermo. off: ripristina i valori salvati.
# (Tetto frequenza omesso: su N100 il massimo senza turbo è già 0.8 GHz.)
set -eu
SAVE=/run/wifi-monitor-powersave
NOTURBO=/sys/devices/system/cpu/intel_pstate/no_turbo
SVC=qbittorrent-nox
BT=()
for r in /sys/class/rfkill/rfkill*; do
    [ -e "$r/type" ] && [ "$(cat "$r/type")" = bluetooth ] && BT+=("$r/soft")
done

# scrittura non fatale: un errore non blocca le altre leve
w() { echo "$2" 2>/dev/null >"$1" || echo "powersave: salto $1" >&2; }

case "${1:-}" in
on)
    if [ ! -e "$SAVE" ]; then
        {
            if t=$(cat "$NOTURBO" 2>/dev/null); then echo "turbo $t"; fi
            for b in "${BT[@]}"; do
                if v=$(cat "$b" 2>/dev/null); then echo "bt $b $v"; fi
            done
            if systemctl is-active -q "$SVC"; then echo "svc $SVC"; fi
        } > "$SAVE.tmp"
        mv "$SAVE.tmp" "$SAVE"
    fi
    w "$NOTURBO" 1
    for b in "${BT[@]}"; do w "$b" 1; done
    if grep -q "^svc " "$SAVE" && systemctl is-active -q "$SVC"; then
        systemctl stop "$SVC" || echo "powersave: stop $SVC fallito" >&2
    fi
    ;;
off)
    [ -e "$SAVE" ] || exit 0
    while read -r key a b; do
        case "$key" in
        turbo) w "$NOTURBO" "$a" ;;
        bt) w "$a" "$b" ;;
        svc) systemctl start "$a" || echo "powersave: start $a fallito" >&2 ;;
        esac
    done < "$SAVE"
    rm -f "$SAVE"
    ;;
*) echo "uso: $0 on|off" >&2; exit 2 ;;
esac
