"""Content-free signals. Application traffic and scrapes use separate listeners."""
import json
import logging
import os
from time import perf_counter

from opentelemetry import trace

from .settings import positive_env

tracer = trace.get_tracer("railbind")


def span(name):
    # SDK exception events may contain user data or upstream error messages.
    return tracer.start_as_current_span(name, record_exception=False, set_status_on_exception=False)


def audit_fields(kind, record):
    keys = ("at", "site", "request_id", "trace_id", "revision", "target", "guardrail",
            "policy_versions", "decision", "origin", "model_called", "tool_called", "kind", "ref",
            "policy_hits", "blocking_policies", "reason_codes", "error", "shadow_decision", "shadow_guardrail", "ms", "sha256", "assignments", "new_policies")
    fields = {key: record[key] for key in keys if key in record}
    return {"event": kind, **fields}


def audit(kind, record):
    # Uvicorn's configured application logger goes to the cluster log collector.
    logging.getLogger("uvicorn.error").info(json.dumps(audit_fields(kind, record), separators=(",", ":")))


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
        self.errors = Counter("railbind_audit_failures", "Failed decision commits.", registry=registry)
        self.shadow = Counter("railbind_shadow", "Candidate outcomes by enforced outcome.",
                              ["decision", "candidate"], registry=registry)
        self.revision = Gauge("railbind_catalog_revision", "Last validated catalog.", registry=registry)
        self.ready = Gauge("railbind_ready", "Last readiness result.", registry=registry)
        if store.pool:
            for key in ("pool_size", "pool_available", "requests_waiting"):
                Gauge(f"railbind_db_{key}", "PostgreSQL pool state.", registry=registry).set_function(
                    lambda k=key: store.pool.stats().get(k, 0))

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
