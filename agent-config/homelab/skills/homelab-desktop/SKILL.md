---
name: homelab-desktop
description: Operate and troubleshoot scrungus's Ubuntu host desktop, Windows and Ubuntu XFCE libvirt VMs, Ableton UI control, and on-demand Windows audio capture. Use for this existing homelab setup, not generic Windows or music-production questions.
---

# Homelab desktop

Use the existing installation on `/home/scrungus`. The user connects from a Mac through Apple Screen Sharing over Tailscale. Windows runs in an XFCE viewer, and Ableton runs inside Windows.

Distinguish the host's XFCE session from the separate `ubuntu-xfce` guest introduced in December 2026. A request about an Ubuntu desktop may refer to either; inspect context and the domain inventory before targeting commands.

This skill records setup knowledge, not standing authorization to reinstall software, run activation tools, change projects, or restart sessions. Make the requested change and stop after relevant checks pass. The user dislikes unnecessary confirmations and continued tinkering after the requested outcome works.

## Establish current state

Paths and workflows below were established in October 2026; core launchers and service files were re-read on December 5, 2026. Running state, IPs, group membership, packages, and guest contents must be checked when relevant. Do not assume Ableton is still open or that a previous test proves current functionality.

- Linux user: `scrungus`, UID 1000; original host Ubuntu 24.04 LTS.
- Desktop: XFCE on TigerVNC display `:1`, system service `homelab-vnc.service`.
- Mac connection: `vnc://100.66.242.14:5901`, with Tailscale connected. The VNC password is separate from the Ubuntu password; do not read or expose its file.
- Windows domain: `windows11`, libvirt URI `qemu:///system`, launcher `/home/scrungus/bin/windows11`.
- Recording command: `/home/scrungus/bin/windows-record-audio 10`.

For desktop connectivity, theme/browser issues, hardware, or installation history, read [references/desktop.md](references/desktop.md).
For Windows viewing/control, audio capture, service recovery, and diagnostics, read [references/windows-audio.md](references/windows-audio.md).
For the separate Ubuntu XFCE VM, read [references/ubuntu-vm.md](references/ubuntu-vm.md).

## Operational boundaries

- Reuse the VM, viewers, audio service, and recording helper. Do not rerun setup scripts to perform ordinary UI tasks.
- Prefer read-only status and fresh screenshots before changing configuration. Reopening a viewer need not restart Windows or Ableton.
- In the original session, `sudo -n true` required a password even with unrestricted command access. Recheck rather than assuming root access. Never ask for a password in chat or install broad passwordless sudo rules. If a required system change is blocked, prepare the narrow command/script for the user to run locally.
- Use `sg libvirt -c '...'` when the process has stale supplementary groups but the user is already a member of `libvirt`. This uses existing group authorization.
- Desktop inspection and audio recording do not imply permission to change an Ableton set, save over projects, install plug-ins, or change playback. A diagnostic tone, if needed for the requested task, should be brief and restored to off.
- Report demonstrated capability precisely: screenshots and keyboard/mouse control work; audio can be recorded and analyzed on demand. Audio capture is not continuous listening, nor proof the current model can perceptually hear a file. Use an available audio-input capability if one exists; otherwise describe signal analysis as such.
- End-to-end testing originally captured five seconds of stereo audio at 48 kHz and detected Ableton's 440 Hz test tone. This did not benchmark latency, dropouts, arbitrary apps, or live musical performance.

## Architecture decisions

Windows-native UI automation and app/desktop capture belong in the Windows guest. Ubuntu is the preferred location for Linux tooling or GPU-heavy processing; XFCE itself is only the desktop shell. WSL2 inside the Windows VM adds nested virtualization and does not itself grant Linux code access to Windows capture APIs.

The current audio path is **Windows virtual speakers → SPICE viewer → private PulseAudio sink → WAV on Ubuntu**. It requires the viewer to remain connected. It does not install a Windows-native capture agent or stream sound through Apple Screen Sharing. If the user needs capture without a viewer, implement that as a separate requested change.

The RTX 4070 was kept on Ubuntu. Ordinary Windows viewing uses virtual graphics, not GPU passthrough. Do not detach the GPU from host workloads as a routine performance fix.
