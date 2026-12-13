# Wifi Monitor

Watchdog di rete per un mini server Debian (Intel N100) collegato al router tramite powerline e alimentato da UPS. Controlla la connessione via cavo, passa al Wifi quando il cavo cade e, se la causa è un blackout, mette il server in risparmio energetico e lo spegne prima che l'UPS si esaurisca.

## Stati

| Stato | Quando | Cosa fa |
|---|---|---|
| `normale` | cavo `enp1s0` raggiunge gateway `192.168.0.1` e `1.1.1.1` | check ogni 10 s (regolabile, 5–6000 s), Wifi spento |
| `emergenza` | 3 check falliti di fila | Wifi `<SSID>` acceso, messaggio Telegram, check ogni 30 s; 3 successi di fila → `normale` |
| `batteria` | in `emergenza`, 3 sonde Tapo a 60 s di distanza senza alcuna risposta | messaggio Telegram, risparmio energetico, check ogni 60 s |

In `batteria`:
- `no_turbo` attivo, bluetooth bloccato, `qbittorrent-nox` fermo (il Wifi resta acceso).
- Dopo 22 min 30 s (30 min di autonomia UPS × 0.75) invia un ultimo messaggio ed esegue `systemctl poweroff`.
- Se almeno un dispositivo Tapo risponde, torna a `emergenza`, ripristina tutto e annulla lo spegnimento.
- I messaggi Telegram non consegnati (rete assente) vengono salvati in `output/pending.json` prima dello spegnimento e inviati al riavvio.

Il tray mostra lo stato con icona verde (`normale`), rossa (`emergenza`), arancione (`batteria`) o grigia (daemon fermo).

## Requisiti

- Linux con NetworkManager (`nmcli`), `ping`, `curl`, `sudo`, `systemd`, GTK3 con PyGObject (per il tray).
- Python 3 con `python-kasa` nel virtualenv `.venv` (vedi `requirements.txt`), usato solo per trovare i dispositivi Tapo.
- Dispositivi Tapo elencati per MAC in `tapo.env` (formato in `docs/tapo.env.example`): gli IP sono dinamici. Senza il file la sonda blackout è disattivata (mai blackout, quindi mai spegnimento).

## Installazione

1. Crea `tapo.env` (MAC → etichetta dei tuoi Tapo, vedi `docs/tapo.env.example`) e `telegram.env` nella root con `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID` (file ignorato da git; senza di esso le notifiche sono disattivate).
2. Esegui `bash source/install.sh` (chiede sudo). Installa:
   - regola polkit per accendere/spegnere il Wifi;
   - helper `/usr/local/sbin/wifi-monitor-powersave`;
   - regola sudoers per `powersave on|off` e `systemctl poweroff`;
   - autostart XFCE del tray.
3. Avvia con `python3 source/tray.py`: avvia anche il daemon `source/watchdog.py`. Dal prossimo login parte da solo.

Dopo aver modificato `source/powersave.sh` rieseguire `install.sh`: il daemon usa la copia installata.

## Configurazione

Costanti in `source/watchdog.py`:

| Costante | Valore | Significato |
|---|---|---|
| `UPS_AUTONOMIA_MIN` | 30 | minuti di autonomia UPS (uso "modem router", UPS Tecnoware ERA PLUS 650VA) |
| `SICUREZZA` | 0.75 | fattore di sicurezza (25%) |
| `BLACKOUT_EVERY` | 60 | secondi tra due sonde Tapo |

La capacità reale in Ah della batteria UPS non è pubblicata dal produttore: se l'autonomia misurata è diversa da 30 min, adegua `UPS_AUTONOMIA_MIN`.

## Test

```
PYTHONPATH=source .venv/bin/python -m unittest discover -s tests
```

I test usano fake e un clock manuale: non toccano rete, CPU, sudo né spegnimento.

## Limiti noti

- Lo spegnimento per batteria e il risparmio energetico reali non sono mai stati provati su hardware.
- Un errore di rete nella sonda Tapo conta come "nessuna risposta": con Wifi non connesso e cavo giù può causare uno spegnimento non dovuto.
- Se il daemon riparte mentre è in `batteria`, riparte da `normale` e il timer si azzera (ripristina però CPU, bluetooth e servizio).
- Fuori dallo spegnimento per batteria, i messaggi Telegram in coda si perdono al riavvio del daemon.

## Documentazione

Dettagli in `docs/`: `README.md` (uso), `decisioni.md` (scelte e assunzioni), `test-tapo-caduta.md` (prova con cavo reale), `superpowers/` (piani e ledger). Specifica dello stato `batteria`: `betteria-stato.md`.

## Licenza

MIT, vedi `LICENSE`.
