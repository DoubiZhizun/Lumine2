# 持续视觉决策层

## OCR全局认识与下一轮单图（2026-12-08）

当前示例使用`observation_mode=ocr`、stateful/Schema v9，DeepSeek为4秒最短单请求、原生low/4096输出。下文初版workspace/v7仍保留兼容。原有每秒一张是采样频率；OCR独立处理样本，DeepSeek读取近期文字、小模型报告与认识，常规不附图。Lumine2的adaptive和输入时序不变。

v7增加必填布尔`request_image`。true申请下一次调用的一张最新图，发起该次请求即消费；坏回复不会自动重播图片，模型可重新申请。false恢复文字。`ocr:`、`image:`、`thought:`区分来源，`current`指最后可用OCR/图；不接受未提供的引用。合法完整决策才更新认识和发布指导。

OCR线程只留一份待处理最新帧，慢请求覆盖旧项，actor不等待。默认2秒读取时限、6秒文字最大年龄、4份历史；重复合并，失败以`ocr_status`告知模型。缺失不认证游戏状态，也不自动停止actor。按物理分区传`[top,left,confidence,text]`，分区不判定任务类别。完整来源存本地，模型侧压缩重复元数据。指导强调总目标、任务关系、核实结果，局部寻路交给Lumine2。

开发连接使用宿主SSH转发的Unix socket。先在远端运行`server/start_ocr.py`并显式指定隔离CPU环境Python，再在宿主执行`python3 client/scripts/ocr_tunnel.py start`；默认共享`~/.local/share/windows-vm-validation/control/lumine-ocr.sock`，client内设置`ocr_socket=/control/lumine-ocr.sock`。其他运行目录用`--control-dir`覆盖。socket组权限660匹配client补充组，密钥留宿主。client结束后用同脚本`stop`关闭隧道；没有宿主自动守护。也支持显式`ocr_url`连接受信任HTTP端点。

OCR不能保证场景几何、路线和任务归属。识别正确仍可能与旧认识错误关联。视觉workspace/v6及stateful/low保留回退，cognition_v5/workpad_v1和用户消息不清空，近期历史另用visual_history_v7。server区分原生思考与外部episode：外部指导不再清零强制自主思考计数；指导轮仍按既有完整前缀续写动作。

## 试验模式：显式工作笔记与可中断续推（2026-12-08）

前一版视觉示例使用`decision_mode=workspace`、Schema v6，关闭原生thinking（reasoning none），2560总输出token、4秒最短发起间隔、15秒请求/17秒结果源图年龄/30秒启动。旧`stateful`/v5仍支持low作为回退。每轮是新请求，靠一份完整工作笔记恢复进度，不声称恢复隐藏模型状态。

在v5六字段外新增`workspace`：null保持旧笔记，对象完整替换。question当前问题和next_check下一核实事项各≤80字；evidence证据摘要、hypotheses待证假设、contradictions矛盾各≤2条/每条80字。空字符串和空数组可清空已无待解问题的笔记。内容及观察标签仍是模型声明，允许推翻旧判断；没有自动成功认证、阶段任务或必须先完成分析才能指导的程序门槛。

只保留最新检查点，不把整段思考反复追加。workpad_v1存笔记、序号、更新时间、来源轮次与目标指纹；与cognition_v5在功能库内单事务保存，近期历史另用visual_history_v6。未完成JSON、输出截断、校验失败或被抢占结果不能更新检查点/指导，也不消费待读消息和actor思考。日志异步、功能镜像落盘best-effort的既有边界保持；state_persistent标记能否持久恢复。

普通截图/原生思考只缓存并合并下一轮，不抢占。新用户消息、约束或人工暂停/恢复用独立请求取消信号抢占当前DeepSeek接收；重复message_id不重复取消。已建立SSE可通过关闭本次socket解除阻塞，未建响应的连接/首部阶段仍受超时约束。取消不设置全局closed，不当作连接故障；服务端是否立即停止计算/计费不保证。新目标清空工作笔记；恢复时目标指纹不匹配则不续旧问题。只有instruction注入actor，workspace原文不会作为小模型自主思考或外部前缀发送。

Web显示当前问题、证据摘要、待证假设、矛盾和下一核实事项。actor维持原生adaptive、固定system/SASH、单次指导；用户意图修订/人工暂停的原有语义不变。工作区可续接不等于获得原生thinking同等能力，必须分别测量准确度、耗时与token。

## 兼容模式：状态维护与自主思考（2026-12-08）

`decision_mode=stateful` 使用 Schema v5；前一版示例使用此模式、`actor_mode=adaptive`、4秒最短发起间隔、DeepSeek `reasoning.effort=low`、4096总输出token（含思考与最终JSON）、最多2张图，仍可作为回退配置。改 `interval_seconds=2` 可用2秒周期；一个请求在途时不补跑积压轮次。旧配置默认`visual`，继续使用下方Schema v4，可用于回退。

