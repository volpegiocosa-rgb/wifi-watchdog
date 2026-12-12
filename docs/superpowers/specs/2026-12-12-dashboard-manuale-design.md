# Dashboard, modalità manuale e una sola connessione (v1.4.0)

## Scopo

A volte la Presa PC non è installata, oppure il daemon si comporta male. Serve poter togliere l'automatismo e scegliere a mano lo stato. Inoltre il mini server deve usare una sola connessione alla volta: cavo in `normale`, Wifi in `emergenza` e `batteria`.

## Obiettivi

- Click sinistro sull'icona: apre una finestra. Il menu col click destro resta.
- Interruttore Auto; con Auto spento, scelta fra `normale` ed `emergenza`.
- Pulsante "Riavvia daemon".
- Mai cavo e Wifi insieme, salvo le sovrapposizioni brevi descritte sotto.
- Mai senza rete per scelta del daemon.

Non obiettivi: scegliere `batteria` a mano, ricordare la modalità manuale dopo un riavvio, cambiare il comportamento di "Esci" fra più sessioni.

## Approcci

Manuale:
- **A (scelto):** il daemon resta fermo sullo stato scelto; niente sonde, scala o blackout.
- B: come A ma con controllo blackout in `emergenza`. Scartato: lo stato cambierebbe ancora da solo.
- C: la tray comanda la rete e ferma il daemon. Scartato: logica doppia, niente Telegram.

Controllo del cavo in Auto `emergenza`:
- **A (scelto):** a ogni controllo (30 s) collega il cavo, prova, stacca se fallisce. Tempi invariati.
- B: come A ogni 5 minuti. Scartato: ripristino e scala troppo lenti.

## Finestra

```
┌ Wifi Monitor v1.4.0 ───────────┐
│ Stato: EMERGENZA (Wifi)        │
│ Auto            [ ON | off ]   │
│ Stato manuale   ( ) Normale    │
│                 ( ) Emergenza  │
│ [ Riavvia daemon ]             │
└────────────────────────────────┘
```

Scelta manuale disattivata con Auto acceso. Con daemon fermo resta attivo solo "Riavvia daemon". In modalità manuale stato e tooltip lo indicano ("manuale").

## Cambio di connessione

Prima si collega la nuova, si verifica, poi si stacca la vecchia. Se la nuova fallisce, resta la vecchia e il daemon riprova.

| Situazione | Cavo (`enp1s0`) | Wifi |
|---|---|---|
| `normale` | collegato | spento |
| `emergenza`, `batteria` | staccato | acceso |

Sovrapposizioni ammesse: durante il cambio; durante il controllo del cavo; dopo un controllo riuscito, finché arrivano le 3 conferme (circa 60 s).

Controllo del cavo in Auto `emergenza`: collega (attesa massima 10 s), ping come oggi. Se fallisce, fa anche il ping del solo router (serve alla scala) e poi stacca. Lo stacco avviene solo se il Wifi risulta connesso.

## Modalità manuale

- Entrando da `batteria`: ripristina i consumi e annulla lo spegnimento.
- Nessuna sonda, scala o rilevamento blackout. **Un blackout in manuale non viene rilevato: l'UPS si scarica e il mini server si spegne di colpo.**
- Ogni passaggio (manuale, cambio stato, ritorno ad Auto) manda un Telegram.
- Tornando ad Auto il daemon riparte dallo stato corrente con i contatori a zero.

## Avvio, uscita, riavvio

- Avvio daemon: modalità Auto; collega il cavo e spegne il Wifi solo se il collegamento riesce.
- Uscita daemon: ricollega il cavo; se riesce spegne il Wifi, altrimenti lo lascia acceso.
- "Riavvia daemon": `stop` dal socket; se non esce in pochi secondi, `SIGTERM` poi `SIGKILL` sul PID scritto nel file di lock; poi lo avvia. Funziona anche con daemon già fermo.

## Permessi

Staccare il cavo richiede la regola polkit `org.freedesktop.NetworkManager.network-control` per l'utente. La aggiunge `source/install.sh`, da rieseguire con sudo. La regola permette all'utente di gestire tutte le connessioni, non solo `enp1s0`.

Staccando il cavo cadono le sessioni SSH/RDP aperte sull'IP del cavo (`.50`). Il Wifi ha `.51`; Tailscale resta.

## Scelte lasciate a chi implementa (mie, correggibili)

- Comandi socket `manual normale`, `manual emergenza`, `auto`; `status` aggiunge `auto`.
- Il collegamento al cavo può bloccare il daemon per alcuni secondi: la tray non deve mostrare "Fermo" per una singola lettura mancata.
- Il file di lock va aperto senza troncarlo, altrimenti un secondo avvio cancella il PID.
- Test con fake e clock manuale come quelli esistenti; prova su hardware a parte.
- Aggiornare `VERSION`, `CLAUDE.md`, `docs/scala-emergenza.md`.
