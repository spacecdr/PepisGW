## PepisGW 2.2.2 · OTA cumulativa

Su alcune OpenStick UZ801 alimentate via USB, **Spegni** provocava un riavvio immediato. Ora il pulsante arresta Debian con `systemctl halt`. Per riaccendere la chiavetta dopo l’arresto, scollega e ricollega l’alimentazione. **Riavvia** continua a usare `systemctl reboot`.

Durante le prossime installazioni, anche se chiudi la finestra degli aggiornamenti, il pannello mostra un solo avviso OTA durante il riavvio dei servizi. I numeri di versione si aggiornano insieme. Il primo passaggio alla 2.2.2 usa ancora la pagina della versione di partenza.

Include tutte le funzioni e correzioni precedenti. Da **Sistema → Aggiornamenti** puoi passare direttamente alla 2.2.2. Se parti dalla 2.0, 2.1 o 2.2 e usi NTP, attendi prima la sincronizzazione dell’orologio.

## English

On some USB-powered UZ801 devices, **Shut down** caused an immediate restart. It now uses `systemctl halt`. Once the system has halted, disconnect and reconnect power to start it again. **Restart** is unchanged. Future updates keep version labels in sync and use one progress notification while services restart, even if you close the dialog. This cumulative update includes all previous fixes. If you use NTP on 2.0 through 2.2, wait for the clock to sync before updating.

---

## PepisGW 2.2.1 · OTA cumulativa

Corregge il falso avviso di aggiornamento interrotto quando la sincronizzazione NTP sposta in avanti l’orologio della chiavetta. Il pannello segue la riconnessione durante l’installazione e ricarica la nuova versione quando torna disponibile.

Include tutte le funzionalità della 2.2, compresi **Riavvia**, **Spegni**, il recupero della password web con `sudo pepisgw-passwd` e la gestione delle lingue della 2.1.

**Per aggiornare dalla 2.0, 2.1 o 2.2** apri **Sistema**, attendi che l’orologio sia sincronizzato se usi NTP, quindi scegli **Aggiornamenti → Controlla ora → Installa**. Mantieni alimentata la chiavetta. Il primo passaggio usa ancora il vecchio programma OTA. In caso di avviso inatteso, attendi il ritorno del pannello e verifica la versione installata prima di riprovare.

## English

Cumulative update including all 2.2 features. Fixes false interruption reports caused by clock synchronization and improves reconnection after the panel restarts. On older releases, wait for the clock to sync before starting the update. Keep the device powered and check the installed version before retrying.

---

## PepisGW 2.2 · Sostituita dalla 2.2.1

Puoi passare direttamente dalla 2.0 o dalla 2.1 alla 2.2. Apri **Sistema → Aggiornamenti → Controlla ora**, quindi **Installa**. Mantieni alimentata la chiavetta fino alla riconnessione.

- **Sistema** include **Riavvia** e **Spegni**, con conferma e blocco durante gli aggiornamenti o le operazioni in corso.
- Da terminale, `sudo pepisgw-passwd` reimposta la password web di `admin` e revoca le sessioni aperte. Le credenziali SSH e Wi-Fi restano invariate.
- Il pacchetto completo include le funzioni delle versioni precedenti, tra cui la selezione automatica e manuale di italiano e inglese introdotta nella 2.1.

## English

Upgrade directly from 2.0 or 2.1 using **System → Updates → Check now → Install**. Keep the device powered during installation. This cumulative update includes the bilingual UI, restart and shutdown controls, and terminal recovery of the web admin password with `sudo pepisgw-passwd`. Resetting the password invalidates existing web sessions.

---

## PepisGW 2.1 · Aggiornamento OTA

- Interfaccia in italiano e inglese, con rilevamento della lingua del browser.
- Selettore con il globo nella barra in alto, nella schermata di accesso e nel recupero USB. Scegli **Italiano**, **English** o **Rileva automaticamente**.
- Preferenza salvata nel browser per ciascun indirizzo del pannello. Conferma prima di ricaricare se ci sono modifiche da salvare.
- Date, orari, notifiche e messaggi dei servizi localizzati. I dati della rete e i log originali mantengono il proprio contenuto.

Dalla 2.0 apri **Sistema → Aggiornamenti → Controlla ora**, poi **Installa**. Mantieni alimentata la chiavetta fino alla riconnessione. Il pacchetto completo conserva le impostazioni del gateway USB.

## English

PepisGW now follows the browser’s preferred supported language. Use the globe on the dashboard, sign-in or USB recovery screen to switch between Italian, English and automatic detection. Preferences are stored per browser and panel address. Keep the device powered during the update.

---

## PepisGW 2.0

Prima release pubblica per OpenStick UZ801 con Debian 13 ARM64.

- Pacchetto Debian completo con migrazione dei profili esistenti e gateway USB inizialmente disattivato.
- Notifica giornaliera delle release stabili, controllo manuale e installazione su conferma. Verifica della firma Ed25519 e del digest SHA-256.
- Modalità Client e Hotspot, preferenze Wi-Fi e 4G, DHCP, BIND e prenotazioni per interfaccia.
- Backup cifrato, gestione admin, statistiche, diagnostica persistente e accesso Tailscale facoltativo.
- Container ARM64, zram, swap e archivi di rete. Fastfetch nei login interattivi.

Prima di aggiornare conserva una copia della configurazione. L’installazione riavvia i servizi di rete. La gestione via USB resta senza password e richiede un computer fidato.

[Installazione](https://github.com/spacecdr/PepisGW#installazione-via-ssh) · [FAQ](https://github.com/spacecdr/PepisGW/blob/main/FAQ.md)
