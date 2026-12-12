# Dashboard manuale e connessione unica Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Finestra da click sulla tray per passare da Auto a manuale (`normale`/`emergenza`), con una sola connessione attiva alla volta.

**Architecture:** `Machine` acquisisce la modalità manuale. Il `Daemon` riceve `link(on)` e `wifi_up()` iniettati e allinea cavo e Wifi a ogni tick. La tray apre `dashboard.py`, che parla col daemon dal socket Unix.

**Tech Stack:** Python 3 stdlib, GTK3 (PyGObject), nmcli, polkit, unittest.

**Spec:** `docs/superpowers/specs/2026-12-12-dashboard-manuale-design.md`

## Global Constraints

- Nessuna dipendenza nuova.
- Cavo `enp1s0`, Wifi `wlo1`. `normale`: solo cavo. `emergenza`/`batteria`: solo Wifi.
- Mai senza rete per scelta del daemon: si stacca la vecchia solo dopo aver verificato la nuova.
- Collegamento cavo: attesa massima 10 s.
- `VERSION = "1.4.0"`. Lingua: italiano.
- Memoria (PSS): daemon ≤ 15 MB, tray ≤ 30 MB.
- Test: `PYTHONPATH=source .venv/bin/python -m unittest discover -s tests` (oggi 115, tutti verdi). Niente test su hardware nella suite.
- Branch `dashboard-manuale`. Il primo commit include spec e piano.
- `link=None` e `wifi_up=None` nel `Daemon` = comportamento di oggi: i test esistenti non cambiano.

## Review Focus

- Regola polkit non installata (`link(False)` fallisce): il cavo resta, le sonde continuano, nessuna scala falsa (Task 3).
- Powerline spento, cavo senza portante (`link(True)` fallisce): conta come sonda fallita, Wifi resta, la scala procede (Task 3).
- Wifi non associato: il cavo non viene mai staccato (Task 3).
- Stesso comando manuale due volte: un solo Telegram (Task 1).
- Comando socket non valido (`manual batteria`, `manual`): ignorato, daemon vivo (Task 4).

---

### Task 1: Modalità manuale in `Machine`

**Files:** Modify `source/state.py`; Test `tests/test_state.py`

**Interfaces — Produces:**
- `Machine.auto: bool` (default `True`)
- `Machine.set_manual(state: str) -> list[str]` (`state` in `NORMALE`, `EMERGENZA`)
- `Machine.set_auto() -> list[str]`
- costanti `NOTIFY_MANUALE = "notify_manuale"`, `NOTIFY_AUTO = "notify_auto"`

- [ ] **Step 1: Test** (aggiungere agli import `NOTIFY_AUTO, NOTIFY_MANUALE, POWERSAVE_OFF`)

```python
class ManualeTest(unittest.TestCase):
    def test_manual_emergenza(self):
        m = Machine()
        self.assertEqual(m.set_manual(EMERGENZA), [WIFI_ON, NOTIFY_MANUALE])
        self.assertEqual((m.state, m.auto), (EMERGENZA, False))

    def test_manual_ignores_probes_and_blackout(self):
        m = Machine()
        m.set_manual(EMERGENZA)
        for _ in range(10):
            self.assertEqual(m.feed(True) + m.feed(False) + m.feed_blackout(True), [])
        self.assertEqual(m.state, EMERGENZA)

    def test_same_command_twice_is_silent(self):
        m = Machine()
        m.set_manual(NORMALE)
        self.assertEqual(m.set_manual(NORMALE), [])

    def test_manual_from_batteria_restores_power(self):
        m = Machine()
        m.state = BATTERIA
        self.assertEqual(m.set_manual(NORMALE), [POWERSAVE_OFF, WIFI_OFF, NOTIFY_MANUALE])

    def test_manual_batteria_rejected(self):
        with self.assertRaises(ValueError):
            Machine().set_manual(BATTERIA)

    def test_auto_resumes_with_counters_zero(self):
        m = Machine()
        m.feed(False); m.feed(False)
        m.set_manual(NORMALE)
        self.assertEqual(m.set_auto(), [NOTIFY_AUTO])
        self.assertEqual(m.set_auto(), [])
        self.assertEqual(m.feed(False), [])
        self.assertEqual(m.count, 1)
```

