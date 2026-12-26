"""Independent Docker root on a dedicated, trusted SSHFS share."""
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import uuid
import volumes as v

RUN = Path('/run/pgw-engine')
FS = RUN/'fs'
ACTIVE = RUN/'active'
SOCK = RUN/'docker.sock'
NET = '172.30.251.0/24'
BR = 'pgwstore0'
MIB = 2**20
check = v.check


def current():
    try:
        return ACTIVE.read_text().strip()
    except FileNotFoundError:
        return ''


def selected(storage):
    check(isinstance(storage,str) and storage.startswith('net:'),'Destinazione non valida.')
    return v.identifier(storage[4:])


def mounted():
    return any(line.split()[4]==str(FS) and ' - ext4 /dev/loop' in line and
               'rw' in line.split(' - ')[1].split()[2].split(',') for line in Path('/proc/self/mountinfo').read_text().splitlines())


def verify(name):
    check(current()==name and v.mounted(name) and mounted(),
          'Archivio Docker di rete non disponibile. Ricollega il disco da Dischi.')


def capacity(path):
    try:
        parts=subprocess.run(['stat','-f','--format=%a %S','--',str(path)],check=True,
                             text=True,capture_output=True,timeout=6).stdout.split()
        return int(parts[0])*int(parts[1])
    except (subprocess.SubprocessError,ValueError,IndexError):
        raise ValueError('Spazio del disco di rete non verificabile.')


def free(name):
    verify(name)
    return min(capacity(FS),capacity(v.ROOT/name))


def call(*args,**kwargs):
    return subprocess.run(args,check=True,timeout=55,**kwargs)


def network():
    for r in json.loads(subprocess.check_output(['ip','-j','-4','route'])):
        dst=r.get('dst','default')
        if dst!='default':
            check(not ipaddress.ip_network(NET).overlaps(ipaddress.ip_network(dst,strict=False)),
                  'Rete Docker in conflitto con una rete attiva.')
    call('ip','link','add',BR,'type','bridge')
    try:
        call('ip','addr','add','172.30.251.1/24','dev',BR)
        call('ip','link','set',BR,'up')
        call('nft','-f','-',text=True,input=f"""create table ip pgw_store
add chain ip pgw_store protect {{ type filter hook forward priority -11; policy accept; }}
add rule ip pgw_store protect oifname "{BR}" iifname != "{BR}" ct state != {{ established, related }} drop
add chain ip pgw_store nat {{ type nat hook postrouting priority srcnat; }}
add rule ip pgw_store nat ip saddr {NET} oifname != "{BR}" masquerade
""")
    except Exception:
        call('ip','link','del',BR)
        raise


def prepare(name):
    check(not current() and not os.path.ismount(FS),'Un altro archivio è già attivo.')
    cfg=v.read(name)
    check(cfg['protocol']=='sshfs' and cfg['writable'] and cfg.get('storeMiB') in v.SIZES)
    v.ready(name)
    root=v.ROOT/name
    # Pin the mounted directory before opening anything. Never create an image
    # in the hidden local directory if the network mount disappears.
    fd=os.open(root,os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        check(os.fstat(fd).st_dev!=os.stat(v.ROOT).st_dev and v.mounted(name))
        ident=str(uuid.UUID(cfg['storeID']))
        filename='pepisgw-'+ident+'.ext4'
        image=root/filename
        seal=v.BASE/(name+'.initialized')
        size=cfg['storeMiB']*MIB
        if not seal.exists():
            check(capacity(root)>=size+128*MIB,'Spazio insufficiente per creare il disco.')
            handle=os.open(filename,os.O_EXCL|os.O_CREAT|os.O_WRONLY|os.O_NOFOLLOW,0o600,dir_fd=fd)
            try:
                os.ftruncate(handle,size)
                os.fsync(handle)
            finally:
                os.close(handle)
            call('mkfs.ext4','-q','-F','-m','1','-E','nodiscard,lazy_itable_init=0,lazy_journal_init=1',
                 '-U',ident,str(image))
            seal.write_text(ident)
        info=os.stat(filename,dir_fd=fd,follow_symlinks=False)
        check(seal.read_text()==ident and stat.S_ISREG(info.st_mode) and info.st_size==size,
              'Disco virtuale mancante o modificato.')
        check(subprocess.check_output(['blkid','-p','-s','UUID','-o','value',image],text=True).strip()==ident,
              'Identificatore del disco errato.')
        check(not subprocess.check_output(['losetup','-j',image]),'Disco già in uso.')
        check(subprocess.run(['e2fsck','-p',image],timeout=55).returncode in (0,1),
              'Filesystem da controllare. Archivio non aperto.')
        FS.mkdir(exist_ok=True)
        check(not any(FS.iterdir()))
        call('mount','-t','ext4','-o','loop,nosuid,nodev,errors=remount-ro',image,FS)
    finally:
        os.close(fd)
    try:
        check(mounted())
        (RUN/'runtime.toml').write_text(f"""version = 2
root = "{FS}/containerd"
state = "{RUN}/ct"
disabled_plugins = ["io.containerd.grpc.v1.cri"]
[grpc]
  address = "{RUN}/ct.sock"
""")
        network()
        ACTIVE.write_text(name)
    except Exception:
        call('umount',FS)
        raise


def close(name):
    check(current()==name)
    if os.path.ismount(FS):
        call('umount',FS)
    if Path('/sys/class/net/'+BR).exists():
        call('ip','link','del',BR)
    call('nft','delete','table','ip','pgw_store')
    ACTIVE.unlink()


if __name__=='__main__':
    os.umask(0o077)
    RUN.mkdir(mode=0o700,exist_ok=True)
    with (RUN/'lock').open('w') as stream:
        fcntl.flock(stream,fcntl.LOCK_EX)
        {'open':prepare,'close':close,'verify':verify}[sys.argv[1]](v.identifier(sys.argv[2]))
