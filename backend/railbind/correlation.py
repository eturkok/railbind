"""Gateway trace correlation only. No identity or authorization state."""
from contextvars import ContextVar
from uuid import UUID, uuid4

request_id: ContextVar[str | None] = ContextVar("request_id", default=None)


def correlation_id(value: str | None) -> str:
    if value and len(value) in (32, 36):
        try:
            return UUID(value).hex
        except ValueError:
            pass
    return uuid4().hex
