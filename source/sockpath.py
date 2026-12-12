import os


def default_sock_path(environ=os.environ, run_root="/run/user"):
    """Stesso socket per tutte le sessioni dell'utente: xrdp non imposta XDG_RUNTIME_DIR,
    e con due percorsi diversi partivano due daemon."""
    base = environ.get("XDG_RUNTIME_DIR")
    if not base:
        run = os.path.join(run_root, str(os.getuid()))
        base = run if os.path.isdir(run) else "/tmp"
    return os.path.join(base, "wifi-monitor.sock")
