"""Use a pseudo-terminal and disposable admin files, never system passwords."""
from pathlib import Path
import os
import pty
import secrets
import select
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import admin_auth
import device
import server


def command(directory,answers):
    pid,fd=pty.fork()
    if pid==0:
        admin_auth.DATA=directory
        sys.argv=['pepisgw-passwd']
        # The parent owns the temporary directory and the test patch stack.
        try:
            code=admin_auth.main()
        except BaseException:
            code=2
        os._exit(code)
    text=b''
    try:
        for prompt,answer in zip((b'Nuova password: ',b'Conferma password: '),answers):
            while prompt not in text:
                assert select.select([fd],[],[],8)[0], 'Prompt timed out'
                text+=os.read(fd,4096)
            os.write(fd,answer.encode()+b'\n')
        while True:
            assert select.select([fd],[],[],10)[0], 'Command timed out'
            try:
                line=os.read(fd,4096)
            except OSError:
                break
            if not line:
                break
            text+=line
    finally:
        os.close(fd)
        _,result=os.waitpid(pid,0)
    assert all(value.encode() not in text for value in answers)
    return os.waitstatus_to_exitcode(result)


with tempfile.TemporaryDirectory() as tmp,patch.object(device,'DATA',Path(tmp)):
    directory=Path(tmp)
    old=secrets.token_urlsafe(20)
    new=secrets.token_urlsafe(20)
    first=admin_auth.replace(directory,old)
    wifi=b'Hotspot '+secrets.token_hex(16).encode()+b'\n'
    (directory/'first-login').write_bytes(b'admin '+old.encode()+b'\n'+wifi)
    body=dict(user='admin',password=old)
    status,token=server.login('test',body)
    assert status==200
    assert command(directory,['short'])==1
    assert command(directory,[new,old])==1
    assert (directory/'admin').read_bytes()==first
    assert command(directory,[new,new])==0
    assert (directory/'admin').stat().st_mode&0o777==0o600
    assert (directory/'first-login').read_bytes()==wifi
    with server.auth_lock:
        server.current_admin()
        assert token not in server.SESSIONS
    assert server.login('test',body)[0]==401
    assert server.login('test',dict(body,password=new))[0]==200
    try:
        admin_auth.replace(directory,old,expected=first)
    except ValueError:
        pass
    else:
        raise AssertionError('Stale credential replaced the new one')
print('Interactive password reset, hidden input, validation, session invalidation and hotspot preservation OK')
