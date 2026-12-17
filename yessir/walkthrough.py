"""Optional narrated walkthrough video of a bucket, for the topics you would rather watch than read.

For each test step: open it on staging in a real browser, show the narration as a caption, perform the
step's click, highlight what changed, and hold the frame for as long as the voice-over line lasts.
The voice comes from YESSIR_TTS_CMD, a shell template with {text} and {out}, for example
    YESSIR_TTS_CMD='say -o {out}.aiff {text} && ffmpeg -loglevel error -y -i {out}.aiff {out}'   (macOS)
    YESSIR_TTS_CMD='espeak-ng -w {out} {text}'                                                   (Linux)
or a curl to any TTS API. No TTS command = a captions-only video.
Needs `yessir[shots]` (Playwright) and ffmpeg. With YESSIR_BRAIN_CMD set, the narration is written by
prompts/walkthrough.md; without it, each step's own text is read out.
"""
from __future__ import annotations

import json
import shlex
import shutil
import subprocess
import time
from pathlib import Path

from . import brain, qa

CAPTION_JS = """(t) => { let c = document.getElementById('__ys_cap');
 if (!c) { c = document.createElement('div'); c.id = '__ys_cap'; document.body.appendChild(c); }
 Object.assign(c.style, {position:'fixed', left:'50%', bottom:'28px', transform:'translateX(-50%)', zIndex:2147483647,
  maxWidth:'82%', padding:'12px 18px', borderRadius:'12px', background:'rgba(14,14,18,.86)', color:'#fff',
  font:'600 20px/1.35 system-ui, sans-serif', textAlign:'center', boxShadow:'0 8px 30px rgba(0,0,0,.35)'});
 c.textContent = t; }"""


def _dur(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def narration(cfg, b) -> list[str]:
    steps = b.result.get("test_steps", [])
    if cfg.brain_cmd:
        res = brain.ask(cfg, "walkthrough", {"title": b.title, "summary": b.result.get("summary", ""),
                                             "changes": b.result.get("changes", []), "test_steps": steps})
        lines = res.get("lines", [])
        if len(lines) == len(steps) + 1:
            return lines
    intro = b.result.get("summary") or b.title
    return [intro] + [f"{s.get('what', '').rstrip('.')}. {s.get('expect', '')}".strip() for s in steps]


def make(cfg, b, lane: Path) -> Path | None:
    if not shutil.which("ffmpeg") or not b.staging_url or not b.result.get("test_steps"):
        return None
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return None
    work = lane / "video"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    lines = narration(cfg, b)
    audio = []
    for i, text in enumerate(lines):
        out = work / f"line{i}.wav"
        if cfg.tts_cmd:
            subprocess.run(cfg.tts_cmd.format(text=shlex.quote(text), out=shlex.quote(str(out))), shell=True,
                           capture_output=True)
        audio.append(out if out.exists() else None)
    steps = b.result["test_steps"]
    marks = []  # (seconds into the video, audio file)
    with sync_playwright() as p:
        br = p.chromium.launch()
        ctx = br.new_context(viewport={"width": 1280, "height": 720}, record_video_dir=str(work),
                             record_video_size={"width": 1280, "height": 720})
        page = ctx.new_page()
        t0 = time.time()
        for i, text in enumerate(lines):
            s = steps[i - 1] if i else steps[0]
            url = qa.step_url(b.staging_url, s.get("where", ""))
            if page.url != url:
                page.goto(url, wait_until="networkidle", timeout=45000)
            page.evaluate(CAPTION_JS, text)
            marks.append((time.time() - t0, audio[i]))
            hold = max(3.0, (_dur(audio[i]) if audio[i] else len(text) / 14) + 0.6)
            if i and s.get("click"):
                page.wait_for_timeout(int(hold * 400))
                try:
                    page.click(s["click"], timeout=5000)
                except Exception:
                    pass
                hold *= 0.6
            if i and s.get("highlight"):
                el = page.query_selector(s["highlight"])
                if el:
                    el.evaluate(qa.HIGHLIGHT)
            page.wait_for_timeout(int(hold * 1000))
        ctx.close()
        br.close()
    webm = next(work.glob("*.webm"))
    mp4 = lane / "walkthrough.mp4"
    clips = [(t, a) for t, a in marks if a]
    cmd = ["ffmpeg", "-loglevel", "error", "-y", "-i", str(webm)]
    for _, a in clips:
        cmd += ["-i", str(a)]
    if clips:
        mix = "".join(f"[{k + 1}:a]adelay={int(t * 1000)}|{int(t * 1000)}[a{k}];" for k, (t, _) in enumerate(clips))
        mix += "".join(f"[a{k}]" for k in range(len(clips))) + f"amix=inputs={len(clips)}:normalize=0[aout]"
        cmd += ["-filter_complex", mix, "-map", "0:v", "-map", "[aout]", "-c:a", "aac"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(mp4)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    (work / "marks.json").write_text(json.dumps([[t, str(a) if a else None] for t, a in marks]))
    return mp4 if r.returncode == 0 and mp4.exists() else None
