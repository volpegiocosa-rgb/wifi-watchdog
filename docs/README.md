# Wifi Monitor

Watchdog di rete: Ethernet `Cavo-router` (enp1s0) primaria, Wifi `<SSID>` (wlo1) in fallback.

## Installazione
1. Compila `telegram.env` (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`).
2. `bash source/install.sh` (chiede sudo: regola polkit per `nmcli radio wifi` e per collegare/staccare le connessioni, helper `/usr/local/sbin/wifi-monitor-powersave`, regola sudoers per powersave e `systemctl poweroff`, autostart XFCE).
3. Avvio manuale: `python3 source/tray.py` (avvia anche il daemon).

## Comportamento
- Una sola connessione: cavo in `normale`, Wifi in `emergenza` e `batteria`. Si stacca la vecchia solo quando la nuova risponde (per il cavo: il router risponde al ping, non basta che NetworkManager lo dia collegato). In `emergenza` il cavo si ricollega solo durante il controllo (ogni 30 s) e resta su durante le conferme del ritorno.
- Manuale (dalla finestra o da terminale, vedi [comandi-cli.md](comandi-cli.md)): stato `normale` o `emergenza` scelto a mano; niente sonde, scala di ripristino o blackout. Il riavvio del daemon riporta Auto.
- `normale`: check ogni 10 s, regolabile dalla finestra con "Controllo LAN (s)" (5–6000) (ping gateway 192.168.0.1 e 1.1.1.1 via enp1s0). 3 fallimenti → `emergenza`: Wifi on + messaggio Telegram.
- `emergenza`: check ogni 30 s; 3 successi consecutivi → `normale`: Wifi off + messaggio Telegram.
- `batteria` (blackout): in `emergenza`, ogni 60 s (prima sonda 60 s dopo l'accensione del Wifi) `tapo_find.blackout()` cerca i 6 dispositivi Tapo via discovery. 3 test di fila senza risposta → `batteria`: Telegram, CPU `no_turbo=1`, bluetooth bloccato, `qbittorrent-nox` fermo (`source/powersave.sh`, tutto ripristinato all'uscita), check ogni 60 s, Wifi resta on. Dopo `UPS_AUTONOMIA_MIN` (30 min) × `SICUREZZA` (0.75) = 22 min 30 s: messaggio Telegram e `systemctl poweroff`. Se almeno un Tapo risponde: torna a `emergenza`, valori ripristinati, spegnimento annullato. Messaggi non consegnati prima dello spegnimento: salvati in `output/pending.json`, inviati al riavvio.
- Tray: click sinistro apre la finestra (Auto, stato manuale, "Presa presente", "Controllo LAN", "Riavvia daemon"). Menu con stato, "Avvia al login" (crea/rimuove `~/.config/autostart/wifi-monitor.desktop`), "Esci" (ferma il daemon: ricollega il cavo e spegne il Wifi; se il cavo non risponde il Wifi resta).

## Test
`PYTHONPATH=source python3 -m unittest discover -s tests -v`
RAM: `bash tests/measure_rss.sh watchdog.py` / `tray.py`.

## Limiti noti
- In `emergenza` non si verifica che il Wifi funzioni.
- I messaggi Telegram non consegnati si perdono se il daemon si riavvia, tranne allo spegnimento per batteria (`output/pending.json`).
- Riavvio del daemon in `batteria`: riparte da `normale`, timer azzerato.
- Eccezione di rete nella sonda Tapo conta come "nessuna risposta": con Wifi non connesso e cavo giù può portare a spegnimento (falso positivo accettato).
- Tray: RSS ~55 MB ma PSS ~23 MB (il resto sono librerie GTK condivise col pannello): dentro il limite di 30 MB. Daemon PSS ~6,5 MB.
