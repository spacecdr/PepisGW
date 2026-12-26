#!/bin/sh
# PepisGW installer for OpenStick Debian. A partial download cannot call main.
set -eu
fetch() {
    if command -v curl >/dev/null; then
        curl --proto '=https' --proto-redir '=https' -fsSL --retry 2 --max-time 120 "$1" -o "$2"
    else
        wget --https-only -q -T 40 -t 3 -O "$2" "$1"
    fi
}
main() {
    [ "$(id -u)" = 0 ] || { echo "Esegui come root, ad esempio con sudo sh." >&2; exit 1; }
    [ "$(dpkg --print-architecture)" = arm64 ] && [ "$(cut -d. -f1 /etc/debian_version)" = 13 ] || { echo 'Richiesto Debian 13 ARM64.'; exit 1; }
    for i in wlan0 usb0 usb1; do test -e "/sys/class/net/$i" || { echo "Interfaccia $i assente."; exit 1; };done
    test -d /run/systemd/system
    test "$(df -Pk / | awk 'END{print $4}')" -ge 393216 || { echo 'Spazio insufficiente.'; exit 1; }
    export DEBIAN_FRONTEND=noninteractive
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    chmod 755 "$tmp"
    cd "$tmp"
    cat >release.pub <<'PEMIS'
-----BEGIN PUBLIC KEY-----
MCowBQYDK2VwAyEAdJnlPSmVYTj7XGiv0AjCOSMrl84ibxIhtnnX1iVjXqc=
-----END PUBLIC KEY-----
PEMIS
    if ! command -v openssl >/dev/null || ! command -v curl >/dev/null;then
        apt-get update
        apt-get --no-install-recommends --no-remove -y install openssl ca-certificates curl
    fi
    url=https://github.com/spacecdr/PepisGW/releases/latest/download
    fetch "$url/pepisgw.sha256" pepisgw.sha256
    fetch "$url/pepisgw.sha256.sig" sig
    openssl pkeyutl -verify -pubin -inkey release.pub -rawin -in pepisgw.sha256 -sigfile sig
    test "$(wc -l <pepisgw.sha256)" = 1
    grep -Eq '^[0-9a-f]{64}  pepisgw_[1-9][0-9]*\.[0-9]+(\.[0-9]+)?_arm64\.deb$' pepisgw.sha256
    file=$(awk '{print $2}' pepisgw.sha256)
    v=$(echo "$file"|cut -d_ -f2)
    fetch "$url/$file" "$file"
    sha256sum -c pepisgw.sha256
    test "$(dpkg-deb -f "$file" Package)" = pepisgw
    test "$(dpkg-deb -f "$file" Version)" = "$v"
    test "$(dpkg-deb -f "$file" Architecture)" = arm64
    old=$(dpkg-query -W -f='${Version}' pepisgw 2>/dev/null || true)
    if [ -n "$old" ] && dpkg --compare-versions "$old" gt "$v"; then echo 'Versione più recente già installata.'; exit 0; fi
    if [ -z "$old" ];then
        apt-get update
        if [ ! -e /etc/docker/daemon.json ] && ! command -v dockerd >/dev/null;then
            install -d /etc/docker
            dpkg-deb -x "$file" bundle
            install -m644 bundle/usr/lib/pepisgw/docker-daemon.json /etc/docker/daemon.json
        fi
        if ! command -v named >/dev/null; then systemctl mask named.service; fi
    fi
    apt-get --no-install-recommends --no-remove -y install "./$file"
    install -d -m700 /var/cache/pepisgw
    install -m600 "$file" "/var/cache/pepisgw/$file"
    if ! command -v tailscale >/dev/null && [ "${PEPISGW_SKIP_TAILSCALE:-0}" != 1 ];then
        set +e
        (set -e
        repo=$tmp/ts
        mkdir "$repo"
        chmod 755 "$repo"
        curl -fsSL --max-time 40 https://pkgs.tailscale.com/stable/debian/trixie.noarmor.gpg >"$repo/tailscale.gpg"
        echo '3e03dacf222698c60b8e2f990b809ca1b3e104de127767864284e6c228f1fb39  '"$repo/tailscale.gpg" |sha256sum -c
        echo "deb [arch=arm64 signed-by=$repo/tailscale.gpg] https://pkgs.tailscale.com/stable/debian trixie main" >"$repo/tailscale.list"
        mkdir "$repo/lists"
        tsapt() {
            apt-get -o Dir::Etc::sourcelist="$repo/tailscale.list" -o Dir::Etc::sourceparts=- -o Dir::State::Lists="$repo/lists" "$@"
        }
        tsapt update
        tsapt --no-install-recommends --no-remove -y install tailscale
        )
        rc=$?
        set -e
        if [ "$rc" = 0 ]; then
            systemctl disable --now tailscaled.service
        else
            echo "Tailscale opzionale non installato. Consulta la FAQ." >&2
        fi
    fi
    echo "PepisGW $v · http://192.168.5.1/"
    if [ -f /var/lib/pepispanel/first-login ];then echo 'Credenziali iniziali disponibili con sudo cat /var/lib/pepispanel/first-login';fi
}
main "$@" </dev/null
