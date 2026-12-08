"""Per-step inference worker for the real-time evaluation loop."""

import base64
import copy
from http.client import IncompleteRead
import json
import os
import time

import cv2
import numpy as np
import requests

from lumine2_client.model.action_protocol import empty_action_batch
from lumine2_client.model.client import ModelReplyError


def error_details(exc, phase):
    """Keep transport failures distinct from permanent client/config errors."""
    causes = []
    current = exc
    while current is not None and all(current is not item for item in causes):
        causes.append(current)
        current = current.__cause__ or current.__context__
    for cause in causes:
        response = getattr(cause, "response", None)
        status = getattr(response, "status_code", None)
        if isinstance(status, int):
            body_text = ""
            try:
                body_text = (getattr(response, "text", "") or "").lower()
            except Exception:
                pass
            busy_409 = status == 409 and "slot is busy" in body_text
            return dict(error_type=type(cause).__name__, http_status=status,
                        retryable=status in {408, 429} or busy_409 or 500 <= status < 600)
    cause = causes[-1]
    invalid_request = any(isinstance(item, (
        requests.exceptions.InvalidURL, requests.exceptions.InvalidSchema,
        requests.exceptions.MissingSchema, requests.exceptions.InvalidHeader,
    )) for item in causes)
    # Requests wraps low-level errors (e.g. IncompleteRead) in transport
    # exceptions. Inspect the whole chain, not just its innermost cause.
    retryable = not invalid_request and any(isinstance(item, (
        requests.RequestException, TimeoutError, ConnectionError, json.JSONDecodeError,
        IncompleteRead,
    )) for item in causes)
    if phase == "parse" and isinstance(cause, ValueError):
        retryable = True
    return dict(error_type=type(cause).__name__, retryable=retryable)


