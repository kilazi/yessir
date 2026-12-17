# yessir
A proactive mailbox for developers: it reads a request email, does the work on a branch, tests it on staging and leaves you a report plus a reply draft, so your answer is "yes sir, done."

![the demo board and a bucket report](docs/demo.gif)

```
pipx install git+https://github.com/kilazi/yessir
yessir demo
```
The demo runs the whole loop in well under a minute on a made-up coffee roaster's inbox and its tiny online shop: no keys, no network. Then it opens the board on http://127.0.0.1:8770. Full-size: [board](docs/board.png) · [bucket report](docs/report.png) · [report on a phone](docs/report-phone.png).

## How it works
```mermaid
flowchart LR
  IN["Inbox<br/>Gmail, IMAP, folder"] --> TR["Triage<br/>similar asks share a bucket"]
  SENT["Your sent mail"] --> LG[("Ledger<br/>asks + promises")]
  TR --> LG
  TR --> DO["Doer lane per bucket<br/>git worktree + Claude Code or Codex"]
  DO --> DEP["Deploy hook<br/>staging URL"]
  DEP --> QA["QA<br/>real browser, laptop + phone"]
  QA -- "failed: one retry with findings" --> DO
  QA --> REP["HTML report<br/>what, why, where to test, screenshots"]
  REP --> DR["Reply draft<br/>in the sender's thread"]
  REP -.-> VID["Narrated walkthrough video"]
  DR --> LG
```
- Three emails about the same broken button become one bucket, one branch, one report.
- Lanes run your coding agent on its own subscription CLI (`claude -p`, `codex exec`), headless or in tmux sessions you can attach to and steer with `yessir nudge`.
- Done means tested: each test step is opened on staging at laptop and phone size, checked and screenshotted.
- It has no send button. Drafts land in the sender's thread; you read them and press send.
- The ledger tracks every ask, and every "I'll send it by Friday" in your sent mail, until there is evidence. `yessir check` fails while something has nobody on it.

## Your own inbox
```
yessir init      # .env + editable prompts/, rules/ and facts/ in ./yessir
yessir watch     # poll, bucket, run lanes, report, draft
```
Set `YESSIR_INBOX=imap` with a Gmail app password, `YESSIR_REPO`, `YESSIR_DEPLOY_CMD` (prints your staging URL) and the agent commands in `.env`. Browser checks, screenshots and videos need the `shots` extra:
```
pipx install --force 'yessir[shots] @ git+https://github.com/kilazi/yessir'
"$(pipx environment --value PIPX_LOCAL_VENVS)/yessir/bin/python" -m playwright install chromium
```

Details: [how it works](docs/how-it-works.md) · [running it on a server](docs/server.md)

Apache-2.0. Reusing it? Keep the NOTICE: credit kilazi/yessir.
