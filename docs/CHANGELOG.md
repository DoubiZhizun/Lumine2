# Changelog

## 2026-12-05 — Linux/QEMU client, phase 1

- Preserve the fork's server memory/loading changes and root server image. Add a separate Ubuntu client image/context, restricted Compose, build/start/stop/probe/recovery scripts and Linux QMP backend; retain native Windows input/capture.
- Reuse the installed Windows guest with its existing disk/TPM/firmware in an independent manual QEMU deployment. Add basic local QMP/QGA interfaces and authenticated console instructions, optional OEM overlay and bounded synthetic desktop acceptance.
- Keep the 5FPS / 30Hz target / six-slice action and model protocol. Add manual target readiness, fresh/dimension/VM-state checks, sole-client locking, interruptible stop, private held-input recovery and opt-in image logging.
- Synchronize English/Chinese README, installation/configuration, QEMU and game-transfer guides. Record actual desktop results and game/GPU/model limitations in [acceptance](../deploy/qemu/ACCEPTANCE.md).
- Validation: 21 client tests, 18 passed and 3 `pwsh` installer cases skipped; real Windows screenshot/input/normal-exit/error/SIGTERM/SIGKILL-recovery checks; independent lifecycle and persistent guest shutdown/restart. No game or GPU-capture success is claimed.
- Rollback: stop the client and normally shut down Windows before selecting a previous reviewed definition. Preserve all guest persistent state; no volume/disk deletion or remote server rollback is required.
