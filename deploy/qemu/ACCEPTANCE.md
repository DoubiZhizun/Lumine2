# Phase 1 acceptance / 第一阶段实际验收

status: initial desktop acceptance plus the separately scoped live-game checks below
last_verified: 2026-12-05 (Asia/Shanghai)

## 2026-12-06 — Repeated-dialogue timing correction

Final production state: at19:29:22 CST, three failed inspection attempts followed by another same-skill proposal triggered `repeated_skill_failure`. The real client exited1 and both peers remained stopped, with no new inference calls; Windows stayed healthy. This demonstrates the spending/loop guard, not task completion. Do not automatically restart into the same failed inspection loop.

- Before patch:32 of60 sampled active-plan requests used images predating the current plan;36 had no current-plan receipt. The planner alternated closing dialogue, inspecting tasks and reopening dialogue while actor input concentrated on F/Space. This establishes a causal-evaluation defect, not a proven missing quest item.
- Require a post-plan image after a1s minimum and acknowledged input before that image. Hold failure-based replacements during their declared verification window. Add a3-distinct-failures/180s skill budget scoped to run/intent revision/profile; a proposal repeating the exhausted skill terminates both peers/container with nonzero exit. Other skills and urgent recovery remain possible.
- 95 regressions:92 passed/3 skipped without pwsh; a fixture initially supplied future failure evidence and was corrected before the final passing run. Isolated repeated-skill container runs the real coordinator/harness and exits1, releases input and closes peers.
- Live patched image manifest `4e365a445c81ceed7a72d6b28afed3744a9e1f6fc3c7b6e6467af347f9b37738`:24 active-plan request inputs show0 pre-plan images,0 missing receipts and0 minimum-delay violations;9 premature replacements were held. Authentication/chat/SSE/manual-pause API silence/resume pass. No task-completion or long-run guarantee.
- The previous run exited1 after an actual actor ConnectionError; health later recovered before the patched launch. No Windows/remote-server restart. Preserve the stopped previous container, static source and private config; pin the patch image under its own tag. Host metadata/evidence routes remain in the workstation runbook, outside Git.

## 2026-12-06 — Grounded learning and coupled-lifecycle acceptance

The operator authorized implementation after reviewing training/injection differences and explicitly required either peer failing/stopping to terminate the whole client container. Keep manual/restart=no; do not alter Windows/GPU/remote-server deployment. Previous image/container/private config and all state/logs remain available.

| Check | Actual result |
|---|---|
| Final image/source | Manifest `951af07b2107859763306304f18deed3fe5886c36f3c4b51ff1fc103500d5085`; running Python files match the workspace. Concrete system goal plus configurable Adaptive/Instant actor, Schema v3 assessments/contracts and bounded experience. |
| Regressions | 91 tests: 88 passed/3 skipped without pwsh in the built image. Includes wrong-key attribution, acknowledged versus failed input, frame-time boundary, attempt deduplication, candidate support/refutation, context budget, startup/worker failure and manual-pause API silence. |
| Container failure propagation | Three temporary no-network/no-VM/no-secret cases: planner transport failure, actor request failure, and repeated model pause with a shortened equivalent budget. Each runs the real coordinator/harness, releases input, closes both peers and exits1. No production disconnect or VM fault injection. |
| API and interface | Real screenshot Schema v3 request validated; an earlier malformed JSON probe was rejected. Cookie/auth/SSE/message dedup/completion, manual pause with zero new API starts and zero held inputs, fresh-plan resume and authenticated learning endpoint pass. Both peers report ready/running. |
| Injection/mode comparison | Same-frame fresh-context first replies for 3 goals × 2 injection styles all produced empty actions. Six-turn comparisons showed Adaptive issuing F at turn4 while Instant stayed empty on dialogue; Instant issued S for retreat while Adaptive did not. Static-frame/no-input tests cannot prove closed-loop success or a universally better mode. |
| Final live checkpoint | 21 accepted/1 incomplete response rejected; 403 completed actor batches/10 thought emissions. Accepted DeepSeek HTTP median2524.47ms/max4637.72ms, one over4s. State/evidence healthy; optional actor frame drops occurred without stopping control. |
| Actual learning | Backend key/slice receipts and outcome-linked attempts persisted; not-attempted/not-followed separated from actual no-effect. Candidate knowledge remains unverified until distinct positive evidence; no guarantee of calibrated visual judgment or improved long-term play. |
| Old idle incident | Retained old-run tail contains 176 consecutive pauses over about12min, with no actor calls in the last300 observations; the planner continued inferring from fresh captures. This does not establish two hours of continuous idle. New no-plan/startup/peer failure budgets prevent indefinite one-sided operation. |

Default budgets: both replies within30s, actor stall20s, continuous no-plan90s; model-pause cadence backs off to60s. Idle actor health probes consume no inference tokens. HTTP cancellation/deadlines bound detection; there is no instantaneous persistent-connection guarantee. The old profile's system-generic/user-plan/forced-action-only policy remains configurable for comparison, not the deployed default.

Production remains running as requested at the checkpoint; full task progress, overnight stability and external fault wake-up are unverified. Private evidence is under the restricted workstation runtime root's `evidence/learning-20261206T184004`, routed by `learning-deploy-latest.json`. No screenshots, raw reasoning or keys are committed. Detailed lifecycle/learning semantics: [planner](../../client/docs/PLANNER.md), [中文](../../client/docs/PLANNER.zh-CN.md).

## 2026-12-06 — Dual-model and silent logging live smoke

Operator supplied the DeepSeek key, authorized real deployment, and requested continued operation after acceptance. The final client started at 15:39:21 CST with unlimited observations, Genshin Chinese prompts and the goal to advance the current main quest without paid/precious-item spending. Windows identity/StartedAt remained unchanged and healthy; no GPU/remote-model/viewer deployment changes. Source branch `codex/dual-model-planner` is not yet committed/pushed.

| Check | Observed result |
|---|---|
| Final image | Manifest `sha256:5c0b5c16916c7e83d9805925b357eee9e5c6b0bb981734bc9b9034aba8190b0a`, config `e2872034d48a`; non-root client, 2 CPU/768 MiB, no capabilities, read-only root, restart=no. |
| Built-image regressions | 74 tests: 71 passed, 3 skipped without pwsh. Temporary non-root/no-network container, no game/production log mounts. |
| Real API compatibility | Text Schema request HTTP200/completed, 475.56 ms; real screenshot decision HTTP200/completed, 1778.53 ms. Uses Responses `deepseek-flash`, low effort, JSON Schema and local validation. |
| Initial finite game run | 350 observations and 350 native PPM files, no missing frame references or recorded drops, exit0/non-OOM. Visually verified revival and movement; tracked quest distance 258→235 m. This does not establish quest completion. |
| Provider validation | Earlier rounds revealed added fields, singleton memory objects and overlong plans despite Schema. Keep local rejection and evidence. Exact keys/array examples and 32-character/128-byte plans reduce those cases; no provider-wide hard guarantee. |
| Live interface | Unauthenticated401; cookie login HttpOnly/SameSite; SSE snapshot; duplicate chat IDs use one sequence; message completes without changing the goal. Pause leaves zero held inputs; resume publishes a fresh revision/plan. |
| Final 15:42 checkpoint | 41 accepted rounds, zero failures and one revision-related discard. Accepted HTTP median2128.72ms/max5173.07ms; 3 exceed4s. 307320 input/11367 output tokens; 24 public statements. Four seconds is a target start interval, not a completion SLA. |
| Actor/logging checkpoint | 806 recorded observations/739 completed action batches, zero reasoning. 822 current-session native PPMs, zero missing non-null recorded references. Runtime summaries report frame drops (4 at checkpoint) while control continues; planner evidence enabled, no evidence-queue drops, functional state persistent. Concurrent snapshots are not final totals. |
| Continuing/rollback | Leave the final dual-model client running as requested. Preserve stopped test/previous containers, predeployment image and private configuration backup; rollback preferably uses the fixed image's original single-model entry after stopping/releasing current control. Keep log/state volumes; do not restart Windows. |

