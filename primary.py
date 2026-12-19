"""Read official articles as inert text. Never infer a causal effect from a mention."""
import collections
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
from html.parser import HTMLParser
import gzip
import io
import json
import os
from pathlib import Path
import re
import time
from urllib import request, parse, error

BASE=Path(__file__).resolve().parent/'frontier_watch'
LIMIT=6_000_000
HOSTS={'openai.com':r'/(?:index|business/(?:customer-stories|learn|guides-and-resources)|academy)/[\w-]+/?',
       'blog.google':r'/innovation-and-ai/(?:models-and-research/(?:google-deepmind|gemini-models)|technology/developers-tools)/[\w-]+/?',
       'deepmind.google':r'/blog/[\w-]+/?',
       'www.anthropic.com':r'/(?:research|engineering)/[\w-]+/?',
       'developers.openai.com':r'/codex/changelog/?',
       'learn.chatgpt.com':r'/docs/changelog/?'}
# A relationship requires a practice and a possible failure in the same paragraph.
RULES={
 'review':(r'\b(?:pull requests?|code reviews?|reviewers?|maintainers?)\b',
           r'\b(?:feedback|changes?|comments?|checks?|bugs?|fix\w*|review\w*|approv\w*)\b'),
 'regression':(r'\b(?:test suites?|tests?|test cases?|graders?)\b',
               r'\b(?:fails?|failed|failure\w*|regression\w*|incorrect\w*|broken|false (?:positive|negative)s?|bugs?)\b'),
 'scope':(r'\b(?:specifications?|requirements?|task descriptions?|issue descriptions?|instructions?)\b',
          r'\b(?:ambigu\w*|unclear|incomplete|mismatch\w*|underspecifi\w*|incorrect\w*)\b'),
 'overlap':(r'\b(?:issues?|tasks?|solutions?|pull requests?|work)\b',
            r'\b(?:duplicat\w*|overlap\w*|already (?:fixed|solved|implemented))\b'),
 'replay':(r'\b(?:dependency|dependencies|environment\w*|versions?|reproduc\w*)\b',
           r'\b(?:fail\w*|sandbox\w*|setup|isolat\w*|flaky|flakiness|tests?|pin\w*)\b')}
ENGINEERING=r'\b(?:code|coding|github|software|developers?|engineering|repositories|patches|pull requests?|agents?|evals?|evaluations?|benchmarks?|harness)\b'
def digest(text): return sha256(text.encode()).hexdigest()

def allowed(url):
    u=parse.urlsplit(url)
    return (u.scheme=='https' and u.netloc in HOSTS and not u.query and url.isascii()
            and re.fullmatch(HOSTS[u.netloc],u.path) is not None
            and not any(ord(c)<=32 for c in url)
            and (not u.fragment or re.fullmatch(r'codex-[\w-]+',u.fragment) is not None))

