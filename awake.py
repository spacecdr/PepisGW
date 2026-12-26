"""Prevent runtime suspend and recover a stalled USB gadget on UZ801."""
from pathlib import Path
import ipaddress
import subprocess
import time
import sys

UDC = Path('/sys/class/udc/ci_hdrc.0')
NET = Path('/sys/class/net')
PORTS = {'usb0':'ecm.usb0','usb1':'rndis.usb1'}
STATUS = Path('/run/pepisgw-awake')
LAST = Path('/run/pepisgw-usb-recovery')


def read(path):
    try:
        return path.read_text().strip().strip('\x00')
    except OSError:
        return ''


def set_value(path, value):
    try:
        if path.exists() and read(path)!=value:
            path.write_text(value+'\n')
    except OSError as err:
        print('Configurazione energia',path,err)


def cpu_policy():
    for path in Path('/sys/devices/system/cpu').glob('cpu*/cpuidle/state*/disable'):
        if read(path.parent/'name')=='cpu-sleep-0':
            set_value(path,'1')


def power():
    set_value(Path('/sys/module/usbcore/parameters/autosuspend'),'-1')
    for path in Path('/sys/devices').rglob('power/control'):
        set_value(path,'on')


def wifi():
    if read(NET/'wlan0'/'operstate')!='up':
        return
    result = subprocess.run(['iw','dev','wlan0','get','power_save'],capture_output=True,timeout=4)
    if b'Power save: on' in result.stdout:
        subprocess.run(['iw','dev','wlan0','set','power_save','off'],check=True,timeout=4)
        print('Risparmio energetico Wi-Fi disattivato')


def host(port):
    # Only the DHCP peer that matches the directly attached host adapter.
    base = Path('/sys/kernel/config/usb_gadget/dual/functions')/PORTS[port]
    mac = read(base/'host_addr').lower()
    for line in read(Path('/var/lib/NetworkManager')/f'dnsmasq-{port}.leases').splitlines():
        p = line.split()
        if len(p)<3 or p[1].lower()!=mac or not p[0].isdigit():
            continue
        if int(p[0]) and int(p[0])<time.time():
            continue
        addr = ipaddress.IPv4Address(p[2])
        if addr in ipaddress.IPv4Network('192.168.5.0/24') and 1<int(addr)%256<255:
            return str(addr)


def probe(port, address):
    result = subprocess.run(['arping','-q','-c','1','-w','2','-I',port,address],timeout=4)
    if result.returncode not in (0,1):
        raise OSError('Verifica ARP non disponibile')
    return result.returncode==0


def reset():
    control = UDC/'soft_connect'
    try:
        control.write_text('disconnect\n')
        time.sleep(2)
    finally:
        control.write_text('connect\n')
    LAST.write_text(str(int(time.time())))
    print('Collegamento USB reinizializzato dopo mancata risposta del computer')


class Guard:
    def __init__(self):
        self.peer = self.rx = None
        self.confirmed = False
        self.failures = 0
        self.suspended = 0
        self.retry_after = 0
        self.delay = 60

    def recover(self):
        if time.monotonic()>=self.retry_after:
            self.failures=self.suspended=0
            self.retry_after=time.monotonic()+self.delay
            self.delay=min(self.delay*2,600)
            reset()

    def tick(self):
        state=read(UDC/'state')
        if state=='suspended' and self.confirmed:
            # One soft reconnect per previously verified port. Never cycle
            # continuously on a charger or wake a deliberately sleeping host.
            self.suspended+=1
            if self.suspended>=4 and time.monotonic()>=self.retry_after:
                self.confirmed=False
                self.recover()
            return
        self.suspended=0
        if state!='configured':
            self.failures=0
            return
        port=next((p for p in PORTS if read(NET/p/'carrier')=='1'),None)
        if not port:
            return
        address=host(port)
        if not address and self.confirmed and self.peer[0]==port:
            address=self.peer[1]
        if not address:
            return
        if self.peer!=(port,address):
            self.peer=(port,address)
            self.confirmed=False
            self.failures=0
        path=NET/port/'statistics/rx_packets'
        count=read(path)
        if not count:
            return
        if self.confirmed and self.rx!=count:
            self.rx=count
            self.failures=0
            self.delay=60
            return
        ok=probe(port,address)
        self.rx=read(path)
        if ok:
            self.confirmed=True
            self.failures=0
            self.delay=60
            return
        if not self.confirmed or count!=self.rx or read(UDC/'state')!='configured':
            self.failures=0
            return
        self.failures+=1
        if self.failures>=3:
            self.recover()


def main():
    power()
    guard=Guard()
    next_wifi=0
    while True:
        try:
            if time.monotonic()>=next_wifi:
                next_wifi=time.monotonic()+60
                try:
                    wifi()
                except (OSError,subprocess.SubprocessError) as err:
                    print('Risparmio Wi-Fi',err)
            guard.tick()
            STATUS.write_text(str(int(time.monotonic())))
        except (OSError,ValueError,subprocess.SubprocessError) as err:
            print('Controllo USB e alimentazione',err)
        time.sleep(7)


if __name__=='__main__':
    if sys.argv[1:]==['cpu']:
        cpu_policy()
    else:
        main()
