"""Private, count-bounded evidence and durable inbox. No credentials are stored."""
import base64
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import threading
import time
import uuid


def encoded(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


class PlannerStore:
    def __init__(self, root, config, *, memory_only=False):
        self.root, self.config = Path(root), config
        self.memory_only = memory_only
        self.assets = self.root / "artifacts"
        self.lock = threading.RLock()
        self.owner = None
        if not memory_only:
            self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
            self.assets.mkdir(mode=0o700, exist_ok=True)
            self.owner = (self.root / "owner.lock").open("a+b")
            try:
                if os.name == "posix":
                    import fcntl
                    fcntl.flock(self.owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
                else:
                    import msvcrt
                    self.owner.seek(0)
                    self.owner.write(b"0"); self.owner.flush(); self.owner.seek(0)
                    msvcrt.locking(self.owner.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                self.owner.close()
                raise RuntimeError("Another planner owns this log/state directory") from None
        self.db = sqlite3.connect(":memory:" if memory_only else self.root / "planner.sqlite3", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            PRAGMA synchronous=FULL;
            PRAGMA foreign_keys=ON;
            CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS rounds (
                id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, request_id TEXT UNIQUE NOT NULL,
                started REAL NOT NULL, finished REAL, status TEXT NOT NULL,
                request TEXT NOT NULL, response TEXT, result TEXT);
            CREATE TABLE IF NOT EXISTS artifacts (hash TEXT PRIMARY KEY, size INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS round_assets (
                round_id INTEGER REFERENCES rounds(id) ON DELETE CASCADE,
                hash TEXT REFERENCES artifacts(hash), PRIMARY KEY(round_id,hash));
            CREATE TABLE IF NOT EXISTS messages (
                seq INTEGER PRIMARY KEY AUTOINCREMENT, message_id TEXT UNIQUE NOT NULL,
                created REAL NOT NULL, kind TEXT NOT NULL, text TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending', round_id INTEGER);
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT, scope TEXT NOT NULL, kind TEXT NOT NULL,
                text TEXT NOT NULL, confidence TEXT NOT NULL, source_round INTEGER NOT NULL,
                created REAL NOT NULL, evidence TEXT,
                UNIQUE(scope,kind,text));
            CREATE TABLE IF NOT EXISTS memory_assets (
                memory_id INTEGER REFERENCES memories(id) ON DELETE CASCADE,
                hash TEXT REFERENCES artifacts(hash), PRIMARY KEY(memory_id,hash));
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT, created REAL NOT NULL, kind TEXT NOT NULL, payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS outbox (
                event_id TEXT PRIMARY KEY, created REAL NOT NULL, payload TEXT NOT NULL,
                delivered INTEGER NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0);
        """)
        self.db.execute(f"PRAGMA max_page_count={max(256, config.database_bytes // 4096)}")
        self.db.execute("PRAGMA journal_size_limit=4194304")
        self.db.execute("UPDATE rounds SET status='abandoned',finished=? WHERE status='pending'", (time.time(),))
        self.db.execute("UPDATE messages SET status='pending',round_id=NULL WHERE status='claimed'")
        self.db.commit()
        if os.name == "posix" and not memory_only:
            self.root.chmod(0o700); self.assets.chmod(0o700)
            for p in self.root.iterdir():
                if p.is_file(): p.chmod(0o600)
        if not memory_only:
            self.prune()

    @contextmanager
    def transaction(self):
        with self.lock:
            with self.db:
                yield self.db

    def state(self, key, default=None):
        with self.lock:
            row = self.db.execute("SELECT value FROM state WHERE key=?", (key,)).fetchone()
            return json.loads(row[0]) if row else default

    def save_state(self, key, value):
        with self.transaction() as db:
            db.execute("INSERT OR REPLACE INTO state VALUES (?,?)", (key, encoded(value)))

    def save_states(self, values):
        with self.transaction() as db:
            db.executemany("INSERT OR REPLACE INTO state VALUES (?,?)",[(k,encoded(v)) for k,v in values.items()])

    def _asset(self, data):
        digest = hashlib.sha256(data).hexdigest()
        path = self.assets / digest
        if not path.exists():
            temporary = self.assets / (digest + ".tmp")
            fd = os.open(temporary, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as output:
                output.write(data); output.flush(); os.fsync(output.fileno())
            temporary.replace(path)
        self.db.execute("INSERT OR IGNORE INTO artifacts VALUES (?,?)", (digest, len(data)))
        return digest

    def _manifest(self, value, hashes):
        if isinstance(value, list): return [self._manifest(v, hashes) for v in value]
        if isinstance(value, dict):
            return {k: self._manifest(v, hashes) for k, v in value.items()}
        if isinstance(value, str) and value.startswith("data:image/"):
            header, raw = value.split(",", 1)
            digest = self._asset(base64.b64decode(raw, validate=True))
            hashes.add(digest)
            return {"image_artifact": digest, "data_url_header": header}
        return value

    def begin_round(self, run_id, request, message_ids, *, round_id=None, request_id=None):
        with self.transaction() as db:
            hashes = set()
            manifest = self._manifest(request, hashes)
            request_id = request_id or uuid.uuid4().hex
            row = db.execute("INSERT INTO rounds(id,run_id,request_id,started,status,request) VALUES (?,?,?,?,'pending',?)",
                             (round_id, run_id, request_id, time.time(), encoded(manifest)))
            round_id = row.lastrowid
            db.executemany("INSERT INTO round_assets VALUES (?,?)", [(round_id, h) for h in hashes])
            for seq in message_ids:
                db.execute("UPDATE messages SET status='claimed',round_id=? WHERE seq=? AND status='pending'", (round_id, seq))
            return round_id, request_id

    def claim_messages(self, round_id, message_ids):
        with self.transaction() as db:
            db.executemany("UPDATE messages SET status='claimed',round_id=? WHERE seq=? AND status='pending'",
                           [(round_id, seq) for seq in message_ids])

    def settle_messages(self, round_id, accepted):
        with self.transaction() as db:
            if accepted:
                db.execute("UPDATE messages SET status='completed' WHERE round_id=? AND status='claimed'", (round_id,))
            else:
                db.execute("UPDATE messages SET status='pending',round_id=NULL WHERE round_id=? AND status IN ('claimed','completed')", (round_id,))

    def finish_round(self, round_id, status, response, result):
        with self.transaction() as db:
            db.execute("UPDATE rounds SET finished=?,status=?,response=?,result=? WHERE id=?",
                       (time.time(), status, encoded(response), encoded(result), round_id))
            if status == "accepted":
                db.execute("UPDATE messages SET status='completed' WHERE round_id=? AND status='claimed'", (round_id,))
            else:
                db.execute("UPDATE messages SET status='pending',round_id=NULL WHERE round_id=? AND status IN ('claimed','completed')", (round_id,))

    def enqueue_message(self, message_id, text, kind, *, state_updates=None):
        with self.transaction() as db:
            existing = db.execute("SELECT * FROM messages WHERE message_id=?", (message_id,)).fetchone()
            if existing:
                if existing["text"] != text or existing["kind"] != kind:
                    raise ValueError("message_id already belongs to different content")
                return dict(existing), False
            if db.execute("SELECT COUNT(*) FROM messages WHERE status IN ('pending','claimed')").fetchone()[0] >= 128:
                raise ValueError("Message inbox is full")
            cur = db.execute("INSERT INTO messages(message_id,created,kind,text) VALUES (?,?,?,?)",
                             (message_id, time.time(), kind, text))
            for key, value in (state_updates or {}).items():
                db.execute("INSERT OR REPLACE INTO state VALUES (?,?)", (key, encoded(value)))
            return dict(db.execute("SELECT * FROM messages WHERE seq=?", (cur.lastrowid,)).fetchone()), True

    def pending_messages(self):
        with self.lock:
            return [dict(r) for r in self.db.execute("SELECT * FROM messages WHERE status='pending' ORDER BY seq LIMIT 8")]

    def pending_intent(self):
        with self.lock:
            return [dict(r) for r in self.db.execute("SELECT * FROM messages WHERE status='pending' AND kind IN ('goal','constraint') ORDER BY seq LIMIT 128")]

    def prune_state(self):
        with self.transaction() as db:
            db.execute("DELETE FROM messages WHERE seq IN (SELECT seq FROM messages WHERE status='completed' AND seq NOT IN (SELECT seq FROM messages ORDER BY seq DESC LIMIT ?) ORDER BY seq LIMIT 128)",
                       (self.config.round_limit*8,))
            db.execute("DELETE FROM outbox WHERE delivered=1 AND event_id NOT IN (SELECT event_id FROM outbox ORDER BY created DESC LIMIT 1000)")

    def messages(self, after=0, limit=100):
        with self.lock:
            return [dict(r) for r in self.db.execute("SELECT * FROM messages WHERE seq>? ORDER BY seq LIMIT ?", (after, limit))]

    def event(self, kind, payload, *, event_id=None):
        with self.transaction() as db:
            return db.execute("INSERT INTO events(id,created,kind,payload) VALUES (?,?,?,?)",
                              (event_id, time.time(), kind, encoded(payload))).lastrowid

    def events(self, after=0, limit=100):
        with self.lock:
            return [dict(id=r["id"], created=r["created"], kind=r["kind"], payload=json.loads(r["payload"]))
                    for r in self.db.execute("SELECT * FROM events WHERE id>? ORDER BY id LIMIT ?", (after, limit))]

    def event_bounds(self):
        with self.lock:
            return tuple(self.db.execute("SELECT MIN(id),MAX(id) FROM events").fetchone())

    def round(self, round_id, *, hydrate=False):
        with self.lock:
            r = self.db.execute("SELECT * FROM rounds WHERE id=?", (round_id,)).fetchone()
            if not r: return None
            row = dict(r)
            for name in ("request", "response", "result"):
                row[name] = json.loads(row[name]) if row[name] else None
            if hydrate:
                def restore(v):
                    if isinstance(v, list): return [restore(x) for x in v]
                    if isinstance(v, dict):
                        if set(v) == {"image_artifact", "data_url_header"}:
                            data = (self.assets / v["image_artifact"]).read_bytes()
                            return v["data_url_header"] + "," + base64.b64encode(data).decode("ascii")
                        return {k: restore(x) for k, x in v.items()}
                    return v
                row["request"] = restore(row["request"])
            return row

    def rounds(self, before=None, limit=100):
        with self.lock:
            rows = self.db.execute("SELECT id,run_id,started,finished,status,result FROM rounds WHERE id<? ORDER BY id DESC LIMIT ?",
                                   (before if before is not None else 2**63-1, limit))
            return [dict(r, result=json.loads(r["result"]) if r["result"] else None) for r in rows]

    def remember(self, scope, item, source_round, evidence):
        with self.transaction() as db:
            db.execute("INSERT OR IGNORE INTO memories(scope,kind,text,confidence,source_round,created,evidence) VALUES (?,?,?,?,?,?,?)",
                       (scope, item["kind"], item["text"], item["confidence"], source_round, time.time(), encoded(evidence)))
            memory_id = db.execute("SELECT id FROM memories WHERE scope=? AND kind=? AND text=?",
                                   (scope, item["kind"], item["text"])).fetchone()[0]
            # A long-term experience keeps its evidence independently of the
            # short round ring. The memory count and shared byte budget bound it.
            digest = evidence.get('image_artifact')
            if digest:
                db.execute("INSERT OR IGNORE INTO memory_assets SELECT ?,hash FROM round_assets WHERE round_id=? AND hash=?",
                           (memory_id, source_round, digest))
            else:
                db.execute("INSERT OR IGNORE INTO memory_assets SELECT ?,hash FROM round_assets WHERE round_id=?",
                           (memory_id, source_round))
            db.execute("DELETE FROM memories WHERE id NOT IN (SELECT id FROM memories ORDER BY id DESC LIMIT ?)",
                       (self.config.memory_capacity,))

    def recall(self, scope, query):
        # Character bigrams work for Chinese without an embedding/GPU dependency.
        terms = set(query[i:i+2] for i in range(max(0, len(query)-1)) if query[i:i+2].strip())
        with self.lock:
            rows = [dict(r) for r in self.db.execute("SELECT * FROM memories WHERE scope=? ORDER BY id DESC LIMIT ?",
                                                    (scope, self.config.memory_capacity))]
        scored = [(sum(t in r["text"] for t in terms), r["id"], r) for r in rows]
        return [r for score, _, r in sorted(scored, key=lambda x: (x[0], x[1]), reverse=True)
                if score > 0][:self.config.memory_limit]

    def memory_frame(self, memory):
        evidence = json.loads(memory.get('evidence') or '{}')
        digest = evidence.get('image_artifact', '')
        if len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
            return None
        with self.lock:
            path = self.assets / digest
            if not path.is_file(): return None
            data = path.read_bytes()
        fields = ('frame_id', 'captured_at', 'observation_index', 'actor_session_id')
        if any(k not in evidence for k in fields): return None
        return {**{k: evidence[k] for k in fields}, 'source': 'long_term_memory_evidence',
                'data_url': 'data:image/jpeg;base64,' + base64.b64encode(data).decode('ascii')}

    def fault(self, event):
        with self.transaction() as db:
            db.execute("INSERT OR IGNORE INTO outbox(event_id,created,payload) VALUES (?,?,?)",
                       (event["event_id"], time.time(), encoded(event)))

    def pending_faults(self):
        with self.lock:
            return [dict(r, payload=json.loads(r["payload"])) for r in self.db.execute(
                "SELECT * FROM outbox WHERE delivered=0 ORDER BY created LIMIT 10")]

    def fault_attempt(self, event_id, delivered):
        with self.transaction() as db:
            db.execute("UPDATE outbox SET attempts=attempts+1,delivered=? WHERE event_id=?", (int(delivered), event_id))

    def prune(self):
        with self.transaction() as db:
            db.execute("DELETE FROM events WHERE created<?", (time.time()-self.config.runtime_hours*3600,))
            db.execute("DELETE FROM rounds WHERE status!='pending' AND id NOT IN (SELECT id FROM rounds ORDER BY id DESC LIMIT ?)",
                       (self.config.round_limit,))
            removed = memory_removed = 0
            pages = db.execute("PRAGMA page_count").fetchone()[0]
            free = db.execute("PRAGMA freelist_count").fetchone()[0]
            pressure = (pages-free)*4096 > self.config.database_bytes*.70
            if pressure:
                count = db.execute("SELECT COUNT(*) FROM rounds WHERE status!='pending'").fetchone()[0]
                db.execute("DELETE FROM rounds WHERE id IN (SELECT id FROM rounds WHERE status!='pending' ORDER BY id LIMIT ?)",
                           (max(1, count//4),))
                removed += max(1, count//4) if count else 0
                db.execute("DELETE FROM events WHERE id IN (SELECT id FROM events ORDER BY id LIMIT (SELECT COUNT(*)/4 FROM events))")
            def occupancy():
                return db.execute("SELECT COALESCE(SUM(size),0) FROM artifacts WHERE hash IN (SELECT hash FROM round_assets UNION SELECT hash FROM memory_assets)").fetchone()[0]
            while occupancy() > self.config.artifact_bytes:
                row = db.execute("SELECT id FROM rounds WHERE status!='pending' ORDER BY id LIMIT 1").fetchone()
                if not row:
                    old = db.execute("SELECT memory_id FROM memory_assets ORDER BY memory_id LIMIT 1").fetchone()
                    if not old: raise OSError("Active request exceeds screenshot storage budget")
                    db.execute("DELETE FROM memory_assets WHERE memory_id=?", (old[0],))
                    db.execute("UPDATE memories SET evidence=? WHERE id=?", (encoded({"retained": False, "reason": "storage_budget"}), old[0]))
                    memory_removed += 1
                    continue
                latest = db.execute("SELECT MAX(id) FROM rounds").fetchone()[0]
                if row[0] == latest:
                    # Preserve at least the currently published request. Release
                    # optional old memory images before refusing this budget.
                    old = db.execute("SELECT memory_id FROM memory_assets ORDER BY memory_id LIMIT 1").fetchone()
                    if not old: raise OSError("Latest request exceeds screenshot storage budget")
                    db.execute("DELETE FROM memory_assets WHERE memory_id=?", (old[0],))
                    db.execute("UPDATE memories SET evidence=? WHERE id=?", (encoded({'retained': False, 'reason': 'storage_budget'}), old[0]))
                    memory_removed += 1
                    continue
                db.execute("DELETE FROM rounds WHERE id=?", (row[0],)); removed += 1
            # No kept request may reference a removed image. State/memory are separate.
            stale = [r[0] for r in db.execute("SELECT hash FROM artifacts WHERE hash NOT IN (SELECT hash FROM round_assets UNION SELECT hash FROM memory_assets)")]
            db.executemany("DELETE FROM artifacts WHERE hash=?", [(h,) for h in stale])
            # Retain a bounded consumed-message audit independently of round pruning.
            db.execute("DELETE FROM messages WHERE status='completed' AND seq NOT IN (SELECT seq FROM messages ORDER BY seq DESC LIMIT ?)",
                       (self.config.round_limit*8,))
            db.execute("DELETE FROM outbox WHERE delivered=1 AND event_id NOT IN (SELECT event_id FROM outbox ORDER BY created DESC LIMIT 1000)")
            if removed or memory_removed or pressure:
                db.execute("INSERT INTO events(created,kind,payload) VALUES (?,?,?)",
                           (time.time(), "storage_budget_pruned", encoded({"rounds_removed": removed, 'memory_evidence_removed': memory_removed})))
        with self.lock:
            indexed = {r[0] for r in self.db.execute("SELECT hash FROM artifacts")}
            for path in self.assets.iterdir():
                if path.is_file() and path.name not in indexed:
                    path.unlink()
            self.db.execute("PRAGMA wal_checkpoint(PASSIVE)")

    def close(self):
        with self.lock:
            self.db.close()
            if self.owner is not None:
                self.owner.close()
