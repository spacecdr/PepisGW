"""Hotspot configuration, zone renderer and DHCP lease reconciliation."""
import ipaddress as ip
import json
import os
from pathlib import Path
import re
import subprocess as sp
import tempfile
import time
import socket
import fcntl
import struct

CONFIG=Path('/var/lib/pepispanel/hotspot.json')
DHCP=Path('/etc/NetworkManager/dnsmasq-shared.d/pepisgw-hotspot.conf')
LEASES=Path('/var/lib/NetworkManager/dnsmasq-wlan0.leases')
PID=Path('/run/nm-dnsmasq-wlan0.pid')
RUNTIME=Path('/run/pepisgw-dns')
USB=ip.IPv4Interface('192.168.5.1/24')
USB_PIDS={p:Path('/run/nm-dnsmasq-'+p+'.pid') for p in ('usb0','usb1')}
USB_LEASES={p:LEASES.with_name('dnsmasq-'+p+'.leases') for p in USB_PIDS}
HOSTS=DHCP.with_name('.pepisgw-hosts')
LABEL=r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?'
MAC=r'(?:[0-9a-f]{2}:){5}[0-9a-f]{2}'


def check(ok,msg='Controlla i valori DHCP e DNS.'):
    if not ok:
        raise ValueError(msg)


def defaults():
    return dict(rev=0,interface='192.168.4.1/24',usbDNS='never',advertised=[],clientProfile='',bind=False,provider=True,manual=[],forwarders=['8.8.8.8','8.8.4.4'],
                domain='openstick.lab',leases=[],ptr=[],zones=[dict(name='openstick.lab',ns='ns1.openstick.lab',
                mail='hostmaster.openstick.lab',ttl=300,refresh=3600,retry=600,expire=604800,minimum=60,records=[])])


def load():
    return dict(defaults(),**json.loads(CONFIG.read_text())) if CONFIG.exists() else defaults()


def write(path,text,mode=0o600):
    tmp=path.with_name('.'+path.name+'.tmp')
    tmp.write_text(text)
    os.chmod(tmp,mode)
    tmp.replace(path)


def dnsname(s):
    check(type(s) is str and 0<len(s)<=230 and all(re.fullmatch(LABEL,p) for p in s.split('.')),
          'Nome DNS non valido. Usa etichette minuscole separate da punti.')
    return s


def number(n,low=1,high=2147483647):
    check(type(n) is int and low<=n<=high,'Valore numerico fuori intervallo.')
    return n


def rdata(t,value):
    check(type(value) is str and 1<=len(value.encode())<=250 and value.isprintable(),'Valore del record non valido.')
    if t in ('A','AAAA'):
        addr=ip.ip_address(value)
        check(addr.version==(4 if t=='A' else 6),'Controlla la famiglia dell’indirizzo.')
        return str(addr)
    if t in ('NS','CNAME','PTR'):
        return dnsname(value.rstrip('.'))+'.'
    if t=='TXT':
        return '"'+value.replace('\\','\\\\').replace('"','\\"')+'"'
    parts=value.split()
    if t in ('MX','SRV'):
        check(len(parts)==(2 if t=='MX' else 4),'Controlla priorità, eventuali peso e porta, e destinazione.')
        nums=[str(number(int(n),0,65535)) for n in parts[:-1]]
        return ' '.join(nums+[dnsname(parts[-1].rstrip('.'))+'.'])
    if t=='CAA':
        check(re.fullmatch(r'(?:0|128) (?:issue|issuewild|iodef) [a-zA-Z0-9:/@._+-]+',value),'Esempio CAA valido · 0 issue letsencrypt.org')
        return ' '.join(parts[:2])+' "'+parts[2]+'"'
    raise ValueError('Tipo di record non supportato.')


def lan(c):
    return ip.IPv4Interface(c['interface'])


def hostip(addr,gw):
    return addr in gw.network and addr not in (gw.ip,gw.network.network_address,gw.network.broadcast_address)


