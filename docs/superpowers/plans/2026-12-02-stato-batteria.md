# Stato `batteria` Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Aggiungere al watchdog lo stato `batteria`: rileva blackout da `emergenza` via Tapo, riduce i consumi, avvisa su Telegram e spegne il mini server a fine autonomia UPS.

**Architecture:** `Machine` (state.py) guadagna `feed_blackout(down)` e lo stato `BATTERIA`, senza I/O. `Daemon` (watchdog.py) esegue la sonda Tapo ogni 60 s in `emergenza`/`batteria`, gestisce timer di autonomia, spegnimento e coda Telegram persistente. Azioni privilegiate (CPU, poweroff) passano da `sudo -n` con regola sudoers installata da `install.sh`.

**Tech Stack:** Python 3.13 stdlib + `kasa` (già in `.venv`), `unittest`, bash.

**Spec:** `betteria-stato.md` (root progetto). Decisioni di chiarimento sotto, valide come parte della spec.

## Global Constraints

- Blackout = 3 test consecutivi a 60 s, nessuno dei 6 MAC di `tapo_find.KNOWN` trovato (da spec + decisione utente "tutti e 6").
- Durata in `batteria` = `UPS_AUTONOMIA_MIN = 30` × `SICUREZZA = 0.75` = 22 min 30 s (spec: fattore sicurezza 25%; 30 min dal link UPS "modem router").
- Sonda = `tapo_find.scan()` + `match()` (discovery UDP), non ping (decisione utente).
- In `batteria`: check a 60 s; CPU `no_turbo=1` e `scaling_max_freq` 1000000 kHz; WiFi resta on; ripristino CPU all'uscita. Tray invariato (solo icona/etichetta nuova): sospensione tray scartata, 0 risparmio utile.
- Telegram: coda + retry; la coda va su disco prima del poweroff e si consegna al riavvio.
- Uscita: almeno 1 Tapo risponde in `batteria` → `emergenza`, timer annullato.
- Nomi e messaggi in italiano, stile esistente. Solo stdlib nel daemon. Nessun test su hardware: tutto con fake/mock.
- Progetto non è un repo git: niente commit. Test: `PYTHONPATH=source .venv/bin/python -m unittest discover -s tests` (baseline 27 OK).

## Review Focus

- `scan()` solleva eccezione (WiFi non connesso): conta come "nessuna risposta" (rischio spegnimento su falso positivo, accettato). Test in Task 2.
- Telegram irraggiungibile allo spegnimento: coda salvata su disco e consegnata al riavvio. Test in Task 3.
- Rete torna durante `batteria`: uscita, CPU ripristinata, nessun poweroff dopo. Test in Task 3.
- `poweroff` fallisce (sudoers assente): ritenta a ogni tick, nessun crash, nessun doppio messaggio. Test in Task 3.
- Contatore blackout: un test "non down" lo azzera; rientro in `emergenza` riparte da 0 e prima sonda dopo 60 s (WiFi ha il tempo di connettersi). Test in Task 1 e 3.

---

### Task 1: Macchina a stati

**Files:**
- Modify: `source/state.py`
- Test: `tests/test_state.py`

**Interfaces:**
- Produces: costanti `BATTERIA = "batteria"`, `NOTIFY_BATTERIA`, `NOTIFY_RETE_TORNATA`, `POWERSAVE_ON`, `POWERSAVE_OFF` (stringhe uguali al nome minuscolo); `Machine(fail_threshold=3, ok_threshold=3, blackout_threshold=3)`; `Machine.feed_blackout(down: bool) -> list[str]`; `Machine.interval()` → 10 / 30 / 60 per normale / emergenza / batteria.

- [ ] **Step 1: Scrivi i test falliti** in `tests/test_state.py` (classe `BatteriaTest`):
  - `test_three_blackouts_go_batteria`: da `EMERGENZA`, 3× `feed_blackout(True)` → ultimo ritorno `[POWERSAVE_ON, NOTIFY_BATTERIA]`, `state == BATTERIA`.
  - `test_not_down_resets_blackout_count`: `[True, True, False, True, True]` → ancora `EMERGENZA`.
  - `test_blackout_ignored_in_normale`: da `NORMALE`, `feed_blackout(True)` × 5 → `[]`, `NORMALE`.
  - `test_return_from_batteria`: in `BATTERIA`, `feed_blackout(False)` → `[POWERSAVE_OFF, NOTIFY_RETE_TORNATA]`, `state == EMERGENZA`; ancora `True` ×2 poi non basta per rientrare in `BATTERIA` (conteggio da 0).
  - `test_feed_ignored_in_batteria`: in `BATTERIA`, `feed(True)` × 5 → `[]`, `BATTERIA`.
  - `test_interval_batteria`: `interval() == 60`.
