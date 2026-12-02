# Creazione di un watchdog

## Obiettivo
- creare un software che controlli la connessione e vada in fallback quando cade

## Disponibilità rete

### Primaria
-  Ethernet, `Cavo-router`, `192.168.0.50`

### Secondaria
-  Wifi, `<SSID>`, `192.168.0.51`
-  password già in memoria

## Stati

### Funzione base
- Stato `normale`: connessione Internet, e LAN via `Cavo-router`. Wifi spento
- Se `normale` non ha accesso Intern e/o LAN, passa a `stato emergenza`

### Stato emergenza
- Accendi Wifi
- Stato `emergenza`: connessione Internet, e LAN via `<SSID>`.
- Manda un messaggio Telegram a `<bot-telegram>` (bot già configurato)
- Tentativo di ripristino a `normale`
- Quando torna in modalità `normale` da `emergenza` manda un messaggio a `<bot-telegram>`

## Requisiti tecnici
- il software deve minimizzare il consumo di RAM
- il software non deve interferire con la normale funzionalità della rete
- il software deve essere lanciato all'avvio e avere una icona nella *traybar*
- nella *traybar* è possibile spegnerlo e/o evitare il lancio al prossimo riavvio
- non inventare e non assumere: chiedi con `AskUserQuestion`
