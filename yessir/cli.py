"""yessir: a proactive mailbox. It reads the request, does the work, and hands you a tested report and a
reply draft, so your answer is "yes sir, done".

  yessir demo                 the whole loop on a made-up inbox and app, then opens the board
  yessir init                 editable prompts, rules and facts in ./yessir, plus .env
  yessir watch [--once]       the maestro: poll the inbox, bucket, run lanes, report, draft
  yessir status               every bucket and its state
  yessir run <bucket>         (re)run one bucket's lane
  yessir nudge <bucket> TEXT  steer a lane: noted in its STEER.md, typed into its tmux session if live
  yessir video <bucket>       narrated walkthrough of a finished bucket
  yessir ledger [add|done|drop|list]   asks and promises until they have evidence
  yessir check                exit 1 while something open has nobody on it
  yessir serve                serve the board and reports on http://127.0.0.1:$YESSIR_PORT
"""
from __future__ import annotations

import argparse
import functools
import http.server
import os
import sys
import threading
import time
import webbrowser
from importlib import resources
from pathlib import Path

from . import config, ledger, report, tmux, triage
from .adapters import get_inbox
from .store import Store


def _store(cfg) -> Store:
    return Store(cfg.state_dir)


def cmd_init(cfg, a) -> None:
    pkg = resources.files("yessir")
    for sub in ("prompts", "rules", "facts"):
        dst = cfg.home / sub
        dst.mkdir(parents=True, exist_ok=True)
        for f in pkg.joinpath(sub).iterdir():
            if f.name.endswith(".md") and not (dst / f.name).exists():
                (dst / f.name).write_text(f.read_text())
    env = Path.cwd() / ".env"
    if not env.exists():
        env.write_text(pkg.joinpath("env.example").read_text())
        print(f"wrote {env}  (fill in the inbox, repo and agent commands)")
    print(f"prompts, rules and facts are in {cfg.home}: edit them, they win over the built-in ones")


def watch(cfg, once: bool = False, video: bool = False) -> None:
    store, inbox = _store(cfg), get_inbox(cfg)
    running: dict[str, threading.Thread] = {}
    from . import lanes
    while True:
        try:
            new = triage.pull(cfg, store, inbox)
            if new:
                for b in triage.bucketize(cfg, store, new):
                    print(f"bucket {b.slug}: {len(b.requests)} ask(s)  {b.title}")
        except Exception as e:  # a flaky inbox or brain must not stop the lanes already running
            if once:
                raise
            print(f"poll failed, retrying next round: {type(e).__name__}: {e}")
        report.board(cfg, store)
        for slug in [s for s, t in running.items() if not t.is_alive()]:
            b = store.buckets()[slug]
            print(f"lane {slug}: {b.status}  {b.report}")
            running.pop(slug)
        for b in sorted(store.buckets().values(), key=lambda b: b.created):
            if b.status == "new" and b.slug not in running and len(running) < cfg.max_lanes:
                t = threading.Thread(target=lanes.run_bucket, args=(cfg, store, b.slug, inbox, video), daemon=True)
                t.start()
                running[b.slug] = t
                print(f"lane {b.slug}: started")
        if once and not running and not any(b.status == "new" for b in store.buckets().values()):
            break
        time.sleep(2 if once else cfg.poll_seconds)
    print(f"board: {cfg.reports_dir / 'index.html'}")


def cmd_status(cfg, a) -> None:
    bs = _store(cfg).buckets()
    if not bs:
        print("no buckets yet")
    for b in sorted(bs.values(), key=lambda b: b.created):
        print(f"{b.status:9} {b.slug:40} {len(b.requests)} ask(s)  {b.staging_url}")
        if b.error:
            print(f"          error: {b.error}")


def cmd_run(cfg, a) -> None:
    from . import lanes
    store = _store(cfg)
    if a.bucket not in store.buckets():
        sys.exit(f"no bucket {a.bucket!r}; see `yessir status`")
    store.update_bucket(a.bucket, status="new")
    lanes.run_bucket(cfg, store, a.bucket, get_inbox(cfg), video=a.video)
    cmd_status(cfg, a)


def cmd_nudge(cfg, a) -> None:
    lane = cfg.lanes_dir / a.bucket
    lane.mkdir(parents=True, exist_ok=True)
    with (lane / "STEER.md").open("a") as f:
        f.write(f"- {time.strftime('%Y-%m-%d %H:%M')}: {a.text}\n")
    s = "ys-" + a.bucket[:30]
    if tmux.alive(s):
        print("delivered to the live session" if tmux.send(s, "Steering note: " + a.text) else "typed, delivery not confirmed")
    else:
        print("noted in STEER.md; the lane reads it on its next attempt")


