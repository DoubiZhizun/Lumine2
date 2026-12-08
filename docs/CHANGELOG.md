# Changelog

## 2026-12-08 — Port action continuity and native desktop controls

- Port the upstream client snapshot `LumineResearch/Lumine2@9c0ab7e`, restricted to client paths. Action continuity includes `960ca07`, `4894f0b` and `869108e`; native desktop features include mouse takeover, Windows window cropping/frame sizing and the reviewed experimental Linux backend. Retain the fork's planner, endpoint authentication, logging and QMP implementation.
- Keep adaptive continuity opt-in (`action_continuity.mode=adaptive` plus a per-game `action_profile`). Preserve six model slices and their relative timing; extend only explicitly profiled held keys, normally at most 180ms and never above the configured 250ms limit. Record slice duration separately from handoff duration. Stop/pause, stale or stalled captures, scene/focus changes and unavailable/incompatible successors release the held controls.
- Adapt both native and QMP schedulers. QMP retains its own input adapter, full guest capture and manual target confirmation; base initialization/cleanup cannot open or close the host's native input. Handoff reads the recent VM-status snapshot without synchronous status RPCs, and checks the planner/takeover guard without invoking blocking focus restoration. QMP still cannot inspect guest window focus; transport/scheduler stalls are not hard real-time guarantees.
- Preserve upstream native helper implementations. Add explicit `--backend linux` selection while keeping the previous non-Windows QMP default; native setup completes before the countdown. Keep physical mouse takeover opt-in, discard responses captured before takeover, restore stop signal handlers on hotkey startup failure, and retain the planner package alongside the new prompt subpackages. Pin `jeepney==0.9.0` and include `install.sh` in client Docker builds.
- Validation: the final non-root client image `lumine2-client:desktop-continuity-20261208` (`f2b8bf0a60f7`) passes 271 regressions (248 passed, 23 skipped without PowerShell/Xvfb/GStreamer/D-Bus test prerequisites). Nine additional integration cases exercise the real native/QMP schedulers with virtual time and input peers, including 200ms slices, the 180ms cap, pause/stop/capture/request failures, native focus loss and QMP host-input isolation. All 61 runtime/test/dependency files match the image; installed packaging retains 6 game prompts, 4 mode prompts and the planner.
- No server files, production containers, host permissions, GPU ownership or VM state changed. No live game, native desktop or mouse-hook acceptance in this port; gameplay gains and overshoot effects remain unverified. The pre-port source is `c78aee3` (also retained as `backup/pre-client-controls-c78aee3`); revert this feature change or use that source to roll back. Existing deployed containers remain available.

## 2026-12-08 — Unified main, GPU identity and endpoint authentication

- Merge `codex/dual-model-planner` into `main`; develop and build both server and client from `main` while retaining the existing GPU OCR packaging and QMP/planner behavior.
- Pick upstream GPU identity reporting (`e3b26b2`) and endpoint/authentication fixes (`90d88ce`, `2fed72e`, `bc3c228`). Cache the executor device identity at startup and expose it in health/startup logs. Support `--model-api-url`, normalize addresses, preserve proxy mounts, authenticate sibling routes and refuse redirects.
- Adapt the fork's independent actor health probe to the same routing/authentication rules while preserving fresh connections and one confirmation retry. Verify authenticated proxy-mounted probes and refusal to follow redirects with real local HTTP fixtures.
- Validation: client 160 tests (157 passed, 3 skipped without PowerShell); Docker `protocol-test` 43 tests (42 passed, 1 skipped without NumPy); targeted CPU identity checks cover selected device, caching, UUID normalization, missing optional fields and health/startup publication. The full torch-based CPU suite was not run because its dependency download stalled. No production CUDA image build, live GPU validation or deployment in this change. Embedding placement and input control remain unchanged.
- Rollback: previous server main is `4c1bef1`, and the former client branch remains at `8524304`. Existing deployed containers and configurations are untouched; revert the selected feature commits to retain the unified branch layout.

## 2026-12-07 — QMP 1440p support and bounded overshoot comparison

