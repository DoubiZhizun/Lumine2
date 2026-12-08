<h1 align="center">Client Configuration</h1>
<p align="center">Connection, game settings, command line and prompts</p>
<p align="center"><strong>English</strong> · <a href="CONFIGURATION.zh-CN.md">简体中文</a></p>
<p align="center"><a href="../README.md">Client</a> · <a href="INSTALL.md">Installation</a></p>

<a id="linux-qemu"></a>

## Linux / QEMU configuration

The model API, prompts, 5 FPS observations, 30 Hz actions, six slices, BGR frames and 1280×720 JPEG preprocessing retain the existing fork protocol. `MODEL_API_URL` is the full `/v1/chat/completions` path. The service must expose the existing `/health` configuration schema and `/reset`; a generic OpenAI API alone is insufficient. The container must resolve/reach the actual LAN host: `client/scripts/client.sh probe` checks this without inference/reset. Configure `LUMINE_DNS` with the LAN resolver; public DNS cannot supply private `.lan` records.

| Option / environment | Meaning |
|---|---|
| `--backend windows\|linux\|qmp` / `LUMINE_BACKEND` | Defaults to native Windows on Windows, QMP on Linux; select `linux` explicitly for a native Linux desktop |
| `--qmp-socket` / `QEMU_QMP_SOCKET` | Trusted Unix QMP socket, default `/control/qmp.sock` |
| `--frame-dir` / `QEMU_FRAME_DIR` | Client view of the dedicated frame directory, default `/frames` |
| `--guest-frame-dir` / `QEMU_GUEST_FRAME_DIR` | QEMU container view of the same directory, default `/frames`; this is not a Windows guest path |
| `--target-ready` | Required manual visual confirmation before QMP evaluation; cannot detect guest focus loss |
| `--probe` | Read-only remote model/DNS and virtual capture checks, no reset/input |
| `--release-inputs` | Release recorded held keys/buttons after the old sole client has stopped |
| `--record-frames` | Additionally embed processed frames; native screenshots are recorded separately on a best-effort basis |
| `--execution-data-path /logs/name.jsonl` | Additional legacy JSONL export, outside retention; default recorder is /logs/flight |

`--process-name` and game process settings focus only the native Windows backend. QMP neither looks up nor focuses a guest process. Stop before manual interaction, fullscreen changes, login or UAC dialogs. Paused VM, missing/stale screenshots, wrong dimensions and capture errors refuse automatic actions; explicit manual readiness remains necessary. Relative mouse movement and wheel **clicks** retain the action protocol; QMP wheel buttons produce paired down/up events. No second action scheduler or protocol conversion is added.

