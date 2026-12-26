"""Create missing profiles and credentials on Debian OpenStick. Existing profiles take priority."""
import hashlib
import os
from pathlib import Path
import secrets
import subprocess as sp
import uuid
from contextlib import closing
import dbus
import device as d


def create_ap(ssid,key):
    config={'connection':{'id':'hotspot','type':'802-11-wireless','interface-name':'wlan0',
                          'uuid':str(uuid.uuid4()),'autoconnect':False},
            '802-11-wireless':{'mode':'ap','ssid':dbus.ByteArray(ssid.encode()),'band':'bg','powersave':dbus.UInt32(2)},
            '802-11-wireless-security':{'key-mgmt':'wpa-psk','psk':key,'pmf':dbus.Int32(1),
               'proto':dbus.Array(['rsn'],signature='s'),'pairwise':dbus.Array(['ccmp'],signature='s'),
               'group':dbus.Array(['ccmp'],signature='s')},
            'ipv4':{'method':'shared','address-data':dbus.Array(
                [dbus.Dictionary({'address':'192.168.4.1','prefix':dbus.UInt32(24)},signature='sv')],signature='a{sv}')},
            'ipv6':{'method':'disabled'}}
    with closing(dbus.SystemBus(private=True)) as bus:
        dbus.Interface(bus.get_object(d.NM,d.SETTINGS),d.NM+'.Settings').AddConnection(config)


def setup():
    os.umask(0o077)
    d.DATA.mkdir(mode=0o700,parents=True,exist_ok=True)
    names=d.nm('-g','NAME','con','show').splitlines()
    current=d.wireless()[0]
    saved=d.saved_clients()
    active=next((x['uuid'] for x in saved.values() if x['uuid']==current),'')
    credentials=d.DATA/'first-login'
    if not (d.DATA/'admin').exists():
        password=secrets.token_urlsafe(18)
        salt=secrets.token_hex(16).encode()
        with credentials.open('a') as f:
            f.write('admin '+password+'\n')
        (d.DATA/'admin').write_bytes(salt+b':'+hashlib.pbkdf2_hmac('sha256',password.encode(),salt,240000))
    if active and not d.CLIENT:
        d.CLIENT_FILE.write_text(active+'\n')
    if 'hotspot' not in names:
        key=secrets.token_urlsafe(16)
        ssid='PepisGW-'+secrets.token_hex(2)
        with credentials.open('a') as f:
            f.write(ssid+' '+key+'\n')
        create_ap(ssid,key)
    if 'lte' not in names:
        d.nm('con','add','type','gsm','con-name','lte','ifname','wwan0qmi0','gsm.apn','internet',
             'gsm.auto-config','no','connection.autoconnect','no')
    for iface in ('usb0','usb1'):
        profiles=d.nm('-t','-f','UUID,TYPE','con','show').splitlines()
        candidates=[row.split(':')[0] for row in profiles if row.endswith(':802-3-ethernet')]
        matches=[uid for uid in candidates if d.nm('-g','connection.interface-name','con','show',uid)==iface]
        if not matches:
            d.nm('con','add','type','ethernet','ifname',iface,'con-name','pepisgw-'+iface,
                 'connection.autoconnect','yes','ipv4.method','shared','ipv4.addresses',d.USB+'/24','ipv6.method','disabled')
        else:
            for uid in matches:
                opts=d.profile(uid,['ipv4.method','ipv4.addresses'])
                if opts['ipv4.method']!='shared' or opts['ipv4.addresses']!=d.USB+'/24':
                    d.modify(uid,{'ipv4.method':'shared','ipv4.addresses':d.USB+'/24','connection.autoconnect':'yes'})
    if not active and not d.CLIENT:
        d.modify('hotspot',{'connection.autoconnect':'yes'})
    if credentials.exists():
        print('Credenziali generate disponibili per root in',credentials)


if __name__=='__main__':
    setup()
