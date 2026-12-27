"""NetworkManager and time settings for this OpenStick."""
import ipaddress
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time
import uuid
from contextlib import closing
import dbus
import coordination as coord
import usb_gateway
import hotdns

import wan

VERSION = '2.2.1'
DATA = Path('/var/lib/pepispanel')
USB = '192.168.5.1'
CLIENT_FILE = DATA/'client'
CLIENT = CLIENT_FILE.read_text().strip() if CLIENT_FILE.exists() else ''
NM = 'org.freedesktop.NetworkManager'
SETTINGS = '/org/freedesktop/NetworkManager/Settings'
LAST_IP = DATA/'client-ip'
ZONES = sorted(set(['Etc/UTC', 'UTC'] + [
    line.split()[2] for line in Path('/usr/share/zoneinfo/zone.tab').read_text().splitlines()
    if line and not line.startswith('#')
]))
lock = threading.Lock()
job = {'status': 'idle'}
cache = {}
cached_at = 0
latest_scan = None


def run(*args, optional=False, timeout=12):
    result = subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                            env={**os.environ, 'LC_ALL': 'C.UTF-8'})
    if result.returncode and not optional:
        raise RuntimeError(f'{args[0]} non ha completato la richiesta.')
    return result.stdout.rstrip('\n')


def nm(*args, **kw):
    wait = 50 if args[:2] in (('con','up'),('device','disconnect')) else 15
    return run('nmcli', '-w', str(wait), *args, timeout=wait+5, **kw)


def profile(name, keys, secret=False):
    flags = ['--show-secrets'] if secret else []
    output = nm(*flags, '-t', '-e', 'no', '-f', ','.join(keys), 'con', 'show', name)
    values = dict(line.split(':', 1) for line in output.splitlines() if ':' in line)
    return {key: values[key] for key in keys}


def modify(name, fields):
    fields = fields.copy()
    # nmcli reads automatic channel selection as 0 but accepts an empty value to reset it.
    if fields.get('802-11-wireless.channel') == '0':
        fields['802-11-wireless.channel'] = ''
    args = [item for key, value in fields.items() for item in (key, value)]
    nm('con', 'modify', name, *args)


def wifi_settings():
    keys = ['802-11-wireless.ssid', '802-11-wireless.channel', 'ipv4.addresses',
            'ipv4.shared-dhcp-range', 'connection.autoconnect', 'connection.uuid']
    data = profile('hotspot', keys)
    gateway = ipaddress.IPv4Interface(data[keys[2]])
    dhcp = data[keys[3]].split(',')
    dns=hotdns.load()['advertised']
    client = profile(CLIENT, ['802-11-wireless.ssid']) if CLIENT else {}
    uuid, address = wireless()
    ap = not CLIENT or uuid == data['connection.uuid'] or (uuid != CLIENT and data['connection.autoconnect']=='yes')
    wifi = bool(address and uuid and uuid in (CLIENT,data['connection.uuid']))
    last = LAST_IP.read_text().strip() if LAST_IP.exists() else ''
    ip = str(address.ip) if wifi else ''
    if wifi and not ap and ip != last:
        LAST_IP.write_text(ip)
        last = ip
    return dict(wifi=wifi, apMode=ap, hostname=os.uname().nodename,
                clientSSID=client.get('802-11-wireless.ssid',''),
                clientIP=last, wifiIP=ip, wifiNet=str(address) if wifi else '',
                ssid=data[keys[0]], channel=int(data[keys[1]].split()[0]),
                gateway=str(gateway.ip), prefix=gateway.network.prefixlen,
                start=dhcp[0] if len(dhcp)==2 else '', end=dhcp[1] if len(dhcp)==2 else '',
                dns1=dns[0] if dns else '', dns2=dns[1] if len(dns)>1 else '')


