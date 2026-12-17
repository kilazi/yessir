"""The promise ledger: every ask someone sent you and every promise you made, until it has evidence.

Kinds
  ask      someone asked for something (one per request, linked to its bucket)
  promise  you said you would do something (found in your sent mail, or added by hand)
Status
  open -> working -> done (with evidence: a report, a staging link) | dropped (said out loud, with why)
A promise is never closed by a draft: it closes when there is evidence the thing exists.
`yessir check` exits 1 while anything is open with no work behind it, so you can gate a cron or a
morning routine on "nothing promised is lying on the floor".
"""
from __future__ import annotations

import time
from dataclasses import asdict

from . import brain
from .store import Store


def track_ask(store: Store, m, ask: str, bucket: str) -> None:
    cur = store.ledger().get("ask:" + m.id)
    if cur and cur.get("status") in ("done", "dropped"):
        return
    store.ledger_put({"id": "ask:" + m.id, "kind": "ask", "who": m.from_name, "what": ask,
                      "bucket": bucket, "status": "open", "msg_id": m.id, "since": m.date})


def add_promises(cfg, store: Store, sent) -> int:
    data = {"messages": [{k: v for k, v in asdict(m).items() if k in ("id", "to", "subject", "body", "date")} for m in sent]}
    res = brain.ask(cfg, "promises", data)
    n = 0
    have = store.ledger()
    for i, p in enumerate(res.get("promises", [])):
        pid = f"promise:{p['msg_id']}:{i}"
        if pid in have:
            continue
        store.ledger_put({"id": pid, "kind": "promise", "who": p.get("to", ""), "what": p["what"],
                          "due": p.get("due", ""), "status": "open", "msg_id": p["msg_id"]})
        n += 1
    return n


def add_manual(store: Store, what: str, who: str = "", due: str = "") -> str:
    pid = f"promise:manual:{int(time.time())}"
    store.ledger_put({"id": pid, "kind": "promise", "who": who, "what": what, "due": due, "status": "open"})
    return pid


def set_status(store: Store, item_id: str, status: str, evidence: str = "", why: str = "") -> None:
    if status == "done" and not evidence:
        raise SystemExit("done needs evidence (a staging link, a report, a commit): --evidence ...")
    if status == "dropped" and not why:
        raise SystemExit("dropped needs a reason you would say to the person: --why ...")
    store.ledger_put({"id": item_id, "status": status, "evidence": evidence, "why": why})


def sync_bucket(store: Store, bucket) -> None:
    """Mirror a bucket's progress onto its asks."""
    status = {"working": "working", "deployed": "working", "qa": "working", "unverified": "working",
              "ready": "done", "drafted": "done", "failed": "open"}.get(bucket.status)
    if not status:
        return
    for r in bucket.requests:
        cur = store.ledger().get("ask:" + r["msg_id"], {})
        if cur.get("status") in ("done", "dropped") or cur.get("status") == status:
            continue
        ev = bucket.report or bucket.staging_url if status == "done" else ""
        store.ledger_put({"id": "ask:" + r["msg_id"], "status": status, "evidence": ev})


def open_items(store: Store) -> list[dict]:
    return [x for x in store.ledger().values() if x.get("status") in ("open", "working")]


def check(store: Store) -> list[dict]:
    """Items nobody is working on: open promises, open asks without a bucket or whose bucket failed."""
    buckets = store.buckets()
    def stuck(x):
        b = buckets.get(x.get("bucket", ""))
        return x.get("kind") == "promise" or b is None or b.status == "failed"
    return [x for x in store.ledger().values() if x.get("status") == "open" and stuck(x)]
