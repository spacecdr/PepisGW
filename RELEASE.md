# Pubblicare una nuova versione

Queste operazioni sono per chi mantiene il progetto. Il ramo principale contiene il programma di installazione. I dispositivi installano le release stabili firmate.

1. Aggiorna `VERSION` in `device.py` con un valore crescente come `2.1` o `2.1.1`. Conserva tutte le migrazioni necessarie in `bootstrap.py`, `migrate_lan.py` e `packaging/configure.sh`. L’aggiornamento deve partire direttamente dalla versione più vecchia supportata.
2. Controlla il funzionamento su Debian 13 ARM64, sia da profili legacy sia da installazione nuova. Esegui `tests/awake.py`, `tests/settings.py` e i test di rete isolati `tests/network.sh`, `tests/wan.sh`, `tests/remote.sh`. Questi ultimi richiedono root e il kernel OpenStick.
   Per le lingue esegui anche `node tests/languages.cjs` con Chrome e playwright-core sul computer di sviluppo. Il test usa risposte simulate, senza accedere alla chiavetta.

3. Costruisci il pacchetto con `sh packaging/build.sh` su Linux con dpkg-deb. La directory `vendor/fuse-nfs` contiene binario ARM64, sorgenti e istruzioni di compilazione.
4. Su una postazione fidata indica con `PEPISGW_KEY` il percorso assoluto della chiave privata Ed25519 corrispondente a `release.pub`. Esegui `sh packaging/sign.sh`. Non inserire mai la chiave privata nel repository o nel pacchetto.
5. Ogni OTA deve contenere il sistema PepisGW completo, le funzionalità precedenti e tutte le migrazioni necessarie per arrivare direttamente alla versione finale. Aggiorna i tag locali con `git fetch --tags` e usa `sh packaging/clients.sh` nel clone fidato per raccogliere i client OTA storici. Copia `dist/clients/`, il pacchetto firmato e i due file del manifesto in `dist/` nel progetto di prova su Debian ARM64. Esegui `python3 -B tests/ota.py`, `python3 -B tests/ota_clock.py` e `python3 -B tests/cumulative.py`. Verifica anche `node tests/ota_browser.cjs` sul computer di sviluppo. Il test `cumulative.py` controlla il contenuto del pacchetto e simula l’aggiornamento diretto con ciascun client storico e APT. Estendi i controlli quando aggiungi nuove funzionalità. Correggi le regressioni prima di pubblicare. Per i comandi di sistema esegui anche `python3 -B tests/power_actions.py`, `python3 -B tests/password_cli.py` e `sh tests/remote.sh` con autorizzazioni root. Usano comandi di alimentazione simulati e credenziali temporanee. Verifica anche l’installazione del pacchetto su un’unità di prova. Verifica su hardware il riavvio del servizio e il ritorno della pagina aggiornata. Prova anche un avvio a freddo, una correzione NTP superiore a 30 minuti in ambiente isolato e il ripristino dopo perdita di connessione. Distingui nel rapporto prove simulate e aggiornamenti reali. Salva il commit e invialo al ramo principale.
6. Salva le sole note della versione corrente in `dist/release.md`. Crea una release stabile dal commit verificato. Il nome del tag include il prefisso `v`. Non modificare i file di una versione pubblicata.

```sh
v=$(sed -n "s/^VERSION = '\([^']*\)'/\1/p" device.py)
gh release create "v$v" --target "$(git rev-parse HEAD)" --title "PepisGW $v" \
  --notes-file dist/release.md "dist/pepisgw_${v}_arm64.deb" dist/pepisgw.sha256 dist/pepisgw.sha256.sig
```

7. Esegui il controllo manuale dal pannello e verifica che la pagina del progetto e l’installer puntino alla nuova release. Il formato del manifesto prevede una sola riga SHA-256 con due spazi prima del nome del pacchetto. Il limite corrente di download OTA è di 16 MiB. Le dipendenze vengono risolte da APT.
