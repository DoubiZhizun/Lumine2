# 从另一台 Win11 复制米哈游启动器与原神

[English](GAME-TRANSFER.md) · [Windows 控制台](README.zh-CN.md) · [实际验收](ACCEPTANCE.md)

迁移对象是**现有米哈游启动器及嵌套的原神完整目录**。目标是客体 Windows 的 **`C:\Games\miHoYo Launcher`**，源目录内部结构保持不变。可由源电脑临时认证只读 SMB 共享直接复制，或从已经 SCP 到 Ubuntu 的暂存目录分批导入。

例如源电脑是 `E:\miHoYo Launcher`，原神位于其子目录，则将整个父目录的**内容**复制到 `C:\Games\miHoYo Launcher`，只传一份。原神目标为 `C:\Games\miHoYo Launcher\<原神在源目录内的原相对路径>`；具体子目录以实际包含 `YuanShen.exe` / `GenshinImpact.exe` 的位置为准，不假定一定叫 `games`。这取代第一版“只复制游戏到单独目录”的迁移安排。

## 复制前

1. 退出源电脑与 guest 的游戏、启动器和托盘后台，暂停更新/预下载。通过启动器快捷方式“打开文件所在的位置”确认父目录；通过启动器的游戏目录入口确认原神确实在里面。确认国服/国际服/渠道服、版本与语言包一致，不修改配置强行混用渠道资源。
2. 将完整父目录设为临时只读共享，需认证、仅本次接收者，不共享整盘或匿名开放。若父目录还包含其他游戏或预下载数据，统计并决定是否需要它们；不能把整个父目录体积误当作只有原神。源电脑的共享/防火墙尚未由本交付操作；需要新增规则时另行限定准确来源/端口。
3. 在源 PC PowerShell 测量**整个待复制父目录**总量 T（不是只统计原神）：

```powershell
$sourceRoot = (Resolve-Path 'E:\miHoYo Launcher').Path
$files = @(Get-ChildItem -LiteralPath $sourceRoot -File -Recurse -Force -ErrorAction Stop)
$total = ($files | Measure-Object Length -Sum).Sum
[pscustomobject]@{ Files=$files.Count; Bytes=$total; GiB=[math]::Round($total/1GB,2) }
```

4. 在 guest 检查 `(Get-Volume -DriveLetter C).SizeRemaining / 1GB`。先确认空闲能容纳T；40–60GiB更新余量是建议，不是已确认的安装硬限制。实际安装/更新需求以启动器提示为准；复制完成后宿主至少留约 50 GiB 实际空间。220 GiB 是虚拟盘总容量，不是空闲量，稀疏盘实际占用会增加。容量不足先停在复制前评估，不擅自扩盘/改分区或清理用户数据。第一阶段记录的空闲仅是当时快照。

## 在客体中整体复制

在 guest 资源管理器打开 `\\<源PC地址>\<启动器父目录的只读共享名>`，本地交互输入凭据，不把密码放命令或聊天。guest slirp/NAT 可主动连接 LAN SMB，无须 guest 桥接或 Ubuntu Samba。目标应为新的安装位置；已有文件时先检查，不混合其他安装。

```powershell
New-Item -ItemType Directory -Force 'C:\Games' | Out-Null
robocopy "\\<源PC地址>\<启动器父目录的只读共享名>" "C:\Games\miHoYo Launcher" /E /Z /J /MT:4 /R:2 /W:2 /COPY:DAT /DCOPY:DAT /XJ
$copyExit = $LASTEXITCODE
if ($copyExit -ge 8) { throw "复制存在失败，robocopy 退出码：$copyExit" }
```

源共享对应 `E:\miHoYo Launcher` 本身，直接复制其内容；不再额外复制一遍其内部原神，也不将父目录再次套成 `...\miHoYo Launcher\miHoYo Launcher`。不用 `/MIR`、`/PURGE`、`/MOVE`，源安装保留。中断后重跑同一命令续传，复查复制汇总，官方资源校验按需执行；退出码0–7本身不证明完整。不要经 VNC 剪贴板传百GB。

## 先用SCP暂存到Ubuntu，再直接导入C盘

若已将完整父目录SCP到Ubuntu，使用 `import_direct.py` 分批流式tar导入 `C:\Games\miHoYo Launcher`。每批约1GiB，不生成整份中间压缩包，不做逐文件SHA256；Windows tar复制正常退出后，才回收该批对应Ubuntu暂存文件。原Win11目录须保留备份，`--reclaim-copied` 会删除已复制的暂存文件，须先取得具体同意。被中断的批次保留源文件，重试可能覆盖该批已有游戏文件。

