<h1 align="center">Client Installation Guide</h1>
<p align="center">From dependency setup to running your game, in five steps.</p>
<p align="center"><strong>English</strong> · <a href="INSTALL.zh-CN.md">简体中文</a></p>
<p align="center"><a href="../../README.md#quick-start">Quick start</a> · <a href="../README.md">Client</a> · <a href="CONFIGURATION.md">Configuration</a> · <a href="../../server/docs/INSTALL.md">Server installation</a></p>

<a id="linux-qemu"></a>

## Linux / QEMU installation

Use a separate Windows VM and a separate client container; do not rebuild the root server image. The shipped QEMU definition reuses an already installed secure-boot/TPM guest. See [VM preparation and resource checks](../../deploy/qemu/README.md) before starting it. The supplied VM defaults to **1920×1080**. QMP also supports **2560×1440** when advertised by the virtual display (for VirtIO, `VGA=virtio,xres=2560,yres=1440` can expose it). Select and verify the actual Windows mode and QMP image size before starting the client; changing only the game window is insufficient. Keep the resolution fixed during capture. The synthetic desktop acceptance script still uses 1080p.

1. Copy `client/deploy.env.example` and `client/.env.example` into a private directory outside the checkout. Set permissions to 0600. Set `WINDOWS_VM_RUNTIME`, `LUMINE_CLIENT_ENV`, `LUMINE_IO_GID` and your LAN DNS in the deployment file. In the model file set `MODEL_API_URL=http://<model-host>.lan:8000/v1/chat/completions`; retain `.lan` in `NO_PROXY` and `no_proxy`. No remote service changes are made.
2. The VM runtime must contain its existing `storage/`, private `windows.env`, and `control/`; create a separate `frames/` directory. `/logs` uses the `lumine-client-logs` named volume with non-root permissions prepared by the image. QEMU and client must see the same frames directory as `/frames`. Give the trusted host IO group write/execute access to `control/` and `frames/` (directories 2770), and use `LUMINE_IO_GID` for that numeric group. Parent runtime stays 0700. Do not chmod the whole guest disk tree or make QMP world-accessible.
3. From the repository root run:

```bash
export LUMINE_DEPLOY_ENV=/absolute/private/client-deploy.env
client/scripts/client.sh build
client/scripts/client.sh test
client/scripts/client.sh probe
```

The base Ubuntu image is pinned by digest and Python dependencies by version in `requirements-linux.lock`. Optional `LUMINE_BUILD_PROXY` is build-only. A verified local mirror may be selected through `LUMINE_UBUNTU_IMAGE`; verify its image ID against its trusted source first. The runtime uses UID/GID 10001, a supplemental IO group, 2 CPUs / 768 MiB, no GPU, no Docker socket, no host network, a read-only root and a bounded temporary directory.

4. Inspect the console, close account/password dialogs, focus the intended virtual-display test window, then start explicitly:

```bash
client/scripts/client.sh start --backend qmp --target-ready --game genshin_impact_cn \
  --start-delay 5 --max-steps 10
client/scripts/client.sh stop
client/scripts/client.sh remove
```

A normal evaluation resets the server's existing context; the read-only probe does not. Phase 1 desktop validation should use the [synthetic acceptance runner](../../deploy/qemu/README.md#acceptance), which never sends model inference or reset. Do not use a game prompt on an account/login screen. `stop` sends SIGTERM and allows 30 seconds to release input; `remove` only removes an already stopped client. Rebuild and restart the client independently of QEMU; inspect its logs with `docker logs --tail 50 lumine-client`. If a hard kill or disconnect left input held, stop the old owner and run `client/scripts/client.sh release` before taking manual control.

