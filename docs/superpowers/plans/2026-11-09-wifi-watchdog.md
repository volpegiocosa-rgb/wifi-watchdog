# Wifi Watchdog Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Daemon Python che controlla Ethernet `Cavo-router`, passa al Wifi `<SSID>` quando cade, avvisa via Telegram e ripristina; tray separato per stato, stop e disattivazione avvio.

**Architecture:** `state.py` è una macchina a stati pura (nessun I/O). `netops.py` contiene i side effect (ping, `nmcli`, Telegram via `curl`). `watchdog.py` collega i due e serve lo stato su socket Unix. `tray.py` (GTK3 `Gtk.StatusIcon`) interroga il socket. Il daemon usa solo stdlib e non importa `ssl`, per stare nei 15 MB: Telegram passa da `curl`.

**Tech Stack:** Python 3 stdlib, `unittest`, `ping`, `nmcli`, `curl`, GTK3 (`gi`), polkit, autostart XFCE.

**Spec:** `rete-info.md` (spec originale) e `docs/decisioni.md` (decisioni sui TBD).

## Global Constraints

- Interfaccia primaria `enp1s0` (`Cavo-router`, `192.168.0.50`); secondaria `wlo1` (`<SSID>`, `192.168.0.51`). Password Wifi già nel profilo NetworkManager: mai letta né salvata.
- Gateway `192.168.0.1`; Internet = `1.1.1.1`; entrambi con `ping -I enp1s0 -c 1 -W 2`.
- Check ogni 10 s in `normale`; caduta dopo 3 fallimenti consecutivi; in `emergenza` tentativo ogni 30 s, ritorno dopo 3 successi consecutivi.
- Wifi acceso/spento con `nmcli radio wifi on|off`. Wifi spento all'avvio del daemon e al ritorno in `normale`.
- Telegram: bot `<bot-telegram>`; `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID` da `<root>/telegram.env` (chmod 600, gitignored). Il token non compare mai in argv, log o output.
- RSS (da `/proc/<pid>/status`, `VmRSS`): daemon ≤ 15 MB, tray ≤ 30 MB.
- Socket: `$XDG_RUNTIME_DIR/wifi-monitor.sock`. Autostart: `~/.config/autostart/wifi-monitor.desktop`.
- "Esci" ferma il daemon e lascia il Wifi com'è. Nessuna interferenza con la rete: il software non modifica route né DNS.
- Il progetto non è un repo git: niente step di commit. Se vuoi la cronologia, `git init` prima di eseguire.
- Test: `PYTHONPATH=source python3 -m unittest discover -s tests -v`.

## Review Focus

1. Telegram non raggiungibile quando scatta l'emergenza (Wifi non ancora associato): il messaggio resta in coda e riparte ai tick successivi, non va perso. Test in Task 3.
2. Un solo ping perso (o 2) non causa transizione; un successo azzera il conteggio. Test in Task 1.
3. Socket rimasto da un crash, o seconda istanza del daemon: la seconda istanza esce con errore chiaro; un socket orfano viene sostituito. Test in Task 3.
4. `nmcli` fallisce (polkit non installato): nessun crash, il tick successivo ritenta, errore su stderr. Test in Task 2.
5. `telegram.env` vuoto o mancante: il daemon parte, non invia, non crasha. Test in Task 2.
6. Daemon non in esecuzione: il tray mostra "fermo" (grigio) senza eccezioni. Test in Task 4.

---

### Task 1: Macchina a stati

**Files:**
- Create: `source/state.py`
- Test: `tests/test_state.py`

**Interfaces:**
- Produces: costanti `NORMALE="normale"`, `EMERGENZA="emergenza"`, `WIFI_ON`, `WIFI_OFF`, `NOTIFY_EMERGENZA`, `NOTIFY_NORMALE` (stringhe); `class Machine` con `__init__(self, fail_threshold: int = 3, ok_threshold: int = 3)`, attributo `state: str` (iniziale `NORMALE`), `feed(self, ok: bool) -> list[str]` (azioni da eseguire), `interval(self) -> int` (10 in `normale`, 30 in `emergenza`).

- [ ] **Step 1: Scrivere i test** in `tests/test_state.py`: `test_two_failures_stay_normale` (feed False ×2 → `state == NORMALE`, azioni vuote); `test_success_resets_fail_count` (False, False, True, False, False → ancora `NORMALE`); `test_three_failures_go_emergenza` (3×False → ultima chiamata ritorna `[WIFI_ON, NOTIFY_EMERGENZA]`, `state == EMERGENZA`); `test_three_oks_return_normale` (da emergenza, 3×True → `[WIFI_OFF, NOTIFY_NORMALE]`); `test_failure_resets_ok_count` (True, True, False, True, True → ancora `EMERGENZA`); `test_interval` (10 / 30).
- [ ] **Step 2: Eseguire e vedere fallire**
  Run: `PYTHONPATH=source python3 -m unittest tests.test_state -v`
  Expected: `ModuleNotFoundError: No module named 'state'`
