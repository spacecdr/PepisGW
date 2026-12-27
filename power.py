"""Two fixed, delayed systemd actions. No commands or unit names come from the client."""
import fcntl
import json
from pathlib import Path
import subprocess
import sys
import time

BOOT=Path('/proc/sys/kernel/random/boot_id').read_text().strip()
MARKER=Path('/run/pepisgw-panel/power.json')
UNITS={'reboot':'pepisgw-power@reboot.service','poweroff':'pepisgw-power@poweroff.service'}
WAIT='Attendi la fine delle operazioni in corso.'
PENDING='Spegnimento o riavvio già richiesto.'
FAILED='Richiesta non riuscita. Controlla il registro di sistema.'


def pending():
    try:
        job=json.loads(MARKER.read_text())
    except FileNotFoundError:
        return ''
    if job['boot']==BOOT and 0<=time.monotonic()-job['started']<90:
        return job['action']
    return ''


def status():
    return dict(boot=BOOT,action=pending())


def schedule(data):
    import coordination
    import device
    import operations
    import ota
    action=data.get('action')
    if not isinstance(action,str) or action not in UNITS or data.get('confirm')!=action:
        raise ValueError('Conferma il comando selezionato.')
    if data.get('boot')!=BOOT:
        raise ValueError('La chiavetta è stata riavviata. Ricarica il pannello.')
    # The server serializes writes. Background network and Docker jobs retain
    # their own locks. The file lock also covers the independent daily OTA timer.
    if device.job['status']=='busy' or operations.lock.locked() or coordination.link.locked():
        raise ValueError(WAIT)
    with ota.LOCK.open('a') as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError(WAIT) from None
        if ota.status(owns_lock=True)['busy']:
            raise ValueError(WAIT)
        if pending():
            raise ValueError(PENDING)
        temporary=MARKER.with_suffix('.tmp')
        temporary.write_text(json.dumps(dict(action=action,boot=BOOT,started=time.monotonic())))
        temporary.replace(MARKER)
        try:
            subprocess.run(['systemctl','start',UNITS[action]],check=True,timeout=8)
        except (OSError,subprocess.SubprocessError):
            MARKER.unlink(missing_ok=True)
            raise ValueError(FAILED) from None
        print('PepisGW power request accepted',action,flush=True)
        return dict(boot=BOOT,action=action)


def execute(action):
    if action not in UNITS or pending()!=action:
        raise ValueError('Missing power request')
    # Allow the web server to deliver its acknowledgement before shutdown.
    time.sleep(4)
    if pending()!=action:
        raise ValueError('Expired power request')
    try:
        # On USB-powered UZ801 boards poweroff can immediately restart the device.
        # Keep the existing API and unit names for clients with the old page open.
        command={'poweroff':'halt','reboot':'reboot'}[action]
        print('PepisGW systemctl',command,flush=True)
        subprocess.run(['/usr/bin/systemctl','--no-block',command],check=True,timeout=12)
    except (OSError,subprocess.SubprocessError):
        MARKER.unlink(missing_ok=True)
        raise


if __name__=='__main__':
    execute(sys.argv[1])
