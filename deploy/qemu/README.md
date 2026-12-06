# Independent Windows VM (phase 1)

[简体中文](README.zh-CN.md) · [Client installation](../../client/docs/INSTALL.md#linux-qemu) · [Acceptance](ACCEPTANCE.md) · [Game transfer](GAME-TRANSFER.md)

This definition uses dockur/windows 6.06, pinned by digest. It runs QEMU/KVM, Windows, TPM and a basic authenticated noVNC console in one manually started container, independent of the Ubuntu client. It reuses an existing Windows 11 Professional installation; it is not an automatic new installation or disk conversion tool. Do not start two QEMUs against the same disk. The ISO, disk, TPM, firmware variables, MAC and private environment belong outside Git.

## Resources and preparation

The shipped desktop smoke configuration is **4 vCPU / 4 GiB guest RAM**, with a 6 GiB container limit, no additional swap, 512 PIDs and 256 MiB shared memory. This is not a game-resource acceptance. For the manual game profile (8 vCPU / 6 GiB guest, 8 GiB container ceiling), first measure actual host available memory, swap pressure, other service peaks and free disk; reserve host/control-plane headroom. Limits do not reserve memory. Do not allocate all host CPU/RAM.

The existing disk contract is a **220 GiB qcow2** at `storage/data.qcow2`, with its original `windows_secure.vars`, `windows_secure.tpm`, firmware ROM, MAC and other storage metadata preserved together. Never infer reinstall permission from a missing container. Before the first deployment switch, shut down the guest normally and back up its small identity/config files in a private location; a qcow2 checkpoint alone does not back up TPM/NVRAM. Never restore a disk snapshot against mismatched TPM/NVRAM. Disk deletion, replacement, partition changes or expansion need a separate checked plan.

Copy `runtime.env.example` to a private 0600 `runtime.env` and resolve its absolute paths. Supply the preserved `windows.env` (0600) with the existing username/password. Create `frames/` alongside `storage/` and `control/`; only the trusted IO group needs write/execute access (2770) to control, frame and log directories. Parent runtime remains 0700. The default IO GID is 1000; align the QEMU group and client supplemental group if your host differs. Verify free space, `/dev/kvm`, no competing VM, the fixed image, HAPI/SSH/Tailscale and original services before startup.

```bash
export LUMINE_VM_ENV=/absolute/private/runtime.env
deploy/qemu/vm.sh start
deploy/qemu/vm.sh status
# Stop client first, save guest work, then request normal guest shutdown:
deploy/qemu/vm.sh stop
```

`vm.sh start` refuses a missing disk/identity contract. `stop` uses QGA to request normal Windows shutdown, waits up to 120 seconds and refuses to force-stop a guest that has not exited. It first refuses a running named client. Prefer the Windows Start → Shut down menu or trusted QGA shutdown, wait for an exited container, and inspect before any further action. Do not use `down -v`, force-remove the VM, delete storage, or bypass a stuck guest by repeated restarts.


Close every SPICE viewer before shutdown (for an already-running local window, use `deploy/qemu/local-console.sh stop`) and verify that QMP `query-spice` has no channels. On this host, QEMU 11.1.1/libspice-server 0.15.2 crashed in `spice_server_destroy` with exit 139 while a viewer remained connected, after Windows had completed shutdown. Closing the viewer first produced `guest-shutdown` and exit 0 with the same configuration; see [upstream issue 2265](https://github.com/dockur/windows/issues/2265). The current stop script checks only that the container is no longer running: its success message does not prove exit 0. Also check `docker inspect --format '{{.State.ExitCode}}' lumine-windows`, and retain logs on failure instead of force-stopping or repeatedly restarting. This is a shutdown-order workaround; the binaries were not upgraded.

## Console and local management

The console binds **127.0.0.1:8006** and requires the existing guest username/password. It has no public/LAN binding by default. On a management PC, use an existing authorized SSH connection to the host:

```bash
ssh -N -L 8006:127.0.0.1:8006 <host-user>@<host-address>
```

Open `http://127.0.0.1:8006/` on that PC. Read the password locally from the restricted `windows.env`; do not paste it into chat, Git or command arguments. Existing Tailscale/SSH access remains the human management path. Host loopback port 13389 is an RDP mapping, not a tested RDP login. No LAN relay or new firewall rule is required.

QMP/QGA Unix sockets live only in `control/`. QMP can fully control the VM and QGA can execute privileged guest commands; trust the local tools/client that receive this directory. Do not expose them over TCP or mount the Docker socket. Basic host interfaces:

```bash
export QEMU_QMP_SOCKET=/absolute/private/runtime/control/qmp.sock
export QEMU_QGA_SOCKET=/absolute/private/runtime/control/qga.sock
python3 deploy/qemu/qmp.py status
python3 deploy/qemu/qmp.py screenshot /control/inspection.png
python3 deploy/qemu/qga.py
```

The screenshot command deliberately saves an inspected image; remove that exact file when no longer needed. Connecting/disconnecting these tools does not restart Windows. The runtime root cannot be made read-only with this upstream installer: it requires root, and QEMU/swtpm also run as root. Capabilities are explicitly reduced to CHOWN/DAC_OVERRIDE/SETUID/SETGID, with no-new-privileges and scoped mounts; no privileged mode, host networking, TUN/NET_ADMIN or host-root mount is used. Only `/dev/kvm` is passed in the base configuration. The non-root client is a different container.

## Display and GPU boundary

`WIDTH`/`HEIGHT` advertise a 1920×1080 virtual display; Windows must also select this mode. QMP `screendump` and noVNC capture **virtual graphics only**. They cannot see an independent passed-through NVIDIA display. Phase 1 does not ship a guest GPU capture bridge and does not deploy passthrough in its base configuration. A real GPU/game phase must prove a live 1080p game image from the same output being controlled before model input.

On a single-GPU host, passthrough conflicts with host inference. Do not overlay a VFIO device definition while the host driver holds it. Follow the host's current approved handoff procedure: inspect exact PCI functions/IOMMU group and holders, preserve original bindings/service states, record the planned pause, gracefully stop only approved consumers, bind only those functions, and retain HAPI/SSH/Tailscale. After guest shutdown, wait for devices to reappear, restore original drivers/overrides/power state and previously running services, and verify a real host GPU request. Prior FLR/re-enumeration issues mean repeated switching is not proven; no automatic switch, BIOS/GRUB changes, boot-time GPU binding or permanent manager is installed here.

## Host desktop and local monitoring

On a hybrid laptop, the internal panel may be wired to Intel while NVIDIA is passed through. Check the live DRM connector and PCI paths before stopping the desktop. Keep GNOME rendering on the integrated GPU, inspect NVIDIA device holders before every handoff, and stop only conflicting consumers. A previous handoff having stopped GDM does not mean the Intel desktop must remain stopped. Compositor selection does not change PCI binding or reserve NVIDIA against CUDA/VFIO.

For this host, restoring the Intel desktop while Windows retained NVIDIA succeeded. An auto-fitting native Unix-socket VNC viewer also displayed the current 1080p virtual framebuffer, but the user observed tearing and chose **VNC for remote control only**. The local experiment was stopped and its temporary listener removed; it is not the local game-monitoring solution. No BIOS/MUX change, new guest display driver or Windows restart was needed.

For physical HDMI output, connect a monitor and inspect which adapter Windows detects. An HDMI port wired to the passed-through GPU can display Windows directly while Ubuntu retains its Intel panel. Port routing must be verified on the actual machine. This host's HDMI test still detected no connected NVIDIA display after one authorized normal restart; it is not accepted. If the game moves to that NVIDIA output, QMP/noVNC still capture the virtual display: keep the model client stopped until the new capture path is validated. Internal-panel viewing of a separate GPU output would require another capture path, such as [Looking Glass](https://looking-glass.io/docs/B7/requirements/); that is not deployed here.

Close viewers and record VNC connections before performance measurements. Local Unix-socket viewing avoids LAN image transport but still consumes CPU and memory bandwidth. The LAN relay only forwards bytes; encoding is negotiated by VNC. Model JPEG uploads also use the LAN, independently of any console. Earlier throughput data is not an observer-free baseline or a VNC-on/off gameplay comparison.

<a id="native-local-console"></a>

## Native local SPICE console

The optional console shows QEMU's **virtual framebuffer** in a native Linux window, using a private Unix socket. NVIDIA-rendered game frames are visible when Windows presents them on that virtual screen, as in the accepted VirtIO game path. A separate NVIDIA scanout needs its own capture path. The existing container lacks GTK/SDL; the host viewer uses its compiled SPICE support without rebuilding QEMU or installing a guest display driver.

Install the distribution's `spice-client-gtk` package on the Linux desktop, which provides the native `spicy` viewer (tested Ubuntu version 0.42-4build1). The launcher uses `GDK_BACKEND=x11` for this viewer only; a Wayland desktop needs its existing XWayland display. The desktop session itself is unchanged. After stopping the client, saving guest work and **normally shutting down Windows**, add `WINDOWS_VM_LOCAL_CONSOLE=spice` to the private `runtime.env` (default `off`). Then:

```bash
export LUMINE_VM_ENV=/absolute/private/runtime.env
deploy/qemu/vm.sh start
deploy/qemu/local-console.sh start
deploy/qemu/local-console.sh status
# Close only the native window; Windows keeps running.
deploy/qemu/local-console.sh stop
```

Use `vm.sh` to select this option; a direct Compose call does not generate the SPICE arguments. Window start/stop never starts, stops or recreates Windows. It is a manual, non-root desktop application in a transient user unit, limited to 384 MiB / one CPU / 64 tasks; it does not start at login or boot. The window starts outside full screen so its native menu stays visible; maximize it with the title bar if needed. View → Fullscreen or Shift+F11 toggles full screen, which hides the menu. Automatic guest resizing is disabled, preserving the selected guest resolution.

**Options → Disable inputs** is checked on every new launch: pointer motion, clicks, scrolling and keyboard input from this viewer are blocked while QMP client input remains available. To control Windows manually, stop the client first and uncheck this native option; recheck it to return to viewing only. Release held keys/buttons before switching. The option only affects this local viewer, and does not stop the client or arbitrate other consoles. The launcher resets its dedicated private `local-console-config/spicy/settings` before each new viewer process, even if manual input was previously enabled; it does not change your global viewer preferences. Calling `start` while the window is already running leaves its current input mode unchanged.

The SPICE socket is `control/spice.sock`, private to the trusted IO owner/group, with no TCP port or extra container graphics mount. Clipboard, guest file transfer, viewer USB redirection and viewer audio are disabled. Server image/video compression is off and display updates are capped at 30 Hz; these are console settings, separate from the model's 5 FPS sampling and 30 Hz action slices. Local memory/CPU work remains. Existing authenticated VNC stays available for remote access.

To disable the channel, stop the local window and client, save work, normally stop Windows, set `WINDOWS_VM_LOCAL_CONSOLE=off`, and start Windows again. Keep the existing disk/TPM/firmware and GPU profile; no reinstall or driver rebind is required. Closing the window alone leaves the private server channel available for reopening.

If only the local window disappears, inspect `journalctl --user -u lumine-local-console.service --since today`. GTK 3.24.52's Wayland event source prints `Error flushing display: Resource temporarily unavailable` and immediately exits with status 1 when a nonblocking flush returns EAGAIN. The viewer-only X11 selection bypasses that code path; it does not add an automatic restarter. See [GTK source](https://github.com/GNOME/gtk/blob/3.24.52/gdk/wayland/gdkeventsource.c#L59-L63) and [Wayland flush semantics](https://wayland.freedesktop.org/docs/html/apb.html). A collected transient unit may show `LoadState=not-found` with default `Result=success`; the journal retains its actual exit status.

If Windows and the client also exit, check the container state and kernel OOM log instead of assuming another viewer error. Host-wide OOM can kill QEMU below its container limit. On this 16-GB-class host the earlier 8-GiB guest was reduced, with user approval, to 6 GiB after such a failure; the container ceiling is now 8 GiB. Inspect real host headroom and swap pressure before restarting. Never increase the limit to treat global OOM, delete guest state or automatically rebind the GPU. [Measured failures and recovery](ACCEPTANCE.md) distinguish these cases.

## Manually selected game profile

`compose.game.yaml` adds **8 vCPU / 6 GiB guest RAM**, an **8-CPU / 8 GiB container ceiling**, and exactly two reviewed VFIO PCI functions. It retains the original disk, firmware, TPM, virtual display, authentication and private management sockets. The base definition stays at 4 vCPU / 4 GiB.

After an explicitly authorized host handoff has stopped conflicting host GPU consumers and bound the reviewed functions to `vfio-pci`, set these values in the private `runtime.env` (replace the PCI addresses/group for that host):

```dotenv
WINDOWS_VM_PROFILE=game
WINDOWS_VM_GPU_PCI=0000:01:00.0
WINDOWS_VM_AUDIO_PCI=0000:01:00.1
WINDOWS_VM_VFIO_GROUP=16
```

`vm.sh` selects the overlay from this profile. Before starting an exited game VM it requires at least 8 GiB host available memory, the exact two-device isolated IOMMU group already on VFIO, the VFIO node and the existing guest identity/disk contract. It never stops host services or rebinds PCI devices itself. Merely setting profile values is not permission to perform a host handoff. Inspect any already running VM separately: `start` reports its status instead of recreating it.

Normal `vm.sh stop` shuts down Windows only; it **does not return the GPU or restart host inference**. To return to desktop mode, first stop the client and shut down Windows, follow the host's recorded manual recovery procedure to restore original drivers/overrides/power and services, restore `WINDOWS_VM_PROFILE=desktop`, then start Windows and verify host GPU service recovery. Do not change BIOS/GRUB, delete storage, or detach a live guest's GPU. The host-specific one-shot handoff state/rollback stays private; this overlay is not an automatic mode manager.

Windows detecting a working NVIDIA driver does not establish a game output or capture path. QMP/noVNC still sees the virtual display; a passed-through game output must be demonstrated separately before model input.

## Activation

Guest activation is independent of boot/capture/input tests. An optional, properly licensed OEM firmware experiment must use a read-only restricted ACPI MSDM table via QEMU `-acpitable`, with the guest shut down first. Never display/export a product key into Git, logs, image layers or CLI arguments; use Windows licensing APIs in process if attempting activation. Host OEM edition and transfer eligibility may differ from guest Professional. Failure is nonblocking; do not downgrade, reinstall or erase the guest to force activation. The acceptance record states what was actually attempted. `compose.oem.yaml` is an optional overlay requiring an exact `WINDOWS_OEM_TABLE` path; leave it out of normal startup after the experiment.

<a id="acceptance"></a>

## Synthetic desktop acceptance

Stop other client/console input, use a logged-in **test desktop**, and review `GuestSmoke.cs` first. It has no network access and records only synthetic input. The runner refuses an existing test source, compiles it inside Windows using existing .NET components, opens the executable once in the current interactive session and removes its exact process/files in `finally`; it creates no scheduled task or policy override. The window also exits after ten minutes. The guest remains at 1080p after the test.

```bash
python3 deploy/qemu/acceptance.py \
  --runtime /absolute/private/windows-vm \
  --deploy-env /absolute/private/client-deploy.env \
  --report-prefix phase1-acceptance-001 \
  --synthetic-desktop-confirmed
```

It checks actual client-container DNS, read-only model health/routing, fresh 1080p BGR colors, 720p model preprocessing, six-slice execution, guest-received keyboard/buttons/relative motion/wheel, exception cleanup, real Docker SIGTERM, key state after release, and unchanged VM container identity/guest boot. The private result is `evidence/phase1-acceptance.json`. The runner does not send model `/reset` or chat requests. Host termination, a lost management connection or SIGKILL can still require manual cleanup of the exact synthetic process and known files. Do not run it on a desktop containing unsaved user work. [Acceptance details](ACCEPTANCE.md) distinguish desktop support from game/model validation.

## Recovery

Normal client stop/rebuild never touches Windows. After hard client failure, stop the old owner, invoke `client/scripts/client.sh release`, inspect the console, then reconnect. For a deployment rollback, stop the client and shut down Windows normally, select the previous reviewed Compose definition, and reuse the same complete persistent guest state. Do not restore small identity backups onto a guest that has since changed its disk state without an offline consistency plan. Persistent storage is never removed by the supplied scripts.

A killed client may leave its last private `lumine-<UUID>.ppm` temporary frame. After stopping the old owner, inspect and remove that exact file if needed; do not delete the shared directory or guest data. The synthetic runner cleans only new UUID frames from its own test window.
