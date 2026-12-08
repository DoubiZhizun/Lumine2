# Continuous visual decision layer

## OCR-first global decisions (2026-12-08)

The current example selects `observation_mode=ocr`, stateful/Schema v9, native low reasoning and 4096 output tokens, with the existing four-second minimum planner interval. The original workspace/v7 mode described below remains available. The one-second sampler feeds an independent latest-frame OCR worker. Normal planner calls contain OCR text, native actor reports and maintained cognition, with no image.

V7 adds the required boolean `request_image`. True requests one latest image on the next call; that attempt consumes the request even if the reply is rejected. A later valid decision may request another image. OCR, images and actor reports use distinct `ocr:`, `image:` and `thought:` evidence ids. Invalid replies cannot publish cognition or guidance.

The worker keeps one pending frame, replaces old pending work, and never blocks the actor. Defaults are a two-second OCR read timeout, six-second evidence age and four recent snapshots. Text is grouped by physical screen position; grouping does not certify task categories. Full provenance stays local while repeated metadata is removed from model input. OCR failures report missing evidence rather than game outcomes.

For the development connection, start the isolated CPU service with `server/start_ocr.py`, then run `python3 client/scripts/ocr_tunnel.py start` on the host. The existing `/control` mount shares a group-readable Unix socket; SSH keys stay on the host. Stop the tunnel after stopping the client. No LAN listener or host daemon is added. Visual v6 and stateful/low remain available for rollback without overwriting cognition or user messages. The server now counts only native thoughts when resetting its forced-thinking interval; external SASH episodes remain intact.

## Experimental interruptible workpad (2026-12-08)

The previous visual example selects `decision_mode=workspace` (Schema v6), reasoning `none`, 2560 total output tokens, a 4-second minimum start interval, a 15-second request deadline, a 17-second source-frame result age and a 30-second startup window. Stateful/v5 with low reasoning remains available for rollback. Each step is a new request conditioned on the latest complete checkpoint; it does not resume hidden model state.

V6 adds nullable `workspace` to the six v5 fields. A non-null object fully replaces `question` and `next_check` (80 characters each), evidence summaries, hypotheses and contradictions (two 80-character entries each). Null keeps the old note; empty strings and arrays clear its content. Notes remain fallible model claims. The harness does not certify game outcomes.

Only the latest workpad is carried. `workpad_v1` stores its sequence, time, source round and goal fingerprint, and is saved atomically with `cognition_v5` within the functional database. `visual_history_v6` is separate. Invalid, incomplete or superseded outputs never publish checkpoints or hints, or consume unread inputs. Existing best-effort disk mirroring and `state_persistent` semantics remain.

Frames and native actor thoughts queue for the next step. New user messages, constraints and manual pause/resume can preempt the current planner request; duplicate message ids do not cancel again. An established SSE socket is shut down to unblock its reader; connection and header stages remain timeout bounded. Local cancellation does not guarantee upstream compute or billing cancellation. A changed goal clears the workpad, and restart does not resume checkpoints for another goal. Request preemption leaves the actor running; genuine transport faults retain the existing shared exit behavior. Only `instruction` is injected into the actor.

The web view shows the unfinished question, evidence summaries, hypotheses, contradictions and next check. Trained actor behavior, fixed system/SASH and existing manual intent controls remain. Resumable text state does not establish parity with native thinking; measure quality, latency and tokens separately.

## Stateful decisions with adaptive actor (2026-12-08)

The previous example used `decision_mode=stateful` (Schema v5), `actor_mode=adaptive`, a 4-second minimum start interval, DeepSeek `reasoning.effort=low`, 4096 total output tokens (reasoning plus final JSON) and at most two images. These settings remain supported, as does `interval_seconds=2`; missed ticks are never queued. Old configurations default to `visual`/v4 below for rollback.

The previous low example uses a 30-second request deadline, a 32-second source-frame result age and a 45-second startup window. A slow request naturally lengthens the cycle without blocking the actor. Low effort is a soft reasoning-intensity choice; the4096-token provider cap is shared with final JSON,with no separate hard reasoning allocation or guaranteed JSON reserve. Incomplete output never commits. A compute deadline reached during a live SSE stream is recoverable; genuine HTTP/connection/stream failures retain shared-fault exit. Legacy configurations remain supported.