宿主用Python3.11+、现有Docker和QGA；guest用内置PowerShell/tar。临时HTTP端点只监听指定Docker桥，认证值由受限guest配置载入；非root容器回环转发解决QEMU usernet网关映射，结束即退出，不开LAN传输入口或修改防火墙。只使用原C盘，不要求新增游戏盘。

```bash
# 用实际私有路径替换占位符；这两个IP来自当前VM Docker网络。
docker inspect lumine-windows --format '{{range .NetworkSettings.Networks}}{{.Gateway}} {{.IPAddress}}{{end}}'
python3 deploy/qemu/import_direct.py \
  --source '/absolute/staging/miHoYo Launcher' \
  --runtime /absolute/private/windows-vm \
  --destination 'C:\Games\miHoYo Launcher' \
  --listen <Docker桥网关> --allowed-peer <VM容器IP> \
  --vm-container lumine-windows --reclaim-copied
```

先准备空的目标目录，并让Windows登录用户拥有该目录修改权限。只读进度/断点在受限运行目录 `game-import/ledger.sqlite3`，成功摘要在 `game-import/direct-result.json`。账本绑定目的地；改变C/G等目标时，须先搬回已完成文件并更新账本，不能直接跳过已回收的源文件。宿主50GiB余量检查仍保留，防止写满主机；逻辑虚拟盘容量不等于物理预留。以后C盘确实不足，再根据宿主真实空间和恢复分区布局制定扩容，不因建议余量就默认加第二盘。

## 在客体启动、定位与验证更新

1. 从 guest 的 `C:\Games\miHoYo Launcher` 打开复制来的启动器主程序，按它在源目录内的实际位置运行，并为这个新路径创建快捷方式。不要沿用指向源 E 盘的旧快捷方式。
2. 检查启动器是否仍记录源电脑的 `E:` 路径。在启动器原神页使用定位/查找/安装位置入口，选中**复制后实际包含游戏exe的目录**。可在 guest 查找两个常见exe名，结果的父目录就是应定位的位置：

```powershell
Get-ChildItem -LiteralPath 'C:\Games\miHoYo Launcher' -File -Recurse -ErrorAction Stop |
    Where-Object { $_.Name -in @('YuanShen.exe', 'GenshinImpact.exe') } |
    Select-Object FullName
```

若发现多个版本/渠道，不自动选择，按源电脑实际使用的原神确认。HoYoPlay官方文档描述的入口为游戏页 **Find Game**；国服米哈游启动器按钮名称以实际版本为准。

3. 确认“启动/更新”及资源路径正确；资源校验/修复可按需由用户在启动器中执行。正常通过此启动器做后续更新，不需要再从源电脑复制第二份游戏。
4. **复制程序文件不等于已完成新系统安装注册。** 若启动器打不开、自更新失败或缺少组件，用对应渠道官方安装包对 guest 的同一启动器目标目录安装/修复，再定位已复制的游戏。先确认不会删除游戏目录，不卸载清盘、不覆盖源数据；无需为修复启动器盲目重下整份游戏。具体运行库、官方反作弊与补丁按启动器提示处理。
5. 账号由用户在 guest 重新登录。不迁移 AppData/整个用户目录、系统目录或登录令牌；仅复制这套安装目录。父目录里的旧路径配置也需要重新定位，不能假定登录状态和路径会自动适配。
6. 文件复制完成与启动器/游戏运行分别记录；实际更新流程未运行时不能宣称更新验收通过。尚未提供更新时只能验证界面/校验，不能声称真实补丁更新通过。保留源安装，成功后关闭这次临时共享/连接与明确新增的规则。

官方参考（2026-12-05复核）：[HoYoPlay定位已有游戏](https://support.hoyoverse.com/hc/en-us/articles/52089402451609-What-should-I-do-if-the-HoYoPlay-launcher-cannot-locate-my-installed-game)、[启动器错误的官方处理](https://support.hoyoverse.com/hc/en-us/articles/50333927750169-What-should-I-do-if-the-HoYoPlay-launcher-crashes-or-shows-an-error)、[Microsoft robocopy](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/robocopy)。这些资料不保证某一份复制的启动器可以直接便携运行。

实际导入进度和运行结果见验收记录；复制完成不代表已登录、更新、游戏/反作弊、独显取图或模型游戏闭环通过。Windows虚拟显示桌面验收与这些结果分开记录。人工操作前停止client，启用模型输入前另行证明实际受控游戏画面可用。
