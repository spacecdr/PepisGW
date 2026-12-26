#!/bin/sh
# Use isolated interfaces and temporary DHCP and DNS state.
set -eu
cd "$(dirname "$0")/.."
unshare -n sh -eu <<'LAB'
ip link set lo up
ip link add wlan0 type veth peer name client0
unshare -n sleep 300 &
client=$!
trap 'kill "$client" 2>/dev/null || true' EXIT
sleep .3
ip link set client0 netns "$client"
nsenter -t "$client" -n ip link set client0 address 02:00:00:00:00:01 up
nsenter -t "$client" -n ip addr add 192.168.4.20/24 dev client0
ip link set wlan0 up
ip addr add 192.168.4.1/24 dev wlan0
ip addr add 192.168.4.99/24 dev wlan0
ip link add usb0 type veth peer name usbpeer
ip link set usbpeer netns "$client"
nsenter -t "$client" -n ip link set usbpeer address 02:00:00:00:00:01 up
nsenter -t "$client" -n ip addr add 192.168.5.11/24 dev usbpeer
ip link set usb0 up
ip addr add 192.168.5.1/24 dev usb0
export client
python3 -Bu - <<'PY'
import os,subprocess as s,tempfile,time,json,shutil
import hotdns as h,ap_resolver as a
p=h.Path(tempfile.mkdtemp(prefix='pgw-dnstest-',dir='/run'))
p.chmod(0o755)
h.CONFIG=p/'hotspot.json'
h.LEASES=p/'leases'
h.HOSTS=p/'.pepisgw-hosts'
h.DHCP=p/'legacy'
h.USB_PIDS={'usb0':p/'usb.pid'}
h.USB_LEASES={'usb0':p/'usb.leases'}
h.PID=p/'dns.pid'
a.ROOT=p
gw=h.ip.IPv4Interface('192.168.4.1/24')
c=h.defaults()
c.update(bind=True,forwarders=['192.168.4.99'],leases=[dict(mac='02:00:00:00:00:01',name='nas',ip='192.168.4.20')])
c['zones'][0]['records']=[dict(owner=o,type=t,value=v,ttl=180) for o,t,v in [('app','A','192.168.4.44'),('app','AAAA','fd00::44'),('www','CNAME','app.openstick.lab'),('@','TXT','test'),('mx','A','192.168.4.33'),('@','MX','10 mx.openstick.lab'),('_http._tcp','SRV','10 5 80 app.openstick.lab'),('@','CAA','0 issue letsencrypt.org')]]
c['zones'][0]['records'][0]['ptr']=True
c['zones'][0]['records'][1]['ptr']=True
c['ptr']=[dict(ip='192.168.4.45',name='manual.openstick.lab',ttl=60)]
c['leases'].append(dict(scope='usb',mac='02:00:00:00:00:01',name='usbnas',ip='192.168.5.31'))
c=h.prepare(c,gw)
h.write(h.CONFIG,json.dumps(c))
(p/'dhcp.conf').write_text(h.reservations(c))
base=['dnsmasq','--no-resolv','--bind-interfaces','--except-interface=lo','--keep-in-foreground','--no-hosts']
procs=[]
def dm(*args):
 f=s.Popen(base+list(args))
 procs.append(f)
 time.sleep(.4)
 assert f.poll()==None
def inside(*args):
 return s.check_output(['nsenter','-t',os.environ['client'],'-n',*args],text=True,timeout=10).strip()
def qry(name,t,test):
 result=inside('dig','@192.168.4.1',name,t,'+short','+time=2','+tries=1')
 print(name,t,result)
 assert test in result