- [ ] **Step 2:** eseguire la suite; `ManualeTest` FAIL.
- [ ] **Step 3: Implementare.** `set_manual` e `set_auto` azzerano `count`, `bcount` e la scala (`_scala_reset`). `feed` e `feed_blackout` ritornano `[]` se `not self.auto`.
- [ ] **Step 4:** suite verde.
- [ ] **Step 5:** commit `feat: add manual mode to state machine` (con spec e piano).

---

### Task 2: Collegamento del cavo in `netops` e permesso polkit

**Files:** Modify `source/netops.py`, `source/install.sh`; Test `tests/test_netops.py`

**Interfaces — Produces:**
- `netops.connected(iface: str, run=subprocess.run) -> bool`
- `netops.set_link(iface: str, on: bool, run=subprocess.run) -> bool`, idempotente

Stato letto con `nmcli -g GENERAL.STATE device show <iface>`: stdout `100 (connected)`, `30 (disconnected)`, `20 (unavailable)`.

- `connected`: vero solo se lo stato è 100.
- `set_link(on=True)`: se 100 ritorna `True` senza toccare (riattivare farebbe cadere il link); altrimenti `nmcli --wait 10 device connect <iface>`.
- `set_link(on=False)`: se stato ≤ 30 ritorna `True` senza toccare; altrimenti `nmcli --wait 10 device disconnect <iface>`.
- Stato illeggibile (nmcli fallisce): `False`.

- [ ] **Step 1: Test.** Estendere `FakeRun` con `stdouts=None` (lista consumata in ordine, default `""`).

```python
class LinkTest(unittest.TestCase):
    def test_already_connected_not_reactivated(self):
        run = FakeRun(stdouts=["100 (connected)\n"])
        self.assertTrue(netops.set_link("enp1s0", True, run=run))
        self.assertEqual(len(run.calls), 1)

    def test_connect_when_down(self):
        run = FakeRun(stdouts=["30 (disconnected)\n"])
        self.assertTrue(netops.set_link("enp1s0", True, run=run))
        self.assertEqual(run.calls[-1], ["nmcli", "--wait", "10", "device", "connect", "enp1s0"])

    def test_disconnect_when_up(self):
        run = FakeRun(stdouts=["100 (connected)\n"])
        self.assertTrue(netops.set_link("enp1s0", False, run=run))
        self.assertEqual(run.calls[-1], ["nmcli", "--wait", "10", "device", "disconnect", "enp1s0"])

    def test_no_carrier_disconnect_is_noop(self):
        run = FakeRun(stdouts=["20 (unavailable)\n"])
        self.assertTrue(netops.set_link("enp1s0", False, run=run))
        self.assertEqual(len(run.calls), 1)

    def test_denied_is_false(self):
        run = FakeRun(returncodes=[0, 1], stdouts=["100 (connected)\n"])
        self.assertFalse(netops.set_link("enp1s0", False, run=run))

    def test_unreadable_state_is_false(self):
        self.assertFalse(netops.set_link("enp1s0", True, run=FakeRun(returncodes=[1])))
```

- [ ] **Step 2:** `LinkTest` FAIL.
- [ ] **Step 3: Implementare.** In `install.sh` la regola polkit concede `enable-disable-wifi` **o** `org.freedesktop.NetworkManager.network-control` allo stesso utente; aggiornare il messaggio stampato e il `grep` finale.
- [ ] **Step 4:** suite verde; `bash -n source/install.sh` senza output.
- [ ] **Step 5:** commit `feat: idempotent cable connect/disconnect and polkit rule`.

---

### Task 3: Una connessione alla volta nel `Daemon` (Auto)

**Files:** Modify `source/watchdog.py`; Test `tests/test_watchdog.py`

**Interfaces:**
- Consumes: `netops.set_link`, `netops.connected` (iniettati).
- Produces: `Daemon(..., link=None, wifi_up=None)`; `link: (bool) -> bool`, `wifi_up: () -> bool`.

