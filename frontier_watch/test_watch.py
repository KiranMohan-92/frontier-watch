"""Offline monitor tests. No network or changes to the live queue."""
import gzip
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
import watch

XML = b'<rss><channel><item><title>Agent evaluation</title><link>https://openai.com/index/test/</link></item></channel></rss>'

class WatchTests(unittest.TestCase):
    def test_digest_and_revision(self):
        state = {}
        original = watch.parse('OpenAI',gzip.compress(XML))
        self.assertEqual(len(watch.merge(state,original,'one')),1)
        self.assertEqual(watch.merge(state,original,'two'),[])
        revised = watch.parse('OpenAI',XML.replace(b'Agent',b'Autonomous agent'))
        self.assertEqual(len(watch.merge(state,revised,'three')),1)
        self.assertEqual(next(iter(state.values()))['first_seen'],'one')
        old = dict(next(iter(original.values())),check=None)
        self.assertTrue(watch.triage(list(state.values()),[old],{})[1])

    def test_review_only_matches_same_source_and_digest(self):
        row = next(iter(watch.parse('OpenAI',XML).values()))
        reviewed,queue = watch.triage([row],[dict(row,check=None)],{})
        self.assertEqual((len(reviewed),queue),(1,[]))
        other = dict(row,url=row['url']+'different/')
        self.assertEqual(watch.triage([other],[dict(row,check=None)],{})[1],[other])

    def test_bad_feed(self):
        for bad in [b'<rss/>',XML.replace(b'openai.com',b'openai.com.example'),b'<!DOCTYPE x>'+XML]:
            with self.assertRaises(ValueError):
                watch.parse('OpenAI',bad)

    def test_failure_retains_prior_success(self):
        with patch.object(watch.request,'build_opener',side_effect=TimeoutError()):
            state,entries = watch.fetch('Codex',dict(last_ok='before',count=10))
        self.assertEqual((state['last_ok'],state['status'],entries),('before','stale',{}))

    def test_anchors_and_minimal_queue(self):
        data = b'<a href="/research/one"><span>Agents</span></a><a href="/research/two">Evals</a>'
        entries = list(watch.parse('Anthropic research',data).values())
        self.assertEqual(len(entries),2)
        self.assertEqual(len(watch.triage(entries,[],{})[1]),1)

    def test_changed_policy_does_not_run(self):
        with patch.dict(watch.probes.PINS,{'wave_policy.py':'unreviewed'}),patch.object(watch.probes.subprocess,'run') as child:
            self.assertEqual(watch.probes.assess()[1],{})
            child.assert_not_called()

if __name__=='__main__':
    unittest.main()
