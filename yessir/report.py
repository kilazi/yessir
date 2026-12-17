"""HTML out: one report per bucket (what was done, where and what to test, screenshots, the reply draft)
and one board for everything (every lane's status plus the open loops in the ledger).

Static files with relative links: open them from disk, serve them with `yessir serve`, or rsync the
reports/ folder anywhere.
"""
from __future__ import annotations

import html
import json
import shutil
from pathlib import Path
from string import Template

from importlib import resources

from . import ledger, qa

E = lambda s: html.escape(str(s or ""), quote=True)
STATUS_LABEL = {"new": "queued", "working": "doer working", "deployed": "deploying", "qa": "in QA",
                "ready": "ready", "drafted": "ready, reply drafted", "unverified": "built, not verified",
                "failed": "needs you"}


def _tpl(name: str) -> Template:
    t = resources.files("yessir").joinpath("templates")
    return Template(t.joinpath(name).read_text().replace("/*STYLE*/", t.joinpath("style.css.inc").read_text()))


def _rel(cfg, where: str) -> str:
    """Show local draft paths relative to the yessir home, so a shared report does not carry your disk layout."""
    try:
        return str(Path(where).resolve().relative_to(Path(cfg.home).resolve()))
    except (ValueError, OSError):
        return where


def _pill(status: str) -> str:
    return f'<span class="pill s-{E(status)}">{E(STATUS_LABEL.get(status, status))}</span>'


def _qa_pill(c) -> str:
    if c is None or c.get("passed") is None:
        return '<span class="pill s-new">not checked</span>'
    return '<span class="pill s-ready">passed</span>' if c["passed"] else '<span class="pill s-failed">failed</span>'


def bucket_page(cfg, store, b) -> Path:
    out = Path(cfg.reports_dir) / b.slug
    out.mkdir(parents=True, exist_ok=True)
    lane = Path(cfg.lanes_dir) / b.slug
    if (lane / "shots").exists():
        shutil.copytree(lane / "shots", out / "shots", dirs_exist_ok=True)
    msgs = store.messages()
    res, q = b.result or {}, b.qa or {}
    checks = {c["step"]: c for c in q.get("checks", [])}

    asks = "".join(
        f'<li><b>{E(msgs[r["msg_id"]].from_name if r["msg_id"] in msgs else r.get("from", ""))}</b>'
        f'<span class="muted"> · {E(msgs[r["msg_id"]].subject if r["msg_id"] in msgs else "")}</span>'
        f'<div>{E(r["ask"])}</div></li>' for r in b.requests)

    changes = "".join(
        f'<li><div class="what">{E(c.get("what"))}</div>'
        f'<div class="why"><span class="tag">why</span>{E(c.get("why"))}</div>'
        + (f'<div class="files">{" ".join("<code>" + E(x) + "</code>" for x in c.get("files", []))}</div>' if c.get("files") else "")
        + "</li>" for c in res.get("changes", [])) or '<li class="muted">nothing reported yet</li>'

    steps = []
    for i, s in enumerate(res.get("test_steps", []), 1):
        c = checks.get(i)
        url = (c or {}).get("url") or qa.step_url(b.staging_url, s.get("where", "")) if b.staging_url else s.get("where", "")
        shots = "".join(
            f'<figure class="{k}"><img loading="lazy" src="shots/{E(v)}" alt="step {i} at {k} size"><figcaption>{k}</figcaption></figure>'
            for k, v in ((c or {}).get("shots") or {}).items())
        steps.append(
            f'<li class="step"><div class="step-head"><span class="num">{i}</span><div>'
            f'<div class="do">{E(s.get("what"))}</div>'
            f'<div class="expect"><span class="tag">expect</span>{E(s.get("expect"))}</div>'
            f'<div class="where"><a href="{E(url)}" target="_blank" rel="noopener">{E(url)}</a></div>'
            + (f'<div class="note{" soft" if c.get("passed") else ""}">{"seen while testing: " if c.get("passed") else ""}{E(c.get("note"))}</div>'
               if c and c.get("note") else "")
            + f'</div>{_qa_pill(c)}</div>'
            + (f'<div class="shots">{shots}</div>' if shots else "") + "</li>")

    drafts_f = lane / "drafts.json"
    drafts = json.loads(drafts_f.read_text()) if drafts_f.exists() else []
    draft_html = "".join(
        f'<div class="draft"><div class="draft-head">To {E(d["to"])} · '
        + (f'saved as a draft in their thread <span class="muted">({E(_rel(cfg, d["saved"]))})</span>' if d["saved"]
           else '<b class="bad">not saved: ' + E("; ".join(d["issues"])) + "</b>")
        + f'</div><pre>{E(d["body"])}</pre><button class="copy" data-copy="{E(d["body"])}">Copy</button></div>'
        for d in drafts) or '<p class="muted">The draft is written after QA.</p>'

    extra = ""
    if res.get("questions") or q.get("findings"):
        extra = '<section><h2>Needs a decision</h2><ul class="plain">' + "".join(
            f"<li>{E(x)}</li>" for x in list(res.get("questions", [])) + list(q.get("findings", []))) + "</ul></section>"
    if res.get("risks"):
        extra += '<section><h2>Risks</h2><ul class="plain">' + "".join(f"<li>{E(x)}</li>" for x in res["risks"]) + "</ul></section>"
    video = ""
    if b.video and Path(b.video).exists():
        shutil.copy(b.video, out / "walkthrough.mp4")
        video = '<section><h2>Walkthrough</h2><video controls preload="metadata" src="walkthrough.mp4"></video></section>'
    log_f = lane / "lane.log"
    log_tail = log_f.read_text()[-4000:] if log_f.exists() else ""

    page = _tpl("bucket.html").substitute(
        title=E(b.title), summary=E(b.summary), pill=_pill(b.status), slug=E(b.slug),
        staging=(f'<a class="btn" href="{E(b.staging_url)}" target="_blank" rel="noopener">Open staging</a>' if b.staging_url else ""),
        meta=E(" · ".join(x for x in [f"branch {b.branch}" if b.branch else "", f"commit {res.get('commit')}" if res.get("commit") else "",
                                       f"attempt {b.attempts}" if b.attempts else "", f"updated {b.updated}"] if x)),
        error=(f'<div class="error">{E(b.error)}</div>' if b.error else ""),
        result_summary=E(res.get("summary", "")), asks=asks, changes=changes,
        steps="".join(steps) or '<li class="muted">no test steps yet</li>',
        drafts=draft_html, extra=extra, video=video, log=E(log_tail),
        diffstat=E(res.get("diffstat", "")))
    (out / "index.html").write_text(page)
    return out / "index.html"


