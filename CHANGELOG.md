# Changelog

## 0.7.0 — 2026-12-16

RailBind's first public release brings model and MCP guardrails into one self-hosted console.

### Policy management

- Write policies in natural language with examples, group them by category and compose versioned guardrails.
- Bind a guardrail to a model, an MCP server or an individual tool. Compare versions in the Playground and roll back a binding without changing the policy.
- Review decisions by gateway request ID without recording prompt text, answers or tool arguments.

### Deployment

- Run locally with SQLite or use the Helm chart for separate management, runtime and optional document processing workloads with PostgreSQL.
- Keep authentication, authorization, quotas and tool approvals at the gateways. Restrict direct access to both RailBind services.
- Download a source archive with the built console, an offline demo and a Helm chart. The release includes a signed Linux AMD64 image reference, a CycloneDX inventory and checksums.

### Before upgrading

Move any access checks from 0.5 installations to your gateways before connecting the new version to existing data. Back up the database and rehearse recovery. Chat supports complete text responses. MCP result checks cannot undo tool side effects.

This release is a deployment candidate. Validate the gateway, endpoints, data controls and rollback in your own environment before accepting production traffic.
