"""Run a private DNS listener on active shared AP and USB interfaces."""
import json
import os
import shutil
import signal
import subprocess as sp
import time
import hotdns as h

ROOT=h.RUNTIME
child=None
current=None
last_records=None
quit_now=False


def nft(rules):
    sp.run(['nft','-f','-'],input=rules,text=True,check=True,timeout=5)


def redirect(ifaces=None):
    text='add table ip pgw_hotdns\ndelete table ip pgw_hotdns\n'
    if ifaces:
        text+='add table ip pgw_hotdns\n'
        text+='add chain ip pgw_hotdns clients { type nat hook prerouting priority -105; policy accept; }\n'
        text+='add chain ip pgw_hotdns local { type filter hook input priority -10; policy accept; }\n'
        for port,(_,gw) in ifaces.items():
            text+=f'add rule ip pgw_hotdns clients iifname "{port}" ip saddr {gw.network} ip daddr {gw.ip} meta l4proto {{ udp, tcp }} th dport 53 dnat to {gw.ip}:1053\n'
            text+=f'add rule ip pgw_hotdns local iifname != "lo" ip daddr {gw.ip} meta l4proto {{ udp, tcp }} th dport 1053 ct original proto-dst != 53 drop\n'
            text+=f'add rule ip pgw_hotdns local iifname != {{ "lo", "{port}" }} ip daddr {gw.ip} meta l4proto {{ udp, tcp }} th dport 1053 drop\n'
    nft(text)


def report(mode,detail,rev=0,serial=0):
    state=json.dumps(dict(mode=mode,detail=detail,rev=rev,serial=serial))
    path=ROOT/'status'
    if not path.exists() or path.read_text()!=state:
        print(detail,flush=True)
        h.write(path,state,0o644)


def stop():
    global child,current,last_records
    redirect()
    if child and child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=6)
        except sp.TimeoutExpired:
            child.kill()
            child.wait()
    child=current=last_records=None


def tick():
    global child,current,last_records
    c=h.load()
    ifaces=h.listeners(c)
    pid=tuple(ifaces.items())
    mode='bind' if c['bind'] else ('provider' if c['provider'] else 'manual')
    key=(c['rev'],pid) if pid and mode!='provider' else None
    if key!=current or (child and child.poll() is not None):
        stop()
    if not key:
        report('provider' if pid else 'idle','DNS della connessione attiva' if pid else 'In attesa di USB o hotspot',c['rev'])
        return
    listeners=list(dict.fromkeys(pair[1] for pair in ifaces.values()))
    gw=listeners[0]
    live=h.clients(c) if c['bind'] else []
    names=[(x['name'],x['ip']) for x in h.records(c,live)]
    if child and names==last_records:
        return
    serial_file=h.CONFIG.with_suffix('.serial')
    serial=max(int(time.time()),c['rev'],int(serial_file.read_text())+1 if serial_file.exists() else 1)
    if mode=='bind':
        work=ROOT/'work'
        work.mkdir(exist_ok=True)
        shutil.chown(work,user='bind',group='bind')
        h.render(c,live,ROOT,serial,listeners)
        h.write(serial_file,str(serial))
        user='bind'
        cmd=['/usr/sbin/named','-4','-g','-n','1','-c',str(ROOT/'named.conf')]
    else:
        user='nobody'
        cmd=['/usr/sbin/dnsmasq','--conf-file=/dev/null','--keep-in-foreground','--no-hosts','--no-resolv',
             '--pid-file=','--port=1053','--except-interface=lo','--bind-interfaces',*['--listen-address='+str(item.ip) for item in listeners]]
        cmd.extend('--server='+s for s in c['manual'])
    if child:
        child.send_signal(signal.SIGHUP)
    else:
        child=sp.Popen(cmd,user=user,group='bind' if user=='bind' else 'nogroup',extra_groups=[],cwd=ROOT)
    for _ in range(20):
        time.sleep(.25)
        if child.poll() is not None:
            raise RuntimeError('Listener DNS terminato.')
        if mode=='manual':
            break
        res=sp.run(['dig','-p','1053','@'+str(gw.ip),c['domain']+'.','SOA','+short','+time=1','+tries=1'],
                   capture_output=True,text=True,timeout=3)
        if res.returncode==0 and str(serial) in res.stdout.split():
            break
    else:
        raise RuntimeError('SOA non verificato.')
    if current!=key:
        redirect(ifaces)
    current,last_records=key,names
    report(mode,'BIND attivo' if c['bind'] else 'Inoltro DNS manuale attivo',c['rev'],serial if c['bind'] else 0)


def shutdown(*args):
    global quit_now
    quit_now=True


def main():
    signal.signal(signal.SIGTERM,shutdown)
    redirect()
    try:
        while not quit_now:
            try:
                tick()
            except Exception as exc:
                print(type(exc).__name__,str(exc)[:240],flush=True)
                stop()
                report('error','Errore DNS. Controlla il registro. Risoluzione predefinita attiva.')
                time.sleep(5)
            time.sleep(2)
    finally:
        stop()


if __name__=='__main__':
    main()
