# n8n builder pain radar: step by step (v2)

**What it is:** a small product-feedback system built entirely in n8n. Every morning it reads what n8n users complain about. Claude triages each post, and serious bugs get a fix plan you can approve with one button. A dashboard served by n8n itself shows it all. A weekly run names the themes, and an eval checks whether the triage is any good.

```
GitHub issues + forum ──► dedupe & pain score ──► Claude triage ──► Data table ──► dashboard (/webhook/radar)
                                                       │                    ▲            │
                                                       └─► S1/S2: fix plan ─┘            ├─► Approve ► GitHub Action ► Claude Code ► patch
                                                                                           ├─► weekly themes (Mon)
                                                                                           └─► triage eval (your labels vs Claude)
```

## What's in this folder

| File | What it does |
|---|---|
| `workflows/radar-0-setup-tables.json` | Run once: creates the 4 data tables |
| `workflows/radar-1-daily-scan.json` | 07:00 daily: collect → dedupe → triage → fix plans → save → digest email |
| `workflows/radar-2-dashboard-and-approvals.json` | The dashboard page, the approve-a-fix pages, and a 10-minute job that tracks fix runs |
| `workflows/radar-3-weekly-themes.json` | Mondays 08:00: this week vs last week, themes with real counts |
| `workflows/radar-4-triage-eval.json` | Your hand labels vs Claude: agreement, Cohen's κ, severity match |
| `workflows/radar-5-regression-eval.json` | Mondays 07:00: the triage prompt vs the 30-post golden set, fails below threshold |
| `workflows/radar-6-publish-snapshot.json` | 07:30 daily: public-only snapshot to GitHub Pages |
| `docs/` | The public GitHub Pages dashboard |
| `evals/`, `prompts/` | `golden.jsonl`, `run_eval.py` and how the labels were made |
| `workflows/radar-error-alert.json` | Emails you when any radar workflow fails |
| `self-host/docker-compose.yml`, `.env.example` | n8n + Postgres on your Mac |
| `github-fixes-repo/` | The private repo with the Claude Code GitHub Action |
| `previews/` | What the dashboard, approve page, digest and weekly email look like (test data) |

Everything that could go public stays private. Nothing posts to GitHub or the forum. Claude Code only runs after you press Approve, and only in your **private** repo, where it produces a patch to review. It can't push, comment or open a PR.

---

## Part A · Run n8n on your Mac (self-hosted, about 10 min)

This is for macOS. You don't need `sudo` or `systemctl` (that's Linux). Type each command on its own line in Terminal and press Return. Copy only the command itself, without any word like "bash" in front. If your prompt starts with `bash-5.1$`, type `exit` first to get back to the normal one.

1. **Start Docker Desktop.** Run this, or open Docker from Applications:

       open -a Docker

   Wait until the whale icon in the menu bar stops animating. To check, run this; it should print a version, not an error:

       docker info --format '{{.ServerVersion}}'

