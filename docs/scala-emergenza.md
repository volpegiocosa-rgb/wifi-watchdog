# Scala di ripristino in `emergenza`

Se il cavo resta giù, il watchdog prova prima a riavviare il powerline dal pannello web, poi a togliergli corrente con la Presa PC (Tapo P125M). Ogni azione è notificata su Telegram prima di partire. Test e vincoli: `docs/test-tapo-caduta.md`.

Tempi in tick di 30 s dall'ingresso in `emergenza` (t=0, cioè 30 s dopo il primo guasto del cavo, che sono 3 sonde a 10 s).
Un gradino scatta solo se l'ultima sonda è fallita, il router (gateway) non risponde al ping (altrimenti è un guasto a monte, es. ISP) e non c'è un blackout in corso (`bcount` = 0); altrimenti slitta al tick successivo. Il Daemon ricontrolla stato e blackout subito prima di eseguire e, se serve, ritira l'avviso.
La scala parte al massimo una volta all'ora (`COOLDOWN_S`), anche se il link va e viene e `emergenza` si ripete.

| Quando | Condizione | Azione | Telegram | Attesa dopo |
|---|---|---|---|---|
| t=0 | 3 sonde cavo fallite | Wifi on | emergenza | tick 30 s |
| t=30, 60 | ancora giù | niente (filtra guasti brevi) | - | tick |
| t=90 | ancora giù, nessun blackout | gradino 1: riavvio dal pannello (`netops.powerline_reboot`, ~7 s fuori servizio) | prima: riavvio powerline; se fallisce: riavvio fallito | 60 s |
| t=150 | ancora giù | gradino 2: countdown 30 s sulla presa, verifica regola, `off` (`netops.presa_cycle`, rete su dopo ~65 s) | prima: spengo la presa; se fallisce: ciclo presa fallito | 120 s |
| t=270 | ancora giù | fine scala, nessuna azione | ripristino automatico fallito | cooldown 1 h (120 tick) |
| t=270+1 h | ancora in `emergenza` | riparte dal gradino 1 | come sopra | come sopra |
| sempre | 3 sonde cavo OK (90 s) | `normale`, Wifi off, scala azzerata | rete tornata normale | tick 10 s |
| sempre | blackout confermato | `batteria`: nessuna azione; all'uscita la scala riparte da zero | batteria / blackout finito | tick 60 s |

Tempi totali dal primo guasto: gradino 1 a 120 s, gradino 2 a 180 s, fine scala a 300 s. Ritorno a `normale`: ~220 s se risolve il gradino 1, ~335 s se risolve il 2.

Note:
- Senza Presa PC (interruttore "Presa presente" spento, valore iniziale) il gradino 2 non esiste: riavvio dal pannello, attesa 120 s, avviso di ripristino fallito. Fine scala a 240 s dal primo guasto.
- La frequenza "Controllo LAN" (5–6000 s, iniziale 10) vale solo in `normale`. I tempi "dal primo guasto" di questa pagina assumono 10 s. Con lavoro in sospeso (Wifi, risparmio energetico, Telegram) il daemon riprova comunque ogni 10 s.
- Durante un gradino il cavo è collegato e il Wifi spento: il profilo Wifi ha una rotta fissa verso l'adattatore che, a powerline giù, non porta a nulla. Poi il Wifi si riaccende. Sessioni remote e Tailscale cadono per la durata dell'azione. Se il cavo non ha portante il Wifi resta acceso. L'esito va in `output/events.log`.
- In `emergenza` il cavo è staccato e si collega solo durante il controllo; se non si collega, il controllo conta come fallito. In modalità manuale la scala non parte.
- Il riavvio dal pannello gira in un subprocess (`source/powerline_panel.py`) con timeout duro di 30 s; la password passa da stdin, non da argv. Dopo il reboot fa `logout`.
- `presa_cycle` verifica che la regola abbia `enable`, `remain > 0` e `on`; se `off` dà errore dopo la verifica il messaggio è "probabilmente spenta".
- Se in `tapo.env` mancano le chiavi di un gradino, quel gradino è disattivato (nessun avviso a vuoto) e all'avvio c'è un messaggio su stderr.
- Il Telegram dell'avviso parte prima dell'azione; se Telegram è giù l'azione parte lo stesso e il messaggio resta in coda.
- Configurazione in `tapo.env`: `POWERLINE_IP`, `POWERLINE_PWD`, `POWERLINE_PLUG_MAC`, `TAPO_USER`, `TAPO_PASS` (formato in `docs/tapo.env.example`). Chiavi mancanti: l'azione fallisce con un messaggio, niente loop.
- `source/TL_WPA4220.py` è di Marco Trevisan (LGPL-2.1), copiato invariato.
- Attese in tick, non in secondi: valgono finché `Machine.interval()` in `emergenza` è 30 s.
