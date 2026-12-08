<h1 align="center">客户端安装指南</h1>
<p align="center">从安装依赖到运行游戏，按顺序完成以下五步。</p>
<p align="center"><a href="INSTALL.md">English</a> · <strong>简体中文</strong></p>
<p align="center"><a href="../../README.zh-CN.md#quick-start">快速开始</a> · <a href="../README.zh-CN.md">客户端首页</a> · <a href="CONFIGURATION.zh-CN.md">配置附录</a> · <a href="../../server/docs/INSTALL.zh-CN.md">服务端安装</a></p>

<a id="linux-qemu"></a>

## Linux / QEMU 安装

Windows 虚拟机与 client 分为两个容器，不重建根目录 server 镜像。QEMU 定义复用已有安全启动/TPM 客体；先读 [虚拟机准备与资源检查](../../deploy/qemu/README.zh-CN.md)。默认虚拟显示为 **1920×1080**；虚拟屏实际提供模式时，QMP也支持 **2560×1440**（VirtIO可用 `VGA=virtio,xres=2560,yres=1440` 提供）。启动前选定并核对Windows实际模式及QMP图像尺寸，不能只改游戏窗口；采集中保持分辨率固定。合成桌面验收脚本仍用1080p。

1. 将 `client/deploy.env.example` 和 `client/.env.example` 复制到仓库外的私有目录，权限 0600。部署文件设置 `WINDOWS_VM_RUNTIME`、`LUMINE_CLIENT_ENV`、`LUMINE_IO_GID` 与 LAN DNS；模型文件设置 `MODEL_API_URL=http://<模型主机>.lan:8000/v1/chat/completions`，`NO_PROXY`、`no_proxy` 保留 `.lan`。不改远端服务。
2. 运行目录应保留 `storage/`、私有 `windows.env` 与 `control/`，新建独立 `frames/` 目录；`/logs` 使用命名数据卷 `lumine-client-logs`，镜像预设非 root 写入权限。QEMU 与 client 将同一帧目录挂载为 `/frames`。让可信本机 IO 组对 `control/`、`frames/`有读写/进入权限（目录 2770），将该数字组号填入 `LUMINE_IO_GID`。运行父目录保持 0700，不全树修改磁盘权限，不将 QMP 设为全员可写。
3. 从仓库根目录运行：

```bash
export LUMINE_DEPLOY_ENV=/absolute/private/client-deploy.env
client/scripts/client.sh build
client/scripts/client.sh test
client/scripts/client.sh probe
```

Ubuntu 基础镜像固定 digest，Python 依赖版本固定在 `requirements-linux.lock`。`LUMINE_BUILD_PROXY` 仅供构建；可信本地镜像可用 `LUMINE_UBUNTU_IMAGE` 指定，先核对来源与 image ID。运行身份 10001:10001 加 IO 组，2 CPU / 768 MiB，无 GPU、Docker socket 或 host network；根只读、临时目录限额。

4. 检查控制台、关闭账号/密码窗口，将目标虚拟屏测试窗口置前，再显式启动：

```bash
client/scripts/client.sh start --backend qmp --target-ready --game genshin_impact_cn \
  --start-delay 5 --max-steps 10
client/scripts/client.sh stop
client/scripts/client.sh remove
```

