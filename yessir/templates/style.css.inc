:root{--bg:#f6f5f1;--panel:#fff;--ink:#16161a;--muted:#6b6b76;--line:#e4e2da;--accent:#4b3cff;--accent-ink:#fff;
--ok:#0f8a4f;--ok-bg:#e3f6ea;--bad:#c2253a;--bad-bg:#fde7ea;--wait:#8a6a00;--wait-bg:#fff3c9;--work:#3d2fd6;--work-bg:#ebe8ff;
--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;--sans:Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif}
@media (prefers-color-scheme:dark){:root{--bg:#0e0e12;--panel:#17171d;--ink:#ecebf3;--muted:#9a99a8;--line:#2a2a33;--accent:#8f86ff;--accent-ink:#0e0e12;
--ok:#4fd18b;--ok-bg:#11291c;--bad:#ff6b7f;--bad-bg:#2d1218;--wait:#f0c74a;--wait-bg:#2b2410;--work:#a79fff;--work-bg:#1f1b3d}}
*{box-sizing:border-box}html{background:var(--bg)}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 var(--sans);-webkit-font-smoothing:antialiased}
a{color:var(--accent)}code,pre{font-family:var(--mono);font-size:12.5px}
.wrap{max-width:1040px;margin:0 auto;padding:28px 16px 80px}
.brand{font:600 13px var(--mono);letter-spacing:.04em;color:var(--muted);display:flex;gap:8px;align-items:center;text-decoration:none}
.brand i{width:9px;height:9px;border-radius:50%;background:var(--accent);display:inline-block;box-shadow:0 0 0 4px color-mix(in srgb,var(--accent) 22%,transparent)}
h1{font-size:clamp(26px,4vw,38px);line-height:1.1;letter-spacing:-.02em;margin:14px 0 8px}
h2{font-size:13px;text-transform:uppercase;letter-spacing:.09em;color:var(--muted);margin:34px 0 12px}
h3{margin:10px 0 4px;font-size:17px;letter-spacing:-.01em}
.muted{color:var(--muted)}.bad{color:var(--bad)}
.pill{display:inline-block;font:600 11.5px var(--mono);padding:3px 9px;border-radius:99px;white-space:nowrap}
.s-new,.s-unverified{background:var(--wait-bg);color:var(--wait)}.s-working,.s-deployed,.s-qa{background:var(--work-bg);color:var(--work)}
.s-ready,.s-drafted{background:var(--ok-bg);color:var(--ok)}.s-failed{background:var(--bad-bg);color:var(--bad)}
.btn{display:inline-block;background:var(--accent);color:var(--accent-ink);text-decoration:none;font-weight:600;padding:9px 16px;border-radius:10px}
section{margin-top:8px}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:18px}
ul.plain{margin:0;padding-left:18px}
.tag{font:600 10.5px var(--mono);text-transform:uppercase;letter-spacing:.08em;color:var(--muted);margin-right:8px}
.error{margin-top:14px;padding:12px 14px;border-radius:10px;background:var(--bad-bg);color:var(--bad);font-family:var(--mono);font-size:13px}
details{margin-top:28px}summary{cursor:pointer;color:var(--muted)}
details pre{white-space:pre-wrap;background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px;max-height:420px;overflow:auto}
