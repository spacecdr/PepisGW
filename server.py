"""PepisGW. HTTP on USB, authenticated HTTPS on Wi-Fi in either mode."""
from collections import defaultdict, deque
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import fcntl
import hashlib
import hmac
import ipaddress
import json
from pathlib import Path
import secrets
import socket
import ssl
import struct
import threading
import time
import device
import admin_auth
import monitor
import history
import tailnet
import operations
import ota
import power
import coordination as coord
import storage
import volumes

WEB = Path(__file__).parent / 'web'
FILES = {'/en.js':('en.js','application/javascript; charset=utf-8'),
         '/i18n.js':('i18n.js','application/javascript; charset=utf-8'),
         '/choices.js':('choices.js','application/javascript'),'/system.js':('system.js','application/javascript'),'/favicon.svg':('favicon.svg','image/svg+xml'), '/':('index.html','text/html; charset=utf-8'), '/app.js':('app.js','application/javascript'),
         '/support.js':('support.js','application/javascript'), '/wan.js':('wan.js','application/javascript'), '/feedback.js':('feedback.js','application/javascript'), '/dns.js':('dns.js','application/javascript'), '/tools.js':('tools.js','application/javascript'), '/tools.css':('tools.css','text/css'),
         '/style.css':('style.css','text/css'), '/dm.woff2':('dm.woff2','font/woff2'),
         '/icons.svg':('icons.svg','image/svg+xml')}
SESSIONS = {}
FAILURES = defaultdict(deque)
auth_lock = threading.Lock()
write_gate = threading.Lock()
cookie_name = '__Host-pepis'
session_lifetime = 1800
READS = {'/api/history':history.diagnose, '/api/traffic':monitor.traffic, '/api/journal':monitor.journal, '/api/inventory':monitor.inventory,
         '/api/interfaces':lambda _:monitor.links(), '/api/containers':lambda a:operations.docker_list(a.get('storage','internal')),
         '/api/hotdns-info':lambda _:device.dns_info(), '/api/task':lambda _:dict(operations.job)}


# Read under auth_lock. A terminal reset also invalidates existing cookies and
# login throttling state, even if the panel stays running throughout the change.
admin_record=None


def current_admin():
    global admin_record
    record=(device.DATA/'admin').read_bytes()
    if admin_record!=record:
        SESSIONS.clear()
        FAILURES.clear()
        admin_record=record
    return record


def login(ip, body, replacement=None, keep=None):
    global admin_record
    now = time.monotonic()
    with auth_lock:
        record=current_admin()
        for host in list(FAILURES):
            attempts = FAILURES[host]
            while attempts and now - attempts[0] > 60:
                attempts.popleft()
            if not attempts:
                del FAILURES[host]
        attempts = FAILURES[ip]
        if len(attempts)>=6:
            return 429, ''
        salt, expected = record.split(b':',1)
        actual = hashlib.pbkdf2_hmac('sha256',body['password'].encode(),salt,240000)
        if body['user']!='admin' or not hmac.compare_digest(actual, expected):
            attempts.append(now)
            return 401, ''
        attempts.clear()
        if replacement is not None:
            device.require(replacement!=body['password'],'Scegli una password diversa.')
            admin_record=admin_auth.replace(device.DATA,replacement,expected=record)
            for key in list(SESSIONS):
                if key!=keep:
                    del SESSIONS[key]
            return 200,''
        for key in list(SESSIONS):
            if SESSIONS[key] < now:
                del SESSIONS[key]
        if len(SESSIONS)>=32:
            del SESSIONS[min(SESSIONS,key=SESSIONS.get)]
        key = secrets.token_urlsafe(32)
        SESSIONS[key]=time.monotonic()+session_lifetime
        return 200,key


def interface_ip(sock, name):
    request = struct.pack('256s',name.encode())
    return socket.inet_ntoa(fcntl.ioctl(sock.fileno(),0x8915,request)[20:24])


