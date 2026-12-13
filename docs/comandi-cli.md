# Comandi da SSH / terminale

Le stesse impostazioni della dashboard, da riga di comando. Eseguire con il proprio utente, non con `sudo`, dalla cartella del progetto:

```bash
cd /percorso/di/wifi-watchdog
SOCK=/run/user/$(id -u)/wifi-monitor.sock
```

Attenzione: in `emergenza` il cavo viene staccato e le sessioni SSH sull'IP del cavo (`192.168.0.50`) cadono. Collegarsi da Tailscale oppure dall'IP Wifi (`192.168.0.51`, solo se il Wifi è già acceso).

## Con il daemon (dalla v1.4.0)

I comandi `manual` e `auto` non esistono nelle versioni precedenti, che li ignorano in silenzio.

```bash
# stato, modalità (auto) e versione
echo status | socat -t 20 - UNIX-CONNECT:$SOCK

# manuale, cavo
echo 'manual normale' | socat - UNIX-CONNECT:$SOCK

# manuale, Wifi
echo 'manual emergenza' | socat - UNIX-CONNECT:$SOCK

# ritorno ad Auto
echo auto | socat - UNIX-CONNECT:$SOCK
```

Impostazioni (dalla v1.5.0), salvate in `output/settings.json`:

```bash
# frequenza del controllo cavo in normale, 5-6000 secondi
echo 'set lan 60' | socat - UNIX-CONNECT:$SOCK

# Presa PC presente o assente nella scala di ripristino
echo 'set presa off' | socat - UNIX-CONNECT:$SOCK
```

In manuale il blackout non viene rilevato: l'UPS si scarica e il mini server si spegne di colpo.

## Fermare e riavviare il daemon

```bash
# fermare
echo stop | socat - UNIX-CONNECT:$SOCK

# se non risponde
pkill -f source/watchdog.py
pkill -9 -f source/watchdog.py   # solo se è ancora vivo

# avviare, staccato dalla sessione SSH
nohup setsid .venv/bin/python source/watchdog.py >/dev/null 2>&1 &
```

## Senza daemon (emergenza, con `nmcli`)

Prima fermare il daemon, altrimenti in Auto annulla le modifiche.

Staccare e collegare il cavo richiede il permesso installato da `source/install.sh` v1.4.0. Senza, anteporre `sudo` ai comandi `nmcli device`.

```bash
# solo Wifi
nmcli radio wifi on && sleep 5 && nmcli --wait 10 device connect wlo1 && nmcli device disconnect enp1s0

# solo cavo
nmcli --wait 10 device connect enp1s0 && nmcli radio wifi off

# controllo
nmcli device status
nmcli radio wifi
```

Grazie a `&&`, se il nuovo collegamento fallisce quello vecchio resta attivo.

## Avvio al login

```bash
# disattivare
rm ~/.config/autostart/wifi-monitor.desktop

# riattivare
printf '[Desktop Entry]\nType=Application\nName=Wifi Monitor\nExec=python3 %s/source/tray.py\n' "$PWD" \
  > ~/.config/autostart/wifi-monitor.desktop
```

## Log

```bash
tail -f output/events.log
```
