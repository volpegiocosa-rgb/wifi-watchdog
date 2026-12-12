import asyncio
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "source"))
import tapo_find  # noqa: E402
from tapo_find import blackout, load_known, match  # noqa: E402


class TestMatch(unittest.TestCase):
    def test_located_missing_unknown(self):
        known = {"AA:BB:CC:00:00:01": "a", "AA:BB:CC:00:00:02": "b"}
        found = {"192.168.0.9": "aa-bb-cc-00-00-01", "192.168.0.7": "11:22:33:44:55:66"}
        located, missing, unknown = match(found, known)
        self.assertEqual(located, {"AA:BB:CC:00:00:01": "192.168.0.9"})
        self.assertEqual(missing, ["AA:BB:CC:00:00:02"])
        self.assertEqual(unknown, {"192.168.0.7": "11:22:33:44:55:66"})


KNOWN_MAC = "AA:BB:CC:00:00:01"
KNOWN = {KNOWN_MAC: "a"}


def scan_returning(found):
    async def scan():
        return found
    return scan


def scan_raising():
    async def scan():
        raise OSError("rete non raggiungibile")
    return scan


def scan_missing_kasa():
    async def scan():
        raise ImportError("No module named 'kasa'")
    return scan


class TestBlackout(unittest.TestCase):
    def test_missing_kasa_is_not_blackout(self):
        # interprete senza kasa: non e' un blackout, e' un daemon avviato col Python sbagliato
        self.assertFalse(blackout(scan_missing_kasa(), KNOWN))

    def test_empty_scan_is_blackout(self):
        self.assertTrue(blackout(scan_returning({}), KNOWN))

    def test_known_device_found_is_not_blackout(self):
        self.assertFalse(blackout(scan_returning({"192.168.0.50": KNOWN_MAC.lower()}), KNOWN))

    def test_only_unknown_device_is_blackout(self):
        self.assertTrue(blackout(scan_returning({"192.168.0.51": "11:22:33:44:55:66"}), KNOWN))

    def test_scan_exception_counts_as_no_answer(self):
        self.assertTrue(blackout(scan_raising(), KNOWN))


    def test_no_known_devices_is_never_blackout(self):
        # senza elenco non si puo' giudicare: mai blackout (evita spegnimenti sbagliati)
        self.assertFalse(blackout(scan_returning({}), {}))


class TestScan(unittest.TestCase):
    def _scan(self, per_iface):
        async def discover(interface):
            res = per_iface[interface]
            if isinstance(res, Exception):
                raise res
            return res
        return asyncio.run(tapo_find.scan(list(per_iface), discover))

    def test_merges_interfaces_even_if_one_fails(self):
        self.assertEqual(self._scan({"enp1s0": OSError("giu"), "wlo1": {"1.2.3.4": KNOWN_MAC}}),
                         {"1.2.3.4": KNOWN_MAC})
        self.assertEqual(self._scan({"enp1s0": {}, "wlo1": {"1.2.3.4": KNOWN_MAC}}),
                         {"1.2.3.4": KNOWN_MAC})

    def test_all_interfaces_failing_raises(self):
        with self.assertRaises(OSError):
            self._scan({"enp1s0": OSError("giu"), "wlo1": OSError("giu")})


class TestLoadKnown(unittest.TestCase):
    def _file(self, text):
        import tempfile
        f = tempfile.NamedTemporaryFile("w", suffix=".env", delete=False)
        f.write(text)
        f.close()
        self.addCleanup(os.unlink, f.name)
        return f.name

    def test_missing_file_gives_empty(self):
        self.assertEqual(load_known("/nonexistent/tapo.env"), {})

    def test_loads_normalizes_macs_and_skips_comments(self):
        path = self._file("# elenco\naa-bb-cc-00-00-01=Presa 1\nAA:BB:CC:00:00:02=Camera\n")
        self.assertEqual(load_known(path), {"AA:BB:CC:00:00:01": "Presa 1",
                                            "AA:BB:CC:00:00:02": "Camera"})

    def test_non_mac_keys_ignored(self):
        path = self._file("KASA_USERNAME=x\nAA:BB:CC:00:00:01=Presa\n")
        self.assertEqual(load_known(path), {"AA:BB:CC:00:00:01": "Presa"})

    def test_garbage_lines_ignored(self):
        self.assertEqual(load_known(self._file("non una riga valida\n")), {})


if __name__ == "__main__":
    unittest.main()
