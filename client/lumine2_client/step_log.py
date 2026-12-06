"""Bounded background JSONL logging; wall times use the local timezone with its UTC offset."""

from datetime import datetime
from contextlib import contextmanager
import json
import queue
import threading


@contextmanager
def best_effort_output(path):
    """Optional export failure must not prevent startup or mask game errors."""
    output = None
    try:
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            output = path.open('a', encoding='utf-8')
    except Exception:
        pass
    try:
        yield output
    finally:
        if output is not None:
            try: output.close()
            except Exception: pass


def wall_time(timestamp):
    # astimezone() attaches the local offset (DST-aware), so values stay unambiguous.
    return (datetime.fromtimestamp(timestamp).astimezone().isoformat(timespec="milliseconds")
            if timestamp is not None else None)


def format_record(record, step, action_observation_index):
    row = {key: value for key, value in record.items() if not key.endswith("_monotonic")}
    row.update(step=step, executed_action_observation_index=action_observation_index,
               log_timezone=datetime.now().astimezone().isoformat()[-6:])
    for key, value in list(row.items()):
        if key.endswith("_at_unix"):
            row[key[:-5]] = wall_time(value)
    timestamp = row.get("response_received_at_unix")
    if timestamp is None:
        timestamp = row.get("inference_finished_at_unix")
    if timestamp is None:
        timestamp = row.get("event_finished_at_unix", row.get("timestamp"))
    row.update(timestamp=timestamp, wall_time=wall_time(timestamp))
    return row


class StepLogger:
    """No file/console IO runs on the coordinator or input worker.

    A full queue drops a record; a failed export is disabled silently. Other
    sinks and the action loop remain independent.
    """

    def __init__(self, fout, *, capacity=64, close_timeout=5, console_enabled=True, record_frames=True, recorder=None):
        self.recorder = recorder
        self.record_frames = record_frames
        self.fout = fout
        self.queue = queue.Queue(maxsize=capacity)
        self.console = queue.Queue(maxsize=16)
        self.closing = threading.Event()
        self.error = None
        self.dropped = 0
        self.close_timeout = close_timeout
        self.console_enabled = console_enabled
        self.thread = threading.Thread(target=self._write, name="evaluation-log", daemon=True)
        self.console_thread = threading.Thread(target=self._print, name="evaluation-console", daemon=True)
        self.thread.start()
        self.console_thread.start()

    def check(self):
        return None

    def submit(self, record, step, action_observation_index):
        if self.closing.is_set():
            self.dropped += 1
            return
        try:
            self.queue.put_nowait((record, step, action_observation_index))
        except queue.Full:
            self.dropped += 1

    def _write(self):
        try:
            while not self.closing.is_set() or not self.queue.empty():
                try:
                    args = self.queue.get(timeout=0.02)
                except queue.Empty:
                    continue
                try:
                    row = format_record(*args)
                except Exception as exc:
                    self.error = exc
                    self.dropped += 1
                    continue
                if not self.record_frames:
                    def omit_frames(value):
                        if isinstance(value, dict):
                            return {k: omit_frames(v) for k, v in value.items() if k != "processed_frame"}
                        if isinstance(value, list):
                            return [omit_frames(v) for v in value]
                        return value
                    row = omit_frames(row)
                if self.recorder is not None:
                    try: self.recorder.step(row)
                    except Exception as exc: self.error = exc
                if self.fout is not None:
                    try:
                        self.fout.write(json.dumps(row, ensure_ascii=False) + "\n")
                        self.fout.flush()
                    except Exception as exc:
                        self.error = exc
                        self.fout = None
                if not self.console_enabled:
                    continue
                try:
                    self.console.put_nowait(row)
                except queue.Full:
                    pass  # Console progress is optional; the JSONL is complete.
        except Exception as exc:
            self.error = exc

    def _print(self):
        while self.thread.is_alive() or not self.console.empty():
            try:
                row = self.console.get(timeout=0.02)
            except queue.Empty:
                continue
            try:
                print(f"[{row['wall_time']}] Step: {row['step']}, "
                      f"reasoning={row.get('reasoning_emitted', False)}, "
                      f"status={row.get('action_status', row.get('inference_status', 'recorded'))}, "
                      f"Thought: {row.get('thought', '')}"
                      f", Action: {row.get('action_string', row.get('action', []))}"
                      f"{', Error: ' + str(row['error']) if 'error' in row else ''}", flush=True)
            except Exception:
                return  # A closed console must not discard execution records.

    def close(self):
        self.closing.set()
        self.thread.join(timeout=self.close_timeout)