Lumine2 resumes native sparse thinking. Its system keeps the initial user goal and remains fixed across hints. The existing external_thought_v1 protocol still supplies a complete thought on hint-delivery turns, which therefore generate actions only; other turns may think autonomously. No server changes, tool loop, actor scheduling or new control authority are introduced.

V5 has six bounded fields: state_delta, nullable state, beliefs, nullable instruction, nullable say and memory. A non-null state completely replaces the model's situation (120 chars), focus (80), plan (four 80-char entries) and unknowns (four 80-char entries). Up to three belief updates and one memory update carry stable ids, text (120 chars), status observed/tentative/retracted and up to three evidence references. Same-id updates replace or retract notes; retracted memories are excluded from retrieval. Limits are 24 beliefs including tombstones and 1000 memory notes including tombstones. Labels remain model claims; the harness only validates syntax and reference existence, never game success.

Native actor thoughts are received asynchronously with timestamps, frame ids, guidance versions and explicit source. Planner-authored prefills are excluded. The buffer holds 64 items, each request includes up to six new items (1000 chars each, marked when truncated), and only an accepted reply advances its delivery cursor. In-flight arrivals remain for the next request. One recent observation history replaces duplicate lists. No raw actions or input receipts enter decisions. V5 validates zero reasoning tokens in none mode, permits separate reasoning output in low mode and retains tool_choice=none. Only final JSON updates cognition or guides the actor; planner reasoning is never forwarded as actor thought.

Current cognition uses a separate cognition_v5 state key and visual_history_v5, preserving v4 data without treating old notes as current v5 facts. Bounded events record before/after note changes. Evidence identifiers and provenance remain available, but source images still follow existing count/space retention and are not promised forever. Invalid or obsolete-intent replies cannot publish cognition or guidance. Native game-strategy mistakes do not stop the actor.

Hints use the player's own perspective, e.g. “I have not confirmed whether I have the soup; check the inventory first”, within the existing 32-character/128-byte bound. Logs retain external_planner attribution even when phrased in the first person. The authenticated web view shows current understanding, plan, unknowns and beliefs.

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


## OCR with native low thinking (Schema v9)

`observation_mode=ocr`, `decision_mode=stateful`, `reasoning_effort=low` uses seven output fields: state_delta, state, beliefs, instruction, say, memory, request_image. It does not load/send/update the explicit workpad; the old workpad_v1 stays archived for rollback. Native reasoning is not replayed into subsequent inputs. Keep 4s minimum single-flight requests, with 4096 shared reasoning/final tokens, 30s request / 32s result-age / 45s startup limits. Actor operation remains independent. Request-scoped user-message preemption and next-call one-image requests remain available without a workpad.

OCR continues during inference, but the next request contains at most four distinct results from the most recent six seconds, subject to the 18000-byte context budget. Identical results can merge. This is a recent window, not an all-unseen-events inbox; a long reasoning request can miss transient events earlier in the wait. This trial preserves that policy.

V9 keeps the same seven fields and cognition storage. The planner supplies persistent subgoals, prerequisites and resource constraints, or explains a specific text/situation misunderstanding reported in native actor thoughts. It leaves turning, climbing, combat timing and local routes to the actor even when an image is supplied. A suggestion that could become harmful after ten seconds is unsuitable. Normal local attempts, distance changes and single failures do not themselves trigger intervention. Old local-action notes are historical suggestions, not route evidence. Guidance is normally null; solved questions are not repeatedly explained.

Only this OCR/stateful mode expands instruction to 96 characters/384 UTF-8 bytes so a clarification can include its basis; visual v5 and OCR/workpad v7 retain 32/128. The fixed actor role interprets injected text as goals or clarifications, chooses local methods from live images, and may briefly report concrete semantic confusion with its observed basis. It does not require thoughts every frame or wait for an answer. First-person wording retains external-planner attribution. These are prompt-level semantic constraints; the schema enforces shape and length, not gameplay correctness. The model may still misunderstand evidence.