def read_settings():
    cell = profile('lte', ['gsm.apn', 'connection.autoconnect', 'gsm.auto-config'])
    clock = dict(line.split('=', 1) for line in run('timedatectl','show').splitlines() if '=' in line)
    return {**wifi_settings(), 'apn': cell['gsm.apn'], 'auto': cell['connection.autoconnect']=='yes',
            'zone': clock['Timezone'], 'ntp': clock.get('NTP')=='yes',
            'synced': clock.get('NTPSynchronized')=='yes'}


def wireless():
    lines = nm('-t','-e','no','-f','GENERAL.CON-UUID,IP4.ADDRESS','dev','show','wlan0')
    fields = dict(line.split(':',1) for line in lines.splitlines() if ':' in line)
    address = fields.get('IP4.ADDRESS[1]')
    return fields.get('GENERAL.CON-UUID'), ipaddress.IPv4Interface(address) if address else None


def saved_clients():
    # GetSettings excludes secrets. Only offer infrastructure profiles for this radio.
    saved = {}
    with closing(dbus.SystemBus(private=True)) as bus:
        settings = dbus.Interface(bus.get_object(NM, SETTINGS), NM+'.Settings')
        for path in settings.ListConnections():
            conn = dbus.Interface(bus.get_object(NM,path), NM+'.Settings.Connection')
            cfg = conn.GetSettings()
            meta, wifi = cfg['connection'], cfg.get('802-11-wireless')
            if not wifi or wifi.get('mode','infrastructure')!='infrastructure':
                continue
            if meta.get('interface-name','wlan0')!='wlan0':
                continue
            try:
                ssid = bytes(wifi['ssid']).decode()
            except UnicodeError:
                continue
            if not ssid.isprintable():
                continue
            key = str(meta['uuid'])
            priority = (key==CLIENT, int(meta.get('timestamp',0)))
            if ssid not in saved or priority>saved[ssid]['priority']:
                saved[ssid] = dict(uuid=key,priority=priority,
                                   secure='802-11-wireless-security' in cfg)
    return saved


def wait_for_radio():
    # A pending scan must finish before NetworkManager changes the interface mode.
    name = 'fi.w1.wpa_supplicant1'
    with closing(dbus.SystemBus(private=True)) as bus:
        manager = dbus.Interface(bus.get_object(name,'/fi/w1/wpa_supplicant1'),name)
        path = manager.GetInterface('wlan0',timeout=3)
        props = dbus.Interface(bus.get_object(name,path),dbus.PROPERTIES_IFACE)
        idle = 0
        deadline = time.monotonic()+12
        while time.monotonic()<deadline:
            scanning = props.Get(name+'.Interface','Scanning',timeout=2)
            state = props.Get(name+'.Interface','State',timeout=2)
            idle = idle+1 if not scanning and state in ('disconnected','inactive','completed') else 0
            if idle>=3:
                return
            time.sleep(0.25)
    raise RuntimeError('La radio Wi-Fi è ancora occupata.')


def leave_ap():
    # Finish AP teardown before asking the single radio to operate as a station.
    nm('device','disconnect','wlan0')
    time.sleep(1)
    if wireless()[1] is not None:
        raise RuntimeError('La radio non ha completato la disconnessione.')


def refresh_networks():
    global latest_scan
    output = nm('-t','-e','no','-f','SIGNAL,SECURITY,SSID','dev','wifi','list',
                'ifname','wlan0','--rescan','yes')
    found = {}
    for line in output.splitlines():
        parts = line.split(':',2)
        if len(parts)!=3 or not parts[0].isdigit():
            continue
        signal, security, ssid = parts
        if not ssid or not ssid.isprintable() or len(ssid.encode())>32:
            continue
        if security in ('','--'):
            kind = 'open'
        elif any(x in security for x in ('802.1X','WEP','OWE','EAP')):
            kind = 'unsupported'
        elif 'WPA2' in security or 'WPA1' in security:
            kind = 'psk'
        elif 'WPA3' in security:
            kind = 'sae'
        else:
            kind = 'unsupported'
        if ssid not in found or int(signal)>found[ssid]['signal']:
            found[ssid] = dict(ssid=ssid,signal=int(signal),security=security,kind=kind)
    networks = sorted(found.values(),key=lambda item:-item['signal'])
    latest_scan = dict(id=uuid.uuid4().hex, recorded=time.monotonic(), networks=networks)
    return len(networks)