Regole:
- Sonda in `emergenza` con `link`: prima `link(True)`; se fallisce, `ok=False`, `gateway_ok=False`, `probe` non chiamata.
- `wifi_want is False` (verso `normale`): prima `link(True)`, poi `wifi(False)`. Se `link(True)` fallisce, riprova al tick dopo e il Wifi non si tocca.
- A fine allineamento, se stato ≠ `normale`, `machine.count == 0` (nessuna conferma in corso), `wifi_want is None` e `wifi_up()`: `link(False)`.
- L'allineamento sta dove oggi c'è il blocco `wifi_want`, quindi prima dell'azione di scala.

- [ ] **Step 1: Test**

```python
class Rete:
    def __init__(self):
        self.cable = self.can_drop = self.wifi_ok = self.up = True

    def link(self, on):
        if on and not self.cable or not on and not self.can_drop:
            return False
        self.up = on
        return True


def make_l(fk, rete):
    d = tempfile.mkdtemp()
    return Daemon(Machine(), fk.probe, fk.wifi, fk.notify, os.path.join(d, "x.sock"),
                  link=rete.link, wifi_up=lambda: rete.wifi_ok)


def run(d, n):
    for _ in range(n):
        d.tick()


class ConnessioneUnicaTest(unittest.TestCase):
    def test_emergenza_drops_cable(self):
        rete = Rete()
        d = make_l(Fakes(), rete)
        run(d, 3)
        self.assertFalse(rete.up)
        run(d, 1)  # sonda: cavo su, fallita, di nuovo giù
        self.assertFalse(rete.up)

    def test_recovery_keeps_cable_during_confirmations(self):
        rete, fk = Rete(), Fakes(probes=[False] * 3 + [True] * 3)
        d = make_l(fk, rete)
        run(d, 4)
        self.assertTrue(rete.up)
        run(d, 2)
        self.assertEqual(d.machine.state, "normale")
        self.assertTrue(rete.up)
        self.assertEqual(fk.wifi_calls, [True, False])

    def test_dead_cable_counts_as_failed_probe(self):
        rete, fk = Rete(), Fakes()
        d = make_l(fk, rete)
        run(d, 3)
        rete.cable = False
        calls = fk.probe_calls
        run(d, 3)
        self.assertEqual(fk.probe_calls, calls)
        self.assertEqual((d.machine.state, fk.wifi_calls), ("emergenza", [True]))
        self.assertGreater(d.machine.wait, 0)

    def test_wifi_not_associated_keeps_cable(self):
        rete = Rete()
        rete.wifi_ok = False
        run(make_l(Fakes(), rete), 5)
        self.assertTrue(rete.up)

    def test_disconnect_denied_keeps_probing(self):
        rete, fk = Rete(), Fakes()
        rete.can_drop = False
        d = make_l(fk, rete)
        run(d, 5)
        self.assertEqual((rete.up, fk.probe_calls), (True, 5))

    def test_wifi_stays_if_cable_cannot_connect_at_start(self):
        rete, fk = Rete(), Fakes(probes=[True])
        rete.cable = False
        d = make_l(fk, rete)
        d.wifi_want = False
        run(d, 1)
        self.assertEqual(fk.wifi_calls, [])
        rete.cable = True
        run(d, 1)
        self.assertEqual(fk.wifi_calls, [False])
```

- [ ] **Step 2:** `ConnessioneUnicaTest` FAIL (`unexpected keyword argument 'link'`).
- [ ] **Step 3: Implementare** secondo le regole.
- [ ] **Step 4:** suite verde.
- [ ] **Step 5:** commit `feat: keep a single connection, probe cable on demand`.

---

### Task 4: Comandi manuali, uscita, PID, collegamento in `main`

**Files:** Modify `source/watchdog.py`; Test `tests/test_watchdog.py`

**Interfaces:**
- Consumes: Task 1, 2, 3.
- Produces: comandi socket `manual normale`, `manual emergenza`, `auto`; `status()` con chiave `"auto": bool`; il file `<sock>.lock` contiene il PID del daemon.
- Testi: `MSG_MANUALE = "Modalità MANUALE: {}. Sonde, ripristino e blackout disattivati"` (con `machine.state`), `MSG_AUTO = "Modalità automatica ripristinata"`.

