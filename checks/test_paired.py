from dataclasses import replace
from unittest import TestCase
from checks import wave_baseline as old
import wave_policy as new
from test_policy import seeded
from pathlib import Path
import hashlib

def cases():
    seed,_=seeded()
    def wave(fails=(),meter=70,order=False):
        rows=tuple((n,meter,0,10,20,n not in fails) for n in seed.cohort)
        return replace(seed,rows=rows[::-1] if order else rows)
    # First two reproduce reported failures. The rest were held out of the fix.
    return [
        ('case swap',wave(['2']),wave(['3']),'hold'),
        ('unmetered loss',wave(),wave(['1'],None),'hold'),
        ('improved total hides loss',wave(['1','4','7']),wave(['8']),'hold'),
        ('row order',wave(['3']),wave(['3'],order=True),'stable'),
        ('missing meter alone',wave(),wave(meter=None),'unknown'),
        ('cheaper but loses a case',wave(),wave(['7'],15),'hold'),
        ('control improvement',wave(['4']),wave(),'stable'),
        ('different verifier',wave(),replace(wave(['7']),verifier='changed'),'unknown'),
        ('unmetered swap',wave(['4']),wave(['1'],None),'hold'),
        ('slower same cases',wave(),wave(meter=130),'hold')]

def run_cases():
    return [dict(case=k,expected=want,old=old.trend(a,b),new=new.trend(a,b),details=new.compare(a,b))
            for k,a,b,want in cases()]

class Paired(TestCase):
    def test_baseline(self):
        self.assertEqual(hashlib.sha256(Path(old.__file__).read_bytes()).hexdigest(),
                         'eadb1af04ca4a40a939b0805b47a7280c10a4b931a995f255f19375282f534aa')
        data=run_cases()
        self.assertEqual([x['old'] for x in data[:2]],['stable','unknown'])
        for row in data:self.assertEqual(row['new'],row['expected'],row['case'])
        self.assertEqual(data[1]['details']['economics'],'unknown')
        self.assertEqual(data[1]['details']['safety'],'hold')
        self.assertEqual(data[0]['details']['lost'],['3'])
