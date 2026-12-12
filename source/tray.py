#!/usr/bin/env python3
import json
import os
import socket
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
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


def tooltip(info, tray_version):
    if not info:
        return f"Wifi Monitor {tray_version}: {LABELS[None]}"
    ver = info.get("version")
    if ver == tray_version:
        return f"Wifi Monitor {ver}: {LABELS[info['state']]}"
    # daemon avviato prima di un aggiornamento: gira ancora il codice vecchio
    return (f"Wifi Monitor {ver or 'vecchio'}: {LABELS[info['state']]}\n"
            f"Daemon diverso dalla tray ({tray_version}): riavvia")


def daemon_python(root, exists=os.path.exists):
    """Il daemon vuole kasa, requests e pycryptodome: stanno solo nel venv del progetto."""
    venv = os.path.join(root, ".venv", "bin", "python")
    return venv if exists(venv) else sys.executable


def send_stop(sock_path):
    try:
        _ask(sock_path, "stop")
    except OSError:
        pass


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
    if fetch_status(sock) is None:
        subprocess.Popen([daemon_python(os.path.dirname(HERE)), os.path.join(HERE, "watchdog.py")],
                         start_new_session=True)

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
        info = fetch_info(sock)
        st = info["state"] if info else None
        icon.set_from_file(ICONS[st])
        icon.set_tooltip_text(tooltip(info, VERSION))
        status_item.set_label(f"Stato: {LABELS[st]} (v{VERSION})")
        return True

    refresh()
    GLib.timeout_add_seconds(3, refresh)
    Gtk.main()


if __name__ == "__main__":
    main()
