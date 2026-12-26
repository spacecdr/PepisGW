"""Independent, bounded diagnostic history. No credentials, packet contents or raw logs."""
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import threading
import time
import sys
import wan

ROOT=Path('/var/lib/pepisgw-history')
BOOT=Path('/proc/sys/kernel/random/boot_id').read_text().strip().replace('-','')
KEEP=8
LIMIT=256*1024
UNITS=('pepispanel','pepisgw-wan','pepisgw-dns','pepisgw-awake','NetworkManager','ModemManager','ssh','docker','tailscaled')
PATTERNS=[
 ('Memoria esaurita',r'out of memory:|oom-kill:|oom-killer|killed process \d+'),
 ('Errore disco o filesystem',r'EXT4-fs error|mmcblk.+error|I/O error|remounting filesystem read-only|no space left on device'),
 ('Blocco kernel o watchdog',r'kernel panic|soft lockup|hard lockup|watchdog: BUG|blocked for more than|Oops:'),
 ('Temperatura critica',r'critical temperature|thermal shutdown|thermal throttling'),
 ('Errore radio',r'firmware crash|firmware failed|wcn36xx.*(error|timeout)|remoteproc.*crash'),
 ('Servizio terminato con errore',r'main process exited|failed with result|segfault at'),
 ('Recupero USB',r'Collegamento USB reinizializzato'),
 ('Arresto richiesto',r'Reached target .*Shutdown|systemd-shutdown|system is powering down|system is rebooting|Shutting down\.')
]
reports=threading.BoundedSemaphore(1)


