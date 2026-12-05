# Phase 1 acceptance / 第一阶段实际验收

status: verified within the desktop scope below
last_verified: 2026-12-05 (Asia/Shanghai)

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

Short post-start host available memory was 2.71 GiB; this is not game-load or long-running stability evidence. The client remains stopped. **No launcher/update, game/anti-cheat, passed-through game display/capture or model game loop was tested.** QMP/noVNC remains the virtual display. [Game profile and manual recovery boundary](README.md#manually-selected-game-profile) / [中文操作边界](README.zh-CN.md#手动选择游戏资源配置).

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

文件已复制到C盘，启动器入口为 `C:\Games\miHoYo Launcher\launcher.exe`，定位已有原神时选择 `C:\Games\miHoYo Launcher\games\Genshin Impact Game`。按用户要求未运行整套哈希或官方资源校验，也未启动游戏/模型闭环。启动器可能仍需重新定位原E盘路径、自更新或补运行库；相关操作和完整复制命令见 [English guide](GAME-TRANSFER.md) / [中文指南](GAME-TRANSFER.zh-CN.md)。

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
