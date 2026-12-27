"""Direct upgrades from released clients. Run after signing on Debian ARM64.
Use a private dpkg status file and APT simulation only. No package is installed.
"""
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile
from unittest.mock import patch

root=Path(__file__).resolve().parents[1]
dist=root/'dist'
version=re.search(r"^VERSION = '([0-9.]+)'",(root/'device.py').read_text(),re.M)[1]
deb=dist/('pepisgw_'+version+'_arm64.deb')


def verify_payload(tmp):
    sp.run(['dpkg-deb','-x',deb,tmp],check=True)
    lib=tmp/'usr/lib/pepisgw'
    for pattern in ('*.py','*.timer','*.service','*.conf','*.rules','*.nft','release.pub',
                    'web/*','*.sh','pepisgw-report','docker-daemon.json','vendor/fuse-nfs/fuse-nfs'):
        for file in root.glob(pattern):
            if file.is_file() and not file.name.startswith('.'):
                assert (lib/file.relative_to(root)).read_bytes()==file.read_bytes(),file
    for name in ('configure.sh','fastfetch.sh'):
        assert (lib/name).read_bytes()==(root/'packaging'/name).read_bytes()
    cli=tmp/'usr/bin/pepisgw-passwd'
    assert cli.read_bytes()==(lib/'admin_auth.py').read_bytes() and os.access(cli,os.X_OK)
    for name in ('web/en.js','web/i18n.js','web/system.js','power.py','pepisgw-power@.service'):
        assert (lib/name).stat().st_size>0
    assert b'/i18n.js' in (lib/'web/index.html').read_bytes()
    print('Complete payload including languages, power controls and password recovery OK',flush=True)


def simulate(package,old,tmp):
    # Use the real dependency set but represent the requested starting version.
    db=Path('/var/lib/dpkg/status').read_bytes().split(b'\n\n')
    db=[row for row in db if not row.startswith(b'Package: pepisgw\n')]
    row='Package: pepisgw\nStatus: install ok installed\nArchitecture: arm64\nVersion: '+old+'\nDescription: PepisGW\n'
    status=tmp/'status'
    status.write_bytes(b'\n\n'.join(db+[row.encode()]))
    result=sp.check_output(['apt-get','--simulate','--no-install-recommends','--no-remove',
        '-o','Dir::State::status='+str(status),'-o','Dir::Cache::pkgcache=','-o','Dir::Cache::srcpkgcache=',
        'install',str(package)],env=dict(os.environ,LC_ALL='C'),text=True,timeout=180)
    assert 'Inst pepisgw ['+old+'] ('+version+' ' in result,result
    assert 'Conf pepisgw ('+version+' ' in result,result


def test_client(tag,tmp):
    client=dist/'clients'/tag
    sys.path.insert(0,str(client))
    import ota
    assert ota.VERSION==tag[1:] and ota.PUBLIC.read_bytes()==(root/'release.pub').read_bytes()
    def fetch(url,*args):
        if url==ota.API:
            return json.dumps({'tag_name':'v'+version}).encode()
        assert '/releases/download/v'+version+'/' in url
        return (dist/url.rsplit('/',1)[1]).read_bytes()
    with patch.multiple(ota,CACHE=tmp,STATE=tmp/'ota.json',LOCK=tmp/'lock',fetch=fetch), \
         patch.object(ota,'apt',side_effect=lambda path:simulate(path,ota.VERSION,tmp)) as apt, \
         patch.object(ota,'healthy',return_value=True),patch('coordination.guard'):
        assert not ota.worker('check') and ota.status()['available'] and ota.status()['latest']==version
        ota.write(requested=version)
        assert not ota.worker('install') and ota.status()['phase']=='done'
        apt.assert_called_once()
        print(tag,'->',version,'signed client and APT simulation OK',flush=True)


if __name__=='__main__':
    if not __debug__:
        sys.exit('Run without -O')
    with tempfile.TemporaryDirectory() as work:
        if len(sys.argv)>1:
            test_client(sys.argv[1],Path(work))
        else:
            verify_payload(Path(work))
            tags=sorted(t.name for t in (dist/'clients').iterdir() if re.fullmatch(r'v\d+\.\d+(?:\.\d+)?',t.name))
            assert {'v2.0','v2.1'}<=set(tags)
            for tag in tags:
                if tag!='v'+version:
                    sp.run([sys.executable,'-B',__file__,tag],check=True)
