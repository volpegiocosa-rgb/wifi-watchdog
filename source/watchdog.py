#!/usr/bin/env python3
import fcntl
import json
import os
import select
import signal
import socket
import sys
import time
from functools import partial

import netops
import tapo_find
from sockpath import default_sock_path
from version import VERSION
from state import (BATTERIA, EMERGENZA, NOTIFY_AUTO, NOTIFY_MANUALE, NOTIFY_BATTERIA, NOTIFY_EMERGENZA,
                   NORMALE, NOTIFY_NORMALE, NOTIFY_RETE_TORNATA,
                   NOTIFY_RIPRISTINO_FALLITO, POWERLINE_REBOOT, POWERSAVE_OFF,
                   POWERSAVE_ON, PRESA_CYCLE, WIFI_OFF, WIFI_ON, Machine)

IFACE, GATEWAY, INTERNET = "enp1s0", "192.168.0.1", "1.1.1.1"
MSG_EMERGENZA = "Rete in EMERGENZA: Cavo-router non risponde, attivo il Wifi di emergenza"
MSG_NORMALE = "Rete tornata NORMALE: Cavo-router ok, Wifi spento"
MSG_BATTERIA = "BLACKOUT: nessun dispositivo Tapo risponde, mini server a batteria UPS, consumi ridotti"
MSG_RETE_TORNATA = "Blackout finito: Tapo raggiungibili, consumi ripristinati, spegnimento annullato"
MSG_SPEGNIMENTO = "Autonomia UPS esaurita: spegnimento forzato del mini server"
MSG_POWERLINE_REBOOT = "Emergenza persistente: riavvio il powerline dal pannello web"
MSG_POWERLINE_FALLITO = "Riavvio powerline fallito: pannello non raggiungibile o password errata"
MSG_PRESA_CYCLE = "Powerline ancora giù: spengo la Presa PC, si riaccende da sola dopo 30 s"
MSG_PRESA_FALLITA = "Ciclo Presa PC fallito: presa non spenta (non raggiungibile, credenziali o regola countdown)"
MSG_PRESA_INCERTA = "Presa PC: errore dopo il comando di spegnimento, probabilmente spenta: deve riaccendersi da sola entro 30 s"
MSG_PRESA_GIA_SPENTA = "Presa PC già spenta (programma o comando manuale): non la riaccendo"
MSG_PRESA_NON_TROVATA = "Presa PC non raggiungibile: forse spenta da programma o comando manuale, non la tocco"
MSG_RIPRISTINO_FALLITO = "Ripristino automatico fallito: serve intervento manuale, riprovo tra 1 ora"
MSG_MANUALE = "Modalità MANUALE: {}. Sonde, ripristino e blackout disattivati"
MSG_AUTO = "Modalità automatica ripristinata"
MESSAGES = {NOTIFY_AUTO: MSG_AUTO,
            NOTIFY_EMERGENZA: MSG_EMERGENZA, NOTIFY_NORMALE: MSG_NORMALE,
            NOTIFY_BATTERIA: MSG_BATTERIA, NOTIFY_RETE_TORNATA: MSG_RETE_TORNATA,
            NOTIFY_RIPRISTINO_FALLITO: MSG_RIPRISTINO_FALLITO}
# azione di scala -> (avviso prima, avviso se fallisce)
SCALA_MSG = {POWERLINE_REBOOT: (MSG_POWERLINE_REBOOT, MSG_POWERLINE_FALLITO),
             PRESA_CYCLE: (MSG_PRESA_CYCLE, MSG_PRESA_FALLITA)}

UPS_AUTONOMIA_MIN = 30  # uso "modem router" dal link UPS Tecnoware ERA PLUS 650
SICUREZZA = 0.75        # fattore di sicurezza 25% (spec)
BLACKOUT_EVERY = 60     # secondi tra due test blackout
LAN_MIN, LAN_MAX = 5, 6000  # secondi tra due sonde in normale
DEFAULTS = {"lan_s": 10, "presa": False}


def _valid_lan(v):
    return type(v) is int and LAN_MIN <= v <= LAN_MAX  # type(): True non è un numero


def load_settings(path):
    """Impostazioni della dashboard; file assente o valori non validi: DEFAULTS."""
    try:
        with open(path) as f:
            data = dict(json.load(f))
    except (OSError, ValueError, TypeError):
        data = {}
    out = dict(DEFAULTS)
    if _valid_lan(data.get("lan_s")):
        out["lan_s"] = data["lan_s"]
    if type(data.get("presa")) is bool:
        out["presa"] = data["presa"]
    return out