def recent_networks():
    result = latest_scan
    if not result:
        return None
    age = int(time.monotonic()-result['recorded'])
    if age>900:
        return None
    return dict(id=result['id'],age=age,networks=result['networks'])


def scan(pause_ap):
    # The worker owns the operation lock. It outlives the initiating HTTP request.
    ap = wireless()[0]==profile('hotspot',['connection.uuid'])['connection.uuid']
    if ap and not pause_ap:
        raise RuntimeError('Hotspot attivo. Conferma la breve interruzione per aggiornare le reti.')
    try:
        if ap:
            job['progress']='Sospensione temporanea dell’hotspot…'
            leave_ap()
        job['progress']='Ricerca delle reti Wi-Fi…'
        count = refresh_networks()
    except Exception:
        raise RuntimeError('Scansione non riuscita. Riprova o inserisci il nome della rete.') from None
    finally:
        if ap:
            job['progress']='Riattivazione dell’hotspot…'
            restore_ap()
    result = 'Una rete rilevata.' if count==1 else f'{count} reti rilevate.'
    return ('Hotspot riattivato. ' if ap else '') + result


def create_client(data):
    # Keep the new password off the command line and the profile in memory until DHCP succeeds.
    target = str(uuid.uuid4())
    cfg = {
        'connection':{'id':'PepisGW '+target[:8], 'uuid':target, 'type':'802-11-wireless',
                      'interface-name':'wlan0','autoconnect':False},
        '802-11-wireless':{'mode':'infrastructure','ssid':dbus.ByteArray(data['network'].encode()),
                           'powersave':dbus.UInt32(2),'hidden':data['hidden']},
        'ipv4':{'method':'auto','may-fail':False}, 'ipv6':{'method':'auto'}
    }
    if data['security']!='open':
        cfg['802-11-wireless-security']={
            'key-mgmt':'sae' if data['security']=='sae' else 'wpa-psk',
            'psk':data['password']}
    with closing(dbus.SystemBus(private=True)) as bus:
        settings = dbus.Interface(bus.get_object(NM, SETTINGS), NM+'.Settings')
        settings.AddConnectionUnsaved(cfg)
    return target


def usb_router():
    upstream = wan.status()['active']
    active = next((i['ifname'] for i in json.loads(run('ip','-j','-4','addr','show','up'))
                   if i['ifname'] in ('usb0','usb1') and
                   any(a['local']==USB for a in i['addr_info'])), '')
    forwarding = Path('/proc/sys/net/ipv4/ip_forward').read_text().strip()=='1'
    dhcp = bool(active and Path('/run/nm-dnsmasq-'+active+'.pid').is_file())
    enabled = usb_gateway.saved()
    try:
        applied = usb_gateway.STATE.read_text() == ('on' if enabled else 'off')
    except FileNotFoundError:
        applied = False
    controller=Path('/sys/class/udc/ci_hdrc.0/state')
    try:
        suspended=controller.read_text().strip()=='suspended'
    except OSError:
        suspended=False
    return dict(port=active,suspended=suspended,upstream=upstream,forwarding=enabled and applied and forwarding,
                dhcp=dhcp,enabled=enabled,applied=applied,dnsOffered=usb_gateway.offer_dns(hotdns.load(),enabled))


def awake_status():
    try:
        return 0 <= time.monotonic()-int(Path('/run/pepisgw-awake').read_text()) < 35
    except (OSError,ValueError):
        return False


