"""Network volumes. Only the systemd helper performs mounts in the host namespace."""
import base64
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid

SIZES = (512,1024,2048,4096,8192,16384,32768)

BASE = Path('/var/lib/pepispanel/volumes')
ROOT = Path('/srv/pepisgw')
IDENTITY = BASE/'ssh_identity'
PROTOCOLS = ('sshfs','smb','nfs3','nfs4')


def check(ok, text='Configurazione del disco non valida.'):
    if not ok:
        raise ValueError(text)


def identifier(name):
    check(re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,30}',name),'Usa lettere minuscole, numeri, trattini o underscore nel nome.')
    return name


def profile(name):
    return BASE/(identifier(name)+'.json')


def read(name):
    check(profile(name).is_file(),'Disco non configurato.')
    return json.loads(profile(name).read_text())


def locations():
    return {f[4] for line in Path('/proc/self/mountinfo').read_text().splitlines()
            if len(f:=line.split())>5 and f[4].startswith(str(ROOT)+'/')}


def mounted(name):
    return str(ROOT/identifier(name)) in locations()


def summary():
    paths=locations()
    items=[]
    for p in sorted(BASE.glob('*.json')):
        cfg=read(p.stem)
        items.append(dict(name=p.stem,initialized=(BASE/(p.stem+'.initialized')).exists(),protocol=cfg['protocol'],connected=str(ROOT/p.stem) in paths,
                          writable=cfg['writable'],host=cfg['host'],path=cfg['path'],storeMiB=cfg.get('storeMiB',0)))
    return items


def ssh_params(a):
    host = a['host'].strip()
    check(len(host)<=253 and all(re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9-]{0,62}',label)
                                  for label in host.split('.')), 'Usa il nome o l’indirizzo IPv4 del server.')
    if re.fullmatch('[0-9.]+',host):
        ip=ipaddress.IPv4Address(host)
        check(not ip.is_multicast and not ip.is_unspecified and host!='255.255.255.255')
    port=a.get('sshPort',22)
    check(type(port) is int and 1<=port<=65535,'Porta SSH non valida.')
    return host,port


def fingerprint(host,port):
    scan=subprocess.run(['ssh-keyscan','-T','4','-t','ed25519','-p',str(port),host],
                        capture_output=True,text=True,timeout=8)
    for line in scan.stdout.splitlines():
        p=line.split()
        if len(p)==3 and p[1]=='ssh-ed25519':
            value=hashlib.sha256(base64.b64decode(p[2],validate=True)).digest()
            return 'SHA256:'+base64.b64encode(value).decode().rstrip('='),p[2]
    raise ValueError('Chiave Ed25519 assente. Controlla host, porta e servizio SSH.')


def identity():
    BASE.mkdir(mode=0o700,parents=True,exist_ok=True)
    if not IDENTITY.is_file():
        subprocess.run(['ssh-keygen','-q','-t','ed25519','-C','PepisGW','-N','','-f',str(IDENTITY)],
                       check=True,timeout=12)
    return IDENTITY.with_suffix('.pub').read_text().strip()


def save(a):
    name=identifier(a['name'])
    path=profile(name)
    BASE.mkdir(mode=0o700,parents=True,exist_ok=True)
    check(not path.exists(),'Nome disco già presente. Scegline uno diverso.')
    proto=a['protocol']
    host,port=ssh_params(a)
    remote=a['path'].strip()
    check(proto in PROTOCOLS and type(a.get('writable')) is bool)
    check(len(remote)<=240 and '..' not in remote.split('/'),'Percorso remoto non valido.')
    if proto=='smb':
        check(re.fullmatch(r'[\w][\w .$_-]{0,100}',remote),'Indica solo il nome della condivisione SMB.')
    else:
        check(re.fullmatch(r'/[\w ./~-]*',remote) and (proto=='sshfs' or ' ' not in remote),
              'Indica un percorso assoluto del server, senza opzioni.')
    cfg=dict(protocol=proto,host=host,path=remote,writable=a['writable'])
    size=a.get('storeMiB',0)
    check(type(size) is int and (size==0 or (proto=='sshfs' and cfg['writable'] and size in SIZES)),
          'Per il sistema Docker serve una cartella SSHFS privata e scrivibile.')
    if proto=='sshfs':
        for disk in summary():
            if disk['protocol']=='sshfs' and (size or disk['storeMiB']) and host.lower()==disk['host'].lower():
                left=Path('/'+remote.lstrip('/'))
                right=Path('/'+disk['path'].lstrip('/'))
                check(not left.is_relative_to(right) and not right.is_relative_to(left),
                      'Riserva una cartella separata per il sistema Docker.')
    if size:
        cfg.update(storeMiB=size,storeID=str(uuid.uuid4()))
    if proto in ('sshfs','smb'):
        username=a['username'].strip()
        check(re.fullmatch(r'[a-zA-Z0-9_][a-zA-Z0-9_.@-]{0,63}',username),'Nome utente non valido.')
        password=a.get('password','')
        check(isinstance(password,str) and len(password)<=512 and not re.search(r'[\x00\r\n]',password))
        cfg.update(username=username,password=password)
        if proto=='sshfs':
            check('@' not in username)
            fp,key=fingerprint(host,port)
            check(fp==a.get('fingerprint'),'Verifica la nuova impronta del server SSH prima di collegarti.')
            identity()
            cfg.update(key=key,port=port)
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w') as stream:
        json.dump(cfg,stream)
    return name


