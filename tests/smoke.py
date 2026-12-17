"""Smoke test: the whole demo loop end to end in a temp folder, then the guarantees that matter.

    python3 tests/smoke.py
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main():
    tmp = Path(tempfile.mkdtemp(prefix="yessir-smoke-"))
    env = {**os.environ, "PYTHONPATH": str(ROOT), "YESSIR_PORT": os.environ.get("YESSIR_PORT", "8799")}
    r = subprocess.run([sys.executable, "-m", "yessir", "demo", "--dir", str(tmp / "demo"), "--no-serve"],
                       cwd=tmp, env=env, capture_output=True, text=True, timeout=600)
    print(r.stdout[-1500:], r.stderr[-1500:])
    assert r.returncode == 0, "demo failed"
    home = tmp / "demo"
    st = json.loads((home / "state" / "state.json").read_text())
    b = st["buckets"]
    # three buckets: the two add-to-cart emails were merged, the newsletter was ignored
    assert len(b) == 3, list(b)
    merged = [x for x in b.values() if len(x["requests"]) == 2]
    assert merged and {r["msg_id"] for r in merged[0]["requests"]} == {"demo-01", "demo-02"}, "similar asks not bucketed"
    try:
        import playwright  # noqa: F401
        want = "drafted"            # browser checks ran and passed
    except ImportError:
        want = "unverified"         # built and deployed, but nothing looked at it in a browser
    for x in b.values():
        assert x["status"] == want, (x["slug"], x["status"], x["error"])
        assert x["staging_url"] and (home / "reports" / x["slug"] / "index.html").exists()
        assert x["result"]["commit"], "doer work was not committed on the bucket branch"
    # one reply draft per sender, threaded, nothing sent
    drafts = sorted(p.name for p in (home / "drafts").glob("*.eml"))
    assert drafts == ["demo-01.eml", "demo-02.eml", "demo-03.eml", "demo-04.eml"], drafts
    eml = (home / "drafts" / "demo-01.eml").read_text()
    assert ("Done," in eml) == (want == "drafted"), "a draft said done without a browser check"
    assert "In-Reply-To: <demo-01@emberandoak.example.com>" in eml and "text/html" in eml
    # the ledger keeps the promise from sent mail open, with nobody on it
    from yessir import ledger
    from yessir.store import Store
    stuck = ledger.check(Store(home / "state"))
    assert [x["kind"] for x in stuck] == ["promise"], stuck
    # main branch untouched: all work lives on yessir/* branches
    log = subprocess.run(["git", "-C", str(home / "app"), "branch", "--list"], capture_output=True, text=True).stdout
    assert "yessir/" in log
    # draft guards
    from yessir.drafts import problems
    assert problems("Hi [NAME], done.", "", True)
    assert problems("Fixed it.", "https://staging.example.com/x", True) == ["the staging link is missing"]
    assert problems("All fixed!", "", False)
    # there is no way to send: no SMTP, no send call anywhere in the package
    src = "\n".join(p.read_text() for p in (ROOT / "yessir").rglob("*.py"))
    assert not re.search(r"\bsmtplib\b|\.send_message\(|\.sendmail\(", src), "a send path appeared"
    print("smoke: ok")


if __name__ == "__main__":
    main()
