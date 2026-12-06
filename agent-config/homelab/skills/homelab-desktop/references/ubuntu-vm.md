# Separate Ubuntu XFCE VM

Introduced December 5, 2026. Provisioning completed with no cloud-init errors; a password login reached XFCE, and Firefox was installed. This guest is distinct from both the Ubuntu host's XFCE/VNC session and the Windows VM. Check live provisioning and desktop state rather than assuming successful boot implies the desktop is ready.

- Domain: `ubuntu-xfce`, URI `qemu:///system`.
- Initial allocation: 4 vCPUs, 6 GB RAM, 50 GB expandable qcow2 disk.
- OS: Canonical Ubuntu 24.04 cloud image, verified against the GPG-signed SHA256SUMS using Ubuntu's installed cloud-image keyring; XFCE added through cloud-init.
- Disk: `/var/lib/libvirt/images/ubuntu-xfce.qcow2`.
- Virtual hardware: KVM/Q35, UEFI, VirtIO disk/network/video, ICH9/SPICE audio, QEMU guest-agent and SPICE agent channels.
- Networking: `default` libvirt NAT; discover the current IP with `virsh domifaddr`. No public forwarding or guest Tailscale connection was configured during creation.
- Launcher: `/home/scrungus/bin/ubuntu-xfce`; menu entry **Ubuntu XFCE VM**. Run with the host XFCE display/session environment.
- Guest login: `scrungus`. Password is in the private host file `/home/scrungus/.local/share/ubuntu-xfce-vm/login.txt`. Do not print credentials during diagnostics or put their contents in this skill.
- Dedicated host SSH key: `~/.ssh/ubuntu-xfce-vm_ed25519`; guest SSH password authentication disabled. Sudo inside the guest requires its user password.
- Dedicated known-hosts file: `~/.local/share/ubuntu-xfce-vm/known_hosts`.
- Provisioning files: `~/.local/share/ubuntu-xfce-vm/`; do not rerun `create.sh` against the existing domain. Cloud-init seed is attached as `ubuntu-xfce-seed.iso`.

Useful checks:

```sh
sg libvirt -c 'virsh -c qemu:///system domifaddr ubuntu-xfce'
sg libvirt -c 'virsh -c qemu:///system screenshot ubuntu-xfce /tmp/ubuntu-xfce-current.png'
```

Use the discovered address with:

```text
ssh -i /home/scrungus/.ssh/ubuntu-xfce-vm_ed25519 -o IdentitiesOnly=yes -o BatchMode=yes -o UserKnownHostsFile=/home/scrungus/.local/share/ubuntu-xfce-vm/known_hosts scrungus@GUEST_IP
```

Inside the guest, inspect `cloud-init status --long`, `systemctl is-active lightdm qemu-guest-agent`, and `/var/log/cloud-init-output.log` as needed. Snap download progress contains carriage returns; normalize them and inspect only a bounded tail. A changed SSH host key needs investigation, not disabling host-key validation.

Cloud-init installs XFCE, Xorg, LightDM, the GTK greeter, Firefox, PulseAudio, spice-vdagent and qemu-guest-agent, then enables the graphical target. `.dmrc` and LightDM select the XFCE session. This VM uses a password-protected desktop login; no autologin was configured. Firefox installs via Ubuntu's snap package, which may prolong first boot.

The Windows-specific audio capture helper does not automatically capture this VM. Treat requests for Ubuntu guest recording or direct Mac access as separate configuration tasks.
