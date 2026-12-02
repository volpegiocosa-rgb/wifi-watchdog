import unittest

from state import (BATTERIA, EMERGENZA, NORMALE, NOTIFY_BATTERIA,
                   NOTIFY_EMERGENZA, NOTIFY_NORMALE, NOTIFY_RETE_TORNATA,
                   POWERSAVE_OFF, POWERSAVE_ON, WIFI_OFF, WIFI_ON, Machine)


def feed_all(m, values):
    out = []
    for v in values:
        out = m.feed(v)
    return out


class MachineTest(unittest.TestCase):
    def test_two_failures_stay_normale(self):
        m = Machine()
        self.assertEqual(feed_all(m, [False, False]), [])
        self.assertEqual(m.state, NORMALE)

    def test_success_resets_fail_count(self):
        m = Machine()
        feed_all(m, [False, False, True, False, False])
        self.assertEqual(m.state, NORMALE)

    def test_three_failures_go_emergenza(self):
        m = Machine()
        self.assertEqual(feed_all(m, [False] * 3), [WIFI_ON, NOTIFY_EMERGENZA])
        self.assertEqual(m.state, EMERGENZA)

    def test_three_oks_return_normale(self):
        m = Machine()
        feed_all(m, [False] * 3)
        self.assertEqual(feed_all(m, [True] * 3), [WIFI_OFF, NOTIFY_NORMALE])
        self.assertEqual(m.state, NORMALE)

    def test_failure_resets_ok_count(self):
        m = Machine()
        feed_all(m, [False] * 3)
        feed_all(m, [True, True, False, True, True])
        self.assertEqual(m.state, EMERGENZA)

    def test_interval(self):
        m = Machine()
        self.assertEqual(m.interval(), 10)
        feed_all(m, [False] * 3)
        self.assertEqual(m.interval(), 30)


def in_emergenza():
    m = Machine()
    feed_all(m, [False] * 3)
    return m


def blackouts(m, values):
    out = []
    for v in values:
        out = m.feed_blackout(v)
    return out


class BatteriaTest(unittest.TestCase):
    def test_three_blackouts_go_batteria(self):
        m = in_emergenza()
        self.assertEqual(blackouts(m, [True] * 3), [POWERSAVE_ON, NOTIFY_BATTERIA])
        self.assertEqual(m.state, BATTERIA)

    def test_not_down_resets_blackout_count(self):
        m = in_emergenza()
        blackouts(m, [True, True, False, True, True])
        self.assertEqual(m.state, EMERGENZA)

    def test_blackout_ignored_in_normale(self):
        m = Machine()
        self.assertEqual(blackouts(m, [True] * 5), [])
        self.assertEqual(m.state, NORMALE)

    def test_return_from_batteria(self):
        m = in_emergenza()
        blackouts(m, [True] * 3)
        self.assertEqual(m.feed_blackout(False), [POWERSAVE_OFF, NOTIFY_RETE_TORNATA])
        self.assertEqual(m.state, EMERGENZA)
        blackouts(m, [True] * 2)
        self.assertEqual(m.state, EMERGENZA)

    def test_feed_ignored_in_batteria(self):
        m = in_emergenza()
        blackouts(m, [True] * 3)
        self.assertEqual(feed_all(m, [True] * 5), [])
        self.assertEqual(m.state, BATTERIA)

    def test_interval_batteria(self):
        m = in_emergenza()
        blackouts(m, [True] * 3)
        self.assertEqual(m.interval(), 60)


if __name__ == "__main__":
    unittest.main()