- [ ] **Step 2: Esegui, atteso FAIL** (`ImportError`): `PYTHONPATH=source .venv/bin/python -m unittest tests.test_state` oppure comando globale.
- [ ] **Step 3: Implementa** in `source/state.py`. `feed` ritorna `[]` subito se `state == BATTERIA`. `feed_blackout` come da test; contatore separato `self.bcount`, azzerato a ogni cambio stato. `interval` aggiunge il ramo 60.
- [ ] **Step 4: Esegui tutta la suite, atteso OK** (27 + nuovi).

### Task 2: Sonda Tapo, powersave, poweroff

**Files:**
- Modify: `source/tapo_find.py`, `source/netops.py`
- Test: `tests/test_tapo_find.py`, `tests/test_netops.py`

**Interfaces:**
- Produces: `tapo_find.blackout(scan=scan) -> bool` (True se nessun MAC di `KNOWN` trovato; eccezione da `scan` → True); `netops.set_powersave(on: bool, run=subprocess.run) -> bool`; `netops.poweroff(run=subprocess.run) -> bool`.

- [ ] **Step 1: Scrivi i test falliti.**
  - `test_tapo_find.py`: `blackout(fake_scan)` con `fake_scan` async che ritorna `{}` → `True`; `{"192.168.0.50": "aa:bb:cc:00:00:01"}` → `False`; solo MAC sconosciuto → `True`; solleva `OSError` → `True`.
  - `test_netops.py` (con `FakeRun` esistente): `set_powersave(True, run)` chiama `["sudo", "-n", "/usr/local/sbin/wifi-monitor-powersave", "on"]`, `False` → `"off"`; `poweroff(run)` chiama `["sudo", "-n", "/usr/bin/systemctl", "poweroff"]`; returncode 1 → ritorna `False`.
- [ ] **Step 2: Esegui, atteso FAIL** (`AttributeError`).
- [ ] **Step 3: Implementa** le tre funzioni; `set_powersave` e `poweroff` usano `_ok` esistente.
- [ ] **Step 4: Suite completa, atteso OK.**

### Task 3: Daemon (sonda, timer, spegnimento, coda su disco)

**Files:**
- Modify: `source/watchdog.py`
- Test: `tests/test_watchdog.py`

**Interfaces:**
- Consumes: Task 1 (`BATTERIA`, azioni, `feed_blackout`), Task 2 (`blackout`, `set_powersave`, `poweroff`).
- Produces: `Daemon(machine, probe, wifi, notify, sock_path, *, blackout=None, powersave=None, poweroff=None, queue_path=None, clock=time.monotonic, autonomia_s=UPS_AUTONOMIA_MIN*60*SICUREZZA)`. Con `blackout=None` il comportamento attuale resta identico (test esistenti invariati). Costanti modulo: `UPS_AUTONOMIA_MIN = 30`, `SICUREZZA = 0.75`, `BLACKOUT_EVERY = 60`, `MSG_BATTERIA`, `MSG_RETE_TORNATA`, `MSG_SPEGNIMENTO`. `Daemon.status()` invariato (`state` può valere `"batteria"`).

- [ ] **Step 1: Scrivi i test falliti** (estendi `Fakes` con `blackouts`, `powersave_calls`, `poweroff_calls`, clock manuale `fk.now`):
  - `test_blackout_probe_every_60s_in_emergenza`: portato in `EMERGENZA` (3 probe False), la sonda blackout non gira prima di +60 s dal `WIFI_ON`, poi ogni 60 s (clock avanza a mano).
  - `test_three_blackouts_enter_batteria`: dopo 3 sonde True → `powersave_calls == [True]`, notify contiene `MSG_BATTERIA`, `status()["state"] == "batteria"`.
  - `test_probe_not_called_in_batteria`: in `BATTERIA` la `probe` cavo non viene più chiamata.
  - `test_shutdown_after_autonomia`: con `autonomia_s=100`, a +99 s niente; a +100 s `MSG_SPEGNIMENTO` inviato e `poweroff_calls == [1]`; ulteriori tick non ripetono messaggio né poweroff.
  - `test_return_from_batteria_cancels_shutdown`: sonda False in `BATTERIA` → `powersave_calls == [True, False]`, `MSG_RETE_TORNATA`, oltre `autonomia_s` nessun poweroff.
  - `test_poweroff_failure_retries_without_duplicate_message`: `poweroff` ritorna False poi True → 2 chiamate, un solo `MSG_SPEGNIMENTO`.
  - `test_pending_saved_before_poweroff_and_loaded_at_start`: `notify` sempre False, `queue_path` tmp: dopo shutdown il file JSON contiene `MSG_BATTERIA` e `MSG_SPEGNIMENTO`; un nuovo `Daemon` sullo stesso `queue_path` ha gli stessi `pending`; con notify True al primo tick il file sparisce.
  - `test_reentering_emergenza_delays_first_blackout_probe`: dopo `EMERGENZA→NORMALE→EMERGENZA`, prima sonda a +60 s dal nuovo `WIFI_ON`, contatore da 0.
