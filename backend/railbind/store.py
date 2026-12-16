"""One atomic catalog revision per publication. Events contain decision metadata only."""
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import os
import sqlite3
from .catalog import publish
from .contracts import Fault
from .site import configured_site
from .database import WriterPool
from . import journal
from .telemetry import emit

SCHEMA = 2
WORKSPACE = ":shared-v6:"
SEED = Path(__file__).with_name("seed.json").read_text(encoding="utf-8")


class Store:
    def __init__(self, dsn, tenant="local", production=False, *, initialize=True):
        self.dsn = str(dsn)
        self.production = production
        hold = os.getenv("RB_AUDIT_HOLD", "false")
        if hold not in ("true", "false"):
            raise ValueError("Invalid RB_AUDIT_HOLD")
        self.hold = hold == "true"
        self.telemetry = None
        self.tenant = tenant
        self.postgres = self.dsn.startswith(("postgresql://", "postgres://"))
        self.pool = WriterPool() if self.postgres else None
        self.marker = ("production:" if production else "development:") + tenant
        self.site = None
        try:
            if initialize:
                self._initialize()
            self.site = configured_site()
            if not initialize:
                self.check_schema()
        except Exception:
            self.close()
            raise

    def check_schema(self):
        """A serving replica can check readiness without running DDL."""
        try:
            with self.connect() as db:
                row = db.execute("SELECT owner, version FROM installation, rb_schema "
                                 "WHERE installation.id=1 AND rb_schema.id=1").fetchone()
                if row != (self.marker, SCHEMA):
                    raise ValueError
        except Exception:
            raise Fault("DATABASE_NOT_READY", 503) from None

    def _initialize(self):
        with self.connect() as db:
            if self.postgres:
                # Two containers can start before the catalog exists.
                db.execute("SELECT pg_advisory_xact_lock(77231401)")
            db.execute("CREATE TABLE IF NOT EXISTS catalog (id INTEGER PRIMARY KEY, rev INTEGER, body TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS events (trace TEXT PRIMARY KEY, ts BIGINT, body TEXT)")
            db.execute("CREATE INDEX IF NOT EXISTS events_ts ON events(ts DESC)")
            db.execute("CREATE TABLE IF NOT EXISTS installation (id INTEGER PRIMARY KEY, owner TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS drafts (actor TEXT, family TEXT, rev INTEGER, body TEXT, PRIMARY KEY(actor, family))")
            db.execute("CREATE TABLE IF NOT EXISTS legacy_catalog (rev INTEGER PRIMARY KEY, body TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS audit (revision INTEGER PRIMARY KEY, body TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS rb_schema (id INTEGER PRIMARY KEY, version INTEGER NOT NULL)")
            previous = db.execute("SELECT version FROM rb_schema WHERE id=1").fetchone()
            if previous and previous[0] not in (1, SCHEMA):
                raise RuntimeError("Unexpected schema version")
            marker = self.marker
            if not db.execute("SELECT owner FROM installation WHERE id=1").fetchone():
                if (self.production or self.tenant != "local") and db.execute("SELECT rev FROM catalog WHERE id=1").fetchone():
                    raise RuntimeError("Cannot adopt a pre-existing unscoped catalog")
                self.run(db, "INSERT INTO installation VALUES (1, ?) ON CONFLICT(id) DO NOTHING", (marker,))
            if db.execute("SELECT owner FROM installation WHERE id=1").fetchone()[0] != marker:
                raise RuntimeError("This database belongs to another tenant or environment")
            seed = json.loads(SEED)
            if self.production:
                seed.update(targets=[], models=[], mcp_servers=[])
            self.run(db, "INSERT INTO catalog VALUES (1, 1, ?) ON CONFLICT(id) DO NOTHING", (json.dumps(seed),))

            self._upgrade_catalog(db)
            journal.install(db)
            self.run(db, "INSERT INTO rb_schema VALUES (1, ?) ON CONFLICT(id) DO UPDATE SET version=excluded.version", (SCHEMA,))

    @contextmanager
    def _database(self):
        if self.postgres:
            import psycopg
            try:
                with self.pool.connection(self.dsn) as db:
                    yield db
            except psycopg.OperationalError:
                raise Fault("DATABASE_UNAVAILABLE", 503) from None
        else:
            db = sqlite3.connect(self.dsn, timeout=5)
            db.create_function("rb_sha256", 1, lambda raw: sha256(raw.encode()).hexdigest())
            try:
                with db:
                    yield db
            finally:
                db.close()

    def close(self):
        if self.pool:
            self.pool.close()

    def _site_catalog(self, db, *, known=None, metadata=False):
        # Validate installation, writer and content in the same statement. A hot
        # replica retrieves only a digest. Never trust a revision number alone.
        if self.postgres:
            digest = "encode(sha256(convert_to(c.body, 'UTF8')), 'hex')"
            writer = " AND NOT pg_is_in_recovery() AND current_setting('transaction_read_only')='off'"
        else:
            digest, writer = "rb_sha256(c.body)", ""
        body = "NULL" if metadata else "CASE WHEN c.rev <> ? THEN c.body END"
        sql = f"""SELECT i.owner, s.version, c.rev, {digest}, {body}
                  FROM installation i CROSS JOIN rb_schema s CROSS JOIN catalog c
                  WHERE i.id=1 AND s.id=1 AND c.id=1{writer}"""
        row = self.run(db, sql, () if metadata else (known or 0,)).fetchone()
        if not row or row[:2] != (self.marker, SCHEMA):
            raise Fault("DATABASE_NOT_READY", 503)
        revision, digest, raw = row[2:]
        self.site.observe_digest(revision, digest)
        return revision, raw, digest

    @contextmanager
    def connect(self, *, metrics=False):
        with self._database() as db:
            if metrics:
                db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ" if self.postgres else "BEGIN")
            if self.site:
                self._site_catalog(db, metadata=True)
            yield db

    def _upgrade_catalog(self, db):
        """Archive v0.5 configuration. Never apply pending actions or republish private drafts."""
        rev, raw = db.execute("SELECT rev, body FROM catalog WHERE id=1").fetchone()
        data = json.loads(raw)
        old = "pending" in data
        data.pop("pending", None)
        for entry in data.get("changes", []):
            if "actor" in entry or "author" in entry:
                # Prior approval IDs are unrelated to gateway request correlation.
                for field in ("actor", "author", "request_id"):
                    entry.pop(field, None)
                old = True
        for profile in data["models"] + data.get("mcp_servers", []):
            if "secret" in profile:
                profile.pop("secret")
                old = True
        for target in data["targets"]:
            if target["mode"] == "MCP":
                for binding in [target["active"], *target["history"]]:
                    if "tools" in binding:
                        binding.pop("tools")
                        binding["tool_guardrails"] = {}
                        old = True
        if old:
            self.run(db, "INSERT INTO legacy_catalog VALUES (?, ?) ON CONFLICT(rev) DO NOTHING", (rev, raw))
            data["revision"] = rev + 1
            self.run(db, "UPDATE catalog SET rev=?, body=? WHERE id=1 AND rev=?",
                     (rev + 1, json.dumps(data), rev))

    def run(self, db, sql, values):
        return db.execute(sql.replace("?", "%s") if self.postgres else sql, values)

    def read(self):
        return self.read_versioned()[0]

    def read_versioned(self, known=None):
        with self._database() as db:
            if self.site:
                rev, raw, digest = self._site_catalog(db, known=known)
                if known == rev:
                    return None, digest
            else:
                rev, raw = db.execute("SELECT rev, body FROM catalog WHERE id=1").fetchone()
                digest = None
        data = json.loads(raw)
        if self.site and (type(data.get("revision")) is not int or data["revision"] != rev):
            raise Fault("INVALID_PACKAGE", 503)
        if not self.production:
            # Restore localization markers for workspaces created before v0.2.
            seed = json.loads(SEED)
            data.setdefault("mcp_servers", seed["mcp_servers"])
            for group in ("policies","targets","models"):
                names = {row["id"].split("@")[0]:row["name"] for row in seed[group]}
                for row in data[group]:
                    if row["name"] == names.get(row["id"].split("@")[0]):
                        row.setdefault("builtin", True)
        return data, digest

    def change(self, command):
        draft = None
        if command.kind == "policy" and command.draft_version:
            draft = (WORKSPACE, command.family, command.draft_version)
        updated = publish(self.read(), command, self.production)
        if self.site:
            updated["changes"][0]["site"] = self.site.name
        return self._commit(updated, command.revision, draft)

    def _commit(self, updated, previous, draft=None):
        updated["changes"] = updated["changes"][:250]
        raw = json.dumps(updated)
        with self.connect() as db:
            result = self.run(db, "UPDATE catalog SET rev=?, body=? WHERE id=1 AND rev=?",
                              (updated["revision"], raw, previous))
            if result.rowcount != 1:
                raise Fault("STALE_REVISION", 409)
            if draft:
                self.remove_draft(db, draft)
                journal.draft_event(self, db, "published", draft[1], draft[2])
            self.run(db, "INSERT INTO audit VALUES (?, ?)", (updated["revision"], json.dumps(updated["changes"][0])))
            entry = journal.append(self, db, "catalog", updated["changes"][0])
        if self.site:
            self.site.committed(updated["revision"], raw)
        if self.production:
            emit(entry)
        return updated

    def intent(self, event):
        # A crash after this commit leaves evidence, never a retry instruction.
        record = {k: event[k] for k in ("trace_id", "request_id", "revision", "target", "tool",
                  "guardrail", "policy_versions", "policy_scope", "origin", "guarded") if k in event}
        record["at"] = journal.now_ms()
        if self.site:
            record["site"] = self.site.name
        with self.connect() as db:
            self.run(db, "INSERT INTO rb_inflight VALUES (?,?)", (record["trace_id"], record["at"]))
            entry = journal.append(self, db, "intent", record)
        if self.production:
            emit(entry)

    def record(self, event):
        if self.site:
            event["site"] = self.site.name
        with self.connect() as db:
            self.run(db, "INSERT INTO events VALUES (?, ?, ?)",
                     (event["trace_id"], event["at"], json.dumps(event)))

            entry = journal.append(self, db, "decision", event)
            if event.get("tool_called"):
                self.run(db, "DELETE FROM rb_inflight WHERE trace=?", (event["trace_id"],))
        if self.production:
            emit(entry)
        if self.telemetry:
            self.telemetry.decision(event)

    def events(self):
        with self.connect() as db:
            return [json.loads(row[0]) for row in db.execute("SELECT body FROM events ORDER BY ts DESC LIMIT 2000")]

    def expire(self, before):
        return journal.expire(self, before)

    def audit_status(self):
        return journal.status(self)

    def metrics(self, start, end, count, target=""):
        """Aggregate the whole period in SQL, including the nearest-rank p95."""
        get = (lambda k: f"(body::jsonb ->> '{k}')") if self.postgres else (
            lambda k: f"json_extract(body, '$.{k}')")
        code = "(body::jsonb -> 'reason_codes' ->> 0)" if self.postgres else (
            "json_extract(body, '$.reason_codes[0]')")
        clause = f"AND {get('target')} = ?" if target else ""
        params = [start, count, end-start, start, end] + ([target] if target else [])
        query = f"""
        WITH base AS (
          SELECT CAST(((ts - ?) * ?) / ? AS INTEGER) AS slot, {get("decision")} AS decision,
                 CAST({get("ms")} AS REAL) AS ms, {code} AS code, {get("target")} AS route
          FROM events WHERE ts >= ? AND ts < ? {clause}
        ), all_slots AS (
          SELECT * FROM base UNION ALL SELECT -1, decision, ms, code, route FROM base
        ), ranked AS (
          SELECT *, row_number() OVER (PARTITION BY slot ORDER BY ms) AS pos,
                 count(*) OVER (PARTITION BY slot) AS n FROM all_slots
        )
        SELECT slot, count(*), sum(CASE WHEN decision='allow' THEN 1 ELSE 0 END),
          sum(CASE WHEN decision='block' THEN 1 ELSE 0 END),
          min(CASE WHEN pos*100 >= n*95 THEN ms END), count(DISTINCT route)
        FROM ranked GROUP BY slot ORDER BY slot
        """
        reasons = f"""SELECT {code}, count(*) FROM events
                       WHERE ts >= ? AND ts < ? {clause} AND {get("decision")}='block'
                       GROUP BY 1 ORDER BY 2 DESC"""
        points = [{"total":0, "allowed":0, "blocked":0, "p95":0, "errors":0, "targets":0,
                   "time": start + i*(end-start)//count} for i in range(count+1)]
        with self.connect(metrics=True) as db:
            for idx,total,allow,block,p95,targets in self.run(db, query, params).fetchall():
                points[idx].update(total=total, allowed=allow, blocked=block, errors=total-allow-block,
                                   p95=round(float(p95), 2), targets=targets)
            overall = points.pop()
            overall["reasons"] = self.run(db, reasons, params[3:]).fetchall()
        return {"stats": overall, "points": points, "end": end}

    def drafts(self):
        with self.connect() as db:
            result = self.run(db,"SELECT body FROM drafts WHERE actor=? ORDER BY family", (WORKSPACE,))
            return [json.loads(row[0]) for row in result]

    def save_draft(self, body):
        data = body.model_dump()
        data.update(version=body.version+1)
        with self.connect() as db:
            if body.version == 0:
                written = self.run(db, "INSERT INTO drafts VALUES (?,?,?,?) ON CONFLICT(actor,family) DO NOTHING",
                                   (WORKSPACE,body.family,1,json.dumps(data)))
            else:
                written = self.run(db, "UPDATE drafts SET rev=?,body=? WHERE actor=? AND family=? AND rev=?",
                                   (data["version"],json.dumps(data),WORKSPACE,body.family,body.version))
            if written.rowcount != 1:
                raise Fault("STALE_REVISION",409)
            entry = journal.draft_event(self, db, "saved", body.family, data["version"])
        if self.production:
            emit(entry)
        return data

    def remove_draft(self, db, ref):
        deleted = self.run(db,"DELETE FROM drafts WHERE actor=? AND family=? AND rev=?",ref)
        if deleted.rowcount != 1:
            raise Fault("STALE_REVISION",409)

    def discard_draft(self, body):
        with self.connect() as db:
            self.remove_draft(db,(WORKSPACE,body.family,body.version))
            entry = journal.draft_event(self, db, "discarded", body.family, body.version)
        if self.production:
            emit(entry)
        return {"status":"ok"}
