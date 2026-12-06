# Windows VM control and audio

## Topology and current assets

XFCE runs directly on the Ubuntu host in a virtual VNC display; it is not a VM. The separately virtualized Windows guest appears in a viewer on that desktop. Check `virsh list --all` for additional VMs rather than treating this inventory as exhaustive forever.

Windows domain `windows11` uses `qemu:///system`. Its initial configuration was KVM/Q35, 8 vCPUs, 12 GB RAM, a 100 GB thin-provisioned qcow2 disk, UEFI/Secure Boot, emulated TPM 2.0, SATA storage, e1000e networking, QXL graphics, ICH9 audio, and SPICE. GPU passthrough is not configured. Clipboard sharing, file transfer, and the guest-agent channel were disabled initially.

- Disk: `/var/lib/libvirt/images/windows11.qcow2`.
- Network: libvirt `default` NAT, originally `192.168.122.0/24`; guest IP is dynamic.
- Launcher: `/home/scrungus/bin/windows11`; Applications menu entry **Windows 11 VM**.
- Creation script: `/home/scrungus/create-windows-vm.sh` is historical, not a launcher.

```sh
sg libvirt -c 'virsh -c qemu:///system list --all'
sg libvirt -c 'virsh -c qemu:///system domifaddr windows11'
sg libvirt -c 'virsh -c qemu:///system dumpxml windows11'
```

The guest came from user-selected modified Windows/Office media under `/local-downloads`, a symlink into Kubernetes storage. The original image enabled passwordless Administrator autologin; verify current accounts before enabling remote guest access. Windows later reported licensed. This history does not establish the image's integrity or authorize future activation operations. Do not rerun installation or activation scripts as maintenance.

## View and control

Launch `/home/scrungus/bin/windows11` with the XFCE session's display and D-Bus environment. It starts the private audio service, exports its PulseAudio socket, refreshes the libvirt group with `sg`, starts the domain if needed, and opens virt-viewer. Avoid duplicate viewers.

Take a screenshot and inspect it with the available image-viewing tool:

```sh
sg libvirt -c 'virsh -c qemu:///system screenshot windows11 /tmp/windows11-current.png'
```

Check screenshot command success before viewing the file; otherwise an old screenshot may look like current state. Use temporary filenames for artifacts. VM screenshots show the guest, not the XFCE host.

Send keyboard input:

```sh
sg libvirt -c 'virsh -c qemu:///system send-key windows11 KEY_LEFTCTRL KEY_COMMA'
```

This opens Ableton Settings when Ableton has focus. Take a fresh screenshot to verify focus and the result. Do not queue dependent UI actions without observing intermediate state.

For precise mouse input use `virsh qemu-monitor-command windows11` with QMP `input-send-event`. Absolute events use `axis: x/y` and integer coordinates 0–32767. Derive values from current screenshot dimensions using `round(pixel * 32767 / (dimension - 1))`. Send movement first, pause briefly, then left-button down and up with approximately 150 ms between them. A single instant down/up batch was unreliable in Ableton.

`~/.cache/vm-inspect/type-vm.py` was created as a narrow QMP typing helper. Inspect it before reuse: it supports only a limited character map and assumes a compatible keyboard layout. Cache files may disappear. Long encoded PowerShell commands were unreliable in Windows Run; use a short launcher command or type into a real shell instead.

## Private audio path

Windows speakers → SPICE virt-viewer → private PulseAudio `windows_capture` sink → `windows_capture.monitor` → ffmpeg WAV recording.

The viewer must remain open and connected. Closing it removes this audio path without stopping Windows. ASIO/exclusive output or another endpoint may bypass the capture path. Ableton originally used MME/DirectX and virtual High Definition Audio speakers; do not change drivers/buffers without need. Recorded output is not microphone capture, MIDI capture, or a Windows-native recording agent.

- User service: `windows-audio.service`.
- Unit: `~/.config/systemd/user/windows-audio.service`.
- Audio configuration: `~/.local/share/windows-audio/default.pa`.
- Local runtime packages: `~/.local/share/windows-audio/runtime`.
- Socket: `unix:/run/user/1000/windows-audio/native`.
- Recordings: `~/Recordings/windows`.

The service uses Ubuntu PulseAudio packages unpacked in user space. Its library search path includes `runtime/usr/lib/x86_64-linux-gnu`, that directory's `pulseaudio` subdirectory, and `runtime/usr/lib/pulse-16.1+dfsg1/modules`. Omitting the module directory caused a missing `libprotocol-native.so` error. Missing dependencies encountered were `libltdl7` and `libspeexdsp1`. Prefer the existing unit to reconstructing these settings.

Diagnostics:

```sh
DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus systemctl --user status windows-audio.service --no-pager
PULSE_SERVER=unix:/run/user/1000/windows-audio/native \
  /home/scrungus/.local/share/windows-audio/runtime/usr/bin/pactl list short sink-inputs
```

After starting the service, allow the socket to become ready before treating one immediate connection-refused result as a persistent fault. Audio is confined to a user-private Unix socket, not a public TCP server.

Record a requested clip:

```sh
/home/scrungus/bin/windows-record-audio 10
```

The helper accepts 1–120 seconds and optional `--output /absolute/path.wav`. It records 48 kHz stereo PCM16, refuses to overwrite an existing file, and checks for a connected audio stream. It does not start Ableton playback. An existing stream or nonempty WAV alone does not prove audible signal.

For verification, inspect duration, peaks, RMS and (when meaningful) spectrum. The original end-to-end test used Ableton Settings → Audio → Test Tone at 440 Hz and -36 dB, recorded five seconds, confirmed a dominant 440 Hz component, and restored the tone to off. A crude zero-crossing estimate was inaccurate; do not treat it as proof of pitch shift. Silence may reflect stopped playback, a muted output, routing, or an absent viewer.

The helper supports signal analysis and generating clips for an available audio-input tool. Do not equate it with continuous live hearing or sound playback on the Mac through Apple Screen Sharing.
