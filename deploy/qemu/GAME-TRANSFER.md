# Copy the existing miHoYo launcher and Genshin from Windows 11

[简体中文](GAME-TRANSFER.zh-CN.md) · [Console](README.md) · [Acceptance](ACCEPTANCE.md)

Copy the **existing launcher installation and its nested Genshin directory together**, preserving their structure. The guest destination is **`C:\Games\miHoYo Launcher`**. Transfer directly from an authenticated read-only SMB share, or import an existing SCP staging directory on Ubuntu in bounded batches.

For a source parent such as `E:\miHoYo Launcher`, copy that parent's **contents** into the destination once. The game's resulting path is `C:\Games\miHoYo Launcher\<original relative game path>`, determined by the folder actually containing `YuanShen.exe` or `GenshinImpact.exe`. Do not assume a particular `games` subdirectory. This replaces the initial game-only transfer layout.

## Prepare and measure the whole parent

Exit both game and launcher, including the tray background process, on source and guest. Stop updates/predownloads. Use the launcher shortcut's Open file location and its game-directory action to confirm the nesting and matching region/channel/version/language packs. If the parent includes other games or predownloads, account for them and decide what belongs in the transfer. Do not treat the entire parent's size as Genshin alone.

Share only the selected parent, read-only, authenticated and limited to the recipient. No anonymous/whole-drive share. The source PC has not been modified; any new firewall rule needs its own exact authorized scope. Measure total transfer size T, including launcher and nested game:

```powershell
$sourceRoot = (Resolve-Path 'E:\miHoYo Launcher').Path
$files = @(Get-ChildItem -LiteralPath $sourceRoot -File -Recurse -Force -ErrorAction Stop)
$total = ($files | Measure-Object Length -Sum).Sum
[pscustomobject]@{ Files=$files.Count; Bytes=$total; GiB=[math]::Round($total/1GB,2) }
```

Guest free space, `(Get-Volume -DriveLetter C).SizeRemaining / 1GB`, must first fit T. A 40–60 GiB update reserve is a recommendation, not a proven installation hard limit; follow the current launcher requirement. Leave about 50 GiB real host free space after copying. A 220 GiB sparse disk is not 220 GiB free, and writes consume host space. Stop before copying if capacity is insufficient; this guide does not authorize partition/disk changes or user-data cleanup.

## Copy once inside the guest

Open `\\<source-PC>\<read-only-launcher-parent-share>` in guest Explorer and enter credentials locally, never in command arguments or chat. Guest NAT supports outbound LAN SMB without bridging or host Samba. Inspect an existing destination before mixing installations.

```powershell
New-Item -ItemType Directory -Force 'C:\Games' | Out-Null
robocopy "\\<source-PC>\<read-only-launcher-parent-share>" "C:\Games\miHoYo Launcher" /E /Z /J /MT:4 /R:2 /W:2 /COPY:DAT /DCOPY:DAT /XJ
$copyExit = $LASTEXITCODE
if ($copyExit -ge 8) { throw "Copy failed; robocopy exit code: $copyExit" }
```

The share maps to the source parent itself. Do not copy the nested game again, or create an extra `miHoYo Launcher\miHoYo Launcher` level. Do not add `/MIR`, `/PURGE` or `/MOVE`. Resume with the same command, inspect the copy summary and use official resource verification when needed. Exit codes 0–7 alone do not prove completeness. Keep the source intact and avoid VNC clipboard for large transfers.

## Import an SCP staging directory on Ubuntu into C:

If the whole launcher tree was staged on Ubuntu with SCP, `import_direct.py` streams bounded tar batches (about 1 GiB) into `C:\Games\miHoYo Launcher`, without an extra full archive or per-file SHA256. Staging files are reclaimed only after Windows tar exits successfully for that batch. Keep the original source PC installation as backup. Obtain explicit approval before `--reclaim-copied`: this deletes copied staging files. Interrupted batches retain their source, and a retry may overwrite their partial game files.

Use host Python 3.11+, existing Docker/QGA and guest built-in PowerShell/tar. A temporary authenticated listener binds the specified Docker bridge, with a non-root container loopback relay for QEMU usernet. The token comes from a restricted guest file, not arguments. Both endpoints exit on completion; no LAN transfer listener or firewall change is needed. No additional game disk is required.

```bash
docker inspect lumine-windows --format '{{range .NetworkSettings.Networks}}{{.Gateway}} {{.IPAddress}}{{end}}'
python3 deploy/qemu/import_direct.py \
  --source '/absolute/staging/miHoYo Launcher' \
  --runtime /absolute/private/windows-vm \
  --destination 'C:\Games\miHoYo Launcher' \
  --listen <docker-bridge-gateway> --allowed-peer <vm-container-ip> \
  --vm-container lumine-windows --reclaim-copied
```

Prepare an empty destination with Modify access for the guest login user first. Private progress/resume state is `game-import/ledger.sqlite3`, with a completion summary in `game-import/direct-result.json`. The ledger binds the destination; moving between C/G requires migrating completed files and updating the binding first. A 50 GiB physical host free-space floor remains active. Virtual capacity is not reserved physical space. If C later needs expansion, inspect host capacity and the recovery partition layout separately; an advisory update reserve alone does not require a second disk.

## Launch, relocate and verify updates

1. Run the copied launcher executable at its actual location under `C:\Games\miHoYo Launcher`, and create a shortcut pointing there. Do not reuse a shortcut targeting the source E: drive.
2. The copied configuration may still reference source paths. Use the launcher's locate/find/install-location action and select the guest folder containing the game executable. To find it:

```powershell
Get-ChildItem -LiteralPath 'C:\Games\miHoYo Launcher' -File -Recurse -ErrorAction Stop |
    Where-Object { $_.Name -in @('YuanShen.exe', 'GenshinImpact.exe') } |
    Select-Object FullName
```

If there are multiple versions/channels, identify the intended one rather than selecting automatically. HoYoPlay calls this **Find Game**; regional miHoYo launcher labels depend on version.

3. Confirm the game path and Launch/Update state, use official verification/repair when needed, and use this launcher for future updates.
4. **Copied application files do not guarantee a fully registered installation.** If startup/self-update fails or components are missing, use the matching official installer to install/repair into the same guest launcher destination, then locate the copied game. Check that the operation preserves game files; do not blindly uninstall/delete the game or redownload it wholesale. Required runtimes, official anti-cheat and patches may still need installation.
5. Log in afresh in the guest. Do not migrate AppData, full user profiles, Windows system directories or login tokens. Only the selected installation tree is copied; even included path settings must be re-associated.
6. Record file copying separately from launcher startup, optional official integrity checking and the update workflow. If no patch is available, record that an actual patch update remains untested. Keep the source until validated, then remove only the temporary share/connection/rules introduced for this transfer.

Official references checked 2026-12-05: [Locate an installed game](https://support.hoyoverse.com/hc/en-us/articles/52089402451609-What-should-I-do-if-the-HoYoPlay-launcher-cannot-locate-my-installed-game), [Launcher errors](https://support.hoyoverse.com/hc/en-us/articles/50333927750169-What-should-I-do-if-the-HoYoPlay-launcher-crashes-or-shows-an-error), [Microsoft robocopy](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/robocopy). They do not guarantee that any copied launcher is portable.

See acceptance for actual copying results. File copying alone does not verify login, updates, Genshin/anti-cheat startup, passed-through GPU capture or model gameplay. Keep those separate from phase-one virtual-desktop results. Stop the client for manual work and establish a real image of the controlled game output before enabling model input.
