"""Read the ARM64 Docker Hub manifest before pulling any layers."""
import hashlib
import json
import re
import shutil
import urllib.error
import urllib.parse
import urllib.request

from device import require

MIB = 1024**2
RESERVE = 512*MIB
ACCEPT = ', '.join(('application/vnd.oci.image.index.v1+json',
                    'application/vnd.docker.distribution.manifest.list.v2+json',
                    'application/vnd.oci.image.manifest.v1+json',
                    'application/vnd.docker.distribution.manifest.v2+json'))
PART = r'[a-z0-9]+(?:[._-][a-z0-9]+)*'


def reference(image):
    image = image.strip()
    require(len(image)<=140 and re.fullmatch(
            rf'(?:{PART}/)?{PART}(?::[A-Za-z0-9_][A-Za-z0-9_.-]{{0,127}})?', image)
            and '.' not in image.split('/')[0] and not image.startswith('localhost/'),
            'Usa un’immagine di Docker Hub, per esempio nginx:alpine.')
    return image if ':' in image else image+':latest'


def fetch(url, headers, expected=None):
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req,timeout=10) as response:
        payload = response.read(2*1024*1024+1)
    require(len(payload)<=2*1024*1024,'Manifesto troppo grande.')
    digest = 'sha256:'+hashlib.sha256(payload).hexdigest()
    require(not expected or expected==digest,'Metadati Docker Hub incoerenti. Riprova.')
    return json.loads(payload), digest


def manifest(image):
    repo, tag = reference(image).split(':')
    if '/' not in repo:
        repo = 'library/'+repo
    query = urllib.parse.urlencode(dict(service='registry.docker.io',scope='repository:'+repo+':pull'))
    auth,_ = fetch('https://auth.docker.io/token?'+query,{})
    base = 'https://registry-1.docker.io/v2/'+repo+'/manifests/'
    headers = {'Authorization':'Bearer '+auth['token'],'Accept':ACCEPT}
    data,digest = fetch(base+tag,headers)
    if 'manifests' in data:
        match = next((entry for entry in data['manifests'] if
                      entry.get('platform',{}).get('os')=='linux' and
                      entry['platform'].get('architecture')=='arm64' and
                      entry['platform'].get('variant','v8') in ('v8','')),None)
        require(match,'Immagine non disponibile per Linux ARM64.')
        sha = match['digest']
        require(re.fullmatch('sha256:[a-f0-9]{64}',sha))
        data,digest = fetch(base+sha,headers,sha)
    else:
        sha = data['config']['digest']
        require(re.fullmatch('sha256:[a-f0-9]{64}',sha))
        # Never pass the registry token to a redirected blob CDN.
        class BlobRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,req,fp,code,msg,headers,newurl):
                require(newurl.startswith('https://'))
                return urllib.request.Request(newurl)
        client = urllib.request.build_opener(BlobRedirect)
        url = 'https://registry-1.docker.io/v2/'+repo+'/blobs/'+sha
        with client.open(urllib.request.Request(url,headers=headers),timeout=10) as r:
            raw = r.read(2*MIB)
        require('sha256:'+hashlib.sha256(raw).hexdigest()==sha)
        cfg = json.loads(raw)
        require(cfg.get('architecture')=='arm64' and cfg.get('os')=='linux','Immagine incompatibile con Linux ARM64.')
    sizes = [item['size'] for item in [data['config'],*data['layers']]]
    require(all(type(s) is int and s>=0 for s in sizes),'Dimensioni non disponibili.')
    return digest,sum(sizes),max(sizes)


def plan(size, largest, free, reserve=RESERVE):
    # Manifest lengths are compressed. Include extraction and a separate safety margin.
    needed = 4*size + largest + 32*MIB + reserve
    return dict(reserve=reserve,download=size,required=needed,free=free,fits=free>=needed)


def check(image, available=None):
    try:
        digest,size,largest = manifest(image)
    except urllib.error.HTTPError as err:
        if err.code==429:
            raise ValueError('Limite Docker Hub raggiunto. Riprova più tardi.')
        raise ValueError(f'Immagine o tag non disponibile su Docker Hub (HTTP {err.code}).')
    except (OSError,KeyError,TypeError,json.JSONDecodeError):
        raise ValueError('Impossibile leggere le dimensioni da Docker Hub. Controlla Internet e il nome.')
    free=available() if available else shutil.disk_usage('/var/lib/docker').free
    return dict(plan(size,largest,free,128*MIB if available else RESERVE),digest=digest)
