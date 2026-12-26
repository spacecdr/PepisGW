#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
: "${PEPISGW_KEY:?Imposta PEPISGW_KEY sul percorso della chiave privata di rilascio}"
version=$(sed -n "s/^VERSION = '\([^']*\)'/\1/p" device.py)
cd dist
name="pepisgw_${version}_arm64.deb"
test -s "$name"
openssl pkey -in "$PEPISGW_KEY" -pubout |cmp - ../release.pub
digest=$(openssl dgst -sha256 -r "$name" |awk '{print $1}')
printf '%s  %s\n' "$digest" "$name" > pepisgw.sha256
openssl pkeyutl -sign -inkey "$PEPISGW_KEY" -rawin -in pepisgw.sha256 -out pepisgw.sha256.sig
openssl pkeyutl -verify -pubin -inkey ../release.pub -rawin -in pepisgw.sha256 -sigfile pepisgw.sha256.sig
