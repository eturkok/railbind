"""Per-process catalog checks for a site using the shared PostgreSQL writer."""
from hashlib import sha256
import os
import re
from threading import Lock

from .contracts import Fault
from .settings import positive_env


class Site:
    """Reject an older catalog and two different bodies for the same revision."""

    def __init__(self, name: str, minimum: int, digest: str | None = None):
        self.name = name
        self._floor = minimum
        self._digest = digest
        self._lock = Lock()

    def observe(self, revision: int, raw: str) -> str:
        return self.observe_digest(revision, sha256(raw.encode("utf-8")).hexdigest())

    def observe_digest(self, revision: int, digest: str) -> str:
        if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
            raise Fault("INVALID_PACKAGE", 503)
        with self._lock:
            if type(revision) is not int or revision < self._floor:
                raise Fault("CATALOG_BEHIND", 503)
            if revision == self._floor and self._digest and digest != self._digest:
                raise Fault("CATALOG_DIVERGED", 503)
            self._floor, self._digest = revision, digest
        return digest

    def committed(self, revision: int, raw: str) -> None:
        # Another request may have observed a later commit before this thread resumed.
        with self._lock:
            if revision > self._floor or (revision == self._floor and self._digest is None):
                self._floor = revision
                self._digest = sha256(raw.encode("utf-8")).hexdigest()


def configured_site() -> Site | None:
    name = os.getenv("RB_SITE_ID")
    if name is None:
        if "RB_MIN_CATALOG_REVISION" in os.environ or "RB_MIN_CATALOG_SHA256" in os.environ:
            raise ValueError("RB_MIN_CATALOG_REVISION requires RB_SITE_ID")
        return None
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", name):
        raise ValueError("RB_SITE_ID must be a lowercase DNS label")
    digest = os.getenv("RB_MIN_CATALOG_SHA256")
    if digest is not None and ("RB_MIN_CATALOG_REVISION" not in os.environ or not re.fullmatch("[0-9a-f]{64}", digest)):
        raise ValueError("A catalog pin requires a revision and a lowercase SHA-256")
    return Site(name, positive_env("RB_MIN_CATALOG_REVISION", 1, 2147483647), digest)