try:
 dm('--conf-file='+str(p/'dhcp.conf'),'--listen-address=192.168.4.1','--dhcp-range=192.168.4.50,192.168.4.100,3600','--dhcp-leasefile='+str(h.LEASES),'--pid-file='+str(h.PID),'--address=/provider.test/192.0.2.9')
 dm('--conf-file=/dev/null','--listen-address=192.168.4.99','--pid-file='+str(p/'sim.pid'),'--address=/external.test/192.0.2.11')
 print('pid',h.interfaces(c))
 print(inside('python3','-c',"""import socket,struct
s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
s.setsockopt(socket.SOL_SOCKET,socket.SO_BROADCAST,1)
s.setsockopt(socket.SOL_SOCKET,socket.SO_BINDTODEVICE,b'client0')
s.bind(('',68));s.settimeout(4)
packet=struct.pack('!BBBBIHH',1,1,6,0,1234,0,32768)+bytes(16)+bytes.fromhex('020000000001')+bytes(202)+bytes.fromhex('6382536335010137040103060fff')+bytes(50)
s.sendto(packet,('255.255.255.255',67))
r=s.recv(2048)
assert socket.inet_ntoa(r[16:20])=='192.168.4.20',socket.inet_ntoa(r[16:20])
assert b'\\x06\\x04'+socket.inet_aton('192.168.4.1') in r[240:],r[240:]
print('DHCP address, DNS and domain',socket.inet_ntoa(r[16:20]),'192.168.4.1',b'openstick.lab' in r[240:])"""))
 a.tick()
 import usb_gateway as u
 u.STATE=p/'state';u.OPTIONS=p/'options';u.reload_usb=lambda:None
 u.apply(False)
 (p/'usb.conf').write_text('dhcp-hostsfile='+str(h.HOSTS)+'\ndhcp-optsfile='+str(u.OPTIONS)+'\n')
 dm('--conf-file='+str(p/'usb.conf'),'--listen-address=192.168.5.1','--dhcp-range=192.168.5.10,192.168.5.254,3600','--dhcp-leasefile='+str(p/'usb.leases'),'--pid-file='+str(p/'usb.pid'))
 a.tick()
 print('USB SOA',inside('dig','@192.168.5.1','openstick.lab','SOA','+short','+time=1','+tries=1'))
 assert inside('dig','@192.168.5.1','nas.openstick.lab','A','+short','+time=1','+tries=1')=='192.168.4.20'
 qry('usbnas.openstick.lab','A','192.168.5.31')
 for enabled,offer in ((False,False),(False,True),(True,False),(True,True),(False,False)):
  c['usbDNS']='always' if offer else 'never'
  h.write(h.CONFIG,json.dumps(c))
  u.apply(enabled)
  procs[-1].send_signal(1)
  time.sleep(.5)
  assert u.saved()==enabled
  print(inside('python3','-c','enabled='+str(enabled)+'\noffer='+str(offer)+'\n'+"""import socket,struct
s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
s.setsockopt(socket.SOL_SOCKET,socket.SO_BROADCAST,1)
s.setsockopt(socket.SOL_SOCKET,socket.SO_BINDTODEVICE,b'usbpeer')
s.bind(('',68));s.settimeout(4)
packet=struct.pack('!BBBBIHH',1,1,6,0,1234,0,32768)+bytes(16)+bytes.fromhex('020000000001')+bytes(202)+bytes.fromhex('6382536335010137040103060fff')+bytes(50)
s.sendto(packet,('255.255.255.255',67))
r=s.recv(2048)
assert socket.inet_ntoa(r[16:20])=='192.168.5.31',socket.inet_ntoa(r[16:20])
assert (b'openstick.lab' in r)==offer
opts={};i=240
while i<len(r) and r[i]!=255:
 if r[i]==0:i+=1;continue
 n=r[i+1];opts[r[i]]=r[i+2:i+2+n];i+=2+n
for option in (3,6):
 assert opts.get(option)==(socket.inet_aton('192.168.5.1') if (enabled if option==3 else offer) else None),opts
print('USB gateway',enabled,'offer DNS',offer,'DHCP OK')"""))
 qry('nas.openstick.lab','A','192.168.4.20')
 qry('app.openstick.lab','AAAA','fd00::44')
 qry('www.openstick.lab','A','192.168.4.44')
 qry('openstick.lab','SOA','ns1.openstick.lab')
 qry('20.4.168.192.in-addr.arpa','PTR','nas.openstick.lab')
 qry('44.4.168.192.in-addr.arpa','PTR','app.openstick.lab')
 qry('45.4.168.192.in-addr.arpa','PTR','manual.openstick.lab')
 qry(h.ip.ip_address('fd00::44').reverse_pointer,'PTR','app.openstick.lab')
 h.LEASES.write_text('0 02:00:00:00:00:02 192.168.4.53 tablet *\n')
 a.tick()
 qry('tablet.openstick.lab','A','192.168.4.53')
 qry('53.4.168.192.in-addr.arpa','PTR','tablet.openstick.lab')
 h.LEASES.write_text('')
 a.tick()
 assert not inside('dig','@192.168.4.1','tablet.openstick.lab','A','+short','+time=1','+tries=1')
 assert not inside('dig','@192.168.4.1','53.4.168.192.in-addr.arpa','PTR','+short','+time=1','+tries=1')
 print('DHCP removal OK')
 c.update(bind=False,provider=False,manual=['192.168.4.99'],rev=c['rev']+1)
 h.write(h.CONFIG,json.dumps(c))
 a.tick()
 time.sleep(1)
 qry('external.test','A','192.0.2.11')
 c.update(provider=True,rev=c['rev']+1)
 h.write(h.CONFIG,json.dumps(c))
 a.tick()
 qry('provider.test','A','192.0.2.9')
 # Simulate the radio changing from access point to an authorized client.
 h.PID=p/'inactive-ap.pid'
 profile='11111111-2222-3333-4444-555555555555'
 h.wifi_client=lambda:(profile,gw)
 c.update(bind=True,clientProfile=profile,rev=c['rev']+1)
 h.write(h.CONFIG,json.dumps(c))
 a.tick()
 qry('openstick.lab','SOA','ns1.openstick.lab')
 assert 'wlan0' not in h.interfaces(c) and 'wlan0' in h.listeners(c)
 h.wifi_client=lambda:('22222222-2222-3333-4444-555555555555',gw)
 a.tick()
 assert 'wlan0' not in h.listeners(c)
 assert inside('dig','@192.168.5.1','nas.openstick.lab','A','+short','+time=1','+tries=1')=='192.168.4.20'
 qry('provider.test','A','192.0.2.9')
 print('USB gateway independent, client authorization revoked OK')
 print('ALL PASSED')
finally:
 a.stop()
 for f in procs:
  f.terminate();f.wait(timeout=3)
 shutil.rmtree(p)
PY
LAB
