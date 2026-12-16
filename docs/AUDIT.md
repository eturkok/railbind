# Audit delivery and incident response

[Türkçe kullanım rehberi](AUDIT.tr.md)

An operator investigating a failed MCP call needs to know whether a tool could already have run. Start with the gateway's request ID. In **Decision logs**, paste the UUID into **Find in journal**. This searches retained journal metadata across the installation, including other sites, outside the 2,000 recent decisions shown in the table.

| Evidence | Interpretation | Action |
| --- | --- | --- |
| HTTP log only | A request reached the HTTP boundary. It may have failed validation before evaluation. | Check status and route template. Match the gateway record. |
| Blocked decision with no tool call | Input checks stopped dispatch. | Inspect reason codes and pinned policy versions. |
| Intent and decision | The tool path was entered. A block or error can follow an external effect. | Check the final verdict and the tool's own transaction record. |
| Intent without a decision after 180 seconds | The final outcome is unknown. A worker may have stopped between commit and dispatch or after a tool acted. | Stop automated retries. Reconcile with the tool owner using independent evidence. Preserve the trace and incident record. |
| Committed decision with no receipt | Local evidence exists. External delivery is pending. | Check collector health, queue age, certificate validity and free space. |

## Evidence boundaries

The gateway issues a fresh UUID in `X-Request-ID` and keeps the user, authorization decision and approval history. RailBind normalizes the UUID to lowercase hex or generates one when it is missing, repeated or invalid. A single request can produce several decisions. Each has its own `trace_id`. Chat and MCP successes include `X-Trace-Id`. An OpenTelemetry trace, when enabled by the host, has a separate `otel_trace_id`.

- **Operational logs** go to stdout as JSON lines from the production application. HTTP records carry the route template, request ID, response status, mode, site when configured and time to response headers. Collect the application stream separately from server diagnostics. Configure the platform to suppress body, header, query and exception capture. Protect stdout access and retention independently.
- **PostgreSQL** holds decisions with step timings. The same transaction writes the corresponding journal entry. Catalog changes and draft saves, discards and publications also include journal writes in their transactions. The production app mirrors committed events to stdout for operations. A stdout interruption cannot invalidate a committed decision.
- **Live MCP** writes an intent after input checks and before dispatch. Simulations never dispatch. If the intent write fails, dispatch stops. A failed final commit withholds the output, including buffered streams. An external effect cannot be rolled back by withholding its result. An intent alone never proves dispatch. An error decision can also require reconciliation.
- **External delivery** reads only the journal. The relay never replays model or tool calls. Delivery is at least once and may arrive out of order. Correlate by scope, request and trace IDs. Deduplicate by event ID.

The projected journal excludes prompts, completions, file contents, tool arguments, tool results, credentials, caller identity and written policy bodies. Tool names are recorded only for known tools. Use opaque identifiers for tools, targets and policy families. Configuration and drafts themselves contain operator-authored text and need separate database protection. A SHA-256 digest checks byte consistency. A database owner can replace both bytes and digest. Keep independently controlled, immutable copies outside this database.

## Upgrade and recovery

1. Stop gateway traffic and old workloads in **all** sites. Back up the writer, verify a restore, record the catalog digest and reconcile the previous day's exports. Keep the previous image and chart. Do not mix schema 1 and 2 workloads.
2. Run the [migration hook](PILOT.md) in the designated site only. Run [grants.sql](../deploy/postgres/grants.sql) as the schema owner, including on upgrades. This removes the previous admin role's direct delete grant. Use dedicated logins without inherited privileges and restrict schema creation. Scope the relay login with [relay.sql](../deploy/postgres/relay.sql).
3. For retained pre-upgrade decisions, run `python -m railbind.backfill` once from `/opt/railbind/backend` with the migration environment and verified production writer, while traffic and cleanup are stopped. It commits up to 500 rows per batch and can be restarted. Historical timestamps are preserved. The retention clock for imported rows begins at import. Unimported decisions have no receipt and remain protected. Reconcile historical catalog revisions through the existing [daily export](ROLLOUT.md). This command cannot reconstruct past intents or drafts.
4. Start the collector and relay, then admin and runtime. Verify one synthetic chat and one benign MCP call through their respective gateways. Confirm the same event IDs and payload digests at the external sink. Test disconnected delivery, restoration, lease expiry, alternate-site takeover and a failed audit write before admitting traffic.
5. For a rollback across schema versions, stop writes and retain the new journal. Restore the verified earlier database in isolation and reconcile later decisions and external tool effects before switching traffic. An application rollback alone cannot reverse this migration.

## Collector contract