class Daemon:
    def __init__(self, machine, probe, wifi, notify, sock_path, *, blackout=None,
                 powersave=None, poweroff=None, powerline=None, presa=None, gateway=None,
                 queue_path=None, events_path=None, stamp=None, clock=time.monotonic,
                 link=None, wifi_up=None, no_carrier=None, settings_path=None,
                 autonomia_s=UPS_AUTONOMIA_MIN * 60 * SICUREZZA):
        self.machine, self._probe, self._wifi, self._notify = machine, probe, wifi, notify
        self._blackout, self._powersave, self._poweroff = blackout, powersave, poweroff
        self._scala = {POWERLINE_REBOOT: powerline, PRESA_CYCLE: presa}
        self._gateway = gateway  # solo router: distingue cavo giù da guasto ISP
        self.action_want = None  # azione di scala da eseguire dopo l'avviso
        self._link, self._wifi_up = link, wifi_up  # None: il cavo non viene toccato
        self._no_carrier = no_carrier
        self._clock, self.autonomia_s, self.queue_path = clock, autonomia_s, queue_path
        self.sock_path, self.events_path = sock_path, events_path
        self._last_ok, self._stamp = None, stamp
        self.action_msg = None  # avviso in coda dell'azione di scala
        self.pending = self._load_pending()  # messaggi non ancora consegnati
        self.powersave_want = None
        self.battery_since = None
        self._next_blackout = 0
        self._shutdown_queued = self._poweroff_done = False
        self.wifi_want = None  # True/False finché nmcli non riesce
        self.since = time.time()
        self.stopping = False
        self.server = None
        self.settings_path = settings_path
        if settings_path:
            s = load_settings(settings_path)
            machine.lan_s, machine.presa = s["lan_s"], s["presa"]

    def _set(self, key, value):
        """`set lan <s>` / `set presa on|off`. True se l'attesa in corso va interrotta."""
        m = self.machine
        if key == "lan" and value.isdecimal() and _valid_lan(int(value)):
            changed, m.lan_s = int(value) != m.lan_s, int(value)
        elif key == "presa" and value in ("on", "off"):
            m.set_presa(value == "on")
            changed = False
        else:
            return False
        if self.settings_path:
            try:
                with open(self.settings_path, "w") as f:
                    json.dump({"lan_s": m.lan_s, "presa": m.presa}, f)
            except OSError as e:
                print(f"impostazioni non salvate: {e}", file=sys.stderr)
        # solo in normale l'intervallo è lan_s: altrove un tick in più falserebbe la scala
        return changed and m.state == NORMALE

    def sleep_s(self):
        """Attesa fino al prossimo tick: con lavoro in sospeso si riprova come prima."""
        pending = self.wifi_want is not None or self.powersave_want is not None or self.pending
        return min(self.machine.interval(), 10) if pending else self.machine.interval()

    def _load_pending(self):
        try:
            with open(self.queue_path) as f:
                return [m for m in json.load(f) if isinstance(m, str)]
        except (TypeError, OSError, ValueError):
            return []

    def _save_pending(self):
        with open(self.queue_path, "w") as f:
            json.dump(self.pending, f)

    def _queue(self, text):
        # l'orario è quello dell'evento: senza rete il messaggio parte anche molto dopo
        if self._stamp:
            text = f"[{self._stamp()}] {text}"
        self.pending.append(text)
        return text

    def _apply(self, acts):
        for act in acts:
            if act == WIFI_ON:
                self.wifi_want = True
                self._next_blackout = self._clock() + BLACKOUT_EVERY  # WiFi ha tempo di connettersi
            elif act == WIFI_OFF:
                self.wifi_want = False
            elif act == POWERSAVE_ON:
                self.powersave_want, self.battery_since = True, self._clock()
            elif act == POWERSAVE_OFF:
                self.powersave_want, self.battery_since = False, None
                self._shutdown_queued = False
            elif act in SCALA_MSG:
                if self._scala[act]:
                    self.action_msg = self._queue(SCALA_MSG[act][0])
                    self.action_want = act
            elif act == NOTIFY_MANUALE:
                self._queue(MSG_MANUALE.format(self.machine.state))
            else:
                self._queue(MESSAGES[act])
            self.since = time.time()

    def _event(self, text):
        if not self.events_path:
            return
        try:
            with open(self.events_path, "a") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")
        except OSError:
            pass  # il log non deve mai fermare il watchdog

    def tick(self):
        if self.machine.auto and self.machine.state != BATTERIA:
            # in emergenza il cavo è staccato: si ricollega per la prova
            cable = (self.machine.state != EMERGENZA or self._link is None
                     or self._link(True))
            ok = bool(cable) and self._probe()
            gw = bool(self._gateway()) if (cable and not ok and self._gateway) else False
            # nmcli fallito ma portante presente: non è il cavo, la scala aspetta
            if not cable and self._no_carrier:
                gw = not self._no_carrier()
            before = self.machine.state
            self._apply(self.machine.feed(ok, gateway_ok=gw))
            if ok != self._last_ok:  # solo cambi di esito: durata flap = differenza fra righe
                self._last_ok = ok
                self._event(f"sonda {'ok' if ok else 'FALLITA'}" + ("" if ok else f" gateway={'su' if gw else 'giu'}"))
            if self.machine.state != before:
                self._event(f"stato {before} -> {self.machine.state}")
        # in emergenza senza radio Wifi accesa i Tapo non si possono cercare: niente giudizio
        if (self._blackout and self.machine.auto and self.machine.state in (EMERGENZA, BATTERIA)
                and not (self.machine.state == EMERGENZA and self.wifi_want)
                and self._clock() >= self._next_blackout):
            before = self.machine.state
            self._apply(self.machine.feed_blackout(self._blackout()))
            if self.machine.state != before:
                self._event(f"stato {before} -> {self.machine.state}")
            self._next_blackout = self._clock() + BLACKOUT_EVERY
        self._align_links()
        if (self._powersave and self.powersave_want is not None
                and self._powersave(self.powersave_want)):
            self.powersave_want = None
        shutdown = (self.battery_since is not None
                    and self._clock() - self.battery_since >= self.autonomia_s)
        if shutdown and not self._shutdown_queued:
            self._queue(MSG_SPEGNIMENTO)
            self._shutdown_queued = True
        if self.action_want:
            act, self.action_want = self.action_want, None
            if self.machine.state != EMERGENZA or self.machine.bcount:
                # primo segno di blackout nello stesso tick: non toccare niente, ritira l'avviso
                if self.action_msg in self.pending:
                    self.pending.remove(self.action_msg)
            else:
                self._flush()  # l'avviso parte prima: dopo l'azione la rete può sparire
                res = self._run_step(act)
                if res is None:
                    self._queue(MSG_PRESA_INCERTA)
                elif res == netops.PRESA_GIA_SPENTA:
                    self._queue(MSG_PRESA_GIA_SPENTA)
                elif res == netops.PRESA_NON_TROVATA:
                    self._queue(MSG_PRESA_NON_TROVATA)
                elif not res:
                    self._queue(SCALA_MSG[act][1])
        self._flush()
        if self.queue_path and not self.pending and os.path.exists(self.queue_path):
            os.unlink(self.queue_path)
        if shutdown and self._poweroff and not self._poweroff_done:
            if self.queue_path and self.pending:
                self._save_pending()  # consegna al prossimo avvio
            self._poweroff_done = self._poweroff()

    def _run_step(self, act):
        """Il pannello e la presa si raggiungono dal cavo: con il Wifi acceso la rotta fissa
        del profilo manda l'adattatore sul Wifi, inutile a powerline giù. Se il cavo non si
        collega il Wifi resta acceso."""
        on_cable = bool(self._link and self._link(True) and self._wifi(False))
        try:
            res = self._scala[act]()
        finally:  # anche se il daemon viene fermato a metà
            if on_cable:
                self.wifi_want = True
                self._next_blackout = self._clock() + BLACKOUT_EVERY  # tempo di riassociarsi
                self._align_links()
        self._event(f"scala {act}: {res}")
        return res

    def _align_links(self):
        """Una sola connessione: si stacca la vecchia solo se la nuova risponde."""
        if self.wifi_want is not None:
            # verso il cavo: prima il cavo, poi si spegne il Wifi
            if not self.wifi_want and self._link:
                # collegato per NetworkManager non basta: in Auto il router deve rispondere
                if not (self._link(True) and (not self.machine.auto or self._cable_answers())):
                    return
            if self._wifi(self.wifi_want):
                self.wifi_want = None
        if (self._link and self.wifi_want is None and self.machine.state != NORMALE
                and not self.machine.count  # conferme del ritorno in corso: cavo su
                and self._wifi_up()):
            self._link(False)

    def _cable_answers(self):
        return bool((self._gateway or self._probe)())

    def _flush(self):
        while self.pending and self._notify(self.pending[0]):
            self.pending.pop(0)

    def status(self):
        return {"state": self.machine.state, "auto": self.machine.auto,
                "since": self.since, "version": VERSION,
                "lan_s": self.machine.lan_s, "presa": self.machine.presa}

    def start_server(self):
        # flock atomico: il check connect() aveva una race, due daemon -> Telegram doppi
        self.lock = open(self.sock_path + ".lock", "a+")  # "w" cancellerebbe il PID altrui
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.lock.close()
            raise SystemExit("daemon già in esecuzione")
        self.lock.truncate(0)
        self.lock.write(str(os.getpid()))  # la tray lo usa per fermare un daemon bloccato
        self.lock.flush()
        try:
            os.unlink(self.sock_path)  # socket orfano (lock preso: nessun altro daemon)
        except OSError:
            pass
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(self.sock_path)
        os.chmod(self.sock_path, 0o600)
        self.server.listen(16)

    def serve(self, timeout):
        end = time.monotonic() + timeout
        while not self.stopping:
            left = end - time.monotonic()
            if left <= 0 or not select.select([self.server], [], [], left)[0]:
                return
            conn, _ = self.server.accept()
            with conn:
                conn.settimeout(1)
                try:
                    cmd = conn.recv(64).decode().strip()
                    if cmd == "status":
                        conn.sendall((json.dumps(self.status()) + "\n").encode())
                    elif cmd == "stop":
                        self.stopping = True
                    elif cmd in ("manual normale", "manual emergenza", "auto"):
                        self._apply(self.machine.set_auto() if cmd == "auto"
                                    else self.machine.set_manual(cmd.split()[1]))
                        return  # il tick successivo applica subito il cambio
                    elif cmd.startswith("set "):
                        args = cmd.split()
                        if len(args) == 3 and self._set(args[1], args[2]):
                            return
                except OSError:
                    pass

    def close(self):
        if self._powersave and self.battery_since is not None:
            self._powersave(False)  # uscita dal daemon in batteria: ripristina CPU/bluetooth
            self.battery_since = None
        if self._link and self.server and self._link(True) and self._cable_answers():
            self._wifi(False)  # si esce sul cavo; se non risponde il Wifi resta com'è
        if self.server:
            self.server.close()
            self.server = None
        if getattr(self, "lock", None):
            self.lock.close()
        try:
            os.unlink(self.sock_path)
        except OSError:
            pass


