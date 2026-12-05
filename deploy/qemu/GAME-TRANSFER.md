# Copy Genshin from another Windows 11 PC

[简体中文](GAME-TRANSFER.zh-CN.md) · [Console](README.md) · [Acceptance](ACCEPTANCE.md)

The destination is **`C:\Games\Genshin Impact Game` inside the Windows guest**. Copy directly from a temporary authenticated read-only SMB share on the source PC. Do not stage another 100GB+ copy on Ubuntu or copy into the ISO/QEMU container filesystem. Identify the actual source host/share/channel and size first; the model host is not necessarily the game source.

## Identify and measure

Use the source official launcher's game-directory action to find the folder containing `YuanShen.exe` or `GenshinImpact.exe`, not just the launcher. Match region/channel, version and language packs. Exit game and launcher on both sides, with no update or predownload in progress. Share only that directory, read-only, with authentication and limited recipients. Opening a new source-PC firewall rule requires its own precise authorization; this deployment does not change the source PC.

```powershell
$sourceRoot = (Resolve-Path 'D:\Games\Genshin Impact Game').Path
$files = @(Get-ChildItem -LiteralPath $sourceRoot -File -Recurse -Force -ErrorAction Stop)
$total = ($files | Measure-Object Length -Sum).Sum
[pscustomobject]@{ Files=$files.Count; Bytes=$total; GiB=[math]::Round($total/1GB,2) }
```

Call that size G. Guest free space, `(Get-Volume -DriveLetter C).SizeRemaining / 1GB`, must cover **G + 40–60 GiB update reserve + Windows headroom**, as well as the current launcher requirement. Leave about 50 GiB real host free space after copying. A 220 GiB sparse virtual disk is not 220 GiB of free space, and host usage grows on writes. Measure the actual source; do not substitute a published minimum installation size. If capacity is insufficient, stop before copying and plan expansion separately. This guide does not authorize disk replacement, partition changes or user-data cleanup.

## Copy inside the guest

Open `\\<source-PC>\<read-only-share>` in guest Explorer and enter credentials locally. Never place passwords in commands or chat. Guest slirp/NAT supports outbound LAN SMB without bridging, host Samba or opening another host LAN port. Inspect any existing destination before mixing installs.

```powershell
New-Item -ItemType Directory -Force 'C:\Games' | Out-Null
robocopy "\\<source-PC>\<read-only-share>" "C:\Games\Genshin Impact Game" /E /Z /J /MT:4 /R:2 /W:2 /COPY:DAT /DCOPY:DAT /XJ
$copyExit = $LASTEXITCODE
if ($copyExit -ge 8) { throw "Copy failed; robocopy exit code: $copyExit" }
```

Do not add `/MIR`, `/PURGE` or `/MOVE`. Re-run the same command to resume. Compare source/destination file counts and total bytes, inspect the summary and complete official verification. Exit codes 0–7 alone do not prove integrity. Keep the source installation intact and avoid VNC clipboard/drag-and-drop for this transfer.

## Locate and verify with the official launcher

Install the matching channel's official launcher from its official site. For HoYoPlay, open the game page, choose **Find Game**, and select `C:\Games\Genshin Impact Game`, the folder containing the game executable. The action should become Launch or Update. Other regional/channel launchers require their corresponding locate action. Then use the launcher's resource verification/repair, and install required patches, language resources, runtimes and official anti-cheat components. If detection fails, follow the official locate/repair instructions; do not rename executables or bypass anti-cheat.

The user logs in directly. Do not copy Windows system directories, login tokens or entire user profiles. Progress follows the appropriate server account. Keep the source until guest startup and official integrity checks succeed, then close only the temporary share/connection/rules added for this transfer.

Official locate guidance, checked 2026-12-05: [HoYoPlay cannot locate my installed game](https://support.hoyoverse.com/hc/en-us/articles/52089402451609-What-should-I-do-if-the-HoYoPlay-launcher-cannot-locate-my-installed-game). Version differences can still require downloads.

Phase 1 has **not copied or launched Genshin, logged in, tested anti-cheat, captured a passed-through GPU, or validated model gameplay**. Virtual desktop screenshots do not prove the game is visible. Stop the client for manual operation and separately establish a real image of the controlled game output before enabling model input.
