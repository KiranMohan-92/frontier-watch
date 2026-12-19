from unittest import TestCase
from unittest.mock import patch
from measure import compare
from frontier_watch import watch

def trial(tokens=100, passed=True):
    return dict(tasks=['one','two'],budget_tokens=2000,model='fixture',difficulty='test',verifier='frozen',
                outcome_definition='test',environment='fixed',
                observations=[dict(id=k,verified=passed,worker=tokens,retry=0,routing=0,
                                   verification=0) for k in ('one','two')])

class EvidenceTests(TestCase):
    def test_limit(self):
        self.assertTrue(compare(trial(1000),trial(1))['observed_at_least_1000x'])
        self.assertFalse(compare(trial(999),trial(1))['observed_at_least_1000x'])
    def test_retry(self):
        current=trial(1)
        current['observations'][0]['retry']=198
        self.assertEqual(compare(trial(100),current)['multiplier'],1)
    def test_unknown(self):
        for other in (trial(None),trial(0),dict(trial(),verifier='other'),dict(trial(),observations=[])):
            self.assertIsNone(compare(trial(),other)['multiplier'])
    def test_swap(self):
        before=trial()
        after=trial(None)
        before['observations'][0]['verified']=False
        after['observations'][1]['verified']=False
        self.assertEqual(compare(before,after)['status'],'hold')
    def test_budget_binding(self):
        self.assertEqual(compare(trial(),dict(trial(),budget_tokens=3000))['status'],'unknown')
        self.assertEqual(compare(trial(),trial(1001))['status'],'hold')
    def test_invalid_cohort(self):
        for field in ('tasks','model','environment','outcome_definition','difficulty'):
            changed=trial()
            changed[field]=['two','other'] if field=='tasks' else 'mismatch'
            self.assertEqual(compare(trial(),changed)['status'],'unknown')
        changed=trial()
        changed['observations'][0]['id']='two'
        self.assertEqual(compare(trial(),changed)['status'],'unknown')
    def test_recovery(self):
        broken=({'status':'stale','error':'HTTP 503'},{})
        good=({'status':'ok'},{'item':'fixture'})
        with patch.object(watch,'attempt',side_effect=[broken,good]) as f,patch('time.sleep'):
            self.assertEqual(watch.fetch('OpenAI',{})[0]['status'],'ok')
            self.assertEqual(f.call_count,2)
    def test_quota(self):
        limited=({'status':'stale','error':'HTTP 429'},{})
        with patch.object(watch,'attempt',return_value=limited) as f:
            self.assertEqual(watch.fetch('OpenAI',{})[0]['status'],'stale')
            self.assertEqual(f.call_count,1)