def validate(c,gw):
    check(type(c['bind']) is bool and type(c['provider']) is bool)
    check(type(c['zones']) is list and 1<=len(c['zones'])<=16,'Configura da 1 a 16 zone.')
    check(type(c['leases']) is list and len(c['leases'])<=128,'Massimo 128 prenotazioni.')
    for key in ('forwarders','manual'):
        values=c[key]
        check(type(values) is list and len(values)<=4 and len(set(values))==len(values))
        check(values or (key=='manual' and c['provider']),'Indica almeno un DNS a monte.')
        for s in values:
            addr=ip.IPv4Address(s)
            check(str(addr)==s and not (addr==gw.ip or addr.is_loopback or addr.is_multicast or
                  addr.is_unspecified or addr.is_reserved or addr.is_link_local or s=='192.168.5.1'),
                  'DNS a monte non valido. Evita il router stesso.')
    check(c['usbDNS'] in ('always','never'))
    check(type(c['advertised']) is list and len(c['advertised'])<=2 and len(set(c['advertised']))==len(c['advertised']))
    for s in c['advertised']:
        addr=ip.IPv4Address(s)
        check(str(addr)==s and not (addr.is_multicast or addr.is_reserved or addr.is_unspecified or
              addr.is_loopback or addr.is_link_local),'DNS proposto dal DHCP non valido.')
    check(not c['clientProfile'] or re.fullmatch('[a-f0-9-]{36}',c['clientProfile']))
    check(not c['bind'] or len(c['domain'])<=180)
    macs=set()
    addresses=set()
    hosts=set()
    for item in c['leases']:
        mac,addr,host=item['mac'],ip.IPv4Address(item['ip']),item['name']
        check(re.fullmatch(MAC,mac) and not int(mac[:2],16)&1 and mac!='00:00:00:00:00:00','Indirizzo MAC non valido.')
        scope=item.setdefault('scope','ap')
        check(scope in ('ap','usb'))
        check(str(addr)==item['ip'] and hostip(addr,USB if scope=='usb' else gw),'IP riservato fuori rete o già usato dal router.')
        check(not host or re.fullmatch(LABEL,host),'Usa un nome DHCP semplice, senza punti.')
        check((scope,mac) not in macs and addr not in addresses and (not host or host not in hosts),
              'MAC, IP e nome delle prenotazioni devono essere univoci.')
        macs.add((scope,mac));addresses.add(addr);hosts.add(host)
    check(type(c['ptr']) is list and len(c['ptr'])<=256)
    pinned=set()
    for entry in c['ptr']:
        addr=ip.ip_address(entry['ip'])
        check(str(addr) not in pinned,'Esiste già un PTR manuale per questo IP.')
        entry['ip']=str(addr)
        pinned.add(str(addr))
        dnsname(entry['name'])
        number(entry['ttl'],0)
    linked=set()
    zones=set()
    for z in c['zones']:
        name=dnsname(z['name'])
        check(name not in zones and not name.endswith(('.in-addr.arpa','.ip6.arpa')) and name not in ('in-addr.arpa','ip6.arpa'),
              'Zona duplicata o riservata alla risoluzione inversa automatica.')
        zones.add(name)
        dnsname(z['ns']);dnsname(z['mail'])
        for key in ('refresh','retry','expire','minimum','ttl'):
            number(z[key])
        check(z['expire']>z['refresh']+z['retry'],'Scadenza SOA troppo breve.')
        check(type(z['records']) is list and len(z['records'])<=256)
        entries={}
        for r in z['records']:
            owner,t=r['owner'],r['type']
            check(owner=='@' or (len(owner)+len(name)<253 and all(re.fullmatch('_?'+LABEL,a) for a in owner.split('.'))),
                  'Indica @ o un nome relativo alla zona.')
            number(r['ttl'],0)
            value=rdata(t,r['value'])
            check(type(r.get('ptr',False)) is bool)
            if r.get('ptr'):
                check(t in ('A','AAAA') and value not in linked,'Collega un solo nome automatico per ogni IP.')
                dnsname(name if owner=='@' else owner+'.'+name)
                linked.add(value)
            old=entries.setdefault(owner,[])
            check((t,value) not in old,'Record già esistente.')
            check(not (t=='CNAME' and (old or owner=='@')) and not any(k=='CNAME' for k,v in old),
                  'Un alias CNAME deve essere l’unico record del nome.')
            old.append((t,value))
        if name==c['domain']:
            check(not (hosts & set(entries)) and 'ns1' not in hosts,'Nome DHCP già riservato dal DNS.')
    check(c['domain'] in zones,'Seleziona una zona esistente per il DHCP.')
    c['interface']=str(gw)
    return c


