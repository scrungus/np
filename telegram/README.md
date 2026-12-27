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
Codex image input. The bridge stores each download in the assistant's private
`work/files/` directory. Each copy has a distinct name, even for repeated
uploads. Files survive completion, interruption and restarts. Ask the bot
to reuse, organize or delete them. There is no automatic expiry. Sharing a
file with a campaign requires your explicit instruction. Deleting the local
copy leaves Telegram and Codex history unchanged. Avoid sending secrets.

/status shows the model, reasoning effort, latest context usage and account
limits with London reset times. /tasks shows activity and outstanding jobs.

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

## Calendar jobs

In a private chat, send `/schedule Sun 09:00 | Review documentation`, or
ask the assistant in plain language. Use `/tasks` for the next run and ID
of each outstanding job, then `/cancel ID` to remove a schedule. Long prompts
are abbreviated in chat. Use `/task ID` to read the full instructions or
`/label ID TITLE` to set a short display name without changing the prompt.
The host CLI prints the full text.

```sh
a="$HOME/.local/share/telegram-codex/bin/assistant"
"$a" schedule --calendar 'Mon..Fri 08:30' 'Prepare a weekday briefing'
"$a" schedule --calendar '*-*-01 10:00' 'Review the previous month'
"$a" schedule --calendar 'Sun 09:00 Europe/London' 'Review documentation'
"$a" tasks
```

Use systemd OnCalendar syntax at whole-second resolution. The default zone
is Europe/London. Use an explicit date for a one-off. Check the expression
with `TZ=Europe/London systemd-analyze calendar 'Sun 09:00'`. Calendar jobs
follow systemd DST rules. The older --daily option retains its own handling.
A recurrence advances after a turn finishes and skips intervening occurrences.
The queue catches up once after downtime. CLI submissions appear after ingestion.

The bridge owns one transient systemd user timer, telegram-codex-alarm.timer,
for the earliest scheduled job. It runs a fixed touch command. Job text stays
in the private queue and task notes. SQLite survives restarts and the bridge
rearms the timer. The queue falls back to its clock if the alarm is missed.
An empty queue needs no timer. Use /tasks for bot jobs, not unrelated user
timers or the internal idle heartbeat. Calendar jobs require Linux systemd
with systemd-analyze on the service host.

### Telegram formatting

Replies, notifications and scheduled reports share the layout in `mobile.py`.
Use short headings, bullets and descriptive HTTP(S) links. Pipe tables with outer
pipes become stacked fields. Fence commands and logs with triple backticks to
preserve their spacing and punctuation across message breaks. Approval prompts
keep command details literal and retain the original buttons.

## Night shift and reply context

All times follow Europe/London, including clock changes. A single 21:55
notice gives five minutes to queue work before Telegram falls silent at
22:00. Use `/night TASK` or `assistant night "TASK"` for a short, non-sensitive
assignment. As with other jobs, outstanding descriptions can reach private
Git. Inspect or cancel through /tasks, /task ID and /cancel ID. Requests made
during the shift are eligible immediately. Missed starts require owner review. Started work can continue after 07:00 and is listed as in progress.

The normal scheduler, idle heartbeat, message polling and safety boundaries
stay active. Codex works independently on authorised tasks. Interactive
approval requests are declined and flagged for review. No typing, callback,
progress or notification messages are sent during quiet hours. A request
already in flight at 22:00 can still arrive. Telegram delivery uses the
existing retrying outbox. A morning briefing with ambiguous delivery is held for /brief.

The bridge builds one local briefing at 07:00 even on a quiet night. It
groups questions, work in progress, results, discoveries and decisions.
Long reports are condensed. Use /brief during the day for full notes.
Only local report material is kept in night_notes, with a seven-day
retention window. A missed morning is handled on reconnect. The hourly
heartbeat reads saved commitments in a fresh thread. It does not replay
the current conversation.

Text and attachment replies include the parent message and selected quote
as untrusted references. Slash commands keep their normal syntax. When
Telegram delivers a private owner reaction it is included with the next
conversation message. Reactions cannot approve actions or launch work.
The bridge keeps at most 100 short outgoing excerpts and eight pending
reaction references in RAM. Telegram may withhold reactions in private
chats. Reply with an emoji for reliable delivery.

### Verifying overnight work

A normal `/night TASK` requests one bounded turn. Include the handoff, scope,
repositories, allowed effects and acceptance criteria in the original text.
For independent steps use `/night SCOPE :: STEP ONE :: STEP TWO` (up to 16).
The text before the first delimiter sets shared instructions. The steps are
the complete acceptance criteria. Use a single task for dependent work.

Example: `/night Offline only, no rollout :: Review build fixtures :: Review docs`.
A model report is a claim. The following local checks and the service receipts below can close criteria automatically.

* `file relative/path = expected text` matches a small regular file under the
  bot's work directory with optional final newline.
* `commit checkout = FULL_SHA` checks the local Git HEAD of a direct child
  checkout under work. Neither check implies publication, CI or live health.

For effects without a matching service receipt, verify the target and revision independently.
Use `/task ID` to see the numbered criteria, reports and evidence.
Use `/confirmstep ID STEP EVIDENCE` to attest a verified outcome with a short
non-sensitive reference. Use `/retrytask ID STEP` only after reconciling any
previous effects and explicitly authorizing that step again. This opens one
fresh budget window. `/cancel ID` prevents any further continuation. Old done
entries remain historical. Interrupted writes never replay on restart.

