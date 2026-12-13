import json
import os
import socket
import tempfile
import time
import unittest

import netops
from state import EMERGENZA, PRESA_CYCLE, Machine
from version import VERSION
from watchdog import (MSG_BATTERIA, MSG_EMERGENZA, MSG_MANUALE, MSG_NORMALE,
                      MSG_POWERLINE_FALLITO, MSG_POWERLINE_REBOOT,
                      MSG_PRESA_CYCLE, MSG_PRESA_FALLITA, MSG_PRESA_GIA_SPENTA,
                      MSG_PRESA_INCERTA, MSG_RETE_TORNATA,
                      MSG_RIPRISTINO_FALLITO, MSG_SPEGNIMENTO, Daemon,
                      scala_actions)


class Fakes:
    def __init__(self, probes=(), wifi_results=(), notify_results=(),
                 blackouts=(), poweroff_results=()):
        self.blackouts = list(blackouts)
        self.poweroff_results = list(poweroff_results)
        self.blackout_calls = 0
        self.probe_calls = 0
        self.powersave_calls = []
        self.poweroff_calls = 0
        self.probes = list(probes)
        self.wifi_results = list(wifi_results)
        self.notify_results = list(notify_results)
        self.wifi_calls = []
        self.notify_calls = []

    def blackout(self):
        self.blackout_calls += 1
        return self.blackouts.pop(0) if self.blackouts else True

    def powersave(self, on):
        self.powersave_calls.append(on)
        return True

    def poweroff(self):
        self.poweroff_calls += 1
        return self.poweroff_results.pop(0) if self.poweroff_results else True

    def probe(self):
        self.probe_calls += 1
        return self.probes.pop(0) if self.probes else False

    def wifi(self, on):
        self.wifi_calls.append(on)
        return self.wifi_results.pop(0) if self.wifi_results else True

    def notify(self, text):
        self.notify_calls.append(text)
        return self.notify_results.pop(0) if self.notify_results else True


def make(fk, sock="x.sock"):
    d = tempfile.mkdtemp()
    return Daemon(Machine(), fk.probe, fk.wifi, fk.notify, os.path.join(d, sock))


class Clock:
    def __init__(self):
        self.t = 0

    def __call__(self):
        return self.t


def make_b(fk, clock, queue_path=None, **kw):
    d = tempfile.mkdtemp()
    return Daemon(Machine(), fk.probe, fk.wifi, fk.notify, os.path.join(d, "x.sock"),
                  blackout=fk.blackout, powersave=fk.powersave, poweroff=fk.poweroff,
                  clock=clock, queue_path=queue_path, **kw)


def tick_at(d, clock, t):
    clock.t = t
    d.tick()


def to_batteria(d, clock):
    """emergenza a t=2 (prima sonda blackout a t=62), poi blackout a 62, 122, 182."""
    for t in (0, 1, 2, 62, 122, 182):
        tick_at(d, clock, t)


def ask(path, line):
    c = socket.socket(socket.AF_UNIX)
    c.connect(path)
    c.sendall(line.encode())
    data = c.recv(1024)
    c.close()
    return data


class TickTest(unittest.TestCase):
    def test_emergenza_turns_wifi_on_and_queues_message(self):
        fk = Fakes()
        d = make(fk)
        for _ in range(3):
            d.tick()
        self.assertEqual(fk.wifi_calls, [True])
        self.assertEqual(fk.notify_calls, [MSG_EMERGENZA])

    def test_message_retried_until_sent(self):
        fk = Fakes(notify_results=[False, False, True])
        d = make(fk)
        for _ in range(3):
            d.tick()
        d.tick()
        d.tick()
        self.assertEqual(fk.notify_calls, [MSG_EMERGENZA] * 3)
        self.assertEqual(d.pending, [])

    def test_wifi_failure_retried_next_tick(self):
        fk = Fakes(wifi_results=[False, True])
        d = make(fk)
        for _ in range(4):
            d.tick()
        self.assertEqual(fk.wifi_calls, [True, True])

    def test_return_normale_turns_wifi_off_and_notifies(self):
        fk = Fakes(probes=[False] * 3 + [True] * 3)
        d = make(fk)
        for _ in range(6):
            d.tick()
        self.assertEqual(fk.wifi_calls, [True, False])
        self.assertEqual(fk.notify_calls, [MSG_EMERGENZA, MSG_NORMALE])