def hosts(c):
    lines=[]
    for r in c['leases']:
        fields=['tag:!wlan0' if r.get('scope')=='usb' else 'tag:wlan0',r['mac'],r['ip']]
        if r['name']:
            fields.append(r['name'])
        lines.append(','.join(fields))
    return ''.join(line+'\n' for line in lines)


def reservations(c):
    text=''.join('dhcp-host='+line+'\n' for line in hosts(c).splitlines())
    if c['bind']:
        text+='dhcp-option=tag:wlan0,option:domain-name,'+c['domain']+'\n'
    return text


def interfaces(c):
    result={}
    for port,(path,gw) in {'wlan0':(PID,lan(c)),**{p:(pid,USB) for p,pid in USB_PIDS.items()}}.items():
        try:
            pid=int(path.read_text())
            cmd=Path('/proc',str(pid),'cmdline').read_bytes().split(b'\0')
            if b'--listen-address='+str(gw.ip).encode() in cmd and b'dnsmasq' in cmd[0]:
                result[port]=(pid,gw)
        except (OSError,ValueError):
            continue
    return result


def wifi_client():
    # Bind permission follows one saved NetworkManager profile, never an arbitrary SSID.
    try:
        index=socket.if_nametoindex('wlan0')
        data=Path('/run/NetworkManager/devices',str(index)).read_text().splitlines()
        active=next(line.split('=',1)[1] for line in data if line.startswith('connection-uuid='))
        if not active or active!=CONFIG.with_name('client').read_text().strip() or PID.exists():
            return None
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
            req=struct.pack('256s',b'wlan0')
            def query(code):
                return socket.inet_ntoa(fcntl.ioctl(sock.fileno(),code,req)[20:24])
            addr=ip.IPv4Interface(query(0x8915)+'/'+query(0x891b))
        if addr.ip.is_link_local or addr.network.overlaps(USB.network) or addr.network.prefixlen<8:
            return None
        return active,addr
    except (OSError,ValueError,StopIteration):
        return None


def listeners(c):
    result=interfaces(c)
    if c['bind'] and c['clientProfile'] and 'wlan0' not in result:
        pair=wifi_client()
        if pair and pair[0]==c['clientProfile'] and str(pair[1].ip) not in c['forwarders']:
            result['wlan0']=pair
    return result


def clients(c,now=None):
    now=int(time.time()) if now is None else now
    rows=[]
    for port,(_,gw) in interfaces(c).items():
        path=LEASES if port=='wlan0' else USB_LEASES[port]
        try:
            lines=path.read_text(errors='replace').splitlines()
        except OSError:
            continue
        for line in lines:
            fields=line.split()
            if len(fields)<4:
                continue
            exp,mac,s,host=fields[:4]
            try:
                if not hostip(ip.IPv4Address(s),gw) or (int(exp) and int(exp)<=now) or not re.fullmatch(MAC,mac):
                    continue
            except ValueError:
                continue
            rows.append(dict(mac=mac,ip=s,name=host.lower() if re.fullmatch(LABEL,host.lower()) else '',
                             scope='ap' if port=='wlan0' else 'usb',expires=int(exp)))
    return rows


def records(c,live):
    zone=next(z for z in c['zones'] if z['name']==c['domain'])
    used={r['owner'] for r in zone['records']}|{'ns1'}
    result=[]
    taken=set()
    for item in c['leases']+live:
        if item['ip'] in taken or any(r['mac']==item['mac'] and r.get('scope','ap')==item.get('scope','ap') for r in result):
            continue
        name=item['name']
        if not name or name in used:
            name='dhcp-'+item['mac'].replace(':','')
        if name in used:
            name+='-'+item.get('scope','ap')
        if name in used:
            continue
        taken.add(item['ip']);used.add(name)
        result.append(dict(item,name=name))
    return result


def reverse(c,live):
    items={}
    def add(addr,name,ttl,source):
        addr=ip.ip_address(addr)
        parts=addr.reverse_pointer.split('.')
        pos=1 if addr.version==4 else 16
        items[str(addr)]=dict(ip=str(addr),name=name,ttl=ttl,source=source,
                              owner='.'.join(parts[:pos]),zone='.'.join(parts[pos:]))
    for row in records(c,live):
        add(row['ip'],row['name']+'.'+c['domain'],30,'DHCP')
    for zone in c['zones']:
        for row in zone['records']:
            if row.get('ptr'):
                label='' if row['owner']=='@' else row['owner']+'.'
                add(row['value'],label+zone['name'],row['ttl'],row['type'])
    for row in c['ptr']:
        add(row['ip'],row['name'],row['ttl'],'Manuale')
    return list(items.values())