- Accept 2560×1440 alongside 1920×1080 BGR captures, initialize the observation space from the real frame shape, and reject resolution changes during an active capture. Preserve the 1280×720 model resize, mouse deltas, six slices, timers and capture cadence.
- Verify exact native PPM reuse at both sizes and input/observation refusal after a mid-run size change. The isolated test image passed 109 regressions (106 passed, 3 skipped without PowerShell); the existing production image remains unchanged.
- In an authorized 600-second 1440p/64Hz game run, record 2608 complete batches and a confirmed map-X overshoot. Image fits still show missing final movement slices; a 1.04-second screendump also blocked the action worker on the shared QMP lock. This is a reproduced limitation, not an overshoot fix. Stop the test and VM normally, restore the original client container/name and host GPU model, and preserve the separate test configuration/evidence. No commit or push.

## 2026-12-07 — Standalone Windows WGC frequency probe

- Add a standalone, bounded Windows script for comparing a physical machine with the VM: default client-style BGR/cache processing and 5-Hz cache reads, plus a light callback-only mode after the library's native readback. Preserve the Windows update interval unless explicitly overridden.
- Report callback delivery rates, percentile gaps, BGR/cache costs, partial second buckets, display/library metadata and foreground PID counts. Write numeric JSON only, refuse output overwrite, stop capture on completion/Ctrl+C/errors, and never save frames or inject input. Frequency is not distinct-frame rate or input-to-image latency; source frame timestamps are not used.
- Validate known timestamp boundaries, partial buckets, empty windows and stalls offline. Actual interactive Windows smoke: both modes complete5seconds, produce1920×1080/64Hz metadata with the game foreground for25/25samples, and stop normally. This verifies operation, not the user's5090 performance. No production client/server changes or restart.

## 2026-12-07 — Restore Windows observation and action timing on QMP

- Complete the next observation before dispatching the previous response on both backends, then overlap inference and action. Record inference start when its worker actually enters, rather than when queued.
- Add bounded background QMP capture at the nominal 30-Hz action rate, selecting a consistent latest-frame image/raw-byte/metadata snapshot at observation time. A new full screendump is no longer paid between action batches.
- Remove the QMP-specific absolute batch clock. Inherit the original Windows per-slice relative timing, including late wakeups and overruns; preserve six-slice parsing, key handoff and release/recovery semantics. Retain the original 1920×1080 / 64Hz virtual display.
- Preserve synchronous capture failures in terminal records and runtime events even if input cleanup also fails. Cover early/late responses, capture-before-dispatch, initial status-check cost, late wakeups and overrun slices. Offline validation: 108 tests, 105 passed / 3 skipped without PowerShell. Real-backend synthetic acceptance is recorded separately; no real game/model quality claim.

## 2026-12-06 — Causal plan evaluation and repeated-failure budget

- Final real-run check: the repeated-inspection budget triggered at19:29:22 CST; client/container exited1 and both peers stayed stopped. No automatic restart or new inference calls. Task prerequisites remain unverified.

- Fix new plans being judged against images captured before their issuance after a slow API reply. Require an image at least one second after issuance plus a preceding acknowledged receipt. Hold failure-driven goal replacements until their verification window; retain visible-success, operator-change, pause and urgent recovery/combat paths. Log proposed versus adopted decisions.
- Count distinct failed attempts by run/intent revision/profile/skill within a bounded window. A proposal repeating a skill after three failures in180s faults both peers/container instead of endlessly reopening NPC dialogue. This conservative spending guard is not proof that a task is impossible.
- Final 95 regressions: 92 passed/3 skipped without pwsh. An initially mistimed test fixture was corrected before the final passing run. Repetition-fault isolated container exits1 and releases input/closes both. Live24 active-plan evaluations contain zero pre-plan/too-early/missing-receipt inputs, with9 premature replacements held. Gameplay success remains unverified; preserve old container/code/config/state and pin the new image independently before future rebuilds.

## 2026-12-06 — Grounded experience and coupled peer lifetime

