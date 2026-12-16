# Deploy and verify RailBind 0.10

[Policy example](../deploy/policies/support.yaml) · [API contract](openapi.json) · [Multi-DC recovery](MULTI_DC.md) · [Pilot acceptance](PILOT.md)

## Upgrade from 0.8 or 0.9

1. Back up PostgreSQL and verify the restore. Keep a copy of the previous chart, image digest, policy revision and SHA-256. Drain all sites and complete the [schema 2 migration, grants and journal backfill](AUDIT.md) before restarting workloads.
2. Keep management changes frozen at the management gateway while upgrading every replica. Explicitly set your gateway namespace and selectors. New chart examples use `ai-gateway`. Existing `MaaS` routes remain readable.
3. Verify readiness at each replica and repeat the gateway smoke tests. Resume publications only once all replicas understand the new catalog fields. Older runtimes ignore route pauses. To roll back software, drain traffic and restore a compatible catalog before bringing back older replicas.
4. Start with a synthetic route. Check the audit trail and all required output controls before expanding traffic. A paused route disappears from new runtime snapshots. An in-flight operation retains its binding. A single-site runtime can reuse its cache until the configured stale deadline. Drain the gateway first for immediate traffic stops.

## Promote a policy version

Create a guardrail in the console and use **Export JSON**, or start with the YAML example. The CLI uses the development lockfile installed by `make setup`. Set the external gateway credential through the job secret named `PILOT_ADMIN_TOKEN` when needed. The runtime has no user or permission database.

```sh
py=.venv/bin/python
gw=https://management.example.org
$py scripts/policies.py validate deploy/policies/support.yaml
$py scripts/policies.py export support@1 --gateway "$gw" > support.yaml
$py scripts/policies.py plan support.yaml --gateway "$gw" --target staff-chat --target operations-tools
```

Use the exported file from the source environment and run the plan against the destination. Inspect the target list, previous pins, new versions and content hash. Compare the file in Git and run the approved regression dataset against a test route before promotion. Use the returned revision and plan hash in the deployment job.

```sh
$py scripts/policies.py apply support.yaml --gateway "$gw" \
  --target staff-chat --target operations-tools --revision "$REVISION" --plan "$PLAN"
```

The plan hash covers the tenant, bundle, target set and revision. It is a consistency check. The management gateway enforces access and change approval. A stale revision, conflicting immutable version, missing predecessor or invalid target rejects the whole change. The bundle preserves the destination's models and per-tool overrides. Review overrides independently. Omit targets to publish without changing active traffic. Publish predecessor versions in order in a new environment. Existing identical versions are reusable. Repeating the plan after a successful apply returns `changed=false`.

Use **Policies → Archive** to hide unused versions. Existing guardrails, active assignments and rollback history retain their dependencies. Use **Restore** to re-enable a version. **Targets → Roll back** restores one previous binding. To roll back several routes together, plan the previous bundle against those routes and apply it as a new revision.

## Compare behavior

Choose **Targets → Traffic** and select a named guardrail and sampling percentage. The candidate runs on the same Guardian and sees only stages reached by the enforced policy. Sampling uses the server-generated trace ID. Candidate checks share one second of additional time per sampled request. Their own failures are recorded as errors. Allow extra capacity for judge calls and the overall request deadline. No protected completion or tool execution is repeated. Changing the binding clears the comparison.

**Overview → Policy impact** groups the latest 2,000 decisions by protected endpoint and policy version after applying the time and target filters. It excludes Playground, demo traffic and older rows without attribution. A monitor match counts as a match. Only blocking rules contribute to the block column. A single decision can match several policies. Compare individual active and candidate outcomes in **Decision logs**. A disagreement by itself does not establish which decision is correct.

**MCP servers → Check for changes** lists added, changed and removed tool definitions. Review tool visibility and approvals at the MCP gateway. The management API repeats discovery on publish and rejects a changed digest. A removed tool with an active override must be unbound first. Tool discovery never executes a tool.

## Runtime contracts