def board(cfg, store) -> Path:
    out = Path(cfg.reports_dir)
    out.mkdir(parents=True, exist_ok=True)
    bs = sorted(store.buckets().values(), key=lambda b: b.updated, reverse=True)
    counts = {}
    for b in bs:
        counts[b.status] = counts.get(b.status, 0) + 1
    stats = "".join(f'<div class="stat"><b>{n}</b>{E(STATUS_LABEL.get(s, s))}</div>' for s, n in counts.items())
    cards = "".join(
        f'<a class="card" href="{E(b.slug)}/index.html"><div class="card-top">{_pill(b.status)}'
        f'<span class="muted">{len(b.requests)} ask{"s" if len(b.requests) != 1 else ""}</span></div>'
        f'<h3>{E(b.title)}</h3><p>{E(b.summary)}</p>'
        f'<div class="card-foot">{E(", ".join(sorted({r.get("from", "") for r in b.requests if r.get("from")})))}'
        + (f' · <span class="link">staging</span>' if b.staging_url else "") + "</div></a>" for b in bs) \
        or '<p class="muted">No buckets yet. New mail shows up here.</p>'
    items = ledger.open_items(store)
    stuck = {x["id"] for x in ledger.check(store)}
    loops = "".join(
        f'<li class="{"stuck" if x["id"] in stuck else ""}"><span class="kind">{E(x.get("kind"))}</span>'
        f'<span class="who">{E(x.get("who"))}</span><span class="what">{E(x.get("what"))}</span>'
        f'<span class="muted">{E(x.get("due") or x.get("bucket") or "")}</span>'
        f'<span class="st">{"nobody on it" if x["id"] in stuck else E(x.get("status"))}</span></li>' for x in items) \
        or '<li class="muted">Nothing open. Every ask and promise has evidence behind it.</li>'
    (out / "index.html").write_text(_tpl("board.html").substitute(stats=stats, cards=cards, loops=loops,
                                                                  n_open=len(items), n_stuck=len(stuck)))
    return out / "index.html"

