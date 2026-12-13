import fcntl
import json
import os
import signal
import socket
import sys
import tempfile
import threading
import unittest
from unittest import mock

import dashboard
import tray


class TrayTest(unittest.TestCase):
    def test_every_state_has_icon_file_and_label(self):
        for st in ("normale", "emergenza", "batteria", None):
            self.assertTrue(os.path.exists(tray.ICONS[st]), st)
            self.assertIn(st, tray.LABELS)

    def test_fetch_status_none_when_no_daemon(self):
        self.assertIsNone(tray.fetch_status("/nonexistent/x.sock"))

    def test_fetch_status_reads_state(self):
        p = os.path.join(tempfile.mkdtemp(), "s.sock")
        srv = socket.socket(socket.AF_UNIX)
        srv.bind(p)
        srv.listen(1)

        def answer():
            c, _ = srv.accept()
            c.recv(16)
            c.sendall(json.dumps({"state": "emergenza", "since": 0}).encode() + b"\n")
            c.close()

        t = threading.Thread(target=answer)
        t.start()
        try:
            self.assertEqual(tray.fetch_status(p), "emergenza")
        finally:
            t.join()
            srv.close()

    def test_autostart_roundtrip(self):
        p = os.path.join(tempfile.mkdtemp(), "sub", "w.desktop")
        self.assertFalse(tray.autostart_enabled(p))
        tray.set_autostart(p, True, "x")
        self.assertTrue(tray.autostart_enabled(p))
        with open(p) as f:
            self.assertIn("Exec=x", f.read())
        tray.set_autostart(p, False, "x")
        self.assertFalse(tray.autostart_enabled(p))

    def test_fetch_info_has_version(self):
        p = os.path.join(tempfile.mkdtemp(), "s.sock")
        srv = socket.socket(socket.AF_UNIX)
        srv.bind(p)
        srv.listen(1)

        def answer():
            c, _ = srv.accept()
            c.recv(16)
            c.sendall(json.dumps({"state": "normale", "version": "9.9"}).encode() + b"\n")
            c.close()

        t = threading.Thread(target=answer)
        t.start()
        try:
            self.assertEqual(tray.fetch_info(p)["version"], "9.9")
        finally:
            t.join()
            srv.close()

    def test_tooltip_shows_daemon_version(self):
        self.assertEqual(tray.tooltip({"state": "normale", "version": "1.2"}, "1.2"),
                         "Wifi Monitor 1.2: Normale (Cavo-router)")

    def test_tooltip_flags_old_daemon_without_version(self):
        tip = tray.tooltip({"state": "normale"}, "1.2")
        self.assertIn("riavvia", tip)
        self.assertIn("Normale", tip)

    def test_tooltip_flags_version_mismatch(self):
        tip = tray.tooltip({"state": "emergenza", "version": "1.0"}, "1.2")
        self.assertIn("1.0", tip)
        self.assertIn("riavvia", tip)

    def test_tooltip_without_daemon(self):
        self.assertEqual(tray.tooltip(None, "1.2"), "Wifi Monitor 1.2: Fermo")

    def test_daemon_python_prefers_venv(self):
        self.assertEqual(tray.daemon_python("/r", lambda p: p == "/r/.venv/bin/python"),
                         "/r/.venv/bin/python")
        self.assertEqual(tray.daemon_python("/r", lambda p: False), sys.executable)

    def test_icons_cover_all_states(self):
        for k in ("normale", "emergenza", None):
            self.assertIn(k, tray.ICONS)
            self.assertTrue(os.path.exists(tray.ICONS[k]))


class DashboardTest(unittest.TestCase):
    def test_window_label_says_manual(self):
        win = mock.MagicMock()
        win._label = tray.state_label
        dashboard.Dashboard.update(win, {"state": "emergenza", "auto": False})
        win.state.set_text.assert_called_with("Stato: EMERGENZA (Wifi) (manuale)")

    def test_view(self):
        self.assertEqual(dashboard.view(None), {"auto": True, "auto_enabled": False,
                                                "manual_enabled": False, "selected": None,
                                                "settings_enabled": False, "lan_s": 10,
                                                "presa": False})
        self.assertFalse(dashboard.view({"state": "normale", "auto": True})["settings_enabled"])
        v = dashboard.view({"state": "normale", "auto": True, "lan_s": 60, "presa": True})
        self.assertEqual((v["settings_enabled"], v["lan_s"], v["presa"]), (True, 60, True))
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
        self.addCleanup(lock.close)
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


if __name__ == "__main__":
    unittest.main()
