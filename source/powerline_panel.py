"""Riavvio del powerline dal pannello web. Eseguito da netops in un subprocess con timeout
duro: la libreria TL_WPA4220 ha timeout inaffidabili e un pannello muto bloccherebbe il daemon.
Config (ip, password) su stdin come JSON: la password non compare in argv."""
import json
import sys


def reboot(ip, password, panel=None):
    if panel is None:
        from TL_WPA4220 import TL_WPA4220 as panel
    p = panel(ip)
    p.login(password=password)
    try:
        return bool(p.reboot())
    finally:
        try:  # dopo un reboot riuscito la lib ha già chiuso la sessione: errore atteso
            p.logout()
        except Exception:
            pass


if __name__ == "__main__":
    cfg = json.load(sys.stdin)
    try:
        sys.exit(0 if reboot(cfg["ip"], cfg["pwd"]) else 1)
    except Exception as e:
        print(f"errore pannello: {type(e).__name__}", file=sys.stderr)
        sys.exit(1)