The QMP source is the **virtual display**, not GPU passthrough output. GPU display/capture and a real game require separate validation. Linux uses SIGINT/TERM, without the Windows global stop hotkey. See [configuration](CONFIGURATION.md#linux-qemu) and [game transfer](../../deploy/qemu/GAME-TRANSFER.md).

### Bounded tests versus continuous operation

A positive `--max-steps` or an external timed test stops requests deliberately. If the server shows only health checks, inspect `docker inspect lumine-client --format '{{.State.Running}} {{.State.ExitCode}} {{.State.OOMKilled}}'` and `docker logs --tail 20 lumine-client` before treating a normal released-input exit as a failed inference loop. Remove an already stopped named client with `client.sh remove` before creating another; keep Windows and volumes intact.

After inspecting the actual game/foreground, explicitly run continuously (normal protocol startup resets model history):

```bash
client/scripts/client.sh start --game genshin_impact_cn --target-ready --max-steps 0
# Follow responses and action batches in another terminal:
docker logs --follow --since 1m lumine-client
# Stop normally in another terminal before manual control:
client/scripts/client.sh stop
```

Six-slice batches target 200 ms. Distinguish response latency, batch execution/handoff gaps and game rendering FPS. Valid no-op actions do not prove movement; deliberately cancelled/discarded records on stop are not model failures. See [measured results and limits](../../deploy/qemu/ACCEPTANCE.md).


QMP automatically selects a relative pointer for evaluation so movement and buttons reach the same device, then restores the prior mode when stopping. The protected pointer recovery record survives SIGKILL and is handled by `client.sh release`; see [configuration](CONFIGURATION.md#linux-qemu). A [native local SPICE window](../../deploy/qemu/README.md#native-local-console) is available independently of client lifecycle.

Rebuild the client image after updating the capture code. QMP continuously captures on a background worker; each observation synchronously selects the latest healthy frame before submitting inference and dispatching the previous response, matching Windows ordering and per-slice relative timing; logs include capture duration and conservatively timestamp frame age from request start. See [capture timing](CONFIGURATION.md#linux-qemu).

### Exact per-second throughput recording (Linux/QMP)

After confirming the game/foreground and stopping/removing any old named client, the optional diagnostic entry runs the same inference/action loop with numeric timing hooks. It does not modify prompts, model parameters, input values or scheduling. Rebuild the client image to include the scripts, then run from the repository root with private deployment paths already configured:

```bash
docker compose --env-file "$LUMINE_DEPLOY_ENV" -f client/compose.linux.yaml \
  run --rm --no-deps --name lumine-client --entrypoint python client \
  scripts/throughput_probe.py --duration 600 --metrics-prefix /logs/throughput-001 \
  --game genshin_impact_cn --target-ready --max-steps 0 \
  --execution-data-path /logs/throughput-001.client.jsonl
```

The clock starts at the first successful model observation; the finite deadline sets the normal stop event and releases inputs. A manual stop is allowed at any time. Always use a new metrics prefix. Default launch remains uninstrumented. Numeric `.events.jsonl`, complete one-second `.seconds.jsonl` and `.origin.json` files contain no screenshots or authentication headers; the normal client JSONL stays private.

Analyze offline on a host with Python (matplotlib is needed only for optional `--plot`):

```bash
python3 client/scripts/analyze_throughput.py \
  --metrics-prefix /absolute/private/logs/throughput-001 \
  --client-log /absolute/private/logs/throughput-001.client.jsonl \
  --out-dir /absolute/private/report --plot
```

Outputs include `per-second.csv`, `per-request.csv`, `long-handoffs.csv`, `summary.json` and optionally `throughput.png`. Capture, model samples, unique sampled frames, successful replies, completed action slices and nonzero slices are counted separately. Slice throughput is measured at each actual slice completion, not inferred as six times the batch count. Input-event count is not action Hz or game rendering FPS. A manually stopped final partial second stays in raw evidence and is excluded from full-second averages; `complete_window=false` prevents treating a partial run as a completed ten-minute test. Measurement output failure silently disables recording; the requested finite deadline remains active. See [actual measured results](../../deploy/qemu/ACCEPTANCE.md#throughput-run).


To inspect QMP overhead without model requests or nonzero input, stop the existing client first, then run the finite probe with the same private mounts:

```bash
docker compose --env-file "$LUMINE_DEPLOY_ENV" -f client/compose.linux.yaml \
  run --rm --no-deps --entrypoint python client scripts/qmp_cost_probe.py
```

It measures PPM capture/decode/copy, shared-lock/command round trips, empty action batches, zero mouse displacement and a separate fake-transport ledger-write test. Command acknowledgement is not game input-to-display latency. It holds the normal sole-client lock, records no images and does not change pointer settings. HTTP, cache-frame age and action scheduling costs have separate meanings; see the [timing-boundary audit](../../deploy/qemu/ACCEPTANCE.md#throughput-run).


## Native Windows installation

<table align="center" width="100%" style="display: table; width: 100%; table-layout: fixed;">
  <tr>
    <td width="20%" align="center" valign="top"><p align="center"><sub>01</sub><br><a href="#step-1"><strong>Install</strong></a><br><sub>Python</sub></p></td>
    <td width="20%" align="center" valign="top"><p align="center"><sub>02</sub><br><a href="#step-2"><strong>Connect</strong></a><br><sub>HTTP</sub></p></td>
    <td width="20%" align="center" valign="top"><p align="center"><sub>03</sub><br><a href="#step-3"><strong>Configure</strong></a><br><sub>Config</sub></p></td>
    <td width="20%" align="center" valign="top"><p align="center"><sub>04</sub><br><a href="#step-4"><strong>Run</strong></a><br><sub>Game</sub></p></td>
    <td width="20%" align="center" valign="top"><p align="center"><sub>05</sub><br><a href="#step-5"><strong>Stop</strong></a><br><sub>JSONL</sub></p></td>
  </tr>
</table>

> Run these commands from `client/` on Windows with Python 3.10+. By default, start Server in WSL2 on this same PC using the [server guide](../../server/docs/INSTALL.md); run the game and Client on Windows. For a Linux desktop, see [Linux (experimental)](#linux).

<a id="step-1"></a>

## 1. Install

Run the installer in Windows PowerShell to prepare Python and the client dependencies:

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

> **Completion check**
>
> Help lists `--game` and other options, followed by `Client installation complete`.

<details>
<summary>Notes: installation and capture</summary>

The installer uses [uv](https://docs.astral.sh/uv/getting-started/installation/) to prepare Python 3.13 and a Windows environment in `client/.venv`. It reuses an existing valid Windows Python 3.10+ environment. A failed installation command stops the script immediately. Alternatively, prepare your own Python environment and install manually:

```powershell
python --version
python -m pip install -e .
lumine2-client --help
```

This installs `lumine2-client`. Reinstall with `python -m pip install -e .` after changing the package structure or command entry point.

The native Windows backend uses Windows Graphics Capture (WGC); the Linux QMP backend captures the virtual display. Open the game manually before starting the client.

Source and editable installs read default configuration and prompts from the checkout, even from another working directory. A standalone wheel includes prompts; provide `config.json` in your working directory or select it with `--config`.

</details>

<a id="step-2"></a>

## 2. Connect

Connect to the server running on this same PC:

```powershell
$env:MODEL_BASE_URL="http://localhost:8000"
Invoke-RestMethod "$env:MODEL_BASE_URL/health"
```

> **Completion check**
>
> The response reports server status, including `reasoning` and `action_window_frames`.

For a separate host, change the server address. See [configuration A](CONFIGURATION.md#connection) for environment variables, `.env` and connection troubleshooting.

<details>
<summary>Notes: server modes and idle timeout</summary>

In local WSL2, complete [server installation](../../server/docs/INSTALL.md), set `MODEL_PATH`, and enter `server/`. The launcher listens on port 8000 by default. Choose one mode:

```bash
# Reasoning mode: defaults to --action-window-frames 120 --force-thinking-steps 120
bash start.sh --reasoning --reasoning-history-rounds 15 --idle-reset-secs 3600

# Instant mode
bash start.sh --no-reasoning --action-window-frames 135 --idle-reset-secs 3600
```

The server's default idle timeout is 10 seconds. Switching away from the game can exceed it and clear history, so 3600 seconds is recommended for evaluation sessions.

</details>

<a id="step-3"></a>

## 3. Configure

Open [config.json](../config.json) and confirm the task. To focus the game automatically, set `process_name` to its actual executable name; omit it for manual focus.

Game names match filenames in `prompts/games/` without `.txt`. Omit `--game` at startup to choose interactively.

> **Completion check**
>
> The game is selected and its instruction and process name match your setup.

See [configuration B](CONFIGURATION.md#games) for fields, precedence and batch-handoff keys.

<a id="step-4"></a>

## 4. Run

For Cyberpunk 2077, open the game and enter a playable scene, then run:

```powershell
$env:MODEL_API_URL="http://127.0.0.1:8000/v1/chat/completions"
.\.venv\Scripts\python.exe run.py `
  --process-name "Cyberpunk2077.exe" `
  --game "cyberpunk_2077_en" `
  --instruction "Progress through the main storyline" `
  --start-delay 5 `
  --max-steps 0
```

Match the API port to Server in step 2. `--start-delay 5` waits five seconds before control begins; `--max-steps 0` runs until you stop it manually. Logs use automatic retention by default. `--execution-data-path` enables an additional legacy JSONL export outside automatic retention.

Switch to the game during the countdown; with a process name configured, the client attempts automatic focus. With your own Python environment activated, `python run.py` and `python -m lumine2_client` accept the same arguments.

> **Completion check**
>
> The terminal reports the effective task and server settings, and the game starts receiving actions with per-step logs.

See [configuration C](CONFIGURATION.md#command-line) for startup arguments.

<details>
<summary>Notes: focus, retries and shutdown</summary>

1. Startup prints the effective instruction, handoff keys, prompt files and log path so you can confirm the selected configuration.
2. The client connects to the server and checks its configuration, failing immediately if it does not meet the requirements.
3. After the `--start-delay` countdown, a configured process name is used to focus the game. If automatic focus fails, you have 10 seconds to switch manually. Without a process name, switch during the countdown; the foreground window at its end becomes the game window.
4. Evaluation starts. If the game loses focus, all keys are released and input pauses; switching back within 10 seconds resumes execution, otherwise the client exits. Transient network/server failures—including timeouts, HTTP 5xx and HTTP 409 when the inference slot is busy—and parsing failures trigger retries with backoff. After five consecutive invalid actions, the client calls `/reset` to clear server context and recover.
5. Press Ctrl+F12 or Ctrl+C to stop. Normal stops and error exits release model-controlled keys. An unfinished HTTP request is allowed to return or time out in the background before its connection closes; stopping does not wait for it.

</details>

<a id="step-5"></a>

## 5. Stop & Logs

Press **Ctrl+F12** or **Ctrl+C** to stop. The client releases model-controlled keys.

Default logs use a SQLite database and screenshots under `execution_data/flight/` (`/logs/flight/` in Docker), including server configuration events. See [logging and retention](LOGGING.md).

> **Completion check**
>
> Control has stopped; the flight recorder contains runtime events, actions, screenshots and cleanup results.

<details>
<summary>Notes: log format and timestamps</summary>

Each observation retains the full model reply, actions and component timings; individual action slices and screenshots have separate retention under `execution_data/flight/` (`/logs/flight/` in Docker). See [logging and incident review](LOGGING.md). Enable an additional legacy JSONL export explicitly with `--execution-data-path`. Human-readable timestamps use the runtime machine's local timezone and include the UTC offset, for example `2026-11-29T15:36:38.443+08:00`. `log_timezone` records that offset; `*_at_unix` fields are timezone-independent Unix timestamps.

</details>

<a id="linux"></a>

## Linux (experimental)

This fork keeps QMP as its non-Windows default. Add `--backend linux` to native desktop launches, for example `python run.py --backend linux --game genshin_impact_cn`; `LUMINE_BACKEND=linux` is the equivalent environment setting. The QMP Docker image remains a headless VM controller and does not receive desktop or `/dev/uinput` access.

The compatibility notes below describe upstream experience. This fork's port has offline coverage; a real native Linux desktop/game run remains unverified.

The client also runs on Linux desktops such as CachyOS and Bazzite, for games started through Proton/Wine or natively. Steps 2–5 above apply unchanged; installation and the points below differ. The Linux backend is new: please report what works and what does not on your system.

**Requirements:** a regular desktop session (KDE Plasma, GNOME and others, Wayland or X11) · GStreamer · write access to `/dev/uinput` · Python 3.10+. Steam Gaming Mode (the gamescope session) is not supported; use Desktop Mode.

### Install

```bash
cd client
bash install.sh
```

The installer prepares `client/.venv` like `install.ps1`, then checks screen capture and input access and prints what is missing. It does not change system packages or permissions.

> **Completion check**
>
> `Client installation complete` appears without desktop warnings.

<details>
<summary>Notes: GStreamer packages and input permission</summary>

Screen capture runs `gst-launch-1.0` with the base and good plugins; a Wayland session also needs the PipeWire plugin (`pipewiresrc`) and an `xdg-desktop-portal` backend with screen sharing, which KDE Plasma and GNOME include.

| Distribution | Install if reported missing |
|---|---|
| CachyOS / Arch | `sudo pacman -S --needed gstreamer gst-plugins-base gst-plugins-good gst-plugin-pipewire` |
| Bazzite / Fedora Atomic | `rpm-ostree install gstreamer1-plugins-base gstreamer1-plugins-good pipewire-gstreamer`, then reboot |
| Fedora | `sudo dnf install gstreamer1 gstreamer1-plugins-base gstreamer1-plugins-good pipewire-gstreamer` |
| Debian / Ubuntu | `sudo apt install gstreamer1.0-tools gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-pipewire` |

Keyboard and mouse input goes through a virtual device named `Lumine2 virtual input`, created with `/dev/uinput`. Systems with Steam's udev rules usually grant the logged-in user access already. Otherwise add a rule:

```bash
echo 'KERNEL=="uinput", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uinput"' | sudo tee /etc/udev/rules.d/60-lumine2-uinput.rules
sudo modprobe uinput && sudo udevadm control --reload-rules && sudo udevadm trigger /dev/uinput
```

This lets every program of the logged-in user create input devices, which is one more reason to follow the [host safety advice](../../README.md#safety--responsible-use).

</details>

### Compatibility notes

- **KDE Plasma:** uses the portal; the first run shows KDE's screen-sharing dialog, later runs reuse the saved choice. Tested on Plasma 6.
- **GNOME (Ubuntu 22.04/24.04):** uses the portal; install `gstreamer1.0-pipewire` and `xdg-desktop-portal-gnome`. Focus is tracked through XWayland; native Wayland games cannot be tracked. Mutter may ignore `XWarpPointer`; if the pointer confinement warning appears, set `POINTER_CONFINE=0` or disable the screen-edge hot corner.
- **Fedora / Bazzite:** install `pipewire-gstreamer` (or the `rpm-ostree` equivalent). Flatpak Steam runs games in its own process namespace, so use manual focus instead of `process_name`.
- **X11:** captures through `ximagesrc`; `--monitor-index` selects the monitor.
- **NixOS:** not supported out of the box; `ctypes` needs the X11/GStreamer libraries on the loader path, so use a wrapper at your own risk.
- **Steam Gaming Mode / gamescope:** not supported; use Desktop Mode and an X11/XWayland game window.
- **FPS / pointer lock:** set `POINTER_CONFINE=0` if the game needs the pointer outside the selected window.

### Run

Open the game, enter a playable scene, then run from `client/`:

```bash
export MODEL_API_URL="http://127.0.0.1:8000/v1/chat/completions"
./.venv/bin/python run.py \
  --process-name "Cyberpunk2077.exe" \
  --game "cyberpunk_2077_en" \
  --instruction "Progress through the main storyline" \
  --start-delay 5 \
  --max-steps 0 \
  --execution-data-path "execution_data/cyberpunk2077_run1.jsonl"
```

For a Proton/Wine game, `--process-name` is the same Windows executable name as on Windows; for a native game it is the name of its binary.

### Differences from Windows

| Topic | Linux behavior |
|---|---|
| Screen capture | **Wayland:** before the countdown, the desktop asks which monitor to share; select the one showing the game. The choice is remembered in `~/.local/state/lumine2-client/`, and `--monitor-index` has no effect. To change it later, remove `~/.local/state/lumine2-client/screencast-restore-token` before starting. A monitor capture includes every window on it, so keep the client terminal and other windows off that monitor or minimize them. **X11:** the X server is captured directly and `--monitor-index` selects the monitor, primary first. |
| Focus | Focus is tracked for X11 and XWayland windows, which covers Proton/Wine games by default. A native Wayland window, including a nested gamescope, cannot be tracked: the client then refuses to start, because input would keep going to whichever window is in front. Set `LUMINE_ALLOW_UNTRACKED_FOCUS=1` to run anyway under supervision. |
| Pointer | Linux keeps the virtual pointer inside the selected game window; this prevents KDE screen-edge hot corners (the workspace Overview) and clicks on another monitor when the game is windowed or maximized. Set `POINTER_CONFINE=0` to disable. |
| Stopping | **Ctrl+C** in the client terminal always works. **Ctrl+F12** works while an X11/XWayland window such as the game has focus. It works in every window if your user may read keyboard devices (the `input` group); startup prints which case applies. |
| Recommended settings | 1080p and 100% display scaling, as on Windows. Instead of disabling "Enhance pointer precision", set the pointer acceleration profile to **flat** with default speed. The virtual mouse appears in the desktop's mouse settings as `Lumine2 virtual input` while the client is running. |

<details>
<summary>Notes: process names, the stop hotkey and known limits</summary>

- **Process names:** the kernel shortens process names to 15 characters, so `ps` shows `Cyberpunk2077.e`; keep the full executable name in `config.json`. Windows that do not publish `_NET_WM_PID` are matched by `WM_CLASS` or their exact title instead. If the game window is still not found (for example with Flatpak Steam, whose games run in their own process namespace), remove `process_name` for that game from `config.json` and switch to the game during the countdown.
- **Ctrl+F12 everywhere:** `sudo usermod -aG input "$USER"`, then log in again. On Fedora Atomic systems such as Bazzite, first run `grep -E '^input:' /usr/lib/group | sudo tee -a /etc/group`. Members of this group can read all keyboard input, so decide whether that fits your machine.
- **Display scaling:** with scaling other than 100%, the captured monitor is resized to its logical size before the usual resize to 1280×720. If the desktop does not report the monitor size, the picture is fitted into a 1920×1080 frame with black borders; it is never stretched.
- **Screen sharing:** stopping the share from the desktop's indicator ends capture, and the client exits with a capture error.

</details>

## If a Step Fails

| Step | Problem | What to check |
|:---:|---|---|
| [01](#step-1) | Installation stops | Read the last error, fix it and rerun `install.ps1`; see this step's notes for manual installation |
| [02](#step-2) | Connection failure | Confirm Server is running and the address and port match; see [connection troubleshooting](CONFIGURATION.md#connection) |
| [04](#step-4) | Game is not focused | Check `process_name` or switch to the game manually during the countdown |
| [05](#step-5) | Run logs not found | Check the log path printed at startup; default records are in `execution_data/flight/` (`/logs/flight/` in Docker) |
| [Linux](#linux) | Capture or input does not start | Rerun `install.sh` and resolve its desktop warnings; the error names the missing GStreamer part or the `/dev/uinput` permission |

A killed client may leave its last private `lumine-<UUID>.ppm` temporary frame. After stopping the old owner, inspect and remove that exact file if needed; do not delete the shared directory or guest data. The synthetic runner cleans only new UUID frames from its own test window.
