"""Offline matched comparison. Exclude no failed attempts from token costs."""
from collections import Counter
import math
import json
from pathlib import Path
import statistics
import time
import sys
ROOT = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from checks.test_paired import run_cases
from evidence_loop import fingerprint

COSTS = ('worker','retry','routing','verification')
BINDINGS = ('tasks','difficulty','model','verifier','environment','outcome_definition')

def compare(left,right):
    """One independent accepted outcome per task at most. Tokens include overhead."""
    def unknown(reason):
        return dict(status='unknown',reason=reason,multiplier=None)
    def audit(row):
        group = [row[key] for key in BINDINGS]
        if not all(group) or not all(type(v) is str and v.strip() for v in group[1:]):
            raise ValueError('incomplete bindings')
        ids = row['tasks']
        if type(ids)!=list or not all(type(i) is str and i.strip() for i in ids) or len(set(ids))!=len(ids):
            raise ValueError('cohort')
        observations = row['observations']
        if Counter(r['id'] for r in observations)!=Counter(ids):
            raise ValueError('missing or duplicate outcome')
        passed = set()
        total = 0
        known = True
        for obs in observations:
            if type(obs['verified']) is not bool:
                raise ValueError('nonboolean outcome')
            if obs['verified']:
                passed.add(obs['id'])
            for k in COSTS:
                value = obs.get(k)
                if type(value) is not int or value<0:
                    known=False
                else:
                    total+=value
        cap = row.get('budget_tokens')
        if type(cap) is not int or cap<1:
            raise ValueError('missing budget')
        return fingerprint([sorted(ids),*group[1:],cap]),passed,total if known else None
    try:
        base,a,t = audit(left)
        trial,b,u = audit(right)
    except (TypeError,KeyError,ValueError):
        return unknown('invalid or incomplete cohort')
    if base!=trial:
        return unknown('different evaluation conditions')
    if a-b:
        return dict(status='hold',lost=sorted(a-b),multiplier=None)
    if any(v is not None and v>left['budget_tokens'] for v in (t,u)):
        return dict(status='hold',reason='budget exceeded',multiplier=None)
    if not t or not u or not a:
        return unknown('incomplete accounting or zero baseline')
    ratio = (len(b)*t)/(len(a)*u)
    if not math.isfinite(ratio):
        return unknown('numeric range')
    return dict(status='observed',matched=len(left['tasks']),multiplier=ratio,
                observed_at_least_1000x=len(b)*t>=1000*len(a)*u,
                baseline_per_1000=1000*len(a)/t,trial_per_1000=1000*len(b)/u,
                caution='Descriptive only. Require independent replication and review of cost attribution.')

def benchmark():
    samples=[]
    for _ in range(9):
        start=time.perf_counter_ns()
        rows=run_cases()
        samples.append(time.perf_counter_ns()-start)
    def correct(k,batch):
        return sum(r[k]==r['expected'] for r in batch)
    def metric(batch):
        return dict(baseline=correct('old',batch),candidate=correct('new',batch),total=len(batch),
                    regressions=[r['case'] for r in batch if r['old']==r['expected']!=r['new']])
    return dict(harness='synthetic policy decisions',cases=metric(rows),held_out=metric(rows[2:]),
                fixture=fingerprint([[r['case'],r['expected']] for r in rows]),
                elapsed_median_ms=round(statistics.median(samples)/1e6,4),
                real_world_multiplier=None,reason='No paired real workloads with fully attributed token costs.')

if __name__=='__main__':
    if len(sys.argv)==3:
        print(json.dumps(compare(*(json.loads(Path(p).read_text(encoding='utf-8')) for p in sys.argv[1:])),indent=2))
    elif len(sys.argv)==1:
        print(json.dumps(benchmark(),indent=2))
    else:
        raise SystemExit('Use measure.py with zero files for controls or two files for matched outcomes.')
