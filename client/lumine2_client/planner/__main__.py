"""Read/export planner evidence without starting a model, client or VM."""
import argparse
from contextlib import ExitStack
import base64
import json
import os
from pathlib import Path
import shutil
import sqlite3
from urllib.parse import quote


def inspect(root, *, table="summary", round_id=None, hydrate=False, export=None):
    root = Path(root).resolve()
    with ExitStack() as stack:
        def opened(path):
            connection = sqlite3.connect('file:'+quote(str(path))+'?mode=ro', uri=True)
            connection.row_factory = sqlite3.Row
            stack.callback(connection.close)
            return connection
        db = opened(root/'planner.sqlite3') if (root/'planner.sqlite3').is_file() else None
        state_path = root/'state'/'planner.sqlite3'
        state = opened(state_path) if state_path.is_file() else db
        if state is None: raise ValueError('No retained planner state or evidence')
        if round_id is not None:
            if db is None: raise ValueError('No retained round evidence')
            row = db.execute("SELECT * FROM rounds WHERE id=?", (round_id,)).fetchone()
            if row is None: raise ValueError("Round is outside the retained range")
            result = dict(row)
            for key in ("request", "response", "result"):
                result[key] = json.loads(result[key]) if result[key] else None
            assets = [r[0] for r in db.execute("SELECT hash FROM round_assets WHERE round_id=?", (round_id,))]
            if hydrate:
                def restore(value):
                    if isinstance(value, list): return [restore(x) for x in value]
                    if isinstance(value, dict):
                        if set(value) == {"image_artifact", "data_url_header"}:
                            data = (root / "artifacts" / value["image_artifact"]).read_bytes()
                            return value["data_url_header"] + "," + base64.b64encode(data).decode("ascii")
                        return {k: restore(v) for k, v in value.items()}
                    return value
                result["request"] = restore(result["request"])
            if export is not None:
                destination = Path(export)
                destination.mkdir(mode=0o700, parents=False, exist_ok=False)
                image_dir = destination / "artifacts"
                image_dir.mkdir(mode=0o700)
                for digest in assets:
                    target = image_dir / digest
                    shutil.copyfile(root / "artifacts" / digest, target)
                    if os.name == "posix": target.chmod(0o600)
                target = destination / "round.json"
                fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as output:
                    json.dump(result, output, ensure_ascii=False, indent=2)
                return {"exported_round": round_id, "images": len(assets), "directory": str(destination)}
            return result
        if export is not None or hydrate:
            raise ValueError("--export/--hydrate require --round")
        if table == "summary":
            result = {name: (db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0] if db else 0)
                      for name in ("rounds", "events", "artifacts")}
            result.update({name: state.execute(f'SELECT COUNT(*) FROM {name}').fetchone()[0] for name in ('memories','messages')})
            result['evidence_available'] = db is not None
            result["pending_faults"] = state.execute("SELECT COUNT(*) FROM outbox WHERE delivered=0").fetchone()[0]
            result["artifact_bytes"] = db.execute("SELECT COALESCE(SUM(size),0) FROM artifacts").fetchone()[0] if db else 0
            result["operation_intent"] = state.execute("SELECT value FROM state WHERE key='operation_intent'").fetchone()
            result["operation_intent"] = json.loads(result["operation_intent"][0]) if result["operation_intent"] else None
            return result
        if table not in {"rounds", "events", "outbox", "messages"}: raise ValueError("Unknown table")
        if table in {'outbox','messages'}: db = state
        if db is None: return []
        rows = []
        for row in db.execute(f"SELECT * FROM {table} ORDER BY rowid DESC LIMIT 100"):
            item = dict(row)
            for key in ("payload", "request", "response", "result"):
                if key in item and item[key]: item[key] = json.loads(item[key])
            rows.append(item)
        return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Private per-scope planner directory")
    parser.add_argument("--table", choices=("summary", "rounds", "events", "outbox", "messages"), default="summary")
    parser.add_argument("--round", type=int, dest="round_id")
    parser.add_argument("--hydrate", action="store_true", help="Restore exact inline image bytes in the request")
    parser.add_argument("--export", type=Path, help="Write a single round and its images into a new private directory")
    args = parser.parse_args(argv)
    try:
        result = inspect(args.root, table=args.table, round_id=args.round_id, hydrate=args.hydrate, export=args.export)
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f"Evidence inspection failed: {type(exc).__name__}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__": main()
