#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
unshare -n sh -eu <<'LAB'
ip link set lo up
for iface in wlan0 wwan0 usb0 docker0; do
    ip link add "$iface" type veth peer name "p$iface"
    ip link set "$iface" up
    ip link set "p$iface" up
done
ip addr add 192.168.10.2/24 dev wlan0
ip addr add 10.1.1.2/24 dev wwan0
ip addr add 192.168.5.1/24 dev usb0
ip addr add 172.17.0.1/16 dev docker0
ip route add default via 192.168.10.1 dev wlan0 metric 600 src 192.168.10.2
ip route add default via 10.1.1.1 dev wwan0 metric 700
ip -6 addr add 2001:db8:1::2/64 dev wlan0 nodad
ip -6 route add default via 2001:db8:1::1 dev wlan0
echo 1 >/proc/sys/net/ipv4/ip_forward
python3 -Bu - <<'PY'
import wan as w, subprocess
from wan import ip

def via(dest, *args):
    try:
        return ip('route','get',dest,*args).split(' dev ')[1].split()[0]
    except subprocess.CalledProcessError:
        return ''

ip('rule','add','pref','5210','fwmark',w.TS_MARK,'lookup','main')
ip('rule','add','pref','5270','lookup','52')
ip('route','add','100.88.1.1/32','dev','lo','table','52')
w.rules()
w.rules()
p=w.Policy()
def use(mode, expect, ap=False):
    links,old=w.routes(ap)
    p.update(mode,ap,links)
    p.active,reason=p.choose()
    assert p.active==expect,(p.active,expect)
    path=links.get(p.active,{})
    w.apply_routes(path,old)
    assert w.routes(ap)[1]==path,(w.routes(ap)[1],path)
    dev=path.get('-4',('',))[0]
    for args in [(),('from','192.168.5.2','iif','usb0'),('from','172.17.0.2','iif','docker0')]:
        assert via('203.0.113.1',*args)==dev,(dev,args)
    assert via('203.0.113.1','mark','0x80000')==dev
    assert via('100.88.1.1')=='lo'
    assert via('2001:db8:2::1')==('wlan0' if dev=='wlan0' else '')
    for dest,name in [('192.168.5.55','usb0'),('192.168.10.3','wlan0'),('172.17.0.2','docker0')]:
        assert via(dest)==name
    print(mode,ap,dev,reason)

use('wifi','wifi')
use('mobile','mobile')
assert via('203.0.113.2','oif','wlan0','mark',w.MARK)=='wlan0'
assert 'via ' not in ip('route','get','203.0.113.2','oif','wlan0')
for mode in ('wifi','mobile','wifi'):
    w.guard_mobile(mode)
    nft=subprocess.check_output(['nft','list','table','inet','pepisgw_wan'],text=True)
    assert ('drop' in nft)==(mode=='wifi'),nft
for first,second in [('wifi','mobile'),('mobile','wifi')]:
    mode='prefer-'+first
    p=w.Policy()
    use(mode,first)
    p.record(first,False)
    use(mode,first)
    p.record(first,False)
    use(mode,first)
    p.record(second,True)
    use(mode,second)
    p.record(first,True)
    use(mode,second)
    p.record(first,True)
    use(mode,first)
use('wifi','mobile',True)
ip('route','del','default','dev','wwan0')
use('wifi','',True)
use('mobile','')
use('prefer-mobile','wifi')
ip('route','del','default','dev','wlan0')
ip('route','add','default','dev','wwan0')
use('wifi','')
use('prefer-wifi','mobile')
w.rules(remove=True)
assert via('203.0.113.1')=='wwan0'
print('WAN OK')
PY
LAB
