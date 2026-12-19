"""Read public release indexes, detect changes, and replay isolated local controls."""
import concurrent.futures
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import gzip
import hashlib
import html
from html.parser import HTMLParser
import io
import json
from pathlib import Path
import re
import sys
import urllib.parse as url
import urllib.request as request
from urllib.error import HTTPError
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import probes
import repair

FEEDS = {
    'OpenAI': 'https://openai.com/news/rss.xml',
    'Codex': 'https://developers.openai.com/codex/changelog/rss.xml',
    'Anthropic engineering': 'https://www.anthropic.com/engineering',
    'Anthropic research': 'https://www.anthropic.com/research',
    'DeepMind': 'https://deepmind.google/blog/rss.xml',
}
TOPICS = {
    'evaluation': r'\b(?:evals?|evaluat\w*|verif\w*|graders?|reward hacking|scor(?:er|ing)|benchmarks?|regression\w*|oversight)\b',
    'autonomy': r'\b(?:agents?|agentic|autonom\w*|multi-agent\w*|harness\w*|orchestrat\w*|long[- ]running|tool use|subagents?|sandboxes|sandboxing)\b',
    'efficiency': r'\b(?:prompt caching|token budget|token efficiency|context (?:management|engineering|compaction)|inference cost)\b',
}
MAX_BYTES = 12_000_000

def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')

def allowed(link,source):
    x = url.urlsplit(link)
    hosts = {url.urlsplit(FEEDS[source]).netloc}
    if source=='Codex':
        hosts.add('learn.chatgpt.com')
    return x.scheme=='https' and x.netloc in hosts and not any(ord(c)<32 for c in link)

class Redirect(request.HTTPRedirectHandler):
    def __init__(self,source):
        self.source = source
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not allowed(newurl,self.source):
            raise ValueError('redirect outside feed domain')
        return super().redirect_request(req,fp,code,msg,headers,newurl)

class Anchors(HTMLParser):
    def __init__(self):
        super().__init__()
        self.entries = []
        self.href = None
    def handle_starttag(self,tag,attrs):
        if tag=='a':
            self.href = dict(attrs).get('href')
            self.parts = []
    def handle_data(self,data):
        if self.href:
            self.parts.append(data)
    def handle_endtag(self,tag):
        if tag=='a' and self.href:
            if re.fullmatch(r'/(?:engineering|research)/[a-zA-Z0-9-]+/?',self.href):
                self.entries.append((self.href,' '.join(self.parts),'',None))
            self.href = None

def parse(source,data):
    if data.startswith(b'\x1f\x8b'):
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as f:
            data = f.read(MAX_BYTES+1)
    if len(data)>MAX_BYTES:
        raise ValueError('oversize')
    if source.startswith('Anthropic'):
        parser = Anchors()
        parser.feed(data.decode())
        items = parser.entries
    else:
        if b'<!DOCTYPE' in data.upper() or b'<!ENTITY' in data.upper():
            raise ValueError('unexpected XML declaration')
        items = [(i.findtext('link') or '',i.findtext('title') or '',i.findtext('description') or '',
                  i.findtext('pubDate')) for i in ET.fromstring(data).findall('./channel/item')]
    result = {}
    for href,title,description,date in items:
        link = url.urljoin(FEEDS[source],href.strip())
        title = ' '.join(title.split())
        if not href or not title or not allowed(link,source):
            continue
        if not date:
            m = re.search(r'[A-Z][a-z]{2,8} \d{1,2}, 20\d\d',title)
            date = m[0] if m else None
        try:
            if date and source.startswith('Anthropic'):
                date = datetime.strptime(date,'%b %d, %Y' if len(date.split()[0])==3 else '%B %d, %Y').date().isoformat()
            else:
                date = parsedate_to_datetime(date).date().isoformat() if date else None
        except (ValueError,TypeError):
            date = None
        summary = ' '.join(re.sub('<[^>]*>',' ',html.unescape(description)).split())
        plain = title+' '+summary
        topics = [name for name,pattern in TOPICS.items() if re.search(pattern,plain,re.I)]
        if link not in result or len(title)>len(result[link]['title']):
            result[link] = dict(source=source,title=title[:250],url=link,published=date,
                                digest=hashlib.sha256(plain.encode()).hexdigest(),topics=topics)
    if not result:
        raise ValueError('empty or changed source layout')
    return result

