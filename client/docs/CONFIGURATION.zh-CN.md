<h1 align="center">客户端配置附录</h1>
<p align="center">连接、游戏配置、命令行与提示词</p>
<p align="center"><a href="CONFIGURATION.md">English</a> · <strong>简体中文</strong></p>
<p align="center"><a href="../README.zh-CN.md">客户端首页</a> · <a href="INSTALL.zh-CN.md">安装指南</a></p>

<a id="linux-qemu"></a>

## Linux / QEMU 配置

API、提示词、5 FPS 观察、30 Hz 动作、六片协议、BGR 帧和 1280×720 JPEG 预处理均沿用 fork。`MODEL_API_URL` 填完整 `/v1/chat/completions`；服务须暴露原 `/health` 配置结构与 `/reset`，仅有通用 OpenAI 接口还不够。必须从实际容器解析和连接 LAN 主机；`client/scripts/client.sh probe` 不推理、不 reset。`LUMINE_DNS` 填 LAN DNS，公网 DNS 不提供私有 `.lan` 记录。

| 参数 / 环境变量 | 含义 |
|---|---|
| `--backend windows\|linux\|qmp` / `LUMINE_BACKEND` | Windows 默认原生后端，Linux 默认 QMP |
| `--qmp-socket` / `QEMU_QMP_SOCKET` | 可信 Unix QMP socket，默认 `/control/qmp.sock` |
| `--frame-dir` / `QEMU_FRAME_DIR` | client 内帧共享目录，默认 `/frames` |
| `--guest-frame-dir` / `QEMU_GUEST_FRAME_DIR` | QEMU 容器内同一帧目录，默认 `/frames`，不是 Windows 客体路径 |
| `--target-ready` | QMP 评测前必需的人工画面/焦点确认，不会检测客体后续失焦 |
| `--probe` | 只读检查模型/DNS 与虚拟屏截图，不 reset、不输入 |
| `--release-inputs` | 旧单 client 停止后释放记录为仍按住的按键与按钮 |
| `--record-frames` | 额外内嵌预处理帧；默认已尽力另存原生截图，QMP 使用 PPM |
| `--execution-data-path /logs/name.jsonl` | 额外兼容 JSONL 导出，不受自动清理管理；默认使用 /logs/flight |

`--process-name` 与 game 进程配置用于原生桌面后端焦点，QMP 不查找或聚焦客体进程。人工操作、全屏切换、登录或 UAC 窗口前停止 client。VM 暂停、截图缺失/过期、尺寸错误或采集错误会拒绝自动动作；人工确认仍是必要前提。相对鼠标与滚轮**格数**保持原动作协议，QMP 滚轮按钮成对按下/释放，不新增第二套动作调度。

原始 QMP 拥有完整 VM 控制能力，仅挂给可信 client，不对 TCP 暴露 QMP/QGA。建议锁不约束其他工具，SIGKILL、QMP 断连或宿主故障仍需人工释放与恢复。QMP/noVNC 只捕获虚拟显卡。游戏若实际呈现在同一虚拟屏并已现场确认，可控制这个可见画面；[当前原神短测](../../deploy/qemu/ACCEPTANCE.md)不代表独立NVIDIA输出采集或长期游戏兼容性。

QMP后端在释放或注入输入前选择 **相对鼠标设备**，正常退出/SIGINT/TERM后恢复之前的指针模式。若绝对Tablet优先，QEMU可能将相对移动送到PS/2、按钮送到Tablet，点击就会恢复Tablet旧坐标。私有原子记录 `control/lumine-pointer-owner.json` 保存原设备，SIGKILL后 `--release-inputs` 同时恢复按住输入及所接管的模式；缺少相对鼠标时在评测前拒绝。client控制期间不要热改输入设备或并行发送人工控制台输入。未改Windows鼠标加速或动作协议。

