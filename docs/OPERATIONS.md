# Operating RailBind 0.9.0

[Upgrade, monitor and operate 0.9](ROLLOUT.md)

## Gateway boundary

Place RailBind on a private network between existing gateways and model or MCP services. There is no application login, access check, role, API key, approval workflow or token forwarding. Anyone who can reach the management listener can read or modify the workspace. Anyone who can reach the runtime can address its configured routes. Gateways own all authentication, authorization, quota management, approvals and identity audit. Restrict ingress before admitting any users.

| Gateway | Internal destination | Required gateway responsibilities |
| --- | --- | --- |
| Management | admin on TCP 8080 | Protect the entire origin, including assets, changes, drafts, discovery, tests, metrics and logs. Authorize the command kind, every target and any candidate endpoints. Enforce change approval before forwarding if required. |
| AI | runtime on TCP 8080 | Scope paths to chat and evaluation. Validate the final model or target ID for each caller. Enforce every evaluation result and stop on missing decisions. |
| MCP | runtime on TCP 8080 | Scope paths to MCP. Authorize the route, method, actual tool name and necessary argument constraints. Filter discovery responses. Enforce permissions before tool execution. |

Never let a caller bypass a gateway. Check the JSON body and canonical path, reject ambiguous or repeated fields and ensure gateway decisions apply to exactly what is forwarded. Replace inbound request IDs with gateway-generated UUIDs. Terminate user credentials, cookies and identity headers at the gateway. Keep gateway identity logs separate from content decisions. Requests carry JSON and Content-Length. Validate the browser origin at the gateway. Match the admin HTTPS origin and send the correct Host. Strip browser Origin on validated server-to-server runtime traffic. Never log payloads or enable proxy retries for tool calls.

An optional UUID in X-Request-ID is normalized to 32 lowercase hex characters. Missing or invalid values generate a new ID. Match the response header to request_id in events or catalog changes. Each decision has a separate trace_id. A chat 403 with POLICY_BLOCKED is a content decision. ORIGIN_DENIED signals a configuration or origin mismatch. A 200 evaluation response can carry a block. MCP blocked calls or results use isError. A 422 indicates an invalid request, 429 indicates capacity exhaustion and 503 indicates a required dependency or check failed. Never bypass RailBind on errors.

## Upgrade from 0.5 or earlier

1. Move existing model, route, tool, user and approval rules to the appropriate gateways. Set up gateway-managed upstream service identity if an upstream needs authentication. No credential is attached by RailBind. There is no automatic gateway configuration or migration of access rules.
2. Establish network isolation and prove direct paths are closed. Test denials on each gateway, including previously restricted MCP tools, unseen tools and management writes. Stop traffic, take a recoverable database backup and stop the old deployment. Do not run mixed versions against one database.
3. Remove legacy user, role, IdP, bearer, route, worker and upstream key settings. Update RB_ENDPOINTS to the format below. Run the schema migration before starting admin. The old catalog is archived in legacy_catalog inside the upgrade transaction. Unpublished requests are never applied. Previous private draft rows remain outside the shared workspace. New drafts are shared by family. Old credential references and identity fields are removed from the live catalog. Old tool lists in active and historical assignments become empty override maps. Every tool now uses the route guardrail unless explicitly assigned a different version.
4. Verify the new revision, gateway permissions, tool filtering, discovery, guardrails and external audit correlation before opening traffic. To downgrade, stop traffic and restore both the previous deployment and the database backup. The archived catalog alone is insufficient. See the [Turkish migration checklist](GATEWAY.tr.md).

## Configuration

Set RB_ENV=production and deploy separate admin and runtime processes. RB_TENANT is a fixed installation identifier. Give each installation its own database and network boundary. Store infrastructure secrets outside the release. Set RB_HOSTS explicitly, RB_PUBLIC_ORIGIN for admin and RB_MODE per service. The chart supplies these values.