def fetch(source,prior):
    status,entries = attempt(source,prior)
    if status['status']=='stale' and (status['error'] in ('HTTP 500','HTTP 502','HTTP 503','HTTP 504')
            or status['error'].startswith(('TimeoutError','URLError'))):
        import time
        time.sleep(2)
        status,entries = attempt(source,prior)
        status['retried'] = True
    elif status['status']=='unchanged':
        status.pop('retried',None)
    return status,entries

def attempt(source,prior):
    headers = {'User-Agent':'Mozilla/5.0 (compatible; research watch)','Accept-Encoding':'gzip'}
    if prior.get('etag'):
        headers['If-None-Match'] = prior['etag']
    if prior.get('modified'):
        headers['If-Modified-Since'] = prior['modified']
    try:
        req = request.Request(FEEDS[source],headers=headers)
        with request.build_opener(Redirect(source)).open(req,timeout=22) as r:
            items = parse(source,r.read(MAX_BYTES+1))
            if len(items)<prior.get('count',0)*0.4:
                raise ValueError('index coverage dropped')
            return dict(status='ok',last_ok=now(),count=len(items),etag=r.headers.get('ETag'),
                        modified=r.headers.get('Last-Modified')),items
    except HTTPError as e:
        if e.code==304 and prior.get('count'):
            return dict({k:v for k,v in prior.items() if k!='error'},status='unchanged',last_ok=now()),{}
        reason = 'HTTP '+str(e.code)
    except Exception as e:
        reason = type(e).__name__+' '+str(e)[:100]
    return dict(prior,status='stale',error=reason),{}

def merge(records,items,stamp):
    changes = []
    for key,item in items.items():
        prev = records.get(key)
        if prev and prev['digest']==item['digest']:
            continue
        records[key] = dict(item,first_seen=prev['first_seen'] if prev else stamp,
                            changed=stamp,kind='revision' if prev else 'discovery')
        if item['topics']:
            changes.append(key)
    return changes

def write(name,value):
    temp = HERE/(name+'.tmp')
    temp.write_text(value,encoding='utf-8')
    temp.replace(HERE/name)

def triage(signals,reviews,checks):
    def rank(v):
        return (v.get('changed',''),any(re.search(p,v['title'],re.I) for p in TOPICS.values()),
                v['published'] or '')
    seen = {(r['url'],r['digest']):r for r in reviews}
    pending = {}
    reviewed = []
    for row in signals:
        key = (row['url'],row['digest'])
        if key in seen:
            r = seen[key]
            reviewed.append(dict(r,status=checks.get(r['check'],{}).get('status','untested')))
            continue
        lab = row['source'].split()[0]
        if lab=='Codex':
            lab='OpenAI'
        if '/customer-stories/' in row['url']:
            continue
        if lab not in pending or rank(row)>rank(pending[lab]):
            pending[lab]=row
    return reviewed,list(pending.values())

