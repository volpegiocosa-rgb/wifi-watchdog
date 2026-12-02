import json
import os
import socket
import tempfile
import unittest

from state import Machine
from watchdog import (MSG_BATTERIA, MSG_EMERGENZA, MSG_NORMALE,
                      MSG_RETE_TORNATA, MSG_SPEGNIMENTO, Daemon)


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


if __name__ == "__main__":
    unittest.main()