def stats(ap):
    info = {}
    try:
        listing = run('mmcli', '-L', optional=True,timeout=3)
    except (OSError,subprocess.TimeoutExpired):
        listing=''
    match = re.search(r'/Modem/(\d+)', listing)
    if match:
        try:
            details=run('mmcli','-m',match[1],'-K',optional=True,timeout=4)
        except (OSError,subprocess.TimeoutExpired):
            details=''
        for line in details.splitlines():
            key, _, value = line.partition(':')
            info[key.strip()] = value.strip()
    mem = {line.split(':')[0]:int(line.split()[1]) for line in Path('/proc/meminfo').read_text().splitlines()}
    fs = os.statvfs('/')
    temp = Path('/sys/class/thermal/thermal_zone0/temp')
    leases = Path('/var/lib/NetworkManager/dnsmasq-wlan0.leases')
    clients = []
    for line in leases.read_text().splitlines() if ap and leases.exists() else []:
        parts = line.split()
        if len(parts)>=4 and parts[0].isdigit() and (int(parts[0])==0 or int(parts[0])>time.time()):
            clients.append([parts[2], parts[3] if parts[3]!='*' else 'Dispositivo'])
    return dict(version=VERSION,wan=wan.status(),blocked=coord.restrictions(ap),awake=awake_status(),usbRouter=usb_router(),sim=info.get('modem.generic.state-failed-reason',''),
                state=info.get('modem.generic.state','unknown'),
                operator=info.get('modem.3gpp.operator-name','--'),
                signal=int(info.get('modem.generic.signal-quality.value','0').split()[0] or 0)
                    if info.get('modem.generic.signal-quality.value','').isdigit() else None,
                clients=clients, apDhcp=ap and 'wlan0' in hotdns.interfaces(hotdns.load()),
                uptime=int(float(Path('/proc/uptime').read_text().split()[0])),
                temp=round(int(temp.read_text())/1000) if temp.exists() else None,
                ram=round(mem['MemTotal']/1024), used=round((mem['MemTotal']-mem['MemAvailable'])/1024),
                swap=round(mem['SwapTotal']/1024), swapUsed=round((mem['SwapTotal']-mem['SwapFree'])/1024),
                disk=round(fs.f_blocks*fs.f_frsize/2**30,2),
                free=round(fs.f_bavail*fs.f_frsize/2**30,2),
                debian=Path('/etc/debian_version').read_text().strip(), kernel=os.uname().release)


def snapshot():
    global cache, cached_at
    current_job = job
    if current_job['status']=='busy' and cache:
        return dict(cache, scan=recent_networks(),job=current_job, timestamp=int(time.time()))
    with lock:
        if not cache or time.monotonic()-cached_at > 6:
            settings = read_settings()
            saved = [dict(ssid=name,secure=entry['secure']) for name,entry in saved_clients().items()]
            cache = {**settings, 'savedNetworks':saved, **stats(settings['apMode'] and settings['wifi'])}
            cached_at = time.monotonic()
        recent = time.monotonic()-job.get('finished',-1000)<150
        return dict(cache, scan=recent_networks(),job=dict(job, recent=recent), timestamp=int(time.time()))


def require(condition, message='Valore non valido.'):
    if not condition:
        raise ValueError(message)


def dns_info():
    settings=wifi_settings()
    gw=ipaddress.IPv4Interface(f"{settings['gateway']}/{settings['prefix']}")
    return hotdns.summary(gw,settings['wifi'] and settings['apMode'])


