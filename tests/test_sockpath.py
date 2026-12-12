import os
import tempfile
import unittest

from sockpath import default_sock_path


class SockPathTest(unittest.TestCase):
    def test_session_without_xdg_uses_same_socket(self):
        with tempfile.TemporaryDirectory() as root:
            run = os.path.join(root, str(os.getuid()))
            os.mkdir(run)
            self.assertEqual(default_sock_path({}, root),
                             default_sock_path({"XDG_RUNTIME_DIR": run}, root))

    def test_fallback_tmp(self):
        self.assertEqual(default_sock_path({}, "/nonexistent"), "/tmp/wifi-monitor.sock")


if __name__ == "__main__":
    unittest.main()
