NORMALE = "normale"
EMERGENZA = "emergenza"
BATTERIA = "batteria"
WIFI_ON = "wifi_on"
WIFI_OFF = "wifi_off"
NOTIFY_EMERGENZA = "notify_emergenza"
NOTIFY_NORMALE = "notify_normale"
NOTIFY_BATTERIA = "notify_batteria"
NOTIFY_RETE_TORNATA = "notify_rete_tornata"
POWERSAVE_ON = "powersave_on"
POWERSAVE_OFF = "powersave_off"
POWERLINE_REBOOT = "powerline_reboot"
PRESA_CYCLE = "presa_cycle"
NOTIFY_RIPRISTINO_FALLITO = "notify_ripristino_fallito"
NOTIFY_MANUALE = "notify_manuale"
NOTIFY_AUTO = "notify_auto"

# scala in emergenza: (tick da 30 s di attesa prima dell'azione, azione)
SCALA = [(3, POWERLINE_REBOOT), (2, PRESA_CYCLE), (4, NOTIFY_RIPRISTINO_FALLITO)]
COOLDOWN = 120  # tick (1 h) prima di ripartire dal primo gradino
COOLDOWN_S = 3600  # la scala parte al massimo una volta all'ora, anche con link che va e viene


class Machine:
    def __init__(self, fail_threshold=3, ok_threshold=3, blackout_threshold=3,
                 lan_s=10, presa=True):
        self.lan_s = lan_s  # secondi tra due sonde in normale
        self.presa = presa  # False: la scala salta la Presa PC
        self.fail_threshold = fail_threshold
        self.ok_threshold = ok_threshold
        self.blackout_threshold = blackout_threshold
        self.bcount = 0  # blackout consecutivi (solo in emergenza)
        self.state = NORMALE
        self.auto = True  # False: stato scelto a mano, sonde ignorate
        self.count = 0  # fallimenti (normale) o successi (emergenza) consecutivi
        self.now = 0  # secondi cumulati dai feed (solo orientativo: in batteria non avanza)
        self.ladder_at = None  # istante dell'ultimo primo gradino: sopravvive a _scala_reset
        self._scala_reset()

    def _scala_reset(self):
        self.step, self.wait, self.due = 0, 0, SCALA[0][0]

    def _gradini(self):
        return SCALA if self.presa else [g for g in SCALA if g[1] != PRESA_CYCLE]

    def set_presa(self, on):
        if on != self.presa:
            self.presa = on
            self._scala_reset()

    def set_manual(self, state):
        if state not in (NORMALE, EMERGENZA):
            raise ValueError(state)
        if not self.auto and state == self.state:
            return []
        acts = [POWERSAVE_OFF] if self.state == BATTERIA else []
        self.auto, self.state = False, state
        self.count = self.bcount = 0
        self._scala_reset()
        return acts + [WIFI_ON if state == EMERGENZA else WIFI_OFF, NOTIFY_MANUALE]

    def set_auto(self):
        if self.auto:
            return []
        self.auto = True
        self.count = self.bcount = 0
        self._scala_reset()
        return [NOTIFY_AUTO]

    def _scala(self, gateway_ok):
        # solo se il cavo è davvero giù (gateway muto), nessun blackout in corso
        if self.wait < self.due or self.bcount or gateway_ok:
            return []
        if self.step == 0:
            if self.ladder_at is not None:
                left = self.ladder_at + COOLDOWN_S - self.now
                if left > 0:  # già partita da meno di un'ora: aspetta
                    self.wait, self.due = 0, -(-left // 30)
                    return []
            self.ladder_at = self.now
        gradini = self._gradini()
        act = gradini[self.step][1]
        self.step += 1
        self.wait = 0
        if self.step == len(gradini):
            self.step, self.due = 0, COOLDOWN
        else:
            self.due = gradini[self.step][0]
        return [act]

    def feed(self, ok, gateway_ok=False):
        if not self.auto or self.state == BATTERIA:
            return []
        self.now += self.interval()
        if self.state == EMERGENZA:
            self.wait += 1
        # in normale conta i fallimenti, in emergenza i successi
        if (self.state == NORMALE) == ok:
            self.count = 0
            return self._scala(gateway_ok) if self.state == EMERGENZA else []
        self.count += 1
        if self.state == NORMALE and self.count >= self.fail_threshold:
            self.state, self.count, self.bcount = EMERGENZA, 0, 0
            self._scala_reset()
            return [WIFI_ON, NOTIFY_EMERGENZA]
        if self.state == EMERGENZA and self.count >= self.ok_threshold:
            self.state, self.count = NORMALE, 0
            return [WIFI_OFF, NOTIFY_NORMALE]
        return []

    def feed_blackout(self, down):
        if not self.auto:
            return []
        if self.state == EMERGENZA:
            self.bcount = self.bcount + 1 if down else 0
            if self.bcount >= self.blackout_threshold:
                self.state, self.bcount = BATTERIA, 0
                return [POWERSAVE_ON, NOTIFY_BATTERIA]
        elif self.state == BATTERIA and not down:
            self.state, self.count, self.bcount = EMERGENZA, 0, 0
            self._scala_reset()
            return [POWERSAVE_OFF, NOTIFY_RETE_TORNATA]
        return []

    def interval(self):
        return {NORMALE: self.lan_s, EMERGENZA: 30}.get(self.state, 60)
