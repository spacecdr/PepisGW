"""WAN policy for the UZ801. NetworkManager owns the links and main routes."""
from pathlib import Path
import json
import os
import socket
import ssl
import subprocess
import sys
import time

CONFIG = Path('/var/lib/pepispanel/wan.json')
STATUS = Path('/run/pepisgw-wan/status')
AP = Path('/run/nm-dnsmasq-wlan0.pid')
MODES = {'prefer-wifi': ('wifi','mobile'), 'prefer-mobile': ('mobile','wifi'),
         'wifi': ('wifi',), 'mobile': ('mobile',)}
NAMES = {'wifi':'Wi-Fi', 'mobile':'4G', '':'Solo rete locale'}
TABLE = '18560'
MARK = '0x54f1'
FAMILIES = ('-4','-6')


def write(path, data):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data))
    tmp.replace(path)


def read(path):
    try:
        data = json.loads(path.read_text())
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    return {}


def config():
    if not CONFIG.exists():
        return 'prefer-wifi','initial'
    c = read(CONFIG)
    if c.get('mode') not in tuple(MODES):
        return 'wifi','invalid'
    return c['mode'],c.get('revision','')


def status():
    mode,rev = config()
    s = read(STATUS)
    if s.get('revision') != rev or not 0 <= time.monotonic()-s.get('tick',-100) < 24:
        return dict(mode=mode, ready=False, active='', links={}, error='Stato WAN da verificare. Controlla il servizio da Recupero USB.')
    return s


def save(mode):
    old,old_rev = config()
    revision = os.urandom(8).hex()
    write(CONFIG,dict(mode=mode,revision=revision))
    for _ in range(70):
        time.sleep(.25)
        s = status()
        if s.get('revision') == revision:
            if s.get('ready') and not s.get('ap') and (len(MODES[mode])>1 or s.get('active')==mode):
                return 'Preferenza salvata. '+('Uscita · '+NAMES[s['active']]+'.' if s['active'] else 'Solo rete locale. Uscita richiesta assente.')
            break
    write(CONFIG,dict(mode=old,revision=old_rev))
    for _ in range(24):
        time.sleep(.25)
        if status().get('ready'):
            raise RuntimeError('Cambio WAN non confermato. Ripristinata la preferenza precedente.')
    raise RuntimeError('Preferenza precedente riscritta. Verifica il servizio da Recupero USB.')


def ip(*args):
    return subprocess.run(['ip',*args],check=True,capture_output=True,text=True,timeout=3).stdout


# Keep every more-specific main route (USB/AP, LAN, Docker and tunnel networks).
# The terminal rule also protects strict modes when the kernel removes a route.
# Tailscale's outer packets carry this mark. Direct them to the selected
# WAN before tailscaled's own main-table bypass (5210). Overlay stays on 52.
TS_MARK = '0x80000/0xff0000'
RULES = {
    5100: ('fwmark',TS_MARK,'lookup','main','suppress_prefixlength','0'),
    5101: ('fwmark',TS_MARK,'lookup',TABLE),
    5102: ('fwmark',TS_MARK,'unreachable'),
    17999: ('fwmark',MARK,'lookup','main'),
    18000: ('lookup','main','suppress_prefixlength','0'),
    18010: ('lookup',TABLE),
    18011: ('unreachable',)
}


def rules(remove=False):
    for family in FAMILIES:
        current = json.loads(ip('-j',family,'rule'))
        for pref,args in (reversed(RULES.items()) if remove else RULES.items()):
            found = [r for r in current if r.get('priority')==pref]
            if found:
                r = found[0]
                ts=r.get('fwmark') in (TS_MARK,'0x80000') and r.get('fwmask','0xff0000')=='0xff0000'
                if len(found)!=1 or not {
                    5100:ts and r.get('table')=='main' and r.get('suppress_prefixlen')==0,
                    5101:ts and str(r.get('table'))==TABLE,
                    5102:ts and r.get('action')=='unreachable',
                    17999:r.get('fwmark')==MARK and r.get('table')=='main',
                    18000:r.get('table')=='main' and r.get('suppress_prefixlen')==0,
                    18010:str(r.get('table'))==TABLE,
                    18011:r.get('action')=='unreachable'
                }[pref]:
                    raise RuntimeError('Priorità di routing già occupata')
            if bool(found)==remove:
                ip(family,'rule','del' if remove else 'add','pref',str(pref),*args)