| Workload | Values from its own Secret |
| --- | --- |
| admin | RB_DATABASE and RB_ENDPOINTS. Add RB_WORKER_URL for uploads outside Helm. |
| runtime | RB_DATABASE and RB_ENDPOINTS for every active destination and Guardian. |
| worker | RB_CLAMD_HOST for an isolated scanner on TCP 3310. |

Use PostgreSQL with a verified TLS connection and the same scope for both services. RB_DATABASE is a PostgreSQL URI. A one-shot migration initializes tables with a separate schema owner. Use [the bootstrap procedure](PILOT.md) and separate admin and runtime accounts. Production enforces sslmode=verify-full and an explicit sslrootcert. Limit privileges to that database. Budget connections across all replicas. The connect timeout is three seconds and the per-statement limit is five seconds. Use a pooler for higher concurrency. Back up and restore-test the database and encryption material before deployment. Protect backups under the tenant retention policy.

## HTTPS destination configuration

RB_ENDPOINTS is a JSON map of complete HTTPS URLs to fixed IPs and adapter profiles. Keep the relevant mappings consistent across admin and runtime. This map pins transport destinations. Model access decisions and upstream credential handling remain with gateways. Use a private CA file at RB_CA_FILE when needed. TLS verifies the configured hostname. Redirects and environment proxies are disabled.

```json
{
  "https://judge.example.org/v1/chat/completions": {"ip":"192.0.2.20","profiles":["json-chat"]},
  "https://tools.example.org/mcp": {"ip":"192.0.2.21","profiles":["mcp"]},
  "https://classifier.example.org/predict": {"ip":"192.0.2.22","profiles":["classifier"]},
  "https://inference.example.org/v1/chat/completions": {"ip":"192.0.2.23","profiles":["chat"]},
  "https://vector.example.org/v1/embeddings": {"ip":"192.0.2.24","profiles":["embedding"]}
}
```

- **Guardian** consumes a classifier response with label and optional score in [0, 1], or a JSON object inside a single assistant response from the json-chat profile. Classifier inputs include model, stage and text. Defaults are safe, sensitive_email, injection, secret and unsupported. Map custom field and label names in Models. A supplied score below the rule threshold suppresses that model signal. Unknown labels and malformed scores fail the check. Local pattern checks are independent of the Guardian.
- **Written policies** require a Structured chat Guardian (`json-chat`). Registration probes the label contract for built-in rules. Test the policy verdict contract separately in Playground before binding. The server sends a single JSON-mode request per nonempty stage or passage for applicable instructions. Mixed configurations may also make a separate label call. Budget for the entire input, policies, examples and verdicts. Monitor model context limits and deadline errors. The server expects one complete JSON assistant message such as `{"decisions":[{"id":"otp@1","violation":true}]}`. Each requested ID appears exactly once. No extra fields, coercion, truncation or score threshold are allowed for this verdict. The server decides whether to block or monitor. Reasons use `POLICY:otp@1`. The catalog stores instruction text and examples. Use synthetic examples and restrict catalog access.
- **Guarded** accepts the chat profile and returns one complete assistant text and optional usage. **Embedding** expects ordered, finite nonzero vectors with consistent dimensions. Registration makes a real probe with synthetic content. Recheck profiles after credentials or endpoint addresses change.
- **MCP** registration discovers tool names, descriptions and schemas through tools/list. The route returns the full discovery snapshot to the gateway. The gateway must filter discovery and check tools/call independently. A tool may mutate data before output checks complete. Do not retry ambiguous outcomes. The HTTP endpoint supports the tools subset for 2026-07-28 and 2025-11-25. Registration accepts at most 128 tools over 16 pages. Invocations support a complete result with text blocks and optional structured JSON object. Unsupported content fails closed. See [MCP details](MCP.tr.md).
- **Binding** selects one Guardian and a protected LLM or registered MCP server. For MCP, send `tool_guardrails: {}` to apply the default to all tools. A mapped tool replaces the default guardrail with a pinned version. Include required baseline policies in that version too. Every assignment and override must include input and output blocking checks in production. A mandatory check or audit write failure withholds the result. Monitor failures are recorded. Candidate comparisons may consume tokens on both sides.

