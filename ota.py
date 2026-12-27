"""GitHub Releases OTA. The web server cannot choose a URL, shell argument or package name."""
import fcntl
import power
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import tempfile
import time
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from cryptography.exceptions import InvalidSignature
from device import DATA,VERSION

REPO='spacecdr/PepisGW'
API='https://api.github.com/repos/'+REPO+'/releases/latest'
PUBLIC=Path(__file__).with_name('release.pub')
CACHE=Path('/var/cache/pepisgw')
STATE=DATA/'ota.json'
LOCK=DATA/'ota.lock'
BUSY=('checking','downloading','installing','verifying','rollback')
PATTERN=r'[1-9][0-9]{0,4}\.(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4}))?'


def require(ok,detail):
    if not ok:
        raise ValueError(detail)


def version(s):
    require(isinstance(s,str) and re.fullmatch(PATTERN,s),'Versione non valida.')
    return tuple(map(int,s.split('.')))+(0,)*(2-s.count('.'))


def read():
    try:
        return json.loads(STATE.read_text())
    except (OSError,ValueError):
        return {}


def write(**fields):
    state=dict(read(),**fields,updated=int(time.time()),tick=time.monotonic(),boot=power.BOOT)
    f=STATE.with_suffix('.tmp')
    f.write_text(json.dumps(state))
    f.replace(STATE)