QMP后台按名义动作频率持续采集（默认30Hz），观察时只复制最新完成的健康帧，采用与Windows WGC相近的生产者/缓存方式。采集频率与显示刷新率是两回事，默认虚拟屏仍为1920×1080/64Hz。QMP也接受实际提供2560×1440模式的BGR输出；采集开始后尺寸变化会拒绝后续观察和输入。模型图像仍为1280×720，此支持不额外乘鼠标位移。采集错误或缓存过期会拒绝观察及输入；画面、原生PPM字节及采集元数据原子关联，即使后台在记录前发布下一帧也不串图。`observation_age_ms`从QMP请求开始保守计时，包含截图/文件读取/复制耗时，另用 `observation_capture_duration_ms` 单列采集成本。原生Windows回调、模型图像缩放与六片动作协议沿用原行为。两端均等上一轮推理与动作结束，同步完成下一观察，再提交推理及上一轮返回的动作；观察屏障之后推理与动作并行。两端共用原版Windows动作调度器：每片先检查实时状态，再以该片起点等待1/30秒；唤醒迟到不压缩后片，片内耗时超时后不额外补一个完整等待。正常循环由完成事件驱动，不另设200ms截图定时器。QMP截图/RPC成本及Linux计时抖动仍需实测，不能靠缩短动作片补偿；不再生成 `action_clock_rebases` 字段。慢响应仍可能使实际吞吐低于5/30Hz目标；帧龄降低本身不证明误点已解决。