def verify(section, data, dns_config=None):
    if section=='restore':
        import configuration
        plan=configuration.plan(data)
        require(data.get('preview')==plan[-1],'La configurazione è cambiata. Verifica nuovamente il backup.')
        return plan
    if section=='wan':
        mode=data.get('mode')
        require(type(mode) is str and mode in wan.MODES,'Preferenza WAN non valida.')
        s=wan.status()
        require(s['ready'],'Servizio WAN non pronto. Controlla Recupero USB.')
        require(not s.get('ap') and not wifi_settings()['apMode'],'Hotspot attivo. L’unica uscita possibile è il 4G.')
        require(len(wan.MODES[mode])>1 or mode in s['links'],'Uscita esclusiva non collegata.')
        return {}
    if section=='hotdns':
        return hotdns.prepare(data,ipaddress.IPv4Interface(profile('hotspot',['ipv4.addresses'])['ipv4.addresses']))
    if section == 'usb':
        require(type(data.get('enabled')) is bool)
        return {}
    if section == 'scan':
        require(type(data.get('pauseAP')) is bool)
        if not data['pauseAP']:
            require(wireless()[0]!=profile('hotspot',['connection.uuid'])['connection.uuid'],
                    'Conferma la breve interruzione dell’hotspot per aggiornare le reti.')
        return {}
    if section == 'client':
        name, security, password = data['network'], data['security'], data['password']
        require(isinstance(name,str) and name.isprintable() and 1<=len(name.encode())<=32,
                'Il nome della rete deve occupare da 1 a 32 byte.')
        require(security in ('psk','sae','open','saved') and type(data['hidden']) is bool)
        require(isinstance(password,str))
        if security=='saved':
            entry = saved_clients().get(name)
            require(entry and not password,'Rete salvata non disponibile. Aggiorna la pagina.')
            return {'target':entry['uuid']}
        if security=='open':
            require(not password,'Una rete aperta non usa la password.')
        else:
            require(password.isprintable() and (8<=len(password.encode())<=63 or
                    (security=='psk' and re.fullmatch('[a-fA-F0-9]{64}',password))),
                    'Usa una password da 8 a 63 byte o una chiave WPA2 di 64 cifre esadecimali.')
        return {}
    if section == 'mode':
        require(type(data['apMode']) is bool)
        require(data['apMode'] or CLIENT, 'Scegli prima una rete nella sezione Rete client.')
        return {}
    if section == 'wifi':
        ssid = data['ssid']
        key = data['password']
        require(1 <= len(ssid.encode()) <= 32 and ssid.isprintable() and ssid==ssid.strip(),
                'Usa un nome da 1 a 32 byte senza spazi alle estremità.')
        require(not key or (8 <= len(key) <= 63 and key.isascii() and key.isprintable()),
                'La password richiede da 8 a 63 caratteri ASCII stampabili.')
        require(data['channel'] in range(12))
        fields = {'802-11-wireless.ssid':ssid, '802-11-wireless.channel':str(data['channel'])}
        if key:
            fields['802-11-wireless-security.psk'] = key
        return fields
    if section == 'lan':
        require(data['prefix'] in range(16, 29))
        gw = ipaddress.IPv4Interface(f"{data['gateway']}/{data['prefix']}")
        net = gw.network
        require(any(net.subnet_of(ipaddress.IPv4Network(scope)) for scope in
                    ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')),
                'Usa una rete IPv4 privata.')
        require(gw.ip not in (net.network_address, net.broadcast_address), 'Indirizzo del router non valido.')
        require(not net.overlaps(ipaddress.IPv4Network(USB+'/24',strict=False)),
                'La rete 192.168.5.0/24 è riservata alla porta USB.')
        for route in json.loads(run('ip','-j','-4','route')):
            dest=route.get('dst','default')
            if route.get('dev') != 'wlan0' and dest!='default':
                require(not net.overlaps(ipaddress.IPv4Network(dest, strict=False)), 'Rete già in uso.')
        pool = ''
        if data['start'] or data['end']:
            start,end = map(ipaddress.IPv4Address, (data['start'],data['end']))
            require(net.network_address < start <= end < net.broadcast_address and not start<=gw.ip<=end,
                    'Controlla l’intervallo DHCP. Deve essere nella rete Wi-Fi ed escludere il router.')
            pool = f'{start},{end}'
        require('dns1' not in data and 'dns2' not in data,'Ricarica il pannello per usare i DNS condivisi.')
        hotdns.validate(dns_config or hotdns.load(),gw)
        return {'ipv4.addresses':str(gw),'ipv4.shared-dhcp-range':pool}
    if section == 'lte':
        require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.-]{0,99}', data['apn']) and
                all(x and len(x)<=63 and not x.startswith('-') and not x.endswith('-')
                    for x in data['apn'].split('.')), 'Controlla il formato dell’APN.')
        require(type(data['auto']) is bool)
        return {'gsm.apn':data['apn'],'connection.autoconnect':'yes' if data['auto'] else 'no'}
    if section == 'clock':
        require(data['zone'] in ZONES and type(data['ntp']) is bool)
        return {}
    raise ValueError('Sezione sconosciuta.')