def scala_actions(tapo_env):
    """(powerline, presa): None se manca la config, così niente avvisi a vuoto ogni ora."""
    powerline = (partial(netops.powerline_reboot, tapo_env)
                 if netops.have_powerline(tapo_env) else None)
    presa = partial(netops.presa_cycle, tapo_env) if netops.have_presa(tapo_env) else None
    return powerline, presa


def _term(*_):
    raise SystemExit


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env = netops.load_env(os.path.join(root, "telegram.env"))
    token, chat = env.get("TELEGRAM_BOT_TOKEN"), env.get("TELEGRAM_CHAT_ID")
    if not (token and chat):
        print("telegram.env incompleto: notifiche disattivate", file=sys.stderr)
        notify = lambda text: True  # scarta: senza credenziali non si accumula coda
    else:
        notify = partial(netops.send_telegram, token, chat)
    if not tapo_find.KNOWN:
        print("tapo.env mancante: sonda blackout disattivata", file=sys.stderr)
    powerline, presa = scala_actions(netops.load_env(os.path.join(root, "tapo.env")))
    if not (powerline and presa):
        print("tapo.env: scala di ripristino incompleta (vedi docs/tapo.env.example)", file=sys.stderr)
    m = Machine()
    d = Daemon(m, partial(netops.probe, IFACE, GATEWAY, INTERNET), netops.set_wifi,
               notify, default_sock_path(), blackout=tapo_find.blackout,
               powersave=netops.set_powersave, poweroff=netops.poweroff,
               powerline=powerline, presa=presa,
               link=partial(netops.set_link, IFACE),
               wifi_up=partial(netops.connected, "wlo1"),
               no_carrier=partial(netops.no_carrier, IFACE),
               gateway=partial(netops.gateway, IFACE, GATEWAY),
               queue_path=os.path.join(root, "output", "pending.json"),
               events_path=os.path.join(root, "output", "events.log"),
               settings_path=os.path.join(root, "output", "settings.json"),
               stamp=partial(time.strftime, "%d/%m %H:%M"))
    os.makedirs(os.path.join(root, "output"), exist_ok=True)
    d.start_server()
    signal.signal(signal.SIGTERM, _term)
    d.wifi_want = False  # Wifi spento all'avvio
    d.powersave_want = False  # ripristina eventuali residui di un daemon morto in batteria
    try:
        while not d.stopping:
            d.tick()
            d.serve(d.sleep_s())
    finally:
        d.close()


if __name__ == "__main__":
    main()