class Panel(ThreadingHTTPServer):
    allow_reuse_address = True
    def __init__(self, iface, port):
        self.slots=threading.BoundedSemaphore(10 if iface.startswith('usb') else 6)
        self.iface = iface
        self.tls = port==443
        self.current_ip = None
        self.cert_lock = threading.Lock()
        super().__init__(('',port),Handler,bind_and_activate=False)
        self.socket.setsockopt(socket.SOL_SOCKET,socket.SO_BINDTODEVICE,iface.encode()+b'\0')
        self.server_bind()
        self.server_activate()

    def context(self, address):
        with self.cert_lock:
            if self.current_ip!=address:
                stem = 'tailnet' if self.iface=='tailscale0' else 'panel'
                key = device.DATA/(stem+'.key')
                cert = device.DATA/(stem+'.crt')
                if not key.exists():
                    device.run('openssl','genpkey','-algorithm','EC','-pkeyopt','ec_paramgen_curve:prime256v1','-out',str(key))
                if not cert.exists() or not device.run('openssl','x509','-in',str(cert),'-noout',
                                                        '-checkip',address,optional=True).endswith('does match certificate'):
                    device.run('openssl','req','-new','-x509','-key',str(key),'-days','1825',
                               '-subj','/CN=PepisGW','-addext','subjectAltName=IP:'+address,
                               '-out',str(cert))
                self.ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                self.ctx.load_cert_chain(cert,key)
                self.current_ip=address
            return self.ctx

    def process_request(self,request,client_address):
        if not self.slots.acquire(False):
            self.shutdown_request(request)
            return
        super().process_request(request,client_address)

    def process_request_thread(self,request,client_address):
        try:
            request.settimeout(8)
            address=request.getsockname()[0]
            # USB has a fixed address and SO_BINDTODEVICE. Avoid network ioctls
            # on this path while the Wi-Fi driver is changing modes.
            expected=device.USB if self.iface in ('usb0','usb1') else interface_ip(request,self.iface)
            if address!=expected:
                return
            if self.tls:
                request=self.context(address).wrap_socket(request,server_side=True)
            self.finish_request(request,client_address)
        except (ConnectionError,ssl.SSLError,TimeoutError,OSError):
            pass
        finally:
            self.shutdown_request(request)
            self.slots.release()


def recovery(action):
    if action=='gatewayOff':
        with coord.gateway:
            device.run('systemctl','start','pepispanel-usb@off.service',timeout=25)
            device.require(not device.usb_gateway.saved() and device.usb_gateway.STATE.read_text()=='off',
                           'Disattivazione non confermata.')
            device.cached_at=0
    elif action=='restartWAN':
        device.run('systemctl','restart','pepisgw-wan.service',timeout=25)
        device.cached_at=0
    elif action=='restartDNS':
        device.run('systemctl','restart','pepisgw-dns.service',timeout=25)
    elif action=='stopStorage':
        name=volumes.identifier(storage.current())
        device.run('systemctl','--no-block','stop','pepisgw-store@'+name)
    else:
        device.require(action=='status')
    return dict(wan=device.run('systemctl','is-active','pepisgw-wan.service',optional=True,timeout=4),
                gateway=device.usb_gateway.saved(),archive=storage.current(),version=device.VERSION,
                dns=device.run('systemctl','is-active','pepisgw-dns.service',optional=True,timeout=4))


