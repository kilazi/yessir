"""QA lane: proof in a real browser, never the doer's word.

1. Built-in checks (needs the yessir[shots] extra and `python -m playwright install chromium`): every test step
   the doer listed is opened on staging at laptop (1280x800) and phone (390x844) size, its optional
   `click` is performed, its optional `check` (a JS expression) must be truthy, and both sizes are
   screenshotted for the report.
2. Optional QA agent (YESSIR_QA_CMD): an independent session gets prompts/qa.md and the staging URL,
   tries each step itself and writes .yessir/QA.json. It never sees the doer's reasoning, only the claim.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from urllib.parse import urljoin

from . import brain

SIZES = {"desktop": (1280, 800), "phone": (390, 844)}
HIGHLIGHT = ("el => { el.scrollIntoView({block:'center'}); el.style.outline='3px solid #ff3d7f';"
             " el.style.outlineOffset='3px'; }")


def step_url(staging: str, where: str) -> str:
    return where if where.startswith(("http://", "https://")) else urljoin(staging.rstrip("/") + "/", where.lstrip("/"))


def builtin(staging: str, steps: list[dict], shots: Path) -> list[dict]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return [{"step": i, "passed": None, "note": "browser checks skipped: install the yessir[shots] extra "
                 "and run: python -m playwright install chromium"} for i, _ in enumerate(steps, 1)]
    shots.mkdir(parents=True, exist_ok=True)
    out = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for i, s in enumerate(steps, 1):
            url = step_url(staging, s.get("where", ""))
            res = {"step": i, "url": url, "passed": True, "note": "", "shots": {}}
            for size, (w, h) in SIZES.items():
                ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=2,
                                          is_mobile=size == "phone", has_touch=size == "phone")
                page = ctx.new_page()
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                try:
                    page.goto(url, wait_until="networkidle", timeout=45000)
                    if s.get("click"):
                        page.click(s["click"], timeout=8000)
                        page.wait_for_timeout(400)
                    if s.get("check"):
                        ok = bool(page.evaluate(f"() => {{ return ({s['check']}); }}"))
                        if not ok:
                            res["passed"] = False
                            res["note"] += f"{size}: check failed ({s['check']}). "
                    if s.get("highlight"):
                        el = page.query_selector(s["highlight"])
                        if el:
                            el.evaluate(HIGHLIGHT)
                            page.wait_for_timeout(200)
                    f = shots / f"step{i}-{size}.png"
                    page.screenshot(path=str(f))
                    res["shots"][size] = f.name
                except Exception as e:  # a step that cannot even load is a failed step, with the reason
                    res["passed"] = False
                    res["note"] += f"{size}: {type(e).__name__}: {str(e).splitlines()[0][:160]}. "
                if errors and f"page error: {errors[0][:160]}" not in res["note"]:
                    res["note"] += f"page error: {errors[0][:160]}. "
                ctx.close()
            out.append(res)
        browser.close()
    return out


def agent(cfg, wt: Path, bucket, steps: list[dict], log: Path) -> dict:
    if not cfg.qa_cmd:
        return {}
    qa_file = wt / ".yessir" / "QA.json"
    qa_file.unlink(missing_ok=True)
    data = {"staging_url": bucket.staging_url, "title": bucket.title,
            "requests": bucket.requests, "test_steps": steps, "write_to": str(qa_file)}
    prompt = brain.prompt_text(cfg, "qa") + "\n\n# Input\n\n```json\n" + json.dumps(data, indent=1) + "\n```\n"
    with log.open("a") as f:
        subprocess.run(cfg.qa_cmd, input=prompt, cwd=wt, stdout=f, stderr=subprocess.STDOUT, text=True,
                       timeout=cfg.lane_timeout)
    try:
        return json.loads(qa_file.read_text())
    except Exception:
        return {"verdict": "fail", "findings": ["QA agent wrote no QA.json"]}


def run(cfg, wt: Path, bucket, lane_dir: Path) -> dict:
    steps = bucket.result.get("test_steps", [])
    checks = builtin(bucket.staging_url, steps, lane_dir / "shots") if bucket.staging_url and steps else []
    ag = agent(cfg, wt, bucket, steps, lane_dir / "qa.log")
    hard_fail = [c for c in checks if c.get("passed") is False]
    verified = any(c.get("passed") for c in checks) or ag.get("verdict") == "pass"
    passed = bool(steps) and verified and not hard_fail and ag.get("verdict", "pass") == "pass"
    findings = [f"step {c['step']}: {c['note'].strip()}" for c in hard_fail] + list(ag.get("findings", []))
    if not steps:
        findings.append("the doer listed no test steps, so nothing could be verified")
    if steps and not verified and not findings:
        findings.append("nothing checked it in a browser (no yessir[shots], no QA agent); try the steps yourself")
    return {"passed": passed, "verified": verified, "retry": bool(hard_fail or ag.get("verdict") == "fail"),
            "checks": checks, "agent": ag, "findings": findings}
