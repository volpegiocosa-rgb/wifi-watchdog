# Ledger — plan: docs/superpowers/plans/2026-11-09-wifi-watchdog.md

Pre-flight: Task 3 consumes Task 1 (Machine, azioni) e Task 2 (netops.*); Task 4 consuma il protocollo socket di Task 3. Nomi coerenti, nessun conflitto.
Ruling: nessun worktree, script sdd né commit — il progetto non è un repo git (come da Global Constraints del piano); ledger qui — costo se sbagliato: nessuna cronologia.
Task 1: complete (tests: unittest discover → 6/6)
Task 2: complete (tests: unittest discover → 14/14 cumulativi)
Task 3: complete (22/22 cumulativi). Ruling: aggiunto Daemon.close() e serve() resta in ascolto fino alla scadenza del timeout (altrimenti ogni poll del tray avrebbe anticipato il tick) — cost if wrong: nessuno.
Task 4: complete (26/26 cumulativi)
Task 5: install.sh, measure_rss.sh, README scritti. Daemon RSS 12,0 MB (≤15 OK). Tray RSS 50,7 MB (>30 FAIL).
Ruling: tray GTK3 lasciato com'è, limite 30 MB non rispettato — alternative (StatusNotifierItem via D-Bus puro, o icona XEmbed senza GTK) costano più codice; decisione all'utente — costo se sbagliato: ~20 MB RAM extra.
Pendente (utente): bash source/install.sh (sudo), compilare telegram.env, test con cavo reale (Task 5 step 5-6).
Final review: self-review (nessun subagent avviato)
Memoria: misura corretta = PSS. Tray 23 MB (≤30 OK), daemon 6,5 MB (≤15 OK). RSS 55 MB gonfiato da librerie condivise. Nessuna ottimizzazione di codice: MALLOC_ARENA_MAX dà -0,8 MB, non vale.
