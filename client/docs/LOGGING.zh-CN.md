# 日志与故障回溯

默认开启，Linux/QMP 与原生 Windows 共用记录器。用于故障后回溯，不增加宿主定时器或监控服务。

## 内容和保留规则

| 记录 | 内容 | 自动保留上限 |
|---|---|---|
| 运行事件 `events` | 启动、服务配置、异常及原因链/调用栈、慢 QMP 命令、清理结果、每 10 秒运行摘要 | 最近 24 小时 |
| 逐片动作 `actions` | observation_index、slice_index、请求的键/鼠标/滚轮、实际完成/中断、执行耗时、片末仍按住的输入 | 最新 108,000 条，只按数量 |
| 观察/推理记录 `steps` | 完整模型响应/思考/动作、推理及执行状态、截图引用、采集/QMP锁等待/RPC/读帧/复制分项耗时 | 最新 108,000 条，只按数量 |
| 截图 `screenshots/` | QMP 原生 PPM 字节直接保存，不再 JPEG 编码；Windows 保留原分辨率 JPEG | 最新 3,000 张成功保存的图片，只按数量 |

**动作、steps 和截图没有时间过期条件。** 低频、暂停或跨会话重启不会因为记录较旧而删除；名义 30Hz/5Hz 只用于估计容量，不推定实际频率。数量上限跨会话累计。旧截图被回收后，更早 steps 中的截图引用可能已不可读取。

1920×1080 的 3000 张 PPM 约占 18.7 GB，默认只按数量回收，不再默认套用 4 GiB 图片上限；显式传入记录器的 `frame_bytes` 仍可限制容量。数据库保留 512 MiB 保护，约 75% 占用后每批最多删除 128 行并提交，替代会阻塞写入线程的整表四分之一批删。WAL 有额外瞬时开销；后台维护、退出清理和空间保护均为尽力执行，空间压力可缩短数据库历史。空闲页复用，不要求每次删除都收缩文件。

普通成功流程的分项数据保存在 steps，不重复刷运行事件；最近 256 条阶段事件保存在内存，出错时连同正在进行的 QMP 命令、等待阶段和最近 128 次 QMP 耗时一起落盘。QMP 锁等待与回复等待分别有超时，避免锁等待无限挂起。旧图仍拒绝输入，不通过延长新鲜度阈值掩盖故障。

## 存放与查看

容器内为 `/logs/flight/recorder.sqlite3` 和 `/logs/flight/screenshots/`，使用 Docker 命名数据卷 `lumine-client-logs`，重建 client 保留；UID/GID 10001，私有目录。原生 Windows 默认 `execution_data/flight/`，`LUMINE_LOG_ROOT` 可改父目录。旧的宿主 `LUMINE_LOG_DIR` 不再参与默认 Compose；旧日志留作历史证据，不在本轮追溯删除。

无需启动真实 client、连接 VM 或模型即可查看和导出 JSONL：

```bash
client/scripts/client.sh logs summary
client/scripts/client.sh logs events > /private/path/runtime.jsonl
client/scripts/client.sh logs actions > /private/path/actions.jsonl
client/scripts/client.sh logs steps > /private/path/steps.jsonl
# client 容器存在时，可复制当前保留的截图；目标使用新的私有目录。
docker cp lumine-client:/logs/flight/screenshots /private/path/incident-screenshots
```

运行中读取是尽力快照；要取得一致的完整故障证据，优先在 client 已停止时导出。镜像中的 `python -m lumine2_client.runtime_log --root <flight目录> --table events` 也可直接读取。steps 的 `session_id`、`observation_index`、`capture_id` 与 `screenshot_path` 用来关联日志、动作和图片。运行事件时间为 UTC ISO 格式，steps 保留原本带偏移的本地时间与 Unix 时间戳。

`docker logs` 仅作近期控制台输出，由 Docker local 驱动限制为 2×5 MiB，不承担完整历史。`--execution-data-path` 是**额外的兼容 JSONL 导出**，不在自动清理范围，持续运行请省略；分析器需要旧 JSONL 时可导出 steps。`--record-frames` 仅额外内嵌预处理后的 base64 图像，默认关闭，默认截图保存不依赖该参数。

## 故障与性能边界

日志为可选后台写入，最多暂存 8 张图片和 2048 条其他记录。**队列满静默丢弃新记录，初始化/写盘失败静默停用对应记录器或导出，不因日志故障停止 client 或释放按键。** 丢弃数保留在内存及仍可写入的运行摘要中，不向 stdout/stderr 刷错误。未入队的截图引用为 null；已排队图片也可能在故障后缺失。可选 JSONL 打不开、写满和诊断历史解析失败，不阻止有效动作执行。真实模型、截图新鲜度和输入故障保护仍然有效。

截图、模型响应和动作仅留受限目录，不提交 Git 或自动发送；运行事件不记录鉴权、环境变量、QMP 参数/返回体或 HTTP 请求体，栈不包含局部变量。模型输入的 JPEG 预处理不变，日志 QMP 图改为原生 PPM，截图不是视频或独立 GPU 输出。强杀、断电或日志降级会留下记录缺口。DeepSeek 采用相同尽力日志策略，见[规划器说明](PLANNER.zh-CN.md)。
