# Ledger — plan: docs/superpowers/plans/2026-12-02-stato-batteria.md

Pre-flight: T3 consuma T1 (BATTERIA, azioni, feed_blackout) e T2 (blackout, set_powersave, poweroff); T4 consuma argv di T2. Nomi coerenti.
Ruling: nessun repo git, script sdd/commit non usati; ledger in questo file — costo se sbagliato: nessuna cronologia.
Task 1: complete (suite 33/33)
Task 2: complete (suite 39/39)
Ruling: aggiunto rfkill bluetooth off/on in powersave.sh (Task 4) su richiesta utente — nessuna modifica a interfacce — costo se sbagliato: bluetooth spento in batteria senza ripristino
Ruling: bluetooth via /sys/class/rfkill/*/soft (type=bluetooth), non rfkill (assente); valore precedente salvato in /run — costo se sbagliato: bluetooth non ripristinato
Task 3: complete (suite 47/47)
Task 4: complete (suite 48/48; bash -n ok; shellcheck assente; install.sh/powersave.sh NON eseguiti: nessun test hardware)
Ruling: ripristino powersave anche in Daemon.close() e all'avvio (powersave_want=False in main) su richiesta utente 'ripristina le condizioni in essere' — costo se sbagliato: una chiamata sudo inutile all'avvio (no-op se /run/wifi-monitor-powersave assente)
Ruling: tetto 1 GHz rimosso da powersave.sh (reviewer Opus: N100 max non-turbo 0.8 GHz, scrittura clampata, nessun effetto) — costo se sbagliato: <0.3 W
Ruling: aggiunto stop/start qbittorrent-nox in batteria (reviewer Opus: 1-5 W, servizio attivo) — costo se sbagliato: download fermi durante blackout, riprendono all'uscita
Task 4 fix: powersave.sh scritture non fatali, salvataggio atomico, turbo ripristinato per primo; provato su sandbox con percorsi finti (on, on x2, off, off senza save: OK), nessun accesso a /sys reale
Final review: Opus su powersave.sh (read-only); resto self-review (nessun reviewer fresco sul branch intero)
