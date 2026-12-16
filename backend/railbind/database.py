"""Bounded PostgreSQL sessions per process. Never replay application statements."""
from threading import Lock

from .settings import positive_env


class WriterPool:
    def __init__(self):
        self.limit = positive_env("RB_DB_POOL_SIZE", 8, 64)
        self.wait = positive_env("RB_DB_POOL_TIMEOUT", 4, 30)
        self._lock = Lock()
        self._pool = None
        self._dsn = None

    def connection(self, dsn):
        from psycopg_pool import ConnectionPool

        with self._lock:
            if self._dsn != dsn:
                if self._pool:
                    self._pool.close()
                self._pool = ConnectionPool(
                    dsn, min_size=0, max_size=self.limit, max_waiting=self.limit * 4,
                    timeout=self.wait, max_idle=60, max_lifetime=600, reconnect_timeout=self.wait,
                    kwargs={"connect_timeout": 3, "gssencmode": "disable",
                            "target_session_attrs": "read-write", "options": "-c statement_timeout=5000"},
                    check=ConnectionPool.check_connection, open=True,
                )
                self._dsn = dsn
            return self._pool.connection()

    def close(self):
        with self._lock:
            if self._pool:
                self._pool.close()
                self._pool = self._dsn = None

    def stats(self):
        with self._lock:
            return self._pool.get_stats() if self._pool else {}
