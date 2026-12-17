"""Gmail (or any IMAP server): read the inbox and your sent folder, save reply drafts. No sending.

Gmail setup: turn on 2-step verification, create an app password (Google Account > Security >
App passwords), then set in .env:
    YESSIR_INBOX=imap
    IMAP_HOST=imap.gmail.com
    IMAP_USER=you@example.com
    IMAP_PASSWORD=<the 16-letter app password>
Folder names default to Gmail's; other servers usually use INBOX / Sent / Drafts.

Drafts are saved with IMAP APPEND and the \\Draft flag, with In-Reply-To and References set, so
Gmail shows each draft inside the sender's thread, ready for you to read and send.
"""
from __future__ import annotations

import imaplib
import os
import time

from ..store import Message
from .base import Inbox
from .mime import build_reply, parse


class ImapInbox(Inbox):
    name = "imap"

    def __init__(self, cfg):
        super().__init__(cfg)
        e = os.environ.get
        self.host = e("IMAP_HOST", "imap.gmail.com")
        self.user = e("IMAP_USER", "")
        self.password = e("IMAP_PASSWORD", "")
        self.inbox = e("IMAP_INBOX", "INBOX")
        self.sent = e("IMAP_SENT", '"[Gmail]/Sent Mail"')
        self.drafts = e("IMAP_DRAFTS", '"[Gmail]/Drafts"')
        self.lookback_days = int(e("IMAP_LOOKBACK_DAYS", "3"))
        if not (self.user and self.password):
            raise SystemExit("imap inbox: set IMAP_USER and IMAP_PASSWORD (an app password) in .env")

    def _conn(self):
        c = imaplib.IMAP4_SSL(self.host)
        c.login(self.user, self.password)
        return c

    def _read(self, folder: str, cursor):
        """cursor = highest UID seen in this folder; first run looks back IMAP_LOOKBACK_DAYS."""
        c = self._conn()
        try:
            c.select(folder, readonly=True)          # readonly: never marks anything as read
            if cursor:
                typ, data = c.uid("search", None, f"UID {int(cursor) + 1}:*")
            else:
                since = time.strftime("%d-%b-%Y", time.gmtime(time.time() - self.lookback_days * 86400))
                typ, data = c.uid("search", None, f"SINCE {since}")
            uids = [int(u) for u in (data[0] or b"").split()]
            uids = [u for u in uids if not cursor or u > int(cursor)]
            out = []
            for u in uids:
                typ, got = c.uid("fetch", str(u), "(BODY.PEEK[])")
                raw = next((x[1] for x in got if isinstance(x, tuple)), None)
                if raw:
                    out.append(parse(raw, f"{folder.strip(chr(34))}:{u}", me=self.user))
            return out, (max(uids) if uids else cursor)
        finally:
            c.logout()

    def fetch(self, cursor):
        msgs, cur = self._read(self.inbox, cursor)
        return [m for m in msgs if not m.sent_by_me and self.watched(m)], cur

    def fetch_sent(self, cursor):
        msgs, cur = self._read(self.sent, cursor)
        for m in msgs:
            m.sent_by_me = True
        return msgs, cur

    def save_draft(self, reply_to: Message, subject: str, body: str) -> str:
        msg = build_reply(reply_to, subject, body, me=self.user)
        c = self._conn()
        try:
            typ, data = c.append(self.drafts, r"(\Draft)", imaplib.Time2Internaldate(time.time()), bytes(msg))
            if typ != "OK":
                raise RuntimeError(f"IMAP APPEND to {self.drafts} failed: {data}")
        finally:
            c.logout()
        return f"{self.drafts.strip(chr(34))} (IMAP draft, thread of {reply_to.message_id or reply_to.id})"
