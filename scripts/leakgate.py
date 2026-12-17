#!/usr/bin/env python3
"""leakgate: refuse to publish anything that looks private. Runs in CI and as a pre-push hook.

  python3 scripts/leakgate.py [path ...]      default: the repo root; exit 0 clean, 1 leak found

Checks every file in the tree AND every line ever added in git history:
  1. a deny list of words you never want public (client names, people, internal hosts), from
     .leakgate-deny (one term per line, gitignored), $LEAKGATE_DENY_FILE, or $LEAKGATE_DENY
     (newline separated; in CI pass it from a repository secret so the list itself stays private);
  2. secret shapes: provider API keys, tokens, private keys, JWTs, passwords inside URLs;
  3. personal traces: email addresses (except example.com / noreply), phone numbers, public IPs,
     home-directory paths, commit author emails;
  4. high-entropy strings (random-looking tokens of 24+ chars) that no pattern above knows;
  5. files that must never ship (.env, *.pem, *.key, id_rsa, credentials.json).
A line that is a deliberate false positive can carry the marker "leakgate: allow".
"""
from __future__ import annotations

import math
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "build", "dist", "yessir-demo"}
ALLOW_EMAIL = re.compile(r"(@|\.)(example\.(com|org|net))$|noreply|no-reply", re.I)
BAD_FILE = re.compile(r"(^|/)(\.env(\.(?!example$)[^/]*)?|[^/]*\.pem|[^/]*\.key|[^/]*\.p12|id_rsa[^/]*|id_ed25519[^/]*|"
                      r"credentials\.json|\.leakgate-deny)$", re.I)
