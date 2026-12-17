"""The brain: every judgement call (triage, promises, reply drafts) is a markdown prompt plus JSON input,
sent to whatever command you configure. Default is your coding-agent CLI on its subscription:

    YESSIR_BRAIN_CMD="claude -p"            # or: "codex exec -"  /  any command that reads stdin

No command configured = the offline brain: small heuristics, good enough for the demo and tests.
Prompts live in <home>/prompts/*.md after `yessir init`; edit them freely.
"""
from __future__ import annotations

import json
import re
import subprocess
import time
from importlib import resources
from pathlib import Path


def prompt_text(cfg, name: str) -> str:
    local = Path(cfg.prompts_dir) / f"{name}.md"
    if local.exists():
        return local.read_text()
    return resources.files("yessir").joinpath(f"prompts/{name}.md").read_text()


def context_files(cfg) -> str:
    """Drafting rules and client facts the brain must respect, from <home>/rules and <home>/facts."""
    parts = []
    for d in (Path(cfg.rules_dir), Path(cfg.facts_dir)):
        for p in sorted(d.glob("*.md")) if d.exists() else []:
            if not p.name.endswith(".example.md"):
                parts.append(f"## {d.name}/{p.name}\n\n{p.read_text()}")
    return "\n\n".join(parts)


def extract_json(text: str):
    m = re.search(r"```(?:json)?\s*(\{.*?\}|\[.*?\])\s*```", text, re.S)
    raw = m.group(1) if m else text[text.find("{"): text.rfind("}") + 1]
    return json.loads(raw)


def ask(cfg, name: str, data: dict, want_json: bool = True, extra: str = ""):
    if not cfg.brain_cmd:
        return OFFLINE[name](data)
    full = prompt_text(cfg, name) + ("\n\n" + extra if extra else "") + \
        "\n\n# Input\n\n```json\n" + json.dumps(data, indent=1, ensure_ascii=False) + "\n```\n"
    err = ""
    for attempt in range(3):   # agent CLIs update themselves in place; a missing binary for a second is normal
        if attempt:
            time.sleep(10 * attempt)
        try:
            r = subprocess.run(cfg.brain_cmd, input=full, capture_output=True, text=True, timeout=900)
        except (FileNotFoundError, subprocess.TimeoutExpired) as e:
            err = f"{type(e).__name__}: {e}"
            continue
        if r.returncode:
            err = f"exit {r.returncode}: {r.stderr[-500:]}"
            continue
        try:
            return extract_json(r.stdout) if want_json else r.stdout.strip()
        except ValueError as e:
            err = f"no JSON in the answer ({e}): {r.stdout[-300:]}"
    raise RuntimeError(f"brain command failed 3 times, last: {err}")


# ---------------------------------------------------------------- offline brain
STOP = set("""a an the and or but to of in on for with at by from is are was were be been it this that
these those i you we they he she my your our their me us them can could would should will please hi hello
thanks thank regards just also any some do does did have has had not no yes so if as about when what how
there here re fw fwd its it's im i'm get got one all more very really need want""".split())

REQUEST = re.compile(r"\?|\b(can|could|would|please|fix|add|broken|bug|doesn'?t|does not|isn'?t|not working|"
                     r"cuts? off|change|update|remove|missing|wrong|error|issue|need)\b", re.I)
NOT_A_REQUEST = re.compile(r"unsubscribe|newsletter|no-?reply|do not reply|out of office|automatic reply", re.I)


SAME = {"iphone": "phone", "android": "phone", "mobile": "phone", "cell": "phone", "tap": "click", "press": "click",
        "picture": "photo", "image": "photo", "pic": "photo"}


def strip_signoff(body: str) -> str:
    """Drop the closing lines ("Thanks,\nDana"): shared sign-offs make unrelated mail look alike."""
    lines = body.strip().splitlines()
    while lines and (len(lines[-1].split()) <= 3 or re.match(r"^(thanks|thank you|best|cheers|regards)\b", lines[-1], re.I)):
        lines.pop()
    return "\n".join(lines) or body


def tokens(s: str) -> set[str]:
    words = re.findall(r"[a-z][a-z0-9']+", s.lower())
    out = set()
    for w in words:
        if w in STOP or len(w) <= 2:
            continue
        w = w.rstrip("s") if len(w) > 4 else w
        out.add(SAME.get(w, w))
    return out


def _vectors(texts: list[str]) -> list[dict]:
    """tf-idf over this batch plus the open buckets: words every message shares ("shop") count
    little, words only two messages share ("button") count a lot."""
    import math
    toks = [tokens(t) for t in texts]
    df: dict[str, int] = {}
    for t in toks:
        for w in t:
            df[w] = df.get(w, 0) + 1
    n = len(toks)
    out = []
    for t in toks:
        v = {w: math.log((1 + n) / (1 + df[w])) + 1 for w in t}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1
        out.append({w: x / norm for w, x in v.items()})
    return out