def ap_ready(expected):
    # NetworkManager can keep the old UUID and IP during deactivation.
    state = nm('-g','GENERAL.STATE','dev','show','wlan0').split()[0]
    current, address = wireless()
    return (state=='100' and current==expected['connection.uuid'] and
            str(address)==expected['ipv4.addresses'] and
            Path('/proc/sys/net/ipv4/ip_forward').read_text().strip()=='1' and
            Path('/run/nm-dnsmasq-wlan0.pid').is_file())


def restore_ap():
    for attempt in range(2):
        try:
            expected = profile('hotspot',['connection.uuid','ipv4.addresses'])
            if not ap_ready(expected):
                activate(True)
            time.sleep(0.6)
            if ap_ready(expected):
                return
        except Exception:
            pass
        if not attempt:
            time.sleep(2)
    raise RuntimeError('Non ho potuto verificare il ripristino dell’hotspot. Controlla la rete via USB.')


def activate(ap, client=None):
    expected = profile('hotspot',['connection.uuid','ipv4.addresses','ipv4.method'])
    target = expected['connection.uuid'] if ap else (client or CLIENT)
    if ap:
        require(expected['ipv4.method']=='shared')
    wait_for_radio()
    nm('con','up','uuid',target,'ifname','wlan0')
    for _ in range(10):
        uuid, address = wireless()
        if uuid == target and address and not address.ip.is_link_local:
            if not ap or ap_ready(expected):
                return str(address.ip)
        time.sleep(0.5)
    raise RuntimeError('Rete Wi-Fi non attiva.')


def change_mode(ap, client=None):
    global CLIENT
    client = client or CLIENT
    before = wifi_settings()
    if before['wifi'] and before['apMode']==ap and client==CLIENT:
        return 'Modalità già attiva.'
    key = 'connection.autoconnect'
    saved = {name:profile(name,[key]) for name in dict.fromkeys(('hotspot',CLIENT,client)) if name}
    target = 'hotspot' if ap else client
    reason = 'Connessione non riuscita. Verifica nome, password, segnale e DHCP.'
    try:
        if ap and before['wifi'] and not before['apMode']:
            job['progress'] = 'Raccolta delle reti visibili prima di avviare l’hotspot…'
            try:
                refresh_networks()
            except (RuntimeError,subprocess.TimeoutExpired):
                print('Wi-Fi: elenco non aggiornato prima dell’avvio AP',flush=True)
        if before['wifi'] and before['apMode'] and not ap:
            job['progress'] = 'Arresto dell’hotspot prima di collegare la radio alla rete client…'
            print('Wi-Fi: arresto hotspot',flush=True)
            leave_ap()
            job['progress'] = 'Ricerca della rete prima della connessione…'
            refresh_networks()
        job['progress'] = 'Avvio dell’hotspot…' if ap else 'Connessione Wi-Fi e richiesta di un indirizzo IP…'
        print('Wi-Fi: attivazione', 'AP' if ap else 'client',flush=True)
        ip = activate(ap,client)
        if not ap:
            address=wireless()[1]
            require(address and str(address.ip)==ip)
            networks=[('USB',USB+'/24')]
            networks.extend((row['dev'],row['dst']) for row in json.loads(run('ip','-j','-4','route'))
                            if row.get('dev','').startswith(('docker','br-','pgwstore')) and row.get('dst','default')!='default')
            collision=coord.conflicts(address,networks)
            if collision:
                reason='La sottorete scelta si sovrappone alla rete '+collision+'.'
                raise ValueError(reason)
        job['progress'] = 'Verifica della modalità di avvio…'
        for name in [target]+[n for n in saved if n!=target]:
            value = 'yes' if name==target else 'no'
            if saved[name][key]==value:
                continue
            modify(name,{key:value})
            require(profile(name,[key])[key]==value)
        if client!=CLIENT:
            temp = CLIENT_FILE.with_suffix('.tmp')
            temp.write_text(client+'\n')
            temp.replace(CLIENT_FILE)
            CLIENT = client
        print('Wi-Fi: attivazione verificata',flush=True)
        return ('Access point attivo' if ap else 'Client connesso') + ' · https://' + ip + '/'
    except Exception as exc:
        print('Wi-Fi: ripristino dopo',type(exc).__name__, job.get('progress',''),flush=True)
        job['progress'] = 'Ritorno alla modalità precedente…'
        errors = []
        for name, values in saved.items():
            try:
                if profile(name,[key])!=values:
                    modify(name,values)
            except Exception:
                errors.append(name)
        try:
            if before['apMode']:
                restore_ap()
            else:
                activate(False)
        except Exception:
            errors.append('wlan0')
        if errors:
            raise RuntimeError('Ripristino incompleto. Verifica la rete via USB su http://192.168.5.1/') from None
        raise RuntimeError(reason+' Rete precedente ripristinata.') from None


