"""Exercise the power state machine in a temporary directory. Never run systemctl."""
from contextlib import ExitStack
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import device
import operations
import ota
import power


def rejected(function,*args):
    try:
        function(*args)
    except ValueError:
        return
    raise AssertionError('Expected rejection')


with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
    root=Path(tmp)
    stack.enter_context(patch.object(power,'MARKER',root/'pending'))
    stack.enter_context(patch.multiple(ota,LOCK=root/'lock',STATE=root/'ota.json'))
    run=stack.enter_context(patch('subprocess.run'))
    stack.enter_context(patch('power.time.sleep'))
    for op,expected in [('reboot','reboot'),('poweroff','halt')]:
        request=dict(action=op,confirm=op,boot=power.BOOT)
        rejected(power.execute,op)
        for invalid in ({'action':'halt','confirm':'halt'},{'boot':'previous'},{'confirm':False},{'action':[]}):
            rejected(power.schedule,dict(request,**invalid))
        with operations.lock:
            rejected(power.schedule,request)
        with patch.object(device,'job',dict(status='busy')):
            rejected(power.schedule,request)
        for phase in ota.BUSY:
            ota.write(phase=phase)
            rejected(power.schedule,request)
        ota.write(phase='ready')
        with ota.LOCK.open('a') as held:
            power.fcntl.flock(held,power.fcntl.LOCK_EX)
            rejected(power.schedule,request)
        run.assert_not_called()
        assert power.schedule(request)==power.status()
        run.assert_called_once_with(['systemctl','start','pepisgw-power@'+op+'.service'],check=True,timeout=8)
        run.reset_mock()
        rejected(power.schedule,request)
        with patch.object(ota,'metadata') as check:
            ota.worker('check')
            check.assert_not_called()
        rejected(power.execute,'halt')
        rejected(power.execute,'reboot' if op=='poweroff' else 'poweroff')
        power.execute(op)
        run.assert_called_once_with(['/usr/bin/systemctl','--no-block',expected],check=True,timeout=12)
        run.reset_mock()
        with patch('power.time.monotonic',return_value=power.time.monotonic()+91):
            assert not power.pending()
        run.side_effect=OSError()
        try:
            power.execute(op)
        except OSError:
            pass
        assert not power.pending()
        rejected(power.schedule,request)
        assert not power.pending()
        run.side_effect=None
        run.reset_mock()
print('Power confirmation, contention, OTA exclusion, expiry, failure and both simulated commands OK')
