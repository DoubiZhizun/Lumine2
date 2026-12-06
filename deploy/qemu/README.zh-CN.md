# 独立 Windows 虚拟机（第一阶段）

[English](README.md) · [client 安装](../../client/docs/INSTALL.zh-CN.md#linux-qemu) · [实测验收](ACCEPTANCE.md) · [原神复制](GAME-TRANSFER.zh-CN.md)

采用固定 digest 的 dockur/windows 6.06，一个手动启停容器运行 QEMU/KVM、Windows、TPM 与带认证的 noVNC；Ubuntu client 独立运行。复用已安装的 Windows 11 专业版，不自动重装或转换磁盘。不能让两个 QEMU 同时打开同一磁盘。ISO、磁盘、TPM、固件变量、MAC 与私有配置均放 Git 外。

## 资源和启动准备

交付的桌面验收配置是 **4 vCPU / 4 GiB guest RAM**，容器 6 GiB、不加容器 swap、512 PID、256 MiB shm；不是游戏资源验收。手动游戏配置现为8 vCPU / 6 GiB客体、8 GiB容器上限，须先检查实际可用内存、swap 压力、原业务峰值和磁盘，给宿主/人工控制面保留余量。上限不等于预留，不能把全部 CPU/RAM 分给 Windows。

持久契约是 **220 GiB qcow2**：`storage/data.qcow2` 连同原 `windows_secure.vars`、`windows_secure.tpm`、固件 ROM、MAC 与其他元数据一起保留。容器不存在不代表获准重装。首次切换部署前先正常关机，在私有目录备份小型身份/配置文件；qcow2 checkpoint 不包括 TPM/NVRAM。不要将旧磁盘快照与不匹配的 TPM/NVRAM 混合恢复。删除、替换、扩盘或改分区需另行核对方案。

将 `runtime.env.example` 复制到私有 0600 `runtime.env`，解析绝对路径，复用原有 0600 `windows.env`（用户名/密码）。在 `storage/`、`control/` 同层新建 `frames/`；只有可信 IO 组需要对控制、帧和日志目录写入/进入权限（2770），运行父目录保持 0700。默认 IO GID 1000；其他主机须同时对齐 QEMU 组与 client 附加组。启动前检查余量、`/dev/kvm`、没有竞争 VM、镜像来源和 HAPI/SSH/Tailscale、原服务状态。

```bash
export LUMINE_VM_ENV=/absolute/private/runtime.env
deploy/qemu/vm.sh start
deploy/qemu/vm.sh status
# 先停止 client、保存 Windows 工作，再请求正常关闭。
deploy/qemu/vm.sh stop
```

`start` 遇到缺少磁盘/身份状态会拒绝，防止误安装。`stop` 先拒绝仍运行的命名 client，通过 QGA 请求正常关机并等待最多 120 秒，未退出则报错，不强制停止。因此优先 Windows 开始菜单关机，或可信 QGA 请求关机，等待容器 exited 后检查。禁止 `down -v`、强删 VM、删除 storage 或对卡住的客体反复重启。


关机前先关闭所有SPICE查看器（已运行的本机窗口用 `deploy/qemu/local-console.sh stop`），并确认QMP `query-spice` 的channels为空。2026-12-06本机QEMU11.1.1/libspice-server0.15.2在查看器连接时于 `spice_server_destroy` 段错误exit139，Windows事件证明客体已完成关机；先断开查看器后同配置复测guest-shutdown/exit0。见[上游问题2265](https://github.com/dockur/windows/issues/2265)。当前stop脚本仅检测不再Running，其“正常关机”打印不证明退出码0，必须另用 `docker inspect --format '{{.State.ExitCode}}' lumine-windows` 核验；异常时保留日志，不强杀或反复重启。这是关闭顺序缓解，未升级二进制。

## 控制台和本机接口

控制台仅监听 **127.0.0.1:8006**，使用原 guest 用户名/密码认证，默认不开放 LAN/公网。在管理电脑通过已有的 SSH 权限连接宿主：

```bash
ssh -N -L 8006:127.0.0.1:8006 <宿主用户>@<宿主地址>
```

然后在该电脑打开 `http://127.0.0.1:8006/`。密码在宿主受限 `windows.env` 本地查看，不粘贴聊天、Git 或命令参数。HAPI/Tailscale/SSH 保持独立，无须 LAN relay 或新防火墙规则。回环 13389 是 RDP 映射，本阶段没有完成 RDP 登录验收。

QMP/QGA Unix socket 只位于 `control/`；前者有完整 VM 权限，后者能在客体执行高权限命令，只挂给可信本机工具/client，不开放 TCP，不挂 Docker socket。

```bash
export QEMU_QMP_SOCKET=/absolute/private/runtime/control/qmp.sock
export QEMU_QGA_SOCKET=/absolute/private/runtime/control/qga.sock
python3 deploy/qemu/qmp.py status
python3 deploy/qemu/qmp.py screenshot /control/inspection.png
python3 deploy/qemu/qga.py
```

截图命令会有意保存画面，不需要时清理该准确文件；接口重连不重启 Windows。上游入口、QEMU 和 swtpm 实际以 root 运行，不能声称降权或根只读。交付已移除全部默认 capability 后仅加 CHOWN/DAC_OVERRIDE/SETUID/SETGID，并限定挂载、资源和 no-new-privileges；无 privileged、host network、TUN/NET_ADMIN 或宿主根挂载。基础模式只透传 `/dev/kvm`；非 root client 是另一个容器。

## 显示和 GPU 边界

`WIDTH`/`HEIGHT` 声明 1920×1080 虚拟显示，Windows 内也须选择该模式。QMP `screendump` 与 noVNC **只采集虚拟显卡**，不会显示独立的直通 NVIDIA 输出。第一阶段未交付 guest GPU 采集桥，基础配置不启用直通；真实 GPU/游戏阶段必须先证明受控的同一输出能实时获得 1080p 游戏图像，再允许模型输入。

单 GPU 主机直通与宿主推理互斥，不能在宿主驱动占用时叠加 VFIO 定义。按宿主已批准流程核对准确 PCI function、IOMMU 组和持有者，保存原绑定/服务状态，记录计划暂停，仅正常停止本次批准的消费者并绑定准确设备，保持 HAPI/SSH/Tailscale。客体关机后等待设备重枚举，恢复原驱动/override/电源状态和原服务，验证一次真实宿主 GPU 请求。既有 FLR/重枚举风险继续保留，不交付自动切换、BIOS/GRUB 修改、开机绑定或常驻管理器。

## 宿主桌面与本机观看

混合显卡笔记本的内屏可能接在Intel上，NVIDIA可单独直通。交接前先按实际DRM连接器和PCI路径核实，保留使用核显的GNOME桌面，每次检查NVIDIA持有者，仅停止冲突消费者。之前交接曾停GDM，不表示Intel桌面必须一直停用；compositor选卡不改变PCI绑定，也不阻止CUDA/VFIO使用独显。

本机已在Windows继续持有NVIDIA时恢复Intel桌面。原生Unix套接字VNC查看器也能自适应显示当前1080p虚拟画面，但用户观察到撕裂，明确选择 **VNC只作远程控制**。本机实验已停止并撤回临时监听，不作为本机游戏监看方案；没有改BIOS/MUX、安装客体显示驱动或重启Windows。

物理HDMI测试需接好外屏，检查Windows实际识别的适配器。若接口接在直通GPU上，可由Windows直接输出、Ubuntu继续用Intel内屏；不能只凭机型推断接口归属。本机经一次用户批准的正常重启后仍未识别到NVIDIA已连接外屏，HDMI未通过。游戏移到NVIDIA输出后，QMP/noVNC仍只捕获虚拟屏，须先重新验收取图路径，再启动模型client。独立GPU画面返回内屏需要其他采集链，例如[Looking Glass](https://looking-glass.io/docs/B7/requirements/)，当前未部署。

性能测量应关闭查看器并记录VNC连接。Unix本机传帧没有LAN画面流量，但仍占CPU/内存带宽；LAN relay仅转发字节，VNC负责协商编码。模型JPEG上传也会使用LAN，不应把全部流量归因于控制台。此前吞吐结果不是无观察器基准，也没有完成VNC开关对游戏控制吞吐的对照测试。

<a id="native-local-console"></a>

## 本机 SPICE 原生窗口

可选本机窗口通过私有Unix套接字显示 **QEMU虚拟帧缓冲**。Windows把NVIDIA渲染的游戏呈现在该虚拟屏上时，窗口可以显示，沿用此前VirtIO游戏取图路径；独立NVIDIA输出仍须其他采集链。当前容器没有GTK/SDL，本机查看器使用已编译的SPICE支持，无须重编QEMU或安装客体显示驱动。

在Linux桌面安装发行版的 `spice-client-gtk`，其中包含原生 `spicy` 查看器（本机Ubuntu验证0.42-4build1）。启动脚本仅为该查看器设置 `GDK_BACKEND=x11`，Wayland桌面须有现成XWayland显示；不改变整个桌面会话。先停止client、保存Windows工作并 **正常关闭Windows**，再在私有 `runtime.env` 加入 `WINDOWS_VM_LOCAL_CONSOLE=spice`（默认 `off`），然后：

```bash
export LUMINE_VM_ENV=/absolute/private/runtime.env
deploy/qemu/vm.sh start
deploy/qemu/local-console.sh start
deploy/qemu/local-console.sh status
# 只关闭本机窗口，Windows继续运行。
deploy/qemu/local-console.sh stop
```

须通过 `vm.sh` 选择此配置，直接调用Compose不会生成SPICE参数。本机窗口启停不启动、停止或重建Windows。查看器以登录桌面的普通用户运行，手动transient unit，384MiB/1CPU/64任务，不开机或登录自启。默认以普通窗口打开，让原生菜单始终可见；需要时通过标题栏最大化。View → Fullscreen或Shift+F11切换全屏，全屏会隐藏菜单。禁用自动调整客体分辨率，保留Windows当前模式。

**Options → Disable inputs** 每次新开窗口默认勾选：此窗口的鼠标移动、点击、滚轮和键盘均不传入Windows，QMP client仍可控制。人工接管时先停client，再取消勾选；重新勾选恢复仅观看。切换前松开按住的键和鼠标按钮。该选项只影响本机查看器，不会自动停止client，也不仲裁其他控制台。启动脚本在每个新查看器进程前重写独立私有的 `local-console-config/spicy/settings`，上次允许输入也不会改变下次仅观看的默认值，不修改用户全局查看器偏好。窗口已经运行时再次调用 `start` 保留当前输入模式。

`control/spice.sock` 只供可信IO用户/组，无TCP端口，不挂宿主图形目录。关闭剪贴板、客体文件传输、查看器USB重定向和声音；关闭服务端图像/视频压缩，显示更新上限30Hz。这些是观看设置，与模型5FPS采样/30Hz动作切片分开，本机内存/CPU开销仍存在。原认证VNC继续作为远程入口。

撤回通道时先停本机窗口与client、保存工作，正常关Windows，设 `WINDOWS_VM_LOCAL_CONSOLE=off` 后再启动。保留原磁盘/TPM/固件和GPU配置，不重装或重新绑定驱动。只关窗口会保留私有服务通道，方便重新打开。

若只有本机窗口消失，先看 `journalctl --user -u lumine-local-console.service --since today`。GTK 3.24.52的Wayland事件源在非阻塞flush返回EAGAIN时打印 `Error flushing display: Resource temporarily unavailable` 并直接以状态1退出。仅查看器使用X11可绕过此分支，不新增自动重启器。依据[GTK源码](https://github.com/GNOME/gtk/blob/3.24.52/gdk/wayland/gdkeventsource.c#L59-L63)和[Wayland flush语义](https://wayland.freedesktop.org/docs/html/apb.html)。transient unit被回收后可能显示LoadState=not-found和默认Result=success，以journal中保留的实际退出状态为准。

若Windows和client也退出，应检查容器状态及内核OOM记录，不把它当作同一种查看器错误。宿主全局OOM可在QEMU未达到容器上限时杀掉它。本机约16GB物理内存，原8GiB客体经历该故障后经用户同意降为6GiB，容器上限现为8GiB；重启前核对真实宿主余量和swap压力。不要用增大容器上限处理全局OOM，不清理客体身份/磁盘或自动交接GPU。[实际故障与恢复](ACCEPTANCE.md)分别记录两类问题。

## 手动选择游戏资源配置

`compose.game.yaml` 增加 **8 vCPU / 6 GiB 客体内存**、**8 CPU / 8 GiB 容器上限**及两个准确的 VFIO PCI function，保留原磁盘、固件、TPM、虚拟显示、认证和私有管理socket。基础定义仍为4核/4GiB。

先按宿主规范取得明确交接授权，正常停止冲突的GPU消费者、将核实的两个function绑定到 `vfio-pci`，再在私有 `runtime.env` 设置（地址/组号以本机实际值为准）：

```dotenv
WINDOWS_VM_PROFILE=game
WINDOWS_VM_GPU_PCI=0000:01:00.0
WINDOWS_VM_AUDIO_PCI=0000:01:00.1
WINDOWS_VM_VFIO_GROUP=16
```

`vm.sh` 据此选择叠加配置。启动已停止的游戏VM前要求宿主可用内存至少8GiB，核对只有这两个设备的准确隔离组、已绑定VFIO、设备节点和完整原盘/身份状态。脚本不会自行停止宿主服务或绑定PCI；填写这些值不等于获得宿主交接授权。若VM已经运行，`start` 只报告状态，不自动重建，应另查实际资源。

`vm.sh stop` **只正常关闭Windows，不归还显卡、不恢复宿主模型**。要回基础桌面，先停client和Windows，按宿主已记录的人工恢复步骤归还原驱动/override/电源状态和服务，恢复 `WINDOWS_VM_PROFILE=desktop` 后启动Windows，并验证宿主GPU服务。不改BIOS/GRUB，不删除storage，不解绑仍运行客体的显卡。本机一次性交接状态和回退工具留在私有目录，这份配置不是自动模式管理器。

Windows识别NVIDIA且驱动正常，不代表已获得游戏输出或取图链路；QMP/noVNC仍只显示虚拟显卡。启用模型输入前，直通游戏画面仍须单独证明。

## 激活

客体激活不影响基础控制验收。若许可允许，可在关机后通过 QEMU `-acpitable` 受限只读挂载原 ACPI MSDM 表，尝试正常 OEM 激活。密钥不显示/导出到 Git、日志、镜像或命令参数；尝试时使用进程内 Windows 授权 API。OEM 版本与转移适用性可能不匹配专业版；失败不阻塞，不擅自降级、重装或清盘。实际是否尝试见验收记录。可选 `compose.oem.yaml` 需设置准确 `WINDOWS_OEM_TABLE` 路径，试验结束正常启动不叠加该文件。

<a id="acceptance"></a>

## 合成桌面验收

停止其他 client 与控制台输入，使用已登录的**测试桌面**，先审阅 `GuestSmoke.cs`。程序无网络、只记录合成输入。验收器拒绝覆盖已有测试源文件，在 Windows 用现有 .NET 编译，一次性从当前交互桌面打开；`finally` 关闭准确测试进程、删除准确产物，不创建计划任务或执行策略覆盖，窗口十分钟后自动退出。验收后 guest 保持 1080p。

```bash
python3 deploy/qemu/acceptance.py \
  --runtime /absolute/private/windows-vm \
  --deploy-env /absolute/private/client-deploy.env \
  --report-prefix phase1-acceptance-001 \
  --synthetic-desktop-confirmed
```

核对真实 client 容器 DNS、模型健康/路由、1080p BGR 颜色与时效、720p 预处理、六片执行、Windows 实收按键/按钮/相对鼠标/滚轮、异常释放、真实 Docker SIGTERM、释放后的 guest 按键状态，以及 VM 容器身份/guest 启动时间不变。结果保存到私有 `evidence/phase1-acceptance.json`。不发送模型 `/reset` 或 chat 请求。宿主进程被强杀/失联时仍可能需人工清理准确测试进程和已知文件；不要在有未保存工作的桌面运行。见[验收边界](ACCEPTANCE.md)。

## 恢复与回退

正常停止/重建 client 不触碰 Windows。client 强杀后先停旧输入者，运行 `client/scripts/client.sh release`，检查控制台再重连。部署回退先停 client、正常关 Windows，选择原已审阅的 Compose，复用整套 guest 数据；不要将旧身份备份直接覆盖到磁盘已变化的客体。脚本不删除持久数据。

client 被强杀时可能遗留最后一张私有 `lumine-<UUID>.ppm` 临时帧；停止旧输入者后核对并删除该准确文件，不删除共享目录或客体数据。合成验收器只清理本轮新建的 UUID 测试帧。
