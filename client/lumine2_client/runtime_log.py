"""Bounded diagnostic events, independent of ordered gameplay records.

No images, prompts, input payloads, environment or HTTP bodies belong here.
"""
from datetime import datetime, timezone
import hashlib
import json
from collections import Counter, deque
import sqlite3
import os
from pathlib import Path
import queue
import re
import sys
import threading
import time
import traceback
import uuid


def safe_message(value):
    text = re.sub(r"https?://[^\s'\"<>]+", "[url omitted]", str(value))
    text = re.sub(r"(?i)(bearer\s+)\S+", r"\1[redacted]", text)
    return re.sub(r"(?i)((?:token|password|secret|api[_-]?key|authorization)\s*[:=]\s*)[^\s,;]+",
                  r"\1[redacted]", text)[:2000]


def exception_details(exc):
    chain, seen = [], set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        chain.append(dict(type=type(exc).__name__, message=safe_message(exc),
                          stack=[dict(file=f.filename, line=f.lineno, function=f.name)
                                 for f in traceback.extract_tb(exc.__traceback__)]))
        exc = exc.__cause__ or (None if exc.__suppress_context__ else exc.__context__)
    return chain


def emit(log, event, **fields):
    if log is not None:
        try:
            log.emit(event, **fields)
        except Exception:
            pass