def soa(z,serial):
    return (f"$TTL {z['ttl']}\n@ IN SOA {z['ns']}. {z['mail']}. ( {serial} {z['refresh']} "
            f"{z['retry']} {z['expire']} {z['minimum']} )\n@ IN NS {z['ns']}.\n")


def render(c,live,folder,serial,listeners=None):
    gw=lan(c)
    auto=records(c,live)
    sources={}
    for z in c['zones']:
        name=z['name']
        text=soa(z,serial)
        if z['ns']=='ns1.'+name and not any(r['owner']=='ns1' and r['type']=='A' for r in z['records']):
            for item in (listeners or [gw]):
                text+=f'ns1 IN A {item.ip}\n'
        for r in z['records']:
            text+=f"{r['owner']} {r['ttl']} IN {r['type']} {rdata(r['type'],r['value'])}\n"
        if name==c['domain']:
            for r in auto:
                text+=f"{r['name']} 30 IN A {r['ip']}\n"
        sources[name]=text
    primary=next(z for z in c['zones'] if z['name']==c['domain'])
    sources[gw.ip.reverse_pointer.split('.',1)[1]]=soa(primary,serial)
    for r in reverse(c,live):
        sources.setdefault(r['zone'],soa(primary,serial))
        sources[r['zone']]+=f"{r['owner']} {r['ttl']} IN PTR {r['name']}.\n"
    sources.setdefault(USB.ip.reverse_pointer.split('.',1)[1],soa(primary,serial))
    upstream=' '.join(s+';' for s in c['forwarders'])
    listeners=listeners or [gw,USB]
    addresses=' '.join(str(item.ip)+';' for item in listeners)
    clients_acl=' '.join(str(item.network)+';' for item in listeners)
    conf=f"""options {{
 directory "{folder}/work";
 listen-on port 1053 {{ {addresses} }};
 listen-on-v6 {{ none; }};
 allow-query {{ {clients_acl} }};
 allow-recursion {{ {clients_acl} }};
 allow-transfer {{ none; }};
 recursion yes;
 forward only;
 forwarders {{ {upstream} }};
 max-cache-size 8M;
 recursive-clients 100;
 dnssec-validation auto;
 managed-keys-directory "{folder}/work";
 pid-file none;
 session-keyfile none;
 notify no;
 version none;
}};
controls {{}};
"""
    for index,(name,text) in enumerate(sorted(sources.items())):
        path=folder/('db'+str(index))
        write(path,text,0o644)
        conf+=f'zone "{name}" {{ type primary; file "{path}"; }};\n'
    write(folder/'named.conf',conf,0o644)
    result=sp.run(['named-checkconf','-z',folder/'named.conf'],capture_output=True,timeout=10)
    if result.returncode:
        print((result.stdout+result.stderr).decode(errors='replace')[-600:],flush=True)
        raise ValueError('BIND ha rifiutato la zona. Controlla SOA, NS, alias e nomi dei record.')


def prepare(data,gw):
    old=load()
    check(data['rev']==old['rev'],'Configurazione già modificata. Ricarica le impostazioni DNS.')
    c=validate({key:data[key] for key in defaults()},gw)
    if c['clientProfile'] and c['clientProfile']!=old['clientProfile']:
        pair=wifi_client()
        check(c['bind'] and pair and c['clientProfile']==pair[0],
              'Abilita BIND dalla rete Wi-Fi client che desideri autorizzare.')
    pair=wifi_client()
    if pair:
        check(str(pair[1].ip) not in c['forwarders']+c['manual'],'Il DNS a monte non può essere la chiavetta stessa.')
    c['rev']=max(old['rev']+1,int(time.time()))
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        (folder/'work').mkdir()
        render(c,clients(c),folder,c['rev'])
    return c


def summary(gw,active):
    c=load()
    c['interface']=str(gw)
    live=clients(c)
    try:
        status=json.loads((RUNTIME/'status').read_text())
    except (OSError,ValueError):
        status={}
    pair=wifi_client()
    return dict(config=c,live=live,reverse=reverse(c,live),automatic=records(c,live),status=status,
                currentProfile=pair[0] if pair else '',addresses=[str(addr.ip) for _,addr in listeners(c).values()])