Regole:
- In manuale `tick` non chiama `probe` né `blackout`.
- `serve` ritorna subito dopo `manual`/`auto`, così il tick successivo applica il cambio.
- Comando sconosciuto: ignorato.
- `close()` con `link`: se `link(True)` riesce, `wifi(False)`; altrimenti Wifi invariato.
- Lock: aprire in `"a+"`, dopo il flock troncare e scrivere il PID. `listen(16)`.
- `main`: `link=partial(netops.set_link, IFACE)`, `wifi_up=partial(netops.connected, "wlo1")`.

- [ ] **Step 1: Test**

```python
class ManualeDaemonTest(unittest.TestCase):
    def serve_cmd(self, d, line):
        c = socket.socket(socket.AF_UNIX)
        c.connect(d.sock_path)
        c.sendall(line.encode())
        c.close()
        d.serve(0.2)

    def setUp(self):
        self.fk, self.rete = Fakes(), Rete()
        self.d = make_l(self.fk, self.rete)
        self.d.start_server()
        self.addCleanup(self.d.close)

    def test_manual_emergenza_and_back(self):
        self.serve_cmd(self.d, "manual emergenza\n")
        self.d.tick()
        self.assertEqual((self.fk.probe_calls, self.fk.wifi_calls, self.rete.up), (0, [True], False))
        self.assertEqual(self.fk.notify_calls, [MSG_MANUALE.format("emergenza")])
        self.assertFalse(self.d.status()["auto"])
        self.serve_cmd(self.d, "auto\n")
        self.d.tick()
        self.assertEqual(self.fk.probe_calls, 1)

    def test_invalid_commands_ignored(self):
        for line in ("manual batteria\n", "manual\n", "boh\n"):
            self.serve_cmd(self.d, line)
        self.assertTrue(self.d.status()["auto"])
        self.assertFalse(self.d.stopping)

    def test_close_reconnects_cable_then_wifi_off(self):
        self.rete.up = False
        self.d.close()
        self.assertEqual((self.rete.up, self.fk.wifi_calls), (True, [False]))

    def test_close_with_dead_cable_keeps_wifi(self):
        self.rete.cable = False
        self.d.close()
        self.assertEqual(self.fk.wifi_calls, [])

    def test_lock_holds_pid_even_after_second_start(self):
        with self.assertRaises(SystemExit):
            Daemon(Machine(), None, None, None, self.d.sock_path).start_server()
        with open(self.d.sock_path + ".lock") as f:
            self.assertEqual(int(f.read()), os.getpid())
```

- [ ] **Step 2:** `ManualeDaemonTest` FAIL.
- [ ] **Step 3: Implementare.** `close()` può girare due volte nei test (cleanup): deve restare sicuro.
- [ ] **Step 4:** suite verde.
- [ ] **Step 5:** commit `feat: manual mode over daemon socket`.

---

### Task 5: Dashboard, riavvio daemon, versione, docs

**Files:** Create `source/dashboard.py`; Modify `source/tray.py`, `source/version.py`, `CLAUDE.md`, `docs/scala-emergenza.md`; Test `tests/test_tray.py`

**Interfaces:**
- Consumes: comandi socket e `status()` del Task 4.
- Produces in `tray.py`:
  - `send_cmd(sock_path: str, cmd: str) -> None` (sostituisce il corpo di `send_stop`)
  - `keep_last(info, last, misses: int, limit: int = 10) -> tuple[dict | None, int]`
  - `restart_daemon(sock_path, spawn, kill=os.kill, wait_s=10.0) -> None`
  - `tooltip` aggiunge ` (manuale)` se `info.get("auto", True)` è falso
- Produces in `dashboard.py`: `view(info) -> dict` e `class Dashboard(sock_path, on_restart)` con `show()` e `update(info)`.

`view(info)` ritorna `{"auto": bool, "auto_enabled": bool, "manual_enabled": bool, "selected": "normale"|"emergenza"|None}`. `auto_enabled` è falso se `info` è `None` o senza chiave `auto` (daemon vecchio). `manual_enabled` è vero solo se `auto_enabled` e non `auto`. `selected` è `None` in `batteria` o senza daemon.

