"""Real-time evaluation: send a fresh frame once the reply and action are complete."""

from collections import deque
from dataclasses import dataclass
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import time
import sys

from lumine2_client.step_log import StepLogger
from lumine2_client.cli import run_evaluation
from lumine2_client.runtime_log import emit, exception_details


RETRY_BACKOFF_SECONDS = 0.25
MAX_RETRY_BACKOFF_SECONDS = 2.0
INVALID_ACTION_RESET_THRESHOLD = 5
INPUT_HANDOFF_GRACE_SECONDS = 0.100


@dataclass
class RetryBackoff:
    delay: float = 0.0
    deadline: float = 0.0

    def defer(self):
        self.delay = min(max(RETRY_BACKOFF_SECONDS, self.delay * 2), MAX_RETRY_BACKOFF_SECONDS)
        self.deadline = time.perf_counter() + self.delay
        return self.delay

    def reset(self):
        self.delay = self.deadline = 0.0

    def remaining(self):
        return max(0.0, self.deadline - time.perf_counter())


def _execute_batch(game, action, timing, release_keys, next_response=None, control_guard=None, *, continuity=None,
                   next_requested_at=0.0, predicted_latency=0.0):
    from lumine2_client.planner.learning import new_receipt
    game.batch_receipt = timing["input_receipt"] = new_receipt()

    def successor_ready():
        game._check_realtime_input()
        # While the next batch is still being inferred, release_keys (movement,
        # from config.json) stop at the boundary. Other held inputs may bridge a
        # short inference delay, without replaying mouse movement or actions.
        if next_response is not None and not next_response.done():
            game._release_keys(game.active_keys & release_keys)
            if game.active_keys:
                started = time.perf_counter()
                deadline = started + INPUT_HANDOFF_GRACE_SECONDS
                try:
                    while not next_response.done():
                        game._check_realtime_input()
                        remaining = deadline - time.perf_counter()
                        if remaining <= 0:
                            return False
                        wait((next_response,), timeout=min(0.005, remaining))
                    game._check_realtime_input()
                finally:
                    timing["action_input_grace_ms"] = (time.perf_counter() - started) * 1000
        # Inspect the immutable inference result at the action boundary. A
        # merely submitted request (or a failed/empty reply) cannot hold keys.
        if next_response is None or not next_response.done() or next_response.cancelled():
            return False
        if next_response.exception() is not None:
            return False
        _, next_action, record = next_response.result()
        return bool(next_action) and "error" not in record and not game.stop_event.is_set()

    batch_finished_at = None

    def batch_completed():
        nonlocal batch_finished_at
        batch_finished_at = time.monotonic()
        finished = time.perf_counter()
        duration_ms = (finished - timing["action_started_monotonic"]) * 1000
        timing.update(action_slices_finished_at_unix=time.time(), action_slices_finished_monotonic=finished,
                      action_slices_duration_ms=duration_ms,
                      action_overrun_ms=max(0.0, duration_ms - timing["action_target_duration_ms"]))

    handoff = successor_ready
    on_slice = None
    if continuity is not None:
        focus = game.continuity_focus()
        observation = game.continuity_observation(continuity.settings.visual_feedback)
        trace = {"model_frames": action, "executed_frames": [], "extension": None,
                 "predicted_latency_ms": predicted_latency * 1000,
                 "next_request_monotonic": next_requested_at if next_response is not None else None,
                 "observation_monotonic": observation.captured_at if observation is not None else None,
                 "reason": "action_interrupted"}
        timing["action_continuity"] = trace
        on_slice = trace["executed_frames"].append

        def adaptive_handoff():
            return continuity.handoff(game, action, next_response, next_requested_at, predicted_latency,
                                      focus, observation, trace, batch_finished_at=batch_finished_at)

        handoff = adaptive_handoff

    timing.update(action_started_at_unix=time.time(), action_started_monotonic=time.perf_counter(),
                  action_target_duration_ms=len(action) * game.action_duration * 1000)
    game._log_observation_index = timing.get('observation_index')
    game._log_slice_index = 0
    previous_guard = getattr(game, 'control_guard', None)
    game.control_guard = control_guard
    try:
        try:
            if control_guard is not None:
                control_guard()
            game.step(action, keep_inputs=handoff, on_slice=on_slice, on_batch_complete=batch_completed)
        except Exception as exc:
            from lumine2_client.planner.protocol import PlanUnavailable
            if not isinstance(exc, PlanUnavailable):
                raise
            game._execute_no_op_action()
            timing['control_interrupted'] = True
    finally:
        game.batch_receipt = None
        game.control_guard = previous_guard
        timing.update(action_finished_at_unix=time.time(), action_finished_monotonic=time.perf_counter())