def unit(name):
    return 'pepisgw-volume@'+identifier(name)+'.service'


def attach(name):
    # The parent directory is not writable by users or by mounted servers.
    cfg=read(name)
    proto=cfg['protocol']
    require_path=ROOT/name
    ROOT.mkdir(mode=0o700,exist_ok=True)
    check(not mounted(name))
    require_path.mkdir(mode=0o700,exist_ok=True)
    check(not require_path.is_symlink() and not any(require_path.iterdir()))
    dest=str(require_path)
    mode='rw' if cfg['writable'] else 'ro'
    host,path=cfg['host'],cfg['path']
    if proto=='smb':
        cred=Path('/run/pepisgw-volume-'+name+'.cred')
        fd=os.open(cred,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        try:
            with os.fdopen(fd,'w') as out:
                out.write('username='+cfg['username']+'\npassword='+cfg['password']+'\n')
            options=f'credentials={cred},vers=3,seal,cache=none,nosuid,nodev,noexec,{mode},file_mode=0660,dir_mode=0770'
            subprocess.run(['mount.cifs',f'//{host}/{path}',dest,'-o',options],
                           timeout=24,check=True,stdin=subprocess.DEVNULL)
        finally:
            cred.unlink(missing_ok=True)
    else:
        secret=None
        if proto=='sshfs':
            known=BASE/(name+'.hosts')
            label=host if cfg['port']==22 else f"[{host}]:{cfg['port']}"
            known.write_text(f"{label} ssh-ed25519 {cfg['key']}\n")
            options=(f'allow_other,default_permissions,nodev,nosuid,noexec,{mode},StrictHostKeyChecking=yes,'
                     f'UserKnownHostsFile={known},GlobalKnownHostsFile=/dev/null,IdentitiesOnly=yes,'
                     f'IdentityFile={IDENTITY},ConnectTimeout=8,ServerAliveInterval=15,ServerAliveCountMax=3')
            if cfg.get('storeMiB'):
                options+=',direct_io,sshfs_sync,dir_cache=no'
            if cfg['password']:
                options+=',password_stdin,PreferredAuthentications=password,NumberOfPasswordPrompts=1'
                secret=(cfg['password']+'\n').encode()
            else:
                options+=',BatchMode=yes' if cfg.get('storeMiB') else ',BatchMode=yes,reconnect'
            cmd=['sshfs','-f','-F','/dev/null','-p',str(cfg['port']),'-o',options,
                 cfg['username']+'@'+host+':'+path,dest]
        else:
            cmd=['/opt/pepispanel/fuse-nfs','-F','-a','-n',f'nfs://{host}{path}?version={proto[-1]}',
                 '-m',dest,'-U','65534','-G','65534']
            if mode=='ro':
                cmd.append('-O')
        proc=subprocess.Popen(cmd,stdin=subprocess.PIPE if secret else subprocess.DEVNULL)
        if secret:
            proc.stdin.write(secret)
            proc.stdin.close()
        for _ in range(110):
            if proc.poll() is not None or mounted(name):
                break
            time.sleep(.2)
        if not mounted(name):
            proc.terminate()
            raise RuntimeError('Connessione al disco non riuscita.')
        if proto in ('nfs3','nfs4'):
            subprocess.run(['mount','-o','remount,bind,nodev,nosuid,noexec,'+mode,dest],check=True,timeout=4)
    check(mounted(name))


def detach(name):
    if mounted(name):
        subprocess.run(['umount','--',str(ROOT/identifier(name))],timeout=12,check=True)


def ready(name):
    check(mounted(name),'Disco di rete non connesso. Collegalo prima di avviare il container.')
    try:
        subprocess.run(['stat','-f','--',str(ROOT/name)],capture_output=True,timeout=6,check=True)
    except subprocess.SubprocessError:
        raise ValueError('Il server del disco non risponde. Ricollega il disco.')


def binding(a):
    name=identifier(a['volume'])
    cfg=read(name)
    check(not cfg.get('storeMiB'),'Archivio riservato al motore Docker.')
    dest=a['destination'].strip()
    check(re.fullmatch(r'(/[a-zA-Z0-9_][a-zA-Z0-9_.-]*){1,10}',dest)
          and dest.split('/')[1] not in ('proc','dev','sys','run','etc','boot'),
          'Scegli una cartella dati del container, per esempio /data.')
    ready(name)
    check(type(a['rw']) is bool and (not a['rw'] or cfg['writable']),'Il disco è in sola lettura.')
    mode='' if a['rw'] else ',readonly'
    return ['--label','it.pepisgw.volume='+name,'--mount',f'type=bind,src={ROOT/name},dst={dest}{mode}']


if __name__=='__main__':
    os.umask(0o077)
    name=identifier(sys.argv[2])
    if sys.argv[1]=='attach':
        attach(name)
    elif sys.argv[1]=='detach':
        detach(name)
