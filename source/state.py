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


class Machine:
    def __init__(self, fail_threshold=3, ok_threshold=3, blackout_threshold=3):
        self.fail_threshold = fail_threshold
        self.ok_threshold = ok_threshold
        self.blackout_threshold = blackout_threshold
        self.bcount = 0  # blackout consecutivi (solo in emergenza)
        self.state = NORMALE
        self.count = 0  # fallimenti (normale) o successi (emergenza) consecutivi

    def feed(self, ok):
        if self.state == BATTERIA:
            return []
        # in normale conta i fallimenti, in emergenza i successi
        if (self.state == NORMALE) == ok:
            self.count = 0
            return []
        self.count += 1
        if self.state == NORMALE and self.count >= self.fail_threshold:
            self.state, self.count, self.bcount = EMERGENZA, 0, 0
            return [WIFI_ON, NOTIFY_EMERGENZA]
        if self.state == EMERGENZA and self.count >= self.ok_threshold:
            self.state, self.count = NORMALE, 0
            return [WIFI_OFF, NOTIFY_NORMALE]
        return []

    def feed_blackout(self, down):
        if self.state == EMERGENZA:
            self.bcount = self.bcount + 1 if down else 0
            if self.bcount >= self.blackout_threshold:
                self.state, self.bcount = BATTERIA, 0
                return [POWERSAVE_ON, NOTIFY_BATTERIA]
        elif self.state == BATTERIA and not down:
            self.state, self.count, self.bcount = EMERGENZA, 0, 0
            return [POWERSAVE_OFF, NOTIFY_RETE_TORNATA]
        return []

    def interval(self):
        return {NORMALE: 10, EMERGENZA: 30}.get(self.state, 60)
