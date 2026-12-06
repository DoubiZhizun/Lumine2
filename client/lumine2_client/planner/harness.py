"""Asynchronous guidance for an independently running actor loop."""
from collections import deque
from dataclasses import dataclass
import hashlib
import base64
import json
import queue
import socket
import sqlite3
import threading
import time
import uuid

import requests

from .context import GameContext
from .protocol import PlanUnavailable, PROMPT_VERSION, SCHEMA_VERSION, parse_response
from .provider import ProviderFailure
from .store import encoded
from .recording import HarnessStore
from .learning import merge_receipt, normalized


@dataclass(frozen=True)
class Guidance:
    version: int
    revision: int
    text: str
    source_round: int
    issued_at: float


class PlannerHarness:
    def __init__(self, config, root, *, scope, goal, provider, actor_session_id, api_token, fault_token=None, actor_profile=None, actor_probe=None):
        if not api_token or len(api_token) < 24:
            raise ValueError("LUMINE_PLANNER_TOKEN must contain at least 24 characters")
        if config.fault_event_url and not fault_token:
            raise ValueError('Configured fault delivery requires LUMINE_EVENT_TOKEN')
        if not scope or len(scope) > 128 or not goal.strip() or len(goal) > 1000:
            raise ValueError("A bounded game/save scope and initial goal are required")
        self.config, self.provider, self.api_token = config, provider, api_token
        self.fault_token, self.scope = fault_token, scope
        self.store = HarnessStore(root, config)
        previous_scope = self.store.state("scope")
        if previous_scope is not None and previous_scope != scope:
            self.store.close()
            raise ValueError("Use a separate planner directory for a different game/save scope")
        self.store.save_state("scope", scope)
        self.run_id = uuid.uuid4().hex
        self.actor_session_id = actor_session_id
        self.lock = threading.RLock()
        self.message_lock = threading.RLock()
        self.closed, self.wake, self.user_wake = threading.Event(), threading.Event(), threading.Event()
        self.feedback = queue.Queue(maxsize=2048)
        self.frames = deque(maxlen=64)
        self.last_sample = -float("inf")
        self.plan = None  # Instruction mailbox; versions only correlate delivery/logs.
        self.version = 0
        self.revision = 0
        self.manual_pause = False
        self.fatal_error = None
        self.last_injected = None
        self.executions = {}
        self.worker_heartbeat = time.monotonic()
        self.actor_connected = False
        self.planner_connected = False
        self.started_monotonic = time.monotonic()
        self.last_actor_reply = self.last_actor_probe = time.monotonic()
        self.actor_probe = actor_probe
        self.last_model_error = None
        profile = {**(actor_profile or {}), 'instruction_mode': config.actor_instruction_mode,
                   'actor_mode': config.actor_mode, 'policy': 'continuous-visual-v4'}
        self.goal = self.store.state("goal", goal)
        self.constraints = self.store.state("constraints", [])
        for m in self.store.pending_intent():
            if m['kind'] == 'goal': self.goal = m['text']
            elif m['text'] not in self.constraints: self.constraints.append(m['text'])
        self.store.save_state("goal", self.goal)
        self.context = GameContext(config, self.store.state("visual_history_v4", self.store.state("episodes_v3", [])))
        self.last_round, self.last_request_started = None, None
        self.http = self.thread = None
        self._last_fault_delivery = -float("inf")
        self.store.event("run_started", {"schema_version": SCHEMA_VERSION, "prompt_version": PROMPT_VERSION,
                         "run_id": self.run_id, "actor_session_id": actor_session_id,
                         "scope": scope, "config": config.public(), "restored_plan": False,
                         "actor_profile": profile,
                         "recording_policy": "best_effort",
                         "source_sha256": self._source_hash()})

    @staticmethod
    def _source_hash():
        from pathlib import Path
        digest = hashlib.sha256()
        try:
            for path in sorted(Path(__file__).parent.glob('*.py')):
                digest.update(path.name.encode()); digest.update(path.read_bytes())
        except Exception:
            return None
        return digest.hexdigest()

    def start(self):
        from .web import PlannerHTTP
        self.http = PlannerHTTP(self)
        self.http.start()
        self.thread = threading.Thread(target=self._loop, name="game-planner", daemon=True)
        self.thread.start()
        return self

    def observe(self, processed_base64, observation_index, *, captured_at=None):
        now = time.monotonic()
        with self.lock:
            if now-self.last_sample < self.config.sample_seconds:
                return
            stamp = time.time() if captured_at is None else captured_at
            self.frames.append({"frame_id": f"{self.actor_session_id}:{observation_index}",
                                "actor_session_id": self.actor_session_id,
                                "observation_index": observation_index, "captured_at": stamp,
                                "captured_monotonic": now-max(0, time.time()-stamp),
                                "data_url": "data:image/jpeg;base64," + processed_base64})
            self.last_sample = now
        self.wake.set()

    def check(self):
        if not self.closed.is_set():
            if self.thread is not None and not self.thread.is_alive():
                self.fault('planner_worker_exited')
            elif self.thread is not None and time.monotonic()-self.worker_heartbeat>self.config.request_timeout_seconds+8:
                self.fault('planner_worker_stalled')
            elif (self.thread is not None and not self.manual_pause and
                  not (self.actor_connected and self.planner_connected) and
                  time.monotonic()-self.started_monotonic>self.config.startup_timeout_seconds):
                self.fault('peer_startup_timeout')
        if self.fatal_error:
            raise RuntimeError(f"Planner stopped: {self.fatal_error}")

    def state(self):
        with self.lock:
            p = self.plan
            return {"run_id": self.run_id, "actor_session_id": self.actor_session_id, "scope": self.scope,
                    "goal": self.goal, "constraints": list(self.constraints), "revision": self.revision,
                    "state_persistent": self.store.persistent,
                    "recording": {"disabled": self.store.evidence.error is not None,
                                  "dropped": self.store.evidence.dropped,
                                  "queue_depth": self.store.evidence.queue.qsize()},
                    "manual_pause": self.manual_pause, "fault": self.fatal_error,
                    "actor_instruction_mode": self.config.actor_instruction_mode,
                    "actor_mode": self.config.actor_mode,
                    "last_model_error": self.last_model_error,
                    "actor_execution": "independent_loop",
                    "guidance_mode": 'current' if p else 'autonomous',
                    "decision_policy": 'continuous_visual',
                    "legacy_learning_in_context": False,
                    "lifecycle": {'actor': 'ready' if self.actor_connected else 'starting',
                                  'planner': 'ready' if self.planner_connected else 'starting',
                                  'phase': ('fault' if self.fatal_error else 'paused' if self.manual_pause else
                                            'running'
                                            if self.actor_connected and self.planner_connected else 'starting'),
                                  'policy': 'any_peer_failure_exits_container'},
                    "plan": ({"version": p.version, "revision": p.revision, "text": p.text,
                              "source_round": p.source_round, "issued_at": p.issued_at,
                              "execution": dict(self.executions.get(p.version, {}))} if p else None),
                    "last_round": self.last_round, "last_request_started": self.last_request_started}

    def snapshot(self, observation_index):
        """Read the guidance mailbox; absence/expiry never gates actor work."""
        with self.lock:
            p = self.plan
            if self.closed.is_set() or self.manual_pause or self.fatal_error:
                return None
            inject = bool(p and (self.last_injected is None or self.last_injected[0] != p.version or
                      (self.config.actor_instruction_mode != 'thought_prefix' and
                       observation_index-self.last_injected[1] >= self.config.refresh_observations)))
            return {"run_id": self.run_id, "plan_version": p.version if p else 0, "revision": self.revision,
                    "source_round": p.source_round if p else None, "text": p.text if p else None, "inject": inject,
                    "guidance_mode": 'current' if p else 'autonomous'}

    def actor_reply(self):
        with self.lock:
            self.actor_connected = True
            self.last_actor_reply = time.monotonic()

    def current(self, snapshot):
        with self.lock:
            # New guidance is consumed on the next actor turn. It must not
            # discard a reply or interrupt an input batch already in flight.
            return bool(snapshot and snapshot.get('run_id') == self.run_id and not self.closed.is_set()
                        and not self.manual_pause and not self.fatal_error
                        and self.revision == snapshot["revision"])

    def guard(self, snapshot):
        if not self.current(snapshot):
            raise PlanUnavailable("Actor paused, stopped or operator intent changed")

    def injected(self, snapshot, observation_index):
        with self.lock:
            if self.current(snapshot):
                self.last_injected = (snapshot["plan_version"], observation_index)

    def reset_injection(self):
        # Native hints are delivery events, never recurring fallback text.
        # Context recovery does not turn an old delivered hint into a new one.
        if self.config.actor_instruction_mode != 'thought_prefix':
            with self.lock: self.last_injected = None

    def execution(self, snapshot, observation_index, status, *, started_at=None, receipt=None):
        if not snapshot: return
        now = time.time()
        with self.lock:
            state = self.executions.setdefault(snapshot['plan_version'], {'first_batch_started_at': started_at or now, 'first_observation_index': observation_index,
                                               'completed_batches': 0, 'interrupted_batches': 0})
            state.update(last_observation_index=observation_index, last_status=status, last_batch_finished_at=now)
            state['completed_batches' if status == 'executed' else 'interrupted_batches'] += 1
            if receipt is not None: merge_receipt(state, receipt)
            event = {"planner_run_id": self.run_id, "actor_session_id": self.actor_session_id,
                     "observation_index": observation_index, "plan_version": snapshot['plan_version'],
                     "source_round": snapshot['source_round'], "status": status, "time": now,
                     "receipt": receipt}
            while len(self.executions) > 32: self.executions.pop(next(iter(self.executions)))
        try:
            self.feedback.put_nowait(event)
        except queue.Full:
            pass

    def message(self, message_id, text, kind="instruction"):
        if not isinstance(message_id, str) or not 1 <= len(message_id) <= 128:
            raise ValueError("A stable message_id of 1..128 characters is required")
        if not isinstance(text, str) or not text.strip() or len(text) > 1000:
            raise ValueError("Message must contain 1..1000 characters")
        if kind not in {"chat", "instruction", "goal", "constraint"}:
            raise ValueError("Invalid message kind")
        with self.message_lock:
            constraints = list(self.constraints)
            if kind == 'constraint' and text not in constraints: constraints.append(text)
            if len(encoded(constraints).encode("utf-8")) > 4000:
                raise ValueError("Pinned constraints exceed 4000 UTF-8 bytes")
            updates = {'goal': text} if kind == 'goal' else {'constraints': constraints} if kind == 'constraint' else {}
            row, created = self.store.enqueue_message(message_id, text, kind, state_updates=updates)
            if created:
                with self.lock:
                    if kind != "chat":
                        self.revision += 1
                        self.plan = None
                        self.last_injected = None
                    if kind == "goal": self.goal = text
                    if kind == "constraint" and text not in self.constraints: self.constraints.append(text)
                self.store.event("message_received", {"seq": row["seq"], "kind": kind, "revision": self.revision})
                self.user_wake.set()
                self.wake.set()
            return {**row, 'persisted': self.store.persistent}

    def pause(self, paused=True):
        with self.message_lock:
            with self.lock:
                self.manual_pause = paused
                self.revision += 1
                self.plan = None
                self.last_injected = None
            self.store.event("paused" if paused else "resumed", {"revision": self.revision})
        self.user_wake.set()
        self.wake.set()

    def set_constraints(self, values):
        if (not isinstance(values, list) or len(values) > 16 or
                any(not isinstance(v, str) or not v.strip() or len(v) > 1000 for v in values) or
                len(encoded(values).encode('utf-8')) > 4000):
            raise ValueError('Constraints must be a bounded list of verbatim user strings')
        with self.message_lock:
            self.store.save_state('constraints', values)
            with self.lock:
                self.constraints = list(values)
                self.revision += 1
                self.plan = None
                self.last_injected = None
            self.store.event('constraints_changed', {'constraints': values, 'revision': self.revision})
        self.user_wake.set()
        self.wake.set()

    def fault(self, kind, details=None):
        # One incident per run/kind; no screenshots, prompts or dialogue leave
        # this host. An external worker must recheck current run intent first.
        if self.closed.is_set() and self.fatal_error: return
        self.fatal_error = kind
        self.closed.set()
        with self.lock: self.plan = None
        event_id = f"lumine-{self.run_id}-{hashlib.sha256(kind.encode()).hexdigest()[:12]}"
        event = {"event_id": event_id, "event_type": "lumine.runtime.fault", "version": 1,
                 "source": "lumine-planner", "severity": "error",
                 "occurred_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                 "fingerprint": event_id,
                 "subject": {"host_id": socket.gethostname(), "component": "lumine-client"},
                 "data": {"run_id": self.run_id, "actor_session_id": self.actor_session_id,
                          "reason": kind, "details": details or {}, "operation_intent": "fault_stopped",
                          "recovery_policy": "diagnose_only; recheck operator intent; no automatic VM restart"}}
        self.store.fault(event)
        self.store.save_state("operation_intent", {"run_id": self.run_id, "state": "fault_stopped"})
        self.store.event("fault", {"event_id": event_id, "reason": kind})
        self.wake.set()

    def _deliver_faults(self):
        if not self.config.fault_event_url or not self.fault_token or time.monotonic()-self._last_fault_delivery < 30:
            return
        self._last_fault_delivery = time.monotonic()
        for item in self.store.pending_faults()[:1]:
            delivered = False
            try:
                response = requests.post(self.config.fault_event_url, json=item["payload"],
                                         headers={"X-Event-Token": self.fault_token}, timeout=3, allow_redirects=False)
                delivered = 200 <= response.status_code < 300
                response.close()
            except requests.RequestException:
                pass
            self.store.fault_attempt(item["event_id"], delivered)

    def _round(self):
        cfg = self.config
        with self.lock:
            if not self.frames: return False
            latest = self.frames[-1]
            if time.monotonic()-latest["captured_monotonic"] > cfg.max_frame_age_seconds:
                raise RuntimeError("Screenshot stream is stale")
            selected = [latest]
            older = [f for f in self.frames if f["captured_at"] <= latest["captured_at"]-cfg.interval_seconds]
            if older and cfg.image_limit > 1: selected.insert(0, older[-1])
            if cfg.image_limit > 2 and self.plan:
                anchor = min(self.frames, key=lambda f: abs(f["captured_at"]-self.plan.issued_at))
                if all(f["frame_id"] != anchor["frame_id"] for f in selected): selected.insert(0, anchor)
            revision, goal, constraints = self.revision, self.goal, list(self.constraints)
            state = self.state()
            plan = state["plan"]
        messages, message_bytes = [], 0
        for m in self.store.pending_messages():
            size = len(encoded(m).encode("utf-8"))
            if messages and message_bytes+size > 6000: break
            messages.append(m); message_bytes += size
        query = goal + " " + (plan["text"] if plan else "") + ' ' + ' '.join(m['text'] for m in messages)
        for episode in list(self.context.episodes)[-3:]:
            query += ' ' + ' '.join(d['text'] for d in episode.get('state_delta', []))
        memories = self.store.recall(self.scope, query)
        if len(selected) < cfg.image_limit:
            for memory in memories:
                evidence = self.store.memory_frame(memory)
                if evidence and all(evidence['frame_id'] != f['frame_id'] for f in selected):
                    selected.insert(0, evidence)
                    break
        build_started = time.monotonic()
        request, context_stats = self.context.build(scope=self.scope, goal=goal, constraints=constraints,
                         guidance=plan, frames=selected, messages=messages, memories=memories, now=time.time(),
                         last_output_error=state['last_model_error'])
        context_stats["assembly_ms"] = (time.monotonic()-build_started)*1000
        context_stats['input_frame_age_ms'] = (time.monotonic()-latest['captured_monotonic'])*1000
        round_id, request_id = self.store.begin_round(self.run_id, request, [m["seq"] for m in messages])
        self.last_request_started = time.time()
        self.store.event("round_started", {"round_id": round_id, "request_id": request_id,
                         "message_seqs": [m["seq"] for m in messages], "revision": revision,
                         "frame_id": latest["frame_id"], **context_stats})
        response = None
        try:
            response = self.provider.infer(request, request_id, self.closed)
            # A reply proves transport liveness even when its model-authored
            # decision is invalid. Parsing mistakes are recoverable feedback.
            with self.lock: self.planner_connected = True
            decision = parse_response(response["response"])
            with self.message_lock:
                return self._settle(round_id, response, decision, context_stats, revision, latest)
        except Exception as exc:
            if isinstance(exc, ProviderFailure): response = exc.evidence
            self.store.finish_round(round_id, "cancelled" if self.closed.is_set() else "failed", response,
                                    {"error_type": type(exc).__name__, "error": str(exc)[:300], **context_stats})
            self.store.event("round_failed", {"round_id": round_id, "error_type": type(exc).__name__})
            raise
        finally:
            self.store.prune()

    def _settle(self, round_id, response, decision, context_stats, revision, latest):
        cfg=self.config
        context_stats['result_frame_age_ms']=(time.monotonic()-latest['captured_monotonic'])*1000
        with self.lock:
            stale=(self.closed.is_set() or self.fatal_error or revision!=self.revision or
                   time.monotonic()-self.frames[-1]['captured_monotonic']>cfg.max_frame_age_seconds or
                   time.monotonic()-latest['captured_monotonic']>cfg.max_result_age_seconds)
        if stale:
            self.store.finish_round(round_id,'discarded',response,{'reason':'revision_changed_or_result_stale',**context_stats})
            self.store.event('round_discarded',{'round_id':round_id})
            return True
        result={'decision':decision,'revision':revision,**context_stats,
                'usage':response['response'].get('usage'),'transport':response.get('transport')}
        self.store.finish_round(round_id,'accepted',response,result)
        with self.lock:
            if revision!=self.revision or self.closed.is_set() or self.fatal_error:
                self.store.finish_round(round_id,'discarded',response,{'reason':'stopped_during_commit',**result})
                return True
            text=decision['instruction']
            updated=False
            if text is not None and (self.plan is None or normalized(self.plan.text)!=normalized(text)):
                self.version+=1
                self.plan=Guidance(self.version,revision,text,round_id,time.time())
                updated=True
            self.last_round=round_id
        self.context.accept(round_id,time.time(),decision,latest['frame_id'])
        self.store.save_state('visual_history_v4',list(self.context.episodes))
        for memory in decision['memory']:
            evidence={k:latest[k] for k in ('frame_id','captured_at','observation_index','actor_session_id')}
            evidence.update(round_id=round_id,author='deepseek',schema_version=SCHEMA_VERSION,
                image_artifact=hashlib.sha256(base64.b64decode(latest['data_url'].split(',',1)[1])).hexdigest())
            self.store.remember(self.scope,memory,round_id,evidence)
        self.store.event('round_completed',{'round_id':round_id,'instruction_updated':updated,'plan_version':self.version})
        if decision['say'] is not None:self.store.event('speech',{'round_id':round_id,'text':decision['say']})
        return True

    def _drain_feedback(self):
        while True:
            try:
                event = self.feedback.get_nowait()
            except queue.Empty:
                break
            self.store.event("actor_execution", event)

    def _loop(self):
        failures, next_round = 0, 0.0
        internal_failures = 0
        try:
            self.store.save_state("operation_intent", {"run_id": self.run_id, "state": "running"})
            while not self.closed.is_set():
                self.worker_heartbeat = time.monotonic()
                self._drain_feedback()
                self._deliver_faults()
                if self.actor_probe and time.monotonic()-max(self.last_actor_reply, self.last_actor_probe)>5:
                    self.last_actor_probe = time.monotonic()
                    try:
                        probe = self.actor_probe()
                        if self.closed.is_set():break
                        with self.lock: self.actor_connected = True
                        if isinstance(probe,dict) and probe.get('recovered'):
                            self.store.event('actor_probe_recovered',probe)
                    except Exception as exc:
                        if self.closed.is_set():break
                        self.fault('actor_connection_failed', {'error_type': type(exc).__name__,
                            'origin':'health_probe','probe':getattr(exc,'peer_probe_diagnostics',None)})
                        break
                if self.fatal_error:
                    self.wake.wait(.1); self.wake.clear(); continue
                if self.manual_pause:
                    # Operator pause stops API usage too; resume wakes a fresh
                    # request. Accepted messages remain queued meanwhile.
                    self.wake.wait(.1); self.wake.clear(); continue
                if time.monotonic() >= next_round:
                    started = time.monotonic()
                    self.user_wake.clear()
                    try:
                        ran = self._round()
                        failures = 0
                        internal_failures = 0
                        if ran:
                            with self.lock: self.last_model_error = None
                    except Exception as exc:
                        failures += 1; ran = True
                        if isinstance(exc, ProviderFailure) and not self.closed.is_set():
                            self.fault('planner_connection_failed', {'error_type': type(exc).__name__})
                        elif isinstance(exc, ValueError):
                            internal_failures = 0
                            with self.lock: self.last_model_error = str(exc)[:300]
                            self.store.event('round_unavailable', {'error_type': type(exc).__name__,
                                'reason': str(exc)[:300], 'recoverable': True})
                        elif isinstance(exc, (OSError, sqlite3.Error)):
                            self.fatal_error = 'planner_state_failed'
                            self.fault(self.fatal_error, {'error_type': type(exc).__name__})
                        else:
                            internal_failures += 1
                            if internal_failures >= self.config.consecutive_failure_limit:
                                self.fault("planner_internal_failures", {"error_type": type(exc).__name__, "failures": internal_failures})
                            else:
                                self.store.event('round_unavailable', {'error_type': type(exc).__name__, 'reason': str(exc)[:300]})
                    interval = min(self.config.retry_max_interval_seconds,
                                   self.config.interval_seconds*2**min(failures, 6))
                    next_round = max(started+interval, time.monotonic()) if ran else time.monotonic()+.1
                # A new user message advances the next start; sampled frames do
                # not trigger extra requests or queue missed periodic ticks.
                self.wake.wait(.1); self.wake.clear()
                if self.user_wake.is_set():
                    self.user_wake.clear()
                    next_round = min(next_round, time.monotonic())
        except Exception as exc:
            self.fatal_error = f"Harness failure: {type(exc).__name__}"
            try: self.fault(self.fatal_error)
            except Exception: pass

    def close(self):
        self.closed.set(); self.wake.set()
        with self.lock: self.plan = None
        if self.http: self.http.close()
        if self.thread:
            self.thread.join(timeout=self.config.request_timeout_seconds+6)
            if self.thread.is_alive(): raise RuntimeError("Planner worker did not stop within timeout")
        self.provider.close()
        self._drain_feedback()
        self._deliver_faults()
        self.store.event("run_finished", {"run_id": self.run_id, "fault": self.fatal_error})
        if not self.fatal_error:
            self.store.save_state("operation_intent", {"run_id": self.run_id, "state": "operator_stopped"})
        self.store.prune()
        self.store.close()
