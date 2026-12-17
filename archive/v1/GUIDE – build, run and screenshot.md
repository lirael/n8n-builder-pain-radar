# n8n builder pain radar: step-by-step

What it does, every morning at 07:00:

1. **Listen.** It collects new GitHub issues on n8n-io/n8n and new posts in the n8n forum (Questions and Feature requests). Each source retries 3 times, and the run carries on if one source is down.
2. **Guard.** It removes duplicates (across sources and earlier runs) and keeps only the last 24 hours. It scores each post by "pain" (words like broken, fails, since update, plus reactions and comments) and keeps the top 20. If every source is down, it stops and sends an alert. If nothing is new, it exits quietly.
3. **Triage with Claude (Haiku).** It sorts each post by category, severity (S1 to S4), affected node or area, enterprise relevance and how well the problem is described. Failed API calls and broken JSON are flagged in the digest, never dropped.
4. **Offer a fix (Claude Sonnet).** For S1/S2 bugs it writes a likely cause, the files to check, fix steps, a test plan, a reply draft for the reporter, and one terminal command that starts **Claude Code** on a new branch in a local clone of n8n. The prompt tells Claude Code to write a failing test first and stop before pushing. Nothing is posted anywhere automatically.
5. **Digest.** You get one email with a "fix now" list, enterprise-relevant issues, everything else, the top pain areas and any source warnings.
6. **Error handling.** A second small workflow, *Radar – error alert*, emails you when a run fails, with a link to the failed execution.

`sample-digest-mock-data.html` shows what the email looks like. It uses real issue titles from 17 Dec with made-up triage results.

## Files

- `n8n-builder-pain-radar.json`: the main workflow (26 nodes plus 5 colour-coded notes)
- `n8n-radar-error-alert.json`: the error workflow
- `sample-digest-mock-data.html`: a preview of the digest

## Steps (about 20 minutes)

1. **Sign in** at app.n8n.cloud (the free trial is enough).
2. **Import the error workflow first.** Go to *Workflows → Create → ⋯ menu → Import from File* and pick `n8n-radar-error-alert.json`. Save it.
3. **Import the main workflow** the same way with `n8n-builder-pain-radar.json`. Save it.
4. **Anthropic key.** Open the **Claude: triage** node. Under Credential choose *Create new → Header Auth*. Set Name to `x-api-key` and Value to your Anthropic API key (console.anthropic.com → API keys). Name the credential "Anthropic API key". Open **Claude: fix plan** and pick the same credential.
5. **Gmail.** Open **Email the digest**. Create a *Gmail OAuth2* credential, which in n8n cloud is one "Sign in with Google" click. Do the same in the error workflow's **Email the alert** node and set your address there.
6. **Settings node.** Open **Settings** and replace `you@example.com` in `digestTo` with your address. You can also change the lookback (24 h), the number of posts (20) and the models here.
7. **Connect the error workflow.** In the main workflow go to *⋯ → Settings → Error workflow* and choose *Radar – error alert*. Save.
8. **Test.** Click **Test workflow**, which uses the "Test run" trigger. Green ticks appear on each node, and the email arrives within a minute or two.
   - On a quiet day with nothing new, set `lookbackHours` to 72 for the test.
   - Test runs don't save the "already reported" memory. Only scheduled runs do, so a second test run will show the same posts again. That's expected.
9. **Screenshot for the form.** After the test run, the green ticks and item counts show on every node. Press `Shift + 1` ("fit to view") and take the screenshot with `Cmd + Shift + 4`. The coloured notes (Listen, Guard, Triage, Offer a fix, Digest) tell the story without words. A second screenshot of the digest email is a nice extra.
10. **Optional:** switch the workflow to *Active* so it runs every morning.

## If something goes red

- **GitHub 403:** the GitHub rate limit was hit (60 calls an hour without a key). Wait an hour, or add a GitHub credential to the node.
- **Claude node 401:** the header name must be exactly `x-api-key`.
- **Claude node 400 "model":** change `triageModel` / `fixModel` in Settings to a model your account has.
- **Merge waits forever:** check that *Settings → Execution order* is `v1 (recommended)`.

## Talking points for the form or interview

- I built it as a PM would: listen → guard → triage → act → report, with human review before anything goes public.
- Reliability first: retries, partial-failure tolerance, an explicit "all sources down" stop, a quiet-day exit, a separate error workflow, and no post silently dropped.
- Enterprise lens: one flag for SSO, source control, environments, secrets and multi-instance topics, which is exactly this team's scope.
- What I'd add next: write the results to an n8n Data Table to track trends week over week, link duplicates to existing issues, and run evals on triage accuracy against labels the maintainers set later.