- [ ] **Step 2: Esegui, atteso FAIL.**
- [ ] **Step 3: Implementa in `Daemon.tick`.** Ordine: (a) se stato ≠ `BATTERIA`, `feed(probe())`; (b) se stato ∈ {`EMERGENZA`, `BATTERIA`} e `clock() >= _next_blackout`, `feed_blackout(self._blackout())` e `_next_blackout = clock() + BLACKOUT_EVERY`; (c) gestione azioni: `WIFI_ON` imposta anche `_next_blackout = clock() + BLACKOUT_EVERY`; `POWERSAVE_ON/OFF` come `wifi_want` (`powersave_want`, ritenta finché la callback ritorna True); `POWERSAVE_ON` imposta `battery_since = clock()`, `POWERSAVE_OFF` lo azzera; (d) se `battery_since` e `clock()-battery_since >= autonomia_s` e non `_shutdown_msg_sent`: accoda `MSG_SPEGNIMENTO` una sola volta; (e) svuota coda con `notify`; (f) se in shutdown: salva `pending` su `queue_path` (JSON) e chiama `poweroff()`; `_poweroff_done` solo se ritorna True. All'init carica `queue_path` se esiste; a coda vuota lo rimuove. Messaggi: testo chiaro in italiano, `MSG_BATTERIA` cita "blackout", `MSG_SPEGNIMENTO` cita "spegnimento forzato".
- [ ] **Step 4: Cabla `main()`:** `blackout=tapo_find.blackout`, `powersave=netops.set_powersave`, `poweroff=netops.poweroff`, `queue_path=<root>/output/pending.json`. Import `tapo_find` in cima a `watchdog.py`.
- [ ] **Step 5: Suite completa, atteso OK.**

### Task 4: Installazione, tray, documentazione

**Files:**
- Create: `source/powersave.sh`, `source/icons/batteria.svg`
- Modify: `source/install.sh`, `source/tray.py` (ICONS, LABELS), `docs/README.md`, `docs/decisioni.md`
- Test: `tests/test_tray.py`

**Interfaces:**
- Consumes: argv di Task 2 (`/usr/local/sbin/wifi-monitor-powersave on|off`, `/usr/bin/systemctl poweroff`).

- [ ] **Step 1: Test fallito** in `test_tray.py`: per `st in ("normale", "emergenza", "batteria", None)` esistono `ICONS[st]` (file) e `LABELS[st]`. Atteso FAIL (`KeyError` su `"batteria"`).
- [ ] **Step 2: Implementa tray:** `ICONS["batteria"]` → `icons/batteria.svg` (copia di `emergenza.svg` con `fill="#f77f00"`); `LABELS["batteria"] = "BATTERIA (blackout)"`.
- [ ] **Step 3: `source/powersave.sh`** (`#!/bin/bash`, `set -eu`, arg `on|off`, altro → exit 2). `on`: se `/run/wifi-monitor-maxfreq` non esiste, salva lì il valore di `cpu0/cpufreq/scaling_max_freq`; scrive `1` in `/sys/devices/system/cpu/intel_pstate/no_turbo`; scrive `1000000` in ogni `cpu*/cpufreq/scaling_max_freq`. `off`: `no_turbo=0`, ripristina il valore salvato su ogni cpu, rimuove il file.
- [ ] **Step 4: `install.sh`** (idempotente come l'esistente): copia `powersave.sh` in `/usr/local/sbin/wifi-monitor-powersave` (root, 755) con `sudo install`; scrive `/etc/sudoers.d/wifi-monitor` con `$USER ALL=(root) NOPASSWD: /usr/local/sbin/wifi-monitor-powersave on, /usr/local/sbin/wifi-monitor-powersave off, /usr/bin/systemctl poweroff`, validato con `visudo -cf` su file temporaneo prima di installarlo (0440).
- [ ] **Step 5: Verifica statica** (niente esecuzione, tocca CPU/sudo): `bash -n source/powersave.sh source/install.sh`; `shellcheck` se presente.
- [ ] **Step 6: Docs.** `README.md`: sezione `batteria` (ingresso, risparmio, durata 22 min 30 s, uscita, coda su disco), aggiorna "Limiti noti" (coda ora persistente solo allo spegnimento; riavvio del daemon in `batteria` riparte da `normale` e azzera il timer). `decisioni.md`: righe per sonda scan(), durata da link UPS, powersave CPU, ASM falso positivo da eccezione di rete.
- [ ] **Step 7: Suite completa, atteso OK.** Pendente utente (non automatizzato): `bash source/install.sh` (sudo).

---

## Self-review

- Copertura spec: FR-001 stato (T1), FR-002/003 sonda 3×60 s (T1+T2+T3), FR-004 risparmio (T3+T4), FR-005 avviso con coda (T3), FR-006 durata (T3 costanti), FR-007 avviso+poweroff (T3), INT-002 sudoers (T4).
- Coerenza tipi: nomi `feed_blackout`, `blackout`, `set_powersave`, `poweroff`, `autonomia_s`, `queue_path` identici tra task.
- Proporzione: piano senza corpi di funzione, solo firme, test e valori.