- Put the concrete subgoal in the original system goal slot; retain sparse user-plan injection as a comparison option. Make Adaptive Thinking the default actor mode, with explicit Instant support. A small same-frame/short-sequence comparison shows mode-dependent behavior, not a general win; no remote-server deployment change.
- Add Schema v3 scene/evidence/outcome assessments and visible-success contracts. Record backend-acknowledged slices/keys/mouse independently of optional logs, exclude post-image receipts, and distinguish empty/unrelated input from attempted game-operation failure. Persist bounded attempts/candidate knowledge and profile by execution settings; deduplicate repeated assessments and downgrade contradictory knowledge. This is evidence-linked in-context adaptation, not weight training or proven ground truth.
- Bind both workers to one container lifetime. Startup requires both replies; transport/worker failure, bounded stalls, repeated malformed actor replies and prolonged missing plans unwind both peers/input and return nonzero. Operator pause stops new API inference; model pause backs off and is bounded by a failure budget. Keep manual/restart=no and nonfatal diagnostic IO.
- Final image: 91 regressions, 88 passed/3 skipped without pwsh. Three isolated no-network/no-VM container cases (either peer disconnects or planner keeps pausing) exit1 and release input/close both. Live auth/chat/SSE/pause-without-new-API/resume/learning endpoint pass. Short checkpoints retain actual API validation failures/latency and no gameplay-success claim; see acceptance. Preserve previous image/container/config/log/state for rollback; no commit/push in this change.

## 2026-12-06 — Authorized live dual-model deployment

- Build and deploy the client with logging isolation after operator credentials and explicit deployment authorization; keep it running after acceptance as requested. Preserve the previous image/container/config and all logs. No Windows/GPU/remote-server/viewer deployment change.
- Actual DeepSeek text and screenshot requests complete successfully. Real provider responses still sometimes add fields, emit a singleton memory object or exceed the plan byte budget; retain strict local rejection, add exact-key/array examples and constrain plans to 32 characters/128 UTF-8 bytes (Schema version 2, prompt v2). Do not silently normalize invalid output. Final built-image suite: 74 tests, 71 passed, 3 skipped without pwsh.
- Pass live unauthenticated denial, cookie login, SSE snapshot, chat deduplication/completion, preserved goal, zero-held-input pause and fresh-plan resume. Final checkpoint: 41 accepted rounds/zero failures, median 2.13 s/max 5.17 s with 3 requests over 4 s; 739 completed actor batches without reasoning. Native PPM and silent logging drops exercised; diagnostic evidence does not gate control. See [acceptance](../deploy/qemu/ACCEPTANCE.md) for limits. Long-run/game quality and external fault wake-up remain unverified; no watchdog or automatic VM recovery.

## 2026-12-06 — Logging failures no longer stop control (source only)

- Fix the flight recorder's fail-closed behavior: a full queue silently drops incoming evidence; initialization, write and export failures silently disable optional logging. Remove recorder/step-writer failure gates and emergency dumps. Optional diagnostic-history parsing/config exports no longer discard valid actor responses. Actual model, capture freshness and input safety failures remain errors.
- Save the same QMP capture's native PPM bytes directly, reusing the one read used for decode; no second JPEG encode. Keep 3,000 saved images across sessions, with no default image-byte cap (about 18.7 GB at 1080p); explicit recorder byte overrides remain available. Replace quarter-table cleanup with bounded 128-row transactions. Native Windows JPEG capture and model-input preprocessing remain unchanged.
- Separate DeepSeek live functional state from optional evidence. A bounded background writer handles forensic DB/images/cleanup; full queues and disk errors do not gate API requests, publish decisions, consume model failure budget or stop the actor. State/inbox/memory has its own small disk mirror and live in-memory state; a failed mirror marks acknowledgements volatile. Preserve unreadable-existing-intent safeguards. Keep bounded live round/SSE views and adapt offline inspection to the separate state path. Execution-feedback overflow also drops evidence silently.
- Make optional throughput recording failure nonfatal while preserving an explicitly requested finite deadline. Add fault-injection, real-loop, native-PPM and metadata-isolation checks. Final offline suite: 74 tests, 71 passed, 3 skipped without pwsh, in a non-root/no-network container with no real model/VM/log mounts. No new image build, deployment, API call, game input, restart, commit or push.
- Read-only investigation found the old deployed client exited again at 12:13:13 CST after its 11:58:16 restart, exit 1/non-OOM, with the same eight-frame backlog failure. Windows remained healthy. The prior peer recorded an earlier 11:22 exit and evidence pointing to DB cleanup blocking the writer. Source fixes are not yet in the old image; normal live operation and sustained logging require later deployment/acceptance. Rollback is per-file source review; preserve logs and game/VM data.