`restart_daemon`: `send_cmd(stop)`; attende che il flock su `<sock>.lock` si liberi (`wait_s`); se resta preso manda `SIGTERM` al PID del file, attende `wait_s / 2`, poi `SIGKILL`; infine `spawn()`. Segnali solo con lock preso (PID altrimenti forse riusato). File vuoto o mancante: nessun segnale.

- [ ] **Step 1: Test** (`import dashboard`, `import fcntl`, `import signal`)

```python
class DashboardTest(unittest.TestCase):
    def test_view(self):
        self.assertEqual(dashboard.view(None), {"auto": True, "auto_enabled": False,
                                                "manual_enabled": False, "selected": None})
        self.assertFalse(dashboard.view({"state": "normale"})["auto_enabled"])
        v = dashboard.view({"state": "emergenza", "auto": False})
        self.assertEqual((v["manual_enabled"], v["selected"]), (True, "emergenza"))
        self.assertIsNone(dashboard.view({"state": "batteria", "auto": True})["selected"])

    def test_keep_last_hides_busy_daemon(self):
        last = {"state": "normale"}
        self.assertEqual(tray.keep_last(None, last, 0), (last, 1))
        self.assertEqual(tray.keep_last(None, last, 10), (None, 11))
        self.assertEqual(tray.keep_last(last, None, 7), (last, 0))

    def test_tooltip_manual(self):
        tip = tray.tooltip({"state": "emergenza", "version": "1", "auto": False}, "1")
        self.assertIn("(manuale)", tip)

    def test_restart_without_daemon_only_spawns(self):
        spawned, killed = [], []
        tray.restart_daemon(os.path.join(tempfile.mkdtemp(), "s.sock"),
                            lambda: spawned.append(1), kill=lambda *a: killed.append(a))
        self.assertEqual((spawned, killed), ([1], []))

    def test_restart_kills_hung_daemon(self):
        p = os.path.join(tempfile.mkdtemp(), "s.sock")
        lock = open(p + ".lock", "w")
        lock.write("4242")
        lock.flush()
        fcntl.flock(lock, fcntl.LOCK_EX)
        spawned, killed = [], []

        def kill(pid, sig):
            killed.append((pid, sig))
            if sig == signal.SIGKILL:
                lock.close()

        tray.restart_daemon(p, lambda: spawned.append(1), kill=kill, wait_s=0.2)
        self.assertEqual(killed, [(4242, signal.SIGTERM), (4242, signal.SIGKILL)])
        self.assertEqual(spawned, [1])
```

- [ ] **Step 2:** FAIL (`No module named 'dashboard'`).
- [ ] **Step 3: Implementare.** Finestra come nello spec: `Gtk.Switch` per Auto, due `Gtk.RadioButton` più un terzo invisibile per "nessuno", `Gtk.Button`. Gli aggiornamenti da codice non devono rimandare comandi (flag di guardia). Chiudere la finestra la nasconde (`delete-event`). In `tray.py`: `icon.connect("activate", ...)` apre la dashboard; il menu resta; `refresh` usa `keep_last` e aggiorna la dashboard; `gi` si importa solo dentro funzioni/`Dashboard`, così i test girano senza display; `restart_daemon` gira in un `threading.Thread`.
- [ ] **Step 4:** suite verde.
- [ ] **Step 5: Versione e docs.** `VERSION = "1.4.0"`. `CLAUDE.md`: modalità manuale, `dashboard.py`, regola "una sola connessione", permesso polkit. `docs/scala-emergenza.md`: in `emergenza` il cavo si collega solo durante il controllo; in manuale niente scala. `docs/comandi-cli.md` (già scritto): controllare che comandi socket e `nmcli` corrispondano al codice, collegarlo da `docs/README.md`, includerlo nel commit.
- [ ] **Step 6:** commit `feat: tray dashboard with manual mode, bump to 1.4.0`.

---

## Dopo il piano (a mano, con l'utente)

1. `bash source/install.sh` (sudo).
2. "Riavvia daemon" dalla finestra.
3. Da Tailscale o console locale (le sessioni sull'IP del cavo cadono): manuale `emergenza`, `nmcli device`, poi `normale`, poi Auto.
4. `bash tests/measure_rss.sh`.