def _cos(a: dict, b: dict) -> float:
    return sum(x * b.get(w, 0) for w, x in a.items())


def offline_triage(data: dict) -> dict:
    """Group messages that talk about the same thing; join an open bucket when one matches."""
    open_b = data.get("open_buckets", [])
    reqs, ignored = [], []
    for m in data["messages"]:
        text = m["subject"] + "\n" + m["body"]
        if NOT_A_REQUEST.search(text + " " + m["from_addr"]) or not REQUEST.search(text):
            ignored.append({"msg_id": m["id"], "why": "not a request"})
            continue
        reqs.append(m)
    texts = [b["title"] + " " + b["summary"] for b in open_b] + \
        [m["subject"] + " " + strip_signoff(m["body"]) for m in reqs]
    vecs = _vectors(texts)
    groups = [{"slug": b["slug"], "title": b["title"], "summary": b["summary"], "requests": [],
               "existing": b["slug"], "_v": [vecs[i]]} for i, b in enumerate(open_b)]
    for j, m in enumerate(reqs):
        v = vecs[len(open_b) + j]
        body = re.sub(r"\s+", " ", strip_signoff(m["body"])).strip()
        body = re.sub(r"^(hi|hello|hey)\b[^.!?,]{0,20}[!,.]\s*", "", body, flags=re.I)
        body = re.sub(r"^(small one|quick one|one more)[:,]\s*", "", body, flags=re.I)
        ask = (re.split(r"(?<=[.?!])\s", body)[0] if body else m["subject"])[:200]
        ask = ask[:1].upper() + ask[1:]
        best, score = None, 0.0
        for g in groups:
            s = max(_cos(v, x) for x in g["_v"])
            if s > score:
                best, score = g, s
        if best is not None and score >= 0.25:
            best["requests"].append({"msg_id": m["id"], "ask": ask})
            best["_v"].append(v)
            continue
        title = re.sub(r"^(re|fwd?):\s*", "", m["subject"], flags=re.I).strip() or ask[:60]
        groups.append({"slug": "", "title": title, "summary": ask, "requests": [{"msg_id": m["id"], "ask": ask}],
                       "existing": "", "_v": [v]})
    out = [g for g in groups if g["requests"]]
    for g in out:
        g.pop("_v")
    return {"buckets": out, "ignored": ignored}


PROMISE = re.compile(r"\b(I'll|I will|we'll|we will|I'm going to|let me|will (send|share|get|fix|check|follow))\b[^.?!\n]*", re.I)
DELIVERED = re.compile(r"\b(done|here it is|attached|is live|shipped|deployed)\b", re.I)


def offline_promises(data: dict) -> dict:
    items = []
    for m in data["messages"]:
        for hit in PROMISE.finditer(m["body"]):
            sentence = hit.group(0).strip()
            if DELIVERED.search(sentence):
                continue
            due = re.search(r"\b(today|tonight|tomorrow|by \w+day|this week|next week|by end of \w+|by \w+ \d+)\b", sentence, re.I)
            items.append({"msg_id": m["id"], "to": m.get("to", ""), "what": sentence[:200],
                          "due": due.group(0) if due else ""})
    return {"promises": items}


def offline_reply(data: dict) -> dict:
    first = (data.get("to_name") or "there").split()[0]
    lines = [f"Hi {first},", ""]
    done = [c for c in data.get("changes", []) if c.get("what")]
    if done:
        if data.get("qa_passed"):
            lines.append("Done, it is on staging for you to try:")
        elif data.get("qa_findings") and "browser" in data["qa_findings"][-1]:
            lines.append("A first version is on staging; I will confirm once I have tried it myself:")
        else:
            lines.append("A first version is on staging; one point still needs a look:")
        lines.append("")
        for c in done:
            lines.append(f"- {c['what']}")
        lines.append("")
    if data.get("staging_url"):
        lines += [f"Staging: {data['staging_url']}", ""]
    steps = data.get("test_steps", [])
    if steps:
        lines.append("To check it: " + "; then ".join(s["what"][:1].lower() + s["what"][1:].rstrip(".") for s in steps[:3]) + ".")
        lines.append("")
    for q in data.get("questions", []):
        lines += [q, ""]
    lines.append("Once you are happy with it I will move it to production.")
    body = "\n".join(lines)
    body = re.sub(r"\n- ", "\n", body)  # one line per item, no markdown bullets in a real email
    return {"subject": data.get("subject", ""), "body": body}


OFFLINE = {"triage": offline_triage, "promises": offline_promises, "reply": offline_reply}
