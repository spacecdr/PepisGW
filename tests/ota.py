"""Offline release checks. Run with the signed release in dist/ on Debian ARM64."""
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import ota

root=Path(__file__).resolve().parents[1]/'dist'
release=ota.VERSION
package=root/('pepisgw_'+release+'_arm64.deb')
def fixture(url,*a):
    if url==ota.API:
        return json.dumps({'tag_name':'v'+release}).encode()
    return (root/url.rsplit('/',1)[1]).read_bytes()

assert ota.version('1.10.0')>ota.version('1.9')
assert ota.version('2.0')==ota.version('2.0.0')
for bad in ('2.0-rc1','2.3/../abc','https://invalid','2.0.0.1'):
    try:ota.version(bad)
    except ValueError:pass
    else:raise AssertionError(bad)
with tempfile.TemporaryDirectory() as tmp,patch.object(ota,'CACHE',Path(tmp)),patch.object(ota,'STATE',Path(tmp)/'state'),patch.object(ota,'LOCK',Path(tmp)/'lock'),patch.object(ota,'VERSION','1.0'),patch.object(ota,'fetch',side_effect=fixture),patch.object(ota,'apt') as install,patch.object(ota,'healthy',return_value=True),patch('coordination.guard'):
    assert not ota.worker('check') and ota.status()['available']
    ota.write(requested=release)
    assert not ota.worker('install')
    install.assert_called_once()
    assert ota.status()['phase']=='done'
    install.reset_mock()
    for part in ('pepisgw.sha256','pepisgw.sha256.sig',package.name):
        def damaged(url,*a):
            result=fixture(url)
            return result+b'!' if url.endswith('/'+part) else result
        assert not ota.worker('check')
        ota.write(requested=release)
        with patch.object(ota,'fetch',side_effect=damaged):
            assert ota.worker('install')==1
        assert ota.status()['phase']=='error'
        install.assert_not_called()
    ota.write(requested='1.1')
    assert ota.worker('install')==1
    install.assert_not_called()
print('Signed direct update, tag validation, changed release and corruption checks OK')