class BatteriaDaemonTest(unittest.TestCase):
    def test_blackout_probe_every_60s_in_emergenza(self):
        fk, clk = Fakes(), Clock()
        d = make_b(fk, clk)
        for t in (0, 1, 2, 61):
            tick_at(d, clk, t)
        self.assertEqual(fk.blackout_calls, 0)
        tick_at(d, clk, 62)
        tick_at(d, clk, 63)
        self.assertEqual(fk.blackout_calls, 1)
        tick_at(d, clk, 122)
        self.assertEqual(fk.blackout_calls, 2)

    def test_three_blackouts_enter_batteria(self):
        fk, clk = Fakes(), Clock()
        d = make_b(fk, clk)
        to_batteria(d, clk)
        self.assertEqual(fk.powersave_calls, [True])
        self.assertIn(MSG_BATTERIA, fk.notify_calls)
        self.assertEqual(d.status()["state"], "batteria")

    def test_cable_probe_not_called_in_batteria(self):
        fk, clk = Fakes(), Clock()
        d = make_b(fk, clk)
        to_batteria(d, clk)
        before = fk.probe_calls
        tick_at(d, clk, 183)
        self.assertEqual(fk.probe_calls, before)

    def test_shutdown_after_autonomia(self):
        fk, clk = Fakes(), Clock()
        d = make_b(fk, clk, autonomia_s=100)
        to_batteria(d, clk)  # battery_since = 182
        tick_at(d, clk, 281)
        self.assertEqual(fk.poweroff_calls, 0)
        tick_at(d, clk, 282)
        self.assertEqual(fk.poweroff_calls, 1)
        self.assertEqual(fk.notify_calls.count(MSG_SPEGNIMENTO), 1)
        tick_at(d, clk, 283)
        tick_at(d, clk, 400)
        self.assertEqual(fk.poweroff_calls, 1)
        self.assertEqual(fk.notify_calls.count(MSG_SPEGNIMENTO), 1)

    def test_return_from_batteria_cancels_shutdown(self):
        fk, clk = Fakes(blackouts=[True, True, True, False]), Clock()
        d = make_b(fk, clk, autonomia_s=100)
        to_batteria(d, clk)
        tick_at(d, clk, 242)  # rete torna
        self.assertEqual(fk.powersave_calls, [True, False])
        self.assertIn(MSG_RETE_TORNATA, fk.notify_calls)
        tick_at(d, clk, 1000)
        self.assertEqual(fk.poweroff_calls, 0)

    def test_poweroff_failure_retries_without_duplicate_message(self):
        fk, clk = Fakes(poweroff_results=[False, True]), Clock()
        d = make_b(fk, clk, autonomia_s=100)
        to_batteria(d, clk)
        tick_at(d, clk, 282)
        tick_at(d, clk, 283)
        tick_at(d, clk, 284)
        self.assertEqual(fk.poweroff_calls, 2)
        self.assertEqual(fk.notify_calls.count(MSG_SPEGNIMENTO), 1)

    def test_pending_saved_before_poweroff_and_loaded_at_start(self):
        q = os.path.join(tempfile.mkdtemp(), "pending.json")
        fk, clk = Fakes(notify_results=[False] * 100), Clock()
        d = make_b(fk, clk, queue_path=q, autonomia_s=100)
        to_batteria(d, clk)
        tick_at(d, clk, 282)
        with open(q) as f:
            saved = json.load(f)
        self.assertIn(MSG_BATTERIA, saved)
        self.assertEqual(saved[-1], MSG_SPEGNIMENTO)
        fk2 = Fakes()
        d2 = make_b(fk2, Clock(), queue_path=q)
        self.assertEqual(d2.pending, saved)
        d2.tick()
        self.assertEqual(fk2.notify_calls, saved)
        self.assertFalse(os.path.exists(q))

    def test_close_in_batteria_restores_powersave(self):
        fk, clk = Fakes(), Clock()
        d = make_b(fk, clk)
        to_batteria(d, clk)
        d.close()
        self.assertEqual(fk.powersave_calls, [True, False])

    def test_close_outside_batteria_does_not_touch_powersave(self):
        fk, clk = Fakes(), Clock()
        d = make_b(fk, clk)
        tick_at(d, clk, 0)
        d.close()
        self.assertEqual(fk.powersave_calls, [])

    def test_reentering_emergenza_delays_first_blackout_probe(self):
        fk, clk = Fakes(probes=[False] * 3 + [True] * 3 + [False] * 3), Clock()
        d = make_b(fk, clk)
        for t in (0, 1, 2, 10, 11, 12, 100, 101, 102, 161):
            tick_at(d, clk, t)
        self.assertEqual(fk.blackout_calls, 0)
        tick_at(d, clk, 162)
        self.assertEqual(fk.blackout_calls, 1)