class RuntimeLog:
    """Best-effort writer for events, actions, steps and native screenshots.

    Runtime events expire after 24h. Actions and screenshots expire ONLY by
    count (108000 / 3000), never by age. Size limits are an extra disk guard.
    Producers never wait for disk. Overflow drops evidence; IO failure disables
    recording silently. Diagnostics must never stop game control.
    """
    ROUTINE = {'observation_started', 'observation_ready', 'inference_started',
               'inference_finished', 'action_started', 'action_finished',
               'capture_started', 'capture_phase', 'capture_finished'}

    def __init__(self, path, *, capacity=2048, action_limit=108000, frame_limit=3000,
                 step_limit=108000, runtime_hours=24, frame_bytes=None,
                 database_bytes=512 * 1024**2, summary_seconds=10):
        if min(capacity, action_limit, frame_limit, step_limit, runtime_hours,
               database_bytes, summary_seconds) <= 0:
            raise ValueError('Recorder retention and capacity values must be positive')
        if frame_bytes is not None and frame_bytes <= 0:
            raise ValueError('Optional image byte limit must be positive')
        self.path = Path(path)
        self.frames = self.path / 'screenshots'
        self.session_id = uuid.uuid4().hex
        self.started = time.monotonic()
        self.queue = queue.Queue(maxsize=capacity)
        self.frame_slots = threading.BoundedSemaphore(8)
        self.closing = threading.Event()
        self.error = None
        self.dropped = Counter()
        self.thread = None
        self.action_limit, self.frame_limit, self.step_limit = action_limit, frame_limit, step_limit
        self.runtime_seconds = runtime_hours * 3600
        self.frame_bytes, self.database_bytes = frame_bytes, database_bytes
        self.summary_seconds = summary_seconds
        self._recent = deque(maxlen=256)
        self._counts = Counter()
        self._recent_lock = threading.Lock()
        self.db_path = self.path / 'recorder.sqlite3'
        try:
            self._initialize()
        except Exception as exc:
            self.error = exc

    def _initialize(self):
        self.path.mkdir(parents=True, exist_ok=True)
        self.frames.mkdir(exist_ok=True)
        db = self._connect()
        try:
            self._initialize_database(db)
        finally:
            db.close()
        if os.name == 'posix':
            self.path.chmod(0o700)
            self.frames.chmod(0o700)
            self.db_path.chmod(0o600)
        self.thread = threading.Thread(target=self._write, name='flight-recorder', daemon=True)
        self.thread.start()

    def _initialize_database(self, db):
        db.execute('PRAGMA auto_vacuum=INCREMENTAL')
        db.execute('PRAGMA journal_mode=WAL')
        for table in ('events', 'actions', 'steps'):
            db.execute(f'CREATE TABLE IF NOT EXISTS {table} (id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp REAL NOT NULL, payload TEXT NOT NULL)')
        db.execute('CREATE INDEX IF NOT EXISTS event_time ON events(timestamp)')
        db.execute('CREATE TABLE IF NOT EXISTS frames (id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp REAL NOT NULL, filename TEXT UNIQUE NOT NULL, size INTEGER NOT NULL)')
        db.commit()
        # Remove files left by a killed writer, never an indexed retained image.
        indexed = {r[0] for r in db.execute('SELECT filename FROM frames')}
        for file in self.frames.iterdir():
            if file.is_file() and file.name not in indexed and file.suffix in {'.jpg', '.ppm', '.tmp'}:
                file.unlink()
        self._prune(db)

    def _connect(self):
        db = sqlite3.connect(self.db_path, timeout=2)
        db.execute('PRAGMA synchronous=NORMAL')
        db.execute('PRAGMA journal_size_limit=4194304')
        db.execute(f'PRAGMA max_page_count={max(64, self.database_bytes // 4096)}')
        return db

    def _row(self, event, **fields):
        now = time.time()
        return dict(schema_version=1, session_id=self.session_id, event=event,
                    timestamp=now, wall_time=datetime.fromtimestamp(now, timezone.utc).isoformat(timespec='milliseconds'),
                    elapsed_ms=round((time.monotonic() - self.started) * 1000, 3),
                    thread=threading.current_thread().name, **fields)

    def _enqueue(self, kind, row):
        if self.closing.is_set() or self.error is not None:
            self.dropped[kind] += 1
            return False
        try:
            self.queue.put_nowait((kind, row))
            return True
        except queue.Full:
            self.dropped[kind] += 1
            return False

    def emit(self, event, **fields):
        if self.error is not None or self.closing.is_set():
            return
        row = self._row(event, **fields)
        with self._recent_lock:
            self._recent.append(dict(row))
            self._counts[event] += 1
            routine = event in self.ROUTINE and fields.get('status') not in {'error', 'cancelled'}
            recent = list(self._recent) if not routine and ('failed' in event or event == 'stale_frame_guard' or fields.get('error')) else None
        # Full per-observation timings are retained in steps. Keep noisy
        # lifecycle breadcrumbs in memory, dump them with any failure.
        if not routine:
            if recent is not None:
                row['recent_events'] = recent[:-1]
            self._enqueue('events', row)

    def frame(self, frame, *, observation_index, native=None, **metadata):
        if self.error is not None or self.closing.is_set():
            self.dropped['frame'] += 1
            return None
        if not self.frame_slots.acquire(blocking=False):
            self.dropped['frame'] += 1
            return None
        suffix = '.ppm' if native is not None else '.jpg'
        filename = f'{self.session_id}-{observation_index:09d}{suffix}'
        if not self._enqueue('frame', (filename, native if native is not None else frame, time.time())):
            self.frame_slots.release()
            return None
        return str(Path('screenshots') / filename)

    def step(self, row):
        self._enqueue('steps', row)

    def action(self, **fields):
        self._enqueue('actions', self._row('action_slice', **fields))

    @staticmethod
    def _insert(db, table, row):
        db.execute(f'INSERT INTO {table}(timestamp,payload) VALUES (?,?)',
                   (row.get('timestamp') or time.time(), json.dumps(row, ensure_ascii=False, separators=(',', ':'))))

    def _trim_count(self, db, table, limit):
        # A single writer and contiguous inserts make these counts exact even
        # across restarts. Never use timestamps for these retention rules.
        newest = db.execute(f'SELECT MAX(id) FROM {table}').fetchone()[0]
        if newest is None or newest <= limit:
            return []
        cutoff = (newest - limit,)
        files = list(db.execute('SELECT filename FROM frames WHERE id <= ?', cutoff)) if table == 'frames' else []
        db.execute(f'DELETE FROM {table} WHERE id <= ?', cutoff)
        return [r[0] for r in files]

    def _prune(self, db):
        db.execute('DELETE FROM events WHERE id IN (SELECT id FROM events WHERE timestamp < ? LIMIT 128)',
                   (time.time() - self.runtime_seconds,))
        for table, limit in (('actions', self.action_limit), ('steps', self.step_limit)):
            self._trim_count(db, table, limit)
        files = self._trim_count(db, 'frames', self.frame_limit)
        total = db.execute('SELECT COALESCE(SUM(size),0) FROM frames').fetchone()[0]
        budget_removed = 0
        while self.frame_bytes is not None and total > self.frame_bytes:
            row = db.execute('SELECT id,filename,size FROM frames ORDER BY id LIMIT 1').fetchone()
            db.execute('DELETE FROM frames WHERE id=?', (row[0],))
            files.append(row[1]); total -= row[2]; budget_removed += 1
        # Reuse freed pages. Size pressure may shorten retained event/step/
        # action history; record that explicitly instead of filling the disk.
        pages = db.execute('PRAGMA page_count').fetchone()[0]
        free = db.execute('PRAGMA freelist_count').fetchone()[0]
        pressure = (pages - free) * 4096 > self.database_bytes * .75
        if pressure:
            for table in ('events', 'steps', 'actions'):
                # A bounded transaction yields back to queued images instead of
                # deleting a quarter of a large table in one uninterrupted pass.
                db.execute(f'DELETE FROM {table} WHERE id IN (SELECT id FROM {table} ORDER BY id LIMIT 128)')
                db.commit()
        if budget_removed or pressure:
            self._insert(db, 'events', self._row('storage_budget_pruned', screenshots_removed=budget_removed,
                                               database_pressure=pressure))
        db.commit()
        # Commit index deletion before unlink; restart removes any orphans.
        for filename in files:
            (self.frames / filename).unlink(missing_ok=True)

    def _write(self):
        db = None
        item = None
        try:
            db = self._connect()
            last_summary = last_maintenance = time.monotonic()
            while not self.closing.is_set() or not self.queue.empty():
                try:
                    kind, item = self.queue.get(timeout=.1)
                except queue.Empty:
                    kind = None
                if kind == 'frame':
                    filename, frame, stamp = item
                    try:
                        if filename.endswith('.ppm'):
                            encoded = frame  # Exact QMP bytes; no second encode.
                        else:
                            import cv2
                            ok, encoded = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 90])
                            if not ok:
                                raise RuntimeError('Screenshot JPEG encoding failed')
                        temporary = self.frames / (filename + '.tmp')
                        with temporary.open('xb') as output:
                            output.write(encoded)
                        temporary.replace(self.frames / filename)
                        db.execute('INSERT INTO frames(timestamp,filename,size) VALUES (?,?,?)', (stamp, filename, len(encoded)))
                    finally:
                        self.frame_slots.release()
                elif kind is not None:
                    self._insert(db, kind, item)
                db.commit()
                now = time.monotonic()
                if now - last_summary >= self.summary_seconds:
                    with self._recent_lock:
                        counts = dict(self._counts); self._counts.clear()
                    self._insert(db, 'events', self._row('runtime_summary', counts=counts, queue_depth=self.queue.qsize(), dropped=dict(self.dropped)))
                    last_summary = now
                # Count bounds apply after EVERY insert, time expiry/space
                # reclamation are checked opportunistically by this same worker.
                if kind == 'frame':
                    files = self._trim_count(db, 'frames', self.frame_limit)
                    db.commit()
                    for filename in files:
                        (self.frames / filename).unlink(missing_ok=True)
                elif kind in {'actions', 'steps'}:
                    self._trim_count(db, kind, self.action_limit if kind == 'actions' else self.step_limit)
                if now - last_maintenance >= 5:
                    self._prune(db)
                    db.execute('PRAGMA wal_checkpoint(PASSIVE)')
                    db.execute('PRAGMA incremental_vacuum(256)')
                    last_maintenance = now
            self._prune(db)
            db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        except Exception as exc:
            self.error = exc
        finally:
            if db is not None:
                try: db.close()
                except Exception: pass
            while True:
                try: kind, _ = self.queue.get_nowait()
                except queue.Empty: break
                self.dropped[kind] += 1
                if kind == 'frame': self.frame_slots.release()

    def check(self):
        # Retained for callers of the original recorder API; never gates control.
        return None

    def close(self):
        self.closing.set()
        if self.thread is not None:
            try: self.thread.join(timeout=5)
            except Exception: pass

    def __enter__(self):
        digest = hashlib.sha256()
        root = Path(__file__).parent
        try:
            for source in sorted(root.rglob('*.py')):
                digest.update(str(source.relative_to(root)).encode())
                digest.update(source.read_bytes())
        except Exception:
            pass
        self.emit('session_started', python=sys.version.split()[0], pid=os.getpid(), source_sha256=digest.hexdigest(), recording_policy='best_effort',
                  retention=dict(runtime_hours=self.runtime_seconds / 3600,
                                 action_count=self.action_limit, screenshot_count=self.frame_limit,
                                 step_count=self.step_limit, screenshot_bytes=self.frame_bytes,
                                 database_bytes=self.database_bytes))
        return self

    def __exit__(self, kind, exc, tb):
        self.emit('session_finished', outcome='stopped' if isinstance(exc, KeyboardInterrupt) else 'error' if exc else 'completed',
                  error=exception_details(exc) if exc else None)
        self.close()


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Read flight recorder JSONL without starting the client or touching the VM')
    parser.add_argument('--root', type=Path, default=Path('/logs/flight'))
    parser.add_argument('--table', choices=('events', 'actions', 'steps', 'summary'), default='summary')
    args = parser.parse_args()
    with sqlite3.connect(f'file:{args.root / "recorder.sqlite3"}?mode=ro', uri=True) as db:
        if args.table == 'summary':
            result = {t: db.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0] for t in ('events', 'actions', 'steps', 'frames')}
            result['screenshot_bytes'] = db.execute('SELECT COALESCE(SUM(size),0) FROM frames').fetchone()[0]
            print(json.dumps(result))
        else:
            after = 0
            while True:
                # Finish each read before writing to a potentially slow pipe,
                # so exporting does not pin the live recorder's WAL forever.
                rows = db.execute(f'SELECT id,payload FROM {args.table} WHERE id>? ORDER BY id LIMIT 1000', (after,)).fetchall()
                if not rows:
                    break
                for after, payload in rows:
                    print(payload)


if __name__ == '__main__':
    main()
