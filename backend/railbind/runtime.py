"""Atomic snapshot replacement with bounded lifetime and fail-closed validation."""
import threading
from time import monotonic

from .catalog import compile_target, validate_production
from .contracts import Fault
from .settings import positive_env


class Runtime:
    def __init__(self, store, cache=True):
        self.store = store
        self.cache = cache
        self.ttl = positive_env("RB_MAX_STALE_SECONDS", 30, 300)
        self._lock = threading.Lock()
        self._snapshot = None
        self._digest = None
        self._updated = 0.0
        self._checked = 0.0

    def snapshot(self):
        if self.store.site:
            return self.fresh()[0]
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
            return self._compile(current, now)

    def fresh(self):
        """Check the writer for every site request, even with a compiled plan in memory."""
        try:
            with self._lock:
                known = self._snapshot[0] if self._snapshot else None
            current, digest = self.store.read_versioned(known)
        except Fault:
            raise
        except Exception:
            raise Fault("CATALOG_UNAVAILABLE", 503) from None
        # Network waits are outside the lock. A slower request must not evict a newer plan.
        with self._lock:
            if current is None:
                if not self._snapshot or self._snapshot[0] != known or digest != self._digest:
                    raise Fault("CATALOG_BEHIND", 503)
                return self._snapshot, digest
            if self._snapshot and current["revision"] < self._snapshot[0]:
                raise Fault("CATALOG_BEHIND", 503)
            if self._snapshot and digest == self._digest:
                return self._snapshot, digest
            snapshot = self._compile(current, monotonic())
            self._digest = digest
            return snapshot, digest

    def _compile(self, current, now):
        try:
            routes = {}
            for target in current["targets"]:
                if target.get("enabled", True) is False:
                    continue
                plan = compile_target(current, target)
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
