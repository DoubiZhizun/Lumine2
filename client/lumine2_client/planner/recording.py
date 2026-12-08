"""Best-effort diagnostics, isolated from the planner's live functional state."""
import base64
from collections import OrderedDict, deque
import hashlib
from pathlib import Path
import queue
import sqlite3
import threading
import time
import uuid
import json

from .store import PlannerStore, encoded


class StateMirror:
    """Operate in memory; mirror intent/inbox/memory to a separate small DB.

    A failed disk mirror cannot stop planning. Acknowledgements expose whether
    state is still persistent instead of falsely promising durable delivery.
    """
    WRITES = {'save_state', 'save_states', 'enqueue_message', 'claim_messages', 'settle_messages',
              'remember', 'fault', 'fault_attempt', 'prune_state'}

    def __init__(self, root, config):
        self.live = PlannerStore(root, config, memory_only=True)
        self.disk = None
        had_saved_intent = (Path(root)/'planner.sqlite3').is_file()
        try:
            self.disk = PlannerStore(root, config)
            with self.live.transaction() as target, self.disk.lock:
                for table in ('state', 'messages', 'memories', 'outbox'):
                    rows = self.disk.db.execute(f'SELECT * FROM {table}').fetchall()
                    if rows:
                        columns = list(rows[0].keys())
                        target.executemany(f"INSERT INTO {table}({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})",
                                           [tuple(row) for row in rows])
                target.execute("UPDATE messages SET status='pending',round_id=NULL WHERE status='claimed'")
        except (OSError, sqlite3.Error):
            self._disable_disk()
            if had_saved_intent:
                raise RuntimeError('Saved planner intent is unreadable; refusing to replace it with defaults') from None

    @property
    def persistent(self):
        return self.disk is not None

    def _disable_disk(self):
        if self.disk is not None:
            try: self.disk.close()
            except Exception: pass
        self.disk = None

    def __getattr__(self, name):
        method = getattr(self.live, name)
        if name not in self.WRITES:
            return method
        def update(*args, **kwargs):
            result = method(*args, **kwargs)
            if self.disk is not None:
                try: getattr(self.disk, name)(*args, **kwargs)
                except Exception: self._disable_disk()
            return result
        return update

    def close(self):
        self._disable_disk()
        self.live.close()


class EvidenceWriter:
    """Bounded optional writer. No caller waits for image IO, fsync or pruning."""
    def __init__(self, root, config, *, capacity=128, byte_limit=16*1024**2):
        self.root, self.config = root, config
        self.queue = queue.Queue(maxsize=capacity)
        self.byte_limit, self.queued_bytes = byte_limit, 0
        self.lock = threading.Lock()
        self.closed = threading.Event()
        self.store = None
        self.error = None
        self.dropped = 0
        self.pending = 0
        self.thread = threading.Thread(target=self._work, name='planner-evidence', daemon=True)
        self.thread.start()

    def submit(self, method, *args, **kwargs):
        try:
            if self.closed.is_set() or self.error is not None:
                self.dropped += 1
                return False
            size = len(encoded([args, kwargs]).encode('utf-8'))
            with self.lock:
                if self.queued_bytes+size > self.byte_limit:
                    self.dropped += 1
                    return False
                self.queue.put_nowait((method, args, kwargs, size))
                self.queued_bytes += size
                self.pending += 1
            return True
        except Exception:
            self.dropped += 1
            return False

    def _work(self):
        try:
            self.store = PlannerStore(self.root, self.config)
        except Exception as exc:
            self.error = type(exc).__name__
        try:
            while not self.closed.is_set() or not self.queue.empty():
                try: method, args, kwargs, size = self.queue.get(timeout=.1)
                except queue.Empty: continue
                try:
                    if self.error is None:
                        getattr(self.store, method)(*args, **kwargs)
                    else:
                        self.dropped += 1
                except Exception as exc:
                    self.error = type(exc).__name__
                    self.dropped += 1
                finally:
                    with self.lock:
                        self.queued_bytes -= size
                        self.pending -= 1
        finally:
            if self.store is not None:
                try: self.store.close()
                except Exception: pass

    def flush(self, timeout=3):
        deadline = time.monotonic()+timeout
        while time.monotonic() < deadline:
            with self.lock:
                if not self.pending: return True
            time.sleep(.005)
        return False

    def read(self, method, default, *args, **kwargs):
        try:
            return getattr(self.store, method)(*args, **kwargs) if self.store is not None else default
        except Exception:
            return default

    def close(self):
        self.closed.set()
        self.thread.join(timeout=2)


