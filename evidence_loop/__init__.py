"""Reproducible, fail-closed evaluation records. Python 3.10+, no dependencies."""
from dataclasses import dataclass
import hashlib
import json

def fingerprint(value):
    def validate(v):
        if type(v) is dict:
            if not all(type(k) is str for k in v): raise ValueError('string keys required')
            for item in v.values(): validate(item)
        elif type(v) is list:
            for item in v: validate(item)
        elif v is not None and type(v) not in (str,int,float,bool):
            raise ValueError('non-JSON value')
    validate(value)
    raw=json.dumps(value,ensure_ascii=False,sort_keys=True,allow_nan=False,separators=(',',':'))
    return hashlib.sha256(raw.encode()).hexdigest()

@dataclass(frozen=True)
class Contract:
    cases: tuple[str,...]
    key: str

    @classmethod
    def freeze(cls, fixtures, *, scorer, settings, artifact, environment):
        if not isinstance(fixtures,dict) or not fixtures or not all(fixtures):
            raise ValueError('need nonempty named fixtures')
        if not all(type(x) is str and x.strip() for x in (scorer,artifact,environment)):
            raise ValueError('missing provenance')
        if type(settings) is not dict: raise ValueError('settings')
        return cls(tuple(sorted(fixtures)),fingerprint([fixtures,scorer,settings,artifact,environment]))

    def evaluate(self, observations):
        # Denominator comes only from the independent frozen manifest.
        seen={}
        for case,key,ok in observations:
            if key!=self.key: raise ValueError('stale or foreign result')
            if type(ok) is not bool or case in seen: raise ValueError('invalid or duplicate observation')
            seen[case]=ok
        if set(seen)!=set(self.cases): raise ValueError('missing or unexpected observation')
        return {'key':self.key,'passed':sum(seen.values()),'total':len(self.cases),
                'unresolved':[c for c in self.cases if not seen[c]]}
