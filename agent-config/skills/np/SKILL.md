---
name: np
description: Maintain the user's shared Home Manager configuration, agent skills, and Mac/homelab profiles; build or apply the appropriate profile and publish authorized changes. Use for this configuration repository or the user's np command, not unrelated Nix projects.
---

# Home Manager profiles

Work in the user's existing configuration checkout. Inspect its current path, Git remote, working tree, and `flake.nix` before editing. Locate the checkout rather than assuming the invoking shell is inside it. Never overwrite unrelated changes or update `flake.lock` incidentally.

The repository is `scrungus/np` on GitHub. The homelab checkout is `/home/scrungus/np`, with `/home/scrungus/home-manager` retained as a compatibility symlink. The Mac's intended checkout is `/Users/tyler/Documents/code/np`; its wrapper also accepts the previous `home-manager` directory until that machine is migrated. Recheck these paths when working in another environment.

## Configuration layout

- `flake.nix`: creates `homeConfigurations.mac` (aarch64-darwin) and `homeConfigurations.homelab` (x86_64-linux). Both import shared modules, `home.nix`, and their respective profile.
- `home.nix`: shared shell, state version, Codex invocation, and common settings. Do not change `home.stateVersion` merely because packages were updated.
- `profiles/homelab.nix`: scrungus, `/home/scrungus`; Ubuntu-specific paths and shell integration.
- `profiles/mac.nix`: tyler, `/Users/tyler`; Homebrew paths, Try Omarchy, and the Mac `np` wrapper.
- `modules/agent-tools.nix`: manages `.codex/AGENTS.md`, recursively links shared `.agents/skills`, and installs `zellij-share`.
- `agent-config/AGENTS.md`: shared agent instructions. The installed file is managed; edit the repository source.
- `agent-config/skills/<name>`: shared skills installed on both profiles, including this skill.
- `agent-config/homelab/skills/homelab-desktop`: homelab-only skill, declared explicitly in `profiles/homelab.nix`. Keep host-only content out of shared skills unless requested.
- `modules/terminal.nix`, `modules/editor.nix`, `config/`, `packages/`: terminal/editor configuration and supporting files. Consult relevant files and README before changing behavior.

## Editing and verification

Read the applicable agent instructions. The repository's Context7 rule requires current documentation for library/CLI configuration questions; use the prescribed resolve-then-docs workflow and never include secrets in queries. Existing file contents establish local conventions, not current upstream API guarantees.

1. Inspect `git status --short` and the relevant profile/module. Put changes at the narrowest appropriate scope. A homelab-only change should not enter the Mac profile via shared files.
2. For skills, copy the full skill directory, including referenced resources and UI metadata. Do not copy credential files, recordings, caches, VM disks, or machine state into the repo. Update the source rather than the installed Nix-store symlinks.
3. Nix Git flakes omit untracked files. Make newly added intended files visible with a scoped `git add -N <paths>` before a local flake build, or explicitly build a `path:` flake while developing. Do not stage unrelated files. Before a requested commit, stage the exact intended changes normally.
4. Run the available skill validator for skill changes, `git diff --check`, and build the relevant activation package. For platform-scoped changes, evaluate the other profile's affected option when useful; do not attempt a Darwin build on Linux without an appropriate builder.
5. Apply when the user has authorized activation. A successful build alone is not an applied configuration. After switching, verify the relevant deployed files/settings, then stop routine checks once the outcome is demonstrated.

Commands below assume the selected checkout is the working directory:

```sh
nix --extra-experimental-features 'nix-command flakes' build '.#homeConfigurations.homelab.activationPackage' --no-link
home-manager --extra-experimental-features 'nix-command flakes' switch --flake '.#homelab'
```

For Mac use the `mac` output. If the Home Manager executable is unavailable, the repository documents bootstrapping with the locked `home-manager` input. Prefer locked inputs to arbitrarily fetching another revision.

## Activation details

`home.file` entries with `recursive = true` install individual file symlinks while allowing sibling unmanaged directories. The shared `.agents/skills` tree and homelab's `.agents/skills/homelab-desktop` entry coexist because the shared source does not contain that skill. Inspect the resulting home-files tree if adding overlapping targets; do not rely on one declaration silently overriding another.

When adopting an unmanaged file, compare it with the repository copy first. A unique `-b <backup-suffix>` on `home-manager switch` preserves colliding files. Avoid broad `force = true` or deleting local skill directories to force activation. Identical existing files were successfully replaced by managed links during the homelab migration.

The user-facing `np` command has platform-specific behavior:

- Homelab: switches its profile without restarting Zellij.
- Mac: the current wrapper switches its profile, then stops all Zellij sessions and opens a new window. For agent-driven activation, prefer calling `home-manager ... switch` directly unless session restart is part of the requested action. Do not casually invoke the Mac wrapper during active work.

Existing shells can retain old aliases after activation. Source a fresh shell configuration or use the explicit command; do not restart user sessions just to refresh an alias.

## Publishing and renaming

Commit and push when requested or already authorized in the active task. Review the diff, stage only intended files, use a descriptive commit message, push without force, and report the resulting commit. If upstream has advanced, inspect and reconcile safely rather than overwriting it.

For an authorized repository rename, account for the GitHub repository, local directory, Git remote, profile aliases, docs, and external checkouts. Update repository-name/path references without renaming the upstream `nix-community/home-manager` dependency or the `home-manager` executable. A temporary compatibility symlink can preserve old shell paths on the local machine; don't claim other machines were migrated without access. Verify the upstream name and final remote after the rename.
