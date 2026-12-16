"""Content-free signals. Application traffic and scrapes use separate listeners."""
from datetime import datetime, timezone
import json
import logging
import os
import re
import sys
from time import perf_counter

from opentelemetry import trace

from .settings import positive_env

tracer = trace.get_tracer("railbind")


def span(name):
    # SDK exception events may contain user data or upstream error messages.
    return tracer.start_as_current_span(name, record_exception=False, set_status_on_exception=False)


logger = logging.getLogger("railbind.events")


def configure_logging():
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.handlers = [handler]
    logger.setLevel(logging.INFO)
    logger.propagate = False
    # Third-party diagnostics can include request URLs and connection settings.
    for name in ("httpx", "httpcore", "psycopg", "psycopg.pool", "uvicorn.access"):
        source = logging.getLogger(name)
        source.handlers = [logging.NullHandler()]
        source.propagate = False


def emit(fields, level="INFO"):
    try:
        entry = {"service": "railbind", "schema": 1, "severity": level,
                 "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                 "mode": os.getenv("RB_MODE", "all"), **fields}
        context = trace.get_current_span().get_span_context()
        if context.is_valid:
            entry["otel_trace_id"] = format(context.trace_id, "032x")
            entry["otel_span_id"] = format(context.span_id, "016x")
        logger.info(json.dumps(entry, separators=(",", ":"), allow_nan=False))
    except Exception:
        # A stdout collector failure must never change a committed verdict.
        return


def _code(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_@.:-]{1,160}", value)


def audit_fields(kind, record):
    fields = {"event": kind}
    for key in ("site", "request_id", "trace_id", "target", "guardrail", "decision",
                "origin", "kind", "error", "shadow_decision", "shadow_guardrail", "sha256",
                "guardian", "guarded", "tool", "policy_scope", "comparison_id"):
        if _code(record.get(key)):
            fields[key] = record[key]
    ref = record.get("ref")
    if isinstance(ref, str) and all(_code(part) for part in ref.split(", ")):
        fields["ref"] = ref
    for key in ("at", "revision", "version", "ms", "model_called", "tool_called",
                "monitor_error", "simulation", "new_guardrail"):
        if type(record.get(key)) in (int, float, bool):
            fields[key] = record[key]
    for key in ("policy_versions", "policy_hits", "blocking_policies", "reason_codes",
                "new_policies", "shadow_codes"):
        if isinstance(record.get(key), list):
            fields[key] = [item for item in record[key] if _code(item)]
    if isinstance(record.get("assignments"), list):
        fields["assignments"] = [
            {"target": a["target"], "previous": a["previous"] if _code(a.get("previous")) else None,
             "policies": [v for v in a["policies"] if _code(v)]}
            for a in record["assignments"] if isinstance(a, dict) and _code(a.get("target"))
            and isinstance(a.get("policies"), list)]
    return fields


def audit(kind, record):
    emit(audit_fields(kind, record))


def audit_failure(store, record, stage):
    metrics = getattr(store, "telemetry", None)
    if metrics and metrics.enabled:
        metrics.errors.inc()
    fields = {"event": "audit_failure", "stage": stage}
    for key in ("trace_id", "request_id"):
        if _code(record.get(key)):
            fields[key] = record[key]
    if getattr(store, "site", None):
        fields["site"] = store.site.name
    emit(fields, "ERROR")


class Telemetry:
    def __init__(self, store, mode):
        self.store = store
        self.mode = mode
        self.enabled = "RB_METRICS_PORT" in os.environ
        self.server = None
        if not self.enabled:
            return
        from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram
        self.port = positive_env("RB_METRICS_PORT", 9090, 65535)
        self.registry = registry = CollectorRegistry()
        self.http = Counter("railbind_requests", "HTTP responses by status class.",
                            ["route", "status"], registry=registry)
        self.duration = Histogram("railbind_duration_seconds", "Server time through response headers.",
                                  ["route"], buckets=(.005, .01, .025, .05, .1, .25, .5, 1, 2, 5, 10, 30, 60, 120),
                                  registry=registry)
        self.decisions = Counter("railbind_decisions", "Committed decisions.",
                                 ["origin", "decision"], registry=registry)
        self.overload = Counter("railbind_overloads", "Concurrency limit rejections.", registry=registry)
        self.errors = Counter("railbind_audit_failures", "Failed decision, intent or management writes.", registry=registry)
        self.shadow = Counter("railbind_shadow", "Candidate outcomes by enforced outcome.",
                              ["decision", "candidate"], registry=registry)
        self.revision = Gauge("railbind_catalog_revision", "Last validated catalog.", registry=registry)
        self.ready = Gauge("railbind_ready", "Last readiness result.", registry=registry)
        if mode != "runtime":
            self.audit_gauges = {key: Gauge("railbind_audit_" + key, desc, registry=registry)
                                 for key, desc in {
                "pending": "Undelivered events, capped at 10001.",
                "oldest_seconds": "Age of the oldest undelivered event.",
                "retried": "Retried events among the oldest 10001 pending.",
                "unresolved": "MCP intents without a decision after 180s, capped at 101.",
                "hold": "Automatic retention suspended.",
                "sample_ok": "Last journal status sample succeeded.",
            }.items()}
        if store.pool:
            for key in ("pool_size", "pool_available", "requests_waiting"):
                Gauge(f"railbind_db_{key}", "PostgreSQL pool state.", registry=registry).set_function(
                    lambda k=key: store.pool.stats().get(k, 0))

    def sample_journal(self):
        try:
            values = self.store.audit_status()
            for key, gauge in self.audit_gauges.items():
                if key != "sample_ok":
                    gauge.set(values[key])
            self.audit_gauges["sample_ok"].set(1)
        except Exception:
            self.audit_gauges["sample_ok"].set(0)

    def start(self):
        if self.enabled:
            from prometheus_client import start_http_server
            self.server, self.thread = start_http_server(self.port, registry=self.registry)

    def close(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.thread.join(timeout=2)
            self.server = None

    def response(self, scope, status, start):
        path = getattr(scope.get("route"), "path", "")
        route = {"/v1/chat/completions": "chat", "/v1/evaluate": "evaluate",
                 "/v1/documents/chat": "documents", "/health": "health", "/live": "live"}.get(path)
        if route is None:
            route = "mcp" if path.startswith("/v1/mcp/") else "admin" if path.startswith("/api/") else "other"
        current = trace.get_current_span()
        current.set_attribute("railbind.route", route)
        current.set_attribute("http.response.status_code", status)
        current.set_attribute("railbind.mode", self.mode)
        if self.store.site:
            current.set_attribute("railbind.site", self.store.site.name)
        if status >= 500:
            current.set_status(trace.StatusCode.ERROR)
        if self.enabled:
            self.http.labels(route, f"{status // 100}xx").inc()
            self.duration.labels(route).observe(perf_counter() - start)
            if route == "health":
                self.ready.set(int(status == 200))

    def decision(self, event):
        if self.enabled:
            self.decisions.labels(event["origin"], event["decision"]).inc()
            if "shadow_decision" in event:
                self.shadow.labels(event["decision"], event["shadow_decision"]).inc()
