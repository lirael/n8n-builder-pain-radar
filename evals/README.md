# Evals: is the triage still right?

The radar's value depends on one prompt that sorts posts into a category and a severity. If that prompt or the model changes, the dashboard, the digest and the fix queue all change with it. These evals catch that before it ships.

There are two, and they answer different questions.

| | Regression eval (this folder) | Label eval (Radar 4) |
|---|---|---|
| **Question** | Did a prompt or model change make triage worse? | How well does triage match *my* judgement on live posts? |
| **Labels** | A fixed golden set in Git, `golden.jsonl` | Labels you type into the `radar_posts` table |
| **Runs** | `run_eval.py`, the *Radar 5* workflow, and CI on every prompt change | The *Radar 4* workflow, weekly |
| **Fails** | Yes, below thresholds (exit code 1, or Stop and Error in n8n) | No, it reports |

## The golden set

`golden.jsonl` holds 30 real, public posts from the n8n community, one JSON object per line:

```json
{"id": "gh-48015", "source": "GitHub issue", "url": "...", "title": "...",
 "expected": {"category": "bug", "severity": "S1", "affected_area": "Secret redaction (security)",
              "enterprise_relevant": true, "is_complaint": true},
 "ambiguous": false, "rationale": "Why this label, in one or two sentences.",
 "label_status": "draft", "snapshot": "2026-12-17"}
```

What's in it, picked to cover the cases that matter rather than to be a random sample:

- 15 GitHub issues from `n8n-io/n8n`, 10 forum questions and 5 forum feature requests.
- 18 bugs, 6 feature requests, 3 docs gaps and 3 questions.
- Severity: 2 × S1, 6 × S2, 13 × S3 and 9 × S4.
- 6 enterprise-relevant posts (SSO, source control, queue mode, secrets).
- 5 posts marked `ambiguous`, where reasonable people could pick a different category. The scorer reports agreement with and without them.
- Near-duplicates on purpose, such as the same Google Drive bug reported on GitHub and on the forum, to check that triage is consistent.

Only ids, titles, URLs and labels are stored. The post text is fetched live at eval time, so nothing from the posts is copied into this repo.

### How it was labelled, and what still needs doing

- On 17 December 2026, Claude drafted the labels by reading each post against the rubric below. Every label has `label_status: "draft"` and a one-line rationale.
- **They need a human pass before they count.** Read each post and change the label if you disagree. Then set `label_status` to `"reviewed"`. Change labels in a commit of their own, because the golden version (a hash of the file) changes with them, and so do the scores.
- Label the post as the user wrote it, not with hindsight, such as a later maintainer reply.

### Rubric

Same definitions as the triage prompt, `prompts/triage-system.txt`.

- **Category:** `bug` (n8n behaves wrongly) · `feature_request` (n8n works as designed, and the user wants more) · `docs_gap` (the product is fine, the docs are missing or wrong) · `question` (how do I…) · `praise` · `other`.
- **Severity:** **S1** means data loss, a security hole or production down for many users. **S2** means a core feature is broken with no workaround. **S3** means something is broken with a workaround, or only one node is affected. **S4** is minor, cosmetic or a how-to question.
- **Enterprise relevant:** SSO, source control, environments, secrets, multi-instance, audit, scaling or queue mode.

## Running it

You only need Python 3. It uses the standard library, so there's nothing to install.

```
cd ~/n8n-builder-pain-radar
python3 evals/run_eval.py --self-test
python3 evals/run_eval.py --check-workflows
```

The first command checks the scorer without calling any API. The second checks that the prompt pasted into the n8n workflows is the same as `prompts/triage-system.txt`.

For a real run, paste your Anthropic key after the `=` in the first command, then run the second:

```
export ANTHROPIC_API_KEY=
python3 evals/run_eval.py
```

A run of 30 posts on Haiku costs a few cents and takes a minute or two. To try another model or stricter thresholds:

```
python3 evals/run_eval.py --model claude-sonnet-5-5 --min-kappa 0.75
```

Each run prints ✓ or ✗ per post. It writes `results/<date>_<promptVersion>.json` with every prediction, and appends a line to `results/history.csv`. Commit the results you want to keep as a record.

## What it measures

| Metric | Meaning | Default threshold |
|---|---|---|
| Category agreement | Share of posts where Claude's category equals the golden one | ≥ 0.80 |
| Cohen's κ | Category agreement beyond chance (0 is chance, 1 is perfect) | ≥ 0.70 |
| Severity exact / within ±1 | Same severity, or off by at most one level | ±1 ≥ 0.85 |
| Enterprise agreement | Enterprise flag matches | reported |
| Clear-cut agreement | Category agreement without the `ambiguous` posts | reported |
| Unreachable | Posts that could not be fetched or parsed | ≤ 20 % |

Below any threshold, the script exits with code 1, and the n8n workflow stops with an error, so your error-alert email fires.

## Versions

- **Prompt version** is a hash (FNV-1a) of the triage prompt plus the model name. Any edit to either gives a new version, and the dashboard marks it as "new prompt", so you can see whether a change helped.
- **Golden version** is a hash of `golden.jsonl`, so a score is only compared with scores on the same labels.

The Python script and the n8n workflow use the same hash, so their versions line up.

## Where it runs

- **Locally:** `run_eval.py`, as shown above.
- **In n8n:** *Radar 5 – regression eval* fetches `golden.jsonl` from this repo, runs it every Monday at 07:00 (and on demand), and saves each run to the `radar_eval_runs` table. The dashboard shows the history with pass and fail, and the latest misses.
- **In CI:** `.github/workflows/eval.yml` runs the self-test and the prompt check on every push that touches `prompts/`, `evals/` or `workflows/`. If you add an `ANTHROPIC_API_KEY` repository secret, it runs the real eval too and fails the check below the thresholds.

## Changing the prompt

1. Edit `prompts/triage-system.txt`.
2. Paste the same text into the two Code nodes, *Build triage request* in Radar 1 and *Build triage requests* in Radar 5.
3. Run `python3 evals/run_eval.py --check-workflows`, then `python3 evals/run_eval.py`.
4. Compare the new run with the last one on the dashboard or in `results/history.csv`. Only then let the daily scan use it.

## Limits

- 30 posts is enough to catch a prompt that got clearly worse, not a 2-point change. Add posts over time, especially the ones the radar got wrong.
- Posts are live, so an edited or deleted post can move the score a little. The `unreachable` count shows when that happens.
- The labels are one person's judgement, and only drafts until reviewed. That's why the Radar 4 eval on your own fresh labels runs as well.
