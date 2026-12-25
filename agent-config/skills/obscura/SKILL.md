---
name: obscura
description: Test a web UI in the Obscura headless browser. Use for frontend changes, responsive layout checks, local preview screenshots, JavaScript interactions and reproducing UI bugs, especially when the user requests Obscura. Keep existing project browser tests for release validation.
---

# Test a UI with Obscura

Use the [Obscura](https://github.com/h4ckf0r0day/obscura) rendering build. The
sibling [launcher](scripts/obscura.py) verifies and caches the CLI and worker
on first use. It needs Python 3 and curl on macOS or Linux (ARM64 or x86-64).
Use the actual directory containing this SKILL.md if installed under a custom
Codex home. Keep output outside the checkout.

```sh
skill="$HOME/.agents/skills/obscura"
# For a standalone assistant, use "$CODEX_HOME/skills/obscura" instead.
browser() { python3 -I "$skill/scripts/obscura.py" "$@"; }
browser --version
shots=$(mktemp -d)
```

## Exercise the change

Start the project's preview using its documented command. Use the real port
it prints. Only enable private networking for trusted local or internal pages
within scope. This flag also permits requests to other private addresses.
Omit it on public sites. Use fixtures or a test account for state changes.

```sh
url=http://127.0.0.1:5173/
OBSCURA_SHOT_W=390 OBSCURA_SHOT_H=844 browser --allow-private-network fetch "$url" \
  --eval 'JSON.stringify({width:innerWidth,content:document.documentElement.scrollWidth})' \
  --screenshot "$shots/mobile.png"
OBSCURA_SHOT_W=1440 OBSCURA_SHOT_H=900 browser --allow-private-network fetch "$url" \
  --screenshot "$shots/desktop.png"
```

Inspect both PNGs. Check the intended page loaded, then look for clipped text,
horizontal overflow, focus visibility, unreadable contrast and unreachable
controls. For reported bugs, reproduce the relevant state before and after
the fix. Use a selector from the app and assert an observable result.
For example, test a local disclosure control in a single navigation.

```sh
browser --allow-private-network fetch "$url" \
  --eval '(()=>{const b=document.querySelector("button[aria-expanded]"); if(!b)throw Error("missing disclosure"); const before=b.getAttribute("aria-expanded"); b.click(); return JSON.stringify([before,b.getAttribute("aria-expanded")])})()' \
  --screenshot "$shots/expanded.png"
```

Each fetch opens a new page. For async flows, keyboard input, focus and real
pointer events, use the project's browser harness or an isolated Obscura CDP
session (`browser serve --help`). A DOM click alone cannot prove hit testing.
Use app-specific readiness signals. Compare the DOM state to the actual PNG.
A native dialog can match `dialog[open]` while the capture still shows the
underlying page. If they disagree, repeat the interaction in the target
browser and inspect its screenshot before filing a bug or calling it fixed.
Confirm engine-sensitive findings such as
WebGL, native input, auth redirects or font rendering in the target browser.

Clean up servers you started. Report what you exercised, actual outcomes and
unverified states. Avoid exposing cookies, tokens or private page contents
in logs or screenshots. See the [upstream skill](https://github.com/h4ckf0r0day/obscura/blob/v0.2.9/skills/obscura/SKILL.md)
for additional CLI, CDP and MCP workflows.
