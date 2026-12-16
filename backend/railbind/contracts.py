"""Wire contracts for the runtime and the development console."""
from typing import Annotated, Literal
from pydantic import BaseModel, PrivateAttr, ConfigDict, Field, StringConstraints, model_validator

from .functions import Proposal, Tool, ToolResult, checked_text, validate_history
from .rules import Code, MAX_RULES, RULES, Stage

Route = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{1,47}$")]
Text = Annotated[str, StringConstraints(min_length=1, max_length=32000, pattern=r"\S")]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=64)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class AuditLookup(Strict):
    identifier: str = Field(pattern=r"^[a-f0-9]{32}$")


class Check(Strict):
    target: Route
    stage: Stage
    text: Text


class Message(Strict):
    role: Literal["system", "user", "assistant"]
    content: Text


class Chat(Strict):
    model: Route
    messages: list[Message | Proposal | ToolResult] = Field(min_length=1, max_length=32)
    stream: bool = False
    tools: list[Tool] | None = Field(default=None, min_length=1, max_length=32)
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, ge=1, le=8192)

    @model_validator(mode="after")
    def valid_messages(self):
        validate_history(self.messages, self.tools or [])
        if self.tools:
            data = self.model_dump(exclude_none=True)
            checked_text(data["messages"], data["tools"])
        elif sum(len(m.content) for m in self.messages) > 64000:
            raise ValueError("invalid messages")
        return self


class Rule(Strict):
    code: Code
    stage: Stage
    action: Literal["block", "monitor"]

    @model_validator(mode="after")
    def valid_stage(self):
        if self.stage not in RULES[self.code].stages:
            raise ValueError("invalid stage")
        return self


Version = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{1,47}@[1-9][0-9]{0,9}$")]
Example = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class Instruction(Strict):
    text: str = Field(min_length=5, max_length=2000, pattern=r"\S")
    stages: list[Stage] = Field(min_length=1, max_length=3)
    action: Literal["block", "monitor"]
    allow_example: Example | None = None
    block_example: Example | None = None

    @model_validator(mode="after")
    def check_examples(self):
        if len(set(self.stages)) != len(self.stages) or len(self.text.strip()) < 5:
            raise ValueError("invalid instruction")
        if self.allow_example and self.allow_example == self.block_example:
            raise ValueError("conflicting examples")
        return self


ToolName = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_.-]{1,128}$")]


class DocumentChat(Strict):
    model: Route
    text: Text
    document: str = Field(min_length=1, max_length=6990508)
    file_type: Literal["txt", "pdf"]
    language: Literal["en", "tr"] = "en"


class Binding(Strict):
    embedding: Route | None = None
    guardrail: Version | None = None
    policies: list[Version] = Field(default_factory=list, max_length=12)
    guardian: Route
    guarded: Route
    # None for LLMs. An empty mapping applies the default policy to every MCP tool.
    tool_guardrails: dict[ToolName, Version] | None = Field(default=None, max_length=128)

    @model_validator(mode="after")
    def check_selection(self):
        if not self.guardrail and not self.policies:
            raise ValueError("select a guardrail or policies")
        return self


