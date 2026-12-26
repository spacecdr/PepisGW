"""Portable encrypted PepisGW settings. No system files, device identities or shell input."""
import base64
import hashlib
import ipaddress
import json
import os
import time
from contextlib import closing
import dbus
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import device as d
import hotdns
import wan
import usb_gateway

HEADER=b'PepisGW/UZ801/1\n'
GROUPS={'wifi':('ssid','password','channel'),'lan':('gateway','prefix','start','end'),
        'lte':('apn','auto'),'clock':('ntp','zone')}
LABELS={'wifi':'Hotspot','lan':'Rete hotspot','clients':'Profili Wi-Fi','radio':'Modalità Wi-Fi',
        'lte':'Profilo mobile','clock':'Data e ora','dns':'DHCP e DNS','wan':'Uscita Internet','usb':'Gateway USB'}


def cipher(password,salt):
    d.require(isinstance(password,str) and 12<=len(password)<=256,'Usa una passphrase da 12 a 256 caratteri.')
    return AESGCM(hashlib.pbkdf2_hmac('sha256',password.encode(),salt,600000,32))


def seal(settings,password):
    salt,nonce=os.urandom(16),os.urandom(12)
    raw=json.dumps(settings,ensure_ascii=False,separators=(',',':')).encode()
    d.require(len(raw)<350000,'Configurazione troppo grande.')
    encrypted=cipher(password,salt).encrypt(nonce,raw,HEADER)
    return base64.b64encode(HEADER+salt+nonce+encrypted).decode()


def unseal(blob,password):
    try:
        raw=base64.b64decode(blob,validate=True)
        if not raw.startswith(HEADER):
            raise ValueError()
        body=raw[len(HEADER):]
        return json.loads(cipher(password,body[:16]).decrypt(body[16:28],body[28:],HEADER))
    except Exception:
        raise ValueError('Archivio incompatibile, danneggiato o passphrase errata.') from None


def profiles():
    saved=d.saved_clients()
    result={}
    with closing(dbus.SystemBus(private=True)) as bus:
        settings=dbus.Interface(bus.get_object(d.NM,d.SETTINGS),d.NM+'.Settings')
        for ssid,item in saved.items():
            path=settings.GetConnectionByUuid(item['uuid'])
            conn=dbus.Interface(bus.get_object(d.NM,path),d.NM+'.Settings.Connection')
            cfg=conn.GetSettings()
            sec='802-11-wireless-security'
            method=cfg.get(sec,{}).get('key-mgmt','')
            d.require(method in ('','sae','wpa-psk'),'Profilo Wi-Fi non esportabile.')
            key=str(conn.GetSecrets(sec)[sec]['psk']) if method else ''
            result[ssid]=dict(network=ssid,password=key,security={'':'open','sae':'sae','wpa-psk':'psk'}[method],
                              hidden=bool(cfg['802-11-wireless'].get('hidden',False)))
    return result


def snapshot():
    s=d.read_settings()
    key='802-11-wireless-security.psk'
    s['password']=d.profile('hotspot',[key],secret=True)[key]
    dns=hotdns.load()
    return dict(version=d.VERSION,created=int(time.time()),host=s['hostname'],
                clients=profiles(),radio=dict(apMode=s['apMode'],client=s['clientSSID']),
                dns=dns,usb=usb_gateway.saved(),wan=wan.config()[0],
                **{group:{k:s[k] for k in keys} for group,keys in GROUPS.items()})


def export(data):
    return {'archive':seal(snapshot(),data['password'])}


