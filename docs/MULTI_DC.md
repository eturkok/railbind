# Running RailBind in multiple data centers

Available from the 0.8.0 codebase. Use matching images and charts. The 0.7.0 packages lack site checks.

Two or more clusters serve traffic concurrently. Each runs the same application version, its own gateways and local model and tool endpoints. One tenant shares one PostgreSQL database with one writable primary. Any management replica can publish a change. PostgreSQL serializes conflicting updates through the catalog revision.

```mermaid
flowchart TB
    LB["Global traffic manager"]
    subgraph A["DC A"]
        GA["AI, MCP and management gateways"] --> RA["RailBind A"]
        RA --> EA["Local models and MCP servers"]
    end
    subgraph B["DC B"]
        GB["AI, MCP and management gateways"] --> RB["RailBind B"]
        RB --> EB["Local models and MCP servers"]
    end
    LB --> GA
    LB --> GB
    RA --> W["PostgreSQL writer endpoint"]
    RB --> W
    W --> P["Primary"]
    P -->|WAL| S["Standby in another DC"]
```

The arrows show the normal request and replication paths. Responses return through the same site. The writer endpoint can be a managed HA endpoint or a set of PostgreSQL hosts in the connection URI. It follows the primary after promotion.

## Responsibilities and failure behavior

| Condition | Behavior |
| --- | --- |
| Normal operation | The AI Gateway and MCP Gateway can both route to their local RailBind runtime. Authentication, authorization, quotas and approvals remain at gateways. |
| One cluster becomes unavailable | The global traffic manager drains that site's gateway pool. The remaining site accepts new requests if it can reach the writer and its upstreams. Size each survivor for the expected failover load. |
| A site can reach only a read-only standby | Readiness and new content requests fail with HTTP 503. A cached policy cannot authorize dispatch. The running process stays live. |
| No writable PostgreSQL primary | All affected sites pause new requests until the database service restores a writer. Application pods never promote a database or elect a leader. |
| Primary changes | New connections select a writable host. A site checks the tenant, schema and catalog again. An interrupted transaction or external tool call may have an unknown outcome. Never automatically replay it. |
| Same revision has different content, or revision moves backwards | A process that observed the original catalog rejects the conflicting one. Investigate the replication history before admitting that site. |
| An endpoint fails | Keep that route out of rotation using gateway checks. Readiness validates the catalog and configured pins. It does not call models or tools. |

## Before installing