- Chat accepts text plus optional OpenAI-style `tools` containing up to 32 function definitions with object parameters. When continuing a conversation, send the same tool list, the assistant proposals and one matching `tool` message per call ID. RailBind checks the input envelope and decoded argument values, validates function names, call IDs and object framing, and evaluates the returned proposal. The gateway must validate the full business schema, authorize and execute any proposed operation. The local model does not propose functions.
- Set `stream: true` for SSE. The upstream completion is buffered. Only after all checks and the durable decision insert succeed are approved chunks emitted, ending with `[DONE]`. Blocked responses and mandatory failures return HTTP errors before any SSE data. No speculative tokens are released. Image, audio and video inputs are unsupported.
- For runtime documents, deploy the scanner and isolated worker first. Enable `worker.enabled` and `worker.runtimeDocuments`. Bind a verified embedding model and a blocking `SOURCE_REQUIRED` context rule to a chat route. Send `model`, `text`, base64 `document`, `file_type` (`txt` or `pdf`) and optional `language` to `POST /v1/documents/chat` via the AI Gateway. The request cannot choose its own model URL or embedding provider. Only text extracted from scanned files is supported. Keep other routes closed to documents.

## Capacity and monitoring

```yaml
database:
  poolSize: 8
autoscaling:
  enabled: true
  minReplicas: 2
  maxReplicas: 8
  targetCPU: 70
monitoring:
  enabled: true
  podMonitor: true
  namespace: monitoring
  podLabels: {app.kubernetes.io/name: prometheus}
```

The chart uses one process per pod. Budget PostgreSQL sessions for maximum runtime replicas, admin replicas, surge pods and all sites. Reserve capacity for maintenance and replication. Each process uses up to `RB_DB_POOL_SIZE` sessions and waits up to `RB_DB_POOL_TIMEOUT` seconds (default 4) for a session. HPA needs the cluster resource metrics API. Set CPU requests and capacity for each survivor before load testing. Watch queue depth separately for I/O-bound traffic.

The optional Prometheus listener uses TCP 9090 on pods. Restrict access to the collector namespace and pod labels. Only application traffic uses TCP 8080. `monitoring.podMonitor` requires the Prometheus Operator CRD and selectors matching your installation. For standalone deployments, set `RB_METRICS_PORT` only behind network controls. Scrape `/metrics` and use one process per listener. Readiness metrics update on health probes. The request histogram measures time through response headers including policy fetch and audit. It excludes downstream transfer.

Import [the Grafana dashboard](../deploy/monitoring/dashboard.json) into a tenant-scoped Prometheus data source. Load [the sample alert rules](../deploy/monitoring/alerts.yaml) through Prometheus rule files and verify delivery to your on-call receiver. Adjust thresholds to the pilot. Alert on complete target disappearance and PostgreSQL replication lag from the external monitoring platform. Compare digests across sites with `check_sites.py` because revision gauges alone miss divergent content.

RailBind creates OpenTelemetry API spans for HTTP, evaluation and audit. Provide a platform-managed SDK, exporter and collector to record them. The base image has no active trace exporter. Disable request body, query, header and exception capture in auto-instrumentation. Keep collector egress and TLS explicit.

## Audit and retention

Production writes allowlisted decision and catalog metadata to the application log after database commit. Use the [dedicated relay](AUDIT.md) for acknowledged delivery. Keep cluster diagnostics separate. Correlate by request ID, trace ID, tenant deployment and site. Configure immutable storage and retention outside RailBind.

For reconciliation, create a dedicated database reader and grant the permissions in [audit-reader.sql](../deploy/postgres/audit-reader.sql) using the psql variable `audit_reader`. Run the job with a TLS-verified `RB_AUDIT_DSN` supplied to this job alone. Use a protected output volume. Export a completed UTC day into a new directory.

```sh
.venv/bin/python scripts/archive_audit.py export /archive/2026-12-15 --day 2026-12-15 --tenant pilot-a
.venv/bin/python scripts/archive_audit.py verify /archive/2026-12-15
```

Each read-only snapshot creates metadata-only JSONL plus a SHA-256 manifest and record counts. Sign the manifest with the organization's signing service and retain both objects under independent write protection. Verify that signature before trusting a restored manifest. A checksum alone cannot detect replacement of both files. Repeat recent windows into separate directories to capture late commits. Deduplicate by tenant and trace ID or catalog revision. Only a verified delivery receipt makes production rows eligible for cleanup. The independent daily export cannot release a row. If that additional archive is mandatory, apply a hold on every admin replica when reconciliation fails.

## Reproduce the checks

Run `make check`, `make quality`, `make load` and `make load-sites`. The local load commands use SQLite with synthetic endpoints. Two-site mode runs two in-process runtimes sharing one catalog. CI independently exercises real TLS PostgreSQL, replication, pooled concurrent requests, fenced promotion, rejoining the former primary host from a fresh copy and returning traffic. The drill duration includes intentional outage probes. Neither environment measures the production WAN or actual upstream inference.
