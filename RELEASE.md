# Pubblicare una nuova versione

Queste operazioni sono per chi mantiene il progetto. Il ramo principale contiene il programma di installazione. I dispositivi installano le release stabili firmate.

1. Aggiorna `VERSION` in `device.py` con un valore crescente come `2.1` o `2.1.1`. Conserva tutte le migrazioni necessarie in `bootstrap.py`, `migrate_lan.py` e `packaging/configure.sh`. L’aggiornamento deve partire direttamente dalla versione più vecchia supportata.
2. Controlla il funzionamento su Debian 13 ARM64, sia da profili legacy sia da installazione nuova. Esegui `tests/awake.py`, `tests/settings.py` e i test di rete isolati `tests/network.sh`, `tests/wan.sh`, `tests/remote.sh`. Questi ultimi richiedono root e il kernel OpenStick.
   Per le lingue esegui anche `node tests/languages.cjs` con Chrome e playwright-core sul computer di sviluppo. Il test usa risposte simulate, senza accedere alla chiavetta.

3. Costruisci il pacchetto con `sh packaging/build.sh` su Linux con dpkg-deb. La directory `vendor/fuse-nfs` contiene binario ARM64, sorgenti e istruzioni di compilazione.
4. Su una postazione fidata indica con `PEPISGW_KEY` il percorso assoluto della chiave privata Ed25519 corrispondente a `release.pub`. Esegui `sh packaging/sign.sh`. Non inserire mai la chiave privata nel repository o nel pacchetto.
5. Con gli artefatti firmati in `dist/`, esegui `python3 -B tests/ota.py` sulla piattaforma supportata. Verifica anche l’installazione del pacchetto su un’unità di prova. Salva il commit e invialo al ramo principale.
6. Salva le sole note della versione corrente in `dist/release.md`. Crea una release stabile dal commit verificato. Il nome del tag include il prefisso `v`. Non modificare i file di una versione pubblicata.

```sh
v=$(sed -n "s/^VERSION = '\([^']*\)'/\1/p" device.py)
gh release create "v$v" --target "$(git rev-parse HEAD)" --title "PepisGW $v" \
  --notes-file dist/release.md "dist/pepisgw_${v}_arm64.deb" dist/pepisgw.sha256 dist/pepisgw.sha256.sig
```

7. Esegui il controllo manuale dal pannello e verifica che la pagina del progetto e l’installer puntino alla nuova release. Il formato del manifesto prevede una sola riga SHA-256 con due spazi prima del nome del pacchetto. Il limite corrente di download OTA è di 16 MiB. Le dipendenze vengono risolte da APT.