Private host evidence is outside Git (`evidence/dual-deploy-20261206T151659` under the restricted runtime root). No keys, screenshots or raw reasoning are committed. Host-specific access/config paths are maintained in the workstation runbook. Source docs: [planner](../../client/docs/PLANNER.md), [中文](../../client/docs/PLANNER.zh-CN.md), [logging](../../client/docs/LOGGING.md).

Remaining limits: no overnight or full-task gameplay acceptance; the earlier underlying capture/scheduling stall is unresolved. Fault outbox/type template exists, but external gateway/whole-container exit wake-up is not deployed/verified. No new watchdog, host VM manager or autostart.

Based on user fork main `ff7a377922ff1f8510bcc21fb90b88a098ffe0e5`, delivered on `codex/client-linux-docker`. Existing `server/`, root `Dockerfile` and root `.dockerignore` retain their baseline contents. Client builds use `client/` exclusively. No remote model deployment/configuration was changed.

第一阶段仅验收 **Windows 虚拟显示桌面 + Linux client 基础控制**。不把本表写成原神、反作弊、独显画面或模型游戏闭环通过。源码和双语操作说明交付同一 fork，私有运行数据/原始事件证据不进入 Git。

| Check | Actual result |
|---|---|
| Persistent Windows | Existing Windows 11 Professional 26300.9457 reused; no reinstall/downgrade or disk replacement. 220 GiB qcow2 with original TPM/firmware/MAC retained. |
| VM resources | Initial desktop smoke: 4 vCPU / 4 GiB guest; 6 GiB container. The subsequent 8 GiB resource/GPU handoff is recorded separately below; game workload remains untested. |
| KVM, TPM, secure boot | KVM enabled/present; Windows TPM present/ready; secure boot true. |
| Native Linux package | Real `python -m lumine2_client` entry in Ubuntu 24.04 / Python 3.12, UID 10001; no pywin32/WGC/WinDLL import on QMP startup. No client GPU or local model. |
| Client regressions | 21 tests: 18 passed, 3 Windows installer tests skipped because the Ubuntu image has no `pwsh`. Windows backend source retained; native Windows client runtime not retested. |
| Container model access | Real client-container LAN DNS resolved the private model host; `/health` schema accepted in reasoning mode; GET on `/v1/chat/completions` returned 405, confirming the POST route without submitting inference. No `/reset` or model chat during acceptance. |
| Capture and preprocessing | Actual 1920×1080 virtual screenshot, exact red/green/blue BGR samples, JPEG preprocessing decoded to 1280×720. PNG probe round trip 50.41 ms. Runtime uses temporary PPM to avoid PNG compression in the action path. |
| Cadence | Observed 5.0 capture FPS over a short synthetic sample. Six 30 Hz target slices took 210.11 ms (target 200 ms). This is a desktop measurement, not a hard real-time or game-performance guarantee. |
| Guest-received input | Synthetic Windows window logged W down/up, left/right/middle down/up, relative pointer motion, wheel +120/-120. Foreground checked using Win32 HWND; the test window disables only its own IME. |
| Exception cleanup | Deliberate invalid action after held input released the client-controlled state; Windows global key/button state checked. |
| Actual SIGTERM | Docker stop completed in 134.31 ms, exit 0. Guest W/Shift/left/right states false; synthetic window remained foreground. |
| Hard kill boundary | SIGKILL left W/Shift/left held, as expected: it is not automatic key-up. A new trusted client acquired the owner lock and explicit `--release-inputs` cleared the private held-input ledger; guest state confirmed release. |
| Independent lifecycle | User-facing client build/start-probe/stop/remove/release scripts passed. VM container identity and guest boot time remained unchanged. Client update did not reboot Windows. |
| VM shutdown and persistence | `vm.sh stop` used normal Windows shutdown; `start` reused existing data. A new test file survived this explicit VM-only restart and was removed afterward. Repeated start on a running VM only reports status. |
| Basic console | Initial loopback noVNC: unauthenticated 401, existing private credentials authenticated 200; SSH forwarding available. Subsequently, the user authorized the restricted LAN relay described below; no firewall change. RDP login not tested. |
| Cleanup | No synthetic guest process/files, running client or temporary frames left at delivery. Windows remains available, client stopped. No scheduled task, policy bypass or host manager created. |
| Original host services | HAPI/SSH/Tailscale path and original services preserved; workstation health snapshot ok. GPU stayed on the host, so no VFIO handoff/recovery was performed in this phase. |

## Subsequent authorized game-resource / GPU handoff

After the file copy, the user explicitly approved switching from the desktop configuration. The original Windows was shut down normally; small firmware/TPM/configuration files and original host device/service state were backed up privately. No disk, partition, game files or Windows installation was replaced.

| Check | Actual result |
|---|---|
| Memory admission | Host has 14.84 GiB physical RAM. After normal Windows shutdown and the approved host-consumer stops, available memory was 10.06 GiB, passing the 10 GiB admission floor. |
| Actual resources | Docker limit 8 CPUs / 10 GiB RAM, no additional container swap. Guest reports 8 logical processors and 7.93 GiB usable RAM from the 8 GiB QEMU allocation. |
| GPU ownership | Only the reviewed NVIDIA GPU and audio functions were rebound from host drivers to VFIO. No BIOS/GRUB/boot-time binding changes or force-kill of unknown consumers. |
| Guest NVIDIA | RTX 3060 Laptop GPU, driver 32.0.16.2147 (621.47), ConfigManagerErrorCode 0. VirtIO virtual graphics also remains present and healthy. This checks driver recognition, not game output or rendering performance. |
| Independent control | HAPI Hub/Runner, SSH and Tailscale remain active. VM container is healthy; the existing LAN console returns 401 without authentication and 200 with the existing credentials. The on-demand host health snapshot passed with local inference deliberately registered as stopped. |
| Host consumers | Local `gpu-inference`, GDM and nvidia-powerd are deliberately stopped while Windows owns the GPU. Local GPU-dependent assistant/embedding/transcription functions are unavailable until the GPU is returned. The remote Lumine model server was not changed. |
| Persistence / capacity | Original C: retained, no G: attached. C: free 39.15 GiB after this boot; free space changes over time. |
| Lifecycle | An explicitly invoked finite one-shot handoff exited after success. No daemon, timer, boot passthrough or automatic mode switching was installed. `vm.sh` reads the private selected profile; stopping Windows alone does not return the GPU. |
| Recovery | Original bindings/power/service state and a manual recovery helper are saved privately. This switch leaves Windows owning the GPU; the new helper was syntax-checked but a return cycle was not run during this switch. Earlier prototype recovery evidence is distinct. |

