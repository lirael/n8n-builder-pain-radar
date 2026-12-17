# n8n builder pain radar

**Where do n8n builders get stuck today, and what should we fix first?**

A small product-feedback system built entirely in n8n. Every morning it reads new GitHub issues on [n8n-io/n8n](https://github.com/n8n-io/n8n) and new posts in the [n8n community forum](https://community.n8n.io). Claude triages every post, and serious bugs get a fix plan that a human can approve with one click. A dashboard served by n8n itself shows where users hurt most and how that changes week to week.

**Live dashboard: [lirael.github.io/n8n-builder-pain-radar](https://lirael.github.io/n8n-builder-pain-radar/)**, a public snapshot published by the workflow after each daily run.

![The dashboard served by n8n, with real data from the first run](docs/screenshots/dashboard.png)

| The daily scan in n8n | One-click approval for a Claude Code fix |
|---|---|
| [![Radar 1, the daily scan workflow in the n8n editor](docs/screenshots/daily-scan.png)](docs/screenshots/daily-scan.png) | [![The approval page for a Claude Code fix run](docs/screenshots/approve.png)](docs/screenshots/approve.png) |

## What it does

| | |
|---|---|
| 🛰️ **Listen** | New GitHub issues plus forum *Questions* and *Feature requests*. Each source retries and the run carries on if one is down. |
| 🧹 **Guard** | Dedupes across sources and earlier runs, keeps the last 24 h and ranks posts by a simple "pain score". |
| 🏷️ **Triage** | Claude assigns category, severity (S1–S4), the affected node or area, enterprise relevance and repro quality. |
| 🛠️ **Offer a fix** | For S1/S2 bugs: likely cause, files to check, test plan, a reply draft and a ready-to-run **Claude Code** prompt. |
| ✅ **Approve** | One click opens a confirm page. Only the second click starts a GitHub Action in a *private* repo, where Claude Code writes a failing test and a fix and returns a patch to review. |
| 📊 **Dashboard** | KPIs with week-over-week change, a 14-day trend, severity, top pain areas, weekly themes, the fix queue, triage quality and the eval history. Served by n8n at `/webhook/radar`. |
| 🌍 **Public snapshot** | Each morning, public fields only go to `docs/data/latest.json`, and GitHub Pages turns them into a [live dashboard](https://lirael.github.io/n8n-builder-pain-radar/). |
| 🗓️ **Weekly themes** | Claude names the themes, and the code counts the posts, so the trend numbers are real. |
| 🎯 **Evals** | A versioned golden set of 30 real posts guards the triage prompt: every prompt or model change is scored (agreement, Cohen's κ, severity) and fails below a threshold, in CI and in n8n. You can also hand-label live posts. |
| 🚨 **Error handling** | Retries, partial-failure tolerance, an explicit "all sources down" stop, a quiet-day exit and a separate error-alert workflow. Failed triage is flagged, never dropped. |

## How it fits together

```mermaid
flowchart LR
  subgraph Sources
    GH[GitHub issues<br/>n8n-io/n8n]
    FQ[Forum: Questions]
    FR[Forum: Feature requests]
  end
  GH & FQ & FR --> G[Dedupe + pain score]
  G --> T[Claude: triage]
  T -->|S1/S2 bug| F[Claude: fix plan]
  T --> DT[(n8n Data Tables)]
  F --> DT
  DT --> D[Dashboard<br/>/webhook/radar]
  DT --> E[Daily digest email]
  D -->|Review & approve| A{Confirm page<br/>one-time token}
  A -->|POST approve| GA[GitHub Action<br/>private repo]
  GA --> CC[Claude Code:<br/>failing test → fix → tests]
  CC --> P[fix.patch artifact]
  P -.status every 10 min.-> DT
  DT --> W[Weekly themes]
  DT --> V[Triage eval vs human labels]
  GS[(evals/golden.jsonl<br/>30 labelled posts)] --> R[Regression eval<br/>prompt version + κ]
  R -->|pass / fail| DT
  DT -->|allow-listed fields| PUB[GitHub Pages<br/>public snapshot]
```

## Safety by design

The radar never acts in public on its own.

- **Nothing is posted** to n8n's GitHub or the forum. Replies to reporters are drafts for a human. The only public output is the daily snapshot to this repo, built from an allow-list of public fields.
- **A human approves every agent run.** The email and dashboard link only opens a confirm page (mail scanners open links). The run starts only on the POST, with a one-time token that is cleared after use.
- **Claude Code can't push.** The Action's token is read-only, it runs on a throwaway checkout, and the only output is a patch and summary artifact in a private repo. Opening a PR upstream is a separate, manual decision.
- **No prompt injection into the shell.** Issue text reaches the Action through environment variables, never pasted into the script, and Claude Code only gets a narrow tool allowlist.
- **Secrets stay local.** API keys live in n8n credentials and `.env`, which is git-ignored. The dashboard sits behind Basic Auth, and the self-hosted n8n listens on `127.0.0.1` only.

## Repository layout

```
workflows/              eight n8n workflows to import
  radar-0-setup-tables.json             creates the 4 data tables (run once)
  radar-1-daily-scan.json               07:00 collect → triage → fix plans → store → digest
  radar-2-dashboard-and-approvals.json  dashboard, approve pages, fix-run status sync
  radar-3-weekly-themes.json            Mondays: themes, this week vs last
  radar-4-triage-eval.json              your labels vs Claude's
  radar-5-regression-eval.json          golden set vs the current prompt, fails below threshold
  radar-6-publish-snapshot.json         07:30: public-only snapshot → docs/data/latest.json
  radar-error-alert.json                emails you when any of them fails
self-host/              docker-compose (n8n + Postgres) and .env.example
github-fixes-repo/      the Claude Code GitHub Action for your private fixes repo
prompts/                the triage prompt, one source of truth for evals
evals/                  golden set, run_eval.py and how the labels were made
.github/workflows/      eval.yml: runs the evals on every prompt change
docs/                   the public GitHub Pages dashboard (index.html, app.js, data/latest.json)
previews/               static HTML previews of the dashboard, approve page and emails (test data)
GUIDE – build, run and screenshot.md    full step-by-step setup
```

## Quickstart (macOS, self-hosted)

You need Docker Desktop (engine 23 or newer), an Anthropic API key, and optionally an SMTP account and a GitHub token for the fix runs.

```
mkdir -p ~/n8n-radar
cp self-host/docker-compose.yml ~/n8n-radar/
cp self-host/.env.example ~/n8n-radar/.env
```

Edit `~/n8n-radar/.env`. For the encryption key, run `/usr/bin/openssl rand -hex 32` and paste the result. Then:

```
cd ~/n8n-radar
docker compose up -d
```

Open http://localhost:5678, then:

1. Import the eight files in `workflows/`.
2. Run **Radar 0** once.
3. Add your credentials and fill in the *Settings* nodes.
4. Activate the workflows.

The dashboard is at http://localhost:5678/webhook/radar. Every step, with screenshots advice and troubleshooting, is in the [setup guide](GUIDE%20%E2%80%93%20build%2C%20run%20and%20screenshot.md). It also works on n8n Cloud: use your cloud URL instead of localhost.

## Public dashboard (GitHub Pages)

The n8n dashboard lives on your machine, behind a login. To share it, *Radar 6* publishes a **public snapshot** each morning at 07:30, after the daily scan. It commits `docs/data/latest.json` to this repo, and GitHub Pages serves `docs/` at **[lirael.github.io/n8n-builder-pain-radar](https://lirael.github.io/n8n-builder-pain-radar/)**. The page runs the same render code as the n8n dashboard, so the two always match.

**What's public, and what isn't.** The snapshot is built from an allow-list. It holds the post title, link, source, category, severity, area, enterprise flag, pain score and Claude's one-line summary, plus the weekly themes and the eval scores. Reply drafts, fix plans, Claude Code prompts, approval tokens, fix-run links and your own labels never leave your machine. The code refuses to publish if one of those fields ever appears in the snapshot. If your machine is off, the page shows the last run and its timestamp.

Until the first live run, the page shows the 30 golden-set posts with their draft labels, marked as sample data.

**Set it up once:**

1. **Turn on Pages:** in the repo, go to *Settings → Pages*. Under *Build and deployment*, choose *Deploy from a branch*, then pick **main** and **/docs**, and click **Save**. After a minute or two the page is live.
2. **Create a token that can only touch this repo:** on GitHub, open *Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token*. Under *Repository access*, choose *Only select repositories* and pick `n8n-builder-pain-radar`. Under *Permissions → Repository permissions*, set **Contents** to *Read and write*. Leave everything else at *No access*. Set an expiry date, and put a reminder in your calendar to renew it.
3. **Add it to n8n:** create a credential of type *Header Auth* named "GitHub radar repo (Pages)". Set *Name* to `Authorization` and *Value* to `Bearer`, a space, then the token. Pick it on the two GitHub nodes in Radar 6.
4. **Run Radar 6 once** with *Publish now*, then activate it.

Radar 6 commits to `main` every day, so run `git pull --rebase` before you push your own changes.

## Evals

An AI that sorts user pain is only useful if the sorting is right, and stays right when someone edits the prompt. So the triage has a regression test, like any other code.

- **Golden set:** [`evals/golden.jsonl`](evals/golden.jsonl) has 30 real n8n posts (15 GitHub issues, 15 forum posts) with the expected category, severity, area and enterprise flag. Each label has a one-line rationale, and 5 posts are flagged as ambiguous. The labels are drafts that I'm reviewing one by one. [How they were made](evals/README.md#how-it-was-labelled-and-what-still-needs-doing).
- **Regression eval:** `python3 evals/run_eval.py` runs the triage prompt from [`prompts/triage-system.txt`](prompts/triage-system.txt) over the golden set. It reports category agreement, Cohen's κ, severity exact and ±1, and enterprise agreement, and it exits with an error below the thresholds (agreement 0.80, κ 0.70, severity ±1 0.85).
- **Versioned:** every run records a prompt version (a hash of the prompt and model) and a golden-set version, so you compare like with like.
- **Everywhere it matters:** CI checks the scorer and the prompt on every change to the prompt, the golden set or the workflows, and runs the full eval once you add an `ANTHROPIC_API_KEY` secret. *Radar 5* runs it in n8n every Monday, and failures go to the error alert. The dashboard shows the history, with pass or fail per prompt version and the latest misses.
- **Plus your own labels:** *Radar 4* compares Claude with labels you add to live posts, so the golden set doesn't become the only truth.

Details, thresholds and how to change the prompt safely are in [evals/README.md](evals/README.md).

## Why I built this

I use n8n myself, and I wanted to build something real with it rather than a hello-world. I spent years in regulated medical software, where every release had to be traceable and reversible and nothing reached users without review. This project brings that habit to AI agents: let them do the tedious work of reading, sorting and drafting, and keep a human in charge of anything that leaves the building. It's also how I like to work as a product person: start from what users actually say, measure it honestly, and check that the AI is right before trusting it.

## Built with

[n8n](https://n8n.io) (Webhook, Data Tables, HTTP Request, Code, Schedule, Error Trigger) · [Claude](https://www.anthropic.com/claude) (Haiku for triage, Sonnet for fix plans and themes) · [Claude Code](https://docs.anthropic.com/en/docs/claude-code) in GitHub Actions · Postgres · Docker

Model names are set in each workflow's *Settings* node, so you can switch them without touching the logic.

## License

[MIT](LICENSE) © 2026 Olena Pastushenko. You may use, change and share it; please keep the copyright notice.

---

Made by [Olena Pastushenko](https://olena.studio).