class Profile(Strict):
    id: Route
    name: Name
    role: Literal["Guarded", "Guardian", "Embedding"]
    profile: Literal["chat", "classifier", "json-chat", "embedding"]
    model: str = Field(pattern=r"^[a-zA-Z0-9_./:-]{1,100}$")
    url: str = Field(max_length=300)
    timeout: int = Field(ge=100, le=60000)
    threshold: float = Field(default=0.5, ge=0, le=1)
    thresholds: dict[Code, Annotated[float, Field(ge=0, le=1)]] = Field(default_factory=dict)
    label_field: str = Field(default="label", pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
    score_field: str = Field(default="score", pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
    label_map: dict[Annotated[str, StringConstraints(min_length=1, max_length=64)], Code | Literal["SAFE"]] = Field(
        default_factory=dict, max_length=32)


    @model_validator(mode="after")
    def role_matches(self):
        if self.label_field == self.score_field:
            raise ValueError("different keys required")
        if self.label_map and ("SAFE" not in self.label_map.values() or len(set(self.label_map.values()))<2):
            raise ValueError("require a safe label and at least one violation")
        if self.profile != "classifier" and (self.label_field != "label" or self.score_field != "score" or self.label_map):
            raise ValueError("mapping requires a classifier")
        if self.profile not in {"Guarded": ["chat"], "Guardian": ["classifier", "json-chat"],
                                "Embedding": ["embedding"]}[self.role]:
            raise ValueError("profile mismatch")
        return self


class Change(Strict):
    revision: int = Field(ge=1)


class PolicySpec(Strict):
    family: Route
    name: Name
    category: Name = "General"
    rules: list[Rule] = Field(default_factory=list, max_length=MAX_RULES)
    instruction: Instruction | None = None

    @model_validator(mode="after")
    def require_checks(self):
        if not self.rules and not self.instruction:
            raise ValueError("provide an instruction or at least one rule")
        return self


class AddPolicy(Change, PolicySpec):
    draft_version: int | None = Field(default=None, ge=1)
    kind: Literal["policy"]


class AddGuardrail(Change):
    kind: Literal["guardrail"]
    family: Route
    name: Name
    policies: list[Version] = Field(min_length=1, max_length=12)


class AddModel(Change):
    kind: Literal["model"]
    model: Profile


class McpServer(Strict):
    id: Route
    name: Name
    profile: Literal["mcp"] = "mcp"
    protocol: Literal["2026-07-28", "2025-11-25"] = "2026-07-28"
    url: str = Field(min_length=10, max_length=300)
    timeout: int = Field(default=10000, ge=100, le=60000)


class AddMcp(Change):
    kind: Literal["mcp"]
    server: McpServer
    # Filled only by the server-side discovery handler. Never accept client-supplied schemas.
    _discovered: list[dict] = PrivateAttr(default_factory=list)


class AddTarget(Change):
    kind: Literal["target"]
    target: Route
    name: Name
    mode: Literal["AI Gateway", "MaaS", "Proxy", "Karar API’si", "MCP"]
    binding: Binding


class Bind(Change):
    kind: Literal["bind"]
    target: Route
    binding: Binding


class Rollback(Change):
    kind: Literal["rollback"]
    target: Route


class Trial(Strict):
    target: Route
    text: Text
    candidate: Binding | None = None
    tool: ToolName | None = None
    sample_result: Text | None = None
    use_source: bool = False
    language: Literal["en", "tr"] = "en"
    embedding: Route | None = None
    document: str | None = Field(default=None, min_length=1, max_length=6990508)
    file_type: Literal["txt", "pdf"] | None = None

    @model_validator(mode="after")
    def complete_document(self):
        if self.document is not None:
            if not self.embedding or not self.file_type or self.use_source:
                raise ValueError("document requires an embedding profile and a type")
        elif self.file_type is not None or self.embedding is not None:
            raise ValueError("document required")
        return self

    revision: int = Field(ge=1)


class Decision(Strict):
    decision: Literal["allow", "block"]
    reason_codes: list[Code | Annotated[str, StringConstraints(pattern=r"^POLICY:[a-z][a-z0-9-]{1,47}@[1-9][0-9]{0,9}$")]]
    policy_versions: list[str]
    trace_id: str


class Fault(Exception):
    def __init__(self, code: str, status: int = 422, trace: str | None = None):
        self.code, self.status, self.trace = code, status, trace
        super().__init__(code)


class Batch(Change):
    kind: Literal["batch"]
    targets: list[Route] = Field(min_length=2, max_length=50)
    binding: Binding

    @model_validator(mode="after")
    def unique_targets(self):
        if len(set(self.targets)) != len(self.targets):
            raise ValueError("duplicate targets")
        return self


class Shadow(Change):
    kind: Literal["shadow"]
    target: Route
    guardrail: Version | None
    percent: int = Field(default=100, ge=1, le=100)


class RouteStatus(Change):
    kind: Literal["route_status"]
    target: Route
    enabled: bool


class RefreshMcp(Change):
    kind: Literal["refresh_mcp"]
    server_id: Route
    expected_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    _discovered: list[dict] = PrivateAttr(default_factory=list)


class Archive(Change):
    kind: Literal["archive"]
    policy: Version
    archived: bool


class PortablePolicy(PolicySpec):
    version: int = Field(ge=1, le=2147483647)


class Bundle(Strict):
    apiVersion: Literal["railbind/v1"]
    family: Route
    version: int = Field(ge=1, le=2147483647)
    name: Name
    policies: list[PortablePolicy] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def unique_families(self):
        if len({p.family for p in self.policies}) != len(self.policies):
            raise ValueError("conflicting policy versions")
        return self


class Promote(Change):
    kind: Literal["promote"]
    bundle: Bundle
    targets: list[Route] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def unique_routes(self):
        if len(set(self.targets)) != len(self.targets):
            raise ValueError("duplicate target")
        return self


Action = Annotated[Promote | Archive | Shadow | RouteStatus | RefreshMcp | AddPolicy | AddGuardrail | AddMcp | AddTarget | AddModel | Bind | Rollback | Batch, Field(discriminator="kind")]


class Draft(PolicySpec):
    version: int = Field(default=0, ge=0)


class DraftRef(Strict):
    family: Route
    version: int = Field(ge=1)
