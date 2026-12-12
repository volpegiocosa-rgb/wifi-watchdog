# Test plan: spegnimento a tempo del powerline con presa Tapo

Obiettivo: verificare che una presa smart TP-Link Tapo in serie al powerline
(1) non degradi troppo il segnale e (2) possa spegnere il powerline e
riaccenderlo dopo un tempo `T` su comando di Debian in stato `emergenza`.

Stato al 2026-11-28: studio di fattibilità, nessun codice scritto.

## 0. Prerequisiti da raccogliere

| Voce | Valore |
|---|---|
| Modello powerline (marca, chipset) | da compilare |
| Adattatore da controllare (lato Debian / lato router) | da compilare |
| Modello Tapo (P100, P110, ...) e firmware | da compilare |
| IP Tapo (riservato nel DHCP del router) | da compilare |
| Tempo `T` di spegnimento desiderato | da compilare |

- [ ] Tapo collegata al Wifi `<SSID>` (non deve dipendere dal powerline).
- [ ] App Tapo: abilitata l'opzione "Compatibilità con terze parti" (o equivalente), se presente, per il controllo locale.
- [ ] App Tapo: comportamento al ritorno della corrente = **acceso** (altrimenti dopo un blackout il powerline resta spento).
- [ ] `iperf3` installato su Debian e su un host LAN dietro al router.
- [ ] Se chipset QCA/Atheros: `sudo apt install plc-utils` per `plcstat`.

## 1. Baseline segnale (powerline a muro)

1. Su host LAN: `iperf3 -s`
2. Su Debian, 3 ripetizioni: `iperf3 -c <host> -t 30` e `iperf3 -c <host> -t 30 -R`
3. Se QCA: `sudo plcstat -t -i enp1s0` (annotare PHY rate TX/RX)

| Misura | Upload | Download | PHY TX/RX |
|---|---|---|---|
| Baseline (2026-12-02, via Internet) | ~20 Mbit/s (19.3, 20.1, 20.0, 20.1) | ~43 Mbit/s (43.1, 43.0, 42.5) | non misurato (no `plc-utils`) |

Note baseline 2026-12-02:
- Misura fatta con `iperf3 -c speedtest.milkywan.fr -p 9201|9205|9215 -t 10` (server pubblico, porte 9200-9240; a volte occupato). Nessun host LAN usato.
- Percorso: `enp1s0` (192.168.0.50), default route via 192.168.0.1 con metric 100. `wlo1` era accesa (192.168.0.51, metric 600) ma non usata.
- Limite: il collo di bottiglia è la linea ISP, non il powerline. Un calo si vede solo se scende sotto ~37 down / ~17 up.
- Link `enp1s0` negoziato a 100 Mbit/s (`/sys/class/net/enp1s0/speed`).
- Ping verso il router: 3,6 ms medio, 0% perdita.
- Confermato dall'utente: misura via cavo LAN, senza Tapo. Baseline valida, non si ripete.
- Da fare dopo il reboot: casi 2a e 2b con la stessa procedura.

## 2. Segnale con Tapo

| Caso | Upload | Download | PHY TX/RX |
|---|---|---|---|
| 2a. Powerline dentro la Tapo (2026-12-02, via Internet) | ~19.9 Mbit/s (19.8, 20.0, 19.8) | ~29.9 Mbit/s (30.9, 28.3, 30.5) | non misurato |
| 2b. Powerline a muro, Tapo nella presa vicina (solo rumore) | | | |

Esito 2a (2026-12-02): giudicato "decente" dall'utente. Download -30% rispetto alla baseline, ma la misura via Internet è troppo variabile per il criterio. Ping `-s 1400` verso il router (192.168.0.1): 0% perdita su 1000 pacchetti a 10 ms (rtt 2.8/11.9/24.3 ms, mdev 4.4) e su 100 a 200 ms (rtt 3.2/12.7/21.2 ms, mdev 3.8). Basta per `emergenza`. Caso 2b saltato su richiesta dell'utente.

Criterio: calo rispetto a baseline < 15% accettabile, > 30% scartare la presa in serie.
Se 2b cala come 2a, la causa è il rumore dell'alimentatore Tapo, non la presa in serie.

## 3. Controllo locale da Debian

Strumento candidato: `python-kasa` (supporta Tapo via protocollo KLAP), in un venv.
Da verificare che il modello e il firmware della Tapo siano supportati.

1. venv di progetto già pronto: `.venv/bin/kasa` (ricrea con `python3 -m venv --system-site-packages .venv && .venv/bin/pip install -r requirements.txt`)
2. `kasa --host <ip> --username <account TP-Link> --password <...> state`
3. Comandi `off` e `on`, cronometrare la latenza.
4. Verificare che funzioni con internet assente (solo LAN): controllo davvero locale, non via cloud.

- [x] Stato letto (2026-12-02): Presa PC, P125M(IT), firmware 1.4.4, KLAP.
- [x] Off/on funzionanti (`off` 0,09 s). `on` da Debian impossibile: vedi "Vincoli emersi".
- [~] Funziona senza internet: verificato solo indirettamente (2026-12-02). Hook di audit di Python durante `state`: unica destinazione `192.168.0.110`, nessun DNS, nessun host esterno. Non prova che la presa non consulti il cloud per il login. Da chiudere con una lettura di stato a internet staccato (richiede di togliere la default route con sudo o il cavo WAN).

