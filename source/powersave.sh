#!/bin/bash
# Installato come /usr/local/sbin/wifi-monitor-powersave, eseguito via sudo dal daemon.
# on: no_turbo, bluetooth bloccato, qbittorrent-nox fermo. off: ripristina i valori salvati.
# (Tetto frequenza omesso: su N100 il massimo senza turbo è già 0.8 GHz.)
set -eu
# in /var/lib, non /run: systemd-rfkill conserva il blocco bluetooth dopo il reboot,
# quindi anche i valori da ripristinare devono sopravvivere a poweroff e UPS scarico
SAVE=/var/lib/wifi-monitor-powersave
NOTURBO=/sys/devices/system/cpu/intel_pstate/no_turbo
SVC=qbittorrent-nox
BT=()
for r in /sys/class/rfkill/rfkill*; do
    [ -e "$r/type" ] && [ "$(cat "$r/type")" = bluetooth ] && BT+=("$r")
done

# scrittura non fatale: un errore non blocca le altre leve
w() {
    [ "$(cat "$1" 2>/dev/null)" = "$2" ] && return 0
    echo "$2" 2>/dev/null >"$1" || { echo "powersave: salto $1" >&2; return 1; }
}

case "${1:-}" in
on)
    if [ ! -e "$SAVE" ]; then
        {
            if t=$(cat "$NOTURBO" 2>/dev/null); then echo "turbo $t"; fi
            for b in "${BT[@]}"; do
                # per nome (hci0): il numero rfkillN cambia tra un boot e l'altro
                if v=$(cat "$b/soft" 2>/dev/null); then echo "bt $(cat "$b/name") $v"; fi
            done
            if systemctl is-active -q "$SVC"; then echo "svc $SVC"; fi
        } > "$SAVE.tmp"
        mv "$SAVE.tmp" "$SAVE"
    fi
    w "$NOTURBO" 1 || true
    for b in "${BT[@]}"; do w "$b/soft" 1 || true; done
    if grep -q "^svc " "$SAVE" && systemctl is-active -q "$SVC"; then
        systemctl stop "$SVC" || echo "powersave: stop $SVC fallito" >&2
    fi
    ;;
off)
    [ -e "$SAVE" ] || exit 0
    # ponytail: se una leva non torna (es. adattatore rimosso) il daemon ritenta a ogni giro
    fail=0
    while read -r key a b; do
        case "$key" in
        turbo) w "$NOTURBO" "$a" || fail=1 ;;
        bt)
            found=0
            for d in "${BT[@]}"; do
                [ "$(cat "$d/name")" = "$a" ] || continue
                found=1
                w "$d/soft" "$b" || fail=1
            done
            [ "$found" = 1 ] || { echo "powersave: $a assente" >&2; fail=1; }
            ;;
        svc) systemctl start "$a" || { echo "powersave: start $a fallito" >&2; fail=1; } ;;
        esac
    done < "$SAVE"
    # valori salvati cancellati solo a ripristino completo
    [ "$fail" = 0 ] || exit 1
    rm -f "$SAVE"
    ;;
*) echo "uso: $0 on|off" >&2; exit 2 ;;
esac