def cmd_video(cfg, a) -> None:
    from . import walkthrough
    store = _store(cfg)
    b = store.buckets()[a.bucket]
    v = walkthrough.make(cfg, b, cfg.lanes_dir / b.slug)
    if not v:
        sys.exit("no video: needs ffmpeg, yessir[shots], a staging URL and test steps")
    b = store.update_bucket(b.slug, video=str(v))
    report.bucket_page(cfg, store, b)
    print(v)


def cmd_ledger(cfg, a) -> None:
    store = _store(cfg)
    if a.action == "add":
        print(ledger.add_manual(store, a.text, who=a.who or "", due=a.due or ""))
    elif a.action in ("done", "drop"):
        ledger.set_status(store, a.text, "done" if a.action == "done" else "dropped", a.evidence or "", a.why or "")
    else:
        for x in sorted(store.ledger().values(), key=lambda x: x.get("at", "")):
            if a.all or x.get("status") in ("open", "working"):
                print(f"{x.get('status', ''):8} {x.get('kind', ''):8} {x['id']:28} {x.get('who', '')[:18]:18} {x.get('what', '')[:70]}")
    report.board(cfg, store)


def cmd_check(cfg, a) -> None:
    stuck = ledger.check(_store(cfg))
    for x in stuck:
        print(f"NOBODY ON IT  {x['kind']:8} {x.get('who', '')}: {x.get('what', '')}")
    sys.exit(1 if stuck else 0)


def serve(cfg, open_browser=True, block=True):
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    handler = functools.partial(Quiet, directory=str(cfg.home))
    for port in range(cfg.serve_port, cfg.serve_port + 30):     # the next free port if this one is taken
        try:
            srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
            break
        except OSError:
            continue
    else:
        sys.exit(f"no free port from {cfg.serve_port}")
    cfg.serve_port = port
    if "YESSIR_DEMO_PORT" in os.environ:
        os.environ["YESSIR_DEMO_PORT"] = str(port)
    url = f"http://127.0.0.1:{cfg.serve_port}/reports/index.html"
    if block:
        print(f"board: {url}  (ctrl-c to stop)")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    if block:
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
    else:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="yessir", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--home", help="state, prompts and reports folder (default ./yessir or $YESSIR_HOME)")
    sp = ap.add_subparsers(dest="cmd")
    d = sp.add_parser("demo"); d.add_argument("--dir", default="yessir-demo"); d.add_argument("--no-serve", action="store_true")
    d.add_argument("--video", action="store_true")
    sp.add_parser("init")
    w = sp.add_parser("watch"); w.add_argument("--once", action="store_true"); w.add_argument("--video", action="store_true")
    sp.add_parser("status")
    r = sp.add_parser("run"); r.add_argument("bucket"); r.add_argument("--video", action="store_true")
    n = sp.add_parser("nudge"); n.add_argument("bucket"); n.add_argument("text")
    v = sp.add_parser("video"); v.add_argument("bucket")
    l = sp.add_parser("ledger"); l.add_argument("action", nargs="?", default="list", choices=["list", "add", "done", "drop"])
    l.add_argument("text", nargs="?", default=""); l.add_argument("--who"); l.add_argument("--due")
    l.add_argument("--evidence"); l.add_argument("--why"); l.add_argument("--all", action="store_true")
    sp.add_parser("check")
    sp.add_parser("serve")
    sp.add_parser("board")
    a = ap.parse_args(argv)
    if a.cmd == "demo":
        from . import demo
        demo.run(Path(a.dir), serve_after=not a.no_serve, video=a.video)
        return
    cfg = config.from_env(a.home)
    if a.cmd is None:
        ap.print_help(); return
    {"init": cmd_init, "status": cmd_status, "run": cmd_run, "nudge": cmd_nudge, "video": cmd_video,
     "ledger": cmd_ledger, "check": cmd_check,
     "watch": lambda c, a: watch(c, once=a.once, video=a.video),
     "serve": lambda c, a: serve(c),
     "board": lambda c, a: print(report.board(c, _store(c))),
     }[a.cmd](cfg, a)


if __name__ == "__main__":
    main()
