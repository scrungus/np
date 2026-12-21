# np

Shared Zellij, Kitty, and editor configuration for Mac, homelab, and work.
The standalone Mac and homelab profiles also share Zsh and the Codex agent
configuration.

Repository: `https://github.com/scrungus/np`. The checkout is `~/np` on the
homelab and `~/code/np` on Mac. This repository was previously named
`home-manager`; Home Manager itself and its upstream dependency keep their names.
The Mac `np` wrapper also accepts `~/code/home-manager`.

The shared `$np` agent skill documents how to maintain, validate, and apply
these profiles. Its source is `agent-config/skills/np` and Home Manager installs
it under `~/.agents/skills/np` on both platforms.

## Mac

With Nix installed, build the standalone profile first:

```sh
nix flake lock
nix build '.#homeConfigurations.mac.activationPackage'
```

When ready, back up the existing Zsh and Kitty files during activation:

```sh
nix run github:nix-community/home-manager -- -b before-home-manager switch --flake '.#mac'
```

Open a fresh shell and check that `zellij --version` reports 0.46 or later.
Kitty is optional and its existing app can read the managed profile. Kitty
uses the macOS Glass sound on the Mac and the system bell on Linux.

Run `hx` to open Helix with Catppuccin Mocha. After activation, run `np`
from any directory to apply changes to this Mac profile while keeping your
Zellij sessions open. Open a fresh tab or run `exec zsh -l` to load the latest
shell configuration.

Neovim reads the existing writable checkout at `~/.config/nvim`. On a new
machine, clone it once if that directory is empty or absent:

```sh
git clone https://github.com/scrungus/kickstart.nvim.git ~/.config/nvim
```

Run `git -C ~/.config/nvim pull --ff-only` to update to the tip of the branch.