def text(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return ''


def cmd(*args):
    return subprocess.run(args,capture_output=True,text=True,timeout=10).stdout


def services():
    rows=cmd('systemctl','show','-p','Id,ActiveState,NRestarts',*[n+'.service' for n in UNITS])
    states={}
    for group in rows.strip().split('\n\n'):
        data=dict(x.split('=',1) for x in group.splitlines() if '=' in x)
        if 'Id' in data:
            states[data['Id'].removesuffix('.service')]=data.get('ActiveState','?')+'/'+data.get('NRestarts','0')
    return states


def responsive():
    # Separate heartbeat for each listener. Stored in tmpfs.
    result={}
    for name in ('usb0','usb1','wlan0','tailscale0'):
        if not Path('/sys/class/net',name).exists():
            continue
        try:
            age=time.monotonic()-float(text('/run/pepisgw-panel/'+name))
            result[name]='ok' if 0<=age<25 else 'in ritardo'
        except ValueError:
            result[name]='in attesa'
    return result


def sample():
    s=wan.status()
    devices={i.name:text(i/'operstate') for i in Path('/sys/class/net').iterdir()
             if i.name.startswith(('usb','wlan','wwan','rmnet','tailscale','docker'))}
    mem={l.split(':')[0]:int(l.split()[1])//1024 for l in text('/proc/meminfo').splitlines() if ':' in l}
    disk=os.statvfs('/')
    temp=text('/sys/class/thermal/thermal_zone0/temp')
    usb=text('/sys/class/udc/ci_hdrc.0/state')
    listeners=responsive()
    status=dict(usb=usb,net=devices,web=listeners,wan=s.get('active') or 'locale',ready=s.get('ready'),
                online=s['links'].get(s['active'],{}).get('online'),mode=s['mode'],ap=wan.AP.is_file(),
                dns=wan.read(Path('/run/pepisgw-dns/status')).get('mode','?'),services=services())
    measures=dict(ramMiB=mem.get('MemAvailable'),swapMiB=mem.get('SwapFree'),
                  freeMiB=disk.f_bavail*disk.f_frsize//1048576,
                  tempC=round(int(temp)/1000) if temp.isdigit() else None,
                  load=text('/proc/loadavg').split()[:3],
                  watchdog=text('/sys/class/watchdog/watchdog0/bootstatus'),
                  pstore=sum(1 for p in Path('/sys/fs/pstore').glob('*') if p.is_file()))
    status['alerts']=[name for name,test in [('RAM',mem.get('MemAvailable',100)<20),
        ('disco',measures['freeMiB']<128),('pannello','in ritardo' in listeners.values()),('temperatura',(measures['tempC'] or 0)>=80)] if test]
    return status,measures


def append(event,status,values):
    dest=ROOT/(BOOT+'.jsonl')
    if dest.exists() and dest.stat().st_size>=LIMIT:
        dest.replace(dest.with_suffix('.old'))
    row=dict(time=int(time.time()),uptime=int(time.monotonic()),event=event,**status,**values)
    with dest.open('ab') as f:
        f.write((json.dumps(row,separators=(',',':'))+'\n').encode())
        f.flush()
        os.fsync(f.fileno())


def main():
    stop=threading.Event()
    signal.signal(signal.SIGTERM,lambda *_:stop.set())
    previous=None
    last=0
    files=sorted(ROOT.glob('*.jsonl'),key=lambda f:f.stat().st_mtime,reverse=True)
    for f in [p for p in files if p.stem!=BOOT][KEEP-1:]:
        f.unlink(missing_ok=True)
        f.with_suffix('.old').unlink(missing_ok=True)
    while not stop.is_set():
        try:
            current,values=sample()
            now=time.monotonic()
            diff=[k for k in current if previous and current[k]!=previous[k]]
            if not previous or diff or now-last>=300:
                event='Avvio registratore' if not previous else 'Variazione · '+', '.join(diff) if diff else 'Campione'
                append(event,current,values)
                if event!='Campione':
                    print(event,'USB',current['usb'],'WAN',current['wan'],'Internet',current['online'],'avvisi',current['alerts'])
                last=now
                previous=current
        except Exception as e:
            print('Registrazione non riuscita',type(e).__name__)
        stop.wait(10)
    event='Arresto sistema' if cmd('systemctl','is-system-running').strip()=='stopping' else 'Arresto registratore'
    if previous:
        append(event,previous,values)


def boots():
    rows=json.loads(cmd('journalctl','--list-boots','-o','json','--no-pager') or '[]')[-KEEP:]
    result=[dict(id=r['boot_id'],index=r['index'],start=int(r['first_entry'])//1000000,
                 end=int(r['last_entry'])//1000000) for r in reversed(rows)]
    for f in sorted(ROOT.glob('*.jsonl'),key=lambda x:x.stat().st_mtime,reverse=True):
        if re.fullmatch('[a-f0-9]{32}',f.stem) and all(r['id']!=f.stem for r in result):
            result.append(dict(id=f.stem,index=None,start=0,end=int(f.stat().st_mtime)))
    return result


def events(boot):
    rows=[]
    for ext in ('.old','.jsonl'):
        for line in text(ROOT/(boot+ext)).splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    return rows


def diagnose(data):
    if not reports.acquire(False):
        raise ValueError('Analisi già in corso.')
    try:
        options=boots()
        boot=data.get('boot') or BOOT
        chosen=next((x for x in options if x['id']==boot),None)
        if not chosen or not re.fullmatch('[0-9a-f]{32}',boot):
            raise ValueError('Avvio non più presente. Aggiorna il registro.')
        samples=events(boot)
        findings=[]
        if chosen['index'] is not None:
            rows=cmd('journalctl','--boot='+boot,'--no-pager','--quiet','-r','-n','100','-o','json',
                     '--output-fields=MESSAGE,_PID,_SYSTEMD_UNIT,SYSLOG_IDENTIFIER','--case-sensitive=no','--grep='+'|'.join(p for _,p in PATTERNS))
            for line in rows.splitlines():
                r=json.loads(line)
                msg=str(r.get('MESSAGE',''))
                for label,pat in PATTERNS:
                    if re.search(pat,msg,re.I):
                        if label=='Arresto richiesto' and r.get('_PID')!='1':
                            continue
                        unit=str(r.get('_SYSTEMD_UNIT') or r.get('SYSLOG_IDENTIFIER') or '')
                        prefix=re.match(r'^([A-Za-z0-9._@-]+\.service):',msg)
                        if prefix:
                            unit=prefix[1]
                        if not re.fullmatch(r'[A-Za-z0-9._@-]{1,70}',unit):
                            unit='sistema'
                        if unit.startswith('pgw-test-'):
                            break
                        findings.append(dict(time=int(r['__REALTIME_TIMESTAMP'])//1000000,label=label,unit=unit))
                        break
        last=samples[-1] if samples else {}
        clean=last.get('event')=='Arresto sistema' or any(e['label']=='Arresto richiesto' for e in findings)
        state='Avvio attuale' if boot==BOOT else 'Arresto richiesto registrato' if clean else 'Fine non osservata. Causa non determinabile dai soli log.'
        return dict(boots=options,boot=boot,state=state,findings=findings,samples=samples,
                    archivedPstore=sum(1 for f in Path('/var/lib/systemd/pstore').rglob('*') if f.is_file()))
    finally:
        reports.release()


def cli():
    import argparse
    parser=argparse.ArgumentParser(prog='pepisgw-report',description='Rapporti diagnostici locali di PepisGW')
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--previous',action='store_true',help='avvio precedente')
    group.add_argument('--boot',help='identificatore di avvio')
    group.add_argument('--list',action='store_true',help='avvii disponibili')
    parser.add_argument('--json',action='store_true',help='esporta il rapporto')
    args=parser.parse_args(sys.argv[2:])
    def when(stamp):
        return time.strftime('%d/%m/%Y %H:%M:%S',time.localtime(stamp))
    if args.list:
        for row in boots():
            print(row['index'],row['id'],when(row['start'] or row['end']))
        return
    selected=args.boot
    if args.previous:
        selected=next((x['id'] for x in boots() if x['index']==-1),None)
        if not selected:
            raise SystemExit('Avvio precedente non disponibile.')
    try:
        report=diagnose({'boot':selected})
    except ValueError as exc:
        raise SystemExit(str(exc))
    if args.json:
        print(json.dumps(report,ensure_ascii=False,indent=2))
        return
    print(report['boot'],report['state'])
    if report['samples']:
        print('Ultimi campioni')
        for r in report['samples'][-8:]:
            print(when(r['time']),r['event'],'USB',r['usb'],'WAN',r['wan'],'Internet',r['online'],
                  'RAM libera',r['ramMiB'],'MiB',','.join(r['alerts']))
        print('Servizi e riavvii',r['services'])
        print('Pannello',r.get('web',{}))
    else:
        print('Nessun campione dettagliato disponibile.')
    print('Indizi nel registro',len(report['findings']))
    for r in report['findings'][:10]:
        print(when(r['time']),r['unit'],r['label'])
    print('Registro completo · journalctl -b',report['boot'])


if __name__=='__main__':
    if sys.argv[1:2]==['report']:
        cli()
    else:
        main()
