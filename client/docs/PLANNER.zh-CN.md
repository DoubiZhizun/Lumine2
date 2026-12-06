# 持续视觉决策层

状态：2026-12-06实现Schema v4。DeepSeek连续根据画面、用户输入和自身记忆快速决策，harness负责有界上下文、格式校验、传输和记录。实际部署/限制见[验收](../../deploy/qemu/ACCEPTANCE.md)。

## 输入和输出

正常每4秒发起一轮，reasoning.effort=none，总输出预算1536 tokens；一次最多一个请求，不补跑积压周期。用户消息仍可提前唤起下一轮；格式错误保持原有有界退避。每秒抽样，最多3张图：最新画面、较早对比图，必要时加入历史证据图，附时间/编号。DeepSeek不接收小模型action、按键/鼠标回执、能力画像或harness自动成败评估。

输入保留用户原文目标/约束、新消息、上一条指示，以及模型自己写下的观察和记忆。近期记录最多8轮/30秒，较早记录最多12条，长期记忆最多1000条/检索8条；动态文本最多18000 UTF-8字节，固定规则/Schema和图片另计。字数/字节不是API token数。裁剪先丢旧观察和检索项，不默默改写用户意图。

输出恰好四字段：

| 字段 | 含义与限制 |
|---|---|
| state_delta | 模型自己的新观察/判断，最多2条，每条120字符；无新内容为[] |
| instruction | 可选新指示，最多32字符/128 UTF-8字节；不更新为null |
| say | 可选公开说明，最多60字符，通常null |
| memory | 模型自己的记忆笔记，最多1条/120字符，含类型和observed/tentative来源声明 |

不要求decision、assessment、contract、技能类别、预期结果、阶段任务或验证期限。模型自行决定进展和何时换目标，harness不评价游戏策略，也不暂缓其新指示。没有新指示时仍按正常周期观察；旧指示保留，小模型持续运行。相同指示只去重，不定时重复注入。

旧episodes_v3恢复时只提取模型原文观察/指示/说明和时间证据，写入独立visual_history_v4；原数据不覆盖。learning_v1自动评估保留诊断，但不读取用于决策、不继续生成。原始动作/输入回执继续记日志，绝不组装进DeepSeek请求。/v1/learning仅返回明确标记为legacy、used_for_decisions=false的旧诊断数据。

## 权限与小模型节奏

DeepSeek无工具调用权限，只发布短指示、自己的笔记与可选说明，不能实际发送键鼠、暂停/调度小模型、清理上下文或重启服务。其JSON没有控制运行状态的字段。人工暂停/恢复接口仅由认证用户调用；真实连接、线程、取图或执行故障仍按共同生命周期关闭容器。模型格式/判断错误只作反馈重试，不导致策略性停机。

默认actor_mode=external、actor_instruction_mode=thought_prefix：固定system，allow_self_thinking=false关闭小模型自主/定期thinking，保留SASH。server须声明external_thought_v1和self_thinking_control_v1，逐轮decoder_policy确认生成reasoning为0。外部指示在收到后注入当前可用的新帧，形成画面/thought/真实action episode，共用最多15个episode、120帧近期历史和128K容量。无新提示即省略字段，无占位或旧指示重注；新提示不取消在途回复/动作，也不等待DeepSeek网络。

plan_version等旧字段名仅用于指示一次交付和日志关联，不代表任务状态机。不存在指示TTL、验证窗口或无计划重规划计时。旧配置的plan_ttl_seconds、min_plan_evaluation_seconds、replan_after_seconds等兼容读取但忽略；pause_max_interval_seconds迁移为仅格式错误使用的retry_max_interval_seconds。

## 日志与部署

与client同仓，现有requests发送API。规划/HTTP与动作分开，独立有界写盘线程保存请求、实际截图、响应、校验结果、用量、消息和轮次；密钥/鉴权头不入日志。actor原始PPM和动作诊断继续保留。写盘失败/队列溢出静默降级，不影响控制；功能状态有独立内存镜像与小库。完整记录策略见[日志说明](LOGGING.zh-CN.md)。

最近3000轮、24小时事件、4GiB规划图片/512MiB诊断库保持原策略；actor原生PPM按3000张全局上限回收。无权重训练，不宣称视觉判断为独立真值或短测等于游戏收益。

仍以--planner-config和稳定--planner-scope显式启用；凭据由私有env提供。示例：[planner.example.json](../planner.example.json)。Docker入口client/scripts/client.sh start-planner和[overlay](../compose.planner.yaml)不变，需人工确认目标并传--target-ready；不管理VM/GPU，不自动重启。

认证HTTP/SSE提供状态、历史、消息、暂停/恢复和约束操作；消息ID去重，用户目标/约束持续保存。启动不恢复旧动作/旧指示，小模型先自主看图行动，DeepSeek异步发布新指示。回退须先正常停止当前、保留日志/意图，选择备份镜像与兼容配置，不能并行控制。主机手册维护实际地址、私有索引和备份。
