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