The Mac profile installs [Try Omarchy](https://tryomarchy.com/) under
`~/Applications/Home Manager Apps`. Open it and choose **Launch Omarchy**
to download the guest image and start setup. The guest runs in a virtual
machine and needs about 15 GB of free space.

### TrueNAS MCP for Codex

With Codex at `~/.local/bin/codex` and the
[TrueNAS MCP v0.0.6 binary](https://github.com/truenas/truenas-mcp/releases/tag/v0.0.6)
at `/usr/local/bin/truenas-mcp`, create the local file
`~/.config/truenas-mcp/credentials.env` with mode `0600`:

```dotenv
TRUENAS_URL=wss://your-nas/api/current
TRUENAS_API_KEY=your-key
# TRUENAS_TLS_CA=/absolute/path/to/nas-ca.pem
```

Keep this file outside the checkout. The launcher reads it at runtime and
passes the key to TrueNAS MCP through its environment. Certificate verification
is enabled by default. For a self-signed certificate, set `TRUENAS_TLS_CA` to
the local PEM file. The launcher also accepts the existing
`TRUENAS_INSECURE=true` setting to disable certificate verification.

The Mac profile registers `truenas` during activation when the binaries and
credentials file are present. An existing Codex entry takes precedence.

## Homelab

The standalone `homelab` profile targets `scrungus` on x86-64 Ubuntu. When
using Ubuntu's `nix-setup-systemd` package, grant your user access to the Nix
daemon with `sudo usermod -aG nix-users "$USER"`, then start a fresh login
session so the new group takes effect. Run these commands from `~/np`:

```sh
nix --extra-experimental-features 'nix-command flakes' build '.#homeConfigurations.homelab.activationPackage'
NIX_CONFIG='experimental-features = nix-command flakes' \
  nix run --inputs-from . home-manager -- \
  -b before-home-manager switch --flake '.#homelab'
```

The first switch backs up existing files that the profile takes over, including
Zsh startup files. The profile uses the installed Codex CLI from `~/.local/bin`
and the existing Neovim checkout at `~/.config/nvim`. Run `c` for Codex with
terminal bell notifications, or `np` to switch to a new generation without
restarting Zellij. The homelab profile also manages the `homelab-desktop` skill
from `agent-config/homelab/skills/homelab-desktop`, alongside the shared skills
in `~/.agents/skills`. This skill is not installed by the Mac profile.

## Work integration

Add this repository as a flake input in the private work repo, or use a
local path input while trying it out. Add
`shared.homeManagerModules.terminal` and `shared.homeManagerModules.editor`
to the existing Home Manager module list, where `shared` is the input name.
Use a Nixpkgs revision with Zellij 0.46 or later. Resolve any existing
declarations of the same Kitty or Zellij files before switching.

Run `zellij terminal` on the local desktop to open Zellij in its own window.
This uses the shared Mocha palette and top tab bar on macOS and Ubuntu.
The Ubuntu package needs the native terminal feature and a desktop session
with X11 or Wayland.

Press `Ctrl+T`, then `H` or `L` to switch tabs. Open a new tab in the
focused shell's directory with `Ctrl+T`, then `N`, or open a desktop window
in that directory with `Ctrl+T`, then `W`. The shared Zsh config reports
the local directory to Zellij at each prompt.

Keep the existing `c` alias and use Claude Code 2.1.295 or newer for native
status reporting. Use Zellij's tabs for the per-agent status badge in any
terminal. The shared configuration translates desktop notification sequences
from panes into a terminal bell. An agent status marker by itself does not
guarantee a bell. Enable the bell on the active Apple Terminal or GNOME
Terminal profile if using one of those emulators. In Zellij's own terminal,
the bell is audible and desktop notifications are disabled.

## Check alerts

1. In the outer terminal, run `sleep 3; printf '\a'` and switch tabs or apps.
   This checks the terminal's audible bell separately from Zellij.
2. Open two tabs in Zellij and run `c` in one. Check that a turn completing
   and a request for input each appear on the right Zellij tab.
3. Repeat while watching the pane, on another tab, and in another app. On Mac,
   `c` inside Zellij plays Glass directly for Codex turn completions when
   the pane is out of view. Codex approval prompts use the terminal bell.
   Verify Claude sound and focus handling on Ubuntu separately.
4. From a Zellij pane on Ubuntu, connect to VFOSv5 as usual and check Backspace.
   If it behaves differently, compare `TERM`, `stty -a`, and
   `infocmp "$TERM"` with a session opened directly from GNOME Terminal.

## Reset Zellij sessions

Save any work in the panes, then quit Zellij.app. From Apple Terminal,
run these in order to stop the running sessions, clear saved sessions, and
verify the list before reopening Zellij:

```sh
zellij kill-all-sessions
zellij delete-all-sessions
zellij list-sessions
```

This clears sessions and keeps the Home Manager settings.

## Opt-in Codex sync

Use Git, Python 3.9+ and either macOS launchd or a Linux systemd user session.
Enrol each OS account independently. A normal Codex login leaves sync disabled.
Only enrol accounts that trust the skills and instructions published to this
repository's main branch. Updates to the installer itself require manual review.

For a standalone account with no existing Home Manager profile, run
`python3 scripts/np-codex enable` from this checkout. This uses the public
profile only. For private Markdown memory add `--private` during enrolment
after configuring SSH access to the private state repository for that account.
For HTTPS, first clone the private repository using that account's Git credential
helper into `~/.local/share/np-state` with the canonical HTTPS origin.
On Linux without a running user bus, the timer begins on the next login.

For an existing Home Manager installation first switch to the corresponding
sync profile to release the managed links. For example on Linux:

```sh
home-manager --extra-experimental-features 'nix-command flakes' switch --flake .#homelab-sync
python3 scripts/np-codex enable --private
```

On macOS substitute `mac-sync`. Open a new shell so the `np` shortcut selects
the right profile next time. The `c` shortcut requests a background refresh
if stale. A timer also refreshes every five minutes while the user service
runs. Start a fresh Codex session to pick up new instructions.

- `~/.local/bin/np-codex status` shows local versions and last successful sync.
- `np-codex sync` refreshes the cached public skills and global AGENTS.md,
  plus private notes when enabled. Existing local files take precedence.
  Offline sessions retain the last downloaded files.
- Edit public skills in the development checkout and publish reviewed changes
  to main. Keep machine-specific skills and secrets local. The sync process
  leaves Codex config.toml, login state, native databases and MCP credentials alone.
- Review changes in `~/.local/share/np-state/memory/` and run
  `np-codex save filename.md` to publish one approved note privately.
  Resolve dirty or divergent checkouts manually. The timer never uploads drafts.
- `np-codex disable` stops refreshes and removes the managed links. Local
  caches and notes remain. Run `np` again to restore Home Manager's default
  profile if applicable.
