"""Atomic snapshot replacement with bounded lifetime and fail-closed validation."""
import threading
from time import monotonic

from .catalog import compile_binding, validate_mode, validate_production
from .contracts import Fault
from .settings import positive_env


class Runtime:
    def __init__(self, store, cache=True):
        self.store = store
        self.cache = cache
        self.ttl = positive_env("RB_MAX_STALE_SECONDS", 30, 300)
        self._lock = threading.Lock()
        self._snapshot = None
        self._updated = 0.0
        self._checked = 0.0

    def snapshot(self):
        with self._lock:
            now = monotonic()
            if self.cache and self._snapshot and now-self._checked < min(2, self.ttl) and now-self._updated < self.ttl:
                return self._snapshot
            self._checked = now
            try:
                current = self.store.read()
            except Exception:
                if self.cache and self._snapshot and now-self._updated < self.ttl:
                    return self._snapshot
                raise Fault("CATALOG_UNAVAILABLE", 503) from None
            try:
                routes = {}
                for target in current["targets"]:
                    validate_mode(target["mode"], target["active"])
                    plan = compile_binding(current, target["active"])
                    if target["id"] in routes:
                        raise ValueError
                    if self.store.production:
                        validate_production(plan)
                    routes[target["id"]] = (target["mode"], plan)
                self._snapshot = (current["revision"], routes)
                self._updated = now
                return self._snapshot
            except Exception:
                self._snapshot = None
                raise Fault("INVALID_PACKAGE", 503) from None
