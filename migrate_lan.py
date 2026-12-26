"""Convert previous AP-only options once, keeping the old files for rollback."""
import json
from pathlib import Path
import ipaddress
import hotdns as h
import usb_gateway as usb
import device


def migrate():
    raw=json.loads(h.CONFIG.read_text()) if h.CONFIG.exists() else {}
    c=h.load()
    gw=ipaddress.IPv4Interface(device.profile('hotspot',['ipv4.addresses'])['ipv4.addresses'])
    if raw.get('usbDNS','gateway')=='gateway':
        c['usbDNS']='always' if usb.saved() else 'never'
    legacy=h.DHCP.with_name('pepispanel.conf')
    if legacy.exists() and 'advertised' not in raw:
        c['advertised']=legacy.read_text().strip().split(',')[2:]
    h.validate(c,gw)
    for path in (legacy,h.DHCP):
        if path.exists():
            old=path.with_name('.'+path.name+'.pre17')
            if old.exists() and old.read_bytes()!=path.read_bytes():
                raise RuntimeError('Controlla la copia delle impostazioni DHCP precedenti.')
            path.replace(old)
    h.write(h.CONFIG,json.dumps(c))
    h.write(h.HOSTS,h.hosts(c),0o644)


if __name__=='__main__':
    migrate()