The Home Manager service enables independent steps with NIGHT_CONTINUE=1.
Set NIGHT_CONTINUE=0 in the private settings file and restart the idle service
to revert to one turn. Outstanding continuations pause for owner review.
NIGHT_ATTEMPTS (6), NIGHT_SECONDS (7200 active seconds), NIGHT_TOKENS (250000
reported tokens), NIGHT_STALLS (2 consecutive turns without independent progress)
are per-job defaults. Token usage is a soft limit checked on app-server updates,
not a billing guarantee. Unknown usage stops continuation. Night work is
serialized. A new turn cannot start after 07:00 London time.

The additive SQLite tables shifts, criteria, attempts, checkpoints and evidence
remain local. Back up with SQLite backup while idle. Prefer the switch for
rollback. Before activating an older generation, stop the idle service and
review all pending night work, especially owner retries. Older code cannot
interpret these states. Keep the live DB and avoid restoring a stale queue.

### Read-only service checks

Use `/night verify: release accounts FULL_SHA` for a verification-only job.
Replace FULL_SHA with the full lowercase Git revision. This never launches
a model turn. A scope may contain several checks separated by ` :: `.
Prefix the request with `until 03:30 ` before the scope to set an earlier
London cutoff, e.g. `/night until 03:30 Offline only :: Review tests`.
Use `/night TASK => RULE` to attach a specific check to a separately
authorized action. TASK must specify the complete authority and limits.
Only the RULE is graded. Include a separate step for every additional
requirement. A rule does not confer permission to deploy, invite or migrate.

Supported rules use fixed targets. Inputs from model reports cannot change them.

* `push homelab SHA` or `push arc SHA` checks the exact current main tip.
* `ci homelab SHA` and `ci arc SHA` check the latest matching main workflow
  run for deploy.yaml and documentation.yml respectively. ARC documentation
  CI is not proof of application tests.
* `live accounts SHA` or `live arc-controller SHA` checks the GitOps config
  revision, Argo source, destination, recent reconciliation, sync, health,
  deployment generation, updated and available replicas and HTTP readiness
  probe configuration. These are cluster observations. They do not prove a
  successful user login or external ingress.
* `release accounts SHA` and `release arc-controller SHA` combine homelab
  publication, deployment workflow and live checks on the same config SHA.
* `migration identity migrate-NAME JOB_UUID` or the same rule for
  arc-controller requires that exact Kubernetes Job UID and Complete=True.
  Schema correctness requires a separate check.
* `invitation OPERATION_UUID` requires an issued operation and target UUID
  from an optional owner-only, consistent SQLite backup at
  `~/.config/telegram-codex/accounts-history.db`. Never copy credentials or
  enrollment links there. The bridge does not open the worker volume or
  create that snapshot. Without it, review Activity and confirm manually.
  Issuance alone cannot establish enrollment or current access.

Checks run outside the bridge event loop. A transient read can retry after
30 and 60 seconds. Crash recovery resumes verification only. For a step with a
service rule, `/retrytask` after an attempt rechecks evidence only. A new write
requires a new explicit task after reconciling the earlier attempt. To stop
a check use `/cancel ID`. An in-flight read cannot reverse cancellation.

## Personal Kanidm assistant

After passkey setup, request Linux access with an SSH public key. Sign in to
the homelab as the invited user. From a clean checkout run
`python3 -Es telegram/personal.py`. This installs the CLI locally, prompts for
a personal Codex login and reads a dedicated bot token at a hidden prompt.
Open the temporary link in your own Telegram app, press Start and confirm the
displayed account in the terminal. Keep the link and token private.

Send `/status` in the private chat. The assistant uses its own Codex home and
local notes. No shared profile enrollment is required. An administrator can
enable user lingering for service after logout. Stop the service with
`systemctl --user disable --now telegram-codex.service` before removing Linux
access. Revoke the dedicated bot token when retiring it.

For ARC editing, assign the ARC profile, link GitHub in Accounts and open ARC.
Ask for a dashboard change and specify whether to publish it. The assistant
runs `arc-edit pull`, edits the personal checkout, then runs `arc-edit publish`.
The branch is public. Limit changes to .svelte, .css, .ts and .js files under
frontend/src. Keep tests, backend edits, credentials and private data out of
the diff. The personal interface uses shared ARC APIs. Publish builds and
activates the dashboard on the assigned workspace only. Check the returned
revision and dashboard status before reporting success.
Use `arc-edit deploy` on a clean current checkout to retry dashboard deployment.
Before publishing, the editor pulls the latest personal branch with Git autostash.
If a local edit conflicts, review the working tree and stash before retrying.
The homelab operator can enable periodic main sync and the personal Telegram
conflict notifier separately. No bot credentials go to the branch editor.

### Browser login for a personal assistant

If device codes are unavailable and your workspace permits this use, verify
the homelab SSH host key on your first login. From your laptop with the Codex CLI
installed, run `python3 telegram/setup_browser.py YOUR_USERNAME` in this checkout.
The installer asks before signing in to a fresh isolated Codex home. It transfers
only that new session file over SSH to your own assistant directory, removes the
temporary laptop copy and runs the interactive bot setup. Existing assistant
sessions are never overwritten. ARC campaign sign-in is separate.