- [ ] **Step 3: Implementare `Machine` in `source/state.py`.** Due contatori (fallimenti consecutivi in `NORMALE`, successi consecutivi in `EMERGENZA`); ogni risultato opposto azzera il contatore; alla soglia cambia stato, azzera e ritorna le azioni.
- [ ] **Step 4: Eseguire e vedere passare**
  Run: `PYTHONPATH=source python3 -m unittest tests.test_state -v`
  Expected: 6 test `ok`

---

### Task 2: Operazioni di rete (ping, nmcli, Telegram, env)

**Files:**
- Create: `source/netops.py`
- Test: `tests/test_netops.py`

**Interfaces:**
- Consumes: niente dai task precedenti.
- Produces (ogni funzione accetta `run=subprocess.run` per l'iniezione nei test):
  - `probe(iface: str, gateway: str, internet: str, run=subprocess.run) -> bool` — `True` solo se entrambi i ping riescono.
  - `set_wifi(on: bool, run=subprocess.run) -> bool` — esegue `nmcli radio wifi on|off`; `False` su returncode ≠ 0 o eccezione (errore su stderr, nessun raise).
  - `load_env(path: str) -> dict[str, str]` — parser `KEY=VALUE`; file mancante o righe non valide → dict parziale/vuoto, nessun raise.
  - `send_telegram(token: str, chat_id: str, text: str, run=subprocess.run) -> bool` — `curl -sS --max-time 10 --config -`, configurazione (URL, `data-urlencode`) passata su stdin.

- [ ] **Step 1: Scrivere i test** in `tests/test_netops.py` con un `run` finto che registra gli argomenti: `test_probe_builds_ping_with_iface` (argv contiene `["ping","-I","enp1s0","-c","1","-W","2","192.168.0.1"]`); `test_probe_false_if_one_ping_fails`; `test_set_wifi_command` (argv `["nmcli","radio","wifi","off"]`); `test_set_wifi_failure_returns_false_no_raise` (returncode 1 e anche `run` che solleva `OSError`); `test_load_env_parses_and_ignores_garbage` (righe vuote, commenti, senza `=`); `test_load_env_missing_file_is_empty`; `test_send_telegram_token_not_in_argv` (il token compare in `input=` ma in nessun elemento di argv); `test_send_telegram_false_on_curl_error`.
- [ ] **Step 2: Eseguire e vedere fallire**
  Run: `PYTHONPATH=source python3 -m unittest tests.test_netops -v`
  Expected: `ModuleNotFoundError: No module named 'netops'`
- [ ] **Step 3: Implementare le quattro funzioni in `source/netops.py`.** Solo `subprocess`, `os`, `sys` (nessun `ssl`/`urllib`/`socket`).
- [ ] **Step 4: Eseguire e vedere passare**
  Run: `PYTHONPATH=source python3 -m unittest tests.test_netops -v`
  Expected: 8 test `ok`

---

### Task 3: Daemon (ciclo, coda messaggi, socket)

**Files:**
- Create: `source/watchdog.py`
- Test: `tests/test_watchdog.py`

**Interfaces:**
- Consumes: `state.Machine`, costanti azione; `netops.probe/set_wifi/load_env/send_telegram`.
- Produces:
  - `class Daemon.__init__(self, machine: Machine, probe: Callable[[], bool], wifi: Callable[[bool], bool], notify: Callable[[str], bool], sock_path: str)`.
  - `Daemon.tick(self) -> None` — esegue `probe`, `machine.feed`, le azioni (`WIFI_ON/OFF` → `wifi(...)`, `NOTIFY_*` → testo accodato in `self.pending: list[str]`), poi tenta l'invio di ogni elemento di `pending` (rimosso solo se `notify` ritorna `True`). Se `wifi()` ritorna `False` l'azione resta in `self.retry` e viene ritentata al tick successivo.
  - `Daemon.status(self) -> dict` — `{"state": str, "since": float}` (`since` = epoch dell'ultima transizione).
  - `Daemon.start_server(self) -> None` — bind socket Unix (chmod 600); se esiste e un `connect` riesce → `SystemExit("daemon già in esecuzione")`; se esiste ma `connect` fallisce → rimuove e ricrea.
  - `Daemon.serve(self, timeout: float) -> None` — attende fino a `timeout` secondi con `select`; su connessione legge una riga: `status` → risponde una riga JSON di `status()`; `stop` → imposta `self.stopping = True`.
  - `main()` — legge env da `<root>/telegram.env`, imposta Wifi off all'avvio, ciclo `tick(); serve(machine.interval())` fino a `stopping` o `SIGTERM`; alla chiusura rimuove il socket.
  - Testi: `"Rete in EMERGENZA: Cavo-router non risponde, attivo Wifi <SSID>"` e `"Rete tornata NORMALE: Cavo-router ok, Wifi spento"`.

- [ ] **Step 1: Scrivere i test** in `tests/test_watchdog.py` con fake (probe scriptato, `wifi`/`notify` che registrano): `test_emergenza_turns_wifi_on_and_queues_message` (3 tick con probe False → `wifi(True)` chiamato una volta, `notify` chiamato con il testo emergenza); `test_message_retried_until_sent` (notify ritorna False 2 volte poi True → testo inviato 3 volte in totale, poi `pending` vuoto; nessuna eccezione); `test_wifi_failure_retried_next_tick` (wifi ritorna False poi True → chiamato 2 volte); `test_return_normale_turns_wifi_off_and_notifies`; `test_status_over_socket` (client connette, invia `status\n`, riceve JSON con `state`); `test_stop_over_socket` (`stopping` diventa True); `test_second_instance_exits` (`start_server` su socket vivo → `SystemExit`); `test_stale_socket_replaced` (file socket senza listener → `start_server` riesce). Socket in `tempfile.mkdtemp()`.
- [ ] **Step 2: Eseguire e vedere fallire**
  Run: `PYTHONPATH=source python3 -m unittest tests.test_watchdog -v`
  Expected: `ModuleNotFoundError: No module named 'watchdog'`
- [ ] **Step 3: Implementare `Daemon` e `main()` in `source/watchdog.py`.** `main()` fissa le costanti (`IFACE="enp1s0"`, `GATEWAY="192.168.0.1"`, `INTERNET="1.1.1.1"`) e costruisce i callable con `functools.partial` su `netops`. Se token o chat_id mancano, `notify` ritorna `False` dopo un solo avviso su stderr (non per ogni tick). Esecuzione: `python3 source/watchdog.py`.
- [ ] **Step 4: Eseguire e vedere passare**
  Run: `PYTHONPATH=source python3 -m unittest tests.test_watchdog -v`
  Expected: 8 test `ok`

---

### Task 4: Tray e autostart

**Files:**
- Create: `source/tray.py`
- Test: `tests/test_tray.py`

**Interfaces:**
- Consumes: protocollo socket del Task 3 (`status` / `stop`, risposta JSON su una riga).
- Produces:
  - `fetch_status(sock_path: str, timeout: float = 1.0) -> str | None` — ritorna `"normale"` / `"emergenza"` oppure `None` se il daemon non risponde (nessun raise).
  - `send_stop(sock_path: str) -> None`.
  - `autostart_enabled(path: str) -> bool`, `set_autostart(path: str, enabled: bool, exec_cmd: str) -> None` — crea/rimuove il file `.desktop` (`[Desktop Entry]`, `Type=Application`, `Name=Wifi Monitor`, `Exec=<exec_cmd>`).
  - `ICONS = {"normale": "network-wired", "emergenza": "network-wireless", None: "network-offline"}`.
  - `main()` — avvia il daemon (`subprocess.Popen`, detach) se `fetch_status` è `None` all'avvio; `Gtk.StatusIcon`, `GLib.timeout_add_seconds(3, ...)` per aggiornare icona e tooltip; menu con voce di stato (non cliccabile), `CheckMenuItem` "Avvia al login" (collegato a `set_autostart`), "Esci" (`send_stop` + `Gtk.main_quit`).

- [ ] **Step 1: Scrivere i test** in `tests/test_tray.py` (senza GTK; le funzioni pure stanno sopra l'import `gi`, che avviene dentro `main()`): `test_fetch_status_none_when_no_daemon` (socket inesistente → `None`); `test_fetch_status_reads_state` (mini server nel test risponde JSON); `test_autostart_roundtrip` (`set_autostart(p, True, "x")` → `autostart_enabled` True e contenuto contiene `Exec=x`; poi False → file assente); `test_icons_cover_all_states`.
- [ ] **Step 2: Eseguire e vedere fallire**
  Run: `PYTHONPATH=source python3 -m unittest tests.test_tray -v`
  Expected: `ModuleNotFoundError: No module named 'tray'`
- [ ] **Step 3: Implementare in `source/tray.py`.** Import di `gi` solo in `main()` per tenere i test indipendenti da GTK.
- [ ] **Step 4: Eseguire e vedere passare**
  Run: `PYTHONPATH=source python3 -m unittest tests.test_tray -v`
  Expected: 4 test `ok`
- [ ] **Step 5: Verifica visiva** (manuale, nel desktop XFCE): `python3 source/tray.py` → icona nel pannello (`network-wired`), tooltip "normale", "Esci" ferma tray e daemon (`pgrep -f watchdog.py` vuoto). Controllare se le icone di tema distinguono abbastanza i 3 stati (decisione precedente: verde/rosso/grigio); se no, segnalare e decidere su icone SVG proprie.

---

### Task 5: Installazione, polkit e verifica end-to-end

**Files:**
- Create: `source/install.sh`, `tests/measure_rss.sh`, `docs/README.md`

**Interfaces:**
- Consumes: tutti i task precedenti.
- Produces: `install.sh` (installa la regola polkit con `sudo` e crea l'autostart con `Exec=python3 <root>/source/tray.py`; idempotente); `measure_rss.sh <pattern>` (stampa `VmRSS` in MB del processo che corrisponde a `pgrep -f`).

- [ ] **Step 1: Scrivere `source/install.sh`.** Regola in `/etc/polkit-1/rules.d/50-wifi-monitor.rules`: `polkit.addRule(function(action, subject) { if (action.id == "org.freedesktop.NetworkManager.enable-disable-wifi" && subject.user == "<utente>") { return polkit.Result.YES; } });`. Non sovrascrive file identici; stampa cosa fa prima di chiamare `sudo`.
- [ ] **Step 2: Eseguire** `bash source/install.sh` (l'utente digita la password sudo, via `! bash source/install.sh`).
- [ ] **Step 3: Verificare il permesso**
  Run: `nmcli general permissions | grep enable-disable-wifi`
  Expected: `org.freedesktop.NetworkManager.enable-disable-wifi   yes`
- [ ] **Step 4: Verificare RSS** — avviare `python3 source/tray.py`, poi `bash tests/measure_rss.sh watchdog.py` (≤ 15) e `bash tests/measure_rss.sh tray.py` (≤ 30). Se il daemon supera 15 MB, rimuovere gli import inutili prima di cambiare il limite.
- [ ] **Step 5: Verificare il flusso reale** (utente davanti al PC, non via SSH sulla LAN): compilare `telegram.env`; con il daemon attivo e Wifi spento, scollegare il cavo → entro ~30 s Wifi acceso, messaggio Telegram ricevuto, icona `network-wireless`; ricollegare → entro ~90 s (3 tick da 30 s) Wifi spento, secondo messaggio, icona `network-wired`. Controllare `ip route` prima/dopo: nessuna modifica durante `normale`. Controllare che `192.168.0.30` e `.40` rispondano a Wifi spento (`ping -c1`).
- [ ] **Step 6: Verificare l'autostart** — login/logout (o riavvio): icona presente; "Avvia al login" deselezionato rimuove `~/.config/autostart/wifi-monitor.desktop`.
- [ ] **Step 7: Scrivere `docs/README.md`** (installazione, comandi, limiti noti: nessun controllo di salute del Wifi in `emergenza`; messaggi non persistono al riavvio del daemon).

---

## Self-Review

- **Copertura:** FR-001/002 → Task 1; FR-003/004/006 → Task 3 e 5; FR-005 → Task 1 (soglie e intervallo 30 s); FR-007/008/009 → Task 4; FR-010 → Task 4 e 5; NFR-001 → Task 5 step 4; NFR-002 → Task 5 step 5 (`ip route`); INT-001 → Task 2; INT-002/DAT-001 → Task 2; INT-003 → Task 3 e 4; TBD-004 → Task 5.
- **Coerenza tipi:** costanti azione definite in Task 1, usate in Task 3; `fetch_status` (Task 4) legge il JSON prodotto da `Daemon.serve` (Task 3).
- **Non coperto da test automatici:** icone GTK e flusso con cavo reale (verifica manuale Task 4/5).
- **Decisione del piano non prevista in spec:** Telegram via `curl` invece di `urllib`, per RAM e per tenere il token fuori da argv.
- **Rischio aperto:** in `emergenza` non si verifica che il Wifi stesso funzioni (la spec non lo chiede); segnalato nel README.