def infer_action(model_client, frame, instruction, system_message,
                 observation_index, process_frame, parse_output, *, planner=None, observation_metadata=None):
    """Return an action and its log record; only the caller writes the log."""
    started = time.perf_counter()
    record = {"observation_index": observation_index, "instruction": instruction,
              "processed_frame": None, "raw_output": None,
              "request_started_at_unix": None, "response_received_at_unix": None,
              "inference_started_monotonic": started,
              "inference_started_at_unix": time.time()}
    phase = "preprocess"
    try:
        processed = process_frame(frame)
        record["processed_frame"] = processed
        content = ([{"type": "image_url", "image_url": f"data:image/jpeg;base64,{processed}"}]
                   if processed else [])
        plan = None
        external_thought = None
        if planner is not None:
            if processed:
                planner.observe(processed, observation_index,
                                captured_at=(observation_metadata or {}).get("observation_captured_at_unix"))
            plan = planner.snapshot(observation_index)
            record["planner"] = plan
            if plan is None:
                record.update(inference_status="actor_paused", inference_latency_ms=0,
                              thought="", action_string=[], reasoning_emitted=False,
                              inference_finished_monotonic=time.perf_counter(), inference_finished_at_unix=time.time())
                return "", [], record
            from lumine2_client.planner.learning import GOAL_MARKER, FOLLOW_INSTRUCTIONS
            if planner.config.actor_instruction_mode=='thought_prefix':
                system_message = {**system_message, 'content':system_message['content'].replace(GOAL_MARKER, FOLLOW_INSTRUCTIONS)}
                if plan['inject']:
                    external_thought = {'id':f"{plan['run_id']}:{plan['plan_version']}:{observation_index}",
                                        'text':plan['text']}
                    record['external_thought_sent'] = dict(external_thought)
            elif planner.config.actor_instruction_mode=='system_goal':
                base = system_message['content']
                if GOAL_MARKER not in base:
                    raise ValueError('Planner system prompt is missing its goal marker')
                system_message = {**system_message, 'content': base.replace(GOAL_MARKER, plan['text'] or FOLLOW_INSTRUCTIONS)}
            else:
                system_message = {**system_message, 'content': system_message['content'].replace(
                    GOAL_MARKER, '执行最新有效的外部短计划；新计划取代旧计划。')}
            record['system_message'] = copy.deepcopy(system_message)
            record['actor_instruction_mode'] = planner.config.actor_instruction_mode
            if plan["inject"] and planner.config.actor_instruction_mode=='user_plan':
                content.insert(0, {"type": "text", "text":
                    f"当前有效计划 v{plan['plan_version']}（替代此前计划）：{plan['text']}"})
        phase = "request"
        record.update(request_started_at_unix=time.time(),
                      request_started_monotonic=time.perf_counter())
        try:
            options = {'observation_index': observation_index}
            if external_thought is not None: options['external_thought'] = external_thought
            output = model_client.complete([system_message, {"role": "user", "content": content}], **options)
            if planner is not None:
                planner.actor_reply()
                # complete() has verified the native receipt. Hint delivery
                # is independent of whether the generated action parses.
                if plan['inject']: planner.injected(plan, observation_index)
        finally:
            # Stamp in the worker, before history parsing or coordinator waits.
            record.update(response_received_at_unix=time.time(),
                          response_received_monotonic=time.perf_counter())
            transport_timing = getattr(model_client, "last_request_timing", None)
            if isinstance(transport_timing, dict):
                record["transport_timing"] = copy.deepcopy(transport_timing)
                for key in ("request_started_at_unix", "response_received_at_unix",
                            "request_started_monotonic", "response_received_monotonic"):
                    value = transport_timing.get(key)
                    if isinstance(value, (int, float)) and not isinstance(value, bool):
                        record[key] = value
        record["raw_output"] = output
        phase = "history"
        try:
            record["mode"] = getattr(model_client, "mode", None)
            record['external_thought_receipt'] = getattr(model_client, 'last_external_thought', None)
            record['decoder_policy'] = getattr(model_client, 'last_decoder_policy', None)
            context = getattr(model_client, "last_reasoning_context", None)
            if isinstance(context, dict):
                record["system_message"] = copy.deepcopy(system_message)
                record["reasoning_context"] = {key: value for key, value in context.items() if key != "history"}
                record["reasoning_history"] = [_history_result(pair, parse_output) for pair in context["history"]]
        except Exception:
            record['history_recording_failed'] = True
        phase = "parse"
        thought, action = parse_output(output)
        if planner is not None:
            if thought and (planner.config.actor_mode=='instant' or
                            planner.config.actor_mode=='external' and external_thought is None):
                raise ValueError("Action-only actor returned reasoning")
            if not planner.current(plan):
                action = []
                record["planner_result_discarded"] = True
            elif thought and external_thought is None:
                receive_thought = getattr(planner,'observe_thought',None)
                if receive_thought is not None:
                    receive_thought(thought,observation_index,
                                    captured_at=(observation_metadata or {}).get('observation_captured_at_unix'),
                                    emitted_at=record['response_received_at_unix'],source='actor',
                                    guidance_version=plan.get('plan_version'))
    except Exception as exc:
        if isinstance(exc, ModelReplyError):
            phase = 'parse'
        if planner is not None and phase=='request':
            planner.fault('actor_connection_failed', {'error_type': type(exc).__name__, 'origin':'inference_request'})
        thought, action = "", empty_action_batch()
        record.update(error=str(exc), error_phase=phase, fallback="empty_action",
                      **error_details(exc, phase))
    finished = time.perf_counter()
    record.update(inference_finished_monotonic=finished,
                  inference_finished_at_unix=time.time())
    latency_start = record.get("request_started_monotonic", started)
    latency_end = record.get("response_received_monotonic", finished)
    raw_output = record["raw_output"]
    # A tagged thought can be empty after parsing but still took a reasoning turn.
    emitted = bool(thought) or (isinstance(raw_output, str)
                               and "<|thought_start|>" in raw_output.partition("<|action_start|>")[0])
    record['reasoning_source'] = 'external_planner' if external_thought else 'actor' if emitted else None
    record.update(thought=thought, action_string=action,
                  inference_status="error" if "error" in record else "completed",
                  inference_latency_ms=(latency_end - latency_start) * 1000,
                  reasoning_emitted=emitted,
                  reasoning_received_at_unix=record["response_received_at_unix"] if emitted else None)
    return thought, action, record


