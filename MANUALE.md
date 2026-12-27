# PepisGW · Manuale operativo

[Pagina del progetto](https://spacecdr.github.io/PepisGW/) · [Installazione](README.md) · [FAQ](FAQ.md)

## Lingua

Premi il globo nella barra superiore, nella schermata di accesso o in **Recupero USB**. Scegli **Italiano**, **English** o **Rileva automaticamente**. Il pannello segue l’ordine delle lingue del browser, incluse le varianti regionali, e usa l’inglese se nessuna è supportata. Nella modalità automatica ricarica la pagina dopo aver modificato le lingue del browser.

Cambiare lingua ricarica la pagina. Salva prima le modifiche importanti. Il browser memorizza la scelta per ogni indirizzo del pannello. Via USB, Wi-Fi e Tailscale puoi quindi scegliere lingue diverse. La preferenza non viene esportata nel backup. I nomi delle reti, i valori dei record e il contenuto originale dei registri rimangono invariati.

## Panoramica

Il selettore **Client / Hotspot** mostra la modalità effettiva. Conferma il cambio per attivare l’altro profilo. La sezione indica da dove arriva il DHCP Wi-Fi e apre i lease nella scheda dedicata. L’indicazione del server DHCP in modalità hotspot verifica la presenza del processo dnsmasq della rete. Il DHCP USB rimane indipendente.

Il pulsante **Salva** nell’editor di zone, SOA, record, PTR e prenotazioni invia subito la modifica alla chiavetta. L’eliminazione richiede conferma. La notifica verde dura cinque secondi e attende l’esito del servizio. Un errore di validazione lascia aperto l’editor. Le opzioni generali DNS e DHCP mantengono il salvataggio di gruppo. Se hai modifiche generali in sospeso, prima salvale o annullale.

I menu personalizzati accettano frecce, Invio ed Esc. Negli elenchi con almeno dieci voci puoi cercare digitando nella casella di filtro. Conferme, messaggi di errore e notifiche sono integrati anche nella pagina di recupero.

### Sistema

**Cambia password** richiede la password attuale di `admin` e la nuova di 12–128 caratteri. Chiude le altre sessioni. L’accesso USB resta diretto. Le credenziali root e Wi-Fi restano separate.

Se hai dimenticato la password web di `admin`, accedi al terminale della chiavetta ed esegui `sudo pepisgw-passwd`. Inserisci la nuova password due volte. Il reset invalida anche la sessione corrente. Vedi la [procedura da terminale](FAQ.md#password-web).

**Riavvia** e **Spegni** richiedono conferma. Salva o annulla le modifiche in sospeso e attendi la fine di eventuali attività in corso. Il sistema arresta i servizi e i container. Mantieni alimentata la chiavetta durante l’operazione.

Dopo **Riavvia** il pannello prova a riconnettersi. Via Wi-Fi o Tailscale può essere necessario accedere nuovamente. Se il router ha assegnato un altro indirizzo, controllalo nel router o usa USB. Dopo **Spegni** la perdita del collegamento non prova che l’arresto sia terminato. Verifica lo stato del dispositivo prima di scollegarlo. Dalla 2.2.2 il sistema si arresta anche se la porta USB resta alimentata. Per riaccenderlo, scollega e ricollega la chiavetta.

**Backup e ripristino** scarica un file `.pepisgw` cifrato con AES-GCM e passphrase separata di 12–256 caratteri. Conserva la passphrase separatamente. La versione 1 del formato salva profili Wi-Fi personali e aperti, relative chiavi, modalità, hotspot, rete locale, prenotazioni DHCP, zone, PTR, BIND, APN, preferenze WAN e USB, NTP e fuso orario. Il pannello usa `python3-cryptography`, incluso nel pacchetto offline. Proteggi fisicamente la porta USB, che permette anche l’esportazione.

Per importare, seleziona il file, indica la passphrase e scegli **Verifica backup**. Controlla l’anteprima prima di confermare. Per impostazione iniziale la chiavetta conserva i propri interruttori del gateway e dell’offerta DNS USB. Gli indirizzi DNS distribuiti sono condivisi con l’hotspot quando l’offerta USB è attiva. Le reti salvate estranee al backup restano disponibili. L’accesso BIND dal client va autorizzato di nuovo se cambia il profilo. Un nuovo APN viene usato alla prossima connessione dati.

L’importazione verifica i dati e tenta di annullare le modifiche in caso di errore. Un cambio di rete può disconnettere il browser. Mantieni alimentata la chiavetta durante tutta l’operazione e usa USB in caso di difficoltà. Restano esclusi sistema operativo, credenziali admin e root, chiavi SSH e certificati, stato Tailscale, dischi, credenziali di rete dei volumi, container e dati Docker, statistiche e log.

Il test `python3 -B tests/settings.py` sulla chiavetta controlla la lettura delle impostazioni e verifica l’archivio cifrato. Usa credenziali e zone temporanee, con ripristino di un fuso orario e annullamento simulati.

## Internet e accesso remoto

La scelta in **Panoramica** e **Internet / WAN** è la stessa. In modalità client puoi preferire Wi-Fi o 4G, oppure imporre la linea già collegata. In hotspot il selettore è bloccato. Si usa il 4G se presente, altrimenti rimangono i servizi locali. La preferenza client rimane memorizzata. L’AP può quindi usare il piano dati anche se per il client hai scelto Solo Wi-Fi. Disattiva la connessione automatica in **Mobile** per interrompere il collegamento dati.

La configurazione iniziale preferisce il Wi-Fi. Se la linea manca, il servizio sceglie la riserva disponibile. Se la linea resta collegata, due verifiche HTTPS fallite e una verifica riuscita sulla riserva portano al cambio. Per il rientro si attendono due verifiche positive, con rientro anticipato se la riserva smette di funzionare. Una prima verifica ogni circa 25 s su Wi-Fi o 60 s su 4G prova 1.1.1.1 e, se necessario, 8.8.8.8 senza dipendere dal DNS. I controlli possono consumare dati. Un orologio errato, un filtro HTTPS o una rete con portale di accesso possono falsare l’esito. Le connessioni aperte possono interrompersi al cambio.

NetworkManager conserva le rotte delle reti locali. Il servizio pepisgw-wan usa regole IPv4 e IPv6 e la tabella 18560. Le connessioni dati devono fornire IPv4. L’eventuale IPv6 segue l’interfaccia attiva. Le richieste dei container e il traffico condiviso seguono la stessa uscita. Il gateway USB e i DNS DHCP restano indipendenti. Da [Recupero USB](http://192.168.5.1/recupero) si può riavviare il servizio WAN. Le notifiche di conferma si chiudono dopo cinque secondi. Errori e avvisi importanti restano chiudibili. I controlli non disponibili dipendono da modalità, operazioni in corso, presenza delle interfacce e risorse Docker.

### Tailscale facoltativo

Apri [Tailscale](http://192.168.5.1/#tailnet) da USB oppure usa il pannello Wi-Fi locale. Attiva il servizio su una connessione funzionante, scegli **Collega account**, poi **Autorizza su Tailscale**. Completa l’accesso dal browser sul sito ufficiale entro 150 secondi. Se la rete richiede approvazione, autorizza la macchina anche nella console di amministrazione. Il pannello mostra l’IPv4 assegnato. Non inviare il collegamento di autorizzazione ad altre persone.

Da un computer autorizzato sulla stessa rete, apri l’indirizzo HTTPS indicato, con certificato locale e login amministrativo. Per SSH usa root e una chiave autorizzata. Le regole Tailscale devono consentire TCP 443 e 22. Limita la visibilità ai tuoi dispositivi di gestione. Sono bloccati il transito verso altre reti e l’accesso alle altre porte in ingresso dalla VPN. Il servizio non importa DNS o rotte di sottorete e non pubblicizza un nodo di uscita. Il collegamento è IPv4. La gestione dell’associazione richiede USB o Wi-Fi locale. Spegnere il servizio conserva l’associazione. Scollegare l’account richiede una nuova autorizzazione. L’identità rimane su questa chiavetta e non viene inclusa nei pacchetti di aggiornamento.

### Indagare un blocco

1. Prima di riavviare, se possibile, annota l’ora, l’interfaccia e il sintomo. Prova il pannello da una seconda interfaccia. Apri **Registro → Analisi avvii** e salva il rapporto JSON.
2. Se il pannello è fermo, usa SSH ed esegui `pepisgw-report`. Il servizio indipendente registra variazioni ogni 10 s e un campione almeno ogni cinque minuti. Controlla in particolare lo stato del controller USB, i segnali di attività dei listener, WAN, servizi e riavvii, memoria, temperatura e disco.
3. Dopo un riavvio seleziona **Precedente** e **Vedi registro** oppure usa `pepisgw-report --previous`. Per esportare su un computer usa `ssh root@192.168.5.1 pepisgw-report --previous --json > rapporto.json`. Per altri avvii usa `pepisgw-report --list` e `pepisgw-report --boot ID`.
4. Incrocia l’orario del blocco con `journalctl -b -1 -k -e`, `journalctl -b -1 -u pepisgw-awake -u pepisgw-wan -u pepispanel -e` e gli eventuali file in `/sys/fs/pstore` o `/var/lib/systemd/pstore`. I rapporti evitano messaggi grezzi, chiavi e password. Prima di condividere un registro completo controllane il contenuto.

Il servizio pepisgw-history sincronizza i dati nella directory `/var/lib/pepisgw-history` con due file da circa 256 KiB per avvio e fino a otto avvii. Il journal persistente ha un limite configurato di 192 MiB e 256 MiB di riserva. La durata effettiva dipende dallo spazio e dalla frequenza degli eventi. Un blackout o un blocco completo del kernel può lasciare solo l’ultimo stato precedente. Una fine non osservata non identifica da sola la causa. Gli avvii precedenti all’installazione hanno soltanto i dati già presenti nel journal.

I test `sh tests/wan.sh`, `sh tests/remote.sh` e `sh tests/network.sh` richiedono root sulla chiavetta e usano reti isolate. Il test `python3 -B tests/awake.py` simula la sospensione. Un controller sospeso per quattro rilevamenti dopo un collegamento verificato riceve un tentativo di riconnessione. Il servizio evita cicli continui con un caricatore o un host sospeso.

## Rete locale e DNS

Le voci **Wi-Fi**, **Rete locale** e **DNS** restano accessibili sia in modalità client sia in modalità hotspot. Su telefono apri **Altro → DNS**. Per la parte radio usa **Wi-Fi**. Il passaggio di modalità non unisce le due sottoreti.

| Funzione | USB | Hotspot | Wi-Fi client |
| --- | --- | --- | --- |
| Gestione | HTTP su 192.168.5.1 senza password | HTTPS con login | HTTPS con login |
| DHCP della chiavetta | Attivo sul collegamento USB | Attivo quando trasmette l’AP | Nessuna offerta DHCP |
| Gateway annunciato | Selettore indipendente | IP dell’hotspot | Gestito dalla rete esistente |
| DNS annunciati | Selettore indipendente | Automatici o personalizzati | Gestiti dalla rete esistente |
| BIND locale quando abilitato | 192.168.5.1 | IP dell’hotspot | Solo sul profilo autorizzato |

In **Rete locale → Hotspot** configura l’IPv4 e l’intervallo DHCP dell’AP. La rete predefinita è 192.168.4.0/24. In **USB** puoi attivare separatamente il gateway e la distribuzione dei DNS ai computer collegati. Le modifiche alle opzioni DHCP vengono ricevute al rinnovo del lease. Un DNS distribuito può influenzare il computer anche con gateway disattivato. Per la gestione senza interferenze lascia entrambi spenti.

In **Lease** puoi prenotare un indirizzo per MAC e interfaccia anche partendo dai lease attivi. Scegli un indirizzo libero nella sottorete indicata. I nomi sono condivisi fra le reti e devono essere univoci. In **DNS client** puoi offrire gli stessi due indirizzi esterni sulle reti abilitate. Lasciando i campi vuoti ciascun client riceve il router della propria rete. I resolver esterni possono ignorare le zone locali.

In **DNS → Servizio** puoi usare l’inoltro automatico della connessione, scegliere DNS a monte manuali o attivare BIND 9. I forwarder iniziali di BIND sono 8.8.8.8 e 8.8.4.4. Il profilo Wi-Fi client deve essere attivo quando lo autorizzi. La pubblicazione è limitata a quel profilo NetworkManager e alla sua sottorete IPv4. Autorizzalo solo su una rete fidata, poiché diventeranno consultabili anche i nomi dei dispositivi interni. Le richieste dirette a 192.168.5.1 funzionano indipendentemente dai due selettori USB.

La zona iniziale è `openstick.lab`. Puoi creare altre zone, modificare SOA, NS e record, scegliere il dominio del DHCP e gestire le risoluzioni inverse. Il seriale è automatico. I nomi DHCP vengono aggiornati dai file dei lease in uso. Le prenotazioni rimangono risolvibili anche senza lease attivo. Un PTR manuale prevale su un collegamento ad A o AAAA, che a sua volta prevale sul nome DHCP. La zona inversa è generata per /24 IPv4 e /64 IPv6.

Con BIND abilitato verifica dal Mac usando `dig @192.168.5.1 openstick.lab SOA`. Per la risoluzione inversa usa `dig @192.168.5.1 -x INDIRIZZO`. Il servizio `pepisgw-dns` avvia il resolver solo sulle interfacce idonee. Il servizio Debian generico `named.service` resta inattivo. La configurazione è in `/var/lib/pepispanel/hotspot.json`. Le modifiche passano da `named-checkconf` e dalla verifica del SOA sulle reti attive.

### Recupero

Apri [Recupero USB](http://192.168.5.1/recupero) da un computer collegato via USB per disattivare il gateway, riavviare il servizio DNS o richiedere l’arresto del motore Docker di rete. La pagina funziona senza caricare la panoramica. Richiede che il servizio web e il collegamento USB siano operativi. Prima di cambiare rete ferma i container con porte pubblicate e scollega gli archivi di rete. Se cambia l’IP di pubblicazione occorre ricreare l’istanza per usare il nuovo indirizzo.

Il test `sh tests/network.sh` si esegue dalla cartella estratta come root sulla UZ801. Usa interfacce e namespace temporanei per provare le quattro combinazioni di gateway e DNS USB, le prenotazioni, l’aggiornamento delle zone e il cambio di profilo simulato.

### Alimentazione e recupero USB

Il kernel di questa UZ801 esclude suspend e ibernazione. I target di sospensione sono mascherati. `pepisgw-awake.service` impedisce la sospensione automatica dove il driver la supporta, disabilita cpu-sleep-0 e applica il profilo Wi-Fi senza risparmio energetico. Rimangono attivi attesa delle interruzioni WFI e meccanismi termici. Consumo e temperatura possono aumentare.

Se il collegamento USB configurato smette di ricevere dati, il servizio verifica l’host DHCP noto con ARP. Dopo tre mancate risposte consecutive e solo su una connessione già verificata, reinizializza il controller USB. Fra i tentativi l’attesa sale da uno a dieci minuti. Un computer spento o sospeso può comunque togliere alimentazione o fermare la propria porta. La chiavetta non può impedirlo. Il controllo si applica al peer DHCP riconosciuto della porta USB, non a host con IP statico. Per verificare usa `journalctl -u pepisgw-awake`.

### Memoria e spazio Docker

`pepisgw-swap.service` attiva prima zram LZ4 da 192 MiB con priorità 150 e poi il file di riserva da 256 MiB in `/var/lib/pepisgw-swap/reserve` con priorità 10. Lo spazio di swap non equivale a RAM fisica e lo swap su flash può rallentare la chiavetta e aumentare le scritture. Verifica con `swapon --show` e `zramctl`.

**Container → Immagini → Verifica spazio** legge il manifesto ARM64 su Docker Hub. Il controllo stima la capacità necessaria con quattro volte la dimensione compressa, il layer più grande, 32 MiB di lavoro e una riserva di 512 MiB in locale o 128 MiB in rete. Tutti i layer vengono conteggiati anche se già presenti. L’estrazione reale può variare. Prima del download vengono ricontrollati spazio e identificatore del manifesto. Il pannello blocca le immagini senza metadati verificabili o oltre la stima disponibile.

### Dischi di rete per i container

Apri **Container → Dischi → Aggiungi disco**. Dai un nome al profilo e seleziona il protocollo. I dischi si collegano su richiesta. Dopo il riavvio premi **Collega** prima di riavviare i container. Le password eventualmente inserite sono conservate in chiaro nei profili privati accessibili solo a root sotto `/var/lib/pepispanel/volumes`. Preferisci la chiave SSH e account dedicati con permessi limitati.

- **SSHFS** richiede SFTP e una chiave host Ed25519. Verifica l’impronta tramite un canale indipendente. Per usare l’accesso senza password aggiungi la chiave pubblica mostrata al file authorized_keys dell’utente sul server.
- **Samba** usa SMB 3 con cifratura e richiede il nome della condivisione, per esempio Documenti.
- **NFS** usa un export accessibile dalla chiavetta con UID e GID 65534. Usalo solo su rete fidata. Il kernel non ha il client NFS. Il pacchetto contiene [fuse-nfs](https://github.com/sahlberg/fuse-nfs/tree/6889a5b5a552521a0ba0b955950b635924ba3c29) compilato per ARM64 con libnfs e libfuse2. In `vendor/fuse-nfs` sono presenti licenza, sorgenti e istruzioni di compilazione.

Per ospitare l'intero sistema Docker in rete scegli **SSHFS → Sistema Docker** e una dimensione. Usa una cartella privata, scrivibile, dedicata e fidata. Il server ospita un file ext4 a crescita dinamica. Un secondo motore Docker e un containerd dedicato usano quel file per immagini, filesystem scrivibili, log e volumi. La scelta in **Destinazione Docker** determina dove scaricare e creare le nuove istanze. La destinazione interna rimane disponibile indipendentemente dal server. Si può collegare un solo archivio di sistema alla volta. Se la connessione cade, le operazioni possono bloccarsi e il disco virtuale può danneggiarsi. Evita di montarlo contemporaneamente su altre macchine. Il profilo inizializzato è conservato per permettere la riapertura dello stesso disco. SMB 3 e NFS sono disponibili per le cartelle dati. Il kernel della UZ801 ha registrato un errore CIFS sotto carico durante una prova di sistema su SMB.

Con destinazione interna, in **Container → Crea** scegli un disco collegato e la directory dei dati, per esempio `/data`. Più container possono condividere il disco. Per scrivere devi autorizzare il profilo e la singola istanza. Se il disco è assente, l’avvio dal pannello viene bloccato. Ferma i container prima di scollegare il disco. Per rimuovere un profilo elimina prima i container associati. I file remoti sono conservati. I container esistenti richiedono la ricreazione per cambiare montaggi. Immagini e filesystem Docker rimangono locali. Un server non raggiungibile durante l’uso può bloccare le operazioni della singola applicazione.

## Monitoraggio e strumenti

Su schermi stretti apri **Altro** nella barra in basso. Via Wi-Fi le nuove sezioni usano la sessione amministrativa HTTPS. Chi ha accesso fisico alla rete USB accede anche a log e container senza password.

- **Statistiche** aggiorna i grafici di ogni interfaccia ogni due secondi. Seleziona un riquadro per vedere indirizzi, gateway, MAC, MTU, byte, pacchetti, errori e scarti. Usa + e − per lo zoom, le frecce per il periodo e **Ora** per tornare alla diretta. Il servizio registra i campioni anche con browser chiuso. Gli ultimi dieci minuti sono in RAM, le medie al minuto in `/var/lib/pepispanel/traffic.sqlite` per sette giorni. Il riavvio azzera i campioni in RAM. I totali del kernel ripartono quando l’interfaccia viene ricreata. Il traffico di gestione è incluso.
- **Registro** legge il journal di sistema disponibile, inclusi gli avvii precedenti conservati. La prima pagina si aggiorna ogni cinque secondi e il numero di eventi dipende dall’altezza disponibile. Le frecce sfogliano le pagine e sospendono gli aggiornamenti. Seleziona un evento per aprirne il dettaglio. Gravità e ricerca di testo si applicano al journal conservato. L’esportazione riguarda la pagina corrente. I messaggi lunghi vengono abbreviati e alcuni campi sensibili oscurati. Verifica gli estratti prima di condividerli.
- **Diagnostica** include ping e traceroute IPv4 su singola destinazione, DNS con server IPv4 opzionale e record A, AAAA, CNAME, MX, NS, TXT, PTR, SRV, SOA, CAA e HTTPS. Il test di velocità usa richieste HTTPS a Cloudflare da 1,25, 6,25 o 25 MB totali più traffico di protocollo. Misura il percorso dalla chiavetta e può usare il piano dati. L’inventario legge le tabelle dei vicini, le assegnazioni DHCP e le porte locali. I filtri accettano interfaccia e rete in formato CIDR o maschera estesa. Non vengono interrogate porte di altri host.
- **Container** gestisce Docker direttamente attraverso PepisGW. Scarica un’immagine ARM64 fidata da Docker Hub, scegli un nome e una quantità di RAM, quindi premi **Crea e avvia**. Sono disponibili log, arresto, avvio, riavvio e rimozione dei container creati da PepisGW. Le porte restano chiuse per impostazione iniziale. Per pubblicare un servizio TCP indica la porta Wi-Fi e quella interna. Un servizio pubblicato ha bisogno di protezioni proprie e va ricreato se cambia l’indirizzo Wi-Fi. Il motore usa il socket locale. Il pannello consente il montaggio dei soli dischi di rete configurati e non espone la console Docker. La rimozione di un’immagine non è forzata.

Su una UZ801 con 317 MiB di RAM conviene partire da un solo container da 32 MiB. Il limite configurabile va da 16 a 96 MiB di RAM per container, con altrettanta swap aggiuntiva per i nuovi container e un massimo di 64 processi, 0,75 CPU e avvio manuale. Un’immagine può occupare molto più spazio dopo l’estrazione. La stima conserva 512 MiB liberi sull’archivio interno o 128 MiB su quello di rete. I log Docker ruotano su due file da 1 MB per container nelle installazioni nuove.

## Utilizzo

Accedi come `admin` tramite HTTPS all’indirizzo della chiavetta sulla rete Wi-Fi. Il certificato è autofirmato.

In **Wi-Fi → Rete client** premi **Cerca reti**, scegli il Wi-Fi, inserisci la password e premi **Connetti**. Il menu mostra anche le reti salvate. Per riusare la password di una rete salvata lascia il campo vuoto. Puoi scegliere **Inserisci il nome manualmente…** e indicare se la rete è nascosta. Se la chiavetta riceve un nuovo IP, leggilo via USB o cerca `openstick` nella tabella DHCP del router.

In **Wi-Fi** salva prima le eventuali modifiche all’hotspot. Attiva **Usa come access point** e conferma per cambiare modalità. Collegati alla rete indicata nel pannello e apri <https://192.168.4.1/>. Per tornare alla rete salvata disattiva lo stesso interruttore. Puoi anche inserire una nuova rete a mano e premere **Connetti**.

### Configurazione dall’hotspot senza USB

Prima di passare da client ad AP, la chiavetta cerca le reti visibili. Su **Wi-Fi → Rete client** puoi subito selezionare una rete rilevata o salvata. Usa **Inserisci una nuova rete a mano** se conosci il nome. L’hotspot rimane attivo mentre compili il modulo.

Per aggiornare l’elenco, premi **Cerca reti** e conferma la pausa. La radio della UZ801 non esegue scansioni mentre trasmette l’hotspot. La chiavetta esegue la ricerca in autonomia, riattiva l’AP e verifica che abbia indirizzo e servizio DHCP. Se il telefono cambia rete, ricollegalo all’hotspot e riapri la sezione Wi-Fi. Il browser riprova automaticamente. I risultati restano disponibili in memoria per 15 minuti o fino al riavvio del servizio. Le password non fanno parte dei risultati.

Dopo **Connetti → Applica** l’hotspot si spegne. Collegati alla rete di destinazione e cerca il nome della chiavetta tra i dispositivi del router per conoscere il nuovo indirizzo. Se il tentativo fallisce il pannello prova a ripristinare l’hotspot.

Al primo utilizzo lo switch apre la configurazione della rete client. Prima di confermare la connessione, scegli la rete e inserisci la password. La chiavetta mantiene l’hotspot attivo fino alla conferma, salvo la breve interruzione necessaria per la scansione.

Il pannello prova una nuova rete con un profilo temporaneo di NetworkManager e controlla che la chiavetta riceva un indirizzo IPv4 prima di salvare il profilo per l’avvio automatico. Se il tentativo fallisce, prova a riattivare il profilo precedente. Una connessione locale può funzionare anche senza accesso a Internet.

### Internet via USB

In **Panoramica → Internet via USB → Gateway USB** scegli il comportamento della chiavetta per tutti i computer collegati. Dopo aver confermato, rinnova il DHCP sul computer o ricollega la chiavetta. La scelta resta salvata dopo il riavvio. La gestione USB senza login rimane su <http://192.168.5.1/> in entrambi i casi.

- **Spento**. Il DHCP assegna un IP locale senza router. La distribuzione dei DNS dipende dal proprio selettore. Il blocco dell’inoltro USB è immediato. Se il computer conserva una vecchia rotta USB, rinnovare il DHCP la rimuove.
- **Acceso**. La chiavetta offre il gateway. Per distribuire anche i DNS attiva il relativo selettore in Rete locale → USB. Il NAT IPv4 di NetworkManager segue la rotta predefinita della chiavetta, per esempio il Wi-Fi client o il 4G. Il computer può scegliere la chiavetta come gateway anche in assenza di Internet. In modalità AP serve la connessione dati per navigare.


### Stato delle impostazioni USB

Il servizio `pepispanel-usb@restore` applica la scelta prima di NetworkManager. Il file `/etc/NetworkManager/pepispanel-usb.options` contiene le opzioni DHCP con tag per interfaccia. Le prenotazioni sono generate in `/etc/NetworkManager/dnsmasq-shared.d/.pepisgw-hosts`. L’aggiornamento da versioni precedenti migra le opzioni locali e riattiva una volta i profili condivisi in uso quando cambia il file di configurazione di dnsmasq.

## Aggiornamenti OTA

In **Sistema → Aggiornamenti** confronta la versione installata con l’ultima stabile. Il controllo automatico giornaliero e **Controlla ora** richiedono accesso a GitHub. Se una nuova versione è disponibile, una notifica apre la finestra degli aggiornamenti. L’installazione parte solo dopo conferma. Salva prima le modifiche in sospeso ed esporta una copia cifrata della configurazione.

Il dispositivo verifica la firma del manifesto, scarica il pacchetto completo e ne verifica integrità, architettura e versione. Durante il riavvio dei servizi il browser può perdere il collegamento. Lascia alimentata la chiavetta. Ricontrolla la versione dal pannello USB e consulta la [FAQ](FAQ.md) se il controllo fallisce.

Per le installazioni antecedenti alla 2.0 usa una volta il [comando SSH](README.md#installazione-via-ssh) per arrivare direttamente all’ultima versione.

## Configurazione

- Servizio `pepispanel.service` in `/etc/systemd/system`, codice in `/opt/pepispanel`. Richiede Python 3, `python3-dbus`, OpenSSL, NetworkManager, ModemManager e systemd.
- In `/var/lib/pepispanel` il file `client` contiene l’UUID del profilo Wi-Fi esistente, `client-ip` l’ultimo indirizzo noto, `admin` il verificatore della password. Su UZ801 i primi due file vengono creati dopo la prima connessione client. La chiave privata e il certificato rimangono sulla chiavetta.
- Il profilo NetworkManager `hotspot` usa la banda a 2,4 GHz, WPA2-PSK con CCMP e PMF disattivato per compatibilità con il driver. Con PMF predefinito il driver ha rifiutato l’avvio dell’AP. Il profilo client rimane indipendente.
- Su UZ801 il kernel 6.6.0-msm8916 ha registrato un errore in `wcn36xx_stop` durante il passaggio diretto da AP a client. In `/etc/NetworkManager/conf.d/90-pepispanel-wlan0.conf` è configurato `wifi.scan-rand-mac-address=no` per la sola `wlan0`. La radio usa il proprio MAC durante la ricerca delle reti. Il pannello arresta l’AP, richiede una scansione e attende che wpa_supplicant la termini prima di avviare il profilo client. Per controllare i passaggi usa `journalctl -b -u pepispanel -u NetworkManager -u wpa_supplicant` e `journalctl -k -b`.
- NetworkManager gestisce DHCP, DNS e NAT con `ipv4.method shared`. L’istanza indipendente `dnsmasq.service` è disabilitata per evitare conflitti sulla porta 53.
- Per usare Internet con l’AP occorrono una SIM attiva, copertura e l’APN dell’operatore configurato nella sezione **Mobile**. I dati mobili usano il profilo `lte`.
