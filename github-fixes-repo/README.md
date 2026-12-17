# n8n-radar-fixes (keep this repo PRIVATE)

Holds one GitHub Action, `.github/workflows/claude-fix.yml`. The n8n radar starts it when you approve a fix.

- It checks out a fresh copy of n8n-io/n8n, lets Claude Code write a failing test and a fix, and runs the tests.
- The result is a `fix.patch` and `claude-summary.md`, attached to the run as an artifact. Nothing is pushed anywhere.
- If a patch is good, you decide yourself whether to open a PR to n8n (step 2 of the human-in-the-loop).

Secrets: add `ANTHROPIC_API_KEY` under Settings → Secrets and variables → Actions.