The receiver can be a durable ingestion adapter in front of a SIEM or immutable archive. It must implement this protocol. A generic HTTP success or an unrelated vendor acknowledgement cannot release records for deletion.

1. The relay posts `{"events":[{"id":"…","sha256":"…","payload":"…"}]}` to a configured HTTPS path, at most 50 items at a time. The payload is a JSON **string**. Hash its exact UTF-8 bytes after decoding the outer JSON. Verify the inner `event_id` and expected installation scope before accepting. Never reserialize before hashing.
2. Atomically store each ID, digest and payload. Return a previously stored receipt for the same ID and digest. Investigate conflicting digests. Acknowledge only durable writes.
3. Respond with HTTP 200 or 201 and an uncompressed JSON object `{"accepted":{"<event-id>":"<lowercase-sha256>"}}` of at most 16 KiB. Partial acknowledgements are supported. Unknown IDs, duplicate JSON keys, redirection, timeouts and malformed responses cannot acknowledge a batch. A wrong digest keeps that item pending.
4. A relay leases rows for 60 seconds on the current PostgreSQL writer, releases the transaction, sends the batch with a 12-second deadline and settles only its own lease. Retries back off from 2 to 300 seconds. A crashed relay loses the lease. Run multiple replicas against the same writer and a common deduplication store. Keep clocks synchronized.

### Example deployment

Provision a dedicated database login and two different Secrets per site. The database Secret supplies `RB_DATABASE` with `sslmode=verify-full` and the database CA path. The mTLS Secret supplies `ca.crt`, `tls.crt` and `tls.key`. Use a private CA for the receiver. Rotate through a rolling restart. No inbound service is created. Apply default-deny policies in the namespace and verify that the CNI enforces them.

```sh
psql service=railbind-owner -X -v ON_ERROR_STOP=1 -v relay_role=rb_relay -f deploy/postgres/relay.sql
```

```yaml
audit:
  retentionDays: 30
  hold: false
relay:
  enabled: true
  replicas: 2
  secret: railbind-relay-database
  tlsSecret: railbind-relay-mtls
  url: https://collector.example.org/v1/events
  destinations:
    - {cidr: 203.0.113.40/32, port: 443}
monitoring:
  enabled: true
```

Standalone relay settings are `RB_ENV=production`, `RB_TENANT`, `RB_DATABASE`, `RB_RELAY_URL`, `RB_RELAY_CA`, `RB_RELAY_CERT` and `RB_RELAY_KEY`. The three TLS settings are file paths. Run `python -m railbind.relay` independently. Keep application site pin settings on the serving workloads. The relay uses the recorded site of origin, even when another site delivers the event.

## Retention and alerts

Production holds all unacknowledged events, including when the relay is disabled by default. A collector outage does not block requests while the writer can commit. Plan for storage growth. Measure bytes per event including indexes, replication, WAL and backup overhead. Multiply by peak event rate and the recovery window. Load-test the sink above the incoming rate and monitor disk headroom independently.

Admin runs cleanup hourly in bounded transactions. Eligible entries must have receipts and exceed `RB_RETENTION_DAYS` (default 30, range 1–3650). An MCP decision and its intent require both receipts. Unmatched intents remain available. Catalog revision history, independent daily exports, configuration, backups and downstream storage have separate retention policies. The optional export job cannot issue delivery receipts. Development cleanup is time-based.

Set `RB_AUDIT_HOLD=true` on every admin replica in every site to pause automatic deletion. For an independently enforced hold, have the database owner revoke execution of `public.rb_expire(bigint)` from all admin logins after pausing cleanup. Preserve downstream data separately. Verify holds after upgrades and regrant execution only when the hold is released.

- Protect `GET /api/audit/status` and `POST /api/audit/lookup` at the management gateway. The latter accepts `{"identifier":"<32 lowercase hex characters>"}` and returns up to 50 newest matches plus a truncation flag. Access to these routes is itself visible in gateway and HTTP logs.
- Every 30 seconds a monitored admin samples pending events (capped at 10,001), retries in that window, the oldest age, hold state and unmatched intents older than 180 seconds (capped at 101). The API includes up to ten trace IDs. Prometheus labels exclude these IDs. The database is shared. Aggregate duplicate replicas using maximum values.
- [Alerts](../deploy/monitoring/alerts.yaml) cover audit failures, queue age over five minutes for two minutes, missing MCP decisions and failed sampling. Import the [dashboard](../deploy/monitoring/dashboard.json) and test paging with a synthetic event. Monitor missing scrapes and database capacity at the platform level.
- For a digest mismatch, preserve both copies and investigate the writer and receiver. Never edit receipts to clear a backlog. Reconcile restored databases against the independent sink before resuming cleanup.
