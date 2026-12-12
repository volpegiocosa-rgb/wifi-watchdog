"""Find the Tapo devices on the LAN by MAC address (the IPs are dynamic).

Usage: .venv/bin/python source/tapo_find.py
Exit code 1 if a known device is missing.
"""
import asyncio
import os
import re
import sys

import netops

# MAC -> etichetta, da tapo.env nella root (una riga `MAC=etichetta` per dispositivo).
# Non tracciato (*.env): contiene dati della rete di casa. Formato: docs/tapo.env.example.
KNOWN_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          "tapo.env")


MAC_RE = re.compile(r"^([0-9A-F]{2}[:-]){5}[0-9A-F]{2}$", re.I)


def load_known(path=KNOWN_FILE):
    # solo chiavi-MAC: altre variabili nello stesso file (es. credenziali) vengono ignorate
    return {mac.upper().replace("-", ":"): label
            for mac, label in netops.load_env(path).items() if MAC_RE.match(mac)}


KNOWN = load_known()


def match(found, known=KNOWN):
    """found: {ip: mac}. Returns ({mac: ip} for known devices, [missing macs], {ip: mac} unknown)."""
    by_mac = {mac.upper().replace("-", ":"): ip for ip, mac in found.items()}
    located = {mac: by_mac[mac] for mac in known if mac in by_mac}
    missing = [mac for mac in known if mac not in by_mac]
    unknown = {ip: mac for mac, ip in by_mac.items() if mac not in known}
    return located, missing, unknown


def interfaces(root="/sys/class/net"):
    """Schede fisiche (cavo e Wifi): escluse lo, docker, tailscale."""
    return [i for i in os.listdir(root) if os.path.exists(os.path.join(root, i, "device"))]


async def _discover(interface):
    from kasa import Discover  # discovery needs no credentials
    devs = await Discover.discover(interface=interface, discovery_timeout=5)
    return {ip: d.mac for ip, d in devs.items()}


async def scan(ifaces=None, discover=_discover):
    """Broadcast su ogni scheda: senza, esce solo dalla rotta di default (il cavo,
    anche quando è morto). Errore solo se falliscono tutte."""
    res = await asyncio.gather(*(discover(i) for i in ifaces or interfaces()),
                               return_exceptions=True)
    ok = [r for r in res if isinstance(r, dict)]
    for r in res:
        if not isinstance(r, dict):
            print(f"scansione fallita su una scheda: {r}", file=sys.stderr)
    if res and not ok:
        raise res[0]
    return {ip: mac for r in ok for ip, mac in r.items()}


def blackout(scan=scan, known=None):
    """True se nessun dispositivo noto risponde (eccezione di rete = nessuna risposta).
    Senza dispositivi noti non si può giudicare: ritorna False."""
    known = KNOWN if known is None else known
    if not known:
        return False
    try:
        found = asyncio.run(scan())
    except ImportError as e:  # daemon con il Python sbagliato (manca kasa): non è un blackout
        print(f"sonda blackout non disponibile: {e}", file=sys.stderr)
        return False
    except Exception:
        return True
    return not match(found, known)[0]


def main():
    if not KNOWN:
        print(f"Nessun dispositivo noto: crea {KNOWN_FILE} (vedi docs/tapo.env.example)", file=sys.stderr)
    located, missing, unknown = match(asyncio.run(scan()))
    for mac, label in KNOWN.items():
        print(f"{label:22} {mac}  {located.get(mac, 'NON TROVATO')}")
    for ip, mac in unknown.items():
        print(f"{'(sconosciuto)':22} {mac}  {ip}")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
