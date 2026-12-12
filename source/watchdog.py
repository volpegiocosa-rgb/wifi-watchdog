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
from state import (BATTERIA, EMERGENZA, NOTIFY_BATTERIA, NOTIFY_EMERGENZA,
                   NOTIFY_NORMALE, NOTIFY_RETE_TORNATA,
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
MESSAGES = {NOTIFY_EMERGENZA: MSG_EMERGENZA, NOTIFY_NORMALE: MSG_NORMALE,
            NOTIFY_BATTERIA: MSG_BATTERIA, NOTIFY_RETE_TORNATA: MSG_RETE_TORNATA,
            NOTIFY_RIPRISTINO_FALLITO: MSG_RIPRISTINO_FALLITO}
# azione di scala -> (avviso prima, avviso se fallisce)
SCALA_MSG = {POWERLINE_REBOOT: (MSG_POWERLINE_REBOOT, MSG_POWERLINE_FALLITO),
             PRESA_CYCLE: (MSG_PRESA_CYCLE, MSG_PRESA_FALLITA)}

UPS_AUTONOMIA_MIN = 30  # uso "modem router" dal link UPS Tecnoware ERA PLUS 650
SICUREZZA = 0.75        # fattore di sicurezza 25% (spec)
BLACKOUT_EVERY = 60     # secondi tra due test blackout


class Daemon:
    def __init__(self, machine, probe, wifi, notify, sock_path, *, blackout=None,
                 powersave=None, poweroff=None, powerline=None, presa=None, gateway=None,
                 queue_path=None, events_path=None, stamp=None, clock=time.monotonic,
                 autonomia_s=UPS_AUTONOMIA_MIN * 60 * SICUREZZA):
        self.machine, self._probe, self._wifi, self._notify = machine, probe, wifi, notify
        self._blackout, self._powersave, self._poweroff = blackout, powersave, poweroff
        self._scala = {POWERLINE_REBOOT: powerline, PRESA_CYCLE: presa}
        self._gateway = gateway  # solo router: distingue cavo giù da guasto ISP
        self.action_want = None  # azione di scala da eseguire dopo l'avviso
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
        if self.machine.state != BATTERIA:
            ok = self._probe()
            gw = bool(self._gateway()) if (not ok and self._gateway) else False
            before = self.machine.state
            self._apply(self.machine.feed(ok, gateway_ok=gw))
            if ok != self._last_ok:  # solo cambi di esito: durata flap = differenza fra righe
                self._last_ok = ok
                self._event(f"sonda {'ok' if ok else 'FALLITA'}" + ("" if ok else f" gateway={'su' if gw else 'giu'}"))
            if self.machine.state != before:
                self._event(f"stato {before} -> {self.machine.state}")
        # in emergenza senza radio Wifi accesa i Tapo non si possono cercare: niente giudizio
        if (self._blackout and self.machine.state in (EMERGENZA, BATTERIA)
                and not (self.machine.state == EMERGENZA and self.wifi_want)
                and self._clock() >= self._next_blackout):
            before = self.machine.state
            self._apply(self.machine.feed_blackout(self._blackout()))
            if self.machine.state != before:
                self._event(f"stato {before} -> {self.machine.state}")
            self._next_blackout = self._clock() + BLACKOUT_EVERY
        if self.wifi_want is not None and self._wifi(self.wifi_want):
            self.wifi_want = None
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
                res = self._scala[act]()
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

    def _flush(self):
        while self.pending and self._notify(self.pending[0]):
            self.pending.pop(0)

    def status(self):
        return {"state": self.machine.state, "since": self.since, "version": VERSION}

    def start_server(self):
        # flock atomico: il check connect() aveva una race, due daemon -> Telegram doppi
        self.lock = open(self.sock_path + ".lock", "w")
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise SystemExit("daemon già in esecuzione")
        try:
            os.unlink(self.sock_path)  # socket orfano (lock preso: nessun altro daemon)
        except OSError:
            pass
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(self.sock_path)
        os.chmod(self.sock_path, 0o600)
        self.server.listen(4)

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
                except OSError:
                    pass

    def close(self):
        if self._powersave and self.battery_since is not None:
            self._powersave(False)  # uscita dal daemon in batteria: ripristina CPU/bluetooth
            self.battery_since = None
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
               gateway=partial(netops.gateway, IFACE, GATEWAY),
               queue_path=os.path.join(root, "output", "pending.json"),
               events_path=os.path.join(root, "output", "events.log"),
               stamp=partial(time.strftime, "%d/%m %H:%M"))
    os.makedirs(os.path.join(root, "output"), exist_ok=True)
    d.start_server()
    signal.signal(signal.SIGTERM, _term)
    d.wifi_want = False  # Wifi spento all'avvio
    d.powersave_want = False  # ripristina eventuali residui di un daemon morto in batteria
    try:
        while not d.stopping:
            d.tick()
            d.serve(m.interval())
    finally:
        d.close()


if __name__ == "__main__":
    main()
