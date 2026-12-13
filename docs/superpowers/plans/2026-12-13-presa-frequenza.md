# Presa opzionale e frequenza LAN: piano (v1.5.0)

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** dashboard con interruttore "Presa presente" e frequenza del controllo LAN.

**Architecture:** `Machine` riceve `lan_s` e `presa`. Il daemon le salva in `output/settings.json` e le espone sul socket. La dashboard le legge da `status` e le invia con `set`.

**Tech Stack:** Python 3 stdlib, GTK3, unittest.

**Spec:** `docs/superpowers/specs/2026-12-13-presa-frequenza-design.md`

## Global Constraints
- `lan_s`: intero 5–6000, iniziale 10, vale solo in `normale`. `presa`: iniziale `False`.
- Presa assente: riavvio powerline, attesa 120 s, avviso di fallimento.
- `emergenza` 30 s e `batteria` 60 s invariati.
- Nessun commit senza richiesta dell'utente.

## Review Focus
- Intervallo lungo con Wifi o Telegram in sospeso: il nuovo tentativo arriva entro 10 s, non dopo `lan_s` (task 2).
- `settings.json` corrotto o con tipi errati: valori iniziali, daemon vivo (task 2).
- `set lan abc`, `set lan 4`, `set presa forse`: ignorati (task 2).
- `output/` non scrivibile: l'impostazione vale in memoria, daemon vivo (task 2).
- Refresh ogni 3 s mentre l'utente scrive nel campo: il valore non viene sovrascritto (task 3, prova GTK).

---

### Task 1: Machine (`source/state.py`, `tests/test_state.py`)
**Produces:** `Machine.lan_s: int = 10`, `Machine.presa: bool = True`, `Machine.set_presa(on: bool)`.
- [ ] Test: `lan_s=60` dà `interval() == 60` in `normale`, 30 in `emergenza`.
- [ ] Test: `set_presa(False)`: tick 3 `[POWERLINE_REBOOT]`, tick 7 `[NOTIFY_RIPRISTINO_FALLITO]`, mai `PRESA_CYCLE`.
- [ ] Test: `set_presa` a metà scala riporta `step == 0`.
- [ ] Implementare (la scala senza presa è `SCALA` filtrata da `PRESA_CYCLE`). Suite verde.

### Task 2: Daemon (`source/watchdog.py`, `tests/test_watchdog.py`)
**Consumes:** task 1.
**Produces:** `Daemon(..., settings_path=None)`, comandi `set lan <s>`, `set presa on|off`, `status()` con `lan_s` e `presa`, `Daemon.sleep_s() -> int`.
- [ ] Test: comandi, persistenza, valori non validi, file corrotto, `sleep_s`.
- [ ] Implementare. `set lan` in `normale` interrompe l'attesa. `sleep_s` = `min(interval, 10)` se `wifi_want`, `powersave_want` o `pending` in sospeso. `main()` passa `output/settings.json`.

### Task 3: Dashboard (`source/dashboard.py`, `tests/test_tray.py`)
**Consumes:** `status()` del task 2.
**Produces:** `view(info)` con `settings_enabled`, `lan_s`, `presa`.
- [ ] Test `view`: daemon vecchio o fermo disattiva i controlli.
- [ ] Implementare `Switch` "_Presa presente" e `SpinButton` "_Controllo LAN (s)" (5–6000, passo 5). Niente aggiornamento del campo se ha il focus.
- [ ] Prova GTK: istanziare `Dashboard`, verificare i comandi inviati, fare uno screenshot.

### Task 4: docs e versione
- [ ] `VERSION = "1.5.0"`; aggiornare `docs/scala-emergenza.md`, `docs/comandi-cli.md`, `CLAUDE.md`. Suite completa.
