"""Single-target diagnostics and a restricted Docker manager for PepisGW."""
import ipaddress
import coordination as coord
import wan
import registry
import volumes
import storage
import json
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import threading

from device import require, run
from monitor import links, clean, integer

job = {'state':'idle'}
lock = threading.Lock()
LABEL = 'it.pepisgw.managed=1'
DOCKER = ['docker','--host=unix:///run/docker.sock']
RECORDS = ('A','AAAA','CNAME','MX','NS','TXT','PTR','SRV','SOA','CAA','HTTPS')


def progress(text):
    job['progress'] = text


def execute(args, limit=15, data=None, allowed=(0,)):
    result = subprocess.run(args, timeout=limit, input=data, capture_output=True)
    text = clean((result.stdout+result.stderr)[-16000:].decode('utf8','replace')).strip()
    if result.returncode not in allowed:
        raise ValueError(text[-1600:] or 'Comando non completato.')
    return text


def source(iface):
    for item in links():
        if item['name']==iface and item['up']:
            for addr in item['ips']:
                if ':' not in addr:
                    return addr.split('/')[0]
    raise ValueError('Interfaccia senza collegamento IPv4 attivo.')


def target_name(text, dns):
    text = text.strip()
    try:
        addr = ipaddress.ip_address(text)
    except ValueError:
        require(0 < len(text) <= 253 and all(
            re.fullmatch(r'[a-zA-Z0-9_][a-zA-Z0-9_-]{0,62}' if dns else
                         r'[a-zA-Z0-9][a-zA-Z0-9-]{0,62}', part)
            for part in text.rstrip('.').split('.')), 'Indica un solo hostname o indirizzo IP.')
        return text
    require(dns or (addr.version==4 and not addr.is_multicast and not addr.is_unspecified
                    and str(addr)!='255.255.255.255'), 'Indica un indirizzo IPv4 unicast.')
    return str(addr)


