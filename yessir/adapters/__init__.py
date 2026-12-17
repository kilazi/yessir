"""Inbox adapters. Built in: folder (demo, files) and imap (Gmail and any IMAP server)."""
from __future__ import annotations

import importlib

from .base import Inbox


def get_inbox(cfg) -> Inbox:
    kind = cfg.inbox
    if kind == "folder":
        from .folder import FolderInbox
        return FolderInbox(cfg)
    if kind in ("imap", "gmail"):
        from .imap import ImapInbox
        return ImapInbox(cfg)
    if ":" in kind:
        mod, cls = kind.split(":", 1)
        return getattr(importlib.import_module(mod), cls)(cfg)
    raise SystemExit(f"unknown YESSIR_INBOX={kind!r} (folder | imap | package.module:Class)")
