"""PepisGW telemetry. Raw samples are kept in RAM, minute averages on disk."""
from collections import deque
from contextlib import closing
from functools import lru_cache
import ipaddress
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import threading
import time

from device import DATA, require, run

DB = DATA/'traffic.sqlite'
DAY = 86400
recent = deque(maxlen=301)
guard = threading.Lock()
fault = ''
log_slots = threading.BoundedSemaphore(2)


def counters():
    result = {}
    for line in Path('/proc/net/dev').read_text().splitlines()[2:]:
        name, values = line.rsplit(':', 1)
        n = list(map(int, values.split()))
        result[name.strip()] = n[:4]+n[8:12]
    return result


def rates(old, new, interval):
    return {name: [round(8*max(0, values[i]-old[name][i])/interval) for i in (0, 4)]
            for name, values in new.items() if name in old}


def store(stamp, totals):
    with closing(sqlite3.connect(DB, timeout=3)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS traffic (ts INTEGER PRIMARY KEY, payload TEXT)')
        db.execute('DELETE FROM traffic WHERE ts < ? OR ts > ?', (stamp-7*DAY, stamp+60))
        db.execute('INSERT OR REPLACE INTO traffic VALUES(?, ?)', (stamp, json.dumps(totals, separators=(',',':'))))


def sample():
    global fault
    last = base = counters()
    prev = start = time.monotonic()
    while True:
        time.sleep(2)
        try:
            now, ts, new = time.monotonic(), int(time.time()), counters()
            point = rates(last, new, now-prev)
            with guard:
                if recent and ts < recent[-1][0]:
                    recent.clear()
                recent.append((ts, point))
            prev, last = now, new
            if now-start >= 60:
                totals = rates(base, new, now-start)
                start, base = now, new
                store(ts, totals)
                fault = ''
        except Exception as exc:
            fault = 'Registrazione dello storico interrotta. Nuovo tentativo automatico.'
            print('Statistiche', type(exc).__name__, flush=True)


def links():
    addresses = json.loads(run('ip', '-j', 'addr'))
    routes = json.loads(run('ip', '-j', '-4', 'route', 'show', 'default'))
    raw = counters()
    with guard:
        points = list(recent)[-31:]
    result = []
    for item in addresses:
        name = item['ifname']
        if name not in raw:
            continue
        ips = [a['local']+'/'+str(a['prefixlen']) for a in item['addr_info'] if 'local' in a]
        gateway = next((r.get('gateway', 'diretto') for r in routes if r.get('dev') == name), '')
        result.append(dict(name=name, up='LOWER_UP' in item['flags'], mac=item.get('address',''),
                           mtu=item['mtu'], ips=ips, gateway=gateway, counts=raw[name],
                           trend=[p[name] for _, p in points if name in p]))
    return sorted(result, key=lambda a: (not a['up'], not a['gateway'], a['name'] not in ('wlan0','usb0','usb1'), a['name']=='lo', a['name']))


def integer(value, low, high):
    require(type(value) is int and low <= value <= high)
    return value


@lru_cache(maxsize=3)
def history(name, revision):
    # A live graph must not decode a whole week every two seconds.
    points = []
    with closing(sqlite3.connect(DB, timeout=2)) as db:
        for ts, val in db.execute('SELECT ts,payload FROM traffic ORDER BY ts'):
            pair = json.loads(val).get(name)
            if pair:
                points.append([ts, *pair])
    return points


def traffic(args):
    name = args.get('iface', '')
    require(isinstance(name, str) and len(name) <= 16)
    now = int(time.time())
    span = integer(args.get('span', 300), 30, DAY*7)
    end = integer(args.get('end', 0), 0, 2**40) or now
    end = min(now, max(now-7*DAY+span, end))
    start = end-span
    with guard:
        live = list(recent)
    first = live[0][0] if live else now+1
    items = links()
    if items and not any(i['name']==name for i in items):
        name = items[0]['name']
    points = []
    if start < first and DB.is_file() and DB.stat().st_size:
        past = history(name, DB.stat().st_mtime_ns)
        points = [p for p in past if start <= p[0] <= end and p[0]<first]
    points.extend([ts,*p[name]] for ts,p in live if start <= ts <= end and name in p)
    # Downsample long intervals into pixel-sized buckets.
    if len(points)>600:
        groups = {}
        for ts, rx, tx in points:
            key = (ts-start)*500//span
            bucket = groups.setdefault(key, [ts,0,0,0])
            bucket[1] += rx
            bucket[2] += tx
            bucket[3] += 1
        points = [[ts,rx//n,tx//n] for ts,rx,tx,n in groups.values()]
    return dict(links=items, iface=name, start=start, end=end, now=now, points=points, warning=fault)


def clean(text):
    text = bytes(text).decode('utf8','replace') if isinstance(text,list) else str(text)
    text = re.sub(r'https://login\.tailscale\.com/\S+|tskey-[\w-]+','[autorizzazione omessa]',text)
    text = re.sub(r'(?im)\b(password|passwd|passphrase|psk|secret|access_token|token|authorization|cookie|api[_-]?key)\b["\x27 \t]*(?:[:=]|\s)\s*.*', r'\1 = [omesso]', text)
    return re.sub(r'(://)[^/\s@]+@', r'\1[omesso]@', text)


def journal(args):
    priority = integer(args.get('priority',7), 0, 7)
    size = integer(args.get('size',10), 1, 80)
    query = args.get('query','').strip()
    require(len(query)<=80 and (not query or query.isprintable()))
    cursor = args.get('cursor','')
    require(isinstance(cursor,str) and re.fullmatch(r'[a-z0-9;=._-]{0,512}',cursor))
    cmd = ['journalctl','--quiet','--no-pager','-r','-n',str(size+2),'-o','json','-p',str(priority),
           '--output-fields=MESSAGE,PRIORITY,SYSLOG_IDENTIFIER,_SYSTEMD_UNIT,_TRANSPORT']
    boot=args.get('boot','')
    if boot:
        require(type(boot) is str and re.fullmatch('[a-f0-9]{32}',boot))
        cmd.append('--boot='+boot)
    if query:
        cmd.extend(['--case-sensitive=no','--grep='+re.escape(query)])
    if cursor:
        cmd.append('--cursor='+cursor)
    if not log_slots.acquire(False):
        raise ValueError('Registro occupato. Riprova tra poco.')
    try:
        result = subprocess.run(cmd, capture_output=True, timeout=16)
        require(result.returncode==0 or (query and result.returncode==1 and not result.stderr),
                'Pagina non disponibile. Torna agli eventi recenti.')
        lines = result.stdout.splitlines()
    except subprocess.TimeoutExpired:
        raise ValueError('Ricerca troppo lunga. Prova con un filtro di gravità.')
    finally:
        log_slots.release()
    events = []
    for line in lines:
        row = json.loads(line)
        if row.get('__CURSOR') == cursor and not args.get('inclusive'):
            continue
        src = row.get('SYSLOG_IDENTIFIER') or row.get('_SYSTEMD_UNIT') or row.get('_TRANSPORT') or 'sistema'
        events.append([row['__CURSOR'], int(row['__REALTIME_TIMESTAMP'])//1000, int(row.get('PRIORITY',6)),
                       str(src), str(row.get('_SYSTEMD_UNIT','')), clean(row.get('MESSAGE') or '[messaggio binario o esteso]')[:4096]])
    return dict(events=events[:size], more=len(events)>size)


def inventory(args):
    iface = args.get('iface','')
    info = links()
    require(not iface or any(i['name']==iface for i in info))
    try:
        net = ipaddress.ip_network(args['network'].strip(),strict=False) if args.get('network') else None
    except ValueError:
        raise ValueError('Usa una rete come 192.168.1.0/24 o 192.168.1.0/255.255.255.0.')
    seen = {}
    for entry in json.loads(run('ip','-j','neigh','show')):
        address, name = entry['dst'], entry.get('dev','')
        if not entry.get('lladdr'):
            continue
        seen[name,address] = [entry['lladdr'], ', '.join(entry.get('state',[])), '']
    for path in Path('/var/lib/NetworkManager').glob('dnsmasq-*.leases'):
        name = path.stem[8:]
        for line in path.read_text().splitlines():
            p = line.split()
            if len(p)>=4 and p[0].isdigit() and (int(p[0])==0 or int(p[0])>time.time()):
                seen.setdefault((name,p[2]), [p[1],'DHCP',''])[2] = p[3] if p[3]!='*' else ''
    hosts = [[n,a,*values] for (n,a),values in seen.items()
             if (not iface or n==iface) and (net is None or ipaddress.ip_address(a) in net)]
    addresses = {ip.split('/')[0] for i in info if not iface or i['name']==iface for ip in i['ips']}
    ports = []
    for line in run('ss','-H','-lntup').splitlines():
        p = line.split(None,6)
        if len(p)<6:
            continue
        host, _, port = p[4].rpartition(':')
        addr, _, dev = host.strip('[]').partition('%')
        if iface and (dev and dev!=iface or addr not in ('*','0.0.0.0','::') and addr not in addresses):
            continue
        proc = re.search(r'"([^"]+)"',p[6]) if len(p)>6 else None
        ports.append([p[0].upper(),port,host,proc[1] if proc else '—'])
    return dict(hosts=hosts, ports=sorted(ports,key=lambda p:int(p[1]) if p[1].isdigit() else 0))