def speed(iface, size):
    require(type(size) is int and size in (1,5,20))
    cmd = ['curl','-q','-4','--silent','--show-error','--fail','--max-time','35',
           '--connect-timeout','7','--output','/dev/null','--write-out',
           '%{size_download} %{size_upload} %{time_total} %{time_pretransfer} %{time_starttransfer}']
    if iface:
        cmd.extend(['--interface','if!'+iface])
    progress('Misura della latenza HTTPS…')
    base = 'https://speed.cloudflare.com/'
    def transfer(extra, payload=None):
        out = execute(cmd+extra, 38, payload)
        return list(map(float,out.split()))
    _,_,_,tls,first = transfer([base+'__down?bytes=0'])
    latency = max(0,round((first-tls)*1000,1))
    progress(f'Latenza HTTP {latency} ms · Misura del download…')
    count = size*1000000
    received,_,total,tls,_ = transfer([base+'__down?bytes='+str(count)])
    require(received==count and total>tls, 'Download incompleto.')
    down = round(8*received/(total-tls)/1e6,2)
    progress(f'Download {down} Mbit/s · Misura dell’upload…')
    _,sent,total,tls,_ = transfer(['--header','Expect:', '--data-binary','@-',base+'__up'], bytes(count//4))
    require(sent==count//4 and total>tls,'Upload incompleto.')
    return dict(latency=latency,down=down,up=round(8*sent/(total-tls)/1e6,2),
                text=f'Cloudflare · {iface or "percorso automatico"} · {size*1.25:g} MB · singola richiesta per direzione')


def internet(iface=''):
    s=wan.status()
    require(s.get('active'),'Nessuna uscita Internet. Controlla Internet / WAN.')
    require(not iface or s['links'][s['active']]['dev']==iface,'Seleziona l’interfaccia WAN attiva.')


def diagnose(a):
    op, iface = a['op'], a.get('iface','')
    local = source(iface) if iface else ''
    if op=='speed':
        internet(iface)
        return speed(iface, a['size'])
    target = target_name(a['target'],op=='dns')
    if op=='ping':
        cmd = ['ping','-4','-n','-c','4','-W','2','-w','9']
        if iface:
            cmd += ['-I',iface]
        return dict(text=execute(cmd+[target],12,allowed=(0,1)))
    if op=='trace':
        cmd = ['traceroute','-4','-n','-m','20','-q','1','-w','2']
        if iface:
            cmd += ['-i',iface]
        return dict(text=execute(cmd+[target],48))
    require(op=='dns' and a['record'] in RECORDS)
    server = a.get('dns','').strip()
    if iface and not server:
        server = next(iter(run('nmcli','-g','IP4.DNS','device','show',iface,optional=True).splitlines()),'')
        require(server,'Nessun DNS su questa interfaccia. Specifica il server IPv4.')
    cmd = ['dig','-4','+timeout=4','+tries=1','+noall','+comments','+answer','+authority','+stats','+nocookie']
    if server:
        server = str(ipaddress.IPv4Address(server))
        if iface:
            route = json.loads(run('ip','-j','route','get',server,'from',local))
            require(route and route[0].get('dev')==iface,'Il server DNS usa un’altra interfaccia.')
        cmd += ['@'+server]
    if local:
        cmd += ['-b',local]
    if a['record']=='PTR':
        try:
            target = ipaddress.ip_address(target).reverse_pointer
        except ValueError:
            pass
    return dict(text=execute(cmd+['-q',target,'-t',a['record']],10))


def engine(dest):
    if dest=='internal':
        return DOCKER
    name=storage.selected(dest)
    storage.verify(name)
    cmd=['docker','--host=unix://'+str(storage.SOCK)]
    require(storage.SOCK.is_socket() and run('systemctl','is-active','pepisgw-engine@'+name,optional=True)=='active',
            'Motore di rete non disponibile. Ricollega il disco.')
    return cmd


def docker_list(dest='internal'):
    active=storage.current()
    memory = {line.split(':')[0]:int(line.split()[1])//1024 for line in Path('/proc/meminfo').read_text().splitlines()}
    data = dict(storage=dest,activeStore=active,free=0,ram=memory['MemAvailable'],swap=memory['SwapFree'],available=False,
                containers=[],images=[],volumes=volumes.summary())
    if not shutil.which('docker'):
        return data
    try:
        cmd=engine(dest)
        data['free']=shutil.disk_usage('/var/lib/docker').free if dest=='internal' else storage.free(storage.selected(dest))
        def rows(args, fields):
            fmt = '\t'.join('{{.'+name+'}}' for name in fields.split())
            lines = run(*cmd,*args,'--format',fmt,timeout=10).splitlines()
            return [dict(zip(fields.split(),line.split('\t'))) for line in lines]
        data['containers'] = rows(['ps','-a','--filter','label='+LABEL],
                                  'ID Names Image State Status Ports')
        if data['containers']:
            ids = [row['ID'] for row in data['containers']]
            fmt = '{{.Id}} {{.HostConfig.Memory}} {{.HostConfig.MemorySwap}} {{with index .Config.Labels "it.pepisgw.volume"}}{{.}}{{else}}-{{end}}'
            details = run(*cmd,'inspect','--type=container','--format',fmt,*ids)
            limits = {cid[:12]:(int(size)//1048576,max(0,int(total)-int(size))//1048576,vol if vol!='-' else '')
                      for cid,size,total,vol in (line.split() for line in details.splitlines())}
            for row in data['containers']:
                row['limit'],row['swap'],row['volume'] = limits.get(row['ID'],(0,0,''))
        data['images'] = rows(['image','ls'],'ID Repository Tag Size')
        data['available'] = True
    except (ValueError,RuntimeError,subprocess.TimeoutExpired,OSError) as exc:
        data['error']=str(exc) if isinstance(exc,ValueError) else 'Motore non disponibile. Controlla il disco e il registro.'
    return data


def volume_action(a):
    op = a['op']
    if op=='identify':
        fp,_ = volumes.fingerprint(*volumes.ssh_params(a))
        return dict(text=fp,public=volumes.identity())
    name = volumes.identifier(a['name'])
    if op=='addVolume':
        progress('Salvataggio del disco e connessione…')
        volumes.save(a)
    else:
        volumes.read(name)
    unit=volumes.unit(name)
    cfg=volumes.read(name)
    store=cfg.get('storeMiB')
    if op in ('forgetVolume','disconnectVolume'):
        if store:
            if storage.current()==name:
                if run('systemctl','is-active','pepisgw-engine@'+name,optional=True)=='active':
                    require(not run(*engine('net:'+name),'ps','-q'),'Ferma tutti i container su questo disco.')
                progress('Chiusura del motore e sincronizzazione del disco…')
                run('systemctl','stop','pepisgw-store@'+name,timeout=210)
                require(not storage.current(),'Archivio ancora in uso.')
            if op=='forgetVolume':
                require(not (volumes.BASE/(name+'.initialized')).exists(),
                        'Archivio inizializzato. Conserva il profilo per poterlo riaprire.')
        else:
            d=docker_list()
            require(d['available'],'Docker non disponibile.')
            bound=[row for row in d['containers'] if row.get('volume')==name]
            if op=='forgetVolume':
                require(not bound, 'Il disco è associato a un container. Rimuovi prima il container.')
            require(all(row['State'] in ('created','exited','dead') for row in bound),
                    'Arresta i container che usano il disco prima di scollegarlo.')
        run('systemctl','stop',unit,timeout=28)
        require(not volumes.mounted(name),'Disco ancora montato. Verifica i processi attivi.')
        if op=='forgetVolume':
            volumes.profile(name).unlink()
            (volumes.BASE/(name+'.hosts')).unlink(missing_ok=True)
            return dict(text='Configurazione rimossa. Dati sul server conservati.')
        return dict(text='Disco scollegato · '+name)
    if store:
        require(storage.current() in ('',name),'Scollega prima l’altro archivio Docker di rete.')
    if not volumes.mounted(name):
        try:
            run('systemctl','restart',unit,timeout=60)
        except RuntimeError:
            raise ValueError('Profilo salvato, collegamento fallito. Controlla percorso, protocollo, credenziali e registro.')
    volumes.ready(name)
    if store:
        progress('Verifica del disco virtuale e avvio del motore Docker di rete…')
        if not (volumes.BASE/(name+'.initialized')).exists():
            require(storage.capacity(volumes.ROOT/name)>=(store+128)*1048576,
                    'Sul server servono almeno '+str(store+128)+' MiB liberi.')
        try:
            run('systemctl','start','pepisgw-engine@'+name,timeout=235)
        except RuntimeError:
            raise ValueError('Archivio non aperto. Controlla scrittura, spazio, integrità e registro di sistema.')
        cmd=engine('net:'+name)
        require(run(*cmd,'info','--format','{{.DockerRootDir}}',timeout=30)==str(storage.FS/'docker'),
                'Percorso del motore Docker errato.')
        return dict(text='Docker di rete attivo · '+name+' · '+str(storage.free(name)//1048576)+' MiB disponibili')
    stats=run('stat','-f','--format=%a %S',str(volumes.ROOT/name),timeout=7,optional=True).split()
    free=f' · {int(stats[0])*int(stats[1])/2**30:.2f} GiB disponibili' if len(stats)==2 and all(v.isdigit() for v in stats) else ''
    return dict(text='Disco collegato · '+name+free)


def docker_action(a):
    if a.get('op') in ('check','pull'):
        internet()
    op = a['op']
    if op in ('identify','addVolume','connectVolume','disconnectVolume','forgetVolume'):
        return volume_action(a)
    require(shutil.which('docker'),'Motore Docker non installato.')
    dest=a.get('storage','internal')
    docker=engine(dest)
    remote=dest!='internal'
    if op in ('check','pull','create'):
        image = registry.reference(a['image'])
        if op in ('check','pull'):
            progress('Verifica ARM64 e spazio disponibile…')
            info = registry.check(image,(lambda: storage.free(storage.selected(dest))) if remote else None)
            if op=='check':
                return dict(info,text=image,storage=dest)
            require(info['fits'], 'Spazio insufficiente. Download annullato.')
            require(a.get('digest')==info['digest'],'Immagine aggiornata su Docker Hub. Ripeti la verifica.')
            progress('Download dei layer ARM64 verificati…')
            ref = image.split(':')[0]+'@'+info['digest']
            execute(docker+['pull','--quiet','--platform','linux/arm64',ref],900 if remote else 240)
            execute(docker+['tag',ref,image])
            return dict(text='Immagine scaricata · '+image)
        if remote:
            require(not a.get('volume'),'Le cartelle dati aggiuntive sono disponibili con il motore interno.')
            require(storage.free(storage.selected(dest))>=128*1048576,'Spazio insufficiente per creare il container.')
        name = a['name'].strip()
        require(re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,39}',name),'Nome non valido.')
        memory = a['memory']
        require(type(memory) is int and memory in (16,32,48,64,96),'Limite RAM non valido.')
        cmd = docker+['create','--pull=never','--name',name,'--label',LABEL,'--memory',str(memory)+'m',
                      '--memory-swap',str(memory*2)+'m','--pids-limit','64','--cpus','0.75',
                      '--security-opt=no-new-privileges=true','--restart=no']
        if a.get('volume'):
            cmd += volumes.binding(a)
        if a.get('port') or a.get('host'):
            host = integer(a['host'],1024,65535)
            require(host!=1053,'La porta 1053 è riservata al DNS dell’hotspot.')
            port = integer(a['port'],1,65535)
            wifi = source('wlan0')
            require(wifi==a.get('address'),'Indirizzo Wi-Fi cambiato. Aggiorna il pannello.')
            cmd += ['-p',f'{wifi}:{host}:{port}/tcp']
        progress('Creazione del container…')
        cid = execute(cmd+[image],40).splitlines()[0]
        require(re.fullmatch('[a-f0-9]{64}',cid),'Controlla lo stato del nuovo container.')
        try:
            execute(docker+['start',cid],35)
        except ValueError as exc:
            raise ValueError(f'Container creato ma non avviato. {exc}')
        return dict(text='Avvio richiesto · '+name+'. Controlla lo stato e i log.')
    cid = a['id']
    require(re.fullmatch('[a-f0-9]{12}',cid))
    data = docker_list(dest)
    require(data['available'],'Docker non disponibile.')
    if op=='rmi':
        require(any(row['ID']==cid for row in data['images']))
        execute(docker+['image','rm',cid],40)
        return dict(text='Immagine rimossa.')
    row = next((row for row in data['containers'] if row['ID']==cid),None)
    require(row, 'Container non gestito da PepisGW.')
    if op=='logs':
        return dict(text=execute(docker+['logs','--tail','80',cid]) or 'Nessun log.')
    require(op in ('start','stop','restart','rm'))
    if op in ('start','restart'):
        ports=json.loads(execute(docker+['inspect','--format','{{json .HostConfig.PortBindings}}',cid]))
        if ports:
            coord.published(ports,source('wlan0'))
    if op in ('start','restart') and remote:
        require(storage.free(storage.selected(dest))>=128*1048576,'Spazio insufficiente per l’avvio.')
    if op in ('start','restart') and row.get('volume'):
        volumes.ready(row['volume'])
    if op=='rm':
        require(row['State'] in ('created','exited','dead'),'Arresta il container prima di rimuoverlo.')
    execute(docker+[op,cid],45)
    return dict(text={'start':'Avvio richiesto','stop':'Container fermato','restart':'Riavvio richiesto',
                      'rm':'Container rimosso'}[op]+' · '+row['Names'])


def worker(kind, args):
    try:
        result = diagnose(args) if kind=='diagnose' else docker_action(args)
        job.update(result=result,state='done')
    except subprocess.TimeoutExpired:
        job.update(state='error', progress='Tempo scaduto. Verifica la connettività e lo stato dell’operazione.')
    except Exception as exc:
        msg = str(exc) if isinstance(exc,(ValueError,RuntimeError)) else 'Operazione non riuscita. Controlla i parametri e gli strumenti installati.'
        job.update(state='error',progress=msg)
    finally:
        print('PepisGW', kind, args.get('op'), job['state'], flush=True)
        coord.link.release()
        lock.release()


def start(kind, args):
    global job
    require(args.get('op') in (('ping','trace','dns','speed') if kind=='diagnose' else
                                ('check','pull','create','start','stop','restart','logs','rm','rmi','identify',
                                 'addVolume','connectVolume','disconnectVolume','forgetVolume')))
    require(lock.acquire(False),'È già in corso una prova o un’operazione Docker.')
    entered=False
    try:
        coord.enter()
        entered=True
        job = dict(id=secrets.token_hex(8),kind=kind,state='busy',progress='Operazione in corso…')
        threading.Thread(target=worker,args=(kind,args),daemon=True).start()
    except Exception:
        if entered:
            coord.link.release()
        lock.release()
        raise
    return dict(job)
