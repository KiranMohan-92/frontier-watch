from unittest import TestCase
from dataclasses import replace
from wave_policy import Wave,trend,admit,diagnose,promotion,fingerprint

def seeded():
    cases=tuple(str(n) for n in range(10))
    base=Wave('seeded-retention','synthetic','small','frozen-v1',cases,tuple((n,70,0,10,20,True) for n in cases))
    trial=replace(base,rows=tuple((n,70,25,10,20,int(n)<6) for n in cases))
    return base,trial

class PolicyTests(TestCase):
    def test_seed(self):
        base,trial=seeded()
        self.assertEqual(trend(base,trial),'hold')
        self.assertEqual(base.summary()['per_1000'],10)
        self.assertEqual(trial.summary()['per_1000'],4.8)
        self.assertEqual(diagnose(base,trial,[fingerprint('fixture')])['status'],'queued_no_spend')
        self.assertEqual(diagnose(base,trial,[fingerprint('fixture')],remaining=100,estimate=50,isolated=True)['max_tokens'],50)
        self.assertEqual(trend(base,replace(trial,difficulty='different')),'unknown')
        self.assertEqual(trend(base,replace(trial,rows=tuple((n,None,0,10,20,True) for n in base.cohort))),'unknown')
        self.assertEqual(trend(base,replace(trial,cohort=('0',),rows=trial.rows[:1])),'unknown')
        with self.assertRaises(ValueError):replace(trial,rows=trial.rows[:8]).summary()
    def test_allocation(self):
        j=dict(provider='local',estimate=60,isolated=True,id='T',artifact='A',evidence=True)
        k=dict(j,id='U',artifact='B')
        for provider in ('paid','free','codex','grok'):
            self.assertFalse(admit([dict(j,provider=provider)],200,'stable'))
        self.assertFalse(admit([j],None,'stable'))
        self.assertFalse(admit([j],200,'hold'))
        self.assertEqual(admit([j,k],200,'unknown'),[j])
        self.assertEqual(admit([j,j,dict(k,artifact='A'),dict(k,evidence=False),k],200,'stable'),[j,k])
        self.assertEqual(admit([j,k],100,'stable'),[j])
    def test_rollback(self):
        base=dict(a=True,b=False,c=True)
        self.assertEqual(promotion(base,dict(a=False,b=True,c=True),['c']),'rollback')
        self.assertEqual(promotion(base,dict(a=True,b=True),['c']),'rollback')
        self.assertEqual(promotion(base,dict(a=True,b=True,c=True),['c']),'human_review')
