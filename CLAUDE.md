# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Watchdog di rete per un mini server Debian (Intel N100) alimentato da UPS. Lingua del progetto: italiano (nomi di stato, messaggi Telegram, docs, commenti).

## Comandi

- Test (unittest, i moduli stanno in `source/`, quindi serve `PYTHONPATH`):
  `PYTHONPATH=source .venv/bin/python -m unittest discover -s tests`
- Un solo test: `PYTHONPATH=source .venv/bin/python -m unittest tests.test_state.BatteriaTest.test_three_blackouts_go_batteria`
- Avvio manuale: `python3 source/tray.py` (avvia anche il daemon `watchdog.py`). La tray avvia il daemon con `.venv/bin/python` (servono kasa, requests, pycryptodome). `source/version.py` ha `VERSION`: va alzata a ogni modifica, il tooltip della tray la mostra e segnala un daemon più vecchio della tray.
- Installazione (sudo): `bash source/install.sh` — regola polkit per `nmcli radio wifi` e `network-control` (collega/stacca le connessioni), helper `/usr/local/sbin/wifi-monitor-powersave`, `/etc/sudoers.d/wifi-monitor`, autostart XFCE. Dopo modifiche a `powersave.sh` va rieseguito, perché il daemon usa la copia installata.
- Scansione Tapo: `.venv/bin/python source/tapo_find.py`.
- Nessun linter configurato.

## Architettura

Tre stati: `normale` (cavo enp1s0, check `lan_s`, iniziale 10 s) → `emergenza` (Wifi acceso, check 30 s) → `batteria` (blackout, check 60 s). Specifica dello stato `batteria`: `betteria-stato.md`; decisioni in `docs/decisioni.md`; piani e ledger in `docs/superpowers/`.

- `source/state.py`: `Machine`, macchina a stati pura senza I/O. `feed(ok)` gestisce cavo ↔ emergenza, `feed_blackout(down)` emergenza ↔ batteria. Restituisce liste di azioni (`WIFI_ON`, `POWERSAVE_ON`, `NOTIFY_*`, `POWERLINE_REBOOT`, `PRESA_CYCLE`), non le esegue. In `emergenza` conta i tick e propone la scala di ripristino (`SCALA`, `COOLDOWN`): tabella in `docs/scala-emergenza.md`.
- `source/watchdog.py`: `Daemon` collega la macchina agli effetti. Riceve per iniezione `probe`, `wifi`, `notify`, `blackout`, `powersave`, `poweroff`, `clock`: i test usano fake e un clock manuale (`tests/test_watchdog.py`: `Fakes`, `Clock`, `make_b`). Gestisce retry di wifi/powersave/Telegram (`wifi_want`, `powersave_want`, `pending`), timer di autonomia UPS (`UPS_AUTONOMIA_MIN` × `SICUREZZA`), socket Unix (`status`, `manual …`, `auto`, `stop`) con flock anti-doppia istanza; il file di lock contiene il PID.
- Una sola connessione: cavo in `normale`, Wifi in `emergenza`/`batteria` (`Daemon._align_links`, `link` e `wifi_up` iniettati). La vecchia si stacca solo se la nuova risponde; in `emergenza` il cavo si collega per la sonda, e durante un gradino di scala si spegne il Wifi (`Daemon._run_step`).
- Modalità manuale: `Machine.set_manual`/`set_auto`, comandi socket `manual normale|emergenza`, `auto` (`docs/comandi-cli.md`). In manuale niente sonde, scala né blackout.
- Impostazioni utente (`set lan <s>`, `set presa on|off`): salvate dal daemon in `output/settings.json`. Senza presa la scala salta `PRESA_CYCLE`.
- `source/netops.py`: wrapper di subprocess (ping, nmcli, curl per Telegram, sudo per powersave/poweroff, `powerline_reboot` dal pannello con `TL_WPA4220.py`, `presa_cycle` con countdown Tapo via python-kasa). Ogni funzione accetta `run=` per i test.
- `source/tapo_find.py`: discovery UDP dei dispositivi Tapo per MAC (`KNOWN`, caricato da `tapo.env`; gli IP sono dinamici). Senza elenco `blackout()` ritorna sempre False. `blackout()` è la sonda usata dal daemon.
- `source/powersave.sh`: eseguito come root via sudoers, `on|off`, stato salvato in `/var/lib/wifi-monitor-powersave` (sopravvive al reboot), cancellato solo a ripristino completo.
- `source/tray.py`: icona GTK3 che legge lo stato dal socket ogni 3 s; processo separato dal daemon. Click sinistro apre `source/dashboard.py`; `restart_daemon` ferma anche un daemon bloccato.

## Cose non ovvie

- Il daemon non deve mai chiamare comandi privilegiati senza passare da `netops` con `sudo -n` e percorsi assoluti: la regola sudoers elenca argomenti esatti (`powersave on|off`, `/usr/bin/systemctl poweroff`).
- In `batteria` Telegram non funziona (router e modem spenti): i messaggi restano in coda e prima del poweroff vanno su `output/pending.json`, caricato al riavvio.
- `Machine.feed` ignora l'input in `batteria`; si esce solo con `feed_blackout(False)`, sempre verso `emergenza`.
- Segreti in `telegram.env` (gitignored, mai leggerne i valori). I MAC dei Tapo stanno in `tapo.env` (gitignored, formato in `docs/tapo.env.example`).
- Niente test su hardware nella suite: si verifica con fake e sandbox. `powersave on/off` è stato provato a mano sulla macchina (2026-12-03, ripristino ok); spegnimento reale e ripristino dopo reboot in `batteria` mai provati.
- Misura memoria con PSS, non RSS (`tests/measure_rss.sh`); limiti: daemon ≤ 15 MB, tray ≤ 30 MB.
