import json
import os
import socket
import sys
import tempfile
import threading
import unittest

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


if __name__ == "__main__":
    unittest.main()
