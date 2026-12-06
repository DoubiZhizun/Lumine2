# 日志与故障回溯

默认开启，Linux/QMP 与原生 Windows 共用记录器。用于故障后回溯，不增加宿主定时器或监控服务。

## 内容和保留规则

| 记录 | 内容 | 自动保留上限 |
|---|---|---|
| 运行事件 `events` | 启动、服务配置、异常及原因链/调用栈、慢 QMP 命令、清理结果、每 10 秒运行摘要 | 最近 24 小时 |
| 逐片动作 `actions` | observation_index、slice_index、请求的键/鼠标/滚轮、实际完成/中断、执行耗时、片末仍按住的输入 | 最新 108,000 条，只按数量 |
| 观察/推理记录 `steps` | 完整模型响应/思考/动作、推理及执行状态、截图引用、采集/QMP锁等待/RPC/读帧/复制分项耗时 | 最新 108,000 条，只按数量 |
| 截图 `screenshots/` | 每次成功观察对应的原分辨率 JPEG，质量 90，不包含预处理缩放 | 最新 3,000 张，只按数量 |

**动作、steps 和截图没有时间过期条件。** 低频、暂停或跨会话重启不会因为记录较旧而删除；名义 30Hz/5Hz 只用于估计容量，不推定实际频率。数量上限跨会话累计。旧截图被回收后，更早 steps 中的截图引用可能已不可读取。

额外磁盘保护：截图总量最多 4 GiB，数据库最多 512 MiB（达到约 75% 占用时提前回收最旧记录）；空间压力可能缩短保留数量，会写 `storage_budget_pruned` 事件。SQLite 的 WAL/清理暂存另有少量开销，后台约每 5 秒检查一次空间和运行事件期限。超过数量的尾部回收在每次写入后执行。退出时最后执行清理；停止期间不运行清理器，下次启动再清理过期运行事件。数据库复用空闲页，不要求每次删除都收缩文件。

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

截图编码、数据库写入和清理由同一后台线程完成。队列最多暂存 8 张原图与 2,048 条其他记录；写盘故障/队列满会明确报错并停止评测、尝试释放输入，避免静默缺失证据。收尾逐项执行并记录，后续清理错误不覆盖最初的异常。截图在 HTTP 请求前已排入写入队列，未拿到模型回复的观察也能留下图片。

截图、模型响应和动作包含用户画面与任务内容，仅用于受限目录的故障定位；不提交 Git 或自动发送。运行事件不记录鉴权、环境变量、QMP 参数/返回体或 HTTP 请求体，异常栈不包含局部变量。JPEG 是有损压缩，截图不是视频或 GPU 独立输出录制。SIGKILL/断电可丢失尚未写完的队列尾部；不承诺输入已释放或磁盘断电级持久性。不要在采集登录/密码画面时启用自动游戏控制。
