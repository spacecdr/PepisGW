#!/bin/sh
# Export the OTA implementations from trusted stable tags for offline tests.
set -eu
cd "$(dirname "$0")/.."
mkdir -p dist/clients
for tag in $(git tag --list 'v[0-9]*' | grep -E '^v[0-9]+\.[0-9]+(\.[0-9]+)?$'); do
    dest=dist/clients/$tag
    mkdir -p "$dest"
    git archive --format=tar -o "$dest/source.tar" "$tag" -- '*.py' release.pub
    tar -xf "$dest/source.tar" -C "$dest"
    rm "$dest/source.tar"
    test -s "$dest/ota.py"
    printf '%s\n' "$tag"
done
test -s dist/clients/v2.0/ota.py && test -s dist/clients/v2.1/ota.py