class SocketTest(unittest.TestCase):
    def test_status_over_socket(self):
        d = make(Fakes())
        d.start_server()
        try:
            c = socket.socket(socket.AF_UNIX)
            c.connect(d.sock_path)
            c.sendall(b"status\n")
            d.serve(0.2)
            reply = json.loads(c.recv(1024))
            c.close()
            self.assertEqual(reply["state"], "normale")
            self.assertEqual(reply["version"], VERSION)
        finally:
            d.close()

    def test_stop_over_socket(self):
        d = make(Fakes())
        d.start_server()
        try:
            c = socket.socket(socket.AF_UNIX)
            c.connect(d.sock_path)
            c.sendall(b"stop\n")
            d.serve(0.2)
            c.close()
            self.assertTrue(d.stopping)
        finally:
            d.close()

    def test_second_instance_exits(self):
        d1 = make(Fakes())
        d1.start_server()
        try:
            d2 = Daemon(Machine(), None, None, None, d1.sock_path)
            with self.assertRaises(SystemExit):
                d2.start_server()
        finally:
            d1.close()

    def test_stale_socket_replaced(self):
        d = make(Fakes())
        s = socket.socket(socket.AF_UNIX)
        s.bind(d.sock_path)
        s.close()  # file resta, nessun listener
        d.start_server()
        d.close()