def interrupted(state,owns_lock):
    # Wall time can jump by hours during first NTP sync on a stick without an RTC.
    # Monotonic timestamps survive panel restarts but are specific to one boot.
    if state.get('boot')!=power.BOOT:
        return True
    tick=state.get('tick')
    if isinstance(tick,(int,float)) and 0<=time.monotonic()-tick<=1800:
        return False
    # A previous release can still be installing us and has no tick. Its exclusive
    # file lock is retained even while systemd restarts the panel.
    if not owns_lock:
        try:
            with LOCK.open('rb') as lock:
                fcntl.flock(lock,fcntl.LOCK_SH|fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        except FileNotFoundError:
            pass
    return True


def status(owns_lock=False):
    state=read()
    phase=state.get('phase','idle')
    if phase in BUSY and interrupted(state,owns_lock):
        state.update(phase='error',detail='Aggiornamento interrotto. Verifica lo stato e ripeti il controllo.')
    latest=state.get('latest','')
    state['busy']=state.get('phase') in BUSY
    state.update(available=bool(latest and version(latest)>version(VERSION)),current=VERSION)
    state.pop('boot',None)
    state.pop('tick',None)
    return state


def fetch(url,limit,seconds=25):
    try:
        out=sp.run(['curl','--proto','=https','--proto-redir','=https','--location','--fail',
                    '--silent','--max-redirs','5','--connect-timeout','10','--max-time',str(seconds),
                    '--max-filesize',str(limit),'-A','PepisGW/'+VERSION,url],
                   check=True,capture_output=True,timeout=seconds+5)
        require(len(out.stdout)<=limit,'Risposta troppo grande.')
        return out.stdout
    except sp.SubprocessError:
        raise ValueError('GitHub non raggiungibile o release incompleta. Verifica Internet e riprova.') from None


def metadata():
    obj=json.loads(fetch(API,250000))
    require(not obj.get('draft') and not obj.get('prerelease'),'Release non stabile.')
    tag=obj.get('tag_name','')
    require(tag.startswith('v') and version(tag[1:]),'Tag non valido.')
    target=tag[1:]
    root='https://github.com/'+REPO+'/releases/download/'+tag+'/'
    name='pepisgw_'+target+'_arm64.deb'
    manifest=fetch(root+'pepisgw.sha256',512)
    sig=fetch(root+'pepisgw.sha256.sig',128)
    try:
        load_pem_public_key(PUBLIC.read_bytes()).verify(sig,manifest)
    except InvalidSignature:
        raise ValueError('Firma della release non valida. Installazione bloccata.') from None
    digest=manifest[:64].decode('ascii')
    require(re.fullmatch('[a-f0-9]{64}',digest) and manifest==(digest+'  '+name+'\n').encode(),
            'Il manifesto firmato non corrisponde alla release.')
    return target,root+name,digest


def inspect_deb(path,target,digest):
    require(hashlib.sha256(path.read_bytes()).hexdigest()==digest,'Pacchetto danneggiato. Download annullato.')
    for field,want in [('Package','pepisgw'),('Architecture','arm64'),('Version',target)]:
        got=sp.check_output(['dpkg-deb','-f',path,field],text=True,timeout=12).strip()
        require(got==want,'Metadati del pacchetto non validi.')


def apt(path):
    sp.run(['apt-get','-y','--no-install-recommends','--no-remove','-o','DPkg::Lock::Timeout=45',
            'install',str(path)],check=True,timeout=900,env=dict(os.environ,DEBIAN_FRONTEND='noninteractive'))


def healthy(want):
    for _ in range(20):
        if sp.run(['systemctl','is-active','--quiet','pepispanel.service']).returncode==0:
            try:
                # Readiness is written by the running panel after successful initialization.
                ready=Path('/run/pepisgw-panel/ready').read_text().strip()
                if ready==want and all(sp.run(['systemctl','is-active','--quiet',s]).returncode==0
                                      for s in ('pepisgw-wan','pepisgw-dns','pepisgw-awake')):
                    return True
            except OSError:
                pass
        time.sleep(2)
    return False


def install(target,url,digest):
    require(version(target)>version(VERSION),'La versione è già installata.')
    require(shutil.disk_usage('/').free>384*1024**2,'Libera almeno 384 MiB prima di aggiornare.')
    CACHE.mkdir(mode=0o700,parents=True,exist_ok=True)
    package=CACHE/('pepisgw_'+target+'_arm64.deb')
    write(phase='downloading',detail='Scaricamento e verifica di PepisGW '+target+'…')
    package.write_bytes(fetch(url,16*1024**2,180))
    inspect_deb(package,target,digest)
    write(phase='installing',detail='Installazione in corso. Mantieni alimentata la chiavetta.')
    try:
        apt(package)
        write(phase='verifying',detail='Controllo dei servizi dopo il riavvio del pannello…')
        require(healthy(target),'Nuovo pannello non verificato.')
    except Exception:
        previous=CACHE/('pepisgw_'+VERSION+'_arm64.deb')
        if previous.exists():
            write(phase='rollback',detail='Ripristino della versione precedente…')
            sp.run(['dpkg','-i',previous],check=True,timeout=480)
            require(healthy(VERSION),'Ripristino non confermato. Controlla il registro via SSH.')
            raise ValueError('Aggiornamento fallito. Ripristinata la versione '+VERSION+'.') from None
        raise ValueError('Installazione non confermata. Controlla il registro via SSH.') from None
    for other in CACHE.glob('pepisgw_*_arm64.deb'):
        if other!=package and other.name!='pepisgw_'+VERSION+'_arm64.deb':
            other.unlink()
    write(phase='done',detail='PepisGW '+target+' installato e verificato.')


def worker(action):
    with LOCK.open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if power.pending():
            return 0
        state=status(owns_lock=True)
        if action=='check' and state.get('requested'):
            return
        if action=='install' and not state.get('requested'):
            return
        try:
            write(phase='checking',detail='Verifica della release firmata su GitHub…',requested='')
            target,url,digest=metadata()
            if action=='install':
                require(target==state['requested'] and digest==state.get('digest'),
                        'Release cambiata. Ripeti il controllo e conferma la nuova versione.')
            write(latest=target,checked=int(time.time()),digest=digest)
            if action=='install':
                import coordination
                coordination.guard('restore',False)
                install(target,url,digest)
            else:
                write(phase='ready',detail='Disponibile PepisGW '+target+'.' if version(target)>version(VERSION)
                      else 'PepisGW è aggiornato.')
        except Exception as e:
            print('OTA',type(e).__name__,str(e)[:250],flush=True)
            reason=str(e) if type(e)==ValueError else 'Operazione non riuscita. Controlla il registro OTA.'
            write(phase='error',detail=reason,requested='')
            return 1


def start(data):
    action=data.get('action')
    require(action in ('check','install'),'Azione non valida.')
    with LOCK.open('a') as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('Aggiornamento o controllo già in corso.') from None
        s=status(owns_lock=True)
        require(s.get('phase') not in BUSY,'Attendi la fine dell’operazione.')
        if action=='install':
            require(s['available'] and s.get('phase')=='ready' and data.get('version')==s['latest'],
                    'Ripeti il controllo e conferma la versione disponibile.')
        write(phase='checking',detail='Verifica in corso…',requested=s['latest'] if action=='install' else '')
        service='pepisgw-update.service' if action=='install' else 'pepisgw-check.service'
        try:
            sp.run(['systemctl','start','--no-block',service],check=True,timeout=8)
        except Exception:
            write(phase='error',detail='Avvio del servizio OTA fallito.',requested='')
            raise
    return status()


if __name__=='__main__':
    sys.exit(worker(sys.argv[1]))
