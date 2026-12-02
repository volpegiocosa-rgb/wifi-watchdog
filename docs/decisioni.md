# Decisioni TBD (2026-11-09)

| ID | Decisione |
|---|---|
| Stack | Daemon Python headless (stdlib) + tray separato (GTK3 `Gtk.StatusIcon`; Ayatana/pystray assenti) |
| Controllo | `ping -I enp1s0` a gateway `192.168.0.1` (LAN) e `1.1.1.1` (Internet) |
| Tempi | check 10s, caduta dopo 3 fallimenti, ripristino ogni 30s |
| TBD-001 | Ripristino = ping gateway+1.1.1.1 via enp1s0, 3 successi consecutivi |
| TBD-002 | 3 stati: verde normale, rosso emergenza, grigio fermo (icone di tema) |
| TBD-003 | RSS daemon <= 15 MB, tray <= 30 MB (da /proc) |
| TBD-004 | Regola polkit per utente locale: `org.freedesktop.NetworkManager.enable-disable-wifi` (richiede sudo una volta) |
| TBD-005 | `telegram.env` in root progetto: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` (compila l'utente; gitignored, chmod 600) |
| TBD-006 | Socket Unix in `$XDG_RUNTIME_DIR`; "Esci" ferma il daemon; "Non avviare al riavvio" rimuove/disabilita il `.desktop` |
| TBD-007 | Gateway `192.168.0.1` su enp1s0 (verificato con `ip route`) |
| ASM-001 | Tornato in `normale`, Wifi spento (non confermata esplicitamente) |

Note: route statiche 192.168.0.30/.40 via wlo1 spariscono a Wifi spento; verificare raggiungibilità via enp1s0.

## Stato `batteria` (2026-12-02)

| ID | Decisione |
|---|---|
| Sonda | `tapo_find.scan()` (discovery UDP) + `match()`; blackout = nessuno dei 6 MAC, 3 test a 60 s |
| Durata | 30 min (link UPS, uso modem router) × 0.75 = 22 min 30 s; costanti in `watchdog.py` |
| Risparmio | CPU no_turbo (tetto 1 GHz scartato: max non-turbo N100 = 0.8 GHz), bluetooth off, qbittorrent-nox stop, check 60 s; Wifi on; tray invariato |
| Telegram | coda + retry; coda su `output/pending.json` prima del poweroff |
| Uscita | almeno 1 Tapo risponde → `emergenza`, spegnimento annullato |
| ASM | eccezione di rete nella sonda = nessuna risposta (falso positivo accettato) |
