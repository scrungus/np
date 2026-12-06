# Desktop and host reference

## Established configuration

- Original hardware: AMD Ryzen 9 7950X (16 cores/32 threads), approximately 64 GB RAM, NVIDIA RTX 4070 12 GB plus AMD integrated graphics. AMD-V, `/dev/kvm`, and IOMMU groups were present. Recheck available RAM/disk before provisioning anything; old free-space figures are not capacity guarantees.
- Original wired LAN address: `192.168.0.67/24`; Tailscale address: `100.66.242.14`. Use current `ip -brief address` and `tailscale ip -4` when diagnosing connectivity.
- VNC binds only to the Tailscale IPv4 address, port 5901. The LAN IP is not the configured VNC endpoint. No router port forwarding is required.
- XFCE startup file: `/home/scrungus/.config/homelab-vnc/xstartup`, using `dbus-run-session -- startxfce4` after unsetting inherited session variables.
- VNC service: `/etc/systemd/system/homelab-vnc.service`; password file: `/home/scrungus/.config/homelab-vnc/passwd` (secret).
- xrdp/xorgxrdp were initially installed, then replaced by VNC. RDP port 3389 is not the intended current connection method.

Read-only checks:

```sh
systemctl status homelab-vnc.service --no-pager
ss -ltn 'sport = :5901'
tailscale ip -4
ls -lt /home/scrungus/.vnc
```

The original log is `~/.vnc/high-end-machine:1.log`; find the actual current filename rather than assuming the hostname.

## TigerVNC option-order pitfall

Ubuntu's TigerVNC wrapper resets its localhost option when processing `-interface`. Place `-localhost no` **after** `-interface`:

```text
tigervncserver :1 -fg -interface 100.66.242.14 -localhost no -UseIPv6=0 -SecurityTypes VncAuth ...
```

The reverse order produced an apparently healthy XFCE session listening only on `127.0.0.1:5901`. Check the actual socket, not merely `systemctl is-active`. `tigervncserver ... -dry-run` reveals the final Xtigervnc arguments. VncAuth is carried over encrypted Tailscale; do not broaden the bind address as a casual connectivity fix.

## Session environment

The VNC desktop has its own D-Bus session. To launch a GUI into it, obtain only relevant variables (`DISPLAY`, `DBUS_SESSION_BUS_ADDRESS`, `XDG_RUNTIME_DIR`) from the running user's `xfsettingsd` environment. Do not dump the entire environment, which can contain unrelated secrets. Use `XAUTHORITY=/home/scrungus/.Xauthority` when needed.

The desktop's private D-Bus is different from the systemd user-manager bus. For user services use:

```sh
DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus systemctl --user status windows-audio.service
```

The original user had `Linger=no`. Audio-service persistence depends on a running user manager and `/run/user/1000`; do not claim unattended boot operation without testing it. Do not restart the VNC session merely to refresh group membership when `sg` suffices.

## XFCE theme and browser

- Fluent source: `/home/scrungus/Fluent-gtk-theme` (upstream `https://github.com/vinceliuice/Fluent-gtk-theme`).
- Installed variants: `~/.themes/Fluent`, `Fluent-Light`, `Fluent-Dark`.
- Select both **Settings → Appearance → Style** and **Settings → Window Manager → Style**. Changes normally apply immediately; reopen individual apps if necessary.
- The theme changes GTK controls and window borders, not icons, wallpaper, or panel layout. GNOME-specific screenshot effects do not imply equivalent XFCE features.
- The installer needed `sassc` even though prebuilt CSS existed. A successful-looking exit/message was insufficient: check that GTK CSS files are nonempty. A local compiler was unpacked under `~/.cache/fluent-build/root`; do not assume that cache still exists.
- GTK2 compatibility packages suggested were `gtk2-engines-murrine` and `gnome-themes-extra`; verify whether installed before recommending them again.
- Firefox was installed from Mozilla's tarball in `~/.local/opt/firefox`, with desktop entry `~/.local/share/applications/firefox-local.desktop` and XFCE helper `~/.local/share/xfce4/helpers/firefox-local.desktop`.
- `~/.config/xfce4/helpers.rc` selects `WebBrowser=firefox-local`; HTTP/HTTPS MIME defaults were also set. The original “default web browser: input/output error” meant no browser was installed, not disk failure.

## Historical scripts and logs

Setup files, if still present:

- `~/setup-remote-desktop.sh` — old xrdp setup; obsolete for current access.
- `~/setup-screen-sharing.sh` — TigerVNC setup.
- `~/setup-windows-vm-host.sh` — virtualization packages/network setup.
- `~/create-windows-vm.sh` — initial VM creation; do not rerun against the existing domain.
- `~/terminal-session.logs` — user-created terminal transcript; inspect a bounded tail when requested and avoid exposing unrelated contents.

On Ubuntu, terminal logging used `script -af ~/terminal-session.logs`; the macOS `script -aqF` options failed there.
