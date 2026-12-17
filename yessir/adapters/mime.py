"""Turning RFC 5322 mail into Message objects and building reply drafts.

Drafts are multipart/alternative with one HTML <div> per paragraph. A text/plain-only draft gets
hard-wrapped at ~76 characters by some clients when you press send, which reads badly on phones.
"""
from __future__ import annotations

import email
import email.policy
import email.utils
import html
import re
from email.message import EmailMessage

from ..store import Message


def _text(msg) -> str:
    part = msg.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    body = part.get_content()
    if part.get_content_type() == "text/html":
        body = re.sub(r"<(br|/p|/div)[^>]*>", "\n", body, flags=re.I)
        body = html.unescape(re.sub(r"<[^>]+>", "", body))
    return strip_quoted(body)


def strip_quoted(body: str) -> str:
    out = []
    for line in body.splitlines():
        if line.startswith(">"):
            continue
        if re.match(r"^\s*On .{5,160} wrote:\s*$", line):
            break
        out.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def parse(raw: bytes, mid: str, me: str = "") -> Message:
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    name, addr = email.utils.parseaddr(str(msg.get("From", "")))
    return Message(
        id=mid,
        from_name=name or addr,
        from_addr=addr.lower(),
        subject=str(msg.get("Subject", "")),
        body=_text(msg),
        date=str(msg.get("Date", "")),
        thread_id=str(msg.get("Thread-Topic", "") or ""),
        message_id=str(msg.get("Message-ID", "")),
        references=str(msg.get("References", "")),
        to=str(msg.get("To", "")),
        sent_by_me=bool(me) and addr.lower() == me.lower(),
    )


def paragraphs(body: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", body.strip()) if p.strip()]


def build_reply(reply_to: Message, subject: str, body: str, me: str = "") -> EmailMessage:
    m = EmailMessage()
    if me:
        m["From"] = me
    m["To"] = email.utils.formataddr((reply_to.from_name, reply_to.from_addr))
    m["Subject"] = subject if subject.lower().startswith("re:") else "Re: " + subject
    if reply_to.message_id:
        m["In-Reply-To"] = reply_to.message_id
        m["References"] = (reply_to.references + " " + reply_to.message_id).strip()
    m["Date"] = email.utils.formatdate(localtime=True)
    paras = paragraphs(body)
    m.set_content("\n\n".join(paras))
    link = lambda s: re.sub(r"(https?://[^\s<]+)", r'<a href="\1">\1</a>', html.escape(s, quote=False))
    m.add_alternative(
        '<div dir="ltr">' + "<div><br></div>".join(
            "<div>" + "<br>".join(link(x) for x in p.split("\n")) + "</div>" for p in paras) + "</div>",
        subtype="html")
    return m
