"""The inbox interface. An adapter reads mail and saves reply drafts. It never sends.

To add a channel (Outlook, Slack, a helpdesk), subclass Inbox and point YESSIR_INBOX at it:
    YESSIR_INBOX=my_package.my_module:MyInbox
"""
from __future__ import annotations

from ..store import Message


class Inbox:
    name = "base"

    def __init__(self, cfg):
        self.cfg = cfg

    def fetch(self, cursor):
        """Return (new incoming messages, new cursor). cursor is whatever you returned last time (None at first)."""
        raise NotImplementedError

    def fetch_sent(self, cursor):
        """Return (messages you sent, new cursor). Used to find promises you made. Optional."""
        return [], cursor

    def save_draft(self, reply_to: Message, subject: str, body: str) -> str:
        """Save a reply draft in the same thread. Return where it went (a folder path, a draft id).
        There is deliberately no send(): a person reads the draft and presses send."""
        raise NotImplementedError

    def watched(self, m: Message) -> bool:
        """True when the message comes from someone you asked yessir to watch (all senders if the list is empty)."""
        w = self.cfg.watch_senders
        a = (m.from_addr or "").lower()
        return not w or any(a == x or a.endswith("@" + x.lstrip("@")) for x in w)
