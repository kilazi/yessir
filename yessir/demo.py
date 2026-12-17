"""`yessir demo`: the full loop on a made-up coffee roaster's inbox and its tiny online shop.

Nothing here talks to a model or the network. The doer is scripted (it applies the fix a real agent
would write, from demo_data/fixtures.json) so the demo runs in seconds on any machine; everything
around it (triage, worktrees, deploy, browser QA, reports, drafts, ledger) is the real code path.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from importlib import resources
from pathlib import Path

from . import config

MARK = ".yessir-demo"


def _data():
    return resources.files("yessir").joinpath("demo_data")


def _copy(src, dst: Path) -> None:
    dst.mkdir(parents=True, exist_ok=True)
    for f in src.iterdir():
        (dst / f.name).write_bytes(f.read_bytes())


def setup(root: Path) -> None:
    if root.exists():
        if not (root / MARK).exists():
            sys.exit(f"{root} exists and is not a yessir demo folder; pick another --dir")
        shutil.rmtree(root)
    root.mkdir(parents=True)
    (root / MARK).write_text("made by yessir demo; safe to delete\n")
    app = root / "app"
    _copy(_data().joinpath("app"), app)
    g = ["git", "-C", str(app), "-c", "user.name=demo", "-c", "user.email=demo@example.com"]
    subprocess.run(["git", "init", "-q", "-b", "main", str(app)], check=True)
    subprocess.run(g + ["add", "-A"], check=True)
    subprocess.run(g + ["commit", "-q", "-m", "coffee shop"], check=True)
    _copy(_data().joinpath("inbox"), root / "inbox")
    _copy(_data().joinpath("sent"), root / "sent")


def demo_config(root: Path) -> config.Config:
    py = sys.executable
    cfg = config.Config(home=root.resolve(), repo=(root / "app").resolve())
    cfg.inbox = "folder"
    cfg.doer_cmd = [py, "-m", "yessir.demo", "doer"]
    cfg.deploy_cmd = f'"{py}" -m yessir.demo deploy'
    cfg.lane_timeout = 300
    cfg.serve_port = int(os.environ.get("YESSIR_PORT", "8770"))
    os.environ["YESSIR_DEMO_ROOT"] = str(cfg.home)
    pkg_parent = str(Path(__file__).resolve().parent.parent)   # so lanes can run `-m yessir.demo` from a clone
    os.environ["PYTHONPATH"] = os.pathsep.join(x for x in (pkg_parent, os.environ.get("PYTHONPATH")) if x)
    os.environ["YESSIR_DEMO_PORT"] = str(cfg.serve_port)
    if shutil.which("espeak-ng"):
        cfg.tts_cmd = "espeak-ng -s 165 -w {out} {text}"
    elif shutil.which("say") and shutil.which("ffmpeg"):
        cfg.tts_cmd = "say -o {out}.aiff {text} && ffmpeg -loglevel error -y -i {out}.aiff {out}"
    return cfg


def run(root: Path, serve_after: bool = True, video: bool = False) -> None:
    from . import cli
    setup(root)
    cfg = demo_config(root)
    srv = cli.serve(cfg, open_browser=False, block=False)   # staging links must answer during QA
    t = time.time()
    cli.watch(cfg, once=True, video=video)
    print(f"\ndemo finished in {time.time() - t:.0f}s")
    cli.cmd_status(cfg, None)
    print("\nopen loops (yessir ledger):")
    from . import ledger
    from .store import Store
    for x in ledger.open_items(Store(cfg.state_dir)):
        print(f"  {x['kind']:8} {x.get('who', ''):12} {x.get('what', '')}")
    print(f"\nreply drafts: {cfg.drafts_dir}")
    if not serve_after:
        srv.shutdown()
        srv.server_close()
        return
    url = f"http://127.0.0.1:{cfg.serve_port}/reports/index.html"   # same server: staging links keep working
    print(f"\nboard: {url}  (ctrl-c to stop)")
    import webbrowser
    webbrowser.open(url)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        srv.shutdown()


# ---------------------------------------------------------------- the scripted stand-ins
def doer() -> None:
    """Reads the brief on stdin like a real agent would, applies the matching fixture, writes RESULT.json."""
    brief = sys.stdin.read()
    bucket = json.loads(brief[brief.rfind("```json") + 7: brief.rfind("```")])
    text = (bucket["bucket"] + " " + " ".join(r["ask"] for r in bucket["requests"])).lower()
    fixtures = json.loads(_data().joinpath("fixtures.json").read_text())
    best = max(fixtures, key=lambda f: sum(w in text for w in f["match"]))
    print(f"[demo doer] bucket: {bucket['bucket']}")
    if not any(w in text for w in best["match"]):
        result = {"summary": "The scripted demo doer has no fix for this one.", "changes": [], "test_steps": [],
                  "questions": ["What should happen here?"]}
    else:
        for e in best["edits"]:
            p = Path(e["file"])
            s = p.read_text()
            if e["old"] not in s:
                print(f"[demo doer] {p}: already changed")
                continue
            p.write_text(s.replace(e["old"], e["new"], 1))
            print(f"[demo doer] edited {p}")
            time.sleep(0.3)
        result = best["result"]
    Path(".yessir/RESULT.json").write_text(json.dumps(result, indent=1))
    print("[demo doer] wrote .yessir/RESULT.json")


def deploy() -> None:
    """Staging = a folder per bucket, served by the demo's local web server."""
    root = Path(os.environ["YESSIR_DEMO_ROOT"])
    slug = os.environ["YESSIR_BUCKET"]
    dst = root / "staging" / slug
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(os.environ["YESSIR_WORKTREE"], dst, ignore=shutil.ignore_patterns(".git", ".yessir"))
    print(f"copied to {dst}")
    print(f"STAGING_URL=http://127.0.0.1:{os.environ.get('YESSIR_DEMO_PORT', '8770')}/staging/{slug}/")


if __name__ == "__main__":
    {"doer": doer, "deploy": deploy}[sys.argv[1]]()
