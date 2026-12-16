# Changelog

## 0.10.0 — 2026-12-16

- Search retained audit records by request or trace ID in the management console. Inspect delivery status, unresolved MCP calls and per-event receipts.
- Record decisions, configuration changes and shared draft activity in a transactional journal. Persist an intent before invoking a live MCP tool. Send structured operational events to stdout.
- Deliver journal entries with a dedicated mTLS relay, idempotent receipts, bounded retries and multi-site leases. Preserve unacknowledged events during cleanup. Monitor backlog age and missing tool outcomes in Prometheus and Grafana.

**Schema 2 is required.** Drain all sites, back up the writer, run the migration, reapply grants and import retained historical decisions. Configure the collector and relay before cutover. Delivery is disabled by default. Without receipts, production audit storage grows. Follow docs/AUDIT.md before upgrading.

## 0.9.0 — 2026-12-16

- Pool PostgreSQL sessions and compare catalog digests before fetching changed plans. Pin a trusted minimum revision and SHA-256 at each site.
- Expose optional Prometheus metrics on a dedicated port, OpenTelemetry spans and structured audit records. Configure runtime autoscaling, alerts and a Grafana dashboard.
- Sample a candidate guardrail against real chat and MCP stages without replaying a model completion or tool call. Pause and resume routes. Preview and verify an MCP schema refresh.
- Export guardrails as JSON or YAML. Review a promotion plan, then apply version-pinned changes and route assignments in one transaction. Archive unused policy versions and compare policy effects in the console.
- Inspect function definitions, proposals and results. Return SSE chunks only after output checks and audit. Enable scanned TXT and PDF requests on designated routes.
- Reconcile decision and catalog records with read-only daily exports. Verify the OCI chart bytes with the detached Sigstore bundle included in this release.

Upgrade all replicas before using new catalog fields. Drain older runtimes before pausing routes. Verify site health, gateway isolation and upstream capacity before admitting traffic.

## 0.8.0 — 2026-12-16

Run RailBind in multiple active data centers behind your existing AI, MCP and management gateways.

- Deploy a complete stack per Kubernetes or OpenShift cluster with shared Helm settings and separate site overlays.
- Use one highly available PostgreSQL writer for a tenant. Every new site request checks the current catalog. A site without a writer, a valid catalog or the required revision returns 503.
- Compare the revision and SHA-256 across sites, trace decisions to a data center and test PostgreSQL promotion with the disposable CI environment.
- Existing single-site deployments keep their bounded runtime cache. All PostgreSQL connections now require a writable session. No schema migration is required from 0.7.0.

The infrastructure must provide database replication, fencing, promotion and traffic steering. Rehearse failover and recovery with your own gateways and measure capacity before sending live traffic.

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