## Cluster installation

Build and scan the container, publish it in the operator's registry and obtain its immutable SHA-256 digest. Supply the workload secrets above outside the chart. Start with [complete example values](../deploy/pilot/values.example.yaml), including database and endpoint egress selectors. The following excerpt illustrates gateway settings.

```yaml
tenant: pilot-a
publicOrigin: https://admin.example.org
hosts: admin.example.org,runtime.example.org
image:
  repository: registry.example.org/platform/railbind
  digest: "sha256:<64 lowercase hex digits>"
admin:
  gatewaySources:
    - namespace: gateways
      podLabels: {app.kubernetes.io/name: management-gateway}
runtime:
  enabled: false
  gatewaySources:
    - namespace: gateways
      podLabels: {app.kubernetes.io/name: ai-gateway}
    - namespace: gateways
      podLabels: {app.kubernetes.io/name: mcp-gateway}
```

1. Follow [the migration and pilot sequence](PILOT.md) before enabling workloads. Replace the image, domains, egress rules, gateway namespaces and pod labels. Lint and render with `helm lint deploy/railbind -f pilot.yaml` and `helm template rb deploy/railbind -f pilot.yaml`. Install with `helm upgrade --install rb deploy/railbind -n railbind-a -f pilot.yaml --wait`. The chart creates ClusterIP services, deployments, disruption budgets and ingress NetworkPolicies. No public Ingress is created.
2. Confirm a [NetworkPolicy-capable network plugin](https://kubernetes.io/docs/concepts/services-networking/network-policies/) and inspect all policies selecting the pods. The example matches namespace and pod labels together. Other policies can also grant traffic. Use platform controls for egress, transport encryption, protected gateway labels and infrastructure access. Prove denied paths from unrelated workloads in a test environment. Port-level isolation cannot separate MCP traffic from chat and evaluation requests on the shared runtime. Gateways must enforce that distinction.
3. Enable admin first. Register the model profiles and MCP endpoints through the management gateway, then create a valid route. Enable runtime and check /live and /health on every replica. A production runtime requires at least one active route. Send controlled requests through each gateway and verify the corresponding request IDs.
4. For document testing, set worker.enabled and mount a TLS Secret for rb-worker.railbind-a.svc. Helm derives RB_WORKER_URL. Provide caSecret with ca.crt for a private CA. Run an updated ClamAV service in the same namespace with label app.kubernetes.io/name=clamav. Only admin should reach the worker. Verify a successful scan via /health before accepting files.

## Files, retention and failure handling

The Playground and explicitly configured runtime document routes accept files. The browser clears the selection on removal or after 30 minutes. The receiving service sends the file to the worker for scanning and isolated extraction. The server keeps text and vectors in request memory. Do not enable body capture on any intermediary. Configure equivalent handling with each model provider.

A file must be UTF-8 TXT or a supported text PDF of up to 5 MiB and 100 pages. Encrypted, image-only, unsupported interactive or malformed PDFs are rejected. The extracted limit is 240,000 characters. Each of up to 128 passages contains at most 400 whitespace-separated terms with 60 terms of overlap. A single passage cannot exceed 16,000 characters. A blocking SOURCE_REQUIRED rule and a verified embedding profile are mandatory. The service checks every passage before embedding. It keeps up to three cosine matches above the configured minimum, then checks that the final text occurs literally in a retrieved passage. Literal matching restricts paraphrases and cannot prove the truth of a passage.

For [multiple data centers](MULTI_DC.md), configure a distinct site ID per cluster and one HA PostgreSQL writer. Site mode checks the writer on each request and rejects stale or conflicting catalogs.

The single-site runtime polls for revisions on demand at intervals of up to two seconds. RB_MAX_STALE_SECONDS bounds reuse of a previously valid snapshot on catalog read errors (default 30, maximum 300). Invalid packages fail closed. RB_CONCURRENCY defaults to 32 per process. The HTTP operation timeout is 120 seconds. Monitor HTTP errors, model latency, readiness, database availability and memory externally. Dashboard latency is measured inside the decision engine, before its final audit insert. The included load report measures the full local ASGI call.

The admin task purges decision metadata hourly using RB_RETENTION_DAYS (default 30). The latest 250 catalog changes appear in the console. The separate revision audit table, drafts, catalog and backups require their own administrative retention plan. Logs store reason codes and timing, with no prompt, completion, file content or bearer token. The database audit is not an immutable external archive. Export operational evidence to protected storage if required.

To revert an assignment, apply rollback through the management gateway, verify the loaded revision across replicas and retest. Gateway permissions are never restored or changed by a rollback.

## Acceptance evidence

| Work packages | Evidence included | Gate before real traffic |
| --- | --- | --- |
| RB-01 to RB-04 | Synthetic cases, typed decisions, proxy and application integration | Approve data scope and two pilot targets. Run identical cases with one image on a VM and a cluster. Verify quotas, identity and the response path at the AI Gateway. |
| RB-05 to RB-08 | Adapter, validation, failure and output suppression tests | Verify TLS, actual classifier and structured-chat Guardian profiles, upstream usage and failure modes. Confirm zero generation calls after input blocks and zero blocked content returned. |
| RB-09 to RB-12 | Versioning, shared drafts, atomic batch changes, gateway request correlation and candidate comparisons | Measure activation within 60 seconds and rollback within two minutes across healthy replicas. Exercise gateway decisions and prove services are isolated. |
| RB-13 to RB-16 | Parser, scanner rejection and vector flow tests with controlled service responses | Test deployed scanner and verified embedding. Verify session separation, timeouts, deletion and real retrieval. |
| RB-17 to RB-18 | SQL metrics, 400 bilingual fixture variants and local ASGI load report | Run independent 100 critical, 200 benign and 100 boundary cases. Stop all critical cases and keep benign false blocks at or below 3%. Measure added local-rule p95 at or below 100 ms at 20 requests/s for 15 minutes. Measure network, model and end-to-end latency separately. |
| RB-19 to RB-20 | Compose, Helm templates and CI definitions | Execute browser, PostgreSQL, image, chart, two-tenant isolation, rotation, outage and recovery tests. Approve the pilot and its stop conditions. |

For the retrieval gate provide a JSONL file of approved synthetic cases, one object per line, with question, document and expected (a list of one-based chunk numbers). An empty list marks an unrelated document. Point the external test client at the HTTPS pilot management gateway using RB_TEST_ORIGIN. If that gateway requires a bearer token, supply GATEWAY_TEST_TOKEN only to the external test process. Run `.venv/bin/python scripts/retrieval.py cases.jsonl --target procedure-search --embedding embed-v1`. The test sends documents to the pilot. It requires at least 50 labeled positive questions, at least 90% retrieval in the first three results, and at least one unrelated document with all such cases stopped before generation. Test no-file requests separately.

The local quality corpus repeats controlled variants. It measures regression behavior only. The local load run uses SQLite, an in-process ASGI transport and deterministic model fixtures. It excludes TLS, gateway, network, remote inference and PostgreSQL. UI tests render components and check palette pairs. The CI browser test covers 320, 390 and 1440 pixel viewports and persistence. It must run in a browser-enabled environment. Chart and Compose definitions alone do not establish runtime compatibility.

After sign-off, ramp one approved route from 5% to 25% to 100% only while agreed latency, quality and isolation thresholds hold. Stop immediately on content leakage, missed mandatory checks or cross-tenant access. Preserve trace IDs, restore the prior approved assignment and retest before resuming.
