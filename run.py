"""Run offline controls before network access. No LLM, account credentials, or writes to GitHub."""
import json
import os
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from measure import benchmark, compare
from frontier_watch import watch, probes

def checks():
    suite=unittest.defaultTestLoader.loadTestsFromNames(
        ['checks.test_paired','test_policy','test_measure','frontier_watch.test_watch','test_repair'])
    return unittest.TextTestRunner().run(suite)

def budget_control():
    from test_measure import trial
    valid=compare(trial(),trial(50))
    changed=compare(trial(),dict(trial(50),budget_tokens=2001))
    overrun=trial(1000)
    overrun['observations'][1]['retry']=1
    passed=(valid.get('multiplier')==2 and changed['status']=='unknown'
            and compare(trial(),overrun)['status']=='hold')
    return dict(lab='OpenAI',reference='https://openai.com/index/trustworthy-third-party-evaluations-foundations/',
                reason='Identical budgets are required. A one-token overrun must block comparison.',
                status='pass' if passed else 'gap')

def run():
    result=checks()
    if not result.wasSuccessful() or result.testsRun<25 or result.skipped:
        return 1
    bench=benchmark()
    extra={'matched_budget':budget_control()}
    if '--offline' in sys.argv:
        hashes,counts,warning=probes.assess()
        counts.update({k:v['status']=='pass' for k,v in watch.repair.controls().items()})
        counts['matched_budget']=extra['matched_budget']['status']=='pass'
        print(json.dumps(dict(policy=bench,checks=counts,warning=warning),indent=2))
        return int(bool(warning) or not counts or not all(counts.values()))
    status=watch.main(extra)
    report=json.loads((watch.HERE/'report.json').read_text(encoding='utf-8'))
    failed=[k for k,v in report['checks'].items() if v['status']!='pass']
    stale=[k for k,v in report['sources'].items() if v['status']=='stale']
    repaired=[k for k,v in report['sources'].items() if v.get('retried') and k not in stale]
    queue=json.loads((watch.HERE/'queue.json').read_text(encoding='utf-8'))
    audit=report['remediation']
    hold=bool(status or failed or stale or bench['cases']['regressions'] or audit['counts'].get('quarantine'))
    # Feed content stays in an inert data file and never enters runner commands or Markdown.
    decision=dict(utc=report['utc'],snapshot=report['snapshot'],tests=result.testsRun,
                  commit=os.environ.get('GITHUB_SHA'),reviewed=report['reviewed'],
                  unmeasured=['real token efficiency','external capability parity','independent replication',
                              'human comprehension','long-horizon reliability','full-text claim validation'],
                  status='hold' if hold else 'controls passed',failed=failed,
                  source_outages=stale,automatic_recoveries=repaired,
                  remediation=audit,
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
    for k in report['checks']:
        lines.append(f"| {k} | {report['checks'][k]['status']} |")
    lines.extend(['','### Automated gap assessment',''])
    for group in ('counts','applied'):
        for key,value in audit[group].items():
            lines.append(f"- {key} · {value}")
    lines.append(audit['scope'])
    for key in ('cases','held_out'):
        row=bench[key]
        lines.append(f"\n{key} · {row['baseline']}/{row['total']} baseline → {row['candidate']}/{row['total']} current")
    lines.extend(['','### Applicability review',''])
    for item in report['reviewed']:
        lines.append(f"- {item['decision']} · {item['status']} (local control only)")
    lines.extend(['','Unmeasured · '+', '.join(decision['unmeasured']),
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
