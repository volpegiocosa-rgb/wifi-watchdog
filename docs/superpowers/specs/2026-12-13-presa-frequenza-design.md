# Dashboard: presa opzionale e frequenza LAN (v1.5.0)

## Intento
La Presa PC rallenta la connessione. L'utente deve poter dichiarare che non c'è e scegliere ogni quanto controllare il cavo.

## Cosa cambia
- Dashboard: interruttore **Presa presente** (iniziale: spento).
- Dashboard: campo **Controllo LAN (s)**, 5–6000, passo 5 (iniziale: 10). Vale solo in `normale`.
- Presa assente: la scala è riavvio powerline, attesa 120 s, avviso di ripristino fallito. Nessun messaggio sulla presa.
- Presa presente: scala come oggi.
- `emergenza` (30 s) e `batteria` (60 s) invariati.

## Approcci
1. **Scelto:** il daemon tiene le impostazioni. La dashboard le invia sul socket (`set lan <s>`, `set presa on|off`) e le legge da `status`. Il daemon le salva in `output/settings.json`. Effetto immediato, senza riavvio.
2. La tray scrive il file e riavvia il daemon: meno codice nel daemon, ma il riavvio azzera stato e scala.

## Dettagli
- `Machine` riceve `lan_s` e `presa`; resta senza I/O.
- Cambiare `presa` azzera la scala.
- Cambiare la frequenza in `normale` fa subito un controllo, poi vale il nuovo intervallo.
- File mancante o valore non valido: valori iniziali. Valore fuori da 5–6000: comando ignorato.
- Daemon vecchio o fermo: i due controlli sono disattivati.
- Test in `test_state.py`, `test_watchdog.py`, `test_tray.py`. Aggiornare `docs/scala-emergenza.md`, `docs/comandi-cli.md`, `CLAUDE.md`, `VERSION`.

## Non obiettivi
Frequenza configurabile per `emergenza` e `batteria`; rimozione del codice della presa.
