import json
from unittest import TestCase
from frontier_watch import watch
from frontier_watch import repair

class Repairs(TestCase):
    def setUp(self):
        self.ref=next(r for r in json.loads((watch.HERE/'reviews.json').read_text())
                      if 'components-of-agent-memory' in r['url'])
        self.row=dict(url=self.ref['url'],digest=self.ref['digest'],topics=['autonomy'],
                      published=None,title='untrusted',source='Anthropic research')
        self.controls=dict(repair.controls(),budget={'status':'pass'},rollback={'status':'pass'})
        self.state={self.row['source']:{'status':'ok'}}
    def apply(self):
        rows,reviews,decisions=repair.assess([self.row],[self.ref],self.controls,self.state)
        repair.validate([self.row],rows,[self.ref],reviews,decisions,self.controls)
        return rows,reviews,decisions
    def test_restore_and_revoke(self):
        rows,refs,ds=self.apply()
        self.assertEqual((rows[0]['published'],refs[0]['check']),('2026-11-06','compact_packet'))
        self.assertIsNone(self.row['published'])
        self.row['digest']='f'*64
        rows,refs,ds=self.apply()
        self.assertIsNone(rows[0]['published'])
        self.assertFalse(ds[0]['repairs'])
        self.assertEqual(ds[0]['state'],'needs primary evidence')
    def test_quarantine(self):
        for key in ('budget','compact_packet','rollback'):
            with self.subTest(key=key):
                self.controls[key]['status']='unknown'
                rows,refs,ds=self.apply()
                self.assertEqual((rows,refs,ds[0]['state']),([self.row],[self.ref],'quarantine'))
                self.controls[key]['status']='pass'
        self.state.clear()
        self.assertEqual(self.apply()[2][0]['state'],'quarantine')
    def test_no_escalation(self):
        rows,refs,ds=self.apply()
        ds[0]['claim_verified']=True
        with self.assertRaises(ValueError):
            repair.validate([self.row],rows,[self.ref],refs,ds,self.controls)
    def test_tamper(self):
        rows,refs,ds=self.apply()
        rows[0]['digest']='altered'
        with self.assertRaises(ValueError):
            repair.validate([self.row],rows,[self.ref],refs,ds,self.controls)
    def test_keep_existing(self):
        self.row['published']='2026-11-09'
        self.assertEqual(self.apply()[0],[self.row])
        self.assertEqual(set(repair.packet(self.row)),{'url','topics','digest'})
    def test_ambiguity(self):
        with self.assertRaises(ValueError):
            repair.assess([self.row],[self.ref,self.ref],self.controls,self.state)
    def test_dates(self):
        def parse(d):
            s='<a href="/research/x">Agents '+d+'</a>'
            return next(iter(watch.parse('Anthropic research',s.encode()).values()))['published']
        self.assertEqual(parse('Nov 6, 2026'),'2026-11-06')
        self.assertIsNone(parse('Feb 31, 2026'))