同机观看可用[本机SPICE原生窗口](../../deploy/qemu/README.zh-CN.md#native-local-console)，独立于client显示虚拟帧缓冲；原生 **Options → Disable inputs** 每次新开默认勾选（仅观看），先停止client，再取消勾选进行人工控制。该选项不会自动暂停client。

## 原生 Windows 配置参考

[A. 连接](#connection) · [B. 游戏配置](#games) · [C. 命令行](#command-line) · [D. 运行模式](#modes) · [E. 提示词](#prompts)

<a id="connection"></a>

## A. 连接服务

默认连接同一台电脑的 `http://localhost:8000`：游戏与 Client 在 Windows 中运行，Server 在本机 WSL2 中运行。Windows 可通过 `localhost` 访问 WSL2 内的网络服务，见 [Microsoft WSL 网络说明](https://learn.microsoft.com/en-us/windows/wsl/networking#accessing-linux-networking-apps-from-windows-localhost)。

<details>
<summary>分机部署与连接排查</summary>

- **使用另一台 GPU 主机**：将 `MODEL_BASE_URL` 改为 `http://<服务端地址>:8000`，并确认客户端能访问该主机的监听端口。
- **本机连不上**：先在 WSL2 中运行 `curl -s http://localhost:8000/health`，确认服务已就绪，再在 Windows 中检查同一地址。WSL 网络设置异常时，按上方官方说明检查 localhost 转发或使用 WSL 实例地址。
- **已有配置**：`MODEL_API_URL` 优先于 `MODEL_BASE_URL`。切换部署方式时，应同步更新或清除旧的完整 API 地址。

</details>

使用 `--model-api-url URL` 可以为本次运行选择兼容的推理服务。客户端依次检查命令行参数、`MODEL_API_URL` 和 `MODEL_BASE_URL`，最后使用 `http://localhost:8000`。客户端会加载 `client/` 目录和当前工作目录的 `.env`，已有环境变量优先于 `.env`。

三种配置都接受服务根地址、`/v1` 根地址，以及完整的 `/v1/chat/completions` 或 `/chat/completions` 地址。客户端保留反向代理的路径前缀。例如，`https://example.org/lumine/v1/chat/completions` 对应 `https://example.org/lumine/health` 和 `https://example.org/lumine/reset`。旧格式 `https://example.org/lumine/chat/completions` 使用相同的健康检查和重置地址。

设置 `MODEL_API_KEY` 后，客户端为健康检查、重置和推理请求都携带 Bearer 凭据。请填写最终地址，客户端将重定向视为错误。若向非回环 HTTP 地址配置令牌，客户端会发出提示。使用 HTTPS 可以保护传输中的凭据。

<table width="100%" style="display: table; width: 100%; table-layout: fixed;">
  <thead><tr>
    <th width="26%" align="left">环境变量</th>
    <th width="50%" align="left">说明</th>
    <th width="24%" align="left">默认值</th>
  </tr></thead>
  <tbody>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>MODEL_<wbr>BASE_<wbr>URL</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">服务地址</td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>http:/<wbr>/<wbr>localhost:8000</code></td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>MODEL_<wbr>API_<wbr>URL</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">服务根地址或完整推理地址，优先于 <code>MODEL_<wbr>BASE_<wbr>URL</code>。</td>
      <td valign="top" style="overflow-wrap: anywhere;">无</td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>MODEL_<wbr>NAME</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">模型名</td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>Lumine2</code></td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>MODEL_<wbr>API_<wbr>KEY</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">API Key</td>
      <td valign="top" style="overflow-wrap: anywhere;">无</td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>MODEL_<wbr>MAX_<wbr>TOKENS</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">单次生成的最大 token 数</td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>512</code></td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>MODEL_<wbr>TIMEOUT</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">请求超时（秒）</td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>60</code></td>
    </tr>
  </tbody>
</table>

在 Linux 上，设置 `POINTER_CONFINE=0` 可停止把虚拟指针限制在所选游戏窗口内。

采样参数（temperature、top-p）由服务端配置。服务需要提供所选推理地址及对应的 `/health`、`/reset`，并在 `/health` 中返回上下文与思考配置。[Lumine API](../../server/docs/API.zh-CN.md)

<a id="games"></a>

## B. 游戏配置

启动时必须读取到配置文件：默认是 `client/` 目录的 `config.json`，也可以用 `--config` 指定其他路径。所有默认值都只写在配置文件里，代码中没有内置默认值。

<table width="100%" style="display: table; width: 100%; table-layout: fixed;">
  <thead><tr>
    <th width="30%" align="left">配置项</th>
    <th width="22%" align="left">位置</th>
    <th width="48%" align="left">说明</th>
  </tr></thead>
  <tbody>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>default_<wbr>instruction</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">仅顶层（必填）</td>
      <td valign="top" style="overflow-wrap: anywhere;">默认任务指令，替换提示词中的 <code>&lt;instruction&gt;</code></td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>instruction</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">仅 <code>games.&lt;游戏&gt;</code>（可选）</td>
      <td valign="top" style="overflow-wrap: anywhere;">该游戏的任务指令，覆盖 <code>default_<wbr>instruction</code></td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>default_<wbr>handoff_<wbr>release_<wbr>keys</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">仅顶层（必填）</td>
      <td valign="top" style="overflow-wrap: anywhere;">默认的批次交接时先松开的按键</td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>handoff_<wbr>release_<wbr>keys</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">仅 <code>games.&lt;游戏&gt;</code>（可选）</td>
      <td valign="top" style="overflow-wrap: anywhere;">该游戏的交接按键，整个替换 <code>default_<wbr>handoff_<wbr>release_<wbr>keys</code></td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>process_<wbr>name</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">仅 <code>games.&lt;游戏&gt;</code>（可选）</td>
      <td valign="top" style="overflow-wrap: anywhere;">游戏进程名，用于自动聚焦窗口；不写则需手动切回游戏</td>
    </tr>
  </tbody>
</table>

优先级：命令行参数（`--instruction`、`--process-name`）> `games.<游戏>` > 顶层。`games` 可以省略；它的键必须与 `prompts/games/` 下的文件名完全一致（不含 `.txt`，`_cn` / `_en` 后缀也要一致，中英文版为独立条目）。名字对不上时只打印警告，该游戏使用顶层默认值。

`process_name` 是任务管理器“详细信息”里的 exe 名，同一游戏的不同版本可能不同，例如原神国服为 `YuanShen.exe`、国际服为 `GenshinImpact.exe`。填写后游戏必须已经打开，否则启动时报错找不到窗口。在 Linux 上，Proton/Wine 游戏沿用同一个 Windows exe 名，原生游戏则填写其二进制文件名，见 [Linux 说明](INSTALL.zh-CN.md#linux)。示例：

```json
{
  "default_instruction": "推进游戏主线剧情",
  "default_handoff_release_keys": ["W", "A", "S", "D"],
  "games": {
    "genshin_impact_cn": {"instruction": "推进游戏主线剧情，逐步探索和解锁地图"},
    "cyberpunk_2077_cn": {"process_name": "Cyberpunk2077.exe"},
    "my_game_cn": {"handoff_release_keys": ["Up", "Down", "Left", "Right"]}
  }
}
```

交接按键（`default_handoff_release_keys` / `handoff_release_keys`）：一批动作执行完、下一批还在推理时，这些按键会立即松开（一般填移动键，避免角色继续走）；其他仍按住的按键最多再保持 100 ms，等下一批接手。下一批已经推理好时，不会提前松开任何按键。按键名与模型动作协议相同（见 `lumine2_client/model/action_protocol.py` 的 `FORMAT_MAPPING`，不区分大小写），例如 `Up`、`Shift`、`Space`、`LB`。

配置项名写错、类型不对或按键名不支持时，启动时会直接报错。

<a id="adaptive-handoff"></a>

### 自适应移动续接

在 `config.json` 顶层将 `action_continuity.mode` 设为 `adaptive`，并在对应的 `games.<game>` 中配置 `action_profile`，即可启用。默认模式 `default` 沿用上面的批次交接按键。动作配置为空时不会自适应延长任何按键。

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `action_continuity.max_extension_ms` | `180` | 0 至 250 的整数。续接最晚在最后一片结束后的设定时限或预测动作回复时刻停止，以较早者为准。设为 0 可跳过续接等待。 |
| `action_continuity.visual_feedback` | `true` | 检查现有捕获画面是否显示持续运动，遇到场景突变或停滞时松键。开启或关闭都要求画面仍然新鲜，且前台窗口没有变化。 |
| `games.<game>.action_profile` | `{}` | 将动作协议中的按键映射为 `continuous`、`pulse`、`model_timed`、`relative_motion` 或 `unknown`。只有明确标记为 `continuous` 的键盘移动键可以续接。 |

续接只保持最后两片动作都包含且仍按住的移动键。其他输入遵循模型时序。收到停止指令、失去焦点、超时、请求失败或收到不兼容的回复时会松键。带内联思考的回复不参与动作延迟估计，收到后松开续接的移动键。

比较不同模式时，用 `action_slices_finished_monotonic` 或 `action_slices_duration_ms` 统计模型六片动作的执行时间。`action_overrun_ms` 也按六片动作计算。`action_finished_monotonic` 标记包含交接在内的工作线程返回时间。自适应续接时长和结束原因记录在 `action_continuity` 中。

QMP 使用同一套可选延续调度，输入始终只发给客体。其焦点标识是人工确认的 VM 会话，不代表已读取客体前台窗口；延续期间只读最近成功的 VM 状态与后台新帧，不新增同步 QMP 查询。人工操作控制台前仍须停 client；QMP 无法检测客体随后切换窗口。规划器暂停、原生鼠标接管也会结束持键。

<a id="command-line"></a>

## C. 命令行参数

`lumine2-client`、`python run.py` 和 `python -m lumine2_client` 接受相同参数。所有参数都可省略：

<table width="100%" style="display: table; width: 100%; table-layout: fixed;">
  <thead><tr>
    <th width="26%" align="left">参数</th>
    <th width="50%" align="left">说明</th>
    <th width="24%" align="left">默认值</th>
  </tr></thead>
  <tbody>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>--model-api-url URL</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">本次运行的兼容推理服务，优先于 <code>MODEL_<wbr>API_<wbr>URL</code> 和 <code>MODEL_<wbr>BASE_<wbr>URL</code>。</td>
      <td valign="top" style="overflow-wrap: anywhere;">读取环境变量或使用官方本机服务地址</td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>--game</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">游戏名，即 <code>prompts/<wbr>games/<wbr></code> 下的文件名（不含 <code>.txt</code>）</td>
      <td valign="top" style="overflow-wrap: anywhere;">不传时列出所有游戏供选择</td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>--instruction</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">任务指令，覆盖 <code>config.json</code> 中的指令</td>
      <td valign="top" style="overflow-wrap: anywhere;">使用 <code>config.json</code></td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>--process-name</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">游戏进程名（如 <code>GTA5.exe</code>），用于自动聚焦窗口，覆盖 <code>config.json</code> 中的 <code>process_<wbr>name</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">使用 <code>config.json</code>；都没有时手动切回游戏</td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>--start-delay</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">启动后等待多少秒再开始控制游戏</td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>5</code></td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>--monitor-index</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">截图的显示器编号，从 1 开始；只有一块屏幕时不用设置</td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>1</code></td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>--max-steps</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">最多推理次数，<code>0</code> 表示持续运行</td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>0</code></td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>--frame-size</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">模型输入最大分辨率 <code>WxH</code>（如 <code>960x540</code>）或 <code>auto</code>（上限 <code>1920x1080</code>）；小于该尺寸的裁剪窗口不会放大。会覆盖环境变量 <code>LUMINE_FRAME_SIZE</code></td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>1280x720</code></td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>--no-crop-window</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">截取整个显示器画面，而不是自动裁剪到当前游戏窗口客户区。仅限 Windows；Linux 始终捕获整个显示器</td>
      <td valign="top" style="overflow-wrap: anywhere;">关闭</td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>--user-mouse-pause-ms</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">可选：检测到用户物理移动/点击鼠标后暂停代理 N 毫秒（忽略程序注入的 <code>SendInput</code>）；<code>0</code> 表示禁用，启用时推荐 <code>750</code>。仅限 Windows</td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>0</code></td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>--execution-data-path</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">额外兼容 JSONL 导出路径</td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>None (managed flight recorder)</code></td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>--config</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">配置文件路径</td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>client/<wbr></code> 目录的 <code>config.json</code></td>
    </tr>
  </tbody>
</table>

截图截的是整块显示器，不是单个窗口；多块屏幕时用 `--monitor-index` 选游戏所在的那块（编号顺序由 Windows 决定，通常 1 是主显示器）。在 Linux 上，Wayland 会话在屏幕共享对话框中选择显示器，`--monitor-index` 不起作用；X11 会话中主显示器编号为 1。

<a id="modes"></a>

## D. 运行模式

评测模式由服务端 `/health` 返回的 `reasoning`（服务端启动参数 `--reasoning` / `--no-reasoning`）决定，客户端不需要传模式参数：

<table width="100%" style="display: table; width: 100%; table-layout: fixed;">
  <thead><tr>
    <th width="28%" align="left">服务端模式</th>
    <th width="22%" align="left">客户端模式</th>
    <th width="50%" align="left">提示词结尾</th>
  </tr></thead>
  <tbody>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>reasoning: true</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">Reasoning</td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>prompts/<wbr>modes/<wbr>reasoning.txt</code></td>
    </tr>
    <tr>
      <td valign="top" style="overflow-wrap: anywhere;"><code>reasoning: false</code></td>
      <td valign="top" style="overflow-wrap: anywhere;">Instant</td>
      <td valign="top" style="overflow-wrap: anywhere;"><code>prompts/<wbr>modes/<wbr>instant.txt</code></td>
    </tr>
  </tbody>
</table>

**Reasoning**

Adaptive Thinking：需要重新规划时输出思考与动作，其他帧只输出动作。服务端保留最近 `reasoning_history_rounds` 轮思考；默认 `force_thinking_steps` 与 `action_window_frames` 均为 `120`，连续 119 帧未思考时在第 120 帧强制思考并清空全部动作帧（锯齿式重置）；若关闭强制思考（`--force-thinking-steps -1`）或设为大于 `action_window_frames`，超出的动作帧在窗口内滑动，出现新的思考时清空。响应中必须包含 `reasoning_context`。

**Instant**

只输出动作，不保留历史思考。服务端按 `action_window_frames` 维护最近帧的滑动窗口，满了就淘汰最旧的一帧。请求带 `action_only: true`，由服务端在解码时禁止思考标记，保证只输出动作。

两种模式下 `/health` 都需要提供 `reasoning`、`force_thinking_steps`、`action_window_frames` 和 `max_len`；Reasoning 模式还需要 `reasoning_history_rounds`。配置不符合要求时会在启动时直接报错。

<a id="prompts"></a>

## E. 提示词与新增游戏

系统提示词由两部分组成：

- `prompts/games/<游戏>.txt` 是两种模式共用的部分（模式说明、输出格式、按键和玩法），写到 `**运行模式**`（英文模板为 `**Operating Mode**`）之前为止。内置提示词采用 `<game>_cn.txt` / `<game>_en.txt` 命名（如 `cyberpunk_2077_cn.txt`、`genshin_impact_en.txt`、`spider_man_2_cn.txt`）。
- `prompts/modes/<模式>.txt` 是对应模式的结尾（运行模式、目标，以及 Adaptive Thinking / `reasoning` 模式的历史思考说明）。文件名以 `_en` 结尾时自动匹配英文结尾 `<模式>.en.txt`。

拼接后只替换占位符：`<instruction>` 替换为任务目标，`<history_rounds>` 替换为服务端返回的 `reasoning_history_rounds`。

**新增与自定义提示词：** 新增游戏时，复制 `prompts/games/` 中已有的文件为 `prompts/games/<game>_cn.txt`（或 `_en.txt`），修改按键与玩法部分即可。推荐使 system prompt 的语言与游戏内使用的语言保持一致。你也可以自由添加或修改任意游戏的 system prompt，例如补充游戏背景知识、机制说明、注意事项或游玩策略，来引导模型行为并进一步提升其能力。
