"""Inbox -> buckets. New mail is read, every ask lands in the ledger, and similar asks share one bucket,
so three emails about the same broken button become one piece of work, one report and one reply."""
from __future__ import annotations

from dataclasses import asdict

from . import brain, ledger
from .adapters import get_inbox
from .store import Bucket, Store, slugify


def pull(cfg, store: Store, inbox=None) -> list:
    inbox = inbox or get_inbox(cfg)
    msgs, cur = inbox.fetch(store.cursor("inbox"))
    new = store.add_messages(msgs)
    store.set_cursor("inbox", cur)
    try:
        sent, scur = inbox.fetch_sent(store.cursor("sent"))
        store.add_messages(sent)
        store.set_cursor("sent", scur)
        if sent:
            ledger.add_promises(cfg, store, sent)
    except NotImplementedError:
        pass
    return new


def bucketize(cfg, store: Store, msgs) -> list[Bucket]:
    if not msgs:
        return []
    open_b = [b for b in store.buckets().values() if b.status == "new"]
    data = {
        "messages": [{k: v for k, v in asdict(m).items() if k in ("id", "from_name", "from_addr", "subject", "body", "date")}
                     for m in msgs],
        "open_buckets": [{"slug": b.slug, "title": b.title, "summary": b.summary,
                          "requests": list(b.requests)} for b in open_b],
    }
    res = brain.ask(cfg, "triage", data)
    by_id = {m.id: m for m in msgs}
    existing = store.buckets()
    touched = []
    for nb in res.get("buckets", []):
        reqs = [dict(r, **{"from": by_id[r["msg_id"]].from_name}) if r["msg_id"] in by_id else r
                for r in nb.get("requests", [])]
        slug = nb.get("existing") or ""
        if slug and slug in existing:
            b = existing[slug]
            have = {r["msg_id"] for r in b.requests}
            b.requests += [r for r in reqs if r["msg_id"] not in have]
        else:
            base = slugify(nb.get("slug") or nb["title"])
            slug, i = base, 2
            while slug in existing:
                slug, i = f"{base}-{i}", i + 1
            b = Bucket(slug=slug, title=nb["title"], summary=nb.get("summary", ""), requests=reqs)
        store.put_bucket(b)
        existing[b.slug] = b
        touched.append(b)
        for r in reqs:
            if r["msg_id"] in by_id:
                ledger.track_ask(store, by_id[r["msg_id"]], r["ask"], b.slug)
    for ig in res.get("ignored", []):
        m = by_id.get(ig["msg_id"])
        if m:
            store.ledger_put({"id": "ask:" + m.id, "kind": "ignored", "who": m.from_name, "what": m.subject,
                              "why": ig.get("why", ""), "status": "ignored", "msg_id": m.id})
    return touched
