# Changelog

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
