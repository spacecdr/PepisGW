# FAQ tecniche

[Progetto](README.md) · [Manuale](MANUALE.md) · [Release](https://github.com/spacecdr/PepisGW/releases/latest)

### Posso partire da Android?

Prima installa Debian 13 ARM64 per la tua specifica revisione hardware. PepisGW installa il pannello e i servizi sul sistema Debian già avviato. Verifica i requisiti direttamente sulla chiavetta.

```sh
dpkg --print-architecture
cat /etc/debian_version
ip -br address
nmcli device status
df -h /
```

La compatibilità è stata verificata su UZ801. Il programma richiede una radio Wi-Fi, il gadget USB e il kernel OpenStick con supporto per rete, nftables, zram e Docker. Su un dispositivo con configurazione preesistente usa una copia di sicurezza. La sola installazione di PepisGW non ripristina partizioni danneggiate.

<a id="pacchetto"></a>
### Come installo direttamente il file .deb?

Scarica da [Releases](https://github.com/spacecdr/PepisGW/releases/latest) il pacchetto ARM64, `pepisgw.sha256` e `pepisgw.sha256.sig`. Aggiungi nella stessa cartella la copia fidata di `release.pub`. Esempio per la versione 2.2.1, da root.

```sh
set -e
openssl pkeyutl -verify -pubin -inkey release.pub -rawin -in pepisgw.sha256 -sigfile pepisgw.sha256.sig
grep -Eq '^[0-9a-f]{64}  pepisgw_2\.2\.1_arm64\.deb$' pepisgw.sha256
sha256sum -c pepisgw.sha256
apt-get update
apt-get --no-install-recommends --no-remove install ./pepisgw_2.2.2_arm64.deb
install -d -m700 /var/cache/pepisgw
install -m600 pepisgw_2.2.2_arm64.deb /var/cache/pepisgw/
```

Usa il nome del pacchetto presente nel manifesto della tua versione. APT risolve le dipendenze Debian. Tailscale è opzionale e viene gestito separatamente dallo script di installazione. Per saltarlo usa `PEPISGW_SKIP_TAILSCALE=1 sh install.sh`. Prima di installare da remoto tieni a disposizione un collegamento USB. La riattivazione della rete può chiudere la sessione SSH.

### Posso saltare più release?

Sì, per le configurazioni supportate. L’installazione legge lo stato attuale e migra le impostazioni legacy. Per ogni nuova versione il pacchetto deve continuare a includere le migrazioni necessarie. Le versioni prive di OTA ricevono il primo aggiornamento via SSH. Per sapere cosa è installato usa `dpkg-query -W pepisgw`. Le vecchie installazioni da archivio possono non comparire in dpkg.

### Vedo «Aggiornamento interrotto». Come verifico il risultato?

Mantieni alimentata la chiavetta. Se l’aggiornamento parte da una versione tra 2.0 e 2.2, il primo allineamento dell’orologio può generare un falso allarme. Riapri il pannello via USB e controlla **Sistema → Aggiornamenti**. Se hai accesso SSH, verifica lo stato del servizio e del pacchetto.

```sh
systemctl show pepisgw-update -p ActiveState -p Result
dpkg-query -W pepisgw
sudo dpkg --audit
sudo journalctl -b -o short-monotonic -u pepisgw-update -u systemd-timesyncd -u pepispanel -n 80
```

Durante l’installazione il servizio può risultare `activating`. Aspetta che termini prima di riprovare. Un’installazione riuscita lascia il servizio inattivo con `Result=success`, il pannello operativo e la versione richiesta installata. Se la verifica fallisce, conserva il registro per la diagnosi.

Dalla 2.2.1 il calcolo del tempo trascorso usa un orologio monotono, indipendente dalle correzioni dell’ora di sistema. Per il primo aggiornamento dalle versioni precedenti, se usi NTP, attendi la conferma della sincronizzazione in **Sistema**.

### Quando viene interrogato GitHub? Cosa accade senza Internet?

Il timer usa le 11 locali con un ritardo casuale fino a 30 minuti. Il timer persistente recupera un controllo perso dopo l’avvio. Se il controllo fallisce, il pannello conserva l’ultimo dato disponibile e mostra l’errore. Riprova manualmente quando la rete torna disponibile. La notifica appare nel pannello aperto o al successivo accesso.

```sh
systemctl list-timers pepisgw-check.timer
sudo systemctl start pepisgw-check.service
journalctl -u pepisgw-check.service -u pepisgw-update.service -n 80 --no-pager
```

L’installazione è separata dal controllo. Il pannello confronta versione e digest prima di procedere. Se la verifica dei servizi fallisce, tenta di reinstallare il pacchetto precedente dalla cache. Questo tentativo richiede il vecchio file e una configurazione compatibile. Proteggi la cache e conserva un backup esterno. Dopo un’interruzione controlla `dpkg --audit` e i log prima di intervenire.

### Il computer ha perso Internet quando ho collegato la chiavetta. Cosa controllo?

Da [Recupero USB](http://192.168.5.1/recupero) disattiva il gateway e in **Rete locale → USB** verifica separatamente l’offerta DNS. Rinnova il lease del computer. Su macOS individua l’interfaccia corretta, qui indicata con `enX`.

```sh
networksetup -listnetworkserviceorder
route -n get default
ipconfig getpacket enX
scutil --renew enX
```

L’accesso USB resta diretto su `192.168.5.1`. La condivisione Internet usa routing e NAT IPv4. Il computer resta su una sottorete distinta. Se la LAN usa già 192.168.5.0/24 occorre risolvere la sovrapposizione prima di collegarla.

### Il Wi-Fi client e l’hotspot possono funzionare insieme?

La UZ801 usa una sola radio. In hotspot l’uscita Internet disponibile è il 4G. Puoi scegliere una rete salvata o inserire una nuova rete a mano prima del cambio. Una ricerca attiva dall’AP sospende brevemente l’hotspot e richiede conferma. Se l’associazione fallisce, il pannello tenta il ritorno alla rete precedente.

### Come distinguo DHCP, DNS e BIND?

Le opzioni DHCP indicano ai client chi interrogare. I forwarder indicano invece al resolver della chiavetta dove inoltrare le richieste esterne. Puoi verificare BIND via USB anche con gateway disattivato. Sostituisci il nome e l’IP di esempio con quelli registrati.

```sh
dig @192.168.5.1 openstick.lab SOA
dig @192.168.5.1 nas.openstick.lab A
dig @192.168.5.1 -x 192.168.4.20
journalctl -b -u pepisgw-dns -u NetworkManager
```

Le istanze dnsmasq di NetworkManager forniscono il DHCP. Il servizio DNS privato inoltra al resolver locale sulla porta 1053 quando richiesto. Le istanze generiche di dnsmasq e named possono entrare in conflitto con questa configurazione. Il programma le disabilita se presenti.

### Dove si trovano impostazioni, log e backup?

I dati risiedono in `/var/lib/pepispanel`. Il codice operativo è in `/opt/pepispanel` e il pacchetto installa i propri file in `/usr/lib/pepisgw`. Il backup cifrato comprende i profili Wi-Fi con le relative chiavi. Le credenziali di sistema, i segreti di Tailscale, i container e i dati dei dischi richiedono copie separate. Non condividere il contenuto della cartella dati.

```sh
systemctl --failed
journalctl --list-boots
journalctl -b -1 -p warning
sudo pepisgw-report --previous
swapon --show
```

### Posso usare una condivisione come disco Docker?

Per le cartelle dati puoi usare SSHFS, SMB o NFS. Per ospitare l’intero motore su archivio remoto serve il disco virtuale SSHFS. Il pannello verifica lo spazio per le immagini ARM64. Ferma i container e scollega il disco prima di cambiare collegamento. I file e le chiavi del server restano sotto la tua responsabilità. Vedi il [manuale](MANUALE.md) per i limiti di RAM e storage.

<a id="password-web"></a>
### Ho dimenticato la password di admin. Come la reimposto?

Dalla 2.2 accedi al terminale della chiavetta via SSH, con un account autorizzato a usare sudo, ed esegui

```sh
sudo pepisgw-passwd
```

Da root basta `pepisgw-passwd`. Se sudo chiede di autenticarti, usa la password del tuo utente Linux. Al prompt del comando inserisci due volte una nuova password web di 12–128 caratteri. Non occorre la vecchia password web. I caratteri rimangono nascosti. Se la conferma non coincide, la password precedente rimane valida.

Il comando sostituisce la credenziale web di `admin`, cancella l’eventuale voce admin dal promemoria iniziale e revoca le sessioni al successivo contatto con il pannello. Non richiede riavvio. Le credenziali Linux, SSH, Wi-Fi e Tailscale rimangono invariate. Via USB l’accesso diretto resta disponibile.

### Posso spegnere o riavviare la chiavetta da remoto?

In **Sistema** scegli **Riavvia** oppure **Spegni**. La conferma è obbligatoria. I servizi e i container si fermeranno. Se usi un disco di rete mantieni il server raggiungibile durante l’arresto. Per riaccendere un dispositivo spento devi poter scollegare e ripristinare l’alimentazione.

Dalla 2.2.2 **Spegni** esegue `systemctl halt` per arrestare Debian. La porta USB continua a fornire corrente. Su alcune UZ801 `systemctl poweroff` può causare un riavvio immediato. Il nome dell’unità `pepisgw-power@poweroff` resta invariato per compatibilità. Nel registro del servizio trovi il comando effettivo. **Riavvia** esegue `systemctl reboot`.

Il pannello rifiuta i comandi se è in corso un aggiornamento o un’altra operazione incompatibile. Per controllare le richieste recenti e quelle dell’avvio precedente puoi usare

```sh
sudo journalctl -b -u pepispanel -u pepisgw-power@reboot -u pepisgw-power@poweroff -n 40
sudo journalctl -b -1 -u pepispanel -u pepisgw-power@reboot -u pepisgw-power@poweroff -n 40
```

### Come proteggo il pannello?

Considera fidato solo un computer USB sotto il tuo controllo. Cambia la password admin e quella dell’hotspot, limita l’accesso Tailscale con le regole della tua rete e verifica l’impronta del certificato HTTPS da una sessione SSH fidata. Le porte dei container pubblicati hanno politiche di accesso proprie.

```sh
sudo openssl x509 -in /var/lib/pepispanel/panel.crt -noout -fingerprint -sha256
```