def plan(data):
    new=unseal(data['archive'],data['password'])
    old=snapshot()
    d.require(new.keys()==old.keys() and isinstance(new['version'],str) and
              new['version'].split('.')[0]==d.VERSION.split('.')[0],'Versione del backup non compatibile.')
    d.require(type(new['created']) is int and isinstance(new['host'],str))
    d.require(type(new['usb']) is bool and new['wan'] in wan.MODES and type(data['includeUSB']) is bool)
    if not data['includeUSB']:
        new['usb']=old['usb']
        new['dns']['usbDNS']=old['dns']['usbDNS']
    for group,keys in GROUPS.items():
        d.require(set(new[group])==set(keys) and all(type(new[group][k]) is type(old[group][k]) for k in keys))
    d.require(new['wifi']['password'],'La password hotspot manca nel backup.')
    d.require(isinstance(new['clients'],dict) and len(new['clients'])<=64)
    for name,item in new['clients'].items():
        d.require(set(item)=={'network','security','password','hidden'} and name==item['network'] and item['security']!='saved')
        d.verify('client',item)
    radio=new['radio']
    d.require(set(radio)=={'apMode','client'} and type(radio['apMode']) is bool and isinstance(radio['client'],str))
    d.require(radio['client'] in new['clients'] or (not radio['client'] and radio['apMode']))
    if not radio['client']:
        radio['client']=old['radio']['client']
    # Preserve unrelated networks and never grant BIND access on a different profile.
    new['clients']={**old['clients'],**new['clients']}
    dns=new['dns']
    if dns['clientProfile']!=old['dns']['clientProfile'] or radio!=old['radio'] or new['clients']!=old['clients']:
        dns['clientProfile']=''
    dns['rev']=old['dns']['rev']
    gw=ipaddress.IPv4Interface(f"{new['lan']['gateway']}/{new['lan']['prefix']}")
    dns['interface']=str(gw)
    prepared=hotdns.prepare(dns,gw)
    for key in GROUPS:
        d.verify(key,new[key],prepared)
    changes=[key for key in LABELS if new[key]!=old[key]]
    preview=dict(host=new['host'],created=new['created'],version=new['version'],zones=len(dns['zones']),
                 records=sum(len(z['records']) for z in dns['zones']),leases=len(dns['leases']),
                 network=new['wifi']['ssid'] if radio['apMode'] else radio['client'],ap=radio['apMode'],
                 gateway=str(gw.ip),usb=new['usb'],usbDNS=dns['usbDNS']=='always',
                 changes=[LABELS[k] for k in changes],revision=old['dns']['rev'],
                 bindAccess=bool(dns['clientProfile']),profiles=len(new['clients']))
    return old,new,prepared,changes,preview


def update_client(uuid,item):
    # Reuse a known profile so imported credentials supersede the saved ones for this SSID.
    with closing(dbus.SystemBus(private=True)) as bus:
        settings=dbus.Interface(bus.get_object(d.NM,d.SETTINGS),d.NM+'.Settings')
        path=settings.GetConnectionByUuid(uuid)
        conn=dbus.Interface(bus.get_object(d.NM,path),d.NM+'.Settings.Connection')
        cfg=conn.GetSettings()
        cfg['802-11-wireless']['hidden']=dbus.Boolean(item['hidden'])
        sec='802-11-wireless-security'
        if item['security']=='open':
            cfg.pop(sec,None)
        else:
            cfg[sec]=dbus.Dictionary({'key-mgmt':'sae' if item['security']=='sae' else 'wpa-psk',
                                      'psk':item['password']},signature='sv')
        conn.Update(cfg)


def replace_hotspot(fields):
    # Use D-Bus for credentials to keep keys out of process arguments.
    with closing(dbus.SystemBus(private=True)) as bus:
        settings=dbus.Interface(bus.get_object(d.NM,d.SETTINGS),d.NM+'.Settings')
        uuid=d.profile('hotspot',['connection.uuid'])['connection.uuid']
        path=settings.GetConnectionByUuid(uuid)
        conn=dbus.Interface(bus.get_object(d.NM,path),d.NM+'.Settings.Connection')
        cfg=conn.GetSettings()
        cfg['802-11-wireless']['ssid']=dbus.ByteArray(fields['ssid'].encode())
        cfg['802-11-wireless']['channel']=dbus.UInt32(fields['channel'])
        cfg['802-11-wireless-security']['psk']=fields['password']
        conn.Update(cfg)