def connect_client(fields, data):
    if 'target' in fields:
        return change_mode(False, fields['target'])
    job['progress']='Preparazione del profilo Wi-Fi…'
    try:
        target = create_client(data)
    except dbus.DBusException:
        raise RuntimeError('Profilo non accettato. Verifica la sicurezza e la password della rete.') from None
    try:
        return change_mode(False, target)
    except Exception:
        nm('con','delete','uuid',target,optional=True)
        raise


def refresh_dhcp():
    with coord.gateway:
        run('systemctl','start','pepispanel-usb@restore.service',timeout=24)


def save_services(c):
    old=hotdns.load()
    changed=any(c[k]!=old[k] for k in ('leases','domain','bind','usbDNS','advertised'))
    try:
        job['progress']='Verifica della configurazione DHCP e delle zone…'
        hotdns.write(hotdns.CONFIG,json.dumps(c))
        if changed:
            refresh_dhcp()
        if not hotdns.listeners(c):
            return 'Configurazione verificata. In attesa del collegamento USB o dell’hotspot.'
        job['progress']='Verifica del DNS sulle interfacce attive…'
        for _ in range(30):
            time.sleep(.6)
            try:
                status=json.loads((hotdns.RUNTIME/'status').read_text())
                if status.get('rev')==c['rev'] and status.get('mode') in ('bind','provider','manual'):
                    return status['detail']+('. Rinnova il DHCP dei client.' if changed else '.')
            except (OSError,ValueError):
                pass
        raise RuntimeError('DNS non attivo.')
    except Exception:
        hotdns.write(hotdns.CONFIG,json.dumps(old))
        if changed:
            refresh_dhcp()
        raise RuntimeError('Servizio non verificato. Configurazione precedente ripristinata. Controlla il registro.') from None


def apply_hotspot(fields):
    active = wireless()[0] == profile('hotspot',['connection.uuid'])['connection.uuid']
    previous = profile('hotspot', list(fields), secret=True)
    prior=hotdns.load()
    try:
        modify('hotspot',fields)
        job['progress']='Controllo dei valori salvati…'
        require(profile('hotspot',list(fields),secret=True)==fields)
        if 'ipv4.addresses' in fields:
            hotdns.write(hotdns.CONFIG,json.dumps(dict(prior,interface=fields['ipv4.addresses'],rev=max(int(time.time()),prior['rev']+1))))
        if active:
            job['progress']='Riattivazione dell’hotspot. Può richiedere fino a 50 secondi.'
            activate(True)
        return active
    except Exception:
        try:
            job['progress']='Ripristino della configurazione precedente…'
            if 'ipv4.addresses' in fields:
                hotdns.write(hotdns.CONFIG,json.dumps(prior))
            modify('hotspot',previous)
            if active:
                activate(True)
        except Exception:
            raise RuntimeError('Ripristino incompleto. Accedi via USB su 192.168.5.1 e verifica la rete.') from None
        raise RuntimeError('Attivazione fallita. Ho ripristinato la configurazione precedente.') from None


