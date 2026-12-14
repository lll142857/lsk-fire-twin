import re
from pathlib import Path

here = Path(__file__).resolve().parents[1] / 'src/viewer'

def english(src):
    zh=re.compile(r'[\u4e00-\u9fff]')
    # Split visible text, Javascript literals, and metadata while preserving packed arrays.
    parts=re.split(r"""([<>"'\x60\n]+)""",src)
    keys=list(dict.fromkeys(p for p in parts if zh.search(p)))
    import json
    lex=json.loads((here/'en_lexicon.json').read_text('utf8'))
    lex.update(json.loads((here/'overlay_lang.json').read_text('utf8')))
    words=[lex.get(k) for k in keys]
    def render(k):
     k=re.sub(r'^(\d+) 室内$',r'Room \1',k)
     k=re.sub(r'^(\d+) 门外$',r'Outside \1',k)
     k=re.sub(r'^近 (\d+) 通道$',r'Near \1',k)
     for a,b in [('房间','Room'),('1003 北侧连廊','North of 1003'),('火源周边','Fire zone'),('火源北段','North of fire'),('1003 门前','1003 entrance'),('楼梯入口','stairs'),('楼梯口','Stairs'),('门区','Doorway'),('通道门','Door'),('连廊','Link'),('走廊','Corridor')]:
      k=k.replace(a,b)
     return k
    en={k:v or render(k) for k,v in zip(keys,words)}
    assert not any(zh.search(s) for s in en.values()), [k for k,s in en.items() if zh.search(s)][:6]
    html=''.join(en.get(x,x) for x in parts).replace('lang="zh-CN"','lang="en"').replace('zh-CN','en-US')
    html=html.replace('</style>',(here/'english.css').read_text('utf8')+'</style>',1)
    html=html.replace('LSK　 /　 FIRE &amp; EVACUATION','LSK / FIRE &amp; EVACUATION').replace('　',' ')
    html=html.replace('。','.').replace('，',', ').replace('：',': ').replace('（',' (').replace('）',')')
    html=html.replace("check=advHorizon+' s ago: '","check='Visibility forecast '+advHorizon+' s ago: '")
    html=html.replace("?'Forecast: ':'Current'", "?'Forecast: ':'Current '").replace("?'Current':'Forecast: '","?'Current ':'Forecast: '")
    return html
