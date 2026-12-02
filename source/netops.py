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