class Handler(BaseHTTPRequestHandler):
    server_version='PepisGW'
    sys_version=''

    def log_message(self, *args):
        pass

    def reply(self,code,body,kind='application/json',headers=None):
        data=body if isinstance(body,bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Type',kind)
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store' if kind.startswith(('application/json','text/html')) else 'no-cache')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'")
        for k,v in (headers or {}).items():
            self.send_header(k,v)
        self.end_headers()
        self.wfile.write(data)

    def dispatch(self):
        ip=self.connection.getsockname()[0]
        remote=self.server.iface=='tailscale0'
        usb=self.server.iface in ('usb0','usb1') and ip==device.USB
        if self.headers.get('Host') not in (ip, f'{ip}:{self.server.server_port}'):
            return self.reply(403,{'error':'Usa l’indirizzo IP del pannello.'})
        if not usb and not self.server.tls:
            return self.reply(302,{},headers={'Location':f'https://{ip}/'})
        post=self.command=='POST'
        if self.path in ('/recupero','/recovery.js','/api/recovery') and not usb:
            return self.reply(404,{})
        if not post and self.path in ('/recupero','/recovery.js'):
            page=self.path=='/recupero'
            return self.reply(200,(WEB/('recovery.html' if page else 'recovery.js')).read_bytes(),
                              'text/html; charset=utf-8' if page else 'application/javascript')
        if not post and self.path in FILES:
            name,kind=FILES[self.path]
            body=(WEB/name).read_bytes()
            if name=='index.html':
                body=body.replace(b'@@VERSION@@',device.VERSION.encode('ascii'))
            return self.reply(200,body,kind)
        if post:
            scheme='http' if usb else 'https'
            if (self.headers.get('Origin')!=f'{scheme}://{ip}' or self.headers.get('X-Pepis')!='1'
                or self.headers.get_content_type()!='application/json'):
                return self.reply(403,{'error':'Origine della richiesta non valida.'})
            length=int(self.headers.get('Content-Length','0'))
            limit=512000 if self.path in ('/api/preview','/api/restore') else 65536 if self.path=='/api/hotdns' else 4096
            device.require(0<length<=limit)
            data=json.loads(self.rfile.read(length))
            device.require(isinstance(data,dict))
        if not usb:
            cookies=SimpleCookie(self.headers.get('Cookie',''))
            token=cookies[cookie_name].value if cookie_name in cookies else ''
            if post and self.path=='/api/login':
                status,key=login(self.client_address[0],data)
                if status!=200:
                    return self.reply(status,{'error':'Attendi un minuto.' if status==429 else 'Credenziali errate.'})
                return self.reply(200,{},headers={'Set-Cookie':f'{cookie_name}={key}; Path=/; Secure; HttpOnly; SameSite=Strict'})
            with auth_lock:
                current_admin()
                if post and self.path=='/api/logout':
                    SESSIONS.pop(token,None)
                    return self.reply(200,{},headers={'Set-Cookie':f'{cookie_name}=; Max-Age=0; Path=/; Secure; HttpOnly; SameSite=Strict'})
                if SESSIONS.get(token,0)<time.monotonic():
                    return self.reply(401,{'login':True})
                if (post and self.path not in READS and (self.path!='/api/tailnet' or data.get('op'))) or self.headers.get('X-Pepis-Active')=='1':
                    SESSIONS[token]=time.monotonic()+session_lifetime
        changing=post and self.path not in READS and not (
            (self.path=='/api/tailnet' and not data.get('op')) or
            (self.path=='/api/recovery' and data.get('action')=='status'))
        if changing and not write_gate.acquire(False):
            return self.reply(409,{'error':power.WAIT})
        try:
            if changing and power.pending():
                return self.reply(409,{'error':power.PENDING})
            return self.authorized(post,data if post else None,usb,remote,None if usb else token)
        finally:
            if changing:
                write_gate.release()

    def authorized(self,post,data,usb,remote,token):
        if post and self.path=='/api/power':
            result=power.schedule(data)
            print('PepisGW',result['action'],'via',self.server.iface,flush=True)
            return self.reply(202,result)
        if post and self.path=='/api/ota':
            device.require(device.lock.acquire(timeout=6),'Operazione di sistema in corso.')
            try:
                coord.enter()
                try:
                    if data.get('action')=='install':
                        coord.guard('restore',False)
                    return self.reply(202,ota.start(data))
                finally:
                    coord.link.release()
            finally:
                device.lock.release()
        if post and self.path not in READS and self.path!='/api/recovery' and ota.status()['busy']:
            return self.reply(409,{'error':'Attendi il completamento dell’operazione OTA.'})
        if post and self.path=='/api/password':
            device.require(isinstance(data.get('new'),str) and isinstance(data.get('current'),str))
            status,_=login(self.client_address[0],dict(user='admin',password=data['current']),data['new'],None if usb else token)
            if status!=200:
                return self.reply(429 if status==429 else 400,{'error':'Attendi un minuto.' if status==429 else 'Password attuale errata.'})
            return self.reply(200,{})
        if post and self.path in ('/api/backup','/api/preview','/api/restore'):
            import configuration
            if self.path=='/api/restore':
                return self.reply(202,device.schedule('restore',data))
            device.require(device.lock.acquire(timeout=8),'Operazione in corso. Riprova fra poco.')
            try:
                result=configuration.export(data) if self.path=='/api/backup' else configuration.plan(data)[-1]
                return self.reply(200,result)
            finally:
                device.lock.release()
        if post and self.path=='/api/tailnet':
            if remote and data.get('op'):
                return self.reply(403,{'error':'La gestione di Tailscale richiede USB o Wi-Fi locale.'})
            if data.get('op'):
                coord.enter()
                try:
                    return self.reply(200,tailnet.action(data['op']))
                finally:
                    coord.link.release()
            return self.reply(200,tailnet.state(not remote))
        if post and usb and self.path=='/api/recovery':
            return self.reply(200,recovery(data.get('action')))
        if post and self.path in READS:
            return self.reply(200,READS[self.path](data))
        if post and self.path in ('/api/diagnose','/api/docker'):
            return self.reply(202,operations.start(self.path[5:],data))
        if not post and self.path=='/api/status':
            return self.reply(200,dict(device.snapshot(),power=power.status(),ota=ota.status(),usb=usb,remote=remote,taskBusy=operations.lock.locked()))
        if not post and self.path=='/api/zones':
            return self.reply(200,device.ZONES)
        if post and self.path in ('/api/wan','/api/hotdns','/api/usb','/api/scan','/api/client','/api/mode','/api/lan','/api/wifi','/api/clock','/api/lte'):
            return self.reply(202,device.schedule(self.path.split('/')[-1],data))
        return self.reply(404,{})

    def do_GET(self):
        try:
            self.dispatch()
        except (ipaddress.AddressValueError,ipaddress.NetmaskValueError):
            self.reply(400,{'error':'Indirizzo IPv4 non valido.'})
        except (KeyError,TypeError,AttributeError,ValueError) as exc:
            self.reply(400,{'error':str(exc) if type(exc)==ValueError else 'Controlla i valori inseriti.'})
        except Exception as exc:
            print('Errore richiesta:',type(exc).__name__,flush=True)
            self.reply(503,{'error':'Servizio temporaneamente non disponibile.'})

    do_POST=do_GET


def listen(iface,port):
    # A missing interface or a changed ifindex must not take down other listeners.
    while True:
        try:
            index=socket.if_nametoindex(iface)
            with Panel(iface,port) as server:
                server.timeout=3
                last=0
                while socket.if_nametoindex(iface)==index:
                    if (port==443 or iface.startswith('usb')) and time.monotonic()-last>5:
                        last=time.monotonic()
                        try:
                            (Path('/run/pepisgw-panel')/iface).write_text(str(last))
                        except OSError:
                            pass
                    server.handle_request()
        except OSError:
            time.sleep(3)


if __name__=='__main__':
    for iface,port in [('usb0',80),('usb1',80),('wlan0',443),('wlan0',80),('tailscale0',443)]:
        threading.Thread(target=listen,args=(iface,port),daemon=True).start()
    threading.Thread(target=monitor.sample,daemon=True).start()
    for _ in range(12):
        try:
            if device.snapshot().get('version')==device.VERSION and any(Path('/run/pepisgw-panel',port).exists() for port in ('usb0','usb1','wlan0')):
                Path('/run/pepisgw-panel/ready').write_text(device.VERSION)
                break
        except Exception as exc:
            print('Avvio pannello',type(exc).__name__,flush=True)
        time.sleep(2)
    threading.Event().wait()