## 2026-12-06 — Opt-in dual-model planner, offline implementation

- Add a lightweight DeepSeek Responses/JSON Schema harness beside the client: one background request worker, sparse short-plan delivery, optional public speech, authenticated LAN HTTP/SSE, durable deduplicated inbox, scoped episodic/long-term game memory and count-bounded evidence. Keep the original single-model launch path.
- Force actor action-only requests after protocol verification; use a fixed system prompt and user-message plan injection on changes/40-observation refresh/context resets. Reject stale revisions and expired plans; pause at input checks and release controls. No remote-server implementation change.
- Record reconstructable request inputs/images, actual returned reasoning/stream events, all terminal outcomes, timings/usage and plan-to-action IDs. Keep 3,000 rounds with independent image references for retained requests and memory, byte/DB guards, private offline viewing/export and a durable optional fault outbox. Provide an external registry-entry template; whole-container exit detection remains a deployment integration item.
- Validation: 63 offline tests, 60 passed and 3 skipped without pwsh, in a temporary non-root container with no network or VM/production-log mounts. Check shell syntax, JSON/docs links, Compose overlay's loopback/non-root/capability contract and workspace links. No image build, actual API request, game input, VM/server/service change, deployment or push. Real key/Schema compatibility, cadence/quality/cost/gameplay and external event delivery await operator acceptance.
- Document future private configuration, game/account/save scopes, local/LAN access, evidence inspection and limits in client/docs/PLANNER.md and its Chinese companion. Rollback uses the existing single-model entry without planner options, retaining planner logs/state.

## 2026-12-05 — Exact per-second throughput probe and accepted partial run

- Add opt-in numeric event instrumentation, offline CSV/JSON/plot analysis and a finite no-model QMP cost probe; package the scripts in the independent client image. Preserve the original capture, inference, prompt/model and input scheduling paths; default startup remains uninstrumented.
- Record capture/model sample/unique frame/reply/batch/slice/nonzero-slice rates separately. Count actual slice completions and exclude partial final seconds; output failure requests a normal stop without preventing key-up cleanup.
- User requested 600 seconds, then stopped over unconfirmed pointer precision and accepted the elapsed data. Report **257 full seconds**, not ten minutes: capture 4.996 FPS, samples 4.747 FPS and action slices 28.436 Hz. Action-only response median 124.15 ms/16 tokens versus thinking 332.39 ms/65.5 tokens; full evidence and limits are in acceptance. No click-accuracy claim or mouse-setting change.
- Audit HTTP boundaries and separately measure capture/injection: HTTP excludes capture/JPEG; capture median16.29 ms, zero-displacement QMP acknowledgement0.87 ms, no-model batches204.24 ms. Retain actual limitations: VM-status checks outside slice deadlines and median101.75 ms cached-frame age. No core scheduler/capture or pointer-setting change was applied.
- Normal user-requested stop: exit 0, no OOM, empty held state and unchanged running VM. Earlier pre-sample permission failure excluded. Validation: four probe/analysis guard tests plus existing image regressions; no server or root Dockerfile change.

## 2026-12-05 — Live Genshin control and client-cycle verification

