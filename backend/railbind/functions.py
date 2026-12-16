"""Strict chat function proposals. Only a gateway can dispatch a tool."""
import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .wire_json import decode

Name = Annotated[str, StringConstraints(pattern="^[A-Za-z0-9_-]{1,64}$")]
CallId = Annotated[str, StringConstraints(pattern="^[A-Za-z0-9_-]{1,128}$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Definition(Strict):
    name: Name
    description: str | None = Field(default=None, max_length=2048)
    parameters: dict
    strict: bool | None = None

    @model_validator(mode="after")
    def object_schema(self):
        if self.parameters.get("type") != "object":
            raise ValueError("expected object parameters")
        return self


class Tool(Strict):
    type: Literal["function"]
    function: Definition


class Arguments(Strict):
    name: Name
    arguments: str = Field(min_length=2, max_length=32000)

    @model_validator(mode="after")
    def object_arguments(self):
        try:
            if not isinstance(decode(self.arguments), dict):
                raise ValueError
        except (RecursionError, OverflowError, ValueError, UnicodeError):
            raise ValueError("expected unambiguous object arguments") from None
        return self


class Call(Strict):
    type: Literal["function"]
    id: CallId
    function: Arguments


class Proposal(Strict):
    role: Literal["assistant"]
    content: str | None = Field(default=None, max_length=32000)
    tool_calls: list[Call] = Field(min_length=1, max_length=16)


class ToolResult(Strict):
    role: Literal["tool"]
    tool_call_id: CallId
    content: str = Field(min_length=1, max_length=32000)


def validate_calls(proposal, allowed, seen):
    pending = set()
    for call in proposal.tool_calls:
        if call.function.name not in allowed or call.id in seen:
            raise ValueError("invalid function proposal")
        pending.add(call.id)
        seen.add(call.id)
    return pending


def validate_history(messages, tools):
    allowed = {t.function.name for t in tools}
    if len(allowed) != len(tools):
        raise ValueError("duplicate function")
    pending, seen = set(), set()
    for message in messages:
        if isinstance(message, ToolResult):
            if message.tool_call_id not in pending:
                raise ValueError("orphan tool result")
            pending.remove(message.tool_call_id)
        elif pending:
            raise ValueError("missing tool result")
        elif isinstance(message, Proposal):
            pending = validate_calls(message, allowed, seen)
    if pending or messages[-1].role not in ("tool", "user"):
        raise ValueError("incomplete chat turn")


def checked_text(messages, tools):
    """Include decoded JSON values so string escapes cannot hide argument text."""
    normalized = []
    for message in messages:
        item = dict(message)
        if "tool_calls" in item:
            item["tool_calls"] = [{"id": call["id"], "name": call["function"]["name"],
                                   "arguments": decode(call["function"]["arguments"])}
                                  for call in item["tool_calls"]]
        normalized.append(item)
    payload = {"messages": normalized, "tools": tools}
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    if len(text) > 64000:
        raise ValueError("function context too large")
    return text
