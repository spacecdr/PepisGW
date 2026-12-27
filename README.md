# PepisGW

**La tua OpenStick UZ801 come router Wi-Fi e 4G, gestita dal browser.** PepisGW aggiunge a Debian un pannello per collegare la chiavetta a una rete, creare un hotspot, condividere Internet via USB e controllare cosa succede quando la connessione cade.

[Pagina del progetto](https://spacecdr.github.io/PepisGW/) · [Ultima release](https://github.com/spacecdr/PepisGW/releases/latest) · [Manuale](MANUALE.md) · [FAQ tecniche](FAQ.md) · [Creare una release](RELEASE.md)

![PepisGW su desktop in modalità client](docs/img/desktop.png)

## Installazione via SSH

Per **OpenStick UZ801 con Debian 13 ARM64 già installato**, NetworkManager, systemd, radio `wlan0`, interfacce gadget `usb0` e `usb1`. Serve Internet per i pacchetti mancanti. Il progetto presuppone che kernel, modem e rete USB siano funzionanti. L’installazione modifica rete, firewall, servizi DNS, Docker, swap e risparmio energetico della chiavetta. Usala su hardware dedicato. Conserva prima una copia della configurazione e tieni disponibile l’accesso USB.

Dalla shell **root della chiavetta** esegui uno dei seguenti comandi. Da un account con sudo usa `sudo sh` al posto di `sh`.

```sh
curl -fsSL https://raw.githubusercontent.com/spacecdr/PepisGW/main/install.sh | sh
```

```sh
wget -qO- https://raw.githubusercontent.com/spacecdr/PepisGW/main/install.sh | sh
```

Puoi anche scaricare e leggere [install.sh](install.sh) prima di eseguirlo. Il programma cerca l’ultima release stabile, controlla la firma del manifesto e il digest SHA-256 del pacchetto prima di passarlo ad APT. Il primo scaricamento dello script si affida a GitHub e HTTPS. Per una verifica indipendente conserva una copia fidata di [release.pub](release.pub) e segui la [procedura manuale](FAQ.md#pacchetto).

### Primo accesso

1. Collega il dispositivo via USB e apri [192.168.5.1](http://192.168.5.1/). **Chi accede alla rete USB ha accesso amministrativo senza login**, inclusi backup e gestione container. Usa un computer fidato. Il gateway USB parte spento.
2. Una nuova installazione genera credenziali distinte per `admin` e per l’eventuale nuovo hotspot. Leggile da root con `cat /var/lib/pepispanel/first-login`. Custodiscile, cambiale dal pannello e rimuovi il promemoria dopo aver verificato il nuovo accesso. I profili e le password esistenti vengono conservati.
3. Scegli **Client** o **Hotspot** nella Panoramica. Via Wi-Fi apri in HTTPS l’indirizzo indicato. Il certificato è autofirmato. Verifica l’identità della chiavetta prima dell’accesso. L’indirizzo iniziale dell’AP è normalmente `192.168.4.1`.

Se hai dimenticato la password web di `admin`, dalla 2.2 puoi reimpostarla via SSH con `sudo pepisgw-passwd`. Consulta la [procedura di recupero](FAQ.md#password-web).

## Lingua del pannello

Dalla versione 2.1 il pannello usa la prima lingua del browser disponibile tra italiano e inglese. Se nessuna corrisponde, usa l’inglese. Il pulsante con il globo **IT / EN** permette di scegliere la lingua o di tornare al rilevamento automatico anche prima di accedere e durante il recupero via USB. La scelta resta nel browser per ciascun indirizzo, anche senza Internet. Le impostazioni del dispositivo non cambiano.

## Cosa puoi gestire

| Area | Funzioni |
| --- | --- |
| Wi-Fi e Internet | Reti salvate o nascoste, hotspot WPA2, APN, priorità Wi-Fi o 4G, riserva automatica, gateway USB indipendente |
| Rete locale | DHCP, prenotazioni per MAC e interfaccia, DNS offerti ai client, BIND, forwarder, zone e record inversi |
| Monitoraggio | Grafici in tempo reale, storico, registro paginato, analisi degli avvii ed esportazione diagnostica |
| Strumenti | Ping, traceroute, interrogazioni DNS, test di velocità, inventario passivo e porte locali |
| Servizi | Tailscale facoltativo, container Docker ARM64, stima dello spazio, dischi SSHFS, SMB e NFS |
| Sistema | Backup cifrato, password admin, NTP, fuso orario, zram, swap, aggiornamenti OTA, riavvio e spegnimento |

<img src="docs/img/mobile.png" width="270" alt="Panoramica mobile in modalità hotspot"> <img src="docs/img/updates.png" width="520" alt="Controllo aggiornamenti dal pannello">

Le schermate utilizzano dati dimostrativi.

## Aggiornamenti senza tappe intermedie

Dalle versioni storiche, comprese quelle senza numero, usa lo stesso comando di installazione. Le release sono pacchetti completi. Ad esempio, passando direttamente dalla 2.0 alla 2.2.2 ottieni anche la gestione delle lingue della 2.1 e i comandi di sistema della 2.2. Se parti dalla 2.0, 2.1 o 2.2 e usi NTP, attendi la sincronizzazione dell’orologio prima di avviare l’aggiornamento. Il programma di configurazione migra le impostazioni precedenti e conserva la scelta del gateway USB se già configurata.

Dalla **2.0** il timer locale controlla GitHub ogni giorno. Una notifica nel pannello segnala le nuove versioni. Per controllare subito apri **Sistema → Aggiornamenti → Controlla ora**. L’installazione richiede conferma. Lascia alimentata la chiavetta fino alla verifica finale. La disponibilità degli aggiornamenti richiede Internet.

## Componenti inclusi

[DM Sans](web/dm-license.txt) · [Icone Lucide](web/icons-license.txt) · [fuse-nfs, sorgenti e licenza](vendor/fuse-nfs/). Il modem, il kernel e l’immagine Debian sono esterni al progetto.
