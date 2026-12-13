"""Finestra della tray: Auto/manuale, stato manuale, presa, frequenza LAN, riavvio daemon.
GTK importato solo qui dentro."""


def view(info):
    """Cosa mostrare per lo `status` del daemon (None = fermo)."""
    known = bool(info) and "auto" in info  # un daemon vecchio non capisce i comandi
    auto = info["auto"] if known else True
    state = info["state"] if info else None
    return {"auto": auto, "auto_enabled": known, "manual_enabled": known and not auto,
            "selected": state if state in ("normale", "emergenza") else None,
            "settings_enabled": bool(info) and "lan_s" in info,
            "lan_s": info.get("lan_s", 10) if info else 10,
            "presa": info.get("presa", False) if info else False}


class Dashboard:
    def __init__(self, title, label, send, on_restart):
        from gi.repository import Gtk

        self._label, self._send, self._loading = label, send, False
        self.win = Gtk.Window(title=title, resizable=False, border_width=12)
        self.win.connect("delete-event", lambda w, e: w.hide_on_delete())
        grid = Gtk.Grid(row_spacing=10, column_spacing=16)
        self.state = Gtk.Label(xalign=0)
        self.auto = Gtk.Switch(halign=Gtk.Align.START)
        self.auto.connect("notify::active", self._on_auto)
        # terzo radio invisibile: "nessuno scelto" (batteria o daemon fermo)
        self.none = Gtk.RadioButton()
        self.none.set_no_show_all(True)
        self.radios = {}
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        for st, text in (("normale", "_Normale (cavo)"), ("emergenza", "_Emergenza (Wifi)")):
            r = Gtk.RadioButton.new_with_mnemonic_from_widget(self.none, text)
            r.connect("toggled", self._on_state, st)
            self.radios[st] = r
            box.add(r)
        self.presa = Gtk.Switch(halign=Gtk.Align.START)
        self.presa.connect("notify::active", self._on_presa)
        presa_label = Gtk.Label.new_with_mnemonic("_Presa presente")
        presa_label.set_xalign(0)
        presa_label.set_mnemonic_widget(self.presa)
        self.lan = Gtk.SpinButton.new_with_range(5, 6000, 5)
        self.lan.set_numeric(True)
        self.lan.connect("value-changed", self._on_lan)
        lan_label = Gtk.Label.new_with_mnemonic("_Controllo LAN (s)")
        lan_label.set_xalign(0)
        lan_label.set_mnemonic_widget(self.lan)
        restart = Gtk.Button.new_with_mnemonic("_Riavvia daemon")
        restart.connect("clicked", lambda _: on_restart())
        auto_label = Gtk.Label.new_with_mnemonic("_Auto")
        auto_label.set_xalign(0)
        auto_label.set_mnemonic_widget(self.auto)
        grid.attach(self.state, 0, 0, 2, 1)
        grid.attach(auto_label, 0, 1, 1, 1)
        grid.attach(self.auto, 1, 1, 1, 1)
        grid.attach(Gtk.Label(label="Stato manuale", xalign=0, yalign=0), 0, 2, 1, 1)
        grid.attach(box, 1, 2, 1, 1)
        warn = Gtk.Label(label="In manuale il blackout non viene rilevato", xalign=0)
        grid.attach(warn, 0, 3, 2, 1)
        grid.attach(presa_label, 0, 4, 1, 1)
        grid.attach(self.presa, 1, 4, 1, 1)
        grid.attach(lan_label, 0, 5, 1, 1)
        grid.attach(self.lan, 1, 5, 1, 1)
        grid.attach(restart, 0, 6, 2, 1)
        self.win.add(grid)

    def _on_auto(self, switch, _):
        if self._loading:
            return
        on = switch.get_active()
        for r in self.radios.values():
            r.set_sensitive(not on)
        if on:
            self._send("auto")
        else:  # si parte dallo stato attuale (batteria: dall'emergenza)
            st = next((s for s, r in self.radios.items() if r.get_active()), "emergenza")
            self._loading = True
            self.radios[st].set_active(True)
            self._loading = False
            self._send(f"manual {st}")

    def _on_state(self, radio, st):
        if not self._loading and radio.get_active():
            self._send(f"manual {st}")

    def _on_presa(self, switch, _):
        if not self._loading:
            self._send(f"set presa {'on' if switch.get_active() else 'off'}")

    def _on_lan(self, spin):
        if not self._loading:
            self._send(f"set lan {spin.get_value_as_int()}")

    def update(self, info):
        v = view(info)
        self._loading = True  # aggiornare i widget non deve rimandare comandi
        self.state.set_text(f"Stato: {self._label(info)}")
        self.auto.set_active(v["auto"])
        self.auto.set_sensitive(v["auto_enabled"])
        self.radios.get(v["selected"], self.none).set_active(True)
        for r in self.radios.values():
            r.set_sensitive(v["manual_enabled"])
        self.presa.set_active(v["presa"])
        self.presa.set_sensitive(v["settings_enabled"])
        self.lan.set_sensitive(v["settings_enabled"])
        if not self.lan.has_focus():  # non sovrascrivere quello che si sta scrivendo
            self.lan.set_value(v["lan_s"])
        self._loading = False

    def show(self):
        self.win.show_all()
        self.win.present()