前一版low示例请求时限30秒、结果源图最大年龄32秒、启动等待45秒。4秒不是推理截止时间；一轮超过4秒时结束后立即开始下一轮，不并发或补跑积压轮次，actor继续独立运行。`low`控制思考强度，API的4096预算由思考与最终JSON共享，并没有独立的硬思考额度或保证预留JSON空间；token耗尽/输出不完整不提交更新。正在正常返回SSE的计算超时可恢复重试；HTTP/连接/断流等真实传输故障维持共同退出。旧12秒配置可手动保留，生产应按实际耗时设置配套时限。

Lumine2恢复原生稀疏自主思考，常规动作目标5Hz、思考轮可能更慢。固定system同时保留初始用户总目标；新指导仍在最新帧注入一次，不改system或清空SASH，不取消在途回复或动作。当前`external_thought_v1`把指导作为完整思考前缀，因此**收到指导的那一轮只续写动作，其余轮允许自主思考**；本次无需修改server，未新增工具或控制权。

Schema v5保留`state_delta`、可选`instruction`、可选`say`，并提供以下模型自维护内容：

| 字段 | 内容与更新方式 |
|---|---|
| state | 当前认识situation≤120字、关注focus≤80字、计划≤4条/每条80字、未知事项≤4条/每条80字；输出null保留旧对象，输出对象完整替换 |
| beliefs | 每轮≤3条带稳定id的判断，text≤120字，status为observed/tentative/retracted；同id更正或撤回，最多保留24条含撤回项 |
| memory | 每轮≤1条长期task/experience/knowledge笔记，同样按id更正或撤回；最多1000条含撤回项，检索排除撤回项 |

判断和笔记的evidence最多3个输入中已有的frame_id、思考ref或`current`；程序仅检查引用存在，不认证游戏结论。观察标签仍是模型声明。修改前后差异记入有界事件日志；当前状态写独立`cognition_v5`，旧v4历史、旧记忆不覆盖，也不自动认定为v5当前事实。证据引用保留编号/时间/来源，原图仍服从现有数量/空间保留限制，不承诺永久留存。

小模型真实自主思考附时间、画面编号和指导版本，最多缓存64条，每次最多6条新增原文/每条1000字；过长文本明确标记截断。外部思考前缀不进入自主思考反馈。已接受的DeepSeek轮次才推进读取游标，网络在途中新到内容留待下一轮；错误或旧意图回复不提交认知更新。默认只传一份近期观察、工作状态、检索笔记与新增思考，原始键鼠/回执仍排除。DeepSeek无工具调用；`none`模式仍验证reasoning_tokens为0，`low`允许独立reasoning输出，只有最终JSON可更新认识或注入指导，DeepSeek思考原文不传给actor。

指导使用玩家行动者视角，如“我还没确认是否有汤，先查看背包。”，仍限32字符/128字节；来源始终标为external_planner，不能当作小模型的独立确认。Web界面显示当前认识、计划、未知事项与判断，用户消息/暂停/恢复入口保持原权限。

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


## OCR配合原生low思考（Schema v8）

observation_mode=ocr、decision_mode=stateful、reasoning_effort=low使用七字段：state_delta、state、beliefs、instruction、say、memory、request_image。此模式不加载、发送或更新明文工作笔记，旧workpad_v1保留用于回退；原生思考原文不拼进下一请求。4秒最短单请求、4096思考与最终JSON共享输出预算、30秒请求/32秒结果年龄/45秒启动时限。actor持续独立运行，无工作笔记时用户消息抢占和下一轮单图申请仍可用。

OCR在线程中持续处理，但下一请求最多读取最近6秒内的4份结果，重复结果可能合并，18,000字节上下文预算还会裁剪。因此这不是所有未读事件的收件箱，长推理可能漏掉等待前段一闪而过的内容；本轮保留这一策略。

### 全局策略与理解答疑（Schema v9）

OCR/stateful沿用七字段及v5认识存储，仅将instruction上限扩为96字符/384 UTF-8字节，给具体释义留下空间；visual v5、OCR/workpad v7仍为32/128。DeepSeek只给持久阶段目标、前置关系与资源约束，或解答actor在原生思考里明确提出的文字/情境困惑。收到截图也不接管转向、攀爬、战斗时机或局部路线；晚十秒可能有害的建议应留给actor。单次失败、绕行和距离变化不自动触发干预。旧局部动作与路线禁令属于历史建议，state/plan/memory也应改写为上层目标，不能当作路线事实继续传承。

actor固定提示将外部信息理解为阶段目标或澄清，局部方法与时机依据实时画面决定；遇到明确文字/条件/情境误解时，可简短报告困惑及看到的依据。无需每帧思考或等待答复。指导通常null，只在目标需改或明确困惑需解释时发一次，已解决问题不反复注入；采用玩家自己的目标/理解视角并保留外部来源标记。Schema只约束结构和长度，语义边界仍靠两端提示及实际日志核验，不能保证判断正确。