Raw QMP can fully control the VM; mount it only for this trusted client. Do not publish QMP/QGA on TCP. Advisory client locking does not enforce control ownership against unrelated tools. SIGKILL, loss of QMP or host failure require manual release/recovery. QMP/noVNC captures virtual graphics only. A game actually visible on that surface can be controlled after inspection; the separately scoped [live Genshin results](../../deploy/qemu/ACCEPTANCE.md#live-genshin) do not establish independent NVIDIA-output capture or long-running compatibility.

The QMP backend selects a **relative mouse** before releasing or injecting input, and restores the prior pointer mode on normal exit/SIGINT/TERM. With an absolute tablet selected, QEMU can route relative movement through PS/2 and button events through the tablet, causing a click to restore stale absolute coordinates. A private atomic `control/lumine-pointer-owner.json` records the prior device for recovery after SIGKILL; `--release-inputs` recovers both held inputs and this owned mode. Missing relative devices fail before evaluation. Do not change input devices or send manual console input while the client owns control. Windows pointer acceleration and the action protocol are unchanged.

QMP continuously captures on a background worker at the nominal action rate (30 Hz by default), while each observation copies the latest completed healthy frame, following the Windows WGC producer/cache model. This capture rate is separate from the virtual display refresh rate; the default VM remains 1920×1080 / 64 Hz. QMP also accepts 2560×1440 BGR when the virtual display actually exposes that mode; a resolution change after capture starts refuses further observations and inputs. The model image remains 1280×720 and mouse deltas are not multiplied by this support. A capture error or stale cache refuses observations and inputs. Pixels, native PPM bytes and capture metadata are selected from the same published frame even if the producer advances before logging. `observation_age_ms` conservatively starts at the QMP request, including screenshot/file/copy time, while `observation_capture_duration_ms` reports that capture work separately. The native Windows callback, model image resizing and six-slice action protocol retain their existing behavior. Both backends wait for the preceding inference and action to finish, complete the next observation synchronously, and only then submit inference and dispatch the preceding response. Inference and action overlap after this observation barrier. Both inherit the original Windows action scheduler: each slice checks readiness before anchoring its own 1/30-second interval. A late wakeup never shortens a later slice; an overrun slice receives no additional full wait. This is completion-driven scheduling, not an independent 200-ms capture timer. QMP screenshot/RPC costs and Linux timer jitter remain measurable overhead; the client does not compensate by compressing actions. `action_clock_rebases` is no longer emitted. A slow response can still lower actual sampling/action rates below the nominal 5/30-Hz targets; lower frame age alone does not prove fewer missed clicks.

For a same-host window, use the optional [native SPICE console](../../deploy/qemu/README.md#native-local-console). It displays the virtual framebuffer independently of the client. Its native **Options → Disable inputs** starts checked (view only) on every new launch; stop the client before unchecking it for manual control. The option does not pause the client.

## Native Windows configuration reference

[A. Connection](#connection) · [B. Game settings](#games) · [C. Command line](#command-line) · [D. Modes](#modes) · [E. Prompts](#prompts)

<a id="connection"></a>

## A. Connection

The default address is `http://localhost:8000` on the same PC: the game and Client run on Windows, and Server runs in local WSL2. Windows can reach WSL2 networking applications through `localhost`; see [Microsoft's WSL networking guide](https://learn.microsoft.com/en-us/windows/wsl/networking#accessing-linux-networking-apps-from-windows-localhost).

<details>
<summary>Remote hosts and connection troubleshooting</summary>

- **Separate GPU host:** set `MODEL_BASE_URL` to `http://<server-address>:8000` and make sure its listening port is reachable from the client.
- **Local connection fails:** first run `curl -s http://localhost:8000/health` inside WSL2 to confirm readiness, then check the same URL from Windows. For WSL networking issues, use the official guide above to check localhost forwarding or connect through the WSL instance address.
- **Existing settings:** `MODEL_API_URL` overrides `MODEL_BASE_URL`. Update or remove an old full API URL when switching deployments.

</details>

Use `--model-api-url URL` to select a compatible service for one run. The client checks the flag, then `MODEL_API_URL`, then `MODEL_BASE_URL`, and finally uses `http://localhost:8000`. It loads `.env` from `client/` and the current working directory, with existing environment variables taking precedence over `.env`.

All three settings accept a server root, a `/v1` root, or a complete `/v1/chat/completions` or `/chat/completions` URL. A mount prefix is preserved. With `https://example.org/lumine/v1/chat/completions` as the endpoint, the client sends health and reset requests to `https://example.org/lumine/health` and `https://example.org/lumine/reset`. The legacy `https://example.org/lumine/chat/completions` URL uses the same health and reset routes.

When `MODEL_API_KEY` is set, the client sends a bearer credential on health, reset, and completion requests. Use the final URL because redirect responses are treated as errors. The client warns when a key is configured for a non-loopback HTTP endpoint. Use HTTPS to protect the credential in transit.

<table width="100%" style="display: table; width: 100%; table-layout: fixed;">
  <thead><tr>
    <th width="26%" align="left">Environment variable</th>
    <th width="50%" align="left">Meaning</th>
    <th width="24%" align="left">Default</th>
  </tr></thead>
  <tbody>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>MODEL_<wbr>BASE_<wbr>URL</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">Server base URL</td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>http:/<wbr>/<wbr>localhost:8000</code></td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>MODEL_<wbr>API_<wbr>URL</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">Server or chat endpoint URL. Takes precedence over <code>MODEL_<wbr>BASE_<wbr>URL</code>.</td>
      <td valign="top" style="overflow-wrap: anywhere;">Unset</td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>MODEL_<wbr>NAME</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">Model name</td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>Lumine2</code></td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>MODEL_<wbr>API_<wbr>KEY</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">API key</td>
      <td valign="top" style="overflow-wrap: anywhere;">Unset</td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>MODEL_<wbr>MAX_<wbr>TOKENS</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">Maximum generated tokens per request</td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>512</code></td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>MODEL_<wbr>TIMEOUT</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">Request timeout in seconds</td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>60</code></td>
    </tr>
  </tbody>
</table>

On Linux, `POINTER_CONFINE=0` disables keeping the virtual pointer inside the selected game window.

The service configures temperature and top-p. It must expose the selected chat endpoint and its companion `/health` and `/reset` routes, with context and reasoning settings reported by `/health`. [Lumine API](../../server/docs/API.md)

<a id="games"></a>

## B. Game Settings

The configuration file is required. It defaults to `config.json` in `client/`; use `--config` to select another path. Defaults for these configuration fields live in that file rather than being built into the code.

<table width="100%" style="display: table; width: 100%; table-layout: fixed;">
  <thead><tr>
    <th width="30%" align="left">Field</th>
    <th width="22%" align="left">Location</th>
    <th width="48%" align="left">Meaning</th>
  </tr></thead>
  <tbody>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>default_<wbr>instruction</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">Top level only, required</td>
      <td valign="top" style="overflow-wrap: anywhere;">Default task objective, substituted for <code>&lt;instruction&gt;</code></td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>instruction</code></td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>games.&lt;game&gt;</code> only, optional</td>
      <td valign="top" style="overflow-wrap: anywhere;">Per-game objective; overrides <code>default_<wbr>instruction</code></td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>default_<wbr>handoff_<wbr>release_<wbr>keys</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">Top level only, required</td>
      <td valign="top" style="overflow-wrap: anywhere;">Keys released immediately during a batch handoff</td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>handoff_<wbr>release_<wbr>keys</code></td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>games.&lt;game&gt;</code> only, optional</td>
      <td valign="top" style="overflow-wrap: anywhere;">Replaces the entire default handoff-key list for that game</td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>process_<wbr>name</code></td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>games.&lt;game&gt;</code> only, optional</td>
      <td valign="top" style="overflow-wrap: anywhere;">Executable name for automatic window focus; omit to switch manually</td>
    </tr>
  </tbody>
</table>

Precedence is **CLI arguments** (`--instruction`, `--process-name`) **> per-game settings > top-level settings**. The `games` object is optional. Its keys must exactly match prompt filenames in `prompts/games/` without `.txt`, including the `_cn` / `_en` suffix; the English version is a separate game entry. Unmatched names produce a warning, and the game uses the top-level defaults.

`process_name` is the executable name shown in Task Manager's Details tab. It can differ between releases: the Chinese Genshin Impact client uses `YuanShen.exe`, while the international client uses `GenshinImpact.exe`. If a process name is configured, the game must already be running; otherwise startup fails because no matching window is found. On Linux, a Proton/Wine game keeps the same Windows executable name, and a native game uses the name of its binary; see the [Linux notes](INSTALL.md#linux).

```json
{
  "default_instruction": "推进游戏主线剧情",
  "default_handoff_release_keys": ["W", "A", "S", "D"],
  "games": {
    "genshin_impact_cn": {"instruction": "推进游戏主线剧情，逐步探索和解锁地图"},
    "cyberpunk_2077_cn": {"process_name": "Cyberpunk2077.exe"},
    "my_game_en": {"handoff_release_keys": ["Up", "Down", "Left", "Right"]}
  }
}
```

**Batch-handoff keys** (`default_handoff_release_keys` / `handoff_release_keys`): if an action batch finishes while the next batch is still being inferred, these keys are released immediately. Movement keys are typical choices to prevent continued movement. Other held keys remain pressed for up to another 100 ms while awaiting the next batch. If the next batch is already ready, no keys are released early.

Key names follow `FORMAT_MAPPING` in `lumine2_client/model/action_protocol.py` and are case-insensitive, for example `Up`, `Shift`, `Space` and `LB`. Unknown settings, incorrect types and unsupported key names cause startup errors.

<a id="adaptive-handoff"></a>

### Adaptive movement handoff

Set `action_continuity.mode` to `adaptive` at the top level of `config.json` and assign an `action_profile` under `games.<game>` to opt in. The default `mode` is `default`, which uses the batch-handoff keys above. An empty action profile allows no adaptive holds.

| Setting | Default | Meaning |
| --- | --- | --- |
| `action_continuity.max_extension_ms` | `180` | Integer from 0 to 250. The hold ends at the earlier of this limit from the last slice and the predicted action reply time. Set 0 to skip the adaptive wait. |
| `action_continuity.visual_feedback` | `true` | Require evidence of motion in the existing capture and release on a scene change or a stall. A fresh frame and unchanged foreground window are required in either setting. |
| `games.<game>.action_profile` | `{}` | Map protocol key names to `continuous`, `pulse`, `model_timed`, `relative_motion`, or `unknown`. Only keyboard movement explicitly marked `continuous` can be extended. |

An extension can hold a movement key only when it is still down and present in both final slices. Other inputs follow model timing. A stop, focus loss, expired deadline, failed request, or incompatible reply ends the hold. The client excludes replies with an inline thought from the action latency estimate and releases held movement when it receives one.

For comparisons across modes, use `action_slices_finished_monotonic` or `action_slices_duration_ms` for the six model slices. `action_overrun_ms` uses the slice duration. `action_finished_monotonic` marks worker return after any handoff. Adaptive logs record the held duration and reason under `action_continuity`.

QMP uses the same adaptive scheduler and exclusively sends input to the guest. Its focus identity represents the manually confirmed VM session, not the guest foreground window. Handoff checks read the recent successful VM status and background captures without adding synchronous QMP queries. Stop before manual console input; QMP cannot detect a later guest window focus change. Planner pause and native mouse takeover also end any hold.

<a id="command-line"></a>

## C. Command-Line Arguments

`lumine2-client`, `python run.py` and `python -m lumine2_client` accept the same arguments. Every argument is optional:

<table width="100%" style="display: table; width: 100%; table-layout: fixed;">
  <thead><tr>
    <th width="26%" align="left">Argument</th>
    <th width="50%" align="left">Meaning</th>
    <th width="24%" align="left">Default</th>
  </tr></thead>
  <tbody>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>--model-api-url URL</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">Compatible inference service for this run. Overrides <code>MODEL_<wbr>API_<wbr>URL</code> and <code>MODEL_<wbr>BASE_<wbr>URL</code>.</td>
      <td valign="top" style="overflow-wrap: anywhere;">Use the environment or the official local Server address</td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>--game</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">Prompt filename under <code>prompts/<wbr>games/<wbr></code>, without <code>.txt</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">Choose interactively from the available games</td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>--instruction</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">Task instruction; overrides <code>config.json</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">Read from <code>config.json</code></td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>--process-name</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">Game executable name, such as <code>GTA5.exe</code>, for automatic window focus; overrides <code>process_<wbr>name</code> in the config</td>
      <td valign="top" style="overflow-wrap: anywhere;">Read from <code>config.json</code>; if absent, switch to the game manually</td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>--start-delay</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">Seconds to wait before controlling the game</td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>5</code></td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>--monitor-index</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">Display to capture, numbered from 1</td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>1</code></td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>--max-steps</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">Maximum inference steps; 0 runs continuously</td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>0</code></td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>--frame-size</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">Maximum model input resolution <code>WxH</code> (e.g. <code>960x540</code>) or <code>auto</code> (capped at <code>1920x1080</code>); smaller cropped windows are never upscaled. Overrides <code>LUMINE_FRAME_SIZE</code></td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>1280x720</code></td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>--no-crop-window</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">Capture the full monitor instead of cropping to the focused game window client area. Windows only; Linux always captures the full monitor</td>
      <td valign="top" style="overflow-wrap: anywhere;">Off</td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>--user-mouse-pause-ms</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">Opt-in: pause agent for N ms after physical user mouse input (ignores injected <code>SendInput</code>); <code>0</code> disables, try <code>750</code> when enabling. Windows only</td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>0</code></td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>--execution-data-path</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">Additional legacy JSONL export path</td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>None (managed flight recorder)</code></td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>--config</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">Configuration file path</td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>client/<wbr>config.json</code></td>
    </tr>
  </tbody>
</table>

Capture covers an entire display, not a single window. With multiple displays, use `--monitor-index` to select the one containing the game. Windows determines the numbering; display 1 is usually the primary display. On Linux, a Wayland session lets you pick the display in its screen-sharing dialog and ignores `--monitor-index`; an X11 session numbers the primary display 1.

<a id="modes"></a>

## D. Operating Modes

The server's `/health` response selects the mode through its `reasoning` field, controlled by `--reasoning` / `--no-reasoning`. No client-side mode flag is needed.

<table width="100%" style="display: table; width: 100%; table-layout: fixed;">
  <thead><tr>
    <th width="28%" align="left">Server mode</th>
    <th width="22%" align="left">Client mode</th>
    <th width="50%" align="left">Prompt ending</th>
  </tr></thead>
  <tbody>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>reasoning: true</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">Reasoning</td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>prompts/<wbr>modes/<wbr>reasoning.txt</code></td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>reasoning: false</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">Instant</td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>prompts/<wbr>modes/<wbr>instant.txt</code></td>
    </tr>
  </tbody>
</table>

**Reasoning**

Adaptive Thinking produces thoughts and actions when replanning is needed, and actions only otherwise. The server retains the latest `reasoning_history_rounds` thoughts. By default, `force_thinking_steps` and `action_window_frames` are both 120: after 119 frames without a thought, frame 120 forces one and clears all action frames, producing a sawtooth reset. If forced thinking is disabled (`--force-thinking-steps -1`) or its interval exceeds the action window, excess frames slide out; any new thought clears the action frames. Responses must include `reasoning_context`.

**Instant**

Instant produces actions only, with no retained thought history. The server keeps the latest `action_window_frames` frames and evicts the oldest when full. Requests carry `action_only: true`; the server blocks thought markers during decoding.

Both modes require `/health` to provide `reasoning`, `force_thinking_steps`, `action_window_frames` and `max_len`. Reasoning mode additionally requires `reasoning_history_rounds`. Invalid server configuration causes an error at startup.

<a id="prompts"></a>

## E. Prompts and New Games

The system prompt has two parts:

- `prompts/games/<game>.txt` is shared by both modes and contains the mode description, output format, controls, and gameplay instructions (ending before the `**Operating Mode**` / `**运行模式**` section). Built-in prompts follow the `<game>_en.txt` / `<game>_cn.txt` convention (e.g., `cyberpunk_2077_en.txt`, `genshin_impact_cn.txt`, `spider_man_2_en.txt`).
- `prompts/modes/<mode>.txt` supplies the mode-specific ending: operating mode, objective, and—for Adaptive Thinking (`reasoning`)—history instructions. Prompts ending in `_en` automatically pair with `<mode>.en.txt`.

After joining them, `<instruction>` is replaced with the task objective and `<history_rounds>` with the server's `reasoning_history_rounds`.

**Adding or customizing prompts:** To add a new game, copy an existing file in `prompts/games/` to `prompts/games/<game>_en.txt` (or `_cn.txt`) and adapt its controls and gameplay section. We recommend matching the system prompt language to the game's in-game language. You can also freely customize or expand any system prompt—for example, by adding game-specific knowledge, mechanics, tips, or strategies—to steer the agent's behavior and improve its performance.
