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
| Baseline | | | |

## 2. Segnale con Tapo

| Caso | Upload | Download | PHY TX/RX |
|---|---|---|---|
| 2a. Powerline dentro la Tapo | | | |
| 2b. Powerline a muro, Tapo nella presa vicina (solo rumore) | | | |

Criterio: calo rispetto a baseline < 15% accettabile, > 30% scartare la presa in serie.
Se 2b cala come 2a, la causa è il rumore dell'alimentatore Tapo, non la presa in serie.

## 3. Controllo locale da Debian

Strumento candidato: `python-kasa` (supporta Tapo via protocollo KLAP), in un venv.
Da verificare che il modello e il firmware della Tapo siano supportati.

1. venv di progetto già pronto: `.venv/bin/kasa` (ricrea con `python3 -m venv --system-site-packages .venv && .venv/bin/pip install -r requirements.txt`)
2. `kasa --host <ip> --username <account TP-Link> --password <...> state`
3. Comandi `off` e `on`, cronometrare la latenza.
4. Verificare che funzioni con internet assente (solo LAN): controllo davvero locale, non via cloud.

- [ ] Stato letto
- [ ] Off/on funzionanti
- [ ] Funziona senza internet

Credenziali: non in argv né nel repo. Usare un file `chmod 600` come `telegram.env`.

## 4. Spegnimento a tempo

Due varianti, provare in quest'ordine:

- **4a. Timer sulla presa** (countdown/auto-on eseguito dalla Tapo). Da verificare se esposto localmente da `python-kasa` per il modello in uso.
  Test: comando "off, riaccendi dopo T", poi scollegare subito Debian dalla rete. Il powerline deve riaccendersi da solo dopo `T`.
- **4b. Timer su Debian**: `off`, `sleep T`, `on` via Wifi. Accettabile perché in `emergenza` Debian usa il Wifi, indipendente dal powerline.
  Rischio: se Debian si spegne o si blocca durante `T`, il powerline resta spento.

| Variante | T impostato | T misurato | Esito |
|---|---|---|---|
| 4a | | | |
| 4b | | | |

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
