"""Stream a UTC day of decision and publication metadata to an operator-controlled archive."""
import argparse
from contextlib import closing
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from railbind.settings import verify_database
from railbind.telemetry import audit_fields
from railbind.wire_json import decode


def rows(conn, tenant, day):
    """One read-only snapshot. A later insert may require re-exporting an overlapping window."""
    start = int(datetime.combine(day, time.min, timezone.utc).timestamp() * 1000)
    end = start + 86_400_000
    conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
    if conn.execute("SELECT owner FROM installation WHERE id=1").fetchone() != ("production:" + tenant,):
        raise ValueError("installation mismatch")
    queries = (
        ("decision", "SELECT body FROM events WHERE ts >= %s AND ts < %s ORDER BY ts, trace"),
        ("catalog", """SELECT body FROM audit WHERE (body::jsonb->>'at')::bigint >= %s
                       AND (body::jsonb->>'at')::bigint < %s ORDER BY revision"""),
    )
    for kind, sql in queries:
        with conn.cursor(name="export_" + kind) as cursor:
            cursor.itersize = 500
            cursor.execute(sql, (start, end))
            for (raw,) in cursor:
                yield kind, decode(raw)


def write_archive(destination, day, tenant, source):
    destination = destination.resolve()
    if destination.exists():
        raise ValueError("Use a new destination")
    counts = {"catalog": 0, "decision": 0}
    digest = sha256()
    with TemporaryDirectory(dir=destination.parent) as folder:
        root = Path(folder)
        with (root / "events.jsonl").open("xb") as output:
            for kind, record in source:
                fields = audit_fields(kind, record)
                key = "trace_id" if kind == "decision" else "revision"
                if not fields.get(key) or type(fields.get("at")) is not int:
                    raise ValueError("invalid event")
                line = (json.dumps(fields, sort_keys=True, separators=(",", ":")) + "\n").encode()
                output.write(line)
                digest.update(line)
                counts[kind] += 1
            output.flush()
            os.fsync(output.fileno())
        manifest = {"format": "railbind-audit/v1", "date_utc": day.isoformat(), "tenant": tenant,
                    "counts": counts, "sha256": digest.hexdigest()}
        (root / "manifest.json").write_text(json.dumps(manifest, sort_keys=True) + "\n")
        root.rename(destination)
    return manifest


def verify_archive(root):
    manifest = decode((root / "manifest.json").read_bytes())
    counts = {"catalog": 0, "decision": 0}
    digest = sha256()
    with (root / "events.jsonl").open("rb") as data:
        for line in data:
            counts[decode(line)["event"]] += 1
            digest.update(line)
    if (manifest["format"] != "railbind-audit/v1" or counts != manifest["counts"]
            or digest.hexdigest() != manifest["sha256"]):
        raise ValueError("archive mismatch")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("export", "verify"))
    parser.add_argument("directory", type=Path)
    parser.add_argument("--day", type=date.fromisoformat)
    parser.add_argument("--tenant")
    args = parser.parse_args()
    if args.action == "export":
        today = datetime.now(timezone.utc).date()
        if not args.tenant or not args.day or args.day > today - timedelta(days=1):
            parser.error("Provide a completed UTC day and --tenant")
        dsn = os.environ["RB_AUDIT_DSN"]
        verify_database(dsn)
        with closing(psycopg.connect(dsn, connect_timeout=5, gssencmode="disable",
                                     target_session_attrs="read-write")) as conn:
            write_archive(args.directory, args.day, args.tenant, rows(conn, args.tenant, args.day))
    print(json.dumps(verify_archive(args.directory), sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (psycopg.Error, KeyError, OSError, ValueError, TypeError):
        raise SystemExit("Audit export or verification failed. Check scope, TLS, output and manifest.") from None
