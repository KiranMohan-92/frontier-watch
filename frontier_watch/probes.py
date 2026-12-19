"""Behavioral checks for reviewed local snapshots. Never import downloaded code."""
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PINS = {
    'evidence_loop/__init__.py': '90f5a54e9215a873ca0af6377cb9eeb87114109f9188c0b4b15db8920122626d',
    'wave_policy.py': 'a49cc404d3eaf9fc78c07fa1d19041f2288684f95272efc83d410222dbca4ee8',
}
SOURCES = {
    'Anthropic': 'https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents',
    'OpenAI': 'https://openai.com/index/harness-engineering/',
    'DeepMind': 'https://deepmind.google/blog/alphaevolve-a-gemini-powered-coding-agent-for-designing-advanced-algorithms/',
}
# Published ideas motivate these local safeguards. The labs do not certify them.
RULES = {
    'coverage': ('Anthropic', 'Freeze the case list before scoring. A missing failure must invalidate the run, even if all returned cases pass.'),
    'provenance': ('Anthropic', 'Changing just one scorer setting must invalidate a prior score. Matching names cannot establish equivalence.'),
    'paired': ('DeepMind', 'An equal total can hide a lost capability. Hold a swap of one pass and one failure for review.'),
    'missing_cost': ('OpenAI', 'Quality evidence survives a meter outage. Hold a known regression even if cost is unknown.'),
    'budget': ('OpenAI', 'No known budget means no worker launch. Compare to the same job with sufficient tokens.'),
    'rollback': ('DeepMind', 'A higher aggregate can hide a broken control. Reject gains that regress a protected case.'),
}

def run():
    from evidence_loop import Contract
    from wave_policy import Wave, admit, promotion, trend
    def frozen(setting):
        return Contract.freeze({'a':1, 'b':2}, scorer='exact', settings={'limit':setting},
                               artifact='trial', environment='fixed')
    f = frozen(1)
    def rejected(rows):
        try:
            f.evaluate(rows)
        except ValueError:
            return True
        return False
    rows = [('a', f.key, True), ('b', f.key, False)]
    ok = f.evaluate(rows)['unresolved'] == ['b']
    def wave(fail, cost=100):
        names = tuple('abcdefghij')
        return Wave('fixture','control','easy','fixed',names,
                    tuple((k,cost,0,0,0,k not in fail) for k in names))
    control = trend(wave('a'), wave('a')) == 'stable'
    j = dict(provider='local', estimate=10, id='one', artifact='x', isolated=True, evidence=True)
    before = dict(a=True,b=False,c=False,d=True)
    return {
        'coverage': ok and rejected(rows[:1]) and rejected([rows[0],rows[0]]),
        'provenance': ok and rejected([rows[0],('b',frozen(2).key,False)]),
        'paired': control and trend(wave('a'),wave('b')) == 'hold',
        'missing_cost': control and trend(wave(''),wave('a',None)) == 'hold'
                        and trend(wave(''),wave('',None)) == 'unknown',
        'budget': admit([j],10,'stable') == [j] and admit([j],None,'stable') == [],
        'rollback': promotion(before,dict(a=True,b=True,c=True,d=True),['d']) == 'human_review'
                    and promotion(before,dict(a=False,b=True,c=True,d=True),['d']) == 'rollback',
    }

def assess():
    raw = {name:(ROOT/name).read_bytes() for name in PINS}
    hashes = {n:hashlib.sha256(b).hexdigest() for n,b in raw.items()}
    if hashes != PINS:
        return hashes, {}, 'Source changed. Inspect new code and renew pins before running it.'
    with tempfile.TemporaryDirectory() as d:
        for n,b in raw.items():
            path = Path(d)/n
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b)
        script = Path(d)/'probe.py'
        script.write_bytes(Path(__file__).read_bytes())
        out = subprocess.run([sys.executable,'-I','-B','-S',str(script)],cwd=d,
                             timeout=15,capture_output=True,check=True)
    results = json.loads(out.stdout)
    if set(results)!=set(RULES) or any(type(v)!=bool for v in results.values()):
        raise ValueError('bad control results')
    return hashes, results, None

if __name__ == '__main__':
    if Path(__file__).name != 'probe.py':
        print(assess())
        sys.exit()
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    print(json.dumps(run()))
