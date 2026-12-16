# RailBind architecture

RailBind uses one Python codebase with separately deployable management, runtime and document processes. Developers can run management and runtime in one loopback process. Gateways handle all authentication, authorization, quotas and approvals before forwarding requests. The React client uses a same-origin management gateway. RailBind has no user store, identity introspection, target credentials or tool access lists. Request IDs correlate operations to gateway audit records.

## Request paths

The AI Gateway handles model traffic. The MCP Gateway handles tool discovery and calls. A single gateway can serve both roles if it enforces the appropriate access rules for each route.

| Path | Responsibility | Persistent data |
| --- | --- | --- |
| AI Gateway → runtime → Guardian → Guarded → Guardian | Check input, generate once and inspect the output before returning it | Decision metadata |
| MCP Gateway → runtime → Guardian → MCP tool → Guardian | Select the guardrail, inspect arguments and filter the result | Decision metadata and discovered tool name |
| Gateway → runtime decision endpoint | Evaluate one stage. The gateway enforces each content decision | Decision metadata |
| Management gateway → admin → catalog | Create a version and publish an atomic revision | Catalog, shared drafts and revision audit |
| Management gateway → Playground → optional worker → models | Evaluate active and candidate bindings from the same revision | Separate traces linked by comparison ID |

The runtime loads a compiled policy snapshot and keeps it throughout one request. A catalog update only affects future requests. Each policy family contributes at most one version. When two rules overlap at the same stage, block wins over monitor. An input block stops generation. An output block suppresses the answer. A failed mandatory check stops the request.

## Audit path

[Journal](../backend/railbind/journal.py) projects and persists metadata inside the caller's transaction. [Relay](../backend/railbind/relay.py) leases batches in a separate process, verifies per-event acknowledgements and has no model, tool or catalog privileges. [Audit operations](AUDIT.md) explains delivery, holds, failure recovery and the schema 2 migration.

## Active-active sites

[Multi-DC deployments](MULTI_DC.md) run the gateway and runtime paths independently in each cluster. They share one writable catalog and event store. Each transaction checks the installation marker. A site compares the current writer digest before dispatch, downloads changed catalogs and rejects a lower revision or different content at an observed revision. Database promotion and traffic steering belong to the infrastructure.

## Policy lifecycle

A policy version contains a category and built-in checks, a written instruction or both. A named guardrail pins up to 12 policy versions and has no model dependency. A target binds one Guardian to a protected LLM or MCP server. Existing direct policy selections remain valid. Publishing a new policy or guardrail never moves a route’s existing pins. A validated assignment takes effect on the next catalog refresh. Rollback restores its predecessor. [Migration details](OPERATIONS.md) cover pre-0.6 databases.

[policy_judge.py](../backend/railbind/policy_judge.py) receives just the applicable instructions for a stage. The Guardian receives the policy and examples in the system message and the evaluated text as JSON in the user message. The application validates the exact set of verdicts and applies the action from the pinned version. Guarded generation never sees the operator's policy instruction. [policies.ts](../web/src/policies.ts) holds the editor templates and category display logic. The offline edition emulates decisions with exact examples and never performs inference.

## MCP boundary

The binding field `guarded` resolves to an MCP server when `tool_guardrails` is a mapping. An empty mapping applies the route default to every tool. A per-tool guardrail replaces that default entirely, including its policy versions. The Guardian and destination remain fixed. Both route and overrides must pass production checks. A missing override always uses the default. Mixed LLM/MCP bulk updates are rejected before publication.

[mcp_gateway.py](../backend/railbind/mcp_gateway.py) adapts JSON-RPC and returns the full discovery snapshot. The upstream-facing [MCP client](../backend/railbind/mcp_client.py) pins the HTTPS destination. [mcp_checks.py](../backend/railbind/mcp_checks.py) applies the decision engine to tool arguments and results. A Playground rehearsal requires a sample result and never invokes the tool. Tool access and filtering of discovery responses belong to the external MCP gateway.

## Code boundaries

- [api.py](../backend/railbind/api.py) composes middleware, request correlation and routers. [management.py](../backend/railbind/management.py) handles the shared catalog. [inference.py](../backend/railbind/inference.py) selects the gateway-supplied route. [settings.py](../backend/railbind/settings.py) assigns a static installation scope.
- [rules.py](../backend/railbind/rules.py) defines available signals. [contracts.py](../backend/railbind/contracts.py) validates incoming data. [catalog.py](../backend/railbind/catalog.py) applies commands without mutating the previous snapshot. [store.py](../backend/railbind/store.py) commits with a revision check.
- [runtime.py](../backend/railbind/runtime.py) caches compiled revisions. [engine.py](../backend/railbind/engine.py) orchestrates stage checks and records decisions. [models.py](../backend/railbind/models.py) adapts remote protocols. [playground.py](../backend/railbind/playground.py) reuses the same engine.
- [main.tsx](../web/src/main.tsx) owns navigation, session state and display preferences. [actions.ts](../web/src/actions.ts) coordinates requests. Page components receive typed controls. The service build uses [transport.ts](../web/src/transport.ts). Only the self-contained edition substitutes [offline.ts](../web/src/offline.ts) at build time.
- [contracts.py](../scripts/contracts.py) exports the combined HTTP schema and console metadata using a disposable workspace. The schema lists both groups of routes. Each deployment mode only mounts its own groups. See [operations](OPERATIONS.md) for gateway integration and error semantics.

## Technology choices

| Decision | Why it fits | Boundary |
| --- | --- | --- |
| FastAPI and Pydantic | Typed request validation, schema export and in-process ASGI tests | Keep domain logic out of route functions |
| React with strict TypeScript and esbuild | One interface for both editions and a small build chain | Keep all access decisions in the gateway |
| PostgreSQL in split deployments, SQLite for local development | Transactions and optimistic concurrency suit versioned configuration changes | A tenant has its own database and credentials |
| Docker Compose and Helm | Repeatable development topology and a platform-independent Kubernetes deployment | Actual networking, gateway, model and recovery tests remain environment-specific |

## Compatibility policy

The release is built from the dependency locks. The separate compatibility job tries Python 3.15, FastAPI 0.168.1, React 19.3 and TypeScript 7.0.2 on Node 26. Review results and schema changes before promoting new pins. Rebuild the release and retest upstream adapters, document handling and PostgreSQL after updating dependencies.

Reference documentation includes the [Python support schedule](https://devguide.python.org/versions/), [Node releases](https://nodejs.org/en/about/previous-releases), [FastAPI routers](https://fastapi.tiangolo.com/tutorial/bigger-applications/), [FastAPI release notes](https://fastapi.tiangolo.com/release-notes/), [React versions](https://react.dev/versions) and the [TypeScript package](https://www.npmjs.com/package/typescript).
