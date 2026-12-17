# How yessir works

The idea: the person who emails you requests should get an answer that says "done, here is the link",
and you should spend your time reviewing finished work instead of starting it. yessir starts the work
the moment the email lands, in the background, and stops one step short of anything outward: it
writes the reply, you send it.

## The loop

1. **Inbox.** `yessir watch` polls the inbox every `YESSIR_POLL_SECONDS`. Only senders in
   `YESSIR_WATCH_SENDERS` count (an address or a whole domain), so one client's mail can drive it
   while the rest of your inbox is ignored. IMAP is opened read-only: nothing is marked as read.
2. **Triage** (`prompts/triage.md`). New messages are split into real requests and noise, and
   requests about the same piece of work are grouped into a **bucket**. A request that matches a
   bucket still in the queue joins it. One email with two unrelated asks becomes two buckets.
3. **Ledger.** Every request is written to `state/ledger.jsonl` as an `ask`. Your sent mail is read
   too, and every commitment in it ("I'll send the checklist by Friday") becomes a `promise`
   (`prompts/promises.md`). Items close only with evidence: a report, a staging link, a commit.
4. **Doer lane** (`prompts/doer.md`). Each bucket gets a git worktree on its own branch
   (`yessir/<bucket>`) and a coding agent with a brief: the emails, your project facts, and the
   contract to write `.yessir/RESULT.json` (what changed, why, and test steps for a person).
   Up to `YESSIR_MAX_LANES` lanes run in parallel. yessir commits whatever the agent left
   uncommitted, so every attempt is a commit you can diff.
5. **Deploy hook.** `YESSIR_DEPLOY_CMD` runs in the worktree with `YESSIR_BUCKET`, `YESSIR_BRANCH`
   and `YESSIR_WORKTREE` set and prints the staging URL. Use your existing preview deploys
   (Vercel, Netlify, a docker compose per branch, an rsync to a folder) as they are.
6. **QA.** Every test step is opened on staging in Chromium at 1280x800 and 390x844. Its optional
   `click` is performed, its optional `check` (a JS expression) must be true, and both sizes are
   screenshotted. `YESSIR_QA_CMD` adds an independent QA agent (`prompts/qa.md`) that tries the
   steps itself and writes a verdict. A failed QA sends the doer back once with the findings.
7. **Report.** `reports/<bucket>/index.html`: the summary, the reply draft, numbered test steps with
   the link, what to expect, the QA result and screenshots, then what changed and why, the original
   asks, open questions and risks. `reports/index.html` is the board: every bucket and every open loop.
8. **Reply draft** (`prompts/reply.md` + your `rules/` and `facts/`). One draft per sender, saved in
   their thread. Guards refuse a draft with blanks (`[NAME]`, TBD), hard-wrapped paragraphs, a
   missing staging link, or a "done" that QA did not confirm; the report then shows why.
9. **Walkthrough** (optional, `--video` or `yessir video <bucket>`). A narrated screen recording of
   the test steps on staging, for changes that are easier to watch than to read.

![a bucket report from the demo](report.png)

## Headless or tmux lanes

`YESSIR_LANE_MODE=headless` runs `YESSIR_DOER_CMD` with the brief on stdin. It is simple and fits a
server. `YESSIR_LANE_MODE=tmux` starts `YESSIR_TMUX_DOER` as an interactive session named
`ys-<bucket>`, so you can `tmux attach -t ys-<bucket>` and watch it think. `yessir nudge <bucket>
"use the existing date helper"` types into the live session; text typed into a busy session is
queued and read when its current turn ends, so a nudge never interrupts work. The delivery code
handles the startup dialogs (trust this folder, update available) that otherwise swallow the brief.

## The files you edit

- `yessir/prompts/*.md`: triage, doer, qa, reply, promises, walkthrough. Change behaviour here first.
- `yessir/rules/drafting-rules.md`: how your replies must read. Add a rule the day a draft goes wrong.
- `yessir/facts/*.md`: what every agent must know about the client and the project. Each fact has a
  "Second check" line that says how to re-verify it, because stale facts make confident mistakes.

## Agents and billing

The brain, doer and QA commands are plain commands that read a prompt on stdin. Point them at the
coding-agent CLIs you already pay a flat subscription for (`claude -p`, `codex exec -`), and every
lane runs on that plan. Any other command works too: a script that calls an API, a local model.

## Safety

- No send path exists in the code; the smoke test fails if one is added.
- Doers only touch their worktree branch. Merging and production stay with you.
- IMAP is read-only except for appending drafts to the drafts folder.
- For stronger isolation, run the doer under a sandbox, for example
  `YESSIR_DOER_CMD="agent-cage -w . claude -p --dangerously-skip-permissions"` on macOS.
- `scripts/leakgate.py` checks the tree and git history for secrets and private terms in CI and on
  `git push`, so a fork you customise with client facts does not leak them.
