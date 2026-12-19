"""Admission and diagnostics. Pure decisions, without provider credentials or publishing."""
from dataclasses import dataclass
from evidence_loop import fingerprint

@dataclass(frozen=True)
class Wave:
    task: str
    model: str
    difficulty: str
    verifier: str
    cohort: tuple
    # Each tuple is (task ID, worker tokens, retry tokens, routing tokens, verification tokens, verified)
    rows: tuple

    def summary(self):
        names=[r[0] for r in self.rows]
        if (not self.cohort or len(set(names))!=len(names) or sorted(names)!=sorted(self.cohort)
                or any(len(r)!=6 or type(r[-1]) is not bool for r in self.rows)):
            raise ValueError('incomplete or duplicated wave')
        costs=[t for row in self.rows for t in row[1:-1]]
        known=all(type(t) is int and t>=0 for t in costs)
        total=sum(costs) if known else None
        passed=sum(r[-1] for r in self.rows)
        return dict(stratum=[self.task,self.model,self.difficulty,self.verifier,fingerprint(sorted(names))],
                    samples=len(names),verified=passed,failed=len(names)-passed,total_tokens=total,
                    per_1000=1000*passed/total if total and len(names)>=5 else None)

def compare(baseline,trial):
    base,current=baseline.summary(),trial.summary()
    a,b=base['per_1000'],current['per_1000']
    if base['stratum']!=current['stratum']:
        return dict(safety='unknown',economics='unknown',lost=[],decision='unknown')
    passed=lambda w:{r[0] for r in w.rows if r[-1]}
    lost=sorted(passed(baseline)-passed(trial))
    economics='unknown' if not a or b is None else ('hold' if b<=0.8*a else 'stable')
    return dict(safety='hold' if lost else 'stable',economics=economics,lost=lost,
                decision='hold' if lost else economics)

def trend(baseline,trial):
    return compare(baseline,trial)['decision']

def admit(jobs,remaining,comparison,*,cooldown=True):
    # No automatic paid, Grok, or Codex fallback. Admit at most one cheap baseline before evidence.
    if type(remaining) is not int or remaining<=0 or comparison=='hold':return []
    names=set(); outputs=set(); selected=[]
    for job in jobs:
        estimate=job['estimate']
        if (job['provider'] not in ('local','free') or (job['provider']=='free' and cooldown)
            or type(estimate) is not int or not 0<estimate<=remaining or not job['id'] or not job['artifact']
            or job['id'] in names or job['artifact'] in outputs or not job['isolated']):continue
        if selected and (comparison!='stable' or not job['evidence']):continue
        names.add(job['id']); outputs.add(job['artifact']); remaining-=estimate; selected.append(job)
    return selected

def diagnose(baseline,trial,fixture_ids,*,remaining=None,isolated=False,estimate=None):
    if trend(baseline,trial)!='hold': return None
    if not fixture_ids or not all(isinstance(s,str) and len(s)==64 and set(s)<=set('0123456789abcdef') for s in fixture_ids):
        raise ValueError('only sanitized, content-addressed public fixtures')
    funded=isolated and type(remaining) is int and type(estimate) is int and 0<estimate<=remaining
    return dict(status='ready_for_isolated_local_worker' if funded else 'queued_no_spend',
                fixtures=list(fixture_ids),baseline=baseline.summary(),trial=trial.summary(),
                max_tokens=estimate if funded else 0,max_attempts=1,fresh_context=True,
                assignment='Find cause and propose a minimal fix. No prior messages or candidate diagnosis. No write access.')

def promotion(before,after,negative_ids):
    # Results from a separate verifier. Missing controls and mixed gains both force rollback.
    if (set(before)!=set(after) or not negative_ids or not set(negative_ids)<=set(before)
        or any(type(v) is not bool for v in [*before.values(),*after.values()])
        or not all(after[k] for k in negative_ids)
        or any(before[k] and not after[k] for k in before)):return 'rollback'
    return 'human_review' if sum(after.values())>sum(before.values()) else 'rollback'