At the handoff snapshot, host available memory was 2.71 GiB; this is not game-load or long-running stability evidence. No game/model test had yet run at that point; subsequent live-game results follow below. QMP/noVNC remains the virtual display. [Game profile and manual recovery boundary](README.md#manually-selected-game-profile) / [中文操作边界](README.zh-CN.md#手动选择游戏资源配置).

<a id="live-genshin"></a>

## Live Genshin / client cycle checks / 实景与动作周期

The user launched Genshin and entered the world, then authorized inspecting the game, a bounded live client-control test and checking stutter. Windows/VM stayed running throughout. The game was visibly present on the **1920×1080 VirtIO virtual display**, with its process responsive; the NVIDIA driver remained healthy, game-process GPU-memory counters were populated, and a short GPU snapshot showed about 38% load / 882 MiB usage. This establishes this particular visible game path; QMP did not acquire an independent NVIDIA scanout and `gpu_capture=false` remains correct.

The first broad “short control test” instruction produced 33 valid but entirely no-op responses; completing an empty batch is not proof of movement. A one-second fixed strafe/camera test through the real client backend visibly changed the game and released its held state. A subsequent explicit ordinary game objective produced 10 executed nonzero batches, including camera motion and W movement. The final continuous test below provided a clearer activity window for correlating server and client logs.

Final window: **2026-12-05 20:42:32–20:43:02 Asia/Shanghai** (12:42:32–12:43:02 UTC in container logs), with the existing model endpoint and normal protocol reset. No remote deployment, weights or service settings were modified. Container-resolved API/DNS and a direct-vs-normal request comparison confirmed the intended private service without an HTTP proxy. An earlier server counter increment of 28 matched that run's 28 client records; the user-provided server log also matched its final episode/position. Remote GPU utilization was not read directly.

| Measurement | Actual result |
|---|---|
| Requests and execution | 137 request records in 30.56 seconds; 135 completed batches, including **119 nonzero batches**, and **2 reasoning outputs**. One executing batch was deliberately interrupted and one pending request cancelled during stop. No HTTP, parse or capture error in completed requests. |
| Six-slice action batch | Target 200 ms; actual median **204.07 ms**, P95 210.50 ms, max 215.09 ms. This is approximately 4.9 batches/s; it is distinct from game rendering FPS. |
| Request period | Median **205.26 ms**, P95 212.23 ms, max 398.56 ms. |
| Model response | Median **128.29 ms**, P95 165.89 ms, max 390.37 ms. The server-reported duration median was 117.41 ms. These are request-side timings, not independently measured remote GPU counters. |
| Handoff gap | Median **0.97 ms**, P95 1.45 ms. The two gaps over 30 ms were **195.02 / 102.11 ms**, associated with reasoning responses of **390.37 / 301.51 ms** that exceeded a 200 ms action window. No repeated reconnect/backoff loop was observed. |
| Observation age | Median **117.04 ms**, P95 194.82 ms, max 207.01 ms; current game frames reached the model. |
| Initial present cadence | A 10-second sample: 299 frames, about 30.09 FPS; P99 34.43 ms, max 59.84 ms; zero intervals over 100 ms. |
| With continuous control | A 35-second overlapping sample: 1,045 frames, **29.90 FPS**; P95 35.20 ms, P99 54.07 ms, max 144.84 ms. Two intervals over 100 ms; none over 250 ms. |
| Earlier short run outlier | A separate 45-second sample overlapping the first no-op run had one 445.49 ms interval. Do not omit this outlier or portray the measurements as stutter-free. |
| Stop and persistence | Normal stop **163.12 ms**, exit 0, private held-input ledger empty; VM ID/PID/start time unchanged. Windows and the game remained running, client stopped. C: free snapshot 38.65 GiB. |
| Cleanup | Finite PresentMon processes exited; the exact temporary guest tool/CSV directory was removed. Screenshots and raw JSONL/CSV remain only in restricted runtime evidence, outside Git. |

Present cadence was measured with the [official PresentMon 2.6.1 console application](https://github.com/GameTechDev/PresentMon/blob/v2.6.1/README-ConsoleApplication.md), portable asset SHA256 `809c339627136cb618b1c702a330045614d90bed42a9a4c74f0d817d8142845a`. Full GPU/display/hybrid tracking initially produced no CSV in this setup; useful samples use `--no_track_display --no_track_gpu --no_track_input --v1_metrics` and measure **application present intervals**. They are not noVNC/browser delivery FPS, physical display scanout measurements or end-to-end input latency. The short scene showed occasional long frames but no sustained severe stutter, so **1080p and the existing resource allocation were retained**. No 720p configuration was tested or silently enabled.

本次已证明当前VirtIO游戏画面的截图→远端模型响应→QMP转视角/移动→正常停止链路可短时运行；没有修改client核心来强制非空动作，也没有把固定输入测试算作模型自主输出。短测脚本主动停止后，服务端只出现health日志属预期，不能据此判断client循环崩溃。要持续运行须明确使用 `--max-steps 0` 并跟踪 `docker logs -f lumine-client`，再人工停止；正数步数和外部测试截止都会结束请求。

**Still unverified:** long-running play/performance, game-update/repair workflows, repeatable compatibility across anti-cheat updates, independent NVIDIA-output capture, broad task/combat competence and reliable repeated GPU switching. This is a short game-control smoke test, not a full gameplay or stability acceptance.

<a id="throughput-run"></a>

## Per-second throughput: user-accepted partial run

A 600-second test was requested. The user then requested an immediate stop because Windows “Enhance pointer precision” might still be enabled, and explicitly accepted the elapsed minutes as the result. **This is 257 complete one-second windows (4 minutes 17 seconds), not a completed ten-minute test.** Start: 2026-12-05 **21:00:49 Asia/Shanghai** (13:00:49 UTC); normal container exit at 21:05:06. No mouse setting was changed or confirmed, and click accuracy is not evaluated by this run.

The numeric probe wrapped the existing capture, observation, HTTP and input functions without changing model parameters, prompt policy, scheduling or input values. The ordinary configured Genshin objective was used. Measurements started at the first successful model sample. Every completed action slice was timestamped separately; rates below are actual event counts divided by 257 full seconds. An earlier diagnostic startup failed before any sample because its read-only script lacked read permission; that attempt is excluded. The final partial second remains in raw evidence, outside the full-second means.

| Actual rate | Mean / second | Median one-second count | P05–P95 one-second count |
|---|---:|---:|---:|
| Captured frames | **4.996** | 5 | 5–5 |
| Model observation samples | **4.747** | 5 | 4–5 |
| Unique sampled capture frames | **4.720** | 5 | 4–5 |
| Successful HTTP replies | **4.743** | 5 | 4–5 |
| Completed six-slice batches | **4.739** | 5 | 4–5 |
| Completed action slices, including no-ops | **28.436** | 29 | 24–30 |
| Nonzero action slices | **23.012** | 26 | 5–29 |

The 30 Hz action target is a logical slice cadence, not a promise of 30 changed OS input events or 30 rendered game frames. The measured 28.436 Hz is about **94.8%** of that target; this test did not sustain exact 5/30 throughout. Ordinary six-slice batches had median **204.33 ms**, P95 211.01 ms. Handoff gaps had median **1.07 ms**, P99 157.89 ms, maximum 279.22 ms. No completed-request HTTP, parse or capture errors occurred. Client JSONL contained 1,218 completed batches, one interrupted batch and one cancelled request on the requested stop; the private held-input ledger was empty. Exit 0, no OOM, VM ID/PID/start unchanged. The client remains stopped; no automatic restart was installed.

| Reply group | Count in full-second window | Response median / P95 | Completion tokens median | Server latency median | Server GPU-wall field median |
|---|---:|---:|---:|---:|---:|
| Action only | 1,183 | **124.15 / 152.60 ms** | **16** | 116.90 ms | 112.06 ms |
| Includes thought | 36 | **332.39 / 434.93 ms** | **65.5** | 325.55 ms | 321.03 ms |

The user's approximately 130 ms figure is consistent with the ordinary action requests. Thought replies emitted substantially more tokens and had longer server-reported processing time; the longer rounds are therefore primarily associated with server generation rather than a large client/network delay. These GPU-wall values came from the model API response, not an independent remote GPU-utilization measurement. The run does not isolate every causal contribution of context length, prefill, decode and compaction, and no remote service setting was changed.

The optional `scripts/throughput_probe.py` entry and offline `scripts/analyze_throughput.py` exporter are included in the client image; default startup stays uninstrumented. Four tests cover interrupted slices, the finite deadline, partial-second exclusion, prefix protection and write-failure cleanup behavior; the image's complete suite is 25 tests (22 pass, 3 native installer cases skipped without pwsh). Raw per-second/request/event data and plots stay private; [reproduction commands](../../client/docs/INSTALL.md#exact-per-second-throughput-recording-linuxqmp) / [中文说明](../../client/docs/INSTALL.zh-CN.md#每秒吞吐记录linuxqmp).

### Timing boundaries and QMP cost follow-up

The user reported roughly 4.99 samples/s on the native machine and requested checking HTTP boundaries and QEMU costs. The existing log/source audit and a separate finite **no-model, no-nonzero-input** cost probe established:

| Stage | Median | P95 | Interpretation |
|---|---:|---:|---|
| Local JPEG preprocessing to HTTP start | 4.56 ms action / 4.93 ms thought | 6.67 / 6.89 ms | Excluded from the reported HTTP response latency. |
| Request / native response JSON processing | 0.018 / 0.018 ms | 0.056 / 0.040 ms | Measured separately by the original client. |
| Client HTTP minus server handler duration | 3.76 ms action / 3.72 ms thought | 6.31 / 5.94 ms | Residual client/HTTP/transport work; not a measurement of pure network RTT. |
| QMP screendump command | 7.32 ms | 11.86 ms | PPM path actually used by the client, including shared-lock acquisition and command acknowledgement. |
| PPM read / BGR decode | 6.56 ms | 9.63 ms | Client-side file read and decoding. |
| Frame copy | 1.09 ms | 4.31 ms | Separate store/copy measurement. |
| Whole capture path | **16.29 ms** | **32.19 ms** | Directly measured per capture; not a sum of independent medians. Max 62.75 ms in 77 captures. |
| QMP input command acknowledgement | **0.87 ms** | **1.94 ms** | 150 zero-relative-motion probes while capture continued. No pointer movement or clicks; this is not guest input-to-display latency. |
| Input command lock wait | 0.0007 ms | 0.51 ms | Max 6.15 ms. |
| VM status command | 0.49 ms | 0.71 ms | 302 samples; max 12.74 ms, including occasional shared-lock contention. |
| Held-input ledger update | 0.033 ms | 0.088 ms | 200 local writes with a fake transport, no real keyboard injection. Not a keyboard round-trip benchmark. |
| Empty six-slice batch, no model | **204.24 ms** | **213.49 ms** | 50 batches using the real environment/capture; local baseline near **4.90 batches/s**, not 4.99. |

The HTTP timer begins after request JSON serialization and ends when `requests` returns the full non-streamed response body. It excludes screenshot capture, JPEG preprocessing and later response parsing. The optional probe's raw `request_ms` ends before extracting diagnostic metadata; paired native logs include an additional median **0.140 ms**, P95 0.172 ms, max 0.316 ms from instrumentation. This does not explain the hundreds-of-milliseconds difference. Server `_gpu_wall_ms` is a **wall-clock section** around server CPU/GPU work and synchronization, not a CUDA-kernel-only duration.

There are two real client-side issues to retain rather than attributing all loss to the model:

- `GeneralGameEnv._execute_one_step` checks realtime/focus state before starting its per-slice deadline. On QMP, the periodic VM-status RPC can therefore add time outside the 33.33 ms slice budget. Linux wait/scheduling overhead also contributes. This agrees with the 204–205 ms batch measurements; it differs from the much cheaper native Windows foreground query/high-resolution wait path. The core scheduler was **not changed during this investigation**.
- Background QMP capture is independently paced at 5 FPS. The model samples a cached frame: cache-frame age median **101.75 ms**, P95 191.45 ms, max 220.12 ms in this run. This age is outside the HTTP timer and can affect control responsiveness even though capture itself takes about 16 ms. It is a capture/sampling-phase issue, not proof that pointer precision alone caused inaccurate clicks.

The Linux run therefore has both local cadence overhead and model-wait gaps. Frame age is a further responsiveness limit that the 4.747 FPS count does not describe. A comparison against native 4.99 FPS should align these definitions, task/context, output tokens and server timing; no same-scene native A/B result was available. Pointer settings, core timing/capture policy, Windows resources and remote model configuration were left unchanged. The optional `scripts/qmp_cost_probe.py` reproduces the no-model cost probe after stopping the sole input owner; it does not restart the benchmark or issue nonzero inputs.

## Host display / 本机显示 follow-up

On 2026-12-05, the actual Intel-wired 2560×1600 internal panel and GNOME Intel renderer were verified while NVIDIA remained assigned to Windows. GDM was restored, and the user confirmed the Ubuntu desktop/login. Exact-PCI Mutter preferred-primary/ignore tags were installed on the host; this did not change the MUX, boot binding, guest resources, model service or Windows lifecycle. The NVIDIA-ignore behavior after a future GPU return, another complete handoff and a host reboot remain untested.

The initial TigerVNC viewer rendered the 1920×1080 guest image at original pixel size inside a larger XWayland drawing area, producing an unexpectedly small image. A native GTK-VNC viewer with proportional auto-fit corrected that, and the user confirmed the size. The user then observed tearing and chose VNC for remote control only, with physical HDMI as the next local-output test. The local viewer and temporary Unix listener were removed; the existing authenticated remote console remains available. Physical NVIDIA output and its capture are not marked passed by this experiment.

A short no-model probe collected 50 screenshots in each 10-second viewer-off/on segment. QMP command median was 7.88/7.69 ms, and the local viewer used about 0.44 CPU core in the on segment. The first query after closing still contained a transient VNC-client record, so this is preliminary diagnostic evidence, **not a clean observer-free baseline**. The model client was never restarted; no gameplay-throughput improvement is claimed. Final cleanup confirmed no VNC clients, no temporary local listener, and unchanged Windows container identity/start time.

The prior 257-second run's request payloads averaged approximately 208 kB; at 4.743 requests/s this is roughly 7.9 Mbit/s of application-layer model upload before protocol overhead, independent of console traffic. QMP PPM transfer remains local. Viewer encoding, LAN transport and model upload must be measured separately rather than inferring compression failure from total traffic.

The user subsequently connected a monitor directly to the laptop HDMI port and reported no signal. A one-shot read-only probe in the actual logged-in Windows session confirmed one active 1920×1080 VirtIO screen, NVIDIA's six possible output IDs but **zero connected displays**, and unavailable HDMI paths in Windows DisplayConfig. The Intel host also detected no new external connector. This is a failed hot-plug detection test, not proof that physical output is unsupported or that the cable is defective. No display mode, driver, GPU binding or VM lifecycle was changed. The diagnostic exited and its exact guest files were removed; the game process remained running and the client stayed stopped.

The current container QEMU build exposes `none`, `egl-headless`, `curses`, `spice-app` and `dbus` display backends, **without GTK/SDL**. A native GTK/SDL QEMU window cannot be enabled in this image as-is. The user then explicitly approved one normal Windows shutdown/start to enable a same-host SPICE viewer for the existing virtual framebuffer. The original qcow2 inode/device and preserved TPM/firmware were retained; NVIDIA stayed assigned with device status 0, while GDM/HAPI/SSH/Tailscale remained active. The private Unix channel and native viewer were deployed, and the user confirmed the local window works. HDMI still showed no signal after restart. The user re-entered Genshin and confirmed normal game display with no obvious tearing. A subsequent viewer-close/reopen check retained the same Windows identity/start time and responsive game process. The bounded 8-second segments had zero VNC clients, zero SPICE channels when closed, and four Unix SPICE channels when open; QMP screenshot-command median was 9.29/9.59 ms. The viewer used about 0.93 CPU core in its active segment, while game-scene variation affected QEMU CPU snapshots; this does not establish a throughput improvement. NVIDIA showed a 36% / 883 MiB snapshot while physical display output remained disabled, consistent with rendering onto the VirtIO screen. NVIDIA rendering copied by Windows onto the VirtIO screen can be displayed there, as already proved by game screenshots. A separate NVIDIA scanout remains invisible to that virtual framebuffer.

## Native viewer input option / 原生查看器输入选项

The local launcher now uses Ubuntu `spicy` 0.42-4build1 and its existing **Options → Disable inputs** menu item; no custom viewer GUI or QEMU fork is shipped. Each new launch writes `disable-inputs=true` into dedicated private settings. View-only applies to this viewer, independently of QMP. Manual control still requires stopping the client first; no control arbitration is implemented. The window now opens outside full screen so the menu is visible. Full screen can be selected explicitly with View → Fullscreen / Shift+F11.

Native GTK action checks confirmed the option starts checked, can be unchecked, and is checked again after closing/reopening the viewer. Windows container identity and start time were unchanged, and the client stayed stopped. The first full-screen attempt hid the menu, which the user reported; the launcher no longer starts full screen. After showing the native menu, the user confirmed that disabling/enabling manual control works. A final new-launch check verified both the visible menu bar and the checked default; the window was then maximized for viewing. These checks concern the native option and viewer lifecycle, not model or gameplay throughput. This viewer change did not restart Windows or alter the QEMU channel, GPU binding or model server.

## Five-minute SPICE run and pointer-routing fix / 五分钟与指针修复

The user requested a new 300-second run with the local SPICE window open and no VNC viewer connected. The full window was **2026-12-05 22:18:58.850–22:23:58.850 Asia/Shanghai**, from the first successful observation. This was **before the mouse-routing fix below**. It measures loop throughput, not successful GUI control or complete game competence.

| Measurement | Actual result |
|---|---|
| Complete seconds | 300; finite deadline reached, normal exit 0, no OOM, held-input ledger empty |
| Captured frames | 1,499 / **4.9967 FPS** |
| Model samples | 1,427 / **4.7567 FPS**; unique frames 4.7533 FPS |
| Successful replies | 1,426 / **4.7533/s**, no completed inference errors |
| Completed batches | 1,425 / **4.7500/s**; one interrupted batch at stop |
| Executed action slices | 8,553 / **28.5100 Hz**; nonzero slices **21.3733 Hz** |
| HTTP time | All-response median **118.26 ms**, P95 156.40 ms; action-only median **118.03 ms**, thought-output median **310.34 ms** |
| Batch duration / observation age | Median **205.20 / 99.88 ms**, P95 214.46 / 192.06 ms |

During that run the user saw the cursor move toward the close button and snap back when clicking. The model text repeatedly described ineffective clicks and speculated about an account problem; that speculation was not diagnostic evidence. A subsequent isolated Windows test proved a routing error: the active absolute HID Tablet received button events with its old coordinates, while relative movement went through PS/2. All three tablet-active trials snapped back, for example **(200,450) → (340,390) → click → (200,450)**. Selecting PS/2 for both event types kept **(340,390)** after the click in all three trials.

The QMP client now selects a relative pointer before releasing/injecting input and restores the previous mode on normal exit. Its private atomic pointer record supports explicit recovery after SIGKILL. The native Windows backend, action protocol, core timing, Windows acceleration setting and remote model configuration were not changed. No Windows restart was needed for the fix.

Validation: **30 container tests, 27 passed / 3 skipped without pwsh**. Real Windows acceptance verified left/right/middle buttons, relative movement, wheel ±120, error/SIGTERM release and SIGKILL recovery; later button-down coordinates were **(460,440)** rather than the old **(400,400)**. Normal stop took 136.11 ms. The original pointer mode, VM identity and guest boot time were restored/preserved. Acceptance uses a fresh `--report-prefix` so repeated runs retain earlier evidence.

A separate **30-second model smoke test** completed 142 batches and produced W/RMB actions, but no LMB, so it does not prove model-selected left clicks. A final **controlled injection through the real client backend**, without model requests, opened the character panel and moved from (1600,140) by (244,-93) to click its close button at **(1844,47)**; before/after game images confirmed return to the open world. These are backend functional checks, not a second five-minute post-fix run or full model/game acceptance. The client ended stopped with released inputs, while Windows, the game and the local SPICE window remained available. Numeric reports/raw logs and account-bearing images remain private.

## Mouse sensitivity and fresh QMP observations / 灵敏度与按需新图

A two-repeat, ten-vector Windows desktop comparison used the same 1920×1080 guest at 96 DPI, pointer speed 10 and acceleration/thresholds `[0,0,0]`. The original Windows backend's relative `SendInput` flags/structure were reproduced in the logged-in session and compared with the current `QMPInput.move_mouse` implementation, using identical six-slice vectors. **All 20 pairs matched the requested displacement exactly**, including `(300,0)`, `(-150,0)`, `(150,-90)` and `(17,11)`. This establishes equal cursor displacement under these guest settings, not equality with another PC's game sensitivity or raw-input camera response. The parser and original Windows input code were unchanged. A static-screen pointer move from `(700,500)` to `(900,500)` changed only the cursor regions in QMP screenshots; the game cursor was also visible on the restored game screen. A missing cursor was considered and ruled out for this tested path. Temporary guest diagnostic files were removed, pointer mode restored, and Windows identity/start time retained.

The previous QMP backend refreshed a screenshot independently every 200 ms, adding a cache phase of roughly 0–200 ms before model sampling. The immediate pre-change run measured age median **101.59 ms / P95 190.26 ms**. The first on-demand revision captured when an observation was requested, before dispatching its returned action; the pipeline follow-up below removes that serial capture boundary. Native Windows capture callbacks and the existing model/action protocol retain their behavior. Frame timestamps start conservatively at the QMP request rather than after the image copy, and logs separately include `observation_capture_duration_ms`. Capture failure or cancellation cannot silently publish the old frame.

A complete **60-second** real-game run on 2026-12-05 recorded **267 model samples / 4.4500 FPS**, **1,594 completed action slices / 26.5667 Hz**, and 265 completed batches. Frame-age median/P95 was **13.83 / 21.29 ms**, capture duration **13.63 / 20.93 ms**, inference median **120.51 ms**, batch duration median **204.49 ms**, and handoff gap median **15.18 ms**. There were no completed inference errors; normal exit 0, no OOM, released-input ledger empty, pointer record removed, Windows identity/start time unchanged. **33 regression tests: 30 passed / 3 skipped without pwsh.** This synchronous revision added a serial boundary cost: its throughput is below the earlier roughly 4.75 FPS / 28.5-Hz result; scenes were not a controlled A/B, and nominal 5/30-Hz targets are not reported as achieved rates. Lower frame age is verified; elimination of model overshoot and overnight reliability remain unverified. The original sensitivity, prompts, server and action scheduler were not changed. Numeric/raw reports and account-bearing images remain private; the model was returned to its separately logged continuous main-story run afterwards.

## Windows cadence parity at 64Hz / 64Hz双端节奏对齐（2026-12-07）

Both backends now select an observation before dispatching the preceding response, then overlap inference and action. QMP uses a bounded background producer at nominal 30Hz and copies its latest healthy frame at the observation boundary, like WGC. This does not change the 1920×1080 / 64Hz display. Pixels/native bytes/timing metadata are published and selected consistently. The QMP-specific absolute batch clock is removed; both backends inherit the original per-slice relative timer, including delay/overrun and key-handoff rules.

On the same VM boot with no viewers, an unchanged original Windows client (`a383527`) and the candidate QMP image each completed 40 batches with a local fixed120ms reply and20 with fixed260ms. Each backend executed360 slices. The synthetic foreground receiver recorded all360 F8 down/up pairs across both backends, with no repeated downs; screenshots retained the expected foreground marker. There were zero capture-before-first-slice violations in116 checked boundaries. This is an instrumented synthetic test, without HTTP, actual model or gameplay-quality acceptance.

| Median / P95 ms | Windows120ms | QMP120ms | Windows260ms | QMP260ms |
| --- | ---: | ---: | ---: | ---: |
| Observation call | 1.57 / 3.28 | 0.61 / 0.96 | 2.07 / 4.11 | 2.06 / 5.37 |
| Action batch duration | 203.73 / 204.91 | 205.96 / 217.42 | 203.75 / 204.49 | 204.56 / 211.16 |
| Batch start interval | 206.15 / 208.47 | 207.39 / 218.68 | 267.28 / 270.65 | 266.19 / 269.04 |
| Receiver key-down to key-up | 33.87 / 35.52 | 33.95 / 36.42 | 34.01 / 34.95 | 33.83 / 36.15 |

Start intervals exclude the bounded final transition, which intentionally has no successor observation. Background capture eliminates the extra full screenshot at handoff: an earlier on-demand control measured228.36ms median QMP start intervals versus205.51ms Windows. Median alignment is close, but QMP transport/locking and OS timing still produce different tails; this is not a claim of identical latency or proven removal of game overshoot. Cached frame age starts at conservative QMP request time and is not directly comparable to WGC callback age.

Offline validation:108 tests,105 passed/3 skipped without PowerShell. Capture-worker failure refuses cached observations and input; selected native screenshot bytes remain tied to the observed frame after newer publication; idle cancellation joins the capture thread. Both QMP phases closed normally, released their held-input ledger and restored the pointer. Windows exited0 without OOM; the GPU and host inference service were restored. The production game/client stays stopped.

## Pipelined capture and absolute action deadlines / 取图流水线与绝对截止时间

Historical implementation and measurements from 2026-12-06; superseded by the 2026-12-07 Windows ordering/timing parity fix. The numbers below describe the previous scheduler and do not validate the current implementation.

That QMP implementation queued fresh capture, preprocessing and HTTP inference together in the inference worker, concurrently with the current action batch. The native Windows backend retained its original ordering: `WindowsCapture.start_free_threaded()` supplies callbacks continuously, while an observation request copies the latest frame and submits inference. Its QMP six-slice clock used batch-wide absolute deadlines and rebased missed slots. This improved aggregate throughput but changed capture/action ordering and compressed later slices after scheduling delays. The current code restores the synchronous observation barrier and inherits the Windows per-slice relative scheduler; capture/RPC costs are reported rather than recovered by shortening slices.

An initial pipeline trial is retained privately; its cross-batch phase adjustment was replaced to prevent late replies from shortening the next batch. The **final complete 60-second run on 2026-12-06** recorded:

| Measurement | Final result |
|---|---|
| Model samples / completed action slices | 289 / **4.8167 FPS**; 1,725 / **28.7500 Hz** |
| Model-cycle interval | Median **200.989 ms**, P95 **245.795 ms** |
| Action-batch duration | Median **200.656 ms**, minimum **200.115 ms**, P95 **201.854 ms** |
| Batch handoff | Median **0.302 ms**, P95 **45.072 ms** |
| Frame age / capture duration | Median **11.816 / 11.767 ms**, P95 **17.486 / 17.476 ms** |
| Action-only response group | 273 replies; HTTP median **124.92 ms**, capture-to-reply median **142.32 ms**; one over 200 ms |
| Thought-output response group | 16 replies; HTTP median **300.47 ms**, capture-to-reply median **318.20 ms**; all 16 over 200 ms |
| Regression and shutdown | 36 tests: **33 passed / 3 skipped** without pwsh; normal exit 0, no OOM, zero completed inference errors, held-input ledger empty, pointer mode restored, no in-batch deadline rebases |

The ordinary cycle now approaches 200 ms without reinstating the old 100-ms cache age. The complete-window rate remains below 5 FPS because slow responses still exceed the action window; no model parameters or prompt were changed to hide that limitation. Windows identity/start time remained unchanged. These measurements verify pipeline cadence and freshness, not elimination of overshoot, full game competence or overnight stability. Numeric reports, the tested source patch and game-bearing images remain private. The continuous main-story run is resumed with the final image and a fresh log segment.

## Viewer failures and reduced-memory recovery / 查看器故障与降内存恢复

On 2026-12-06 the native Wayland viewer exited at **00:27:15** and **00:31:09**, both with `Error flushing display: Resource temporarily unavailable` and status 1. Viewer memory peaks were 111.7/114.2 MiB under its 384-MiB ceiling. The installed GTK 3.24.52 [event source](https://github.com/GNOME/gtk/blob/3.24.52/gdk/wayland/gdkeventsource.c#L59-L63) immediately exits when `wl_display_flush` fails; [Wayland documents EAGAIN as a condition to wait for writability](https://wayland.freedesktop.org/docs/html/apb.html). The precise source of the transient display backlog was not traced. The launcher now selects `GDK_BACKEND=x11` only for this viewer, using the existing XWayland server. Its process environment and X11 client-window PID/WM_CLASS were verified. View-only remained enabled. The user accepted **lower image quality but smoother motion**; this feedback does not claim higher sharpness.

A later closure had a different cause. At **00:37:26** the host kernel reported `global_oom` and killed the QEMU `windows` process, with about 8.08 GiB anonymous RSS; the container's own ceiling was 10 GiB. Only 148 KiB of host swap remained free. A small allocation in the action-broker container invoked the OOM killer; that does not establish a broker leak or justify stopping it. The client had exited at 00:37:21, and the X11 viewer's SPICE channel closed when QEMU was killed. This third closure had no repeated GTK/Wayland flush error. It is a host-wide capacity failure, not evidence that the X11 bypass failed or that raising the QEMU limit would help.

The user explicitly requested **6 GiB Windows RAM**. The game profile now retains 8 vCPU, uses a 6-GiB guest allocation / 8-GiB container and memlock ceiling, and requires at least 8 GiB host available memory before start. With Windows already stopped, the original config and small firmware/TPM identity were backed up privately. The original 220-GiB disk inode was retained; no disk, partition, game file or installation was replaced, and the GPU stayed bound to VFIO. The recreated container booted the existing Windows, which reported **8 processors / 5.93 GiB usable RAM**, NVIDIA status 0, and a resumed game image. A boot-time host snapshot had approximately 4.35 GiB available RAM and QEMU about 6.20 GiB; these are snapshots, not overnight stability proof. Host swap remained largely occupied and was not force-cleared.

Old held-input/pointer records were explicitly released before opening the game. The game resumed through its normal entry screen, and the user requested restarting the client with the same built-in Chinese prompt and main-story instruction; logs use a fresh segment. The local viewer remains on X11 and defaults to viewing only. HAPI, SSH, Tailscale and the Intel desktop stayed available. The 00:14 overnight segment was interrupted by this failure; a complete successful overnight test is **not** claimed. Memory rollback requires normal guest shutdown and adequate host headroom; restoring an old TPM snapshot onto a changed disk is not part of a RAM rollback.

## Optional OEM activation

The original MSDM table was mounted read-only during an explicit normal shutdown/start experiment. Windows could see the firmware key, but installation through the licensing API did not succeed. The captured managed exception code was `0x80131500`; Windows remained Professional, unactivated (LicenseStatus 5, status reason `0xC004F034`). The underlying edition/license mismatch or eligibility reason was **not established**, and the generic exception must not be treated as proof of a Home-only key. The key was not printed, exported into Git/images, or placed in command arguments. The base configuration without MSDM mount was restored by normal guest shutdown/start. This is nonblocking.

## Launcher and nested-game import / 启动器与嵌套游戏复制

The earlier desktop-only snapshot had 186.19 GiB free on C:. The user subsequently uploaded the complete source `E:\miHoYo Launcher` tree through SCP and chose the original 220 GiB system disk for both Windows and the game. The 40–60 GiB update reserve is advisory; it is not a proven requirement for this copy. No system disk expansion or recovery partition change was performed.

- **Destination:** `C:\Games\miHoYo Launcher`; launcher `launcher.exe`; game `games\Genshin Impact Game\YuanShen.exe` under that root.
- **Copied:** 8,732 files, 152,568,707,371 bytes (142.09 GiB). The direct streaming phase completed successfully in **725.1 seconds (12 minutes 5 seconds)**, about 199.6 MiB/s averaged over the remaining data. This excludes earlier preparation and the initial 0.75 GiB transfer.
- **No full-file verification:** the user explicitly requested direct copying without SHA256. Earlier 823 files/800,310,495 bytes had been transferred with hashes to a temporary G: disk; they were copied back to C: before the direct remainder. The whole tree has not been rehashed or checked by the official launcher.
- **Capacity after copying:** C: 218.81 GiB total / **39.63 GiB free**; host **138.60 GiB free**. Free space changes over time. If a future update needs more, assess host space and the recovery partition before expanding.
- **Only the original disk is attached:** the temporary G: disk was detached after normal Windows shutdown/start. Its small allocated rollback image remains offline; it does not reserve another 300 GiB of physical storage.
- **Staging and cleanup:** Ubuntu staging contains no files after the authorized per-batch reclamation. Original source PC files were not touched. The temporary authenticated bridge listener, non-root loopback relay and private guest transfer configuration were removed. No persistent transfer service was installed.
- **LAN console follow-up:** a separately authorized host relay exposes the existing authenticated console only on the home LAN subnet. HTTP 401/200, WebSocket 101/RFB and source restriction were checked on the host; access from a second physical LAN computer has not been independently tested. No QMP/QGA/RDP was exposed.

文件已复制到C盘，启动器入口为 `C:\Games\miHoYo Launcher\launcher.exe`，定位已有原神时选择 `C:\Games\miHoYo Launcher\games\Genshin Impact Game`。复制完成时按用户要求未运行整套哈希或官方资源校验，也未启动游戏/模型；后续实景控制结果见上方独立记录。启动器可能仍需重新定位原E盘路径、自更新或补运行库；相关操作和完整复制命令见 [English guide](GAME-TRANSFER.md) / [中文指南](GAME-TRANSFER.zh-CN.md)。

**Unverified beyond the live-game scope above:** long-running model gameplay/performance, repeatable game/anti-cheat/update compatibility, independent passed-through display capture, reliable repeated GPU switching, RDP login and skipped native Windows installer cases. QMP/noVNC still captures only the virtual display; the observed game was actually present on that display.

## Reproduce and recover

Follow [VM preparation](README.md), [Linux client installation](../../client/docs/INSTALL.md#linux-qemu) and [configuration](../../client/docs/CONFIGURATION.md#linux-qemu). From the repository root, with private path configuration already prepared:

```bash
export LUMINE_DEPLOY_ENV=/absolute/private/client-deploy.env
client/scripts/client.sh test
client/scripts/client.sh probe
python3 deploy/qemu/acceptance.py --runtime /absolute/private/windows-vm \
  --deploy-env /absolute/private/client-deploy.env --synthetic-desktop-confirmed
```

Inspect the synthetic test before running it, and stop other input owners. The guest-side test is compiled once, runs in the interactive desktop and is closed/cleaned in `finally`. State-file sharing failures retry sampling rather than creating modal dialogs. The client uses only manual target readiness in phase 1, not automatic guest focus detection. Failed test screenshots are opt-in via `--save-failure-frame` and remain private.

Normal client stop releases input. After a hard kill/disconnect, stop the old owner, run `client/scripts/client.sh release`, inspect/remove an exact orphan temporary frame if necessary, then inspect the console before reconnecting. To roll back deployment, stop the client, shut Windows down normally, select a reviewed prior definition and retain the complete disk/TPM/firmware state. Do not delete volumes, replace the disk or mix inconsistent identity snapshots.


## Client flight recorder / client 故障回溯（2026-12-06）

- Added default private SQLite runtime/step/action records and native-resolution JPEGs. Runtime events keep 24 hours; actions and screenshots use count-only retention (108,000 slices / 3,000 images), across pauses and restarts. No screenshot/action age expiry. Additional bounds: 108,000 steps, 4 GiB images, 512 MiB database; explicit storage-pressure events and bounded queues. See [English logging guide](../../client/docs/LOGGING.md) / [中文日志说明](../../client/docs/LOGGING.zh-CN.md).
- The 03:56 incident's direct trigger remains the 2-second stale-frame guard; its underlying stall is not retrospectively established. QMP lock/RPC timings, pending phases, file decode/store timings and exception chains now make future stalls distinguishable. Cleanup retains observation identity before capture, records failed pending captures and independently drains workers/records without hiding the first exception.
- Final image tests: **46 total, 43 passed, 3 skipped** (PowerShell unavailable). Regressions cover count retention across multi-day pauses/restarts, runtime expiry, orphan cleanup, disk errors, separate QMP lock timeout, six actual scheduler slices and simultaneous capture/action/release failures preserving the original guard error.
- Isolated 60-second, no-network/no-VM recording benchmark: 300 synthetic 1080p images and 1,800 action rows; runtime-event JSON payload 2,679 bytes, actions 622,930 bytes, steps 338,208 bytes. Producer median/P95 0.609/0.815 ms, process CPU 4.013 seconds, peak process RSS 61.39 MiB. Images total 424,213,200 bytes (high-entropy synthetic texture); runtime baseline extrapolates to about 4 MB/day. This is not full-client memory or live gameplay latency.
- Real Windows **read-only** 100-capture/5Hz check retained 100 screenshots and 100 step records. Capture median/P95/max 18.89/26.58/39.03 ms; QMP RPC median 11.83 ms, lock median/P95 0.013/0.062 ms, read/decode median 5.79 ms. Images averaged 203,436 bytes. No model requests, keyboard/mouse events or VM restart; VM ID/start time unchanged. Test images lived only in ephemeral memory storage.
- `lumine2-client:phase1` now points to the verified recorder image; `lumine-client-logs` initialized with readiness events only and the stopped-client export command verified. The existing 03:56 failed container remains stopped and intact; this does **not** claim a new real gameplay session or an overnight acceptance. Remove/recreate the stopped client only when intentionally starting a new session. Existing host logs remain preserved, new defaults use the named volume.
- Rollback image: `lumine2-client:before-flight-recorder-20261206`. Stop client first, restore the old image tag and original host-log bind/Compose if reverting the default logging layout; retain the new diagnostics volume and VM data. No remote server/QEMU/GPU changes are involved. Explicit legacy JSONL exports and opt-in throughput artifacts remain outside automatic recorder cleanup.


## Live flight-recorder startup / 真实client落盘验收（2026-12-06）

The user requested starting the new client and pushing after successful verification. At 10:23:40 CST the existing Genshin Chinese prompt / main-story instruction resumed with unlimited steps and managed logging (no extra append-only JSONL). The game was opened normally and its visible Enter Game button selected before client control; no Windows restart, GPU handoff or remote-server deployment was performed. The local spicy window was reopened in its default view-only X11 mode.

Two live database snapshots confirmed growth from **106 completed steps / 641 action slices / 108 images** to **349 completed steps / 2,094 action slices / 350 images**. All 349 completed batches had six completed slice records, model replies, component timings and existing referenced screenshots. First/middle/latest JPEGs decoded as 1920×1080×3; no missing indexed files, missing step images, recording failures, stale-frame guards or storage-pressure events were observed. The second snapshot used 98,312,742 image bytes and a 6,008,832-byte database. The extra frame/current action tail in a live snapshot is expected from the overlapping pipeline.

The client remains running after validation, so these counts are a checkpoint, not a final run total or overnight stability claim. The original failed client container was removed without deleting volumes after the user's explicit request; existing host logs and the new recorder volume remain. Windows ID/start time were unchanged. Full test results remain 46 total / 43 passed / 3 PowerShell skips; the strengthened timestamp-expiry/count-retention assertions were rechecked in the 10-test recorder suite. Runtime source fingerprint in session metadata matches the deployed image; screenshot/model content stays private.

## 2026-12-06 20:34 CST — external thought deployment

Server implementation main ed0885c was backed up and applied inside the existing server container, then restarted by the operator. Actual Python 3.13 environment passed 59 selected CPU tests; seven GPU requests returned valid actions, retained both external thoughts and continuous episode turns, without game input. Full CUDA production image was not rebuilt.

Client started 20:29:11, image manifest d1eb541b2cf9 / container854199f96d8d. Default thought_prefix+Adaptive keeps one fixed follow-instructions system, negotiates external_thought_v1 and verifies exact acknowledgements. 97 offline tests:94 passed/3 skipped. Live sample:13/13 acknowledgements, eight plan versions retained prior reasoning, one system hash, zero server system-change resets; pause had no new API starts, resume succeeded.31 installed source files match. Screenshots show distance221m then93m; this is local progress, not a controlled efficiency comparison or completed quest. Existing lifecycle and silent logging remain.

Private external-thought-deploy-latest.json locates exact backups/evidence. Restore the previous client config/container/image only after stopping the current controller; server rollback restores backed-up files and needs another operator container restart. Preserve current learning/logs/model/cache.

## 2026-12-06 independent actor follow-up

Final client22:02:11 keeps its own continuous inference/action loop and consumes only newly published DeepSeek hints. No-hint, expired-hint and model-pause states continue actor inference; no placeholder or periodic old-hint injection. New hints do not interrupt in-flight replies/actions. Receipt-consumed hints are not replayed after malformed actions or context recovery. Manual pause and true peer faults retain shared stop semantics.106 isolated tests:103 pass/3 no-pwsh skips. Initial live audit:8 autonomous turns before first hint,6 single-use hints/6 matching receipts,360 unmodified turns,one system prompt and retained reasoning. Manual pause starts no new calls; resume needs no plan.31 actual DeepSeek decisions accepted at median1.30/max2.56 s with reasoning none;602 actor records/604 native screenshots without missing images. Windows and remote server unchanged. Exact final run/evidence/backups remain in the private deployment index; no long-run or comparative gameplay claim.

Final follow-up snapshot:381 actor requests,49 autonomous before first valid guidance,5 hints/5 matching receipts with no duplicate version,376 turns without injection,one system and retained history. First DeepSeek round had an invalid assessment enum and recovered to18 accepted rounds while the actor kept running. No actor errors/fault;31 deployed source files matched. Counts are asynchronous snapshots, not one transaction.

## 2026-12-06 external-only generation acceptance

Server allow_self_thinking=false preserves reasoning-mode SASH while disabling voluntary/forced thought generation.108 client tests:105 pass/3 skips;22 protocol/44 actual-container CPU tests;36 zero-input GPU calls with18 hints,zero generated reasoning,15 retained episodes and36 continuous turns. Initial smoke used an incomplete system and triggered format retries; corrected production prompt passed. Client22:37:11 restored:458 verified zero-reasoning receipts,8 hints injected once,450 turns without injected text,one system/retained history,4.96 observations/s. Eight injection calls max182.20ms; occasional regular turns still overrun. Later897 batches executed/no fault,with8 diagnostic screenshots dropped nonfatally. Private index preserves image/config/server source backups. This is not a controlled game-quality comparison.

## 2026-12-06 continuous visual decision acceptance

Client-only Schema v4 removes action/receipt/capability/outcome input and task contracts/verification windows. Preserve normal4-second cadence,reasoning none,1536 output tokens and original hint/speech limits.102 tests:99 passed/3 skipped. Actual audit:15 accepted decisions/1 recovered malformed output,exact four output fields,no forbidden structured input,median request interval4.025s/HTTP1.246s;330 actor requests with zero self-generated reasoning,14 single-use hint injections and one fixed system. Later42 accepted/1 recovered format failure,875 executed batches and883 native PPM without missing references/no fault.31 deployed sources matched. Prior memory/diagnostics preserved;server andWindows unchanged. This verifies wiring/continuity,not gameplay quality or long-run stability.

## 2026-12-06 final operator shutdown

Client andWindows/QEMU stopped normally(exit0/noOOM),after stopping the local viewer and verifying zeroSPICE/VNC clients. Guest identity/data andflight/planner evidence remain. HostGPU/audio drivers restored;existing gpu-inference returned healthy and a real0.6B embedding succeeded(HTTP200,1024 finite dimensions). Local desktop remained active. Gameplay is stopped by operator intent,without automatic restart.
