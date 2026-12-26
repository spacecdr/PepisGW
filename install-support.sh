#!/bin/sh
set -eu
cd "$(dirname "$0")"
install -d /etc/systemd/journald.conf.d /etc/systemd/system/tailscaled.service.d /etc/ssh/sshd_config.d
install -m755 pepisgw-report /usr/local/sbin/pepisgw-report
install -m644 pepisgw-journal.conf /etc/systemd/journald.conf.d/60-pepisgw.conf
install -m644 pepisgw-tailnet.nft /opt/pepispanel/
nft -c -f /opt/pepispanel/pepisgw-tailnet.nft
install -m644 pepisgw-tailnet.conf /etc/systemd/system/tailscaled.service.d/pepisgw.conf
install -m644 90-pepisgw-tailnet.conf /etc/ssh/sshd_config.d/
sshd -t
sshd -T -C user=root,addr=100.80.1.1,laddr=100.90.1.1,host=host,lport=22 |grep -qx 'authenticationmethods publickey'
systemctl reload ssh
systemctl daemon-reload
systemctl restart systemd-journald
journalctl --flush
systemctl enable pepisgw-history.service
systemctl restart pepisgw-history.service
systemctl is-active pepisgw-history.service
