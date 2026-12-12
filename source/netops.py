import asyncio
import json
import os
import subprocess
import sys


def _ok(run, argv, **kw):
    try:
        return run(argv, capture_output=True, text=True, **kw).returncode == 0
    except Exception as e:
        print(f"errore {argv[0]}: {e}", file=sys.stderr)
        return False


def probe(iface, gateway, internet, run=subprocess.run):
    return all(
        _ok(run, ["ping", "-I", iface, "-c", "1", "-W", "2", host])
        for host in (gateway, internet)
    )


def set_wifi(on, run=subprocess.run):
    ok = _ok(run, ["nmcli", "radio", "wifi", "on" if on else "off"])
    if not ok:
        print("nmcli radio wifi fallito (polkit?)", file=sys.stderr)
    return ok


def _link_state(iface, run):
    """Stato NetworkManager: 100 collegato, <=30 giù. None se illeggibile."""
    try:
        r = run(["nmcli", "-g", "GENERAL.STATE", "device", "show", iface],
                capture_output=True, text=True, timeout=15)
        return int(r.stdout.split()[0]) if r.returncode == 0 else None
    except Exception as e:
        print(f"errore nmcli: {e}", file=sys.stderr)
        return None


def connected(iface, run=subprocess.run):
    return _link_state(iface, run) == 100


def no_carrier(iface, run=subprocess.run):
    """Stato 20 (unavailable): nessuna portante, il cavo è davvero giù."""
    return _link_state(iface, run) == 20


def set_link(iface, on, run=subprocess.run):
    """Collega/stacca un'interfaccia; non tocca se è già come richiesto
    (riattivare una connessione attiva la fa cadere)."""
    state = _link_state(iface, run)
    if state is None:
        return False
    if (state == 100) if on else (state <= 30):
        return True
    return _ok(run, ["nmcli", "--wait", "10", "device",
                     "connect" if on else "disconnect", iface], timeout=15)


def set_powersave(on, run=subprocess.run):
    return _ok(run, ["sudo", "-n", "/usr/local/sbin/wifi-monitor-powersave", "on" if on else "off"])


def poweroff(run=subprocess.run):
    return _ok(run, ["sudo", "-n", "/usr/bin/systemctl", "poweroff"])


def load_env(path):
    env = {}
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    env[k.strip()] = v.strip()
    except OSError:
        pass
    return env


def send_telegram(token, chat_id, text, run=subprocess.run):
    # config su stdin: il token non compare in argv (visibile in /proc)
    cfg = (
        f'url = "https://api.telegram.org/bot{token}/sendMessage"\n'
        f'data-urlencode = "chat_id={chat_id}"\n'
        f'data-urlencode = "text={text}"\n'
    )
    return _ok(run, ["curl", "-sS", "-f", "--max-time", "10", "--config", "-"], input=cfg)


PRESA_GIA_SPENTA = "gia_spenta"
PRESA_NON_TROVATA = "non_trovata"
PANEL_TIMEOUT = 30  # s: tetto duro al riavvio dal pannello


class PresaNonTrovata(OSError):
    """La Presa PC si collega al powerline che alimenta: se è spenta sparisce dalla LAN."""


def _missing(env, keys):
    return [k for k in keys if not env.get(k)]


def _have(env, *keys):
    missing = _missing(env, keys)
    if missing:
        print(f"config mancante in tapo.env: {', '.join(missing)}", file=sys.stderr)
    return not missing


def have_powerline(env):
    return not _missing(env, ("POWERLINE_IP", "POWERLINE_PWD"))


def have_presa(env):
    return not _missing(env, ("POWERLINE_PLUG_MAC", "TAPO_USER", "TAPO_PASS"))


def gateway(iface, gw, run=subprocess.run):
    """Solo il router: distingue cavo giù da guasto a monte (ISP)."""
    return _ok(run, ["ping", "-I", iface, "-c", "1", "-W", "2", gw])


def powerline_reboot(env, run=subprocess.run):
    """Riavvio dal pannello web del powerline (fuori servizio ~7 s), in subprocess con timeout."""
    if not _have(env, "POWERLINE_IP", "POWERLINE_PWD"):
        return False
    cfg = json.dumps({"ip": env["POWERLINE_IP"], "pwd": env["POWERLINE_PWD"]})
    child = os.path.join(os.path.dirname(os.path.abspath(__file__)), "powerline_panel.py")
    return _ok(run, [sys.executable, child], input=cfg, timeout=PANEL_TIMEOUT)


async def _connect_presa(env):
    from kasa import Credentials, Discover
    import tapo_find
    mac = env["POWERLINE_PLUG_MAC"].upper().replace("-", ":")
    located = tapo_find.match(await tapo_find.scan(), {mac: ""})[0]
    if mac not in located:
        raise PresaNonTrovata("presa non trovata sulla LAN")
    d = await Discover.discover_single(
        located[mac], credentials=Credentials(env["TAPO_USER"], env["TAPO_PASS"]), timeout=10)
    await d.update()
    return d


async def _presa_cycle(env, delay, connect):
    d = await connect(env)
    try:
        if not d.is_on:  # spenta apposta (programma o mano): non riaccenderla
            return PRESA_GIA_SPENTA
        q = d.protocol.query
        # dopo `off` la presa è irraggiungibile: la regola di riaccensione va scritta e verificata prima
        await q({"add_countdown_rule": {"delay": delay, "desired_states": {"on": True},
                                        "enable": True, "remain": delay}})
        rules = (await q({"get_countdown_rules": {}}))["get_countdown_rules"]
        # una regola scattata resta con enable True/remain 0 in alcuni stati: serve remain > 0
        if not any(r.get("enable") and r.get("remain", 0) > 0
                   and r.get("desired_states", {}).get("on", True) is True
                   for r in rules.get("rule_list") or []):
            print("regola countdown non attiva: presa NON spenta", file=sys.stderr)
            return False
        try:
            await d.turn_off()
        except Exception as e:  # il link può cadere mentre la presa si spegne davvero
            print(f"errore dopo off: {type(e).__name__}", file=sys.stderr)
            return None
        return True
    finally:
        try:
            await d.disconnect()
        except Exception:
            pass


def presa_cycle(env, delay=30, connect=None):
    """Spegne la Presa PC e la fa riaccendere da sola dopo `delay` s (countdown sulla presa).
    PRESA_GIA_SPENTA = era già spenta, non toccata.
    True = spenta, False = non spenta, None = errore dopo `off` (probabilmente spenta)."""
    if not _have(env, "POWERLINE_PLUG_MAC", "TAPO_USER", "TAPO_PASS"):
        return False
    try:
        return asyncio.run(_presa_cycle(env, delay, connect or _connect_presa))
    except PresaNonTrovata:
        return PRESA_NON_TROVATA
    except Exception as e:
        print(f"ciclo presa fallito: {type(e).__name__}", file=sys.stderr)
        return False
