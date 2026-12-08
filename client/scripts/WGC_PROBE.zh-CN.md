# 在自己的Windows上测WGC交付频率

脚本`wgc_frequency_probe.py`独立运行，不需要Lumine2服务器、API密钥或管理员权限。只在内存中处理画面，最后写数字JSON；不保存截图、不注入键鼠、不修改游戏/显示设置。

在测试文件夹打开PowerShell，使用独立Python环境，避免改变client依赖（建议Python3.13，与虚机一致）：

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install "windows-capture==2.0.1" "pywin32>=306"
.\.venv\Scripts\python.exe .\wgc_frequency_probe.py --label "game60-vsync-on"
```

如安装了多个版本，可将首行改为`py -3.13 -m venv .venv`以选用3.13。如果已有装好依赖的client Python，也可以直接用它运行脚本；JSON会记录实际库版本。独立环境避免改变client的依赖。不需要激活venv或修改PowerShell执行策略。

运行后有8秒切回游戏，随后3秒预热、正式测30秒，自动结束。保持游戏在前台、图像持续更新。结束后切回终端查看结果，脚本旁会生成`wgc-result-时间.json`。多屏可用`--monitor 2`等选择游戏所在显示器；结果中的捕获尺寸可帮助核实，枚举显示列表不保证与库索引顺序完全相同。

默认`--mode client`沿用原版client的“WGC回调→BGR转换→复制最新缓存”，并每0.2秒复制一次缓存供观察，便于与虚机的采图路径比较；没有JPEG、HTTP、模型推理或动作执行。关注：

- `callback_delivery.window_fps`：正式时间窗内每秒实际收到的WGC Python回调数。
- `callback_delivery.gap_ms`：回调间隔的P50/P95/P99及最大值。
- `callback_to_bgr_cache_ms`：回调进入后至BGR缓存更新的耗时，**不包含此前的GPU读回**。
- `cache_read_ms_at_5hz`：复制已有缓存的耗时，**不表示图像的新鲜程度**。
- `frame_sizes`、`reported_displays`和库版本：捕获尺寸、报告的显示模式与环境信息。
- `frames_by_second`、`foreground_pid_samples`：是否存在频率波动/前台切换；最后一桶可能不足1秒。

同一场景建议分别手工设置并测试30FPS/60FPS、垂直同步开/关，每组重复2–3次。脚本的`--label`只记录你填写的条件，**不读取或修改游戏FPS设置，也不测游戏实际FPS**。不要把回调数当游戏FPS、不同画面数或“输入到新画面”的延迟。

可选的轻量对照：

```powershell
.\.venv\Scripts\python.exe .\wgc_frequency_probe.py --mode light --label "game60-vsync-on-light"
```

此模式省去Python中的BGR转换和缓存复制，用来观察这些处理是否影响频率；底层捕获库的GPU读回仍存在，不是GPU原始纹理帧率。该组与默认client组不能混算。

默认不传`minimum_update_interval`，保持原版client/Windows默认。若单独排查系统限频，可在支持该选项的Windows/库上另测`--min-interval-ms 0`；它只请求最小更新间隔，不保证1000FPS或1ms新鲜度，不能替代默认组。不要给client组额外指定间隔后声称与原版默认相同。

需要提前结束可Ctrl+C；JSON会标为`interrupted`，捕获线程仍会正常关闭。输出路径已存在时拒绝覆盖。WGC可能显示系统捕获边框，但脚本不主动改变该系统设置。

将不同条件的JSON发回即可比较；文件只包含数字计时、软件/显示信息、你填写的标签及前台PID计数，不含截图或窗口标题。删除该测试目录即可移除独立环境和结果，不涉及游戏数据。

接口依据：[windows-capture2.0.1](https://pypi.org/project/windows-capture/2.0.1/)。