正式评测会 reset 原 server 上下文，只读 probe 不会。第一阶段桌面验收使用[合成验收程序](../../deploy/qemu/README.zh-CN.md#acceptance)，不发送模型推理或 reset。不要在账号/登录画面运行游戏提示词。`stop` 发送 SIGTERM 并留 30 秒释放输入，`remove` 只移除已停止 client。client 重建与重启独立于 QEMU；日志用 `docker logs --tail 50 lumine-client`。强杀或断连后若有卡键，先停旧输入者，再执行 `client/scripts/client.sh release`，之后人工接管。

QMP 来源是**虚拟显示**，不是直通独显输出。GPU 显示/采集与真实游戏仍须分别验收。Linux 使用 SIGINT/TERM，没有 Windows 全局停止热键。另见[配置](CONFIGURATION.zh-CN.md#linux-qemu)与[游戏复制](../../deploy/qemu/GAME-TRANSFER.zh-CN.md)。

### 短测停止与持续运行

正数 `--max-steps` 或外部限时测试脚本会主动结束请求。只有health日志时，先核对 `docker inspect lumine-client --format '{{.State.Running}} {{.State.ExitCode}} {{.State.OOMKilled}}'` 和 `docker logs --tail 20 lumine-client`；正常退出并打印已释放输入，不等于推理循环崩溃。相同名称的已停止容器须先用 `client.sh remove` 移除，再启动新会话；不删除Windows容器或卷。

确认游戏画面/焦点后，可显式持续运行（会按协议reset模型会话）：

```bash
client/scripts/client.sh start --game genshin_impact_cn --target-ready --max-steps 0
# 另一个终端实时看推理响应和动作批次：
docker logs --follow --since 1m lumine-client
# 人工接管前，在另一个终端正常停止：
client/scripts/client.sh stop
```

日志中的六片动作以200ms为目标，推理响应、批次执行/交接间隔和游戏渲染FPS分别判断；合法空动作不证明角色移动，主动停止后的cancelled/discarded记录不应算作模型失败。实测与局限见[验收](../../deploy/qemu/ACCEPTANCE.md)。


QMP评测自动选择相对指针，保证移动和按钮进入同一设备，停止后恢复原模式；受保护的指针记录可在SIGKILL后由 `client.sh release` 恢复，见[配置](CONFIGURATION.zh-CN.md#linux-qemu)。可选[本机SPICE原生窗口](../../deploy/qemu/README.zh-CN.md#native-local-console)与client生命周期独立。

更新取图代码后须重建client镜像。QMP现后台持续采集，观察时同步选择最新健康帧后才提交推理及上一轮动作，与Windows沿用相同顺序及逐片相对计时；日志包含采集耗时，帧龄从请求开始保守计时。见[取图计时](CONFIGURATION.zh-CN.md#linux-qemu)。

### 每秒吞吐记录（Linux/QMP）

先确认实际游戏画面/焦点，停止并移除旧的同名client。可选测量入口只给原推理/动作循环加数值计时，不改提示词、模型参数、输入值或调度。重新构建client镜像后，在仓库根目录、私有路径配置就绪时运行：

```bash
docker compose --env-file "$LUMINE_DEPLOY_ENV" -f client/compose.linux.yaml \
  run --rm --no-deps --name lumine-client --entrypoint python client \
  scripts/throughput_probe.py --duration 600 --metrics-prefix /logs/throughput-001 \
  --game genshin_impact_cn --target-ready --max-steps 0 \
  --execution-data-path /logs/throughput-001.client.jsonl
```

从第一次成功模型采样开始计时，到期设置原有停止事件并释放输入，也可随时人工停止。每次使用新的metrics前缀，普通启动默认不启用计量。数值 `.events.jsonl`、完整一秒窗口 `.seconds.jsonl`、`.origin.json` 不记录截图或鉴权头；原client JSONL仍留私有目录。

宿主Python离线分析（只有可选 `--plot` 需要matplotlib）：

```bash
python3 client/scripts/analyze_throughput.py \
  --metrics-prefix /absolute/private/logs/throughput-001 \
  --client-log /absolute/private/logs/throughput-001.client.jsonl \
  --out-dir /absolute/private/report --plot
```

输出逐秒/逐请求CSV、长交接CSV、汇总JSON及可选曲线图。分别计数截图、模型采样、独立采样帧、成功响应、动作完成切片与非空切片；切片率在每次真实完成时计数，不用“批次数×6”估计。输入事件数不等于动作Hz或游戏渲染FPS。人工提前停止的末尾不足一秒留原日志，但不混入整秒平均，`complete_window=false` 不会把部分数据写成完整十分钟。计量写盘故障静默停用记录，不停止 client；显式请求的有限测试时长仍然有效。见[实际吞吐结果](../../deploy/qemu/ACCEPTANCE.md#throughput-run)。


只检查QMP开销而不请求模型或发送非零输入时，先停现有client，再用相同私有挂载运行有限时探针：

```bash
docker compose --env-file "$LUMINE_DEPLOY_ENV" -f client/compose.linux.yaml \
  run --rm --no-deps --entrypoint python client scripts/qmp_cost_probe.py
```

它分别测PPM截图/读取/复制、共享锁/命令往返、空动作批、零位移鼠标事件，以及假传输下的本地输入账本写入。命令确认不等于游戏输入到显示延迟；使用原单client锁，不保存图像、不更改指针设置。HTTP时间、缓存帧龄和动作调度开销含义不同，见[计时口径审计](../../deploy/qemu/ACCEPTANCE.md#throughput-run)。


## 原生 Windows 安装

<table align="center" width="100%" style="display: table; width: 100%; table-layout: fixed;">
  <tr>
    <td width="20%" align="center" valign="top"><p align="center"><sub>01</sub><br><a href="#step-1"><strong>安装依赖</strong></a><br><sub>Python</sub></p></td>
    <td width="20%" align="center" valign="top"><p align="center"><sub>02</sub><br><a href="#step-2"><strong>连接服务</strong></a><br><sub>HTTP</sub></p></td>
    <td width="20%" align="center" valign="top"><p align="center"><sub>03</sub><br><a href="#step-3"><strong>配置游戏</strong></a><br><sub>配置</sub></p></td>
    <td width="20%" align="center" valign="top"><p align="center"><sub>04</sub><br><a href="#step-4"><strong>开始运行</strong></a><br><sub>游戏</sub></p></td>
    <td width="20%" align="center" valign="top"><p align="center"><sub>05</sub><br><a href="#step-5"><strong>停止记录</strong></a><br><sub>JSONL</sub></p></td>
  </tr>
</table>

> 以下命令在 Windows 的 `client/` 目录执行。需要 Windows 和 Python 3.10+；默认在同一台电脑的 WSL2 中按[服务端指南](../../server/docs/INSTALL.zh-CN.md)启动 Server，游戏和 Client 在 Windows 中运行。Linux 桌面请参阅 [Linux（实验性）](#linux)。

<a id="step-1"></a>

## 1. 安装依赖

在 Windows PowerShell 中运行安装脚本，自动准备 Python 环境和客户端依赖：

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

> **完成标志**
>
> 帮助信息列出 `--game` 等选项，最后显示 `Client installation complete`。

<details>
<summary>备注：安装方式与截图</summary>

脚本使用 [uv](https://docs.astral.sh/uv/getting-started/installation/) 自动准备 Python 3.13，在 `client/.venv` 创建 Windows 环境；已有有效的 Windows Python 3.10+ 环境时会复用。每个安装命令失败都会立即停止。也可自行准备 Python 后手动安装：

```powershell
python --version
python -m pip install -e .
lumine2-client --help
```

安装后提供 `lumine2-client` 命令。包结构或命令行入口发生变化后，重新执行 `python -m pip install -e .`。

原生 Windows 后端使用 Windows Graphics Capture（WGC）；Linux QMP 后端采集虚拟显示。先手动打开游戏，再运行评测。

源码与可编辑安装从 `client/` 读取默认配置和提示词，切换工作目录不会改变它们的位置。单独安装 wheel 时，提示词随包提供，配置从当前目录的 `config.json` 读取，也可用 `--config` 指定。

</details>

<a id="step-2"></a>

## 2. 连接服务

默认连接同一台电脑中已启动的服务：

```powershell
$env:MODEL_BASE_URL="http://localhost:8000"
Invoke-RestMethod "$env:MODEL_BASE_URL/health"
```

> **完成标志**
>
> 返回服务状态，包含 `reasoning`、`action_window_frames` 等字段。

分机部署时再替换服务地址；环境变量、`.env` 与连接排查见[配置附录 A](CONFIGURATION.zh-CN.md#connection)。

<details>
<summary>备注：服务端运行模式与空闲超时</summary>

先在本机 WSL2 中完成[服务端安装](../../server/docs/INSTALL.zh-CN.md)，设置 `MODEL_PATH`，并进入 `server/` 目录（`start.sh` 默认监听 8000 端口）。两种模式的启动命令：

```bash
# Reasoning 模式（服务端默认：--action-window-frames 120 --force-thinking-steps 120）
bash start.sh --reasoning --reasoning-history-rounds 15 --idle-reset-secs 3600

# Instant 模式
bash start.sh --no-reasoning --action-window-frames 135 --idle-reset-secs 3600
```

服务端默认 `--idle-reset-secs 10`：超过 10 秒没有请求就会清空历史，评测时中途切走窗口等情况容易触发，建议设为 3600。

</details>

<a id="step-3"></a>

## 3. 配置游戏

打开 [config.json](../config.json)，确认当前任务。使用 `process_name` 自动聚焦时，填写游戏实际的 exe 名；不需要自动聚焦时可省略该项。

游戏名对应 `prompts/games/` 下不含 `.txt` 的文件名；也可在启动时省略 `--game`，交互选择。

> **完成标志**
>
> 已选定游戏，任务指令与进程名符合当前游戏。

完整字段、优先级与按键交接规则见[配置附录 B](CONFIGURATION.zh-CN.md#games)。

<a id="step-4"></a>

## 4. 开始运行

以《赛博朋克 2077》为例，先手动打开游戏并进入可操作的场景，再执行：

```powershell
$env:MODEL_API_URL="http://127.0.0.1:8000/v1/chat/completions"
.\.venv\Scripts\python.exe run.py `
  --process-name "Cyberpunk2077.exe" `
  --game "cyberpunk_2077_cn" `
  --instruction "推进游戏主线剧情" `
  --start-delay 5 `
  --max-steps 0
```

API 地址的端口应与第 2 步一致；`--start-delay 5` 表示等待 5 秒后开始控制，`--max-steps 0` 表示持续运行直到手动停止。日志默认自动保留和清理。`--execution-data-path` 仅用于额外的兼容 JSONL 导出，不受自动清理管理。

倒计时内切到游戏窗口；配置了进程名时，客户端会尝试自动聚焦。使用自己已激活的 Python 环境时，`python run.py` 和 `python -m lumine2_client` 也可启动，参数相同。

> **完成标志**
>
> 终端显示实际任务和服务配置，游戏开始执行动作并产生逐步日志。

启动参数见[配置附录 C](CONFIGURATION.zh-CN.md#command-line)。

<details>
<summary>备注：窗口焦点、重试与退出</summary>

1. 启动时打印本次实际使用的任务指令、交接按键、提示词文件和日志路径，可据此确认配置是否生效。
2. 连接模型服务并检查服务配置，不符合要求时直接报错。
3. 倒计时 `--start-delay` 秒：有进程名时，倒计时结束后自动聚焦游戏窗口（自动聚焦失败会提示你在 10 秒内手动切回）；没有进程名时，需要在倒计时内手动切到游戏，程序把当时的前台窗口当作游戏窗口。
4. 开始实时评测。游戏中途失去焦点时会松开所有按键并暂停输入，10 秒内切回游戏即继续，超时则退出。遇到瞬时网络/服务错误（含超时、5xx 及服务端推理槽位繁忙的 409）或解析错误时会自动退避重试，连续 5 次无效动作后自动调用 `/reset` 清空服务端上下文并恢复。
5. 按 Ctrl+F12 或 Ctrl+C 停止。停止或异常退出时会释放模型控制的按键。尚未完成的 HTTP 请求由后台线程等待返回或超时，再关闭连接；停止操作不会等待该请求完成。

</details>

<a id="step-5"></a>

## 5. 停止与日志

按 **Ctrl+F12** 或 **Ctrl+C** 停止。客户端会释放模型控制的按键。

默认日志保存在 `execution_data/flight/`（容器为 `/logs/flight/`）的 SQLite 数据库和 screenshots 目录，服务配置也记入运行事件。见[日志与保留策略](LOGGING.zh-CN.md)。

> **完成标志**
>
> 控制已停止，可在 flight recorder 中查看本次运行、动作、截图及清理结果。

<details>
<summary>备注：日志格式与时间字段</summary>

每轮观察记录完整模型响应、动作和分项耗时，每片动作与截图独立保留，默认在 `execution_data/flight/`，容器为 `/logs/flight/`；见[日志与故障回溯](LOGGING.zh-CN.md)。额外 JSONL 导出通过 `--execution-data-path` 显式开启。可读时间字段使用运行机器的本地时区并带 UTC 偏移（如 `2026-11-29T15:36:38.443+08:00`），`log_timezone` 记录该偏移；`*_at_unix` 字段是与时区无关的 Unix 时间戳。

</details>

<a id="linux"></a>

## Linux（实验性）

本 fork 为兼容既有部署，非 Windows 默认仍为 QMP。原生 Linux 桌面启动须添加 `--backend linux`，例如 `python run.py --backend linux --game genshin_impact_cn`，或设置 `LUMINE_BACKEND=linux`。QMP Docker 镜像仍是无桌面的 VM 控制端，不挂载宿主桌面或 `/dev/uinput`。

以下桌面兼容说明沿用上游经验；本 fork 本次完成离线移植验证，尚未做原生 Linux 桌面/游戏实机验收。

客户端也可以在 CachyOS、Bazzite 等 Linux 桌面上运行，支持通过 Proton/Wine 启动的游戏和原生游戏。上面的第 2–5 步保持不变，安装方式和下面几点有所不同。Linux 后端是新加入的功能，欢迎反馈它在你的系统上哪些可用、哪些不可用。

**运行环境：** 常规桌面会话（KDE Plasma、GNOME 等，Wayland 或 X11）· GStreamer · 对 `/dev/uinput` 的写权限 · Python 3.10+。不支持 Steam 游戏模式（gamescope 会话），请使用桌面模式。

### 安装

```bash
cd client
bash install.sh
```

安装脚本与 `install.ps1` 一样准备 `client/.venv`，随后检查画面捕获和输入权限，并列出缺少的部分。它不会修改系统软件包或权限。

> **完成标志**
>
> 显示 `Client installation complete`，且没有桌面环境警告。

<details>
<summary>备注：GStreamer 软件包与输入权限</summary>

画面捕获通过 `gst-launch-1.0` 运行，需要 base 和 good 插件；Wayland 会话还需要 PipeWire 插件（`pipewiresrc`）以及支持屏幕共享的 `xdg-desktop-portal` 后端，KDE Plasma 和 GNOME 已自带。

| 发行版 | 提示缺失时安装 |
|---|---|
| CachyOS / Arch | `sudo pacman -S --needed gstreamer gst-plugins-base gst-plugins-good gst-plugin-pipewire` |
| Bazzite / Fedora Atomic | `rpm-ostree install gstreamer1-plugins-base gstreamer1-plugins-good pipewire-gstreamer`，然后重启 |
| Fedora | `sudo dnf install gstreamer1 gstreamer1-plugins-base gstreamer1-plugins-good pipewire-gstreamer` |
| Debian / Ubuntu | `sudo apt install gstreamer1.0-tools gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-pipewire` |

键鼠输入通过 `/dev/uinput` 创建的虚拟设备 `Lumine2 virtual input` 发送。装有 Steam udev 规则的系统通常已经允许当前登录用户访问；否则请添加一条规则：

```bash
echo 'KERNEL=="uinput", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uinput"' | sudo tee /etc/udev/rules.d/60-lumine2-uinput.rules
sudo modprobe uinput && sudo udevadm control --reload-rules && sudo udevadm trigger /dev/uinput
```

这会允许当前登录用户的所有程序创建输入设备，因此更应遵循[宿主机安全提示](../../README.zh-CN.md#安全与合规使用)。

</details>

### 兼容性说明

- **KDE Plasma：** 使用 portal；首次运行会弹出 KDE 的屏幕共享对话框，之后的运行会沿用已保存的选择。已在 Plasma 6 上测试。
- **GNOME（Ubuntu 22.04/24.04）：** 使用 portal；需要 `gstreamer1.0-pipewire` 和 `xdg-desktop-portal-gnome`。焦点只能通过 XWayland 跟踪，原生 Wayland 游戏无法跟踪。Mutter 可能忽略 `XWarpPointer`；若出现指针限制警告，请设置 `POINTER_CONFINE=0` 或关闭屏幕边缘热角。
- **Fedora / Bazzite：** 安装 `pipewire-gstreamer`（不可变系统使用 `rpm-ostree`）。Flatpak Steam 的游戏在独立进程命名空间中，请使用手动焦点而不是 `process_name`。
- **X11：** 使用 `ximagesrc` 捕获；`--monitor-index` 选择显示器。
- **NixOS：** 默认不支持；`ctypes` 需要 X11/GStreamer 库在加载器路径中，请自行使用 wrapper。
- **Steam Gaming Mode / gamescope：** 不支持；请使用桌面模式和 X11/XWayland 游戏窗口。
- **FPS / 指针锁定：** 如果游戏需要指针离开所选窗口，请设置 `POINTER_CONFINE=0`。

### 运行

打开游戏并进入可操作的场景，然后在 `client/` 目录执行：

```bash
export MODEL_API_URL="http://127.0.0.1:8000/v1/chat/completions"
./.venv/bin/python run.py \
  --process-name "Cyberpunk2077.exe" \
  --game "cyberpunk_2077_cn" \
  --instruction "推进游戏主线剧情" \
  --start-delay 5 \
  --max-steps 0 \
  --execution-data-path "execution_data/cyberpunk2077_run1.jsonl"
```

对于 Proton/Wine 游戏，`--process-name` 与 Windows 上相同，仍是 Windows 可执行文件名；原生游戏则填写其二进制文件名。

### 与 Windows 的差异

| 项目 | Linux 上的行为 |
|---|---|
| 画面捕获 | **Wayland：** 倒计时开始前，桌面会询问要共享哪块显示器，请选择显示游戏的那一块。该选择会记录在 `~/.local/state/lumine2-client/` 中，`--monitor-index` 不起作用。之后要更换显示器，请先删除 `~/.local/state/lumine2-client/screencast-restore-token`。捕获会包含该显示器上的所有窗口，因此请把客户端终端和其他窗口放在其他显示器上或将其最小化。**X11：** 直接捕获 X 服务器的画面，`--monitor-index` 用于选择显示器，主显示器排在第一位。 |
| 窗口焦点 | 可以跟踪 X11 和 XWayland 窗口的焦点，Proton/Wine 游戏默认属于此类。原生 Wayland 窗口（包括嵌套的 gamescope）无法跟踪：此时客户端会拒绝启动，因为输入会持续发送给当前位于最前面的任意窗口。设置 `LUMINE_ALLOW_UNTRACKED_FOCUS=1` 可在有人值守的情况下继续运行。 |
| 指针 | Linux 会把虚拟指针限制在所选游戏窗口内，避免窗口化/最大化时触发 KDE 屏幕边缘热角（工作区概览）或点击到另一个显示器。设置 `POINTER_CONFINE=0` 可禁用。 |
| 停止 | 在客户端终端按 **Ctrl+C** 始终有效。**Ctrl+F12** 在 X11/XWayland 窗口（例如游戏）拥有焦点时有效；如果你的用户有权读取键盘设备（`input` 用户组），它在所有窗口中都有效。启动时会打印当前属于哪种情况。 |
| 推荐设置 | 与 Windows 相同，使用 1080p 和 100% 显示缩放。这里不是关闭“增强指针精度”，而是把指针加速配置设为**平坦（flat）**并保持默认速度。客户端运行期间，虚拟鼠标会以 `Lumine2 virtual input` 的名称出现在桌面的鼠标设置中。 |

<details>
<summary>备注：进程名、停止热键与已知限制</summary>

- **进程名：** 内核会把进程名截断为 15 个字符，因此 `ps` 显示的是 `Cyberpunk2077.e`；`config.json` 中请保留完整的可执行文件名。没有发布 `_NET_WM_PID` 的窗口会改用 `WM_CLASS` 或完全一致的标题来匹配。如果仍然找不到游戏窗口（例如 Flatpak 版 Steam，其游戏运行在独立的进程命名空间中），请从 `config.json` 中删除该游戏的 `process_name`，并在倒计时内手动切到游戏。
- **让 Ctrl+F12 在所有窗口生效：** 执行 `sudo usermod -aG input "$USER"`，然后重新登录。在 Bazzite 等 Fedora Atomic 系统上，请先执行 `grep -E '^input:' /usr/lib/group | sudo tee -a /etc/group`。该用户组的成员可以读取所有键盘输入，请自行判断是否适合你的机器。
- **显示缩放：** 缩放不是 100% 时，捕获到的显示器画面会先缩放到其逻辑尺寸，再照常缩放到 1280×720。如果桌面没有报告显示器尺寸，画面会按原比例放入 1920×1080 的帧中并补上黑边，不会被拉伸。
- **屏幕共享：** 通过桌面的指示器停止共享会结束画面捕获，客户端将以捕获错误退出。

</details>

## 遇到问题时

| 步骤 | 问题 | 建议处理 |
|:---:|---|---|
| [01](#step-1) | 安装中断 | 查看最后一条错误，修复后重新运行 `install.ps1`；手动安装方式见本步骤备注 |
| [02](#step-2) | 连接失败 | 确认 Server 已启动、地址和端口一致；见[连接排查](CONFIGURATION.zh-CN.md#connection) |
| [04](#step-4) | 游戏未获得焦点 | 核对 `process_name`，或在倒计时内手动切到游戏窗口 |
| [05](#step-5) | 找不到运行日志 | 查看启动时打印的日志路径；默认记录在 `execution_data/flight/`（容器 `/logs/flight/`） |
| [Linux](#linux) | 画面捕获或输入无法启动 | 重新运行 `install.sh` 并解决其中的桌面环境警告；错误信息会指出缺少的 GStreamer 组件或 `/dev/uinput` 权限 |

client 被强杀时可能遗留最后一张私有 `lumine-<UUID>.ppm` 临时帧；停止旧输入者后核对并删除该准确文件，不删除共享目录或客体数据。合成验收器只清理本轮新建的 UUID 测试帧。