class ScalaDaemonTest(unittest.TestCase):
    def setUp(self):
        self.fk = Fakes(blackouts=[False] * 50)
        self.clock = Clock()
        self.seen = []  # quanti messaggi erano già stati inviati quando l'azione è partita

    def act(self, name, result=True):
        def f():
            self.seen.append((name, len(self.fk.notify_calls)))
            return result
        return f

    def run_ticks(self, n, **kw):
        d = make_b(self.fk, self.clock, **kw)
        for i in range(n):
            tick_at(d, self.clock, i * 30)
        return d

    def test_reboot_after_notification(self):
        self.run_ticks(6, powerline=self.act("reboot"), presa=self.act("presa"))
        self.assertEqual(self.seen, [("reboot", 2)])  # emergenza + avviso riavvio già inviati
        self.assertEqual(self.fk.notify_calls[-1], MSG_POWERLINE_REBOOT)

    def test_reboot_failure_notified(self):
        self.run_ticks(6, powerline=self.act("reboot", False))
        self.assertEqual(self.fk.notify_calls[-2:], [MSG_POWERLINE_REBOOT, MSG_POWERLINE_FALLITO])

    def test_presa_two_ticks_later(self):
        self.run_ticks(8, powerline=self.act("reboot"), presa=self.act("presa"))
        self.assertEqual([n for n, _ in self.seen], ["reboot", "presa"])
        self.assertEqual(self.fk.notify_calls[-1], MSG_PRESA_CYCLE)

    def test_presa_failure_notified(self):
        self.run_ticks(8, powerline=self.act("reboot"), presa=self.act("presa", False))
        self.assertEqual(self.fk.notify_calls[-1], MSG_PRESA_FALLITA)

    def test_final_failure_notified(self):
        self.run_ticks(12, powerline=self.act("reboot"), presa=self.act("presa"))
        self.assertEqual(self.fk.notify_calls[-1], MSG_RIPRISTINO_FALLITO)

    def test_action_runs_even_if_telegram_down(self):
        self.fk.notify_results = [False] * 50
        self.run_ticks(6, powerline=self.act("reboot"))
        self.assertEqual([n for n, _ in self.seen], ["reboot"])

    def test_without_actions_wired_no_crash(self):
        self.run_ticks(12)
        self.assertEqual(self.fk.notify_calls[-1], MSG_RIPRISTINO_FALLITO)


    def test_presa_uncertain_result_notified(self):
        self.run_ticks(8, powerline=self.act("reboot"), presa=self.act("presa", None))
        self.assertEqual(self.fk.notify_calls[-1], MSG_PRESA_INCERTA)

    def test_gateway_up_means_no_actions_and_checked_only_on_failure(self):
        calls = []
        self.run_ticks(8, powerline=self.act("reboot"), presa=self.act("presa"),
                       gateway=lambda: calls.append(1) or True)
        self.assertEqual(self.seen, [])
        self.assertEqual(len(calls), 8)  # probe sempre fallita -> gateway controllato ogni volta
        fk = Fakes(probes=[True] * 3, blackouts=[False] * 50)
        calls.clear()
        d = make_b(fk, Clock(), gateway=lambda: calls.append(1) or True)
        for _ in range(3):
            d.tick()
        self.assertEqual(calls, [])  # probe ok -> nessun ping al gateway

    def test_blackout_seen_in_same_tick_cancels_action(self):
        fk = Fakes(blackouts=[False, True])
        seen = []
        d = make_b(fk, self.clock, powerline=lambda: seen.append(1) or True)
        for t in (0, 30, 60, 90, 120, 180):  # a t=180 sonda blackout e reboot nello stesso tick
            tick_at(d, self.clock, t)
        self.assertEqual(seen, [])
        self.assertNotIn(MSG_POWERLINE_REBOOT, fk.notify_calls)
        self.assertNotIn(MSG_POWERLINE_REBOOT, d.pending)


class ScalaActionsTest(unittest.TestCase):
    def test_missing_config_wires_nothing(self):
        self.assertEqual(scala_actions({}), (None, None))

    def test_full_config_wires_both(self):
        env = {"POWERLINE_IP": "i", "POWERLINE_PWD": "p", "POWERLINE_PLUG_MAC": "m",
               "TAPO_USER": "u", "TAPO_PASS": "p"}
        powerline, presa = scala_actions(env)
        self.assertTrue(callable(powerline) and callable(presa))


class EventLogTest(unittest.TestCase):
    def test_logs_probe_changes_and_state(self):
        fk, clock = Fakes(probes=[False] * 3 + [True] * 3), Clock()
        path = os.path.join(tempfile.mkdtemp(), "events.log")
        d = make_b(fk, clock, events_path=path)
        for t in range(6):
            tick_at(d, clock, t)
        lines = open(path).read().splitlines()
        self.assertEqual(len(lines), 4, lines)
        self.assertIn("sonda FALLITA", lines[0])
        self.assertIn("stato normale -> emergenza", lines[1])
        self.assertIn("sonda ok", lines[2])

    def test_logs_batteria_transitions(self):
        fk, clock = Fakes(blackouts=[True, True, True, False]), Clock()
        path = os.path.join(tempfile.mkdtemp(), "events.log")
        d = make_b(fk, clock, events_path=path)
        to_batteria(d, clock)
        tick_at(d, clock, 242)
        text = open(path).read()
        self.assertIn("stato emergenza -> batteria", text)
        self.assertIn("stato batteria -> emergenza", text)


class StampTest(unittest.TestCase):
    def test_message_keeps_time_of_event_not_of_delivery(self):
        fk, clock = Fakes(notify_results=[False, False, True]), Clock()
        times = iter(["09:10", "09:30", "09:31"])
        d = make_b(fk, clock, stamp=lambda: next(times))
        for t in range(5):
            tick_at(d, clock, t)
        self.assertEqual(fk.notify_calls, ["[09:10] " + MSG_EMERGENZA] * 3)


