"""A folder as an inbox: drop .eml or .json files into <home>/inbox, drafts land in <home>/drafts.

Used by the demo and handy for tests, or for piping mail in from anything that can write a file.
JSON shape: {"id", "from_name", "from_addr", "subject", "body", "date", "message_id", "sent_by_me"}.
"""
from __future__ import annotations

import json
from pathlib import Path

from ..store import Message, slugify
from .base import Inbox
from .mime import build_reply, parse


class FolderInbox(Inbox):
    name = "folder"

    def __init__(self, cfg):
        super().__init__(cfg)
        self.dir = Path(cfg.home) / "inbox"
        self.sent_dir = Path(cfg.home) / "sent"
        self.dir.mkdir(parents=True, exist_ok=True)

    def _read(self, d: Path, cursor):
        seen = set(cursor or [])
        out = []
        for p in sorted(d.glob("*")) if d.exists() else []:
            if p.name in seen:
                continue
            if p.suffix == ".json":
                m = Message.of(json.loads(p.read_text()))
            elif p.suffix == ".eml":
                m = parse(p.read_bytes(), p.stem)
            else:
                continue
            seen.add(p.name)
            out.append(m)
        return out, sorted(seen)

    def fetch(self, cursor):
        msgs, cur = self._read(self.dir, cursor)
        return [m for m in msgs if not m.sent_by_me and self.watched(m)], cur

    def fetch_sent(self, cursor):
        msgs, cur = self._read(self.sent_dir, cursor)
        return [m for m in msgs if m.sent_by_me], cur

    def save_draft(self, reply_to: Message, subject: str, body: str) -> str:
        d = Path(self.cfg.drafts_dir)
        d.mkdir(parents=True, exist_ok=True)
        p = d / f"{slugify(reply_to.id)}.eml"
        p.write_bytes(bytes(build_reply(reply_to, subject, body)))
        return str(p)
