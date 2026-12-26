"""Apply the persistent USB gateway policy without restarting the web or Wi-Fi interfaces."""
import fcntl
import os
from pathlib import Path
import signal
import subprocess
import sys
import hotdns
import ipaddress

OPTIONS = Path('/etc/NetworkManager/pepispanel-usb.options')
STATE = Path('/run/pepispanel-usb.state')
PORTS = ('usb0', 'usb1')
LOCAL = ''.join(f'tag:{port},option:{option}\n' for port in PORTS
                for option in ('router', 'dns-server'))
TABLE = 'inet pepispanel_usb'


def replace(path, text):
    tmp = path.with_suffix('.tmp')
    with tmp.open('w') as stream:
        stream.write(text)
        stream.flush()
        os.fchmod(stream.fileno(), 0o644)
        os.fsync(stream.fileno())
    tmp.replace(path)


def saved():
    if not OPTIONS.exists():
        return False
    text=OPTIONS.read_text()
    return text=='' or (text.startswith('# gateway on\n') and 'option:router' not in text)


def offer_dns(c,enabled):
    return c['usbDNS']=='always'


def options(c,enabled,servers):
    lines=['# gateway '+('on' if enabled else 'off')]
    for port in PORTS:
        tag='tag:'+port+',option:'
        if not enabled:
            lines.append(tag+'router')
        if not offer_dns(c,enabled):
            lines.append(tag+'dns-server')
        elif servers:
            lines.append(tag+'dns-server,'+','.join(servers))
        if c['bind'] and offer_dns(c,enabled):
            lines.append(tag+'domain-name,'+c['domain'])
    if servers:
        lines.append('tag:wlan0,option:dns-server,'+','.join(servers))
    if c['bind']:
        lines.append('tag:wlan0,option:domain-name,'+c['domain'])
    return '\n'.join(lines)+'\n'


def config():
    c=hotdns.load()
    servers=c['advertised']
    return c,[str(ipaddress.IPv4Address(addr)) for addr in servers]


def firewall(enabled):
    # Rebuild just our table in a single transaction. Local input/output stays open.
    rules = f'add table {TABLE}\ndelete table {TABLE}\n'
    if not enabled:
        rules += f'add table {TABLE}\n'
        rules += f'add chain {TABLE} forward {{ type filter hook forward priority -10; policy accept; }}\n'
        for direction in ('iifname', 'oifname'):
            rules += f'add rule {TABLE} forward {direction} {{ "usb0", "usb1" }} counter drop\n'
    subprocess.run(['nft', '-f', '-'], input=rules, text=True, check=True, timeout=4)


def reload_usb():
    for port in PORTS+('wlan0',):
        pidfile = Path(f'/run/nm-dnsmasq-{port}.pid')
        try:
            pid = int(pidfile.read_text())
            cmd = Path(f'/proc/{pid}/cmdline').read_bytes().split(b'\0')
            if Path(os.fsdecode(cmd[0])).name != 'dnsmasq' or f'--pid-file={pidfile}'.encode() not in cmd:
                raise RuntimeError('Istanza DHCP USB non riconosciuta')
            os.kill(pid, signal.SIGHUP)
        except (FileNotFoundError, ProcessLookupError):
            # An unplugged port will load OPTIONS at its next activation.
            continue


def apply(enabled):
    if not enabled:
        firewall(False)
    try:
        c,servers=config()
        desired=options(c,enabled,servers)
        content=hotdns.hosts(c)
    except (ValueError,KeyError,TypeError,OSError):
        print('Configurazione DNS non leggibile. Ripristino del DHCP di base.',flush=True)
        desired='' if enabled else LOCAL
        content=''
    if not hotdns.HOSTS.exists() or hotdns.HOSTS.read_text()!=content:
        hotdns.write(hotdns.HOSTS,content,0o644)
    if not OPTIONS.exists() or OPTIONS.read_text() != desired:
        replace(OPTIONS, desired)
    reload_usb()
    if enabled:
        firewall(True)
    replace(STATE, 'on' if enabled else 'off')


def main(mode):
    with open('/run/pepispanel-usb.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        old = saved()
        enabled = {'on': True, 'off': False, 'restore': old}[mode]
        STATE.unlink(missing_ok=True)
        try:
            apply(enabled)
        except Exception:
            if enabled != old:
                apply(old)
            raise


if __name__ == '__main__':
    main(sys.argv[1])