Note passo 3 (2026-12-02):
- La Presa PC arrivava con `Encrypt Type: TPAP`, non supportato da `python-kasa` 0.13.0. Attivando "Compatibilità con terze parti" nell'app Tapo (Io > Servizi di terze parti) è passata a KLAP. È un'impostazione di account: vale per tutti i dispositivi.
- Credenziali Tapo in `tapo.env` come `TAPO_USER` / `TAPO_PASS` (stesso account per tutte le prese).
- Presa PC: MAC in `tapo.env` (chiave `POWERLINE_PLUG_MAC`), IP dinamico, aggiunta a `tapo.env` come `Presa PC`.

Credenziali: non in argv né nel repo. Usare un file `chmod 600` come `telegram.env`.

## 4. Spegnimento a tempo

Due varianti, provare in quest'ordine:

- **4a. Timer sulla presa** (countdown/auto-on eseguito dalla Tapo). Da verificare se esposto localmente da `python-kasa` per il modello in uso.
  Test: comando "off, riaccendi dopo T", poi scollegare subito Debian dalla rete. Il powerline deve riaccendersi da solo dopo `T`.
- **4b. Timer su Debian**: `off`, `sleep T`, `on` via Wifi. Accettabile perché in `emergenza` Debian usa il Wifi, indipendente dal powerline.
  Rischio: se Debian si spegne o si blocca durante `T`, il powerline resta spento.

| Variante | T impostato | T misurato | Esito |
|---|---|---|---|
| 4a | 30 s | 64,5 s (ping al router di nuovo OK dall'`off`) | OK, 1 prova su 3 |
| 4b | | | impossibile (vedi sotto) |

**Vincoli emersi (2026-12-02):**
- Il Wifi di backup di Debian (`wlo1`) è quello del router. La Presa PC invece si collega al Wifi del powerline TL-WPA4220 (192.168.0.40), che alimenta lei stessa: con `off` la presa perde Wifi e non è più raggiungibile, quindi `on` da Debian è impossibile e va riacceso a mano. **4b scartata.** Raggiungibilità di pannello e presa da `wlo1` già provata dall'utente.
- 4a funziona: regola countdown scritta con `add_countdown_rule` (query grezza sul protocollo, `python-kasa` non ha un modulo per il countdown): `{"delay": T, "desired_states": {"on": true}, "enable": true, "remain": T}`. La presa supporta una sola regola (`countdown_rule_max_count: 1`). Dopo lo scatto la regola resta, disabilitata (`remain: 0`): va riscritta prima di ogni `off`.
- I 64,5 s = 30 s di countdown + ~34 s di avvio e riconnessione del TL-WPA4220.
- Il `reboot()` del powerline dal pannello web evita lo spegnimento: fuori servizio circa 7 s (cavo perso a 5,3 s, ping OK a 12,4 s dal comando). Libreria: github.com/3v1n0/TL-WPA4220-python (firmware 4.0.3 con cifratura RSA/AES), password del pannello in `tapo.env` come `POWERLINE_PWD`.
- Il pannello vecchio stile (`userRpm/*`) risponde 501: serve la libreria sopra.

## 5. Percorso di emergenza reale

1. Watchdog attivo in `normale`.
2. Simulare la caduta: scollegare il powerline lato router (o il cavo tra powerline e router).
3. Verificare: passaggio a `emergenza`, Wifi acceso, messaggio Telegram.
4. Da Debian (via Wifi) raggiungere la Tapo: `ping <ip-tapo>` e `kasa ... state`.
5. Eseguire lo spegnimento a tempo (variante scelta al punto 4).
6. Ripristinare il collegamento, verificare il ritorno in `normale` e il messaggio Telegram.

| Passo | Tempo | Esito |
|---|---|---|
| Caduta rilevata | | |
| Tapo raggiunta via Wifi | | |
| Powerline riacceso | | |
| Ritorno a `normale` | | |

## 6. Casi di errore

- [ ] Tapo spenta o irraggiungibile: il comando fallisce con un errore chiaro, il watchdog non si blocca.
- [ ] Credenziali errate: errore chiaro, nessun loop di tentativi.
- [ ] Caduta prolungata: al massimo un ciclo di spegnimento per finestra di tempo (es. 1/ora), niente cicli continui.
- [ ] Blackout simulato (staccare la Tapo dalla presa): al ritorno della corrente la Tapo si riaccende in stato **acceso**.
- [ ] Effetti collaterali annotati: altri dispositivi sul powerline, sessione Tailscale.

## 7. Criteri di accettazione

- Calo di throughput con Tapo in serie < 15%.
- Controllo locale funzionante senza internet.
- Riaccensione dopo `T` affidabile (3 prove su 3), preferibilmente con timer sulla presa (4a).
- Comportamento al ritorno della corrente = acceso.

Se tutti superati: integrare il comando nel watchdog (`source/netops.py` + ramo in `source/watchdog.py`).
Se il punto 2 fallisce: valutare relè nella scatola a muro (Shelly 1 Mini) o solo reset con `plctool -R`.
