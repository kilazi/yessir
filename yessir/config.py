"""Settings: environment variables, optionally loaded from a .env file in the working directory.

Every setting has a working default, so `yessir demo` runs with no configuration at all.
"""
from __future__ import annotations

import os
import shlex
from dataclasses import dataclass, field
from pathlib import Path


def load_dotenv(path: Path) -> None:
    """Minimal .env reader: KEY=value lines, # comments, optional quotes. Real env vars win."""
    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
            v = v[1:-1]
        os.environ.setdefault(k, v)


def _list(v: str) -> list[str]:
    return [x.strip().lower() for x in v.split(",") if x.strip()]


@dataclass
class Config:
    home: Path                      # where state, prompts, reports and drafts live
    repo: Path | None               # the codebase the doers work on (a git repo)
    base_branch: str = "main"
    inbox: str = "folder"           # folder | imap | package.module:Class
    watch_senders: list[str] = field(default_factory=list)   # only mail from these addresses/domains
    poll_seconds: int = 120
    brain_cmd: list[str] = field(default_factory=list)       # text in (stdin) -> text out; empty = offline brain
    doer_cmd: list[str] = field(default_factory=list)        # headless coding agent, prompt on stdin
    qa_cmd: list[str] = field(default_factory=list)          # optional QA agent, prompt on stdin
    lane_mode: str = "headless"     # headless | tmux
    tmux_doer: str = "claude --dangerously-skip-permissions"
    deploy_cmd: str = ""            # shell; prints the staging URL (last line or STAGING_URL=...)
    max_lanes: int = 3
    lane_timeout: int = 3600
    tts_cmd: str = ""               # shell template with {text} and {out}; empty = captions-only video
    serve_port: int = 8770

    # derived paths
    @property
    def state_dir(self) -> Path: return self.home / "state"
    @property
    def lanes_dir(self) -> Path: return self.home / "lanes"
    @property
    def reports_dir(self) -> Path: return self.home / "reports"
    @property
    def drafts_dir(self) -> Path: return self.home / "drafts"
    @property
    def prompts_dir(self) -> Path: return self.home / "prompts"
    @property
    def rules_dir(self) -> Path: return self.home / "rules"
    @property
    def facts_dir(self) -> Path: return self.home / "facts"


def from_env(home: str | Path | None = None) -> Config:
    load_dotenv(Path.cwd() / ".env")
    e = os.environ.get
    h = Path(home or e("YESSIR_HOME", "yessir")).expanduser().resolve()
    repo = e("YESSIR_REPO")
    return Config(
        home=h,
        repo=Path(repo).expanduser().resolve() if repo else None,
        base_branch=e("YESSIR_BASE_BRANCH", "main"),
        inbox=e("YESSIR_INBOX", "folder"),
        watch_senders=_list(e("YESSIR_WATCH_SENDERS", "")),
        poll_seconds=int(e("YESSIR_POLL_SECONDS", "120")),
        brain_cmd=shlex.split(e("YESSIR_BRAIN_CMD", "")),
        doer_cmd=shlex.split(e("YESSIR_DOER_CMD", "")),
        qa_cmd=shlex.split(e("YESSIR_QA_CMD", "")),
        lane_mode=e("YESSIR_LANE_MODE", "headless"),
        tmux_doer=e("YESSIR_TMUX_DOER", "claude --dangerously-skip-permissions"),
        deploy_cmd=e("YESSIR_DEPLOY_CMD", ""),
        max_lanes=int(e("YESSIR_MAX_LANES", "3")),
        lane_timeout=int(e("YESSIR_LANE_TIMEOUT", "3600")),
        tts_cmd=e("YESSIR_TTS_CMD", ""),
        serve_port=int(e("YESSIR_PORT", "8770")),
    )
