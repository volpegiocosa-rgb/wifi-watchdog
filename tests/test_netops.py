import os
import tempfile
import unittest
from types import SimpleNamespace

import netops


class FakeRun:
    def __init__(self, returncodes=None, exc=None):
        self.calls = []
        self.inputs = []
        self.returncodes = list(returncodes or [])
        self.exc = exc

    def __call__(self, argv, **kw):
        if self.exc:
            raise self.exc
        self.calls.append(argv)
        self.inputs.append(kw.get("input"))
        rc = self.returncodes.pop(0) if self.returncodes else 0
        return SimpleNamespace(returncode=rc, stdout="", stderr="")


class ProbeTest(unittest.TestCase):
    def test_probe_builds_ping_with_iface(self):
        run = FakeRun()
        self.assertTrue(netops.probe("enp1s0", "192.168.0.1", "1.1.1.1", run))
        self.assertEqual(run.calls[0], ["ping", "-I", "enp1s0", "-c", "1", "-W", "2", "192.168.0.1"])
        self.assertEqual(run.calls[1][-1], "1.1.1.1")

    def test_probe_false_if_one_ping_fails(self):
        self.assertFalse(netops.probe("enp1s0", "g", "i", FakeRun([0, 1])))
        self.assertFalse(netops.probe("enp1s0", "g", "i", FakeRun([1, 0])))


class WifiTest(unittest.TestCase):
    def test_set_wifi_command(self):
        run = FakeRun()
        self.assertTrue(netops.set_wifi(False, run))
        self.assertEqual(run.calls[0], ["nmcli", "radio", "wifi", "off"])

    def test_set_wifi_failure_returns_false_no_raise(self):
        self.assertFalse(netops.set_wifi(True, FakeRun([1])))
        self.assertFalse(netops.set_wifi(True, FakeRun(exc=OSError("x"))))


class PrivilegedTest(unittest.TestCase):
    def test_set_powersave_commands(self):
        run = FakeRun()
        self.assertTrue(netops.set_powersave(True, run))
        self.assertTrue(netops.set_powersave(False, run))
        base = ["sudo", "-n", "/usr/local/sbin/wifi-monitor-powersave"]
        self.assertEqual(run.calls, [base + ["on"], base + ["off"]])

    def test_poweroff_command_and_failure(self):
        run = FakeRun()
        self.assertTrue(netops.poweroff(run))
        self.assertEqual(run.calls[0], ["sudo", "-n", "/usr/bin/systemctl", "poweroff"])
        self.assertFalse(netops.poweroff(FakeRun([1])))


class EnvTest(unittest.TestCase):
    def test_load_env_parses_and_ignores_garbage(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "t.env")
            with open(p, "w") as f:
                f.write("# c\n\nA=1\nnoequals\nB=x=y\n")
            self.assertEqual(netops.load_env(p), {"A": "1", "B": "x=y"})

    def test_load_env_missing_file_is_empty(self):
        self.assertEqual(netops.load_env("/nonexistent/x.env"), {})


class TelegramTest(unittest.TestCase):
    def test_token_not_in_argv(self):
        run = FakeRun()
        self.assertTrue(netops.send_telegram("SECRET123", "42", "ciao", run))
        self.assertNotIn("SECRET123", " ".join(run.calls[0]))
        self.assertIn("SECRET123", run.inputs[0])

    def test_false_on_curl_error(self):
        self.assertFalse(netops.send_telegram("t", "c", "x", FakeRun([22])))
        self.assertFalse(netops.send_telegram("t", "c", "x", FakeRun(exc=OSError())))


if __name__ == "__main__":
    unittest.main()
