#!/bin/sh
set -eu
cd /usr/lib/pepisgw
umask 022
install -d /etc/NetworkManager/dnsmasq-shared.d /opt/pepispanel /etc/docker
install -d -m700 /var/lib/pepispanel /var/cache/pepisgw
if [ ! -e /etc/docker/daemon.json ]; then
    install -m644 docker-daemon.json /etc/docker/
fi
# NetworkManager owns per-interface dnsmasq. Our resolver runs a private named on port 1053.
for service in dnsmasq.service named.service; do
    if systemctl is-enabled --quiet "$service" || systemctl is-active --quiet "$service"; then
        systemctl disable --now "$service" || true
        systemctl reset-failed "$service" 2>/dev/null || true
    fi
done
systemctl is-active --quiet docker.service || systemctl enable --now docker.service
fresh=no
if [ ! -f /etc/NetworkManager/dnsmasq-shared.d/pepispanel-usb.conf ]; then
    fresh=yes
    python3 -B usb_gateway.py off
    install -m644 pepispanel-usb.conf /etc/NetworkManager/dnsmasq-shared.d/
fi
python3 -B bootstrap.py
install -m644 fastfetch.sh /etc/profile.d/90-pepisgw-fastfetch.sh
first=$fresh
reload_dhcp=$fresh
if ! cmp -s pepispanel-usb.conf /etc/NetworkManager/dnsmasq-shared.d/pepispanel-usb.conf; then reload_dhcp=yes; fi
python3 -B -c "import server,monitor,device;print(device.VERSION, len(monitor.links()))"
systemctl is-active docker
command -v nft
prev=$(mktemp -d /opt/pepisgw-prev.XXXXXX)
cp -a /opt/pepispanel/. "$prev/"
echo "Codice precedente in $prev"
cp -R web /opt/pepispanel/
install -m644 docker-daemon.json swap.sh /opt/pepispanel/
install -m755 vendor/fuse-nfs/fuse-nfs /opt/pepispanel/fuse-nfs
install -m644 ./*.py ./*.service 90-pepispanel-wlan0.conf pepispanel-usb.conf /opt/pepispanel/
install -m644 ./*.service ./*.timer /etc/systemd/system/
install -m644 release.pub /opt/pepispanel/
install -m644 90-pepispanel-wlan0.conf /etc/NetworkManager/conf.d/
sh ./install-awake.sh
sh ./install-support.sh
systemctl enable --now pepisgw-swap.service
systemctl daemon-reload
python3 -B /opt/pepispanel/migrate_lan.py
systemctl enable pepispanel-usb@restore.service pepispanel.service
if [ "$first" = yes ]; then
    systemctl start pepispanel-usb@off.service
else
    systemctl start pepispanel-usb@restore.service
fi
install -m644 pepispanel-usb.conf /etc/NetworkManager/dnsmasq-shared.d/
dnsmasq --test --conf-file=/dev/null --conf-dir=/etc/NetworkManager/dnsmasq-shared.d
systemctl enable pepisgw-dns.service pepisgw-wan.service
systemctl enable --now pepisgw-check.timer
systemctl restart pepisgw-wan.service
systemctl is-active pepisgw-wan.service
systemctl restart pepisgw-dns.service pepispanel
version=$(python3 -B -c 'import device; print(device.VERSION)')
for i in $(seq 1 45);do
    [ "$(cat /run/pepisgw-panel/ready 2>/dev/null || true)" = "$version" ] && break
    sleep 1
done
systemctl is-active pepispanel
test "$(cat /run/pepisgw-panel/ready)" = "$version"
echo "Gateway USB $(cat /run/pepispanel-usb.state)"
if [ "$reload_dhcp" = yes ]; then
    for port in usb0 usb1 wlan0; do
        if [ -e "/run/nm-dnsmasq-$port.pid" ]; then
            uuid=$(nmcli -g GENERAL.CON-UUID device show "$port")
            test -n "$uuid"
            echo "Ricarico $port tra 5 secondi. Il collegamento potrebbe interrompersi brevemente."
            systemd-run --collect --on-active=5s /usr/bin/nmcli -w 30 con up uuid "$uuid" ifname "$port"
        fi
    done
fi

if [ "$first" = yes ] && ! nmcli -g GENERAL.CON-UUID device show wlan0 |grep -q '^[a-f0-9]'; then
    nmcli -w 40 con up hotspot ifname wlan0
fi
echo "PepisGW $version pronto. Accesso USB su http://192.168.5.1/"