from lumine2_client.model.frame_size import MAX_FRAME_HEIGHT, MAX_FRAME_WIDTH, parse_frame_size

_TARGET_FRAME_SIZE = (1280, 720)


def set_target_frame_size(spec):
    global _TARGET_FRAME_SIZE
    _TARGET_FRAME_SIZE = parse_frame_size(spec)
    return _TARGET_FRAME_SIZE


if os.environ.get("LUMINE_FRAME_SIZE"):
    _TARGET_FRAME_SIZE = parse_frame_size(os.environ["LUMINE_FRAME_SIZE"])


def process_frame(frame):
    if frame is None:
        return None
    if not isinstance(frame, np.ndarray) or frame.dtype != np.uint8:
        frame = np.asarray(np.clip(frame, 0, 255), dtype=np.uint8)
    h, w = frame.shape[:2]
    max_w, max_h = _TARGET_FRAME_SIZE if _TARGET_FRAME_SIZE is not None else (MAX_FRAME_WIDTH, MAX_FRAME_HEIGHT)
    # Downscale larger captures to fit within the target budget, but never
    # upscale smaller cropped windows so smaller windows run faster automatically.
    scale = min(1.0, max_w / max(w, 1), max_h / max(h, 1))
    if scale < 1.0:
        tw = max(32, int(round(w * scale)))
        th = max(32, int(round(h * scale)))
        resized = cv2.resize(frame, (tw, th), interpolation=cv2.INTER_LINEAR)
    else:
        resized = frame
    ok, encoded = cv2.imencode(".jpg", resized)
    if not ok:
        raise RuntimeError("Failed to JPEG-encode captured frame")
    return base64.b64encode(encoded).decode("utf-8")


def cancelled_record(model_client, observation_index, metadata, *, cancelled):
    """Log an interrupted request without borrowing timing from an older request."""
    record = dict(metadata)
    transport = getattr(model_client, "last_request_timing", None)
    queued_at = metadata.get("request_queued_at_unix")
    if (not cancelled and isinstance(transport, dict)
            and queued_at is not None
            and transport.get("request_started_at_unix", float("-inf"))
            >= queued_at):
        record.update(transport)
    record.update(observation_index=observation_index, action_status="cancelled",
                  inference_status="cancelled", processed_frame=None, raw_output=None,
                  thought="", action_string=[], reasoning_emitted=False,
                  reasoning_received_at_unix=None, inference_finished_at_unix=time.time(),
                  error="Stopped before an inference result was collected")
    return record


def _history_result(pair, parse_output):
    """Reference local images while retaining the server's actual prior reply."""
    user, assistant = pair
    content = user["content"]
    user_text = "\n".join(part.get("text", "") for part in content if part.get("type") == "text")
    raw_output = assistant["content"]
    try:
        thought, action = parse_output(raw_output)
    except Exception:
        thought, action = "", raw_output
    record = {"observation_index": user.get("observation_index"),
              "user_text": user_text, "raw_output": raw_output,
              "thought": thought, "action_string": action}
    if user.get('_external_thought'):
        record['external_thought'] = dict(user['_external_thought'])
    if not isinstance(user.get("observation_index"), int):
        image = next((part["image_url"] for part in content if part.get("type") == "image_url"), None)
        if image is None:
            return record
        image = image["url"] if isinstance(image, dict) else image
        record["processed_frame"] = image.split(",", 1)[1] if image.startswith("data:") else image
    return record
