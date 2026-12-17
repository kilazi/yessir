"""Doer lanes: one bucket = one git worktree = one coding-agent session, from brief to reply draft.

    brief -> doer -> commit -> deploy to staging -> QA (browser + optional QA agent)
          -> one retry with the QA findings if it failed -> report -> reply draft(s) -> ledger
"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import time
import traceback
from pathlib import Path

from . import brain, drafts, ledger, qa, report, tmux
from .store import Store

MAX_ATTEMPTS = 2


def git(repo, *a, check=True) -> str:
    r = subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError(f"git {' '.join(a)}: {r.stderr.strip()[-300:]}")
    return r.stdout.strip()


def worktree(cfg, slug: str) -> tuple[Path, str]:
    if not cfg.repo:
        raise RuntimeError("set YESSIR_REPO to the git repo the doers should work on")
    wt = Path(cfg.lanes_dir) / slug / "wt"
    branch = f"yessir/{slug}"
    if not wt.exists():
        wt.parent.mkdir(parents=True, exist_ok=True)
        git(cfg.repo, "worktree", "add", "-B", branch, str(wt), cfg.base_branch)
    common = Path(git(wt, "rev-parse", "--git-common-dir"))
    common = common if common.is_absolute() else (wt / common).resolve()
    excl = common / "info" / "exclude"
    excl.parent.mkdir(parents=True, exist_ok=True)
    if ".yessir/" not in (excl.read_text() if excl.exists() else ""):
        with excl.open("a") as f:
            f.write("\n.yessir/\n")
    (wt / ".yessir").mkdir(exist_ok=True)
    return wt, branch


def write_brief(cfg, store: Store, bucket, wt: Path, findings: list[str]) -> Path:
    msgs = store.messages()
    lane = Path(cfg.lanes_dir) / bucket.slug
    steer = lane / "STEER.md"
    data = {
        "bucket": bucket.title, "summary": bucket.summary, "branch": bucket.branch or f"yessir/{bucket.slug}",
        "requests": [{"from": msgs[r["msg_id"]].from_name if r["msg_id"] in msgs else r.get("from", ""),
                      "ask": r["ask"],
                      "email": {"subject": msgs[r["msg_id"]].subject, "body": msgs[r["msg_id"]].body}
                      if r["msg_id"] in msgs else {}} for r in bucket.requests],
        "write_result_to": ".yessir/RESULT.json",
        "previous_attempt_failed_qa": findings,
        "steering_notes": steer.read_text() if steer.exists() else "",
    }
    text = brain.prompt_text(cfg, "doer")
    facts = brain.context_files(cfg)
    if facts:
        text += "\n\n# Project facts and rules\n\n" + facts
    text += "\n\n# This bucket\n\n```json\n" + json.dumps(data, indent=1, ensure_ascii=False) + "\n```\n"
    p = wt / ".yessir" / "BRIEF.md"
    p.write_text(text)
    (lane / "BRIEF.md").write_text(text)
    return p


def run_doer(cfg, bucket, wt: Path, brief: Path, log: Path) -> None:
    result = wt / ".yessir" / "RESULT.json"
    result.unlink(missing_ok=True)
    if cfg.lane_mode == "tmux":
        session = "ys-" + bucket.slug[:30]
        ok = tmux.spawn(session, str(wt), cfg.tmux_doer,
                        "Read .yessir/BRIEF.md and do exactly what it says. When finished, write .yessir/RESULT.json as described there.")
        with log.open("a") as f:
            f.write(f"lane {session}: {'started' if ok else 'DELIVERY NOT CONFIRMED'}; watch: {tmux.attach_hint(session)}\n")
        end = time.time() + cfg.lane_timeout
        while time.time() < end and not result.exists():
            if not tmux.alive(session):
                break
            time.sleep(10)
        with log.open("a") as f:
            f.write(tmux.pane(session) if tmux.alive(session) else "(session gone)\n")
        return
    if not cfg.doer_cmd:
        raise RuntimeError("set YESSIR_DOER_CMD (e.g. \"claude -p --dangerously-skip-permissions\") or YESSIR_LANE_MODE=tmux")
    with log.open("a") as f:
        f.write(f"\n=== doer {time.strftime('%H:%M:%S')}: {' '.join(map(shlex.quote, cfg.doer_cmd))}\n")
        f.flush()
        subprocess.run(cfg.doer_cmd, input=brief.read_text(), cwd=wt, stdout=f, stderr=subprocess.STDOUT,
                       text=True, timeout=cfg.lane_timeout)


def commit(wt: Path, title: str) -> str:
    if git(wt, "status", "--porcelain"):
        git(wt, "add", "-A")
        git(wt, "-c", "user.name=yessir", "-c", "user.email=yessir@users.noreply.github.com",
            "commit", "-q", "-m", f"yessir: {title}")
    return git(wt, "log", "-1", "--format=%h")


def deploy(cfg, bucket, wt: Path, log: Path) -> str:
    if not cfg.deploy_cmd:
        return ""
    env = {**os.environ, "YESSIR_BUCKET": bucket.slug, "YESSIR_BRANCH": bucket.branch,
           "YESSIR_WORKTREE": str(wt)}
    r = subprocess.run(cfg.deploy_cmd, shell=True, cwd=wt, env=env, capture_output=True, text=True, timeout=1800)
    with log.open("a") as f:
        f.write(f"\n=== deploy rc={r.returncode}\n{r.stdout}{r.stderr}")
    if r.returncode:
        raise RuntimeError(f"deploy failed (rc {r.returncode}), see deploy output in the lane log")
    m = re.findall(r"STAGING_URL=(\S+)", r.stdout)
    lines = [l.strip() for l in r.stdout.splitlines() if l.strip()]
    return m[-1] if m else (lines[-1] if lines and lines[-1].startswith("http") else "")


def run_bucket(cfg, store: Store, slug: str, inbox, video: bool = False) -> None:
    lane = Path(cfg.lanes_dir) / slug
    lane.mkdir(parents=True, exist_ok=True)
    log = lane / "lane.log"
    b = store.buckets()[slug]
    try:
        wt, branch = worktree(cfg, slug)
        b = store.update_bucket(slug, status="working", branch=branch, worktree=str(wt), error="")
        ledger.sync_bucket(store, b)
        report.board(cfg, store)
        findings: list[str] = []
        for attempt in range(1, MAX_ATTEMPTS + 1):
            b = store.update_bucket(slug, attempts=attempt, status="working")
            report.board(cfg, store)
            brief = write_brief(cfg, store, b, wt, findings)
            run_doer(cfg, b, wt, brief, log)
            rp = wt / ".yessir" / "RESULT.json"
            if not rp.exists():
                raise RuntimeError("the doer finished without writing .yessir/RESULT.json")
            result = json.loads(rp.read_text())
            result["commit"] = commit(wt, b.title)
            result["diffstat"] = git(wt, "diff", "--stat", f"{cfg.base_branch}...HEAD", check=False)
            b = store.update_bucket(slug, result=result, status="deployed")
            url = deploy(cfg, b, wt, log)
            b = store.update_bucket(slug, staging_url=url, status="qa")
            report.board(cfg, store)
            res = qa.run(cfg, wt, b, lane)
            b = store.update_bucket(slug, qa=res)
            if res["passed"] or not res["retry"]:
                break
            findings = res["findings"]
        q = b.qa
        if q.get("passed"):
            status = "ready"
        elif q.get("retry") or not b.result.get("test_steps"):
            status = "failed"          # QA found a real problem, or there was nothing to test
        else:
            status = "unverified"      # built and deployed, but no browser or QA agent looked at it
        b = store.update_bucket(slug, status=status)
        if video:
            from . import walkthrough
            v = walkthrough.make(cfg, b, lane)
            b = store.update_bucket(slug, video=str(v) if v else "")
        b = store.update_bucket(slug, report=str(report.bucket_page(cfg, store, b)))
        made = drafts.make(cfg, store, inbox, b)
        (lane / "drafts.json").write_text(json.dumps(made, indent=1, ensure_ascii=False))
        saved = [d["saved"] for d in made if d["saved"]]
        b = store.update_bucket(slug, draft="; ".join(saved), status="drafted" if saved and status == "ready" else status)
        b = store.update_bucket(slug, report=str(report.bucket_page(cfg, store, b)))
    except Exception as e:
        with log.open("a") as f:
            f.write(traceback.format_exc())
        b = store.update_bucket(slug, status="failed", error=f"{type(e).__name__}: {e}")
        report.bucket_page(cfg, store, b)
    finally:
        ledger.sync_bucket(store, store.buckets()[slug])
        report.board(cfg, store)
