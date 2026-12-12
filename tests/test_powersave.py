import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "source" / "powersave.sh"


class PowersaveTest(unittest.TestCase):
    """Copia dello script con /sys e /var/lib in una cartella temporanea, systemctl finto."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        self.turbo = self.d / "sys/devices/system/cpu/intel_pstate/no_turbo"
        self.turbo.parent.mkdir(parents=True)
        self.turbo.write_text("0\n")
        self.bt = self.rfkill(0)
        (self.d / "var/lib").mkdir(parents=True)
        self.save = self.d / "var/lib/wifi-monitor-powersave"
        text = SCRIPT.read_text().replace("/sys/", f"{self.d}/sys/").replace("/var/lib/", f"{self.d}/var/lib/")
        (self.d / "p.sh").write_text(text)
        ctl = self.d / "systemctl"
        # is-active: attivo finché non fermato; start fallisce se esiste il file "rotto"
        ctl.write_text(f"""#!/bin/sh
case "$1" in
is-active) [ ! -e {self.d}/fermo ] ;;
stop) touch {self.d}/fermo ;;
start) [ ! -e {self.d}/rotto ] && rm -f {self.d}/fermo ;;
esac
""")
        ctl.chmod(0o755)

    def rfkill(self, n):
        r = self.d / f"sys/class/rfkill/rfkill{n}"
        r.mkdir(parents=True)
        (r / "type").write_text("bluetooth\n")
        (r / "name").write_text("hci0\n")
        (r / "soft").write_text("0\n")
        return r

    def run_sh(self, arg):
        env = {**os.environ, "PATH": f"{self.d}:{os.environ['PATH']}"}
        return subprocess.run(["bash", str(self.d / "p.sh"), arg], env=env, capture_output=True).returncode

    def state(self, bt):
        return (self.turbo.read_text().strip(), (bt / "soft").read_text().strip(), (self.d / "fermo").exists())

    def test_on_off_restores(self):
        self.assertEqual(self.run_sh("on"), 0)
        self.assertEqual(self.run_sh("on"), 0)  # il secondo on non sovrascrive i valori originali
        self.assertEqual(self.state(self.bt), ("1", "1", True))
        self.assertEqual(self.run_sh("off"), 0)
        self.assertEqual(self.state(self.bt), ("0", "0", False))
        self.assertFalse(self.save.exists())

    def test_restore_after_reboot_with_renumbered_rfkill(self):
        self.run_sh("on")
        self.bt.rename(self.bt.with_name("rfkill3"))
        self.assertEqual(self.run_sh("off"), 0)
        self.assertEqual(self.state(self.bt.with_name("rfkill3"))[1], "0")

    def test_failed_restore_keeps_saved_values(self):
        self.run_sh("on")
        (self.d / "rotto").touch()
        self.assertNotEqual(self.run_sh("off"), 0)
        self.assertTrue(self.save.exists())
        (self.d / "rotto").unlink()
        self.assertEqual(self.run_sh("off"), 0)
        self.assertEqual(self.state(self.bt), ("0", "0", False))


if __name__ == "__main__":
    unittest.main()
