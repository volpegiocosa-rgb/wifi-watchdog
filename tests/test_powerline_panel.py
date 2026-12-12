import unittest

import powerline_panel


class FakePanel:
    def __init__(self, ip, fail_login=False, fail_reboot=False, fail_logout=False):
        self.log = [("ip", ip)]
        self.fail_login, self.fail_reboot, self.fail_logout = fail_login, fail_reboot, fail_logout

    def login(self, password):
        if self.fail_login:
            raise RuntimeError("login")
        self.log.append(("login", password))

    def reboot(self):
        self.log.append(("reboot",))
        if self.fail_reboot:
            raise RuntimeError("reboot")
        return True

    def logout(self):
        self.log.append(("logout",))
        if self.fail_logout:
            raise RuntimeError("logout")


def factory(**kw):
    made = []

    def make(ip):
        p = FakePanel(ip, **kw)
        made.append(p)
        return p
    return make, made


class PanelRebootTest(unittest.TestCase):
    def test_login_reboot_logout(self):
        make, made = factory()
        self.assertTrue(powerline_panel.reboot("1.2.3.4", "pw", make))
        self.assertEqual(made[0].log, [("ip", "1.2.3.4"), ("login", "pw"), ("reboot",), ("logout",)])

    def test_logout_error_ignored(self):
        make, _ = factory(fail_logout=True)
        self.assertTrue(powerline_panel.reboot("1.2.3.4", "pw", make))

    def test_failed_reboot_still_logs_out(self):
        make, made = factory(fail_reboot=True)
        with self.assertRaises(RuntimeError):
            powerline_panel.reboot("1.2.3.4", "pw", make)
        self.assertIn(("logout",), made[0].log)

    def test_failed_login_no_reboot(self):
        make, made = factory(fail_login=True)
        with self.assertRaises(RuntimeError):
            powerline_panel.reboot("1.2.3.4", "pw", make)
        self.assertNotIn(("reboot",), made[0].log)


if __name__ == "__main__":
    unittest.main()
