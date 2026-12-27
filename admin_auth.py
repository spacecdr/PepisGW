#!/usr/bin/python3 -I
"""Shared atomic admin credential storage and the local pepisgw-passwd command."""
import fcntl
import getpass
import hashlib
import os
from pathlib import Path
import secrets
import sys
import tempfile
import warnings

DATA=Path('/var/lib/pepispanel')


def validate(password):
    if not (isinstance(password,str) and 12<=len(password)<=128 and
            password.isprintable() and password.strip()):
        raise ValueError('Scegli una nuova password da 12 a 128 caratteri.')


def atomic_write(path,content):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as stream:
        temp=Path(stream.name)
        try:
            os.fchmod(stream.fileno(),0o600)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def replace(directory,password,expected=None):
    validate(password)
    salt=secrets.token_hex(16).encode()
    record=salt+b':'+hashlib.pbkdf2_hmac('sha256',password.encode(),salt,240000)
    admin=directory/'admin'
    with (directory/'admin.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if expected is not None and admin.read_bytes()!=expected:
            raise ValueError('Password modificata. Accedi di nuovo.')
        atomic_write(admin,record)
        reminder=directory/'first-login'
        if reminder.exists():
            try:
                lines=reminder.read_bytes().splitlines(keepends=True)
                retained=b''.join(line for line in lines if not line.startswith(b'admin '))
                if retained:
                    atomic_write(reminder,retained)
                else:
                    reminder.unlink()
            except OSError:
                print('Controlla il promemoria first-login.',file=sys.stderr)
    return record


def main():
    if len(sys.argv)!=1:
        print('Uso: sudo pepisgw-passwd',file=sys.stderr)
        return 2
    if os.geteuid()!=0 or not sys.stdin.isatty():
        print('Usa sudo pepisgw-passwd da un terminale interattivo.',file=sys.stderr)
        return 1
    os.umask(0o077)
    warnings.simplefilter('error',getpass.GetPassWarning)
    try:
        if not DATA.is_dir():
            raise ValueError('PepisGW non configurato.')
        print('PepisGW · admin web · 12–128 caratteri. Le sessioni web verranno chiuse.')
        password=getpass.getpass('Nuova password: ')
        validate(password)
        if password!=getpass.getpass('Conferma password: '):
            raise ValueError('Le password non coincidono.')
        replace(DATA,password)
    except (KeyboardInterrupt,EOFError,getpass.GetPassWarning):
        print('Operazione annullata.',file=sys.stderr)
        return 1
    except (ValueError,OSError) as exc:
        print(str(exc),file=sys.stderr)
        return 1
    print('Password web di admin aggiornata. Accedi di nuovo al pannello.')
    return 0


if __name__=='__main__':
    sys.exit(main())