def render(report):
    esc = lambda s: html.escape(str(s),quote=True)
    decisions = ''.join('<li><a href="'+esc(x['url'])+'">'+esc(x['decision'])+'</a> · '+esc(x['status'])+
                        '<br>'+esc(x['why'])+'<small>'+esc(x['reuse'])+'</small></li>' for x in report['reviewed'])
    links = ''.join('<li><a href="'+esc(x['url'])+'">'+esc(x['title'])+'</a><small>'+
                    esc(x['source'])+' · '+esc(x['published'] or 'date unknown')+' · '+
                    esc(', '.join(x['topics']))+'</small></li>' for x in report['signals'][:20])
    checks = ''.join('<li class="'+v['status']+'"><b>'+v['status'].upper()+'</b> '+esc(v['reason'])+
                     ' <a href="'+esc(v['reference'])+'">'+esc(v['lab'])+'</a></li>'
                     for v in report['checks'].values())
    sources = ''.join('<li>'+esc(k)+' · '+esc(v['status'])+' · '+esc(v.get('count','?'))+
                      '<small>'+esc(v.get('last_ok','Never retrieved'))+'</small></li>'
                      for k,v in report['sources'].items())
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Frontier watch</title><style>
body{{margin:3em auto;max-width:950px;padding:0 6%;background:#faf9f4;color:#172e32;font:16px/1.55 system-ui}}
h1,h2{{font:normal 2em Georgia}}h1{{font-size:clamp(38px,7vw,72px);margin:0}}
small{{display:block;color:#546465}}a,b{{color:#04665c}}.gap b,.unknown b{{color:#a0390f}}
main{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr));gap:36px}}
ul{{list-style:none;padding:0}}li{{border-top:1px solid #d6ddd9;padding:12px 0;overflow-wrap:anywhere}}
</style><header><small>RESEARCH / LOCAL MONITOR · {esc(report['utc'])}</small><h1>Frontier watch</h1>
{report['changes']} relevant index changes · {report['gaps']} failed checks · No inference calls
<p>{esc(report['warning'] or 'These local tests cover selected failure modes. Papers and release titles require independent review.')}</p></header>
<main><section><h2>Decisions and limits</h2><ul>{decisions}</ul><h2>Behavior checks</h2><ul>{checks}</ul><h2>Source health</h2><ul>{sources}</ul></section>
<section><h2>Recent leads</h2><small>Review the source before proposing a change. The first scan is a baseline.</small><ul>{links}</ul></section></main>
<footer>Refresh to read the latest saved run. Times are UTC. A snapshot older than 12 hours may be stale.</footer></html>"""

def main(extra_checks=None):
    statefile = HERE/'state.json'
    state = json.loads(statefile.read_text(encoding='utf-8')) if statefile.exists() else {'sources':{},'records':{}}
    stamp = now()
    records = state['records']
    changes = []
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        jobs = {k:pool.submit(fetch,k,state['sources'].get(k,{})) for k in FEEDS}
        for source,job in jobs.items():
            first = not state['sources'].get(source,{}).get('last_ok')
            state['sources'][source],items = job.result()
            delta = merge(records,items,stamp)
            if not first:
                changes.extend(delta)
    try:
        hashes,results,warning = probes.assess()
    except Exception as e:
        hashes,results,warning = {},{},'Controls unavailable. '+type(e).__name__
    checks = {k:dict(lab=lab,reference=probes.SOURCES[lab],reason=reason,
                    status='unknown' if k not in results else 'pass' if results[k] else 'gap')
              for k,(lab,reason) in probes.RULES.items()}
    if extra_checks:
        checks.update(extra_checks)
    signals = [v for v in records.values() if v['topics'] and allowed(v['url'],v['source'])]
    signals.sort(key=lambda i:(i['changed'],i['published'] or ''),reverse=True)
    sources = state['sources']
    reviews = json.loads((HERE/'reviews.json').read_text(encoding='utf-8'))
    checks.update(repair.controls())
    overlay,updated,assessments=repair.assess(signals,reviews,checks,sources)
    audit=repair.validate(signals,overlay,reviews,updated,assessments,checks)
    signals=sorted(overlay,key=lambda i:(i['changed'],i['published'] or ''),reverse=True)
    reviews=updated
    reviewed,queue = triage(signals,reviews,checks)
    held={(d['url'],d['digest']) for d in assessments if d['state']=='quarantine'}
    for r in reviewed:
        if (r['url'],r['digest']) in held:
            r['status']='quarantine'
    queue=[r for r in queue if (r['url'],r['digest']) not in held]
    report = dict(utc=stamp,sources=sources,changes=len(changes),changed_urls=changes,
                  remediation=audit,
                  signals=signals,checks=checks,snapshot=hashes,warning=warning,reviewed=reviewed,
                  gaps=sum(x['status']=='gap' for x in checks.values()),model_calls=0)
    dump = lambda x: json.dumps(x,ensure_ascii=False,indent=2)
    write('queue.json',dump(dict(utc=stamp,review=queue,checks=checks,warning=warning,
                                assessments=assessments,
                                outages=[k for k,v in sources.items() if v['status']=='stale'])))
    write('report.json',dump(report))
    write('index.html',render(report))
    event = dict(utc=stamp,changes=changes,counts={k:v.get('count') for k,v in sources.items()},
                 stale=[k for k,v in sources.items() if v['status']=='stale'],
                 checks={k:v['status'] for k,v in checks.items()},snapshot=hashes,model_calls=0)
    with (HERE/'history.jsonl').open('a',encoding='utf-8') as log:
        log.write(json.dumps(event)+'\n')
    write('state.json',dump(state))
    print(json.dumps({**event,'changes':len(changes),'warning':warning}))
    return 2 if warning or event['stale'] else 0

if __name__=='__main__':
    sys.exit(main())
