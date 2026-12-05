# Changelog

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