2. **The working folder is already set up** at `~/n8n-radar`, with `docker-compose.yml` and a private `.env` that has random passwords. Don't share `.env` and never change its encryption key. If you ever need to make it yourself:

       mkdir -p ~/n8n-radar
       cd ~/n8n-radar

   Copy `self-host/docker-compose.yml` from this folder into it, and create `.env` from `self-host/.env.example`. Use any long password, and for the key run `/usr/bin/openssl rand -hex 32` (the Mac's own openssl) and paste the result.

3. **Start n8n:**

       cd ~/n8n-radar
       docker compose up -d

   The first start downloads the n8n and Postgres 17 images (a few hundred MB each). n8n needs Postgres 17 or newer.

4. **Open http://localhost:5678** and create your owner account. It's local and only on your Mac (bound to 127.0.0.1).

5. **Stop and start later:**

       cd ~/n8n-radar
       docker compose stop
       docker compose up -d

   Your workflows and data stay in Docker volumes.

> **Cloud instead?** Sign up at app.n8n.cloud and skip Part A. Then use your cloud URL (e.g. `https://you.app.n8n.cloud`) wherever this guide says `http://localhost:5678`. Everything else is the same.

## Part B · Credentials (about 10 min)

In n8n go to **Overview → Credentials → Create**.

1. **Anthropic:** type *Anthropic*. Paste your key from platform.claude.com (*API keys → Create key*, choose "use an API key") and save it as "Anthropic account".
2. **Email (SMTP):** type *SMTP*.
   - iCloud: host `smtp.mail.me.com`, port 587, user = your iCloud email, password = an app-specific password from account.apple.com.
   - Gmail: `smtp.gmail.com`, port 465 with SSL, and an app password.
3. **GitHub token:** create a fine-grained token at github.com → Settings → Developer settings. Give it *only* the private fixes repo, with **Actions: Read and write**. In n8n add type *Header Auth*, Name `Authorization`, value `Bearer <token>`, and save it as "GitHub fixes repo".
4. **Dashboard login:** type *Basic Auth*. Choose a username and password, and save it as "Radar dashboard".

## Part C · Import and connect (about 15 min)

1. **Import all eight workflows.** For each, go to *Workflows → Create → ⋯ → Import from File*, then **Save**. Start with `radar-error-alert.json`.
2. **Run "Radar 0 – setup tables"** once: open it and click **Test workflow**. Under *Overview → Data tables* you now see `radar_posts`, `radar_insights`, `radar_evals` and `radar_eval_runs`.
3. **Fill in the Settings nodes:**
   - In Radar 1 and Radar 3, set `digestTo` to your email (and `baseUrl` if you're not on localhost).
   - In Radar 2, set `githubRepo` in both "Settings: GitHub" nodes to `your-github-name/n8n-radar-fixes`.
4. **Pick credentials on these nodes:**
   - *Claude: triage*, *Claude: fix plan*, *Claude: name the themes* and *Claude: triage golden posts*: "Anthropic account" (already selected if your credential has that name).
   - *Email …* nodes: your SMTP credential. Also put your address in *Email the alert*.
   - *Start Claude Code (GitHub Action)* and *List fix runs*: "GitHub fixes repo".
   - *Dashboard (GET /radar)*: "Radar dashboard".
   - Data table nodes show `radar_posts` etc. by name. If one shows a warning, pick the table from the list.
5. **Connect error handling:** in every radar workflow, open *⋯ → Settings → Error workflow* and choose *Radar – error alert*.
6. **Activate** Radar 1 to 6 with the toggle at the top. Webhooks and schedules only work when a workflow is active.

## Part D · The private GitHub repo for fixes (about 5 min)

1. **Create a new private repo** on GitHub named `n8n-radar-fixes`. It must be private: a fork of n8n would be public.
2. **Add the files** from `github-fixes-repo/`: the `.github/workflows/claude-fix.yml` and the README. On github.com you can use *Add file → Create new file* and paste the content, with the path `.github/workflows/claude-fix.yml`.
3. **Add your Anthropic key:** repo *Settings → Secrets and variables → Actions → New secret*, named `ANTHROPIC_API_KEY`.

## Part E · First run (about 5 min)

1. **Open Radar 1 → Test workflow.** Every node turns green with item counts.
   - If it's quiet, set `lookbackHours` to 72 for the test.
   - Posts already saved are skipped next time, so a second test run sends fewer items. That's expected.
2. **Open http://localhost:5678/webhook/radar** and log in with your dashboard login. That's your dashboard.
3. **Try the approval loop.** In the *Fix queue*, click **Review & approve**, read the plan, and press **Approve and start Claude Code**. Within 10 minutes the status says *running*, then *patch ready*, with a link to the run. Download `fix.patch` from the run's artifacts.
4. **Weekly themes:** open Radar 3 → Test workflow. Its numbers need a few days of data, so it's better after day 3.
5. **Eval:**
   - Open *Data tables → radar_posts* and fill `humanCategory` (bug, feature_request, docs_gap, question, praise, other) and `humanSeverity` (S1–S4) for about 20 posts.
   - Do this **before** you read Claude's columns, and open each post's link to decide.
   - Then open Radar 4 → Test workflow. The score shows on the dashboard.
6. **Regression eval:** open Radar 5 → Test workflow. It fetches `evals/golden.jsonl` from the public repo, triages the 30 posts with the same prompt as Radar 1, and saves the run to `radar_eval_runs`. The dashboard's *Triage regression evals* panel shows the score, the prompt version and pass or fail. If it fails, you get the error-alert email. Change `goldenUrl` in its Settings node if you use your own copy of the golden set.

## Part E2 · Public dashboard on GitHub Pages (about 10 min)

1. **Turn on Pages:** in `lirael/n8n-builder-pain-radar`, go to *Settings → Pages*. Choose *Deploy from a branch*, pick **main** and **/docs**, then click **Save**. After a minute or two, https://lirael.github.io/n8n-builder-pain-radar/ shows the sample data.
2. **Create a fine-grained token:** go to *GitHub → Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token*. Under *Repository access*, pick *Only select repositories → n8n-builder-pain-radar*. Under *Repository permissions*, set **Contents** to *Read and write* and leave the rest at *No access*. Give it an expiry date.
3. **Add the n8n credential:** create a *Header Auth* credential named "GitHub radar repo (Pages)". Set *Name* to `Authorization` and *Value* to `Bearer`, a space, then the token. Pick it on *Get current file* and *Commit snapshot to GitHub* in Radar 6.
4. **Open Radar 6** and click **Publish now**, then refresh the Pages link. Activate Radar 6 so it runs every morning at 07:30.
5. Radar 6 commits to `main` every day, so in Terminal run `git pull --rebase` before you push your own changes.

Only allow-listed fields are published: the post title, link, summary and labels, the themes and the eval scores. Reply drafts, fix plans, prompts, tokens and your own labels stay on your Mac.

## Part F · Screenshots for the n8n application

The form asks for a screenshot of your first workflow. Send the strongest one or two.

1. **Radar 1 after a test run** (main screenshot). Press `Shift + 1` to fit the canvas, then take the screenshot with `Cmd + Shift + 4`. The five coloured notes (Listen, Guard, Triage, Offer a fix, Store + report) plus the green ticks and item counts tell the story without words.
2. **The dashboard** in the browser, top part: KPIs, trend line and themes. It shows you think in outcomes. You can also paste the public link, https://lirael.github.io/n8n-builder-pain-radar/, into the application.
3. *Optional:* **Radar 2's canvas.** Its notes explain the two-step approval and the one-time token, which is the governance story for an Enterprise PM.

Tip: hide the browser bookmarks bar, and use a clean window at about 1440 px wide.

## If something goes red

- **GitHub search 403:** you hit GitHub's rate limit (60 calls an hour without a token). Wait an hour, or add the GitHub credential to that node too.
- **Claude 401:** the key is wrong or revoked: paste it again in the "Anthropic account" credential. **Claude 400 "credit balance":** add credit under *Billing* in the Claude Console. **Claude 400 "model":** change the model name in the Settings node.
- **Data table "not found":** run Radar 0 once, then re-pick the table in that node.
- **Radar 5 fails on purpose:** read the error message. It names the metric below threshold. A few *unreachable* posts are normal (a post was deleted or GitHub rate-limited you); more than 20% fails the run.
- **Dashboard 404:** Radar 2 isn't active. The test URL is `/webhook-test/radar`, which works only while you're testing.
- **Approve says "dispatch failed":** check the GitHub token's repo access (Actions: write), the repo name in "Settings: GitHub", and that the workflow file is on `main`.
- **Execution order:** all workflows are set to *v1*. Leave it that way.

## Talking points (form or interview)

- **Built as a PM would:** listen → guard → triage → decide → act → learn. It doesn't just collect complaints, it tells you where builders hurt most and what changed this week.
- **Enterprise governance:** human approval before any agent runs, a one-time token, a two-step approve (GET shows, POST acts, because mail scanners open links), a read-only job token, private-repo output, and no auto-posting.
- **Reliability:** retries everywhere, partial-source tolerance, an explicit "all sources down" stop, a separate error workflow, and failed triage flagged instead of dropped.
- **Honest numbers:** Claude names the themes, and the code counts posts and computes week-over-week change. The eval reports agreement with Cohen's κ, not vibes.
- **Evals as release discipline:** the triage prompt has a regression test. A versioned golden set in Git, a prompt version on every run, a threshold that fails CI and the n8n run, and the history on the dashboard. That's how I'd treat any AI feature in an enterprise product.
- **Next steps I'd take:** link duplicates to existing issues, track how often approved patches are actually merged upstream, and grow the golden set from the posts the radar got wrong.
