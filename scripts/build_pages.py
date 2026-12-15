"""Prepare HTTP assets from a built English F01 offline directory."""
import base64
import hashlib
import json
import re
from pathlib import Path


root = Path(__file__).resolve().parents[1]
source = root / 'dist'
dest = root / 'pages'
(dest/'frames').mkdir(exist_ok=True, parents=True)

def write(name, content):
    (dest/name).write_text(content, encoding='utf8', newline='\n')

def asset(key, encoded):
    body = base64.b64decode(encoded, validate=True)
    assert body[:2]==b'\x1f\x8b'
    name = 'frames/'+key+'-'+hashlib.sha256(body).hexdigest()[:12]+'.bin'
    (dest/name).write_bytes(body)
    return './'+name

for name in ['payload','soot']:
    prefix,raw = (source/(name+'.js')).read_text('utf8').strip().rstrip(';').split('=',1)
    archive=json.loads(raw)
    for i,side in enumerate(archive['sides']):
        for k in ['pos','samples','who','fields','blocks']:
            if k not in side: continue
            v = side[k]
            tag = ('A','D4')[i]+'-'+k
            side[k] = [asset(tag+str(j),s) for j,s in enumerate(v)] if isinstance(v,list) else asset(tag,v)
    write(name+'.js',prefix+'='+json.dumps(archive,ensure_ascii=False,separators=(',',':'))+';\n')

for name in ['console.css','console.js','library.js','gateway.js']:
    content = (source/name).read_text('utf8')
    write(name,content)

# The original deployment also linked to zh.html. Keep old bookmarks working.
def build_page():
    page = (source/'index.html').read_text('utf8')
    tower = re.search("const packedTower='([^']+)'",page)[1]
    page = page.replace(tower,asset('tower',tower))
    page = page.replace('<head>', '<head><meta name="robots" content="noindex,nofollow,noarchive"><meta name="referrer" content="no-referrer">')
    page = page.replace('<title>', '<link rel="icon" href="data:,"><title>')
    page = page.replace('async function unpack(s,C){', """async function unpack(s,C){
 if(s.startsWith('./frames/')){
   for(let attempt=0;attempt<3;attempt++){
     try{
       const res=await fetch(s,{cache:attempt?'reload':'default',signal:AbortSignal.timeout(60000)});
       if(!res.ok)throw Error('Frame '+res.status);
       return new C(await new Response(res.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer());
     }catch(err){
       if(attempt===2)throw err;
       await new Promise(resolve=>setTimeout(resolve,400*(attempt+1)));
     }
   }
 }
 """)
    page = page.replace('await Promise.all(sides.map(p=>{fieldLoad(p,0);return p.cache.get(0)}));','fieldLoad(sides[1],0);await sides[1].cache.get(0);')
    page = page.replace("if(j%s.chunk>=s.chunk-4)smokeBlock(s,a+1);","if(j%s.chunk>=s.chunk-8)smokeBlock(s,a+1);")
    msg = 'LSK · F01 / Simulation data loads on demand'
    retry = 'Reload'
    page = re.sub(r'(<div id="loading">.*?<small>).*?</small>', lambda m:m[1]+msg+'</small><button hidden class="outline" id="retryLoad" onclick="location.reload()">'+retry+'</button>',page,count=1)
    error = 'Could not load the simulation. Check your connection and retry.'
    page = re.sub(r"catch\(e\)\{console.error\(e\);\$\('loadtext'\).textContent='[^']+';",lambda m:"catch(e){console.error(e);$('retryLoad').hidden=false;$('loadtext').textContent='"+error+"';",page)
    page = page.replace('<script src="./payload.js">','<script>window.addEventListener("error",()=>{document.getElementById("retryLoad").hidden=false},true)</script>\n<script src="./payload.js">')
    page = page.replace('Local data · Works offline','F01 · Simulation')
    assert 'frames/tower-' in page and 'frames/' in page and 'retryLoad' in page
    for name in ("index.html", "en.html"):
        write(name, page)
    write("zh.html", '<!doctype html><html lang="en"><meta charset="utf-8">'
          '<meta http-equiv="refresh" content="0;url=./index.html">'
          '<title>LSK Fire Twin</title><a href="./index.html">Open the English replay</a></html>')

build_page()
files = [p for p in dest.rglob('*') if p.is_file()]
print(len(files), "files,", sum(p.stat().st_size for p in files), "bytes")
print("Largest asset",max(p.stat().st_size for p in files))
