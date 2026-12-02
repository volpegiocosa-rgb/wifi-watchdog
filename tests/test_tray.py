import json
import os
import socket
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

    def test_icons_cover_all_states(self):
        for k in ("normale", "emergenza", None):
            self.assertIn(k, tray.ICONS)
            self.assertTrue(os.path.exists(tray.ICONS[k]))


if __name__ == "__main__":
    unittest.main()