class Redirect(request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        a,b=map(parse.urlsplit,[req.full_url,newurl])
        google=(a.netloc,b.netloc)==('deepmind.google','blog.google')
        if google and b.query and all(k.startswith('utm_') for k,v in parse.parse_qsl(b.query,keep_blank_values=True)):
            newurl=b._replace(query='').geturl()
        if not allowed(newurl) or not ((a.netloc==b.netloc and a.path.rstrip('/')==b.path.rstrip('/'))
                or google
                or (a.netloc,b.netloc)==('developers.openai.com','learn.chatgpt.com')):
            raise ValueError('redirect')
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def fetch(url):
    if not allowed(url): raise ValueError('unapproved URL')
    req=request.Request(url,headers={'User-Agent':'FrontierWatch/1.0 (+https://github.com/KiranMohan-92/frontier-watch)',
                                    'Accept-Encoding':'gzip'})
    with request.build_opener(Redirect()).open(req,timeout=12) as res:
        if res.status!=200 or res.headers.get_content_type()!='text/html':
            raise ValueError('non-article')
        body=res.read(LIMIT+1)
        if len(body)>LIMIT: raise ValueError('size')
        if body.startswith(b'\x1f\x8b'):
            body=gzip.GzipFile(fileobj=io.BytesIO(body)).read(LIMIT+1)
        if len(body)>LIMIT: raise ValueError('size')
        return body.decode('utf-8'),res.geturl()

class Paragraphs(HTMLParser):
    def __init__(self,anchor):
        super().__init__()
        self.anchor=anchor
        self.stack=[]
        self.parts=[]
        self.blocks=[]
        self.head=[]
        self.metadata=[]
    def handle_starttag(self,t,attrs):
        if t=='meta' and dict(attrs).get('property')=='og:title':
            self.metadata.append(dict(attrs).get('content') or '')
        if t in ('br','img','input','source','link','meta','hr','wbr','area','base','col','embed','param','track'): return
        attrs=dict(attrs)
        scope=(t=='li' and attrs.get('id')==self.anchor) if self.anchor else t=='main'
        skip=t in ('nav','aside','footer','script','style','template','svg','noscript','button') or 'hidden' in attrs
        self.stack.append((t,scope,skip))
        if t in ('p','h1'): self.parts=[]
    def handle_data(self,data):
        if (any(s for _,s,_ in self.stack) and not any(h for _,_,h in self.stack)
                and any(t in ('p','h1') for t,_,_ in self.stack)):
            self.parts.append(data)
    def handle_endtag(self,t):
        for i in range(len(self.stack)-1,-1,-1):
            if self.stack[i][0]==t:
                if t in ('p','h1'):
                    v=' '.join(''.join(self.parts).split())
                    if v: (self.head if t=='h1' else self.blocks).append(v)
                    self.parts=[]
                del self.stack[i:]
                break

def examine(row,body,final):
    p=Paragraphs(parse.urlsplit(row['url']).fragment)
    p.feed(body)
    words=lambda s: set(re.findall('[a-z0-9]{3,}',s.casefold()))
    if not p.anchor:
        expected=words(row['title'])
        # Some publishers shorten the visible heading to one word. Require the complete
        # index title in publisher metadata if that heading cannot identify the page.
        exact=any(words(t)==expected for t in p.metadata)
        if not p.head or not expected or (not exact and len(words(p.head[0])&expected)<min(4,len(expected))*.67):
            raise ValueError('identity')
    if len(' '.join(p.blocks))<(45 if p.anchor else 260): raise ValueError('empty')
    hits={}
    if re.search(ENGINEERING,row['title']+' '+' '.join(p.blocks[:3]),re.I):
        for n,block in enumerate(p.blocks,1):
            for name,(one,two) in RULES.items():
                a,b=re.search(one,block,re.I),re.search(two,block,re.I)
                if not a or not b: continue
                if a.start()==b.start():
                    b=re.compile(two,re.I).search(block,a.end())
                    if not b: continue
                if abs(a.start()-b.start())>220: continue
                # Direct evidence is still observational. Qualifiers trigger a separate review.
                caution=bool(re.search(r'\b(?:might|could|limitations?|uncertain|may|however|cannot|not|never)\b',block,re.I))
                observed=bool(re.search(r'\b(?:we (?:observed|measured|found|tested|identified)|results?|compared|reported|audit)\b|\d+%',block,re.I))
                kind='qualified' if caution else 'reported observation' if observed else 'mention'
                if name in hits and (hits[name]['kind']=='reported observation' or kind!='reported observation'): continue
                hits[name]=dict(paragraph=n,hash=digest(block),terms=[a[0],b[0]],kind=kind)
    return dict(status='candidate' if hits else 'no direct match',final=final,
                fingerprint=digest('\n'.join(p.head+p.blocks)),paragraphs=len(p.blocks),hits=hits)

def plan(rows,old,now):
    def priority(r):
        prev=old.get(r['url'],{})
        return (prev.get('checked','') if prev.get('index')==r['digest'] else '',
                not bool(re.search(ENGINEERING,r['title'],re.I)),r['url'])
    for r in sorted(rows,key=priority):
        prev=old.get(r['url'],{})
        if prev.get('index')==r['digest'] and prev.get('retry_after',0)>now:
            continue
        yield r

def review(rows,old,budget=12,read=fetch,delay=1.0,seconds=110):
    start=time.monotonic()
    now=time.time()
    active={r['url']:r for r in rows}
    if len(active)!=len(rows): raise ValueError('duplicate index')
    result={k:v for k,v in old.items() if k in active and v.get('index')==active[k]['digest']}
    pending=collections.defaultdict(list)
    for r in list(plan(rows,result,now))[:budget]:
        pending[parse.urlsplit(r['url']).netloc].append(r)
    def process(group):
        updates={}
        cached={}
        for r in group:
            if time.monotonic()-start>=seconds: break
            url=r['url']
            base=parse.urldefrag(url).url
            backoff=7*86400
            stop=False
            try:
                if not allowed(url): raise ValueError('path')
                if base not in cached:
                    if updates: time.sleep(delay)
                    cached.clear()
                    cached[base]=read(base)
                outcome=examine(r,*cached[base])
            except (ValueError,OSError,EOFError) as e:
                reason='HTTP '+str(e.code) if isinstance(e,error.HTTPError) else type(e).__name__
                if isinstance(e,error.HTTPError): e.close()
                if isinstance(e,ValueError) and str(e) in ('path','identity','empty','size','redirect','non-article'):
                    reason=str(e)
                stop=reason in ('HTTP 429','HTTP 403')
                backoff=86400 if stop else 21600
                outcome=dict(status='unavailable',reason=reason)
            updates[url]=dict(**outcome,index=r['digest'],checked=datetime.now(timezone.utc).isoformat(),
                              retry_after=now+backoff)
            if stop: break
        return updates
    with ThreadPoolExecutor(4) as pool:
        for updates in pool.map(process,pending.values()): result.update(updates)
    return result

def summarize(rows,results):
    counts=collections.Counter()
    for r in rows:
        rec=results.get(r['url'],{})
        if rec.get('index')!=r['digest']: counts['pending']+=1
        elif rec['retry_after']<time.time(): counts['expired']+=1
        else: counts[rec['status']]+=1
    return dict(counts)

def save(path,data):
    temp=path.with_suffix('.tmp')
    temp.write_text(json.dumps(data,indent=2,ensure_ascii=True),encoding='utf8')
    temp.replace(path)

def run(base=BASE,budget=12,seconds=110):
    doc=json.loads((base/'queue.json').read_bytes())
    pending=[r for r in doc['assessments'] if r['state']=='needs primary evidence']
    keys={(r['url'],r['digest']) for r in pending}
    report=json.loads((base/'report.json').read_bytes())
    if report['utc']!=doc['utc'] or doc.get('outages') or doc.get('warning'):
        raise ValueError('unhealthy snapshot')
    rows=[r for r in report['signals'] if (r['url'],r['digest']) in keys]
    if len(rows)!=len(pending): raise ValueError('incomplete snapshot')
    path=base/'primary.json'
    old=json.loads(path.read_bytes()) if path.exists() else {}
    records=review(rows,old,budget,seconds=seconds)
    save(path,records)
    summary=summarize(rows,records)
    print(summary)
    if os.getenv('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a',encoding='utf8') as out:
            out.write('\n### Primary article screening\n\n')
            for k in ('candidate','no direct match','unavailable','expired','pending'):
                out.write(f'- {k} · {summary.get(k,0)}\n')
            out.write('\nA candidate is a paragraph-level match. It cannot certify a claim or authorize a change.\n')

if __name__=='__main__': run()
