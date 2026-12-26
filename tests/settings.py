"""Run as root in a staged install. Real settings read only. Test writes are isolated."""
from copy import deepcopy
from pathlib import Path
import hashlib
import secrets
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import configuration as c
import device as d
import server

password=secrets.token_urlsafe(24)
saved=c.snapshot()
archive=c.seal(saved,password)
assert c.unseal(archive,password)==saved
for archive_in,key in [(archive[:-8]+'AAAAAAAA',password),(archive,password+'!')]:
    try:
        c.unseal(archive_in,key)
    except ValueError:
        pass
    else:
        raise AssertionError('Invalid archive accepted')

data=dict(archive=archive,password=password,includeUSB=False)
plan=c.plan(data)
assert not plan[3], plan[3]
assert c.restore(plan)=='Configurazione già aggiornata.'
print('Archive export, integrity and unchanged restore OK')

sample=deepcopy(saved)
sample['usb']=not saved['usb']
sample['dns']['usbDNS']='always' if saved['dns']['usbDNS']=='never' else 'never'
sample['clock']['zone']='Etc/UTC' if saved['clock']['zone']!='Etc/UTC' else 'Europe/Rome'
data['archive']=c.seal(sample,password)
test=c.plan(data)
assert test[3]==['clock'],test[3]
assert {'clock','dns','usb'}==set(c.plan(dict(data,includeUSB=True))[3])
# Emulate the time service. No changes to the system clock or NetworkManager.
current=deepcopy(saved)
def simulate(*args):
    assert args[0]=='timedatectl'
    if args[1]=='set-timezone':
        current['clock']['zone']=args[2]
with patch.object(d,'run',side_effect=simulate),patch.object(d,'saved_clients',return_value={saved['radio']['client']:{'uuid':d.CLIENT}}),patch.object(c,'snapshot',return_value=current):
    c.restore(test)
    assert current['clock']==sample['clock']
    current['clock']=deepcopy(saved['clock'])
    with patch.object(c,'snapshot',side_effect=RuntimeError('test')):
        try:
            c.restore(test)
        except RuntimeError as err:
            assert 'precedenti ripristinate' in str(err)
        else:
            raise AssertionError('Failed final check ignored')
    assert current['clock']==saved['clock']
print('USB opt-in, changed restore and rollback simulation OK')

with tempfile.TemporaryDirectory() as tmp,patch.object(d,'DATA',Path(tmp)):
    old=secrets.token_urlsafe(24)
    salt=secrets.token_hex(16).encode()
    (d.DATA/'admin').write_bytes(salt+b':'+hashlib.pbkdf2_hmac('sha256',old.encode(),salt,240000))
    body=dict(user='admin',password=old)
    ip='test'
    status,token=server.login(ip,body)
    assert status==200
    assert server.login(ip,body)[0]==200
    assert server.login(ip,dict(body,password='wrong'),password,token)[0]==401
    assert server.login(ip,body,password,token)[0]==200
    assert list(server.SESSIONS)==[token]
    assert (d.DATA/'admin').stat().st_mode & 0o777==0o600
    assert server.login(ip,body)[0]==401
    assert server.login(ip,dict(body,password=password))[0]==200
print('Isolated admin credentials and session revocation OK')

# Write a synthetic zone under a temporary data root. named-checkconf checks the real rendering.
import hotdns
import ipaddress
with tempfile.TemporaryDirectory() as tmp,patch.object(hotdns,'CONFIG',Path(tmp)/'test.json'),patch.object(hotdns,'listeners',return_value={}):
    cfg=hotdns.load()
    gw=ipaddress.IPv4Interface(cfg['interface'])
    zone=cfg['zones'][0]
    row=dict(owner='test-record',type='A',value='192.168.4.17',ttl=60,ptr=True)
    zone['records'].append(row)
    d.save_services(hotdns.prepare(cfg,gw))
    cfg=hotdns.load()
    assert cfg['zones'][0]['records']==[row]
    assert any(r['ip']==row['value'] for r in hotdns.reverse(cfg,[]))
    cfg['zones'][0]['records'].append(dict(row,ptr=False))
    try:
        hotdns.prepare(cfg,gw)
    except ValueError as exc:
        assert 'esistente' in str(exc)
    else:
        raise AssertionError('duplicate record accepted')
    cfg=hotdns.load()
    cfg['zones'][0]['records'].clear()
    d.save_services(hotdns.prepare(cfg,gw))
    assert not hotdns.load()['zones'][0]['records']
print('Isolated record save, reverse, duplicate and delete OK')
