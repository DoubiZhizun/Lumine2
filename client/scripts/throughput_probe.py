#!/usr/bin/env python3
"""Opt-in throughput instrumentation around the existing client loop.

Records numeric events only. Does not change scheduling, prompts, input values,
model parameters, capture rate or the selected backend. Use a fresh private
metrics prefix and the normal CLI arguments after this script's options.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
from functools import wraps
import json
from pathlib import Path
import queue
import threading
import time


class Metrics:
    def __init__(self, prefix, duration):
        self.prefix = Path(prefix)
        self.duration = duration
        self.origin = None
        self.wall_origin = None
        self.stop_controller = None
        self.lock = threading.Lock()
        self.buckets = {}
        self.output = queue.Queue(maxsize=16384)
        self.done = threading.Event()
        self.error = None
        self.emitted = 0
        self.prefix.parent.mkdir(parents=True, exist_ok=True)
        for suffix in ('.events.jsonl', '.seconds.jsonl', '.origin.json'):
            if Path(str(self.prefix) + suffix).exists():
                raise FileExistsError('Use a fresh metrics prefix')
        self.events_file = Path(str(self.prefix) + '.events.jsonl').open('x', encoding='utf-8')
        self.seconds_file = Path(str(self.prefix) + '.seconds.jsonl').open('x', encoding='utf-8')
        self.writer = threading.Thread(target=self._write, name='throughput-writer', daemon=True)
        self.reporter = threading.Thread(target=self._report, name='throughput-seconds', daemon=True)
        self.writer.start()
        self.reporter.start()

    def begin(self):
        with self.lock:
            if self.origin is not None:
                return
            self.origin = time.monotonic()
            self.wall_origin = time.time()
            data = {'start_unix': self.wall_origin,
                    'start_utc': datetime.fromtimestamp(self.wall_origin, timezone.utc).isoformat(),
                    'duration_seconds': self.duration,
                    'window_origin': 'first successful model observation'}
            Path(str(self.prefix) + '.origin.json').write_text(json.dumps(data), encoding='utf-8')
        print('THROUGHPUT_START ' + json.dumps(data), flush=True)

    def record(self, event, **fields):
        if self.error is not None:
            if self.stop_controller is not None:
                self.stop_controller.event.set()
            return
        with self.lock:
            if self.origin is None:
                return
            elapsed = time.monotonic() - self.origin
            if elapsed >= self.duration:
                return
            second = int(elapsed)
            self.buckets.setdefault(second, Counter())[event] += 1
            row = dict(event=event, elapsed_seconds=elapsed, second=second, **fields)
            try:
                self.output.put_nowait(row)
            except queue.Full:
                self.error = RuntimeError('Throughput queue is full; measurement is incomplete')
                if self.stop_controller is not None:
                    self.stop_controller.event.set()

    def _write(self):
        last_flush = time.monotonic()
        try:
            while not self.done.is_set() or not self.output.empty():
                try:
                    row = self.output.get(timeout=.1)
                except queue.Empty:
                    row = None
                if row is not None:
                    self.events_file.write(json.dumps(row, separators=(',', ':')) + '\n')
                if time.monotonic() - last_flush >= 1:
                    self.events_file.flush()
                    last_flush = time.monotonic()
        except BaseException as exc:
            self.error = exc
            if self.stop_controller is not None:
                self.stop_controller.event.set()

    def _emit_seconds(self, count):
        with self.lock:
            while self.emitted < count:
                second = self.emitted
                counter = self.buckets.pop(second, Counter())
                row = {'second': second, 'start_unix': self.wall_origin + second,
                       **{k: counter[k] for k in (
                           'capture', 'sample', 'sample_unique', 'request_started',
                           'response', 'response_ok', 'response_error', 'batch_started',
                           'batch_completed', 'slice_started', 'slice_completed',
                           'slice_nonzero', 'qmp_messages', 'qmp_event_items')}}
                self.seconds_file.write(json.dumps(row, separators=(',', ':')) + '\n')
                self.emitted += 1
            self.seconds_file.flush()

    def _report(self):
        try:
            while not self.done.wait(.05):
                if self.origin is None:
                    continue
                elapsed = time.monotonic() - self.origin
                self._emit_seconds(min(int(elapsed), int(self.duration)))
                if elapsed >= self.duration:
                    if self.stop_controller is not None:
                        self.stop_controller.event.set()
                    return
        except BaseException as exc:
            self.error = exc
            if self.stop_controller is not None:
                self.stop_controller.event.set()

    def close(self):
        self.done.set()
        self.reporter.join(timeout=3)
        self.writer.join(timeout=10)
        if self.writer.is_alive() or self.reporter.is_alive():
            raise RuntimeError('Throughput writer did not finish')
        try:
            if self.origin is not None:
                count = min(int(time.monotonic() - self.origin), int(self.duration))
                self._emit_seconds(count)
        finally:
            self.events_file.close()
            self.seconds_file.close()
        if self.error is not None:
            raise RuntimeError('Throughput recording failed') from self.error


def install_hooks(metrics):
    from lumine2_client.env.game_env import GeneralGameEnv
    from lumine2_client.env.qmp_env import QMPInput
    from lumine2_client.env.stop_hotkey import StopController
    from lumine2_client.model.client import ModelClient
    from lumine2_client.model.action_protocol import parse_output

    enter = StopController.__enter__
    @wraps(enter)
    def bind_stop(self):
        result = enter(self)
        metrics.stop_controller = self
        return result
    StopController.__enter__ = bind_stop

    store = GeneralGameEnv._store_frame
    @wraps(store)
    def store_frame(self, frame, **kwargs):
        result = store(self, frame, **kwargs)
        metrics.record('capture', frame_id=self.frame_num)
        return result
    GeneralGameEnv._store_frame = store_frame

    observe = GeneralGameEnv.observe
    last_sample = [None]
    @wraps(observe)
    def sample(self):
        result = observe(self)
        metrics.begin()
        frame_id = result[1]['observation_frame_id']
        metrics.record('sample', frame_id=frame_id, age_ms=result[1]['observation_age_ms'])
        if frame_id != last_sample[0]:
            metrics.record('sample_unique', frame_id=frame_id)
            last_sample[0] = frame_id
        return result
    GeneralGameEnv.observe = sample

    one_step = GeneralGameEnv._execute_one_step
    @wraps(one_step)
    def slice_step(self, action):
        metrics.record('slice_started')
        result = one_step(self, action)
        metrics.record('slice_completed')
        if any(action[0]) or action[1]:
            metrics.record('slice_nonzero')
        return result
    GeneralGameEnv._execute_one_step = slice_step

    step = GeneralGameEnv.step
    @wraps(step)
    def batch(self, action, **kwargs):
        metrics.record('batch_started')
        result = step(self, action, **kwargs)
        metrics.record('batch_completed')
        return result
    GeneralGameEnv.step = batch

    send = QMPInput.send
    @wraps(send)
    def qmp_send(self, events):
        result = send(self, events)
        metrics.record('qmp_messages')
        for _ in events:
            metrics.record('qmp_event_items')
        return result
    QMPInput.send = qmp_send

    request = ModelClient._request
    @wraps(request)
    def model_request(self, method, url, **kwargs):
        track = method.lower() == 'post' and url.rstrip('/').endswith('/v1/chat/completions')
        if not track:
            return request(self, method, url, **kwargs)
        request_id = (kwargs.get('headers') or {}).get('X-Evaluation-Request-Id')
        metrics.record('request_started', request_id=request_id)
        started = time.monotonic()
        try:
            response = request(self, method, url, **kwargs)
        except BaseException:
            metrics.record('response_error', request_id=request_id)
            raise
        elapsed_ms = (time.monotonic() - started) * 1000
        details = {'request_id': request_id, 'http_status': response.status_code,
                   'request_ms': elapsed_ms}
        if response.ok:
            try:
                data = response.json()
                usage = data.get('usage', {})
                content = data.get('choices', [{}])[0].get('message', {}).get('content', '')
                thought, _ = parse_output(content)
                details.update(thinking=bool(thought), reply_chars=len(content),
                               thought_chars=len(thought),
                               prompt_tokens=usage.get('prompt_tokens'),
                               completion_tokens=usage.get('completion_tokens'),
                               server_latency_ms=data.get('_latency_ms'),
                               server_gpu_wall_ms=data.get('_gpu_wall_ms'))
            except (ValueError, TypeError, KeyError, IndexError):
                details['response_metadata_unavailable'] = True
        metrics.record('response', **details)
        metrics.record('response_ok' if response.ok else 'response_error')
        return response
    ModelClient._request = model_request


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--duration', type=int, default=600)
    parser.add_argument('--metrics-prefix', required=True, type=Path)
    args, client_args = parser.parse_known_args(argv)
    if not 1 <= args.duration <= 3600:
        parser.error('duration must be 1..3600 seconds')
    metrics = Metrics(args.metrics_prefix, args.duration)
    try:
        install_hooks(metrics)
        from lumine2_client.run import main as run_client
        run_client(client_args)
    finally:
        metrics.close()


if __name__ == '__main__':
    main()
