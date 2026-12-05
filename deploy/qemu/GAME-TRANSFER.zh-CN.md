# 从另一台 Win11 复制原神

[English](GAME-TRANSFER.md) · [Windows 控制台](README.zh-CN.md) · [实际验收](ACCEPTANCE.md)

目标明确为客体 Windows 的 **`C:\Games\Genshin Impact Game`**，不是 Ubuntu 的 home、ISO 目录或 QEMU 容器文件系统。采用源电脑临时只读 SMB 共享→客体直接复制，不在 Ubuntu 再存一份 100GB+ 中间文件。源主机地址/共享名/渠道与实际体积需由操作者现场确认；模型主机不自动等于游戏源电脑。

## 复制前

1. 在源 Win11 的官方启动器中打开游戏目录，找到实际包含 `YuanShen.exe`（常见国服）或 `GenshinImpact.exe`（常见国际服）的目录。不要只共享启动器文件夹。确认国服/国际服/渠道服、当前版本和语言包，guest 安装对应官方启动器；不通过修改配置把不同渠道资源强行混用。
2. 两边游戏与启动器均退出，不进行更新/预下载。源目录只读共享、需认证、仅指定游戏目录与本次接收者。不要开放整盘或匿名共享。若需新增源电脑防火墙规则，单独确认准确来源和端口；本交付未操作源电脑。
3. 在源 PC PowerShell 测量实际目录总量 G（将示例路径替换为已识别目录）：

```powershell
$sourceRoot = (Resolve-Path 'D:\Games\Genshin Impact Game').Path
$files = @(Get-ChildItem -LiteralPath $sourceRoot -File -Recurse -Force -ErrorAction Stop)
$total = ($files | Measure-Object Length -Sum).Sum
[pscustomobject]@{ Files=$files.Count; Bytes=$total; GiB=[math]::Round($total/1GB,2) }
```

4. 在 guest 检查 `(Get-Volume -DriveLetter C).SizeRemaining / 1GB`。空闲需至少 **G + 40–60 GiB 更新余量 + Windows 运行余量**，并满足启动器当时提示；宿主复制完成后至少留约 50 GiB 实际空间。220 GiB 是虚拟盘总容量，不是空闲量，稀疏盘会随复制增加宿主实际占用。不能拿官网最低安装容量替代 G。若不足，停在复制前评估扩盘；此指南不授权扩分区、覆盖旧盘或清理用户数据。具体已测空闲量见验收记录。

## 客体直接复制

先在 guest 资源管理器打开 `\\<源PC地址>\<只读共享名>`，在本地交互输入共享凭据，不将密码写进命令或聊天。客体 slirp/NAT 可以主动访问 LAN SMB，无须桥接 guest、Ubuntu Samba 或新的宿主 LAN 入口。确认目标是新的游戏目录，已存在其他安装时先检查，避免误混合。

```powershell
New-Item -ItemType Directory -Force 'C:\Games' | Out-Null
robocopy "\\<源PC地址>\<只读共享名>" "C:\Games\Genshin Impact Game" /E /Z /J /MT:4 /R:2 /W:2 /COPY:DAT /DCOPY:DAT /XJ
$copyExit = $LASTEXITCODE
if ($copyExit -ge 8) { throw "复制存在失败，robocopy 退出码：$copyExit" }
```

不使用 `/MIR`、`/PURGE`、`/MOVE`；源安装不被改写。中断后重跑同一命令续传，检查汇总、文件数量/总字节与官方校验。退出码 0–7 不代表已证明完整。不要通过 VNC 剪贴板拖放百 GB 文件。

## 官方启动器定位、校验与运行

1. 从该渠道官网安装官方启动器。国际服 HoYoPlay 在游戏页选择 **Find Game / 查找游戏**，手动选择包含游戏 exe 的 `C:\Games\Genshin Impact Game`，确认后应变为启动或更新；国服使用对应官方启动器的定位/查找入口，按钮名称以当前版本为准。
2. 定位成功后执行启动器提供的资源校验/修复，按提示补齐版本补丁、语言资源、运行库与官方反作弊组件。未成功定位时参考官方定位/修复说明，不重命名可执行文件或绕过反作弊。
3. 账号由用户登录，不复制源 PC 的登录令牌、Windows 系统目录或整个用户配置目录。游戏进度归对应服务器账号，不通过文件迁移账号。
4. 源安装保留到 guest 启动和官方完整性验证成功。之后关闭这次临时共享/连接与明确新增的规则，保留原有共享配置。

官方定位依据（2026-12-05 复核）：[HoYoPlay cannot locate my installed game](https://support.hoyoverse.com/hc/en-us/articles/52089402451609-What-should-I-do-if-the-HoYoPlay-launcher-cannot-locate-my-installed-game)。版本差异仍可能需要下载。

本阶段**未复制原神、未登录、未验证游戏启动/反作弊、独显显示/采集或模型游戏闭环**。完成文件复制只是下一项输入，不代表基础虚拟显示能够显示直通 GPU 游戏。先停止 client 再人工操作；开启模型控制前另行验证实际游戏画面来自受控显示。
