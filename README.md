# Frontier Watch

[Latest runs and evidence](https://github.com/KiranMohan-92/frontier-watch/actions/workflows/watch.yml)

A small Python monitor that checks five public research and software indexes and replays behavior tests against a frozen evaluation policy. It runs on pushes to main and twice per hour, at minutes 17 and 47 UTC. The schedule is best effort. GitHub may delay runs or disable a dormant schedule.

## What to inspect

Open the latest run summary for source health, control decisions and paired benchmark results. The two-day evidence download contains an HTML snapshot, a short review queue and a machine-readable decision. Compare the latest commit to the policy snapshot before extrapolating to another deployment. A stale run or unknown check cannot establish a pass.

| Question | Mechanism | Failure that would overturn the result |
|---|---|---|
| Did a failure disappear? | Freeze expected case IDs before scoring. | A missing or duplicated case is accepted. |
| Did the grader change? | Match fixtures, scorer, settings, artifact and environment. | An old result survives a setting change. |
| Did quality fall while totals stayed flat? | Compare matched successes by ID. | A swap passes or a pure reorder fails. |
| Does cost blindness hide a regression? | Compare safety before economic efficiency. | A known loss with missing usage escapes review. |
| Can a worker spend an unknown budget? | Require a positive bound and distinct output. | A worker launches without a measured allowance. |
| Is the comparison fair? | Match token limits and account for every attempt. | A one-token overrun or changed limit permits a gain claim. |
| Can a better total erase a control failure? | Preserve every prior success and designated negative control. | A regressing change wins promotion. |

## Automatic assessment and repair

Each scan maps every matching index entry to behavior checks. Evaluation topics require coverage, provenance and paired comparisons. Autonomy requires budget and rollback checks. Efficiency requires missing-cost and matched-budget checks. The evidence bundle records each decision in `queue.json`. These mappings test known failure modes. A topic match cannot establish that a new paper's method works.

The monitor can reconstruct a missing date from a review with the same URL and digest, or attach a missing check from a fixed registry after its control passes. Each scan starts from the original observations. Separate postconditions reject changes to evidence, existing dates or publication authority. A changed digest revokes the repair and a stale source or failing control quarantines the affected entry. Repeated applications count as maintenance only.

The packet check prevents previous conclusions from entering the routing input. The claim check prevents an index match from becoming a verified claim. Neither establishes scientific validity. New methods, policy edits, publication and modifications to a verifier require separate review.

## Primary evidence

After the index checks pass, the scheduled reader inspects up to twelve new or expired articles per run. It accepts a small set of official paths, isolates changelog entries, ignores scripts and navigation, and stores fingerprints, paragraph locations and matching terms in `primary.json`. Changes to an index entry immediately invalidate the old association. Public article fingerprints expire after seven days. Transient errors remain visible for retry. A missing cache restarts discovery.

The reader looks for a practice and a possible failure in the same paragraph. It separates qualified language, reported observations and mentions using fixed text patterns. A match is a screening lead for human or independent review. This rule can miss paraphrases or misread a reported result. A negative screen carries no claim about the absence of evidence. No article can run code, change policy, or approve publication. No personal contribution records enter this workflow.

## Run it

Use Python 3.11 or later with only its standard library.

- `python3 -I -B -S run.py --offline` runs the controls without fetching indexes.
- `python3 -I -B -S run.py` also fetches OpenAI news, Codex releases, Anthropic engineering and research, and Google DeepMind news.
- `python3 -I -B -S test_primary.py` tests the article reader without networking. Run `python3 -I -B -S primary.py` after a healthy scan to inspect a batch.
- `python3 -I -B -S measure.py baseline.json trial.json` compares matched, independently graded local records. Keep real records outside this repository.

The comparator requires the same tasks, difficulty, model, verifier, environment, integer budget_tokens and outcome definition. Each observation has an id, a boolean verified outcome and integer worker, retry, routing and verification token counts. Include failed attempts. See [the synthetic examples](test_measure.py). Missing accounting leaves efficiency unknown. A lost success or exceeded budget triggers a hold. A descriptive ratio alone cannot demonstrate generalization.

## Limits and safety

The frozen baseline gets 6 of 10 policy decisions right and the current snapshot gets 10 of 10, including 8 of 8 reserved cases. This is a regression test with synthetic inputs. It does not measure solver quality, upstream acceptance, overall parity with a lab or a production speedup.

Only official index hosts are queried. Titles and summaries are untrusted metadata. Changes create review leads. The watcher retries temporary outages once, respects quota refusals, keeps the previous snapshot on failure and fails closed on code drift. It never runs code from articles, uses models, posts issues, publishes fixes or modifies policy. Source snapshots may expire from cache, causing a fresh baseline. A feed does not cover every release or every edit to an article.

The [review records](frontier_watch/reviews.json) connect selected public methods to local decisions, falsifiers and open questions. Reproduce any failure independently, test a minimal repair with positive and negative controls and require a human review before advancing it. Refresh pins only after reviewing the changed source.

## Primary references

- [OpenAI on human oversight](https://openai.com/index/human-oversight-of-ai-research/)
- [Anthropic on agent evaluations](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents)
- [Google DeepMind on evaluator-guided search](https://deepmind.google/blog/alphaevolve-a-gemini-powered-coding-agent-for-designing-advanced-algorithms/)

These references motivate local checks. The labs do not endorse this project or define a common certification.