def routes(ap):
    links,installed = {},{}
    for family in FAMILIES:
        rows = json.loads(ip('-j',family,'route','show','table','all','default'))
        for r in sorted(rows,key=lambda x:x.get('metric',0)):
            dev = r.get('dev','')
            path = (dev,r.get('gateway',''),r.get('prefsrc',''))
            table = str(r.get('table','main'))
            if table==TABLE:
                installed[family] = path
                continue
            if table!='main' or 'linkdown' in r.get('flags',[]) or r.get('type','unicast')!='unicast':
                continue
            if dev=='wlan0' and not ap:
                key = 'wifi'
            elif dev.startswith(('wwan','rmnet','ppp','wwp')):
                key = 'mobile'
            else:
                continue
            links.setdefault(key,{}).setdefault(family,path)
    # DHCP clients and NAT on this firmware use IPv4.
    return {k:v for k,v in links.items() if '-4' in v},installed


def apply_routes(link, installed):
    for family in FAMILIES:
        path = link.get(family)
        if path == installed.get(family):
            continue
        if not path:
            ip(family,'route','del','default','table',TABLE,'metric','42')
            continue
        dev,gw,src = path
        args = ['via',gw] if gw else []
        args += ['dev',dev]
        if gw:
            args += ['onlink']
        if src:
            args += ['src',src]
        ip(family,'route','replace','default',*args,'table',TABLE,'metric','42')


def guard_mobile(active):
    # A socket explicitly bound to a point-to-point device can bypass a missing
    # gateway. Allow only link setup and marked health probes on standby WWAN.
    table = 'inet pepisgw_wan'
    ruleset = ['add table '+table,'flush table '+table,
               'add chain '+table+' output { type filter hook output priority -5; policy accept; }']
    if active!='mobile':
        prefix = 'add rule '+table+' output '
        ruleset += [prefix+line for line in (
            'meta mark '+MARK+' accept',
            'udp sport 68 udp dport 67 accept',
            'udp sport 546 udp dport 547 accept',
            'icmpv6 type { nd-router-solicit, nd-neighbor-solicit, nd-neighbor-advert } accept',
            'oifname { "wwan*", "rmnet*", "ppp*", "wwp*" } drop')]
    subprocess.run(['nft','-f','-'],input='\n'.join(ruleset)+'\n',text=True,
                   check=True,capture_output=True,timeout=4)


def dns_policy(active,dual):
    # Reapply only to the current station, never edit a saved profile or the AP.
    import dbus
    bus = dbus.SystemBus()
    name = 'org.freedesktop.NetworkManager'
    nm = bus.get_object(name,'/org/freedesktop/NetworkManager')
    path = nm.GetDeviceByIpIface('wlan0',dbus_interface=name,timeout=3)
    dev = dbus.Interface(bus.get_object(name,path),name+'.Device')
    cfg,version = dev.GetAppliedConnection(0,timeout=3)
    if cfg.get('802-11-wireless',{}).get('mode')=='ap' or cfg['ipv4']['method']!='auto':
        return
    dirty = False
    for family in ('ipv4','ipv6'):
        if family not in cfg or cfg[family]['method']!='auto':
            continue
        for key,value in [('dns-priority',dbus.Int32(-90 if dual and active=='wifi' else 0)),
                          ('ignore-auto-dns',dbus.Boolean(dual and active=='mobile'))]:
            if cfg[family].get(key,0)!=value:
                cfg[family][key]=value
                dirty = True
    if dirty:
        dev.Reapply(cfg,version,0,timeout=4)


def check(dev):
    context = ssl.create_default_context()
    for addr in ('1.1.1.1','8.8.8.8'):
        try:
            with socket.socket() as sock:
                sock.settimeout(2.5)
                sock.setsockopt(socket.SOL_SOCKET,socket.SO_BINDTODEVICE,dev.encode()+b'\0')
                sock.setsockopt(socket.SOL_SOCKET,socket.SO_MARK,int(MARK,16))
                sock.connect((addr,443))
                with context.wrap_socket(sock,server_hostname=addr) as tls:
                    tls.sendall(f'HEAD / HTTP/1.1\r\nHost: {addr}\r\nConnection: close\r\n\r\n'.encode())
                    if tls.recv(128).startswith((b'HTTP/1.1 2',b'HTTP/1.1 3')):
                        return True
        except OSError:
            continue
    return False