- Inspect the real game on the existing 1080p VirtIO surface. Confirm short camera/movement input through the unchanged Linux QMP backend and the existing model service; distinguish initially valid no-op responses from actual nonzero control.
- Record a continuous 30-second window: 137 requests, 135 completed batches, 119 nonzero batches, two reasoning outputs, 204.07 ms median batches and 0.97 ms median handoff. The two longer handoffs match reasoning requests exceeding the 200 ms action window. Normal stop 163.12 ms/exit 0, held state empty, VM identity unchanged.
- Record application-present samples near 30 FPS, including occasional long frames. Continuous-control sample P99 54.07 ms/max 144.84 ms; retain 1080p/resources. Do not claim physical display/browser FPS, long-running stability or full gameplay competence.
- Clarify continuous `--max-steps 0` versus explicitly bounded tests and how to follow client logs. No core client/server or remote service change; temporary measurement files cleaned, private raw logs/screenshots excluded from Git.

## 2026-12-05 — Explicit manual game profile and NVIDIA handoff

- Add an opt-in game overlay with 8 vCPU / 8 GiB guest, 8 CPU / 10 GiB container limit and two explicitly configured VFIO functions; keep the desktop baseline unchanged.
- Select the overlay through a private profile. Refuse startup unless the existing guest state is present, host available memory is at least 10 GiB, and the exact isolated two-function group is already bound to VFIO. Host service/device handoff remains a separately authorized manual operation.
- Actual authorized deployment: normal Windows shutdown, private identity/configuration and host-state backup, planned pause of local host GPU inference/GDM/power service, and 3060/audio handoff. Guest reports 8 logical processors, 7.93 GiB usable RAM and NVIDIA 621.47 with device error code 0. HAPI/SSH/Tailscale and authenticated LAN console retained; remote model server unchanged.
- Validation: Compose structure/merged resource and device contract, shell syntax, actual guest and Docker inventory, basic control-channel checks and document checks. No game, anti-cheat, real GPU game capture or model gameplay acceptance. Normal VM stop does not return the GPU; recovery is manual and preserves persistent guest state.

## 2026-12-05 — Direct launcher/game import into the existing C: disk

- Add a finite QGA-assisted streaming-tar importer for an existing SCP staging directory. Batches use a private authenticated Docker-bridge endpoint and a temporary non-root container loopback relay, with durable destination-bound progress and authorized staging reclamation only after successful Windows tar exit. No per-file SHA256 is performed in direct mode.
- Reuse the original system disk; restore the baseline VM definition without the temporary second game disk. Preserve the detached small rollback image and original source PC installation.
- Actual copy: 8,732 files / 142.09 GiB in `C:\Games\miHoYo Launcher`, with nested game under `games\Genshin Impact Game`. The direct remainder took 725.1 seconds; C: free 39.63 GiB and host free 138.60 GiB afterward. Temporary transfer resources were removed and Ubuntu staging files reclaimed.
- Update English/Chinese README and transfer guides; distinguish advisory update reserve from required copy capacity, make official resource checking optional, and record copying separately from launcher/update/game/GPU/model acceptance. Record the separately authorized restricted LAN console relay in acceptance.
- Validation: actual Windows tar batch completion, destination entry paths and volume inventory; importer syntax/import/help checks and documentation checks. No full-file rehash, launcher repair, game launch or model gameplay test. The original client desktop acceptance remains applicable; no client/server implementation change in this follow-up.
- Recovery: retain the original source PC copy; interrupted uncompleted batches keep staging files and may be retried with the same ledger/destination. Do not change destinations or delete attached guest state during recovery.

## 2026-12-05 — Linux/QEMU client, phase 1

- Preserve the fork's server memory/loading changes and root server image. Add a separate Ubuntu client image/context, restricted Compose, build/start/stop/probe/recovery scripts and Linux QMP backend; retain native Windows input/capture.
- Reuse the installed Windows guest with its existing disk/TPM/firmware in an independent manual QEMU deployment. Add basic local QMP/QGA interfaces and authenticated console instructions, optional OEM overlay and bounded synthetic desktop acceptance.
- Keep the 5FPS / 30Hz target / six-slice action and model protocol. Add manual target readiness, fresh/dimension/VM-state checks, sole-client locking, interruptible stop, private held-input recovery and opt-in image logging.
- Synchronize English/Chinese README, installation/configuration, QEMU and game-transfer guides. Record actual desktop results and game/GPU/model limitations in [acceptance](../deploy/qemu/ACCEPTANCE.md).
- Validation: 21 client tests, 18 passed and 3 `pwsh` installer cases skipped; real Windows screenshot/input/normal-exit/error/SIGTERM/SIGKILL-recovery checks; independent lifecycle and persistent guest shutdown/restart. No game or GPU-capture success is claimed.
- Rollback: stop the client and normally shut down Windows before selecting a previous reviewed definition. Preserve all guest persistent state; no volume/disk deletion or remote server rollback is required.

