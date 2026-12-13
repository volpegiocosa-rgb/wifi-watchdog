import unittest

from state import (BATTERIA, EMERGENZA, NORMALE, NOTIFY_BATTERIA,
                   NOTIFY_EMERGENZA, NOTIFY_NORMALE, NOTIFY_RETE_TORNATA,
                   NOTIFY_AUTO, NOTIFY_MANUALE,
                   NOTIFY_RIPRISTINO_FALLITO, POWERLINE_REBOOT, POWERSAVE_OFF,
                   POWERSAVE_ON, PRESA_CYCLE, WIFI_OFF, WIFI_ON, Machine)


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



def fails(m, n):
    """n sonde cavo fallite in emergenza: azioni di ogni tick."""
    return [m.feed(False) for _ in range(n)]


class ScalaTest(unittest.TestCase):
    def test_nothing_before_third_tick(self):
        self.assertEqual(fails(in_emergenza(), 2), [[], []])

    def test_reboot_at_third_failed_tick(self):
        self.assertEqual(fails(in_emergenza(), 3)[-1], [POWERLINE_REBOOT])

    def test_presa_two_ticks_after_reboot(self):
        out = fails(in_emergenza(), 5)
        self.assertEqual(out[3], [])
        self.assertEqual(out[4], [PRESA_CYCLE])

    def test_fallito_four_ticks_after_presa(self):
        out = fails(in_emergenza(), 9)
        self.assertEqual(out[5:8], [[], [], []])
        self.assertEqual(out[8], [NOTIFY_RIPRISTINO_FALLITO])

    def test_cooldown_then_restart(self):
        m = in_emergenza()
        fails(m, 9)
        out = fails(m, 120)
        self.assertEqual(out[:119], [[]] * 119)
        self.assertEqual(out[119], [POWERLINE_REBOOT])

    def test_ok_at_due_tick_postpones(self):
        m = in_emergenza()
        fails(m, 2)
        self.assertEqual(m.feed(True), [])
        self.assertEqual(m.feed(False), [POWERLINE_REBOOT])

    def test_blackout_down_blocks_steps(self):
        m = in_emergenza()
        m.feed_blackout(True)
        self.assertEqual(fails(m, 3), [[], [], []])
        m.feed_blackout(False)
        self.assertEqual(m.feed(False), [POWERLINE_REBOOT])

    def test_return_from_batteria_restarts_scala(self):
        m = in_emergenza()
        blackouts(m, [True] * 3)
        m.feed_blackout(False)
        self.assertEqual(fails(m, 3)[-1], [POWERLINE_REBOOT])

    def test_flapping_does_not_repeat_ladder_within_hour(self):
        m = in_emergenza()
        fails(m, 5)  # reboot + presa
        feed_all(m, [True] * 3)  # normale
        feed_all(m, [False] * 3)  # di nuovo emergenza
        out = fails(m, 100)
        self.assertEqual([x for x in out if x], [])

    def test_ladder_allowed_again_after_hour(self):
        m = in_emergenza()
        fails(m, 5)
        feed_all(m, [True] * 3)
        feed_all(m, [False] * 3)
        out = fails(m, 130)
        self.assertIn([POWERLINE_REBOOT], out)

    def test_gateway_ok_means_isp_outage_no_steps(self):
        m = in_emergenza()
        self.assertEqual([m.feed(False, gateway_ok=True) for _ in range(6)], [[]] * 6)
        self.assertEqual(m.feed(False), [POWERLINE_REBOOT])


class ImpostazioniTest(unittest.TestCase):
    def test_lan_interval_only_in_normale(self):
        m = Machine(lan_s=60)
        self.assertEqual(m.interval(), 60)
        feed_all(m, [False] * 3)
        self.assertEqual(m.interval(), 30)

    def test_no_presa_skips_step(self):
        m = in_emergenza()
        m.set_presa(False)
        out = [m.feed(False) for _ in range(7)]
        self.assertEqual(out, [[], [], [POWERLINE_REBOOT], [], [], [],
                               [NOTIFY_RIPRISTINO_FALLITO]])

    def test_set_presa_restarts_ladder(self):
        m = in_emergenza()
        for _ in range(3):
            m.feed(False)
        m.set_presa(False)
        self.assertEqual((m.step, m.wait), (0, 0))


class ManualeTest(unittest.TestCase):
    def test_manual_emergenza(self):
        m = Machine()
        self.assertEqual(m.set_manual(EMERGENZA), [WIFI_ON, NOTIFY_MANUALE])
        self.assertEqual((m.state, m.auto), (EMERGENZA, False))

    def test_manual_ignores_probes_and_blackout(self):
        m = Machine()
        m.set_manual(EMERGENZA)
        for _ in range(10):
            self.assertEqual(m.feed(True) + m.feed(False) + m.feed_blackout(True), [])
        self.assertEqual(m.state, EMERGENZA)

    def test_same_command_twice_is_silent(self):
        m = Machine()
        m.set_manual(NORMALE)
        self.assertEqual(m.set_manual(NORMALE), [])

    def test_manual_from_batteria_restores_power(self):
        m = Machine()
        m.state = BATTERIA
        self.assertEqual(m.set_manual(NORMALE), [POWERSAVE_OFF, WIFI_OFF, NOTIFY_MANUALE])

    def test_manual_batteria_rejected(self):
        with self.assertRaises(ValueError):
            Machine().set_manual(BATTERIA)

    def test_auto_resumes_with_counters_zero(self):
        m = Machine()
        m.feed(False)
        m.feed(False)
        m.set_manual(NORMALE)
        self.assertEqual(m.set_auto(), [NOTIFY_AUTO])
        self.assertEqual(m.set_auto(), [])
        self.assertEqual(m.feed(False), [])
        self.assertEqual(m.count, 1)


if __name__ == "__main__":
    unittest.main()