class Policy:
    def __init__(self):
        self.active = ''
        self.guard = None
        self.health = {}
        self.last = {}
        self.links = {}
        self.order = ()
        self.pending = {}
        self.changed = 0
        self.reason = ''

    def update(self, mode, ap, links):
        order = MODES['mobile' if ap else mode]
        allowed = {k:links[k] for k in order if k in links}
        for key in MODES['prefer-wifi']:
            if allowed.get(key)!=self.links.get(key) or self.order!=order:
                self.health.pop(key,None)
                self.last.pop(key,None)
                if key in self.pending:
                    self.pending.pop(key).cancel()
        if self.order!=order:
            self.active = ''
        self.order,self.links = order,allowed

    def record(self,key,ok):
        count = self.health.get(key,0)
        self.health[key] = (max(0,count)+1 if ok else min(0,count)-1)
        self.last[key] = (time.monotonic(),int(time.time()))

    def choose(self):
        main = self.order[0]
        other = self.order[-1]
        hits = self.health.get(main,0)
        spare = self.health.get(other,0)
        if not self.links:
            return '', 'Nessuna uscita disponibile'
        if len(self.order)==1:
            return main,'Unica uscita consentita'
        if main not in self.links:
            return other, NAMES[main]+' senza collegamento'
        if other in self.links:
            if self.active==other and hits<2 and not (spare<=-2 and hits>0):
                return other, 'In attesa di conferma sulla linea preferita'
            if hits<=-2 and spare>0:
                return other, 'Due verifiche fallite su '+NAMES[main]
        return main, 'Ritorno alla linea preferita' if self.active==other else 'Linea preferita'

    def probes(self,pool):
        main = self.order[0]
        for key,link in self.links.items():
            task = self.pending.get(key)
            if task:
                if task.done():
                    self.record(key,task.result())
                    del self.pending[key]
                continue
            if key!=main and self.active!=key and self.health.get(main,0)>-2:
                self.health.pop(key,None)
                self.last.pop(key,None)
                continue
            hits = self.health.get(key,0)
            delay = 8 if hits==-1 or (hits==1 and key!=self.active) else 60 if key=='mobile' else 25
            if key not in self.last or time.monotonic()-self.last[key][0]>=delay:
                self.pending[key] = pool.submit(check,link['-4'][0])

    def step(self,pool):
        mode,rev = config()
        ap = AP.is_file()
        links,installed = routes(ap)
        self.update(mode,ap,links)
        self.probes(pool)
        active,reason = self.choose()
        selected = links.get(active,{})
        if active!=self.guard:
            guard_mobile(active)
            self.guard=active
        if selected!=installed:
            apply_routes(selected,installed)
            if routes(ap)[1]!=selected:
                raise RuntimeError('Rotte WAN non confermate')
        if not self.changed or self.active!=active or getattr(self,'settings',None)!=(mode,ap):
            self.changed = int(time.time())
            self.reason = ('Hotspot · ' if ap else '')+reason
            self.settings = mode,ap
            self.active = active
            print('WAN',mode,NAMES[active],self.reason)
        dns = (active,links.get('wifi',{}).get('-4'),len(links)==2)
        warning = ''
        if dns!=getattr(self,'dns',None) or time.monotonic()-self.dns_time>60:
            if 'wifi' in links:
                try:
                    dns_policy(active,len(links)==2)
                except Exception:
                    warning = 'DNS automatici da verificare su questa uscita.'
            self.dns,self.dns_time,self.warning = dns,time.monotonic(),warning
        info = {k:dict(dev=v['-4'][0],gateway=v['-4'][1],checked=self.last.get(k,(0,0))[1],
                       online=self.health[k]>0 if k in self.health else None) for k,v in links.items()}
        if rev=='invalid':
            warning = 'Configurazione non leggibile. Selezionato solo Wi-Fi per precauzione.'
        write(STATUS,dict(ready=True,mode=mode,ap=ap,revision=rev,active=active,links=info,
                          reason=self.reason,changed=self.changed,backup=bool(active and active!=self.order[0]),
                          error=warning or self.warning,tick=time.monotonic()))


def main():
    from concurrent.futures import ThreadPoolExecutor
    policy = Policy()
    last_error = None
    next_rules = 0
    with ThreadPoolExecutor(max_workers=2) as pool:
        while True:
            try:
                if time.monotonic()>=next_rules:
                    rules()
                    next_rules=time.monotonic()+30
                policy.step(pool)
                last_error = None
            except Exception as e:
                if last_error!=str(e):
                    print('WAN errore',str(e),getattr(e,'stderr',''))
                    last_error=str(e)
                mode,rev=config()
                write(STATUS,dict(mode=mode,revision=rev,ready=False,active='',links={},tick=time.monotonic(),
                                  error='Errore di routing. Verifica il registro WAN e riavvia da Recupero USB.'))
            time.sleep(3)


if __name__=='__main__':
    if sys.argv[1:]==['prepare']:
        rules()
    else:
        main()