## 2026-12-06 — native external thought deployment

Default client injection is now thought_prefix with a fixed follow-instructions system, server capability negotiation, exact acknowledgement checks and explicit external/actor reasoning provenance. Native SASH keeps earlier reasoning episodes.97 tests:94 passed/3 skipped; actual server59 CPU and7 GPU checks passed. Updated existing server container and started new client20:29:11; initial13/13 receipts, single system/zero system-change resets and pause/resume verified. Full production CUDA image rebuild and long-run game quality remain unverified. Exact private evidence/rollback are routed by the host runbook.

## 2026-12-06 — independent actor and event-only guidance

The actor continuously observes, infers and acts independently of DeepSeek decisions. New hints are consumed once at native thought boundaries; missing/expired guidance and model pause do not gate action. No placeholder or periodic reinjection. Receipt consumption survives malformed actions and context recovery. Manual pause and actual shared runtime failures still stop input. Idle health uses independent short connections with one confirmation; realtime planning defaults to reasoning none after budget-exhaustion evidence. Final isolated validation:106 tests,103 passed/3 no-pwsh skips; actual startup without guidance, hint receipts, stable system/history and pause/resume verified. Final client deployed22:02:11, server unchanged. Backups and private evidence are routed by the host runbook; game quality and long-run stability remain unproven.

## 2026-12-06 — external-only generation with SASH

Add actor_mode=external and per-request allow_self_thinking=false, capability negotiation and zero-generated-reasoning receipt logging. External hints use the same bounded SASH episodes; plain turns continue actions without thinking.108 tests:105 pass/3 no-pwsh skips. Server44 CPU/22 protocol and36 zero-input GPU requests passed after correcting the smoke prompt to include the full native action format. Deployed22:37:11;458 live receipts confirm zero self thinking,8 single-use hints/450 unmodified turns,about4.96Hz. Backup/evidence routed by the host runbook; full CUDA image rebuild and long-run gameplay quality remain unverified.

## 2026-12-06 — continuous visual DeepSeek decisions

Schema v4 has four fields:state_delta,instruction,say,memory. Remove action receipts,automatic outcome/capability attribution,contracts,verification gates and instruction expiry from decision context/control. Preserve4-second normal cadence,reasoning none,1536 total tokens,32-character/128-byte hints and60-character speech. Actor/logging/true shared fault lifecycle unchanged. Legacy diagnostics remain read-only;new model-authored history uses visual_history_v4.102 tests:99 passed/3 no-pwsh skipped. Deployed23:12:08;input/output audit excludes prohibited data,330 zero-self-thinking receipts,42 accepted decisions/1 recovered format failure and875 executed batches/no fault. Server unchanged. Private evidence and rollback are routed through the host runbook.

## 2026-12-06 — stop gameplay and return the host GPU

At operator request,stop client and local SPICE viewer before guest shutdown. Confirm noSPICE/VNC clients,client andQEMU exit0/noOOM;preserve guest disk/TPM andall logs. Return onlyPCI01:00.0/.1 to nvidia/snd_hda_intel,restore the existing host inference container and verify health plus a1024-dimensional GPU embedding. Keep gameplay manual/stopped. Synchronize the final client implementation on codex/dual-model-planner and preserve server changes on main;no credentials or runtime artifacts belong in Git.

## 2026-12-08 — Stateful fixed-cadence decisions and native actor thoughts

