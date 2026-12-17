"""Reply drafts: one per sender per bucket, saved in their thread, never sent.

Guards (a draft that fails one is not saved; the report says why):
- no blanks: [NAME], TBD, {{x}}, <placeholder>, XXX. A draft is either ready to send or it does not exist;
- no hard-wrapped paragraphs (each paragraph is one line in the source);
- it must contain the staging link when there is one, so the reader can try it from the email;
- it may not claim "done"/"fixed" when QA did not pass.
"""
from __future__ import annotations

import re

from . import brain

BLANKS = re.compile(r"\[[A-Z][A-Z _/-]{1,30}\]|\bTBD\b|\bTODO\b|\{\{.*?\}\}|<[a-z _-]{3,30}>|\bXXX\b|lorem ipsum", re.I)
DONE_CLAIM = re.compile(r"\b(done|fixed|resolved|all set)\b", re.I)


def problems(body: str, staging_url: str, qa_passed: bool) -> list[str]:
    out = []
    m = BLANKS.search(body)
    if m:
        out.append(f"has a blank to fill: {m.group(0)!r}")
    for p in re.split(r"\n\s*\n", body):
        ls = p.split("\n")
        wrapped = [l for i, l in enumerate(ls[:-1]) if 55 <= len(l) <= 80
                   and not re.search(r"[.:;!?),]$", l.strip()) and not re.match(r"\s*([-*]|\d+[.)])\s", ls[i + 1])]
        if len(wrapped) >= 2:
            out.append("a paragraph is hard-wrapped; keep each paragraph on one line")
            break
    if staging_url and staging_url not in body:
        out.append("the staging link is missing")
    if not qa_passed and DONE_CLAIM.search(body) and not re.search(r"not (yet )?(done|fixed)|still", body, re.I):
        out.append("claims done/fixed but QA did not pass")
    return out


def make(cfg, store, inbox, bucket) -> list[dict]:
    msgs = store.messages()
    by_sender: dict[str, list] = {}
    for r in bucket.requests:
        m = msgs.get(r["msg_id"])
        if m:
            by_sender.setdefault(m.from_addr, []).append(m)
    res = bucket.result or {}
    out = []
    for addr, ms in by_sender.items():
        last = ms[-1]
        data = {
            "to_name": last.from_name, "subject": last.subject,
            "their_messages": [{"subject": m.subject, "body": m.body} for m in ms],
            "changes": res.get("changes", []), "test_steps": res.get("test_steps", []),
            "questions": res.get("questions", []), "staging_url": bucket.staging_url,
            "qa_passed": bool(bucket.qa.get("passed")), "qa_findings": bucket.qa.get("findings", []),
        }
        r = brain.ask(cfg, "reply", data, extra=brain.context_files(cfg))
        body = r.get("body", "").strip()
        issues = problems(body, bucket.staging_url, data["qa_passed"])
        if issues:
            out.append({"to": last.from_name, "saved": "", "issues": issues, "body": body})
            continue
        where = inbox.save_draft(last, r.get("subject") or last.subject, body)
        out.append({"to": last.from_name, "saved": where, "issues": [], "body": body})
    return out
