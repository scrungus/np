# Private Telegram client for Codex

Only the explicit `homelab-telegram` Home Manager output extends `homelab-sync`
with this user service. Python from the flake runs the standard library bridge,
Bot API long polling and one local Codex App Server over stdio. No listener,
API key, pip install or interactive shell is needed. Tested with Codex 0.179.0.
The CLI and the bridge share a private file inbox. The bridge owns a SQLite
database for sessions, jobs, update IDs, offsets and outgoing messages.

## Install on the enrolled host

Use the existing Linux account with the standalone Codex CLI on PATH, a
working private `np-codex` enrolment, SSH Git access and authenticated `gh`.
Verify `gh api repos/scrungus/np-state --jq .private` returns true. The private
checkout needs `profiles/telegram/{ROLE,MEMORY,HEARTBEAT,TASKS}.md`. Protect
the bot token and the personal Telegram account with care. Bot chats are
cloud chats. The account's processes share a Unix security boundary.

```sh
umask 077
root="$HOME/.local/share/telegram-codex"
mkdir -p "$root/codex" "$HOME/.config/telegram-codex"
np-codex sync
CODEX_HOME="$root/codex" codex login --device-auth
access="$HOME/.config/telegram-codex/access"
systemd-ask-password "BotFather token" > "$access" &&
  systemd-ask-password "Owner numeric ID" >> "$access"
chmod 600 "$access"
loginctl enable-linger "$USER"
cd ~/np
home-manager --extra-experimental-features 'nix-command flakes' switch --flake .#homelab-telegram
systemctl --user status telegram-codex
```

The access file has two lines, token then numeric owner ID. Never put it in
Nix or Git. Use a dedicated bot without another poller or webhook. Optional
overrides are in settings.example. The bridge requires ChatGPT authentication.
It links the enrolled account's global AGENTS, local config and rules, plus
directories in the np sync cache for skill discovery. Login, sessions and
databases stay under the separate Codex home. Check rules on the host before
enrolling. Only the foreground and scheduled roles get the assistant CLI
instructions. The profile uses workspace-write, on-request and auto_review.
Native command and file approvals reaching the bridge have one-use buttons
valid for two minutes. Unsupported requests fail closed.

## Use

Send text, photos or files to start or steer. Put the request in the caption.
Each attachment is processed separately. The bridge downloads up to 20 MiB
per file after checking the private sender. JPEG, PNG and WebP use native
Codex image input. Other files are available to local tools for that turn.
Format support depends on installed tools. Resend files to reopen them on
later turns. Temporary copies under the private uploads directory are
removed at completion, interruption or service restart. Telegram and native
Codex history can retain content. Avoid sending secrets.

Use /help, /new, /sessions, /resume NUMBER,
/status, /stop, /tasks, /background TEXT or /cancel ID. The bridge sends
plain text with bold and code formatting. Background investigations have a
read-only workspace and a separate thread. One investigation can run beside
a conversation. Keep changes in the foreground. Events are untrusted input
to read-only turns. Only trusted same-account producers may write the inbox.

The service puts `assistant` on PATH. From the host use the full path.

```sh
a="$HOME/.local/share/telegram-codex/bin/assistant"
"$a" schedule --in 30m "Check the deployment"
"$a" schedule --at 07:00 --daily "Prepare a briefing"
"$a" background "Review deployment status"
"$a" tasks
"$a" cancel JOB_ID
"$a" notify "Deployment complete"
"$a" wake "Synthetic healthy event"
```

Jobs are asynchronous. A CLI receipt means queued. The scheduler catches up
once, uses the first repeated London clock time and shifts nonexistent times
forward by the spring gap. It retries rejected thread creation twice. After
an ambiguous interruption it alerts the owner and avoids replaying actions.
Review /tasks, inspect effects, then cancel the interrupted entry and reissue
if needed. Recurring jobs advance to the next occurrence. The hourly heartbeat
waits for idle time and suppresses HEARTBEAT_OK.

## Memory and operations

Shared notes use `np-codex save filename.md` in the existing memory directory.
Only the bridge loads the private role and Telegram notes on thread creation
and resume. Keep MEMORY.md short. Use `assistant remember "fact"` and
`assistant journal "milestone"` for reviewed non-secret entries. Job summaries
for schedules and background work are published in generated TASKS.md.
Never put secrets in these arguments. Other enrolled accounts can read the
private repo. The bridge reuses its lock and checks origin, privacy, branch
and cleanliness before scoped commits. For a conflict stop the service,
inspect git status and both histories, reconcile explicitly and run
`np-codex sync`. If a pending push was reconciled manually, verify its commit
is included upstream before clearing the local kv key named push.

SQLite is authoritative. Back up state.db with SQLite backup facilities.
After database loss stop before starting a new instance, restore a backup
or review Git commitments and requeue missing work before the first sync.
Updates are claimed before execution to avoid duplicates. A crash can lose
an in-flight message. An ambiguous send may be delivered twice. After ten
failed sends inspect outbox rows with tries=-1 and reset tries to zero
after resolving delivery problems. Runtime files are private and local.

```sh
journalctl --user -u telegram-codex -n 50
systemctl --user restart telegram-codex
cd ~/np/telegram && python3 -m unittest
```

For upgrades inspect local edits, fast-forward np when clean, test and switch
the same profile while idle. The refreshed np alias selects it. Restart on
settings changes. A switch can interrupt active turns, including one doing
the upgrade. Roll back with the previous generation's activate script from
`home-manager generations`. Switch to homelab-sync to remove the service.
Shared skill and instruction changes arrive via np-codex.timer independently
of application upgrades. Start a new conversation to reload instructions.
