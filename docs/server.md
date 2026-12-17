# Running yessir on a server

A small Linux VPS (2 cores, 4 GB) runs the watcher, lanes and browser checks fine, and keeps your
laptop free. Everything below assumes Ubuntu and a user that owns the project checkout.

## Install

```
sudo apt-get install -y git tmux ffmpeg pipx espeak-ng
pipx install 'yessir[shots] @ git+https://github.com/kilazi/yessir'
"$(pipx environment --value PIPX_LOCAL_VENVS)/yessir/bin/python" -m playwright install --with-deps chromium
```

Log in to your coding agent CLI once as that user (`claude`, then `/login`; or `codex login`), so
lanes use your subscription. Clone the project you want worked on and check that your staging deploy
command works from a branch.

## Configure

```
mkdir ~/yessir-work && cd ~/yessir-work
yessir init          # writes .env and ./yessir/{prompts,rules,facts}
$EDITOR .env         # inbox, repo, deploy command, agent commands
yessir watch --once  # one pass in the foreground: check it end to end
```

## Keep it running (systemd)

`~/.config/systemd/user/yessir.service`:

```
[Unit]
Description=yessir proactive mailbox

[Service]
WorkingDirectory=%h/yessir-work
ExecStart=%h/.local/bin/yessir watch
Restart=on-failure

[Install]
WantedBy=default.target
```

```
systemctl --user daemon-reload && systemctl --user enable --now yessir
loginctl enable-linger $USER        # keep it running after you log out
journalctl --user -u yessir -f      # what it is doing
```

Polling is cheap: an idle watcher is one IMAP search per `YESSIR_POLL_SECONDS`. The agents only run
when a request arrives.

## See the reports

The board and reports are static files in `./yessir/reports`. Either tunnel to the built-in server
(`yessir serve` on the server, `ssh -L 8770:127.0.0.1:8770 your-server` from your laptop), or publish
the folder behind your web server with basic auth. The reports contain your client's requests and
staging links, so keep them private.

## Lanes you can watch

With `YESSIR_LANE_MODE=tmux` every lane is a tmux session on the server:

```
tmux ls                      # ys-<bucket> per running lane
tmux attach -t ys-<bucket>   # watch it; detach with ctrl-b d
yessir nudge <bucket> "the date format must stay DD/MM"
```
