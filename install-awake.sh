#!/bin/sh
set -eu
cd "$(dirname "$0")"
install -m 644 awake.py /opt/pepispanel/awake.py
install -m 644 pepisgw-awake.service /etc/systemd/system/
install -m 644 90-pepispanel-wlan0.conf /etc/NetworkManager/conf.d/
install -m 644 99-pepisgw-awake.rules /etc/udev/rules.d/
printf '%s\n' 'options usbcore autosuspend=-1' >/etc/modprobe.d/pepisgw-awake.conf
udevadm control --reload
systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target suspend-then-hibernate.target
systemctl daemon-reload
nmcli general reload conf
for id in $(nmcli -g UUID,TYPE con show | sed -n 's/:802-11-wireless$//p'); do
    nmcli con mod uuid "$id" 802-11-wireless.powersave 2
done
systemctl enable pepisgw-awake.service
systemctl restart pepisgw-awake.service
