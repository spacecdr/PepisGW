"""Replay a large first NTP adjustment with disposable OTA files and simulated clocks."""
import fcntl
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import ota
import power

with tempfile.TemporaryDirectory() as work, patch.object(ota,'STATE',Path(work)/'ota.json'), \
     patch.object(ota,'LOCK',Path(work)/'ota.lock'),patch('time.time') as wall,patch('time.monotonic') as elapsed:
    wall.return_value=100000
    elapsed.return_value=32
    ota.write(phase='installing',latest=ota.VERSION)
    elapsed.return_value=38
    wall.return_value+=3420
    assert ota.status()['busy'] and ota.status()['phase']=='installing'
    wall.return_value-=7200
    assert ota.status()['busy']
    before=ota.read()
    with patch.object(power,'BOOT','a different boot'):
        assert ota.status()['phase']=='error'
    elapsed.return_value=1900
    assert ota.status()['phase']=='error'
    with ota.LOCK.open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        assert ota.status()['busy']
        # A previous installer still owns the job during panel replacement.
        before.pop('tick')
        ota.STATE.write_text(json.dumps(before))
        assert ota.status()['busy']
    assert ota.status()['phase']=='error'
    ota.write(phase='done')
    wall.return_value+=86400
    assert ota.status()['phase']=='done'
    print('Forward/backward NTP step, reboot, worker timeout, old worker lock and completion OK')
    legacy=root/'dist/clients/v2.0/ota.py'
    if legacy.exists():
        spec=importlib.util.spec_from_file_location('legacy',legacy)
        old=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(old)
        old.STATE=ota.STATE
        old.LOCK=ota.LOCK
        old.STATE.unlink()
        with old.LOCK.open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            old.write(phase='installing')
            wall.return_value+=3420
            assert old.status()['phase']=='error'
            assert ota.status()['phase']=='installing'
        print('Reproduced the 2.0 false alarm and verified compatibility with its in-flight state')
