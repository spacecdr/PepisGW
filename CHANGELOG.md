## PepisGW 2.0

Prima release pubblica per OpenStick UZ801 con Debian 13 ARM64.

- Pacchetto Debian completo con migrazione dei profili esistenti e gateway USB inizialmente disattivato.
- Notifica giornaliera delle release stabili, controllo manuale e installazione su conferma. Verifica della firma Ed25519 e del digest SHA-256.
- Modalità Client e Hotspot, preferenze Wi-Fi e 4G, DHCP, BIND e prenotazioni per interfaccia.
- Backup cifrato, gestione admin, statistiche, diagnostica persistente e accesso Tailscale facoltativo.
- Container ARM64, zram, swap e archivi di rete. Fastfetch nei login interattivi.

Prima di aggiornare conserva una copia della configurazione. L’installazione riavvia i servizi di rete. La gestione via USB resta senza password e richiede un computer fidato.

[Installazione](https://github.com/spacecdr/PepisGW#installazione-via-ssh) · [FAQ](https://github.com/spacecdr/PepisGW/blob/main/FAQ.md)
