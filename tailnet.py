"""Local-only Tailscale enrollment. No auth keys, DNS changes or exit nodes."""
import ipaddress
import json
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
import wan

lock=threading.Lock()
JOIN='pepisgw-join.service'
DAEMON='tailscaled.service'
LINK=Path('/run/pepisgw-join/result')
PATTERN=r'https://login\.tailscale\.com/(?:a|admin/machines)/[A-Za-z0-9_-]+'


def run(*args,required=False):
    p=subprocess.run(args,capture_output=True,text=True,timeout=10)
    if required and p.returncode:
        raise RuntimeError('Comando Tailscale non completato.')
    return p.stdout.strip()


def state(local):
    installed=bool(shutil.which('tailscale'))
    running=installed and run('systemctl','is-active',DAEMON)=='active'
    enabled=installed and run('systemctl','is-enabled',DAEMON)=='enabled'
    joining=running and run('systemctl','is-active',JOIN) in ('active','activating')
    data={}
    if running:
        try:
            data=json.loads(run('tailscale','status','--json','--peers=false'))
        except (ValueError,subprocess.TimeoutExpired):
            pass
    ip=next((x for x in data.get('TailscaleIPs') or [] if ipaddress.ip_address(x) in ipaddress.ip_network('100.64.0.0/10')),'')
    url=''
    if joining and local:
        source=data.get('AuthURL') or ''
        try:
            source+=' '+LINK.read_text()[:4096]
        except OSError:
            pass
        match=re.search(PATTERN,source)
        if match:
            url=match.group(0)
    return dict(installed=installed,enabled=enabled,running=running,joining=joining,
                backend=data.get('BackendState','Starting' if running else 'Off'),
                ip=ip,online=bool((data.get('Self') or {}).get('Online')),
                network=(data.get('CurrentTailnet') or {}).get('Name',''),
                login=url,local=local,wan=bool(wan.status().get('active')))


def action(op):
    if op not in ('on','off','join','logout') or not lock.acquire(False):
        raise ValueError('Azione Tailscale non disponibile.')
    try:
        s=state(True)
        if not s['installed']:
            raise ValueError('Tailscale non installato.')
        if op in ('on','join') and not s['wan']:
            raise ValueError('Collega prima la chiavetta a Internet.')
        if op=='on':
            if s['running']:
                raise ValueError('Servizio già attivo.')
            run('systemctl','start',DAEMON,required=True)
            run('systemctl','enable',DAEMON,required=True)
        elif op=='join':
            if not s['running'] or s['joining'] or s['backend'] not in ('NeedsLogin','Stopped','NoState'):
                raise ValueError('Collegamento non disponibile nello stato attuale.')
            run('systemctl','start',JOIN,required=True)
        else:
            if not (s['enabled'] or s['running']):
                raise ValueError('Servizio già spento.')
            if op=='logout':
                if not s['running'] or not s['network']:
                    raise ValueError('Nessuna rete da scollegare.')
                run('tailscale','logout',required=True)
            run('systemctl','stop',JOIN,required=True)
            run('systemctl','disable','--now',DAEMON,required=True)
        print('PepisGW Tailscale',op,flush=True)
        time.sleep(.4)
        return state(True)
    except (RuntimeError,subprocess.TimeoutExpired):
        raise ValueError('Operazione Tailscale non confermata. Aggiorna lo stato e verifica il registro.')
    finally:
        lock.release()