class PresaGiaSpentaTest(unittest.TestCase):
    def test_off_plug_is_reported_not_failed(self):
        fk, clock = Fakes(blackouts=[False]), Clock()
        d = make_b(fk, clock, presa=lambda: netops.PRESA_GIA_SPENTA)
        d.machine.state = "emergenza"
        d.action_want = PRESA_CYCLE
        tick_at(d, clock, 0)
        self.assertEqual(fk.notify_calls, [MSG_PRESA_GIA_SPENTA])


class WifiSpentoTest(unittest.TestCase):
    def test_no_blackout_judgement_while_wifi_not_on(self):
        fk, clock = Fakes(wifi_results=[False] * 10), Clock()
        d = make_b(fk, clock)
        to_batteria(d, clock)
        self.assertEqual(d.machine.state, "emergenza")
        self.assertEqual(fk.blackout_calls, 0)


class Rete:
    def __init__(self):
        self.cable = self.can_drop = self.wifi_ok = self.up = self.reach = True
        self.unplugged = True  # con cable False: senza portante (stato 20)

    def link(self, on):
        if on and not self.cable or not on and not self.can_drop:
            return False
        self.up = on
        return True


def make_l(fk, rete):
    d = tempfile.mkdtemp()
    return Daemon(Machine(), fk.probe, fk.wifi, fk.notify, os.path.join(d, "x.sock"),
                  link=rete.link, wifi_up=lambda: rete.wifi_ok,
                  gateway=lambda: rete.reach,
                  no_carrier=lambda: not rete.cable and rete.unplugged)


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
        self.assertEqual(d.machine.step, 1)  # la scala procede: primo gradino scattato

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
        rete, fk = Rete(), Fakes(probes=[True, True])
        rete.cable = False
        d = make_l(fk, rete)
        d.wifi_want = False
        run(d, 1)
        self.assertEqual(fk.wifi_calls, [])
        rete.cable = True
        run(d, 1)
        self.assertEqual(fk.wifi_calls, [False])


class CavoMutoTest(unittest.TestCase):
    """NetworkManager collega il cavo anche se oltre il powerline non risponde nessuno."""

    def test_start_keeps_wifi_until_router_answers(self):
        rete, fk = Rete(), Fakes(probes=[False, False])
        rete.reach = False
        d = make_l(fk, rete)
        d.wifi_want = False
        run(d, 1)
        self.assertEqual(fk.wifi_calls, [])
        rete.reach = True
        run(d, 1)
        self.assertEqual(fk.wifi_calls, [False])

    def test_close_keeps_wifi_if_router_silent(self):
        rete, fk = Rete(), Fakes()
        rete.reach = False
        d = make_l(fk, rete)
        d.start_server()
        d.close()
        self.assertEqual(fk.wifi_calls, [])

    def test_nmcli_failure_with_carrier_does_not_climb_ladder(self):
        rete, fk = Rete(), Fakes()
        d = make_l(fk, rete)
        run(d, 3)
        rete.cable, rete.unplugged = False, False
        run(d, 6)
        self.assertEqual(d.machine.step, 0)


class ScalaSulCavoTest(unittest.TestCase):
    """Il pannello del powerline si raggiunge solo dal cavo: il profilo Wifi ha una
    rotta fissa verso l'adattatore, che con il powerline giù non porta a nulla."""

    def make(self, result=True, boom=False):
        self.log, self.rete = [], Rete()
        self.rete.reach = False
        self.events = os.path.join(tempfile.mkdtemp(), "events.log")

        def link(on):
            ok = self.rete.link(on)
            self.log.append(("cavo", on))
            return ok

        def wifi(on):
            self.log.append(("wifi", on))
            return True

        def action():
            self.log.append(("azione", self.rete.up))
            if boom:
                raise SystemExit
            return result

        return Daemon(Machine(), Fakes().probe, wifi, lambda t: True,
                      os.path.join(tempfile.mkdtemp(), "x.sock"), link=link,
                      wifi_up=lambda: True, gateway=lambda: False, powerline=action,
                      events_path=self.events)

    def around_action(self):
        i = next(i for i, e in enumerate(self.log) if e[0] == "azione")
        return self.log[i - 2:i + 2]

    def test_action_runs_on_cable_with_wifi_off_then_wifi_back(self):
        d = self.make()
        run(d, 6)
        self.assertEqual(self.around_action(),
                         [("cavo", True), ("wifi", False), ("azione", True), ("wifi", True)])

    def test_wifi_restored_even_if_daemon_is_stopped_during_action(self):
        d = self.make(boom=True)
        with self.assertRaises(SystemExit):
            run(d, 6)
        # dopo il Wifi l'allineamento può già staccare il cavo: conta l'ultimo comando Wifi
        self.assertEqual([e for e in self.log if e[0] == "wifi"][-1], ("wifi", True))

    def test_cable_without_carrier_keeps_wifi_on(self):
        d = self.make()
        run(d, 3)
        self.rete.cable = False
        self.log.clear()
        run(d, 3)
        self.assertIn(("azione", False), self.log)
        self.assertNotIn(("wifi", False), self.log)

    def test_outcome_written_to_event_log(self):
        d = self.make(result=False)
        run(d, 6)
        with open(self.events) as f:
            self.assertIn("scala powerline_reboot: False", f.read())


class ImpostazioniDaemonTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "settings.json")

    def make(self, path=None, **kw):
        fk = Fakes()
        return Daemon(Machine(), fk.probe, fk.wifi, fk.notify,
                      os.path.join(self.dir, "x.sock"),
                      settings_path=path or self.path, **kw)

    def send(self, d, line):
        """Manda un comando e torna True se `serve` è uscito prima della scadenza."""
        d.start_server()
        c = socket.socket(socket.AF_UNIX)
        c.connect(d.sock_path)
        c.sendall(line.encode() + b"\n")
        start = time.monotonic()
        d.serve(0.3)
        c.close()
        woke = time.monotonic() - start < 0.25
        d.close()
        return woke

    def settings(self, d):
        return d.status()["lan_s"], d.status()["presa"]

    def test_initial_values_without_file(self):
        self.assertEqual(self.settings(self.make()), (10, False))

    def test_commands_apply_and_persist(self):
        d = self.make()
        self.assertTrue(self.send(d, "set lan 6000"))  # nuovo intervallo subito
        self.send(d, "set presa on")
        self.assertEqual(self.settings(d), (6000, True))
        self.assertEqual(self.settings(self.make()), (6000, True))

    def test_lan_in_emergenza_does_not_add_a_tick(self):
        d = self.make()
        d.machine.state = EMERGENZA
        self.assertFalse(self.send(d, "set lan 60"))

    def test_invalid_commands_ignored(self):
        d = self.make()
        for line in ("set lan abc", "set lan 4", "set lan 6001", "set lan",
                     "set presa forse", "set boh 1"):
            self.send(d, line)
            self.assertEqual(self.settings(d), (10, False), line)

    def test_bad_file_gives_initial_values(self):
        for text in ("{rotto", "[1]", '{"lan_s": "60", "presa": 1}', '{"lan_s": true}',
                     '{"lan_s": 999999}'):
            with open(self.path, "w") as f:
                f.write(text)
            self.assertEqual(self.settings(self.make()), (10, False), text)

    def test_unwritable_file_keeps_value_in_memory(self):
        d = self.make(path=os.path.join(self.dir, "manca", "s.json"))
        self.send(d, "set lan 60")
        self.assertEqual(self.settings(d), (60, False))

    def test_pending_work_is_retried_within_10s(self):
        d = self.make()
        d.machine.lan_s = 6000
        self.assertEqual(d.sleep_s(), 6000)
        for attr, value in (("wifi_want", False), ("powersave_want", False), ("pending", ["x"])):
            old = getattr(d, attr)
            setattr(d, attr, value)
            self.assertEqual(d.sleep_s(), 10, attr)
            setattr(d, attr, old)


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

    def test_no_blackout_probe_in_manual(self):
        clock = Clock()
        d = make_b(self.fk, clock)
        d._apply(d.machine.set_manual("emergenza"))
        for t in (0, 100, 200):
            tick_at(d, clock, t)
        self.assertEqual(self.fk.blackout_calls, 0)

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


if __name__ == "__main__":
    unittest.main()
