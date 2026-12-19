"""Run offline controls before network access. No LLM, account credentials, or writes to GitHub."""
import json
import os
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from measure import benchmark
from frontier_watch import watch, probes

def checks():
    suite=unittest.defaultTestLoader.loadTestsFromNames(
        ['checks.test_paired','test_policy','test_measure','frontier_watch.test_watch'])
    return unittest.TextTestRunner().run(suite)

def run():
    result=checks()
    if not result.wasSuccessful() or result.testsRun<16:
        return 1
    bench=benchmark()
    if '--offline' in sys.argv:
        hashes,counts,warning=probes.assess()
        print(json.dumps(dict(policy=bench,checks=counts,warning=warning),indent=2))
        return int(bool(warning) or not counts or not all(counts.values()))
    status=watch.main()
    report=json.loads((watch.HERE/'report.json').read_text(encoding='utf-8'))
    failed=[k for k,v in report['checks'].items() if v['status']!='pass']
    stale=[k for k,v in report['sources'].items() if v['status']=='stale']
    repaired=[k for k,v in report['sources'].items() if v.get('retried') and k not in stale]
    queue=json.loads((watch.HERE/'queue.json').read_text(encoding='utf-8'))
    hold=bool(status or failed or stale or bench['cases']['regressions'])
    # Feed content stays in an inert data file and never enters runner commands or Markdown.
    decision=dict(utc=report['utc'],snapshot=report['snapshot'],tests=result.testsRun,
                  status='hold' if hold else 'controls passed',failed=failed,
                  source_outages=stale,automatic_recoveries=repaired,
                  changes=report['changes'],benchmark=bench,model_calls=0,
                  manual_review_required=True,release_permission=False)
    watch.write('decision.json',json.dumps(decision,indent=2))
    lines=['# Frontier Watch',report['utc'],'','**'+decision['status']+'**',
           f"{result.testsRun} offline tests passed. {report['changes']} relevant index changes.",
           'Zero inference calls. No publication or policy updates.','',
           '| Source | State | Items |','|---|---|---:|']
    for k in watch.FEEDS:
        row=report['sources'][k]
        lines.append(f"| {k} | {row['status']} | {row.get('count',0)} |")
    lines.extend(['','| Behavioral control | Result |','|---|---|'])
    for k in probes.RULES:
        lines.append(f"| {k} | {report['checks'][k]['status']} |")
    for key in ('cases','held_out'):
        row=bench[key]
        lines.append(f"\n{key} · {row['baseline']}/{row['total']} baseline → {row['candidate']}/{row['total']} current")
    lines.extend(['','Real outcomes per token and frontier parity are unmeasured.',
                  f"{len(queue['review'])} review leads in the evidence bundle. Titles are untrusted.",
                  'Recover transient errors once. Hold on unresolved failures or unknown checks.'])
    if repaired:
        lines.append('Recovered on one retry · '+', '.join(repaired))
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a',encoding='utf-8') as out:
            out.write('\n'.join(lines)+'\n')
    print('\n'.join(lines))
    return int(hold)

if __name__=='__main__':
    raise SystemExit(run())
