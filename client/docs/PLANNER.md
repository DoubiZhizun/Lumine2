# Continuous visual decision layer

Schema v4 (2026-12-06): DeepSeek continuously decides from visuals, user input and its own notes. The harness assembles bounded context, validates wire format, delivers hints and records evidence. See [acceptance](../../deploy/qemu/ACCEPTANCE.md) for actual deployment and limits.

## Decisions

Normal cadence remains4 seconds, reasoning.effort=none and1536 total output tokens. One request is in flight; slow requests do not queue missed ticks. User messages may advance the next start; malformed output uses the existing bounded retry backoff. Sample images each second, sending up to3 timestamped frames:latest,comparison and optional older visual evidence.

Input includes verbatim user goal/constraints/messages,last instruction,model-authored visual history and retrieved notes. It excludes actor action/key/mouse receipts,capability profiles and automatically attributed outcomes. Keep8 recent rounds/30s,12 older notes and up to8 retrieved memories from1000; dynamic text is capped at18000 UTF-8 bytes, excluding fixed rules/Schema/images. Prune old notes before pinned user intent. Bytes are not tokens.

Exactly four output fields:

| Field | Meaning and bound |
|---|---|
| state_delta | Up to2 model-authored observations/judgments,120 characters each;[] when empty |
| instruction | Optional new hint,32 characters/128 UTF-8 bytes;null means no update |
| say | Optional public statement,60 characters;normally null |
| memory | Up to1 model-authored note,120 characters,with type and observed/tentative provenance |

No decision/assessment/contract,skill,success condition,phase or verification deadline is required. DeepSeek decides progress and when to change goals. The harness does not judge strategies or hold new instructions for an evaluation window. A null update keeps the ordinary cadence and does not pause the actor; identical hints are deduplicated.

Restore only model-authored text and timestamp/frame evidence from legacy episodes_v3 into independent visual_history_v4. Preserve the old data. Automatic learning_v1 remains diagnostic-only and is no longer updated or sent to DeepSeek. Raw actor/input receipts stay in diagnostic logs. /v1/learning identifies old data as legacy and used_for_decisions=false.

## Authority and real-time execution

The provider has no tools. Its allowed outputs are short hints,notes and optional speech;it cannot directly send input,pause/schedule the actor,reset context or restart services. Its JSON has no runtime control fields. Only authenticated operator controls pause/resume. Actual connection/thread/capture/input failures retain shared container shutdown;model-format/strategy mistakes do not stop the run.

Default actor_mode=external and actor_instruction_mode=thought_prefix keep the system prompt fixed. Each actor request sends allow_self_thinking=false while retaining SASH. Require external_thought_v1 and self_thinking_control_v1 and verify zero-generated-reasoning decoder receipts. Received hints join the current available image/thought/real-action episode,sharing15 episodes,120 recent frames and128K capacity. With no hint,omit the field entirely:no placeholder or replay. Never wait for DeepSeek transport or cancel in-flight actor work for a new hint.

Legacy plan_version fields are delivery/log correlation IDs,not tasks. No instruction TTL,verification window or missing-plan replan timer is enforced. Old plan_ttl_seconds,min_plan_evaluation_seconds,replan_after_seconds settings load but are ignored;pause_max_interval_seconds migrates to retry_max_interval_seconds for malformed-output retries only.

## Recording and operation

Use existing requests and separate planner/HTTP/evidence threads. Full ordered input/images,responses,usage,validation and message/round membership remain best-effort evidence. Actor native PPM and action logs stay intact. Credentials/headers are never logged. Bounded queues and IO errors silently degrade diagnostics without gating control;functional intent/notes/inbox use a separate in-memory mirror and small DB. See [logging](LOGGING.md).

Retain the existing3000 planner rounds/24h events/4GiB planning images/512MiB diagnostic DB policy and3000 global native actor PPM screenshots. No weight training,independent truth certification or gameplay-quality claim.

Enable explicitly with --planner-config and stable --planner-scope. Supply credentials through a private env file;see [example](../planner.example.json) and [overlay](../compose.planner.yaml). Existing start-planner entry,manual --target-ready check and authenticated HTTP/SSE controls remain. No VM/GPU management or automatic restart. Restart uses new screenshots and autonomous actor execution while waiting asynchronously for fresh hints;never restore old actions. Rollback stops the current controller first,preserves intent/logs and selects the backed-up image/config. Actual host addresses,evidence and rollback indexes belong to the host runbook.
