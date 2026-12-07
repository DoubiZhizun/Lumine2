<h1 align="center">API Guide</h1>
<p align="center">Requests, action output and session management</p>
<p align="center"><strong>English</strong> · <a href="API.zh-CN.md">简体中文</a></p>
<p align="center"><a href="../README.md">Server</a> · <a href="INSTALL.md">Installation</a> · <a href="CONFIGURATION.md">Configuration</a></p>

Run the examples from `server/` after installing and starting the service.

<a id="using-the-server"></a>

## 1. Send the Current Frame

The server owns one session and its history/KV cache. Send the **system prompt and current user turn (one frame)** with each request; earlier turns in `messages` are ignored.

Prepare `frame.jpg` in the `server/` directory and run this example after the server is ready. The [training prompt template](../sash/assets/default_prompt.txt) requires two replacements: `<thinking_mode>` is `Adaptive Thinking` for the default mode or `Instant` for `--no-reasoning`; `<instruction>` is your task.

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

## 2. Read the Response

A reply contains an optional thought followed by one action covering **six 33 ms slices**:

```text
<|thought_start|>…<|thought_end|><|action_start|>dx dy wheel<|action_sep|>keys<|action_sep|>…<|action_sep|>keys<|action_end|>
```

`dx dy wheel` is the total mouse movement over the six slices; each slice lists the keys held. `sash.protocol.action_validation.parse_output(reply)` returns `(thought, actions)` or raises `ValueError` for an invalid reply.

## 3. Manage the Session

A changed system prompt, `POST /reset`, or 10 seconds of inactivity by default starts a new session. The idle timeout is configurable. One request runs at a time; a concurrent request receives **HTTP 409**.

### Disable self-generated thinking while keeping SASH

Set `"allow_self_thinking": false` on each chat-completion request. Keep the server in reasoning mode so the 15-episode/120-frame SASH history remains available. This forces action-only generation for the current turn, suppressing both voluntary and periodic forced thinking. It accepts existing thought episodes and can be combined with `external_thought`: the supplied thought is prefilled, followed only by newly generated actions. Without a new hint, omit `external_thought` and continue action generation using the existing history.

Negotiate `/health` fields `self_thinking_control_supported: true` and `self_thinking_control_protocol_version: "self_thinking_control_v1"`. JSON responses and the first SSE content event return `decoder_policy.action_only_effective: true` and `reasoning_tokens_generated: 0`; external-origin acknowledgement remains separate. Omission defaults to `true`, preserving Adaptive Thinking. The value must be a JSON boolean.

This differs from legacy `action_only=true`, which requires clean action-only assistant history, and from `--no-reasoning`, which changes context mode. `--force-thinking-steps -1` only disables scheduled forcing; it does not suppress voluntary thinking. The new request field changes generation policy without replacing or clearing SASH history. Short external thoughts still share the same episode capacity; no extra unbounded history is created.

### External planner instructions without changing the system

In Adaptive Thinking mode, `external_thought_v1` accepts a planner's short
instruction as the **current assistant turn's thought prefix**, immediately after
the current image and before the action continuation. Keep the system prompt
constant, for example with the objective “Follow the latest supplied instruction
and choose actions from the current screen.” Do not rewrite the system for each
instruction. This is an extension using Lumine2's thought–action format, not an
external-planner API specified or evaluated by the paper.

Check `/health` for `external_thought_supported: true` and
`external_thought_protocol_version: "external_thought_v1"` first. Older servers
may ignore unknown fields; clients must check capability and the response's
instruction acknowledgement instead of assuming delivery.

Add this top-level field to the existing current-frame request when issuing a
new instruction (or an intentional reminder):

```json
"external_thought": {"id": "run-42:plan-3", "text": "Move toward the yellow quest marker."}
```

The server prefills `<|thought_start|>instruction<|thought_end|>` in the open
assistant turn and generates only its action continuation. The returned content
contains both the supplied thought and the newly generated action; no historical
actions are invented. The JSON response and the first SSE content event include
`external_thought` with its `id`, `text`, `source: "external_planner"`, and
`protocol_version`. Request logs also identify the source. Supplied thought
tokens count as prompt tokens; completion tokens count generated tokens only.

The completed image–thought–action turn enters the ordinary SASH reasoning
history. Older reasoning episodes remain (up to the configured limit). As with
an internally generated thought, the recent action segment clears at the normal
reasoning boundary and the thinking counter resets; the whole session does not
reset. Later requests may omit the field and continue from retained history.
IDs are correlation labels, not deduplication or ordering guarantees: deliberately
resending a thought creates another reasoning episode. Clients own instruction
versioning, stale-result rejection and deciding when to refresh.

The field requires a current `user` observation, reasoning mode and
`action_only: false` (the default). Invalid combinations return HTTP 400.
`id` is a nonempty string of at most 128 UTF-8 bytes; `text` is nonempty plain
text of at most 512 characters / 2048 UTF-8 bytes, without protocol tokens.
Only `id` and `text` are accepted. Do not put tokens or an assistant reply into
the user image content, and do not submit fabricated history. A missing field
keeps the original inference behavior. Gameplay efficacy still requires live
validation; preserving context alone does not establish instruction-following
or navigation quality.

<details>
<summary><strong>API endpoints and request options</strong></summary>

| Endpoint / field | Meaning |
|---|---|
| `POST /v1/chat/completions` | OpenAI-style chat completion; `stream: true` returns SSE after the entire turn has been validated |
| `max_tokens` / `max_completion_tokens` | Output budget; default 512 |
| `allow_self_thinking` | Boolean, default `true`; `false` generates only actions while preserving existing SASH thought history and accepting external thoughts |
| `action_only` | `true` skips thinking for this request; always on with `--no-reasoning` |
| `external_thought` | `{id,text}` supplies the current thought prefix; requires Adaptive Thinking and no `action_only` |
| `include_reasoning_context` | `true` includes the retained reasoning history in the response; reasoning mode only |
| `POST /reset` | Drop the session |
| `GET /health` | Engine, mode, cache and kernel status |

For the rank serving the HTTP API (`tp_rank`), `/health` and the startup log report `gpu` (name), `gpu_device_index` (process-local CUDA or HIP index), `gpu_uuid`, and `gpu_pci_address` (PCI domain, bus and slot). The UUID and PCI address can be `null` when the runtime does not provide them.

</details>