def run_loop(game, model_client, args, fout, *, system_prompt):
    from lumine2_client.env.action_continuity import ActionContinuity, ContinuitySettings, LatencyEstimate
    from lumine2_client.env.mouse_guard import UserMouseGuard
    from lumine2_client.model.action_protocol import parse_output
    from lumine2_client.model.inference import infer_action, error_details, process_frame, cancelled_record

    instruction = args.instruction
    diagnostics = getattr(args, 'runtime_log', None)
    planner = getattr(args, 'planner', None)
    settings = getattr(args, "action_continuity", ContinuitySettings())
    continuity = ActionContinuity(settings, args.action_profile) if settings.mode == "adaptive" else None
    latency = LatencyEstimate() if continuity is not None else None
    requested_at = 0.0
    mouse_guard = UserMouseGuard(pause_seconds=max(0.0, float(getattr(args, "user_mouse_pause_ms", 0)) / 1000))
    mouse_paused = False

    inference_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="general-game-inference")
    action_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="general-game-action")
    logger = StepLogger(fout, record_frames=args.record_frames if diagnostics is not None else (args.backend == "windows" or args.record_frames),
                        recorder=diagnostics)
    pending = executing = queued = None
    active_record = None
    active_timing = {}
    records = deque()
    observations = {}
    requests = 0
    pending_started = None
    invalid_actions = 0
    recovery_record = None
    retry = RetryBackoff()
    started = time.perf_counter()

    def flush_records():
        # Preserve observation order for history/video readers, including an
        # inference error received before the preceding action finishes.
        while records and records[0]["action_status"] not in {"queued", "executing"}:
            if records[0].get("context_recovery_status") in {"pending", "retrying"}:
                break
            record = records[0]
            if diagnostics is not None:
                record['session_id'] = diagnostics.session_id
            action_index = (record["observation_index"]
                            if "action_started_elapsed_ms" in record else None)
            logger.submit(record, record["observation_index"] + 1, action_index)
            records.popleft()

    def capture_observation(index):
        game._check_stop()
        emit(diagnostics, 'observation_started', observation_index=index)
        obs, metadata = game.observe()
        if diagnostics is not None:
            try:
                native = game.native_screenshot() if hasattr(game, 'native_screenshot') else None
                metadata['screenshot_path'] = diagnostics.frame(obs, observation_index=index, native=native)
            except Exception:
                metadata['screenshot_path'] = None
        observations[index].update(metadata, request_queued_at_unix=time.time(), instruction=instruction)
        emit(diagnostics, 'observation_ready', observation_index=index, **metadata)
        return obs

    def infer_current(obs, index):
        emit(diagnostics, 'inference_started', observation_index=index)
        options = ({'planner': planner, 'observation_metadata': observations[index]} if planner is not None else {})
        return infer_action(model_client, obs, instruction,
                            {"role": "system", "content": system_prompt},
                            index, process_frame, parse_output, **options)

    def submit_observation():
        nonlocal requests, pending_started, requested_at
        pending_started = time.monotonic()
        # Establish identity BEFORE capture can fail (also on native Windows).
        observations[requests] = dict(observation_started_at_unix=time.time(), instruction=instruction)
        # Match the original Windows barrier for every backend: the next
        # observation is fully selected before the returned action can start.
        # QMP transport latency remains capture cost; do not hide it by racing
        # new input against the screenshot or shortening the action slices.
        obs = capture_observation(requests)
        requested_at = time.monotonic()
        future = inference_executor.submit(infer_current, obs, requests)
        requests += 1
        return future

    def collect_action():
        try:
            executing.result()
        except BaseException as exc:
            active_record.update(action_status="interrupted",
                                 action_error=f"{type(exc).__name__}: {exc}")
            if planner is not None:
                receipt = dict(active_timing.get('input_receipt') or {})
                receipt['input_error'] = not isinstance(exc, KeyboardInterrupt)
                planner.execution(active_record.get('planner'), active_record['observation_index'], 'interrupted', receipt=receipt)
            raise
        finally:
            active_record.update(active_timing)
            if "action_started_monotonic" in active_timing:
                active_record["action_started_elapsed_ms"] = (active_timing["action_started_monotonic"] - started) * 1000
            if "action_slices_finished_monotonic" in active_timing:
                active_record["action_slices_finished_elapsed_ms"] = (active_timing["action_slices_finished_monotonic"] - started) * 1000
            if "action_finished_monotonic" in active_timing:
                active_record["action_finished_elapsed_ms"] = (active_timing["action_finished_monotonic"] - started) * 1000
            emit(diagnostics, 'action_finished',
                 status='interrupted' if active_record['action_status'] == 'interrupted' or active_timing.get('control_interrupted') else 'executed', **active_timing)
        active_record.update(action_status="interrupted" if active_timing.get('control_interrupted') else "executed",
                             action_completed_at_unix=active_timing["action_finished_at_unix"],
                             action_completed_elapsed_ms=active_record["action_finished_elapsed_ms"])
        if planner is not None:
            planner.execution(active_record.get('planner'), active_record['observation_index'], active_record['action_status'],
                              started_at=active_timing.get('action_started_at_unix'), receipt=active_timing.get('input_receipt'))

    def collect_response(future):
        thought, action, record = future.result()
        if latency is not None:
            latency.observe(record.get("inference_latency_ms", 0.0) / 1000,
                            reasoning_emitted=record.get("reasoning_emitted", False))
        received_at = record.get("response_received_monotonic")
        if received_at is None:
            received_at = record["inference_finished_monotonic"]
        record.update(observations.pop(record["observation_index"], {}))
        record.update(
            response_elapsed_ms=(received_at - started) * 1000,
            action_status="inference_error" if "error" in record else "empty_action",
        )
        emit(diagnostics, 'inference_finished', observation_index=record['observation_index'],
             status=record.get('inference_status'), error_phase=record.get('error_phase'),
             inference_latency_ms=record.get('inference_latency_ms'))
        records.append(record)
        return thought, action, record

    try:
        mouse_guard.__enter__()
        model_client.reset()
        game.reset()
        pending = submit_observation()
        while True:
            game._check_stop()
            logger.check()
            if planner is not None:
                planner.check()
                if pending is not None and not pending.done() and time.monotonic()-pending_started>planner.config.actor_stall_timeout_seconds:
                    planner.fault('actor_worker_stalled')
                    planner.check()
            if diagnostics is not None:
                diagnostics.check()
            if mouse_guard.is_paused():
                if not mouse_paused:
                    print("Physical mouse takeover: releasing inputs and waiting for idle.", flush=True)
                    mouse_paused = True
                if executing is not None:
                    wait((executing,), timeout=0.02)
                    if executing.done():
                        collect_action()
                        executing = None
                        active_record = None
                if executing is None:
                    game._execute_no_op_action()
                if queued is not None:
                    queued[1]["action_status"] = "mouse_takeover_discarded"
                    queued = None
                if pending is not None and pending.done():
                    _, _, paused_record = collect_response(pending)
                    paused_record["action_status"] = "mouse_takeover_discarded"
                    pending = None
                flush_records()
                game._wait(0.02)
                continue
            if mouse_paused:
                # Any response sampled before takeover must finish and be discarded
                # before a new observation can become executable.
                if pending is not None:
                    if not pending.done():
                        game._wait(0.02)
                        continue
                    _, _, paused_record = collect_response(pending)
                    paused_record["action_status"] = "mouse_takeover_discarded"
                    pending = None
                mouse_paused = False
                print("Physical mouse idle: resuming with a fresh observation.", flush=True)

            if executing is not None and executing.done():
                collect_action()
                executing = None
                active_record = None

            if pending is not None and pending.done():
                _, action, record = collect_response(pending)
                pending = None
                # A failed request must not insert a timed six-frame empty action.
                if "error" not in record and action:
                    invalid_actions = 0
                    retry.reset()
                    record["action_status"] = "queued"
                    queued = (action, record)
                elif record.get('inference_status') == 'actor_paused' or record.get('planner_result_discarded'):
                    # Continue sampling while paused, without model calls,
                    # invalid-action recovery, input or a tight capture loop.
                    invalid_actions = 0
                    retry.deadline = time.perf_counter() + 0.2
                    record['action_status'] = 'planner_paused'
                else:
                    invalid_output = ("error" not in record or
                                      (record.get("error_phase") == "parse"
                                       and record.get("retryable", False)))
                    # Retry recoverable failures until stopped or the request
                    # limit is reached; permanent errors still fail fast.
                    if not record.get("retryable", True):
                        raise RuntimeError(f"Inference stopped for a non-retryable error: "
                                           f"{record.get('error', 'Model returned no action frames')}")
                    if invalid_output:
                        invalid_actions += 1
                        record["consecutive_invalid_actions"] = invalid_actions
                        if invalid_actions >= INVALID_ACTION_RESET_THRESHOLD:
                            recovery_record = record
                            record.update(context_recovery_status="pending",
                                          context_recovery_attempts=[])
                    record["retry_delay_seconds"] = retry.defer()
                    failure_kind = "invalid model action" if invalid_output else "inference request failed"
                    print(f"Observation {record['observation_index']}: {failure_kind}; "
                          f"discarding and retrying in {retry.delay:g}s: "
                          f"{record.get('error', 'Model returned no action frames')}", flush=True)

            if pending is None and executing is None:
                # An early reply waits for the current batch to finish. A late
                # reply ends the idle wait immediately. Queue the next
                # observation synchronously before dispatching the returned
                # action, as in the original Windows pipeline. Only inference
                # and the action batch overlap after that boundary.
                if (args.max_steps == 0 or requests < args.max_steps) and retry.remaining() == 0:
                    if recovery_record is not None:
                        # Both workers are idle; no request or action can race
                        # the server reset. Capture a new frame only afterwards.
                        game._execute_no_op_action()
                        attempt = {"started_at_unix": time.time()}
                        recovery_record["context_recovery_attempts"].append(attempt)
                        print("Repeated invalid actions; clearing model history and KV cache.", flush=True)
                        try:
                            model_client.reset_context()
                            if planner is not None: planner.reset_injection()
                        except Exception as exc:
                            details = error_details(exc, "request")
                            attempt.update(error=str(exc), **details)
                            recovery_record["context_recovery_status"] = (
                                "retrying" if details["retryable"] else "failed")
                            if not details["retryable"]:
                                raise
                            retry.defer()
                            print(f"Model context reset failed; retrying in {retry.delay:g}s: {exc}", flush=True)
                        else:
                            recovery_record["context_recovery_status"] = "completed"
                            recovery_record = None
                            invalid_actions = 0
                            instruction = args.instruction
                            retry.reset()
                            print("Model context reset; capturing a new frame and continuing.", flush=True)
                        finally:
                            attempt["finished_at_unix"] = time.time()
                    if recovery_record is None:
                        pending = submit_observation()

            if executing is None and queued is not None:
                action, active_record = queued
                queued = None
                if planner is not None and not planner.current(active_record.get('planner')):
                    active_record['action_status'] = 'planner_discarded'
                    active_record = None
                    flush_records()
                    continue
                game._check_stop()
                active_timing = {'observation_index': active_record['observation_index']}
                def control_guard(snapshot=active_record.get('planner')):
                    if mouse_guard.is_paused():
                        from lumine2_client.planner.protocol import PlanUnavailable
                        raise PlanUnavailable('Physical mouse takeover')
                    if planner is not None:
                        planner.guard(snapshot)
                handoff = {} if latency is None else dict(continuity=continuity, next_requested_at=requested_at,
                                                         predicted_latency=latency.seconds)
                executing = action_executor.submit(
                    _execute_batch, game, action, active_timing,
                    args.handoff_release_keys, pending, control_guard, **handoff)
                active_record["action_status"] = "executing"
                emit(diagnostics, 'action_started', observation_index=active_record['observation_index'])

            flush_records()
            futures = [future for future in (pending, executing) if future is not None]
            if futures:
                # Future completion wakes this immediately; the timeout only
                # bounds stop checks while both workers are still busy.
                wait(futures, timeout=0.02, return_when=FIRST_COMPLETED)
            elif args.max_steps and requests >= args.max_steps:
                break
            else:
                # Only consecutive inference failures take this backoff path.
                # A normal late response still hands off immediately.
                game._wait(min(0.02, retry.remaining()))
    except BaseException as exc:
        if planner is not None and not isinstance(exc, KeyboardInterrupt):
            try: planner.fault('actor_runtime_failed', {'error_type': type(exc).__name__})
            except Exception: pass  # Preserve actor failure and input cleanup.
        snapshot = None
        if diagnostics is not None and hasattr(game, 'diagnostic_snapshot'):
            try:
                snapshot = game.diagnostic_snapshot()
            except BaseException as snapshot_error:
                snapshot = dict(snapshot_error=exception_details(snapshot_error))
        emit(diagnostics, 'loop_stopped' if isinstance(exc, KeyboardInterrupt) else 'loop_failed',
             error=exception_details(exc), requests=requests,
             snapshot=snapshot)
        raise
    finally:
        primary_error = sys.exc_info()[1]
        cleanup_errors = []

        def cleanup(phase, function):
            emit(diagnostics, 'cleanup_started', phase=phase)
            try:
                function()
            except BaseException as exc:
                cleanup_errors.append(exc)
                emit(diagnostics, 'cleanup_failed', phase=phase, error=exception_details(exc))
            else:
                emit(diagnostics, 'cleanup_finished', phase=phase)

        if recovery_record is not None and recovery_record.get("context_recovery_status") in {"pending", "retrying"}:
            recovery_record["context_recovery_status"] = "cancelled"
        game.stop_event.set()
        if pending is not None:
            pending.cancel()
        cleanup('action_worker', lambda: action_executor.shutdown(wait=True, cancel_futures=True))
        if active_record is not None and active_record["action_status"] == "executing":
            cleanup('action_result', collect_action)
        cleanup('release_inputs', game._execute_no_op_action)
        cleanup('inference_worker', lambda: inference_executor.shutdown(wait=True, cancel_futures=True))

        def retain_pending():
            if pending is None:
                return
            index = requests - 1
            if not pending.cancelled() and pending.exception() is None:
                _, action, record = collect_response(pending)
                if action and "error" not in record:
                    record["action_status"] = "discarded"
            elif not pending.cancelled() and isinstance(pending.exception(), Exception):
                # Capture never reached infer_action. Keep the real failure;
                # it must not be mislabeled as an HTTP cancellation.
                exc = pending.exception()
                record = dict(observations.pop(index, {}), observation_index=index,
                              action_status="observation_error", inference_status="not_started",
                              error_phase="capture", error=str(exc), error_chain=exception_details(exc),
                              inference_finished_at_unix=time.time())
                records.append(record)
                emit(diagnostics, 'observation_failed', observation_index=index, error=exception_details(exc))
            else:
                records.append(cancelled_record(
                    model_client, index, observations.pop(index, {}), cancelled=pending.cancelled()))

        cleanup('pending_record', retain_pending)
        # Both backends capture synchronously, before a Future exists.
        for index, metadata in observations.items():
            records.append(dict(metadata, observation_index=index, action_status="observation_error",
                                inference_status="not_started", error_phase="capture",
                                error=str(primary_error) if primary_error else 'Observation did not complete',
                                error_chain=exception_details(primary_error) if primary_error else [],
                                inference_finished_at_unix=time.time()))
            emit(diagnostics, 'observation_failed', observation_index=index,
                 error=exception_details(primary_error) if primary_error else None)
        for record in records:
            if record["action_status"] in {"queued", "executing"}:
                record["action_status"] = "discarded"
        cleanup('step_records', flush_records)
        cleanup('step_log', logger.close)
        cleanup('mouse_guard', lambda: mouse_guard.__exit__(None, None, None))
        if primary_error is None and cleanup_errors:
            raise cleanup_errors[0]


def main(argv=None):
    run_evaluation(run_loop, argv)


if __name__ == "__main__":
    main()