Add opt-in decision_mode=stateful/Schema v5, bounded replaceable working state, stable-id belief/memory corrections and retractions, provenance references and native actor thought deltas. Preserve DeepSeek none/tool_choice none at 4 seconds (2 seconds configurable); use adaptive actor and first-person hints, with original external thought-only delivery turns. Remove duplicate recent history in v5, preserve legacy v4 state separately, expose cognition in the authenticated web view and keep the initial goal in fixed actor context.

Final image a752a695f133:119 offline tests,116 passed/3 no-pwsh skips. Real API schema smoke:2172 input/305 output tokens,zero reasoning,2.59 seconds, no game input. Client81bd2e3079da created/stopped with old container and config retained; ten-minute gameplay awaits explicit GPU handoff confirmation after automatic approval rejection. Server/CUDA image/dependencies unchanged. Host runbook records private evidence and rollback; this is not gameplay quality validation.


### Later acceptance and host restoration (2026-12-08)

Operator explicitly authorized the exact GPU handoff after the earlier approval rejection. Same client/actor ran a603.445-second window:142 accepted decisions,3 rejected malformed responses recovered,1 intent-revision discard;69 genuine native thoughts matched to raw actor logs,52 distinct external hints each delivered once,one fixed system andzero DeepSeek reasoning tokens.142 working-state updates,243 belief updates and9 retractions persisted;no new long-term memory was written,so its lifecycle remains offline-test coverage.2833 complete action batches,no genuine actor inference/control error. A finite observer was terminated by SIGTERM;the client/VM remained in the same run andthe active session completed the original deadline. Totals include startup/shutdown tail.

Input1056337 (cached212224),output40771 tokens;still high. Event-banner andquest-category mistakes remained despite one authenticated acceptance correction;gameplay quality improvement is unproven. Client/Windows exited0/noOOM,inputs andpointer restored,onlytwo PCI functions returned;host inferencehealthy andreal1024D embedding plushuman controls verified. Newclient/VM staystopped,old rollbackobjects/logs preserved. Server/CUDA image unchanged. Host report:docs/reviews/2026-12-08-lumine2-stateful-adaptive-test.md in the admin workspace.


## 2026-12-08 — Low thinking with a minimum four-second interval

Enable configured reasoning in Schema v5;only final bounded JSON updates cognition or guides the adaptive actor. Keep none-mode zero-reasoning validation. Example:low,4096 combined reasoning+JSON tokens,30s request/32s source-result age/45s startup. No independent hard reasoning allocation or JSON reserve is claimed. Live-SSE compute deadline exhaustion is recoverable without committing or consuming inputs;genuine transport failures retain coupled exit. Single-flight scheduling andactor ownership unchanged.

124 image tests:121 passed/3 no-pwsh skips.12 matched retained-input replays passed;low median4.214s,max11.373s,164–1578 reasoning tokens,andremaining semantic errors. Live 604.840s:117 accepted/4 rejected,31266 reasoning tokens,maxinflight1;actor completed74 batches during the longest planner round. Client/Windows exited0/noOOM;hostGPU/model andreal1024D embedding/human controls restored. Newdeployment remains stopped;old image/container/config andall state/logs preserved. Server anddependencies unchanged. Detailed report lives in the admin workspace at docs/reviews/2026-12-08-lumine2-low-thinking-test.md.


## 2026-12-08 — Interruptible explicit workpad experiment

Add opt-in workspace/Schema v6 with native thinking disabled. Keep one bounded, replaceable question/evidence/hypothesis/contradiction/next-check checkpoint, atomically saved with cognition_v5; use separate workpad_v1 and visual_history_v6. New user messages preempt only the active planner request; ordinary observations queue. Completed JSON alone commits; goal changes invalidate old checkpoints. Preserve adaptive actor ownership, fixed system/SASH, hint provenance and genuine shared-fault exit. Stateful/low remains available for rollback.

134 image tests:131 passed/3 skipped, including a real stalled SSE socket, request-scoped cancellation, transaction rollback, restart and duplicate-message behavior. Twelve retained-input calls verify two-step continuation; semantic errors remain and can be reinforced. New experiment image46707e75094c and stopped client f48ec8deb347 retain the old low container/config. Live ten-minute validation follows under the host runbook; server/dependencies unchanged.

