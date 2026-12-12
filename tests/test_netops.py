import os
import subprocess
import tempfile
import unittest
from types import SimpleNamespace

import netops


class FakeRun:
    def __init__(self, returncodes=None, exc=None, stdouts=None):
        self.stdouts = list(stdouts or [])
        self.calls = []
        self.inputs = []
        self.kws = []
        self.returncodes = list(returncodes or [])
        self.exc = exc

    def __call__(self, argv, **kw):
        if self.exc:
            raise self.exc
        self.calls.append(argv)
        self.inputs.append(kw.get("input"))
        self.kws.append(kw)
        rc = self.returncodes.pop(0) if self.returncodes else 0
        out = self.stdouts.pop(0) if self.stdouts else ""
        return SimpleNamespace(returncode=rc, stdout=out, stderr="")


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



ENV = {"POWERLINE_IP": "10.0.0.2", "POWERLINE_PWD": "pw", "POWERLINE_PLUG_MAC": "AA:BB:CC:00:00:01",
       "TAPO_USER": "u", "TAPO_PASS": "p"}


class PowerlineRebootTest(unittest.TestCase):
    def test_child_gets_secret_on_stdin_with_hard_timeout(self):
        run = FakeRun()
        self.assertTrue(netops.powerline_reboot(ENV, run))
        self.assertNotIn("pw", " ".join(run.calls[0]))
        self.assertIn("pw", run.inputs[0])
        self.assertIn("10.0.0.2", run.inputs[0])
        self.assertLessEqual(run.kws[0]["timeout"], 60)

    def test_hung_panel_times_out_returns_false(self):
        run = FakeRun(exc=subprocess.TimeoutExpired("x", 30))
        self.assertFalse(netops.powerline_reboot(ENV, run))

    def test_child_failure_returns_false(self):
        self.assertFalse(netops.powerline_reboot(ENV, FakeRun([1])))

    def test_missing_config_returns_false(self):
        run = FakeRun()
        self.assertFalse(netops.powerline_reboot({}, run))
        self.assertEqual(run.calls, [])

    def test_have_helpers(self):
        self.assertTrue(netops.have_powerline(ENV))
        self.assertTrue(netops.have_presa(ENV))
        self.assertFalse(netops.have_powerline({}))
        self.assertFalse(netops.have_presa({"TAPO_USER": "u"}))


class GatewayTest(unittest.TestCase):
    def test_gateway_pings_only_gateway(self):
        run = FakeRun()
        self.assertTrue(netops.gateway("enp1s0", "192.168.0.1", run))
        self.assertEqual(run.calls, [["ping", "-I", "enp1s0", "-c", "1", "-W", "2", "192.168.0.1"]])
        self.assertFalse(netops.gateway("enp1s0", "g", FakeRun([1])))


class FakePlug:
    is_on = True

    def __init__(self, rules, off_raises=False):
        self.rules, self.calls, self.off_raises = rules, [], off_raises
        self.protocol = self

    async def query(self, req):
        self.calls.append(req)
        if "get_countdown_rules" in req:
            return {"get_countdown_rules": self.rules}
        return {}

    async def update(self):
        pass

    async def turn_off(self):
        self.calls.append("off")
        if self.off_raises:
            raise OSError("link perso")

    async def disconnect(self):
        self.calls.append("disconnect")


GOOD = {"rule_list": [{"enable": True, "remain": 30, "desired_states": {"on": True}}]}


def run_cycle(plug, delay=30):
    async def connect(env):
        return plug
    return netops.presa_cycle(ENV, delay, connect)


class PresaCycleTest(unittest.TestCase):
    def test_rule_written_verified_then_off(self):
        plug = FakePlug(GOOD)
        self.assertTrue(run_cycle(plug))
        self.assertEqual(plug.calls[0], {"add_countdown_rule": {
            "delay": 30, "desired_states": {"on": True}, "enable": True, "remain": 30}})
        self.assertEqual(plug.calls[1], {"get_countdown_rules": {}})
        self.assertEqual(plug.calls[2:], ["off", "disconnect"])

    def test_no_active_rule_means_no_off(self):
        stale = {"rule_list": [{"enable": True, "remain": 0, "desired_states": {"on": True}}]}
        wrong = {"rule_list": [{"enable": True, "remain": 30, "desired_states": {"on": False}}]}
        for rules in ({"rule_list": []}, {"rule_list": [{"enable": False}]}, stale, wrong):
            plug = FakePlug(rules)
            self.assertFalse(run_cycle(plug))
            self.assertNotIn("off", plug.calls)

    def test_off_error_after_rule_is_uncertain_not_failure(self):
        plug = FakePlug(GOOD, off_raises=True)
        self.assertIsNone(run_cycle(plug))
        self.assertIn("disconnect", plug.calls)

    def test_disconnect_on_rule_failure(self):
        plug = FakePlug({"rule_list": []})
        run_cycle(plug)
        self.assertIn("disconnect", plug.calls)

    def test_connect_error_returns_false(self):
        async def connect(env):
            raise OSError("irraggiungibile")
        self.assertFalse(netops.presa_cycle(ENV, 30, connect))

    def test_plug_already_off_is_left_off(self):
        plug = FakePlug(GOOD)
        plug.is_on = False
        self.assertEqual(run_cycle(plug), netops.PRESA_GIA_SPENTA)
        self.assertEqual(plug.calls, ["disconnect"])  # nessuna regola di riaccensione

    def test_unreachable_plug_is_not_a_cycle_failure(self):
        async def connect(env):
            raise netops.PresaNonTrovata("non sulla LAN")
        self.assertEqual(netops.presa_cycle(ENV, 30, connect), netops.PRESA_NON_TROVATA)

    def test_missing_config_returns_false(self):
        self.assertFalse(netops.presa_cycle({}, 30, None))


class LinkTest(unittest.TestCase):
    def test_no_carrier_only_when_unavailable(self):
        self.assertTrue(netops.no_carrier("enp1s0", run=FakeRun(stdouts=["20 (unavailable)\n"])))
        self.assertFalse(netops.no_carrier("enp1s0", run=FakeRun(stdouts=["30 (disconnected)\n"])))
        self.assertFalse(netops.no_carrier("enp1s0", run=FakeRun(returncodes=[1])))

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


if __name__ == "__main__":
    unittest.main()
