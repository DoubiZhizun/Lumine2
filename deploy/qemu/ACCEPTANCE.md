# Phase 1 acceptance / 第一阶段实际验收

status: verified within the desktop scope below
last_verified: 2026-12-05 (Asia/Shanghai)

Based on user fork main `ff7a377922ff1f8510bcc21fb90b88a098ffe0e5`, delivered on `codex/client-linux-docker`. Existing `server/`, root `Dockerfile` and root `.dockerignore` retain their baseline contents. Client builds use `client/` exclusively. No remote model deployment/configuration was changed.

第一阶段仅验收 **Windows 虚拟显示桌面 + Linux client 基础控制**。不把本表写成原神、反作弊、独显画面或模型游戏闭环通过。源码和双语操作说明交付同一 fork，私有运行数据/原始事件证据不进入 Git。

| Check | Actual result |
|---|---|
| Persistent Windows | Existing Windows 11 Professional 26300.9457 reused; no reinstall/downgrade or disk replacement. 220 GiB qcow2 with original TPM/firmware/MAC retained. |
| VM resources | Desktop smoke: 4 vCPU / 4 GiB guest; 6 GiB container. An 8 GiB game configuration has not been accepted. |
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
| Basic console | Host loopback noVNC: unauthenticated 401, existing private credentials authenticated 200. Reach via existing SSH forwarding. New LAN relay/firewall rules not installed; RDP login not tested. |
| Cleanup | No synthetic guest process/files, running client or temporary frames left at delivery. Windows remains available, client stopped. No scheduled task, policy bypass or host manager created. |
| Original host services | HAPI/SSH/Tailscale path and original services preserved; workstation health snapshot ok. GPU stayed on the host, so no VFIO handoff/recovery was performed in this phase. |

## Optional OEM activation

The original MSDM table was mounted read-only during an explicit normal shutdown/start experiment. Windows could see the firmware key, but installation through the licensing API did not succeed. The captured managed exception code was `0x80131500`; Windows remained Professional, unactivated (LicenseStatus 5, status reason `0xC004F034`). The underlying edition/license mismatch or eligibility reason was **not established**, and the generic exception must not be treated as proof of a Home-only key. The key was not printed, exported into Git/images, or placed in command arguments. The base configuration without MSDM mount was restored by normal guest shutdown/start. This is nonblocking.

## Capacity and next user action

At verification, guest C: volume was 218.81 GiB total with **186.19 GiB free**; host had about 288.32 GiB real free space. Free space changes over time. Measure the actual source game size G first. Conservatively reserving 60 GiB for updates and 10 GiB for Windows leaves room for G of about 116.19 GiB; a larger source needs a fresh capacity assessment before copying. No disk expansion is authorized by this result.

Guest destination: **`C:\Games\Genshin Impact Game`**. Follow the [copy/launcher verification guide](GAME-TRANSFER.md) / [中文复制指导](GAME-TRANSFER.zh-CN.md). The source PC/share/channel has not been inspected or changed, and no game data was copied. The official launcher may still need patches and runtimes.

**Unverified:** Genshin launch/anti-cheat, passed-through GPU display/capture, an end-to-end model request/action game loop, long-running game performance, repeatable GPU switching, RDP login and the skipped Windows installer cases. QMP/noVNC captures the virtual display only. A separate real GPU capture path is required before claiming control of a passed-through game.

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
