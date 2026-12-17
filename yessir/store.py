"""State on disk: one JSON file for messages and buckets, one JSONL file for the promise ledger.

Plain files on purpose: you can read them, grep them and fix them by hand.
"""
from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

_lock = threading.RLock()


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def slugify(s: str, n: int = 40) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s[:n].rstrip("-") or "bucket"


@dataclass
class Message:
    id: str
    from_name: str
    from_addr: str
    subject: str
    body: str
    date: str = ""
    thread_id: str = ""
    message_id: str = ""          # RFC 5322 Message-ID, used to thread the reply draft
    references: str = ""
    to: str = ""
    sent_by_me: bool = False

    @staticmethod
    def of(d: dict) -> "Message":
        return Message(**{k: d.get(k, "") for k in Message.__dataclass_fields__ if k in d} | {"id": d["id"]})


@dataclass
class Bucket:
    slug: str
    title: str
    summary: str
    requests: list = field(default_factory=list)   # [{"msg_id", "ask", "from"}]
    status: str = "new"        # new -> working -> deployed -> qa -> ready | failed -> drafted
    branch: str = ""
    worktree: str = ""
    staging_url: str = ""
    result: dict = field(default_factory=dict)     # what the doer reports (RESULT.json)
    qa: dict = field(default_factory=dict)         # what QA found (QA.json + built-in checks)
    attempts: int = 0
    draft: str = ""            # path of the reply draft
    report: str = ""           # path of the HTML report
    video: str = ""
    error: str = ""
    created: str = field(default_factory=now)
    updated: str = field(default_factory=now)


class Store:
    def __init__(self, state_dir: Path):
        self.dir = state_dir
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "state.json"
        self.ledger_path = self.dir / "ledger.jsonl"

    # ---------- state.json ----------
    def load(self) -> dict:
        with _lock:
            if not self.path.exists():
                return {"messages": {}, "buckets": {}, "cursor": {}}
            return json.loads(self.path.read_text())

    def save(self, st: dict) -> None:
        with _lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(st, indent=1, ensure_ascii=False))
            tmp.replace(self.path)

    def messages(self) -> dict[str, Message]:
        return {k: Message.of(v) for k, v in self.load()["messages"].items()}

    def add_messages(self, msgs: list[Message]) -> list[Message]:
        with _lock:
            st = self.load()
            new = [m for m in msgs if m.id not in st["messages"]]
            for m in new:
                st["messages"][m.id] = asdict(m)
            self.save(st)
            return new

    def buckets(self) -> dict[str, Bucket]:
        return {k: Bucket(**v) for k, v in self.load()["buckets"].items()}

    def put_bucket(self, b: Bucket) -> None:
        with _lock:
            st = self.load()
            b.updated = now()
            st["buckets"][b.slug] = asdict(b)
            self.save(st)

    def update_bucket(self, slug: str, **kw) -> Bucket:
        with _lock:
            b = self.buckets()[slug]
            for k, v in kw.items():
                setattr(b, k, v)
            self.put_bucket(b)
            return b

    def cursor(self, key: str, default=None):
        return self.load()["cursor"].get(key, default)

    def set_cursor(self, key: str, value) -> None:
        with _lock:
            st = self.load()
            st["cursor"][key] = value
            self.save(st)

    # ---------- ledger.jsonl (append-only; the last line per id wins) ----------
    def ledger(self) -> dict[str, dict]:
        out: dict[str, dict] = {}
        if self.ledger_path.exists():
            for line in self.ledger_path.read_text().splitlines():
                if line.strip():
                    d = json.loads(line)
                    out[d["id"]] = {**out.get(d["id"], {}), **d}
        return out

    def ledger_put(self, item: dict) -> None:
        with _lock:
            item = {**item, "at": now()}
            with self.ledger_path.open("a") as f:
                f.write(json.dumps(item, ensure_ascii=False) + "\n")
