#!/usr/bin/env python3
import fcntl
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from dashboard import Dashboard  # noqa: E402
from sockpath import default_sock_path  # noqa: E402
from version import VERSION  # noqa: E402
AUTOSTART = os.path.expanduser("~/.config/autostart/wifi-monitor.desktop")
_I = os.path.join(HERE, "icons")
ICONS = {"normale": os.path.join(_I, "normale.svg"),
         "emergenza": os.path.join(_I, "emergenza.svg"),
         "batteria": os.path.join(_I, "batteria.svg"),
         None: os.path.join(_I, "fermo.svg")}
LABELS = {"normale": "Normale (Cavo-router)", "emergenza": "EMERGENZA (Wifi)",
          "batteria": "BATTERIA (blackout)", None: "Fermo"}


def _ask(sock_path, cmd, timeout=1.0):
    c = socket.socket(socket.AF_UNIX)
    c.settimeout(timeout)
    try:
        c.connect(sock_path)
        c.sendall(cmd.encode() + b"\n")
        return c.recv(1024)
    finally:
        c.close()


def fetch_info(sock_path, timeout=1.0):
    try:
        info = json.loads(_ask(sock_path, "status", timeout))
        return info if "state" in info else None
    except (OSError, ValueError, TypeError):
        return None


def fetch_status(sock_path, timeout=1.0):
    info = fetch_info(sock_path, timeout)
    return info["state"] if info else None


def state_label(info):
    if not info:
        return LABELS[None]
    return LABELS[info["state"]] + ("" if info.get("auto", True) else " (manuale)")


def tooltip(info, tray_version):
    if not info:
        return f"Wifi Monitor {tray_version}: {LABELS[None]}"
    ver = info.get("version")
    if ver == tray_version:
        return f"Wifi Monitor {ver}: {state_label(info)}"
    # daemon avviato prima di un aggiornamento: gira ancora il codice vecchio
    return (f"Wifi Monitor {ver or 'vecchio'}: {state_label(info)}\n"
            f"Daemon diverso dalla tray ({tray_version}): riavvia")


def keep_last(info, last, misses, limit=10):
    """(da mostrare, letture mancate). Il daemon occupato su nmcli/ping non risponde per
    qualche secondo: "Fermo" solo dopo `limit` letture a vuoto."""
    if info:
        return info, 0
    misses += 1
    return (last if misses <= limit else None), misses


def daemon_python(root, exists=os.path.exists):
    """Il daemon vuole kasa, requests e pycryptodome: stanno solo nel venv del progetto."""
    venv = os.path.join(root, ".venv", "bin", "python")
    return venv if exists(venv) else sys.executable


def send_cmd(sock_path, cmd):
    """Senza attesa di risposta: un daemon occupato legge il comando appena si libera."""
    c = socket.socket(socket.AF_UNIX)
    c.settimeout(1.0)
    try:
        c.connect(sock_path)
        c.sendall(cmd.encode() + b"\n")
    except OSError:
        pass
    finally:
        c.close()


def send_stop(sock_path):
    send_cmd(sock_path, "stop")


def _wait_unlocked(lock_path, wait_s):
    """True se nessun daemon tiene il lock entro `wait_s` secondi."""
    end = time.monotonic() + wait_s
    while True:
        try:
            with open(lock_path, "a") as f:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            if time.monotonic() >= end:
                return False
            time.sleep(0.05)


def restart_daemon(sock_path, spawn, kill=os.kill, wait_s=10.0):
    """stop dal socket; se il daemon è bloccato SIGTERM, poi SIGKILL; infine `spawn`."""
    lock = sock_path + ".lock"
    send_stop(sock_path)
    if not _wait_unlocked(lock, wait_s):
        # segnali solo a lock preso: altrimenti il PID può essere di un altro processo
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                with open(lock) as f:
                    pid = int(f.read())
                if pid > 0:
                    kill(pid, sig)
            except (OSError, ValueError):
                pass  # daemon vecchio senza PID, o già uscito
            if _wait_unlocked(lock, wait_s / 2):
                break
    spawn()


def autostart_enabled(path):
    return os.path.exists(path)


def set_autostart(path, enabled, exec_cmd):
    if enabled:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(f"[Desktop Entry]\nType=Application\nName=Wifi Monitor\nExec={exec_cmd}\n")
    elif os.path.exists(path):
        os.unlink(path)


def main():
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk

    sock = default_sock_path()

    def spawn():
        subprocess.Popen([daemon_python(os.path.dirname(HERE)), os.path.join(HERE, "watchdog.py")],
                         start_new_session=True)

    if fetch_status(sock) is None:
        spawn()

    restarting = []

    def restart():
        if not (restarting and restarting[-1].is_alive()):  # doppio click: un riavvio solo
            restarting[:] = [threading.Thread(target=restart_daemon, args=(sock, spawn), daemon=True)]
            restarting[0].start()

    dash = Dashboard(f"Wifi Monitor v{VERSION}", state_label, lambda cmd: send_cmd(sock, cmd), restart)
    seen = {"info": None, "misses": 0}

    icon = Gtk.StatusIcon()
    menu = Gtk.Menu()
    status_item = Gtk.MenuItem(label="...")
    status_item.set_sensitive(False)
    auto_item = Gtk.CheckMenuItem(label="Avvia al login")
    auto_item.set_active(autostart_enabled(AUTOSTART))
    auto_item.connect("toggled", lambda i: set_autostart(
        AUTOSTART, i.get_active(), f"{sys.executable} {os.path.join(HERE, 'tray.py')}"))
    quit_item = Gtk.MenuItem(label="Esci")

    def quit_all(_):
        send_stop(sock)
        Gtk.main_quit()

    quit_item.connect("activate", quit_all)
    for it in (status_item, auto_item, quit_item):
        menu.append(it)
    menu.show_all()
    icon.connect("popup-menu", lambda i, b, t: menu.popup(
        None, None, Gtk.StatusIcon.position_menu, i, b, t))

    def refresh():
        fresh = fetch_info(sock)
        info, seen["misses"] = keep_last(fresh, seen["info"], seen["misses"])
        seen["info"] = info
        icon.set_from_file(ICONS[info["state"] if info else None])
        icon.set_tooltip_text(tooltip(info, VERSION))
        status_item.set_label(f"Stato: {state_label(info)} (v{VERSION})")
        # con dati vecchi la finestra resta com'è: non annulla la scelta appena fatta
        if fresh or not info:
            dash.update(info)
        return True

    def open_dashboard(_):
        dash.show()

    icon.connect("activate", open_dashboard)

    refresh()
    GLib.timeout_add_seconds(3, refresh)
    Gtk.main()


if __name__ == "__main__":
    main()