def apply(section, fields, data):
    global job, cached_at
    message = 'Configurazione salvata.'
    try:
        time.sleep(1.5 if section=='scan' and data['pauseAP'] else 0.7)
        if section=='wan':
            message=wan.save(data['mode'])
        elif section=='usb':
            mode = 'on' if data['enabled'] else 'off'
            try:
                with coord.gateway:
                    run('systemctl','start',f'pepispanel-usb@{mode}.service',timeout=25)
                    status = usb_router()
                require(status['applied'] and status['enabled']==data['enabled'])
            except Exception:
                raise RuntimeError('Cambio del gateway USB fallito. Controlla lo stato in Panoramica.')
            message = ('Gateway USB attivato. ' if data['enabled'] else 'Gateway USB disattivato. ')
            message += 'Rinnova il DHCP sul computer o ricollega la chiavetta. Pannello USB su 192.168.5.1.'
        elif section=='restore':
            import configuration
            message=configuration.restore(fields)
        elif section=='hotdns':
            message=save_services(fields)
        elif section=='scan':
            message=scan(data['pauseAP'])
        elif section=='client':
            message=connect_client(fields,data)
        elif section=='mode':
            message=change_mode(data['apMode'])
        elif section in ('wifi','lan'):
            if not apply_hotspot(fields):
                message='Impostazioni salvate per il prossimo avvio dell’hotspot.'
            elif section=='wifi':
                message='Hotspot attivo. Rete verificata: '+data['ssid']+'.'
            else:
                message='Rete attiva su '+data['gateway']+'. Riconnetti i client per rinnovare il DHCP.'
        elif section=='lte':
            modify('lte',fields)
            require(profile('lte',list(fields))==fields)
            if 'lte' in nm('-g','NAME','con','show','--active').splitlines():
                if data['auto']:
                    if not run('nmcli','-w','30','con','up','lte',timeout=35,optional=True).strip():
                        message='APN salvato. Controlla la rete mobile.'
                else:
                    nm('con','down','lte')
            elif data['auto']:
                run('nmcli','-w','0','con','up','lte',optional=True)
                message='Profilo salvato. La connessione richiede una SIM attiva.'
        else:
            old=read_settings()
            run('timedatectl','set-timezone',data['zone'])
            try:
                run('timedatectl','set-ntp',str(data['ntp']).lower())
                current=read_settings()
                require(current['zone']==data['zone'] and current['ntp']==data['ntp'])
                message='Ora salvata. Fuso '+data['zone']+' · NTP '+('attivo' if data['ntp'] else 'disattivato')+'.'
            except Exception:
                run('timedatectl','set-ntp',str(old['ntp']).lower())
                run('timedatectl','set-timezone',old['zone'])
                raise
        job=dict(status='done',kind=section,message=message,id=job['id'])
    except Exception as exc:
        message=str(exc) if isinstance(exc,RuntimeError) else 'Operazione fallita. Controlla il dispositivo via USB.'
        job=dict(status='error',kind=section,message=message,id=job['id'])
    finally:
        job['finished']=time.monotonic()
        print('PepisGW',section,job['status'],flush=True)
        cached_at=0
        if section in coord.CHANGES:
            coord.link.release()
        lock.release()


def schedule(section, data):
    global job
    require(lock.acquire(timeout=4), 'Operazione in corso, riprova fra poco.')
    guarded=False
    try:
        if section in coord.CHANGES:
            coord.enter()
            guarded=True
        fields = verify(section,data)
        if guarded:
            ap=hotdns.PID.is_file()
            coord.guard(section,ap)
        job = dict(status='busy',kind=section,id=os.urandom(8).hex(),progress='Applicazione in corso…')
        threading.Thread(target=apply,args=(section,fields,data),daemon=True).start()
        return job
    except Exception:
        if guarded:
            coord.link.release()
        lock.release()
        raise