def restore(plan_data):
    old,new,prepared,changes,_=plan_data
    if not changes:
        return 'Configurazione già aggiornata.'
    saved=d.saved_clients()
    prior_client=d.CLIENT
    created={}
    undo=[]
    def step(label,action,rollback):
        d.job['progress']='Ripristino · '+label
        undo.append(rollback)
        action()
    def clock(c):
        d.run('timedatectl','set-timezone',c['zone'])
        d.run('timedatectl','set-ntp',str(c['ntp']).lower())
    def cellular(c):
        d.modify('lte',d.verify('lte',c))
    def gateway(enabled):
        mode='on' if enabled else 'off'
        with d.coord.gateway:
            d.run('systemctl','start','pepispanel-usb@'+mode+'.service',timeout=25)
            d.require(usb_gateway.saved()==enabled)
    def lan(c):
        d.modify('hotspot',d.verify('lan',c['lan'],c['dns']))
    def policy(mode):
        # The saved client preference is dormant when the radio is in AP mode.
        if d.wifi_settings()['apMode']:
            wan.write(wan.CONFIG,dict(mode=mode,revision=os.urandom(8).hex()))
        else:
            wan.save(mode)
    def switch(c,target):
        ap=c['radio']['apMode']
        was_ap=d.wifi_settings()['apMode']
        same_client=target and target==d.CLIENT and not was_ap
        d.change_mode(ap,target)
        if ap and was_ap and ('wifi' in changes or 'lan' in changes):
            d.activate(True)
        if same_client and not ap and old['clients'].get(c['radio']['client'])!=new['clients'].get(c['radio']['client']):
            d.activate(False,target)
        if not target and ap and d.CLIENT:
            d.CLIENT=''
            d.CLIENT_FILE.unlink(missing_ok=True)
    def revert_dns():
        hotdns.write(hotdns.CONFIG,json.dumps(dict(old['dns'],rev=prepared['rev']+1)))
        d.refresh_dhcp()
    try:
        if 'clock' in changes:
            step('Data e ora',lambda:clock(new['clock']),lambda:clock(old['clock']))
        if 'lte' in changes:
            step('Profilo mobile',lambda:cellular(new['lte']),lambda:cellular(old['lte']))
        if 'wifi' in changes:
            step('Hotspot',lambda:replace_hotspot(new['wifi']),lambda:replace_hotspot(old['wifi']))
        if 'lan' in changes:
            step('Rete hotspot',lambda:lan(new),lambda:lan(old))
        if 'clients' in changes:
            d.job['progress']='Importazione dei profili Wi-Fi…'
            for name,item in new['clients'].items():
                if item==old['clients'].get(name):
                    continue
                if name in saved:
                    key=saved[name]['uuid']
                    undo.append(lambda k=key,n=name:update_client(k,old['clients'][n]))
                    update_client(key,item)
                else:
                    key=d.create_client(item)
                    created[name]=key
                    d.nm('con','modify','uuid',key,'connection.autoconnect','no')
        name=new['radio']['client']
        target=created.get(name) or (saved[name]['uuid'] if name else '')
        if 'dns' in changes:
            step('DHCP e DNS',lambda:d.save_services(prepared),revert_dns)
        if 'radio' in changes or new['clients'].get(name)!=old['clients'].get(name) or (new['radio']['apMode'] and {'wifi','lan'}.intersection(changes)):
            # Reactivate the old radio only after restoring its addresses and credentials.
            undo.insert(0,lambda:switch(old,prior_client))
            switch(new,target)
        if 'dns' in changes and new['radio']['apMode']:
            d.require('wlan0' in hotdns.interfaces(prepared),'DHCP hotspot non verificato.')
        if 'wan' in changes:
            step('Uscita Internet',lambda:policy(new['wan']),lambda:wan.write(wan.CONFIG,dict(mode=old['wan'],revision=os.urandom(8).hex())))
        if 'usb' in changes:
            step('Gateway USB',lambda:gateway(new['usb']),lambda:gateway(old['usb']))
        d.job['progress']='Controllo finale delle impostazioni…'
        actual=snapshot()
        for key in changes:
            if key=='dns':
                d.require(actual['dns']==prepared)
            else:
                d.require(actual[key]==new[key])
        return 'Configurazione ripristinata e verificata.'+(' Il nuovo APN sarà usato alla prossima connessione.' if 'lte' in changes else '')
    except Exception:
        d.job['progress']='Ripristino delle impostazioni precedenti…'
        failed=False
        for action in reversed(undo):
            try:
                action()
            except Exception:
                failed=True
        for key in created.values():
            if key!=d.CLIENT:
                d.nm('con','delete','uuid',key,optional=True)
        if failed:
            raise RuntimeError('Ripristino incompleto. Verifica le impostazioni via USB su 192.168.5.1.') from None
        raise RuntimeError('Ripristino annullato. Impostazioni precedenti ripristinate.') from None