class HarnessStore:
    """Live state/event bus plus optional, independently queued forensic data."""
    def __init__(self, root, config):
        self.root, self.config = Path(root), config
        self.assets = self.root/'artifacts'
        self.lock = threading.RLock()
        self.functional = StateMirror(self.root/'state', config)
        self.evidence = EvidenceWriter(self.root, config)
        self._events = deque(maxlen=4096)
        self._rounds = OrderedDict()
        self._sequence = int(time.time()*1_000_000)  # Exact in JavaScript (<2**53).

    @property
    def persistent(self):
        return self.functional.persistent

    def _id(self):
        with self.lock:
            self._sequence = max(self._sequence+1, int(time.time()*1_000_000))
            return self._sequence

    def __getattr__(self, name):
        return getattr(self.functional, name)

    def begin_round(self, run_id, request, message_ids):
        round_id, request_id = self._id(), uuid.uuid4().hex
        self.functional.claim_messages(round_id, message_ids)
        with self.lock:
            self._rounds[round_id] = {'id': round_id, 'run_id': run_id, 'request_id': request_id,
                                     'started': time.time(), 'finished': None, 'status': 'pending',
                                     'request': request, 'response': None, 'result': None}
            while len(self._rounds) > min(8, self.config.round_limit): self._rounds.popitem(last=False)
        self.evidence.submit('begin_round', run_id, request, [], round_id=round_id, request_id=request_id)
        return round_id, request_id

    def finish_round(self, round_id, status, response, result):
        self.functional.settle_messages(round_id, status == 'accepted')
        with self.lock:
            if round_id in self._rounds:
                self._rounds[round_id].update(finished=time.time(), status=status, response=response, result=result)
        self.evidence.submit('finish_round', round_id, status, response, result)

    def event(self, kind, payload):
        event_id = self._id()
        with self.lock:
            self._events.append({'id': event_id, 'created': time.time(), 'kind': kind, 'payload': payload})
        self.evidence.submit('event', kind, payload, event_id=event_id)
        return event_id

    def events(self, after=0, limit=100):
        with self.lock:
            return [dict(row) for row in self._events if row['id'] > after][:limit]

    def event_bounds(self):
        with self.lock:
            return (self._events[0]['id'], self._events[-1]['id']) if self._events else (None, None)

    def round(self, round_id, *, hydrate=False):
        with self.lock:
            cached = self._rounds.get(round_id)
            if cached is not None:
                # Serve the bounded live tail even while forensic writes fail.
                value = json.loads(encoded(cached))
            else:
                value = None
        if value is None:
            return self.evidence.read('round', None, round_id, hydrate=hydrate)
        if not hydrate:
            def manifest(v):
                if isinstance(v, list): return [manifest(x) for x in v]
                if isinstance(v, dict): return {k: manifest(x) for k, x in v.items()}
                if isinstance(v, str) and v.startswith('data:image/'):
                    header, data = v.split(',', 1)
                    return {'image_artifact': hashlib.sha256(base64.b64decode(data)).hexdigest(), 'data_url_header': header}
                return v
            value['request'] = manifest(value['request'])
        return value

    def rounds(self, before=None, limit=100):
        rows = self.evidence.read('rounds', [], before, limit)
        merged = {r['id']: r for r in rows}
        with self.lock:
            for key, row in self._rounds.items():
                if before is None or key < before:
                    merged[key] = {k: row[k] for k in ('id', 'run_id', 'started', 'finished', 'status', 'result')}
        return sorted(merged.values(), key=lambda r: r['id'], reverse=True)[:limit]

    def remember(self, scope, item, source_round, evidence):
        self.functional.remember(scope, item, source_round, evidence)
        self.evidence.submit('remember', scope, item, source_round, evidence)

    def memory_frame(self, memory):
        try:
            evidence = json.loads(memory.get('evidence') or '{}')
            digest = evidence.get('image_artifact', '')
            if len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest): return None
            data = (self.assets/digest).read_bytes()
            fields = ('frame_id', 'captured_at', 'observation_index', 'actor_session_id')
            return {**{k: evidence[k] for k in fields}, 'source': 'long_term_memory_evidence',
                    'data_url': 'data:image/jpeg;base64,' + base64.b64encode(data).decode('ascii')}
        except Exception:
            return None

    def prune(self):
        self.functional.prune_state()
        self.evidence.submit('prune')

    def flush(self, timeout=3):
        """Explicit inspection/test barrier; never called by the control loop."""
        return self.evidence.flush(timeout)

    def close(self):
        self.evidence.close()
        self.functional.close()
