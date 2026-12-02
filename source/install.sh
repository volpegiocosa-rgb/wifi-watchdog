#!/bin/bash
# Installa regola polkit, helper powersave e sudoers (serve sudo) e autostart XFCE. Idempotente.
set -eu
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
RULE=/etc/polkit-1/rules.d/50-wifi-monitor.rules
DESK="$HOME/.config/autostart/wifi-monitor.desktop"

NEW="$(cat <<EOF
polkit.addRule(function(action, subject) {
    if (action.id == "org.freedesktop.NetworkManager.enable-disable-wifi" && subject.user == "$USER") {
        return polkit.Result.YES;
    }
});
EOF
)"

if [ "$(sudo cat "$RULE" 2>/dev/null || true)" != "$NEW" ]; then
    echo "Scrivo $RULE (utente $USER può accendere/spegnere il Wifi)"
    printf '%s\n' "$NEW" | sudo tee "$RULE" >/dev/null
else
    echo "Regola polkit già presente"
fi

# Risparmio energetico CPU/bluetooth e poweroff per lo stato batteria
BIN=/usr/local/sbin/wifi-monitor-powersave
SUDOERS=/etc/sudoers.d/wifi-monitor
echo "Installo $BIN"
sudo install -m 755 -o root -g root "$ROOT/source/powersave.sh" "$BIN"
LINE="$USER ALL=(root) NOPASSWD: $BIN on, $BIN off, /usr/bin/systemctl poweroff"
TMP="$(mktemp)"
printf '%s\n' "$LINE" > "$TMP"
if sudo visudo -cf "$TMP" >/dev/null; then
    echo "Scrivo $SUDOERS ($USER può usare powersave e poweroff senza password)"
    sudo install -m 440 -o root -g root "$TMP" "$SUDOERS"
else
    echo "Regola sudoers non valida, non installata" >&2
fi
rm -f "$TMP"

mkdir -p "$(dirname "$DESK")"
cat > "$DESK" <<EOF
[Desktop Entry]
Type=Application
Name=Wifi Monitor
Exec=python3 $ROOT/source/tray.py
EOF
echo "Autostart: $DESK"
nmcli general permissions | grep enable-disable-wifi
