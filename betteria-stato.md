# Miglioramento del watchdog
- creare un nuovo stato `batteria`

## Razionale
- la caduta di intern via LAN può essere dovuta a un blackout

## Stato connessioni
- il pc (**mini server**) su cui gira il watchdog  è collegato a UPS
- **mini server** è collegato al router da una powerline a cui connesso con cavo ethernet
- in `emergenza` **mini server** si collega direttamente alla WiFi del router

## Verifica condizioni di blackout
- In `emergenza` **mini server** fa il ping dei dispositivi tapo attraverso `tapo_find.py`
- Ripete il test 3 volte a distanza di 1 minuto ciascuno
- Se tutti e 3 non rispondono, allora passa a stato `batteria`

## Stato `batteria`
- ottimizza i consumi per aumentare sopravvivenza **mini server**
- avvisa via Telegram delle condizioni di `blackout`

### Calcolo della durata dello stato di `batteria`
- considera che UPS è `Tecnoware Power Systems UPS 650VA per PC/Modem, NO Gaming/Console, Gruppo di Continuità ERA PLUS, 2 Schuko, Protezione Blackout e Sbalzi tensione per PC, Modem, Videosorveglianza, Punto Cassa, NAS` (https://www.amazon.it/dp/B0F197V2NB)
- calcola la durata massima che può sopravvivere in materia e applica un fattore di sicurezza del 25%
- arrivato a quel tempo, avvisa su Telegram che viene chiamato lo spegnimento forzato di **mini server**
- comanda lo spegnimento