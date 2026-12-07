<h1 align="center">API 使用指南</h1>
<p align="center">请求格式、动作输出与会话管理</p>
<p align="center"><a href="API.md">English</a> · <strong>简体中文</strong></p>
<p align="center"><a href="../README.zh-CN.md">服务端首页</a> · <a href="INSTALL.zh-CN.md">安装指南</a> · <a href="CONFIGURATION.zh-CN.md">配置附录</a></p>

以下示例在 `server/` 目录执行，需先完成安装并启动服务。

<a id="using-the-server"></a>

## 1. 发送当前帧

服务端维护一个会话及其历史和 KV 缓存。每次请求只需发送**系统提示词和当前用户轮次（一帧）**；`messages` 中更早的轮次会被忽略。

在 `server/` 目录准备 `frame.jpg`，等待服务就绪后运行以下示例。[训练时的提示词模板](../sash/assets/default_prompt.txt)需要替换两处占位符：默认模式将 `<thinking_mode>` 设为 `Adaptive Thinking`，`--no-reasoning` 模式设为 `Instant`；`<instruction>` 填写当前任务。

```python
import base64, json, urllib.request
from pathlib import Path

system = (Path("sash/assets/default_prompt.txt").read_text(encoding="utf-8")
          .replace("<thinking_mode>", "Adaptive Thinking")
          .replace("<instruction>", "Find the car."))
frame = base64.b64encode(Path("frame.jpg").read_bytes()).decode()
body = {
    "messages": [
        {"role": "system", "content": system},
        {"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + frame}},
        ]},
    ],
    "max_tokens": 512,
}
request = urllib.request.Request("http://localhost:8000/v1/chat/completions",
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
print(json.load(urllib.request.urlopen(request))["choices"][0]["message"]["content"])
```

## 2. 解析回复

回复由可选的思考内容和一组动作构成，动作覆盖接下来的 **6 个 33 ms 时间片**：

```text
<|thought_start|>…<|thought_end|><|action_start|>dx dy wheel<|action_sep|>keys<|action_sep|>…<|action_sep|>keys<|action_end|>
```

`dx dy wheel` 表示六个时间片内的鼠标总位移，每个时间片列出保持按下的按键。`sash.protocol.action_validation.parse_output(reply)` 返回 `(thought, actions)`；回复格式不合法时抛出 `ValueError`。

## 3. 管理会话

系统提示词发生变化、调用 `POST /reset`，或达到空闲超时（默认 10 秒）时，会开始新会话。空闲超时可配置。服务一次处理一个请求，并发请求返回 **HTTP 409**。

### 关闭自主思考并保留SASH

每轮请求设置 `"allow_self_thinking": false`，server仍保留reasoning模式的15个episode/120帧SASH上下文。该参数只让当前轮生成动作，同时屏蔽自主和定期强制thinking；允许历史中存在思考，也可与 `external_thought` 同用。外部短指示预填为当前轮thought，小模型只续写动作；没有新指示则省略external_thought，继续利用已有上下文行动。

先协商health的 `self_thinking_control_supported: true` 与 `self_thinking_control_protocol_version: "self_thinking_control_v1"`；JSON响应和首个SSE正文事件以decoder_policy确认 `action_only_effective: true`、`reasoning_tokens_generated: 0`。外部指示另有来源回执。不传时默认true，兼容原Adaptive Thinking；只接受JSON布尔值。

旧action_only=true要求assistant历史不含思考，不能代替此参数；--no-reasoning改变上下文模式，也不能用于保留外部episode。--force-thinking-steps -1仅关闭定期强制思考，仍允许模型自发thinking。新参数不清空/替换历史，外部指示仍共用同一episode容量，不另建无限追加历史。

### 不修改 system 的外部策略指示

Adaptive Thinking 模式下，`external_thought_v1` 将外部 planner 的短指示放入**当前 assistant 轮次的 thought 前缀**，位于当前截图之后、动作之前。system 保持固定，例如将总体职责设为“跟随最新注入的指示，根据当前画面选择操作”。不要每次换指示就改写 system。这是沿用论文 thought→action 格式的扩展，并非论文已提供或验证的双模型 API。

首先检查 `/health` 的 `external_thought_supported: true` 和 `external_thought_protocol_version: "external_thought_v1"`。旧服务可能忽略未知字段，客户端须核实能力和响应回执，不能假定指示送达。

下发新指示或有意提醒时，在原有当前截图请求的顶层增加：

```json
"external_thought": {"id": "run-42:plan-3", "text": "朝黄色任务标记前进"}
```

服务将 `<|thought_start|>指示文本<|thought_end|>` 预填到当前 assistant 轮次，再由小模型生成动作。返回正文包含给定思考和刚生成的动作，不伪造历史动作。JSON 响应、首个 SSE 正文事件均带 `external_thought` 回执，包含 `id`、`text`、`source: "external_planner"` 和 `protocol_version`；请求日志也注明外部来源。预填文本计入输入 token，输出 token 仅计算实际生成部分。

完成的“截图—思考—动作”按正常 SASH 规则进入思考历史，保留旧思考片段（受既有数量上限限制）。与模型自主思考一样，普通推理边界会清空近期动作段、重置思考计数，**不会清空整个会话**。后续请求可以不带此字段，继续使用保留的历史。`id` 仅供关联，不保证去重或排序；再次发送会增加新的思考片段。指示版本、过期动作丢弃与提醒频率由客户端管理。

仅支持当前 `user` 观察、思考模式且不启用 `action_only`（默认不启用）；无效组合返回 HTTP 400。字段只能包含 `id`、`text`：非空 `id` 最多128个 UTF-8 字节；非空纯文本 `text` 最多512字符/2048个 UTF-8 字节，不能含协议 token。不要往 user 截图正文塞特殊 token、assistant 回复或伪造历史。不传新字段时保持原推理行为。实际服从性、导航和游戏收益仍需上线实测，保留上下文本身不代表效果已改善。

<details>
<summary><strong>API 接口与请求选项</strong></summary>

| 接口 / 字段 | 说明 |
|---|---|
| `POST /v1/chat/completions` | OpenAI 风格的对话补全；`stream: true` 使用 SSE，但会先校验完整轮次再发送内容 |
| `max_tokens` / `max_completion_tokens` | 输出 token 预算，默认 512 |
| `allow_self_thinking` | 布尔值，默认true；false仅生成动作，保留SASH思考历史并允许外部thought |
| `action_only` | 设为 `true` 时，本次请求跳过思考；`--no-reasoning` 模式下始终启用 |
| `external_thought` | `{id,text}`，提供当前轮思考前缀；要求 Adaptive Thinking 且不启用 `action_only` |
| `include_reasoning_context` | 设为 `true` 时，响应包含保留的思考历史；仅用于思考模式 |
| `POST /reset` | 清空当前会话 |
| `GET /health` | 查看引擎、模式、缓存与内核状态 |

`/health` 与启动日志报告 HTTP 服务所在的推理进程（`tp_rank`）使用的显卡，包括 `gpu`（名称）、`gpu_device_index`（进程内 CUDA 或 HIP 设备编号）、`gpu_uuid` 和 `gpu_pci_address`（PCI 域、总线和设备槽位）。运行时未提供 UUID 或 PCI 地址时，对应字段为 `null`。

</details>