### Live acceptance and host restoration (2026-12-08 13:03 CST)

604.825-second window: 139 accepted decisions, 5 recoverable validation failures, one user-message preemption and one stop cancellation. A live HTTPS stream with 42 events was superseded without committing; the next request carried checkpoint 23 and the new message. All 139 checkpoint transitions match persisted state; 19 native actor thoughts were forwarded and 73 distinct hints injected. The actor executed 2847 batches, including 22 during the longest planner round. HTTP median 2.949s, maximum 4.878s; input 1,290,094, output 59,091, native reasoning 0. Gameplay remained at elemental-trace search; quality and cost improvement are unproven.

Client and Windows exited normally; original PCI drivers/power and host GPU inference were restored, including a real finite 1024-dimensional embedding. Workspace remains deployed and stopped; low rollback objects and all state/logs remain. Server, dependencies and game input/display settings were unchanged. Full report: docs/reviews/2026-12-08-lumine2-workpad-test.md in the admin workspace.

## 2026-12-08 — OCR-first global decisions and native-only thinking schedule

Add opt-in observation_mode=ocr/Schema v7. A separate latest-frame worker reads CPU OCR through the existing control mount and an explicitly started SSH Unix socket; normal planner calls have text only. request_image consumes one next-call image attempt, with distinct ocr:/image:/thought: evidence ids and explicit invalid-reference feedback. Full local provenance, actor ownership, bounded state and old visual/low modes remain.

Deploy RapidOCR3.10.1/ONNX Runtime1.32.0 in an independent pinned CPU environment on server loopback; model warmup precedes health. WITH_OCR=1 supports future full-image builds, which are deferred. External SASH episodes remain, while only native actor thoughts reset the forced-thinking interval; runtime restart and two GPU requests verify 0→1→2 across external hints.

Final client image985e109f18c3/container b4a0b2661aec remains stopped with full workspace rollback retained. 144 client regressions:141 passed/3 no-pwsh skips;64 server CPU and26 protocol-build checks passed. 1Hz OCR60 calls:median149ms/P95 185ms/max236ms;45-second retained-frame integration:43 OCR/11 accepted planner rounds/four requested images/no fault. Matched input tokens fell21.6%, but task-category mistakes remain and no new gameplay test was run. Temporary tunnels closed; remote OCR remains available on container loopback. Admin report:docs/reviews/2026-12-08-lumine2-ocr-global-test.md.


## 2026-12-08 — OCR native low thinking without explicit workpad

Added Schema v8/stateful OCR with seven fields and no workspace field or workpad input. Native low reasoning uses bounded shared output and timeout budgets; user-message preemption and one-shot image requests are independent of workpad persistence. Archived workpad and cognition remain available for rollback. OCR retains the same four-result/six-second bounded recent window. Five new integration regressions cover absence of workpad/reasoning replay, image request consumption, OCR arrival during blocked inference, user preemption and rejection of workspace/partial responses. Final image tests: 149 total, 146 pass, 3 no-PowerShell skips. Deployment/live evidence is recorded in the admin workspace report.

## 2026-12-08 — GPU OCR with actor-priority admission and CPU fallback

Add isolated CUDA ONNX Runtime for PP-OCRv6 medium detection/recognition, finite recognition-width warmup, one-second/single-slot admission and per-stage actor-idle checks. Deferred GPU frames go to the independent CPU OCR, preserving frame identity. Measured 4411 actor requests; final 90-second replay returned all 90 OCR frames (3 CPU fallbacks), with action P95 134.979ms versus CPU baseline 134.956ms. This is contention evidence, not gameplay or hard GPU isolation.

OCR weights are external mount data. Optional GPU builds install independent GPU/CPU environments and remove default ONNX weights bundled in the RapidOCR wheel within the installation layer. The host tunnel accepts either engine; the current client image's frame validation passed over the Unix SSH tunnel. Native low/stateful-v8 remains the selected planner setup. Full production CUDA rebuild remains deferred.