SHAPES = [
    ("api key", r"\bsk-(?:proj-|ant-|svcacct-)?[A-Za-z0-9_\-]{20,}"),
    ("github token", r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}"),
    ("slack token", r"\bxox[abprs]-[A-Za-z0-9\-]{10,}"),
    ("google key", r"\bAIza[0-9A-Za-z_\-]{30,}"),
    ("aws key", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("stripe key", r"\b(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{16,}"),
    ("private key", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    ("jwt", r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"),
    ("password in url", r"[a-z][a-z0-9+.-]*://[^/\s:@]+:[^/\s:@]{3,}@"),
    ("home path", r"/Users/(?!you\b|me\b|USER\b|username\b|Shared\b)[A-Za-z0-9._\-]+|/home/(?!user\b|runner\b|you\b)[a-z0-9._\-]+"),
    ("phone number", r"(?<![\w.:/-])\+?\d{1,3}[ \-.]?\(?\d{3}\)?[ \-.]\d{3}[ \-.]\d{4}(?![\w.])"),
    ("email", r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"),
    ("public ip", r"\b(?!127\.|10\.|0\.|192\.168\.|172\.(?:1[6-9]|2\d|3[01])\.|255\.)\d{1,3}(?:\.\d{1,3}){3}\b"),
]
TOKEN = re.compile(r"[A-Za-z0-9+/_\-]{24,}={0,2}")


def entropy(s: str) -> float:
    n = len(s)
    return -sum(c / n * math.log2(c / n) for c in (s.count(ch) for ch in set(s)))


def random_looking(tok: str) -> bool:
    classes = sum(bool(re.search(p, tok)) for p in (r"[a-z]", r"[A-Z]", r"\d"))
    if classes < 3 or re.fullmatch(r"[0-9a-f]+", tok):   # hex digests (commits, hashes) are fine
        return False
    if re.search(r"[a-z]{5,}", tok) and "_" in tok or "-" in tok and tok.count("-") >= 2 and re.search(r"[a-z]{4,}-", tok):
        return False                                        # identifiers and slugs, not secrets
    return entropy(tok) >= 4.3


def deny_terms() -> list[tuple[str, re.Pattern]]:
    raw = os.environ.get("LEAKGATE_DENY", "")
    for f in (os.environ.get("LEAKGATE_DENY_FILE", ""), os.path.join(ROOT, ".leakgate-deny")):
        if f and os.path.exists(f):
            raw += "\n" + open(f, errors="ignore").read()
    out = []
    for t in {x.strip() for x in raw.splitlines() if x.strip() and not x.startswith("#")}:
        out.append((t, re.compile(r"(?<![A-Za-z0-9])" + re.escape(t) + r"(?![A-Za-z0-9])", re.I)))
        squashed = re.sub(r"[^a-z0-9]", "", t.lower())
        if squashed != t.lower() and len(squashed) >= 6:   # "Foo Corp" also catches "foo_corp", "FooCorp"
            out.append((t, re.compile(r"[^a-z0-9]*".join(map(re.escape, squashed)), re.I)))
    return out


def mask(v: str) -> str:
    return v if len(v) <= 6 else v[:3] + "*" * min(8, len(v) - 5) + v[-2:]


def scan_line(where: str, line: str, deny, hits: list) -> None:
    if "leakgate: allow" in line:
        return
    for t, rx in deny:
        if rx.search(line):
            hits.append((where, "deny-listed term", mask(t)))
    for kind, pat in SHAPES:
        for m in re.finditer(pat, line):
            v = m.group(0)
            if kind == "email" and ALLOW_EMAIL.search(v):
                continue
            if kind == "public ip" and any(int(x) > 255 for x in v.split(".")):
                continue
            hits.append((where, kind, mask(v)))
    for m in TOKEN.finditer(line):
        if random_looking(m.group(0)):
            hits.append((where, "high-entropy string", mask(m.group(0))))


def scan_tree(root: str, deny, hits: list) -> int:
    n = 0
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
        for f in files:
            p = os.path.join(d, f)
            rel = os.path.relpath(p, root)
            if BAD_FILE.search(rel):
                if rel != ".leakgate-deny":
                    hits.append((rel, "file that must never ship", rel))
                continue
            data = open(p, "rb").read(5_000_000)
            n += 1
            if b"\0" in data[:4096]:   # binary: scan its printable strings (metadata, embedded paths)
                text = "\n".join(r.decode() for r in re.findall(rb"[\x20-\x7e]{8,}", data))
                for i, line in enumerate(text.splitlines(), 1):
                    for t, rx in deny:
                        if rx.search(line):
                            hits.append((rel + " (binary)", "deny-listed term", mask(t)))
                    for kind, pat in SHAPES[:9]:
                        if re.search(pat, line):
                            hits.append((rel + " (binary)", kind, mask(re.search(pat, line).group(0))))
                continue
            for i, line in enumerate(data.decode("utf-8", "ignore").splitlines(), 1):
                scan_line(f"{rel}:{i}", line, deny, hits)
    return n


def scan_history(root: str, deny, hits: list) -> None:
    if not os.path.isdir(os.path.join(root, ".git")):
        return
    git = lambda *a: subprocess.run(["git", "-C", root, *a], capture_output=True, text=True, errors="ignore").stdout
    for line in git("log", "--all", "--format=%h %ae %ce").splitlines():
        h, *emails = line.split()
        for e in emails:
            if not ALLOW_EMAIL.search(e):
                hits.append((f"commit {h}", "author email", mask(e)))
    seen, cur = set(), "history"
    for l in git("log", "--all", "-p", "--format=commit %h", "--no-color").splitlines():
        if l.startswith("commit "):
            cur = "history " + l[7:]
        elif l.startswith("+") and not l.startswith("+++"):
            before = len(hits)
            scan_line(cur, l[1:], deny, hits)
            new = hits[before:]
            del hits[before:]
            for h in new:
                if (h[1], h[2]) not in seen:
                    seen.add((h[1], h[2]))
                    hits.append(h)
        elif l.startswith("+++ b/") and BAD_FILE.search(l[6:]):
            hits.append((cur, "file that must never ship (in history)", l[6:]))


def main() -> None:
    roots = sys.argv[1:] or [ROOT]
    deny = deny_terms()
    hits: list = []
    files = 0
    for r in roots:
        files += scan_tree(r, deny, hits)
        scan_history(r, deny, hits)
    if hits:
        print(f"leakgate: {len(hits)} problem(s), nothing may be published until they are gone")
        for where, kind, v in hits[:200]:
            print(f"  {where}  {kind}: {v}")
        sys.exit(1)
    print(f"leakgate: clean ({files} files, history included, {len(deny)} deny patterns)")


if __name__ == "__main__":
    main()
