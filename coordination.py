"""Serialize link-changing actions with storage lifecycle operations."""
import ipaddress
from pathlib import Path
import subprocess
import threading
import volumes
import storage

link=threading.Lock()
gateway=threading.Lock()
CHANGES=('restore','wifi','client','mode','lan','hotdns','scan','lte','wan')


def enter():
    if not link.acquire(False):
        raise ValueError('Operazione di rete o Docker già in corso. Attendi il completamento.')


def restrictions(ap):
    denied={}
    mounted=sorted(Path(path).name for path in volumes.locations())
    store=storage.current()
    if mounted or store:
        names=', '.join(mounted or [store])
        for kind in ('restore','client','mode','lte','wan')+(('lan','wifi','scan') if ap else ()):
            denied[kind]='Disco in uso · '+names+'. Ferma i container interessati e scollega il disco in Container → Dischi.'
    if not Path('/run/docker.sock').is_socket():
        return denied
    try:
        lines=subprocess.run(['docker','--host=unix:///run/docker.sock','ps','--filter','label=it.pepisgw.managed=1',
                              '--format','{{.Names}}\\t{{.Ports}}'],check=True,capture_output=True,text=True,timeout=4).stdout
        active=[line.split('\t')[0] for line in lines.splitlines() if '->' in line]
        if not active:
            return denied
        problem='Ferma prima i container con porte pubblicate sul Wi-Fi · '+', '.join(active)+'.'
    except (OSError,subprocess.SubprocessError):
        problem='Porte Docker non verificabili. Controlla il motore prima di cambiare rete.'
    for kind in ('restore','client','mode')+(('lan',) if ap else ()):
        denied.setdefault(kind,problem)
    return denied


def guard(section,ap):
    if section in ('restore','client','mode','lte','wan') or (ap and section in ('lan','wifi','scan')):
        reason=restrictions(ap).get(section)
        if reason:
            raise ValueError(reason)


def conflicts(address,interfaces):
    net=ipaddress.IPv4Interface(address).network
    return next((name for name,other in interfaces if net.overlaps(ipaddress.IPv4Interface(other).network)),None)


def published(bindings,ip):
    addresses={item.get('HostIp') for ports in (bindings or {}).values() for item in (ports or [])}
    if addresses and addresses!={ip}:
        raise ValueError('La porta Wi-Fi appartiene a un altro IP. Torna alla rete precedente o crea una nuova istanza.')