1. Provision PostgreSQL with a standby in another failure domain and a tested HA manager. Use quorum with an independent witness or an equivalent managed service. Fence the previous writer before promotion. Never point the clusters at independent writable databases. Choose synchronous or asynchronous replication against the required availability, latency and acceptable data loss. An async replica can lose acknowledged changes. A synchronous writer may wait during a partition. See [PostgreSQL failover](https://www.postgresql.org/docs/current/warm-standby-failover.html) and [replication](https://www.postgresql.org/docs/current/warm-standby.html).
2. Use the same installation tenant and catalog in both clusters. Use the role grants, HTTPS origin and CA mounts in [Operations](OPERATIONS.md). Give each role its own database credentials. Version 0.10 requires the [schema 2 migration](AUDIT.md) for all older databases. Drain every site first. Use one shared receiver deduplication store and the same retention and hold settings across sites. For a new tenant, run the one-shot migration only in the designated site before enabling workloads. Keep the same migration site in every overlay.
3. Create local Secrets for management and runtime in each cluster. Set `RB_DATABASE` to the HA writer service or to a [multi-host URI](https://www.postgresql.org/docs/current/libpq-connect.html) for the appropriate role. The following connection example omits the password. Have the platform inject credentials. Every host must validate against its TLS certificate.

```text
postgresql://rb_runtime@db-a.example.org:5432,db-b.example.org:5432/railbind?sslmode=verify-full&sslrootcert=/etc/railbind-ca/ca.crt&target_session_attrs=read-write
```

4. Keep the HTTPS URLs in the catalog identical. Map each URL to an approved local IP in each site's `RB_ENDPOINTS`. Keep the TLS names, model behavior, embedding dimensions and MCP tool schemas consistent. Each site's network policies must permit its local destinations, DNS and all candidate database hosts. Replace the documentation addresses, namespaces, pod selectors, Secrets and host lists in the examples.
5. Put the same console origin behind management gateways. Only internal monitors may reach readiness. Use separate AI, MCP and management pools on the traffic manager. Keep local document workers, scanners and their TLS Secrets in the same cluster as the management process.

## Deploy one release per cluster

Use the [common overlay](../deploy/multi-dc/common.yaml), [DC A](../deploy/multi-dc/dc-a.yaml) and [DC B](../deploy/multi-dc/dc-b.yaml). The final operator file overrides every example address and contains the verified image digest. Helm replaces lists, so supply complete egress lists. Use a separate Kubernetes context for each command. For a new installation start with runtime disabled until the first valid routes are published.

```sh
site=dc-a
helm upgrade --install railbind deploy/railbind \
  --kube-context "$site" --namespace railbind \
  -f deploy/multi-dc/common.yaml -f "deploy/multi-dc/$site.yaml" \
  -f "$site.local.yaml" --atomic --wait --timeout 10m
```

Repeat with `site=dc-b`. Run migrations separately using the sequence in [Pilot](PILOT.md). The chart rejects a migration on any other site, duplicate or invalid site names, and invalid minimum revisions. Replicas spread across nodes and zones on a best-effort basis. Check the actual scheduler placement and available capacity.

| Setting | Contract |
| --- | --- |
| `multiDC.enabled` | Defaults to false. The default single-site runtime keeps its bounded cache. |
| `multiDC.site` | Sets the pod label `railbind.io/site` and the server-side `RB_SITE_ID` for admin and runtime. Use a distinct lowercase DNS label per cluster. |
| `multiDC.sites` | Identical list of at least two distinct site names in every cluster. |
| `multiDC.migrationSite` | The one site allowed to enable the migration Job. A shared configuration and deployment controls must keep this choice consistent across clusters. |
| `multiDC.minCatalogRevision` | Sets `RB_MIN_CATALOG_REVISION`. Pin this to the last verified revision before a cutover or restart, and advance it after verifying publications. The initial default of 1 is for bootstrap. |
| `multiDC.minCatalogSha256` | Optional SHA-256 pin for that exact minimum revision. A different body at that revision fails even on cold start. Higher revisions still require operational verification. |

Add `--helm` to the comparison command below to emit a JSON values overlay for the verified checkpoint. Review it before updating every cluster. The tool does not modify deployments.

Site mode checks the writer on each request, then reuses the compiled guardrail only when the catalog digest matches. A request already in progress keeps the same policy until completion. The process remembers the highest observed revision and its digest in memory. The configured minimum protects a cold start against older revisions. It cannot detect an unseen divergent writer. Replication and fencing remain mandatory. Account for inter-site database round trips, including the mandatory decision write, when sizing latency and connection budgets.

## Route, rehearse and recover

1. Check internal `GET /health` at each site. Verify HTTP 200, the expected `site`, `mode=runtime`, version, revision and catalog digest. Compare all sites at the same checkpoint. The runtime sets `X-RailBind-Site` itself and includes the site in decision metadata and operational logs. Gateways may strip this header on public responses. Use `/live` only as a process check.
2. From a trusted monitoring network, compare site-specific HTTPS readiness origins. Each must serve the local runtime's `/health`. Use `RB_CA_FILE` for a private CA. The command prints only site IDs, version, revision and digest. It exits nonzero on disagreement or unavailable sites.

```sh
.venv/bin/python scripts/check_sites.py --min-revision 42 \
  dc-a=https://health-a.example.org dc-b=https://health-b.example.org
```

3. Run the [pilot](PILOT.md) separately against each gateway pool. Test both an allowed and a blocked chat, discovery and a simulated MCP result. Record the revision, trace IDs, time and per-site latency. Review the observed data center in the console. Monitor write availability, replication lag and endpoint health independently. The comparison command is a rollout check. A failed peer must not withdraw a healthy surviving site.
4. Drain one gateway pool and send new synthetic requests to the survivor. In an isolated drill, disconnect only that site's peer from the writer. Confirm a 503 before dispatch, continued liveness and no automatic retries. Next, perform a fenced database switchover through the HA manager. Compare the new catalog and event trail to the saved checkpoint, including all acknowledged changes. Record measured recovery time and any lost writes.
5. Rebuild or rejoin the old database as a standby. Confirm replication, pins, catalog equality and per-site pilot results before gradually restoring traffic. For a policy rollback publish a new revision that rebinds the previous guardrail. Never lower the revision threshold to hide a mismatch.

[The PostgreSQL CI drill](../scripts/ci-postgres.sh) uses a local primary, physical standby, verified TLS clients and two independent application stacks. It waits for replication, stops the old writer, checks that neither site dispatches tools, promotes the standby and exercises the original application processes. It then rebuilds a standby on the first host, verifies catch-up and tests failback. It measures 200 concurrent-batch requests before and after recovery with simulated models and tools. Validate real WAN behavior, gateway steering, upstream capacity and your recovery objectives separately.
