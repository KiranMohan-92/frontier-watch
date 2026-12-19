"""Bounded repairs to derived monitoring data. No write path to source or policy."""
from collections import Counter
from datetime import date

ROUTES = {
    'evaluation': ('coverage','provenance','paired'),
    'autonomy': ('rollback','budget'),
    'efficiency': ('missing_cost','matched_budget'),
}
# Independently reviewed bindings. A changed index digest invalidates the association.
ATTACH = {
    '10f7bb169ed1a098aba794e9cff9b4e523576b0ce169073c52b7827f556f8ab2':
        ('https://www.anthropic.com/research/components-of-agent-memory','compact_packet'),
    '2713f71ad965b44d01fb7c3272bd3449fa74033082b2a43b6ced566ec67c5b95':
        ('https://deepmind.google/blog/scientific-data-curation-citation-verification-with-google-antigravity/','claim_boundary')
}

def packet(row):
    # The routing step needs identity and topics only. No raw text reaches it.
    return {k:row[k] for k in ('url','digest','topics')}

def route(item):
    return sorted({key for topic in item['topics'] for key in ROUTES.get(topic,())})

def disposition(item, checks):
    keys=route(item)
    if not keys or any(checks.get(k,{}).get('status')!='pass' for k in keys):
        return 'quarantine'
    return 'needs primary evidence'

def controls():
    r=dict(url='https://example.org/',digest='b'*64,topics=['evaluation'],
           title='private',assessment='previous conclusion',claim_verified=True)
    data=packet(r)
    small=data==dict(url=r['url'],digest=r['digest'],topics=r['topics'])
    complete={k:{'status':'pass'} for k in ('coverage','provenance','paired')}
    boundary=(disposition(data,complete)=='needs primary evidence'
              and disposition(data,{})=='quarantine'
              and disposition(data,dict(complete,paired={'status':'gap'}))=='quarantine')
    out={}
    for url,key in ATTACH.values():
        compact=key=='compact_packet'
        out[key]=dict(lab='Anthropic' if compact else 'DeepMind',reference=url,
          reason=('Previous diagnoses can bias independent review. Reject extra fields in routing packets.'
                  if compact else 'Index identity cannot prove a claim. Even green local checks require primary evidence.'),
          status='pass' if (small if compact else boundary) else 'gap')
    return out

def valid_date(value):
    try:
        return date.fromisoformat(value).isoformat()==value
    except (ValueError,TypeError):
        return False

def assess(signals,reviews,checks,sources):
    """Build a fresh overlay each run. Revoking evidence removes the repair."""
    known={(r['url'],r['digest']):r for r in reviews}
    if len(known)!=len(reviews):
        raise ValueError('conflicting review records')
    overlays=[]
    decisions=[]
    resolved={}
    for raw in signals:
        row=raw.copy()
        p=packet(row)
        key=(p['url'],p['digest'])
        if key in resolved:
            raise ValueError('duplicate evidence')
        resolved[key]=True
        review=known.get(key)
        status=disposition(p,checks)
        actions=[]
        if sources.get(row['source'],{}).get('status') not in ('ok','unchanged'):
            status='quarantine'
        if review and status!='quarantine':
            review=review.copy()
            if row.get('published') is None and valid_date(review.get('published')):
                row['published']=review['published']
                actions.append('restore reviewed date')
            binding=ATTACH.get(row['digest'])
            if binding and binding[0]==row['url'] and review.get('check') is None:
                if checks.get(binding[1],{}).get('status')=='pass':
                    review['check']=binding[1]
                    actions.append('attach tested control')
            local=review.get('check')
            if local and checks.get(local,{}).get('status')=='pass':
                status='reviewed local control'
                known[key]=review
            else:
                status='quarantine'
        if status=='quarantine':
            actions=[]
            row=raw.copy()
        overlays.append(row)
        decisions.append(dict(**p,tests=route(p),state=status,repairs=actions,
                              claim_verified=False,publication_allowed=False))
    return overlays,list(known.values()),decisions

def validate(original,overlay,reviews,updated,decisions,checks):
    """Check postconditions separately from repair selection. Reject the entire overlay on failure."""
    index={(r['url'],r['digest']):r for r in reviews}
    if len(original)!=len(overlay) or len(decisions)!=len(original) or len(updated)!=len(index):
        raise ValueError('coverage changed')
    for review in updated:
        before=index[review['url'],review['digest']]
        if review!=before:
            binding=ATTACH.get(review['digest'])
            if (binding!=(review['url'],review.get('check')) or before.get('check') is not None
                or review!=dict(before,check=binding[1]) or checks[binding[1]]['status']!='pass'):
                raise ValueError('unapproved control')
    for before,after,d in zip(original,overlay,decisions):
        if (d['url']!=before['url'] or d['digest']!=before['digest'] or
            d['claim_verified'] is not False or d['publication_allowed'] is not False):
            raise ValueError('changed evidence boundary')
        if after!=before:
            ref=index[before['url'],before['digest']]
            if (before.get('published') is not None or not valid_date(ref['published'])
                or after!=dict(before,published=ref['published']) or d['state']=='quarantine'):
                raise ValueError('unexpected data change')
    return dict(counts=dict(Counter(d['state'] for d in decisions)),
                applied=dict(Counter(a for d in decisions for a in d['repairs'])),
                scope='Ephemeral overlay. Counts include repeat applications, never unique outcomes.')
