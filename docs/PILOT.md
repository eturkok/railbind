# Release a RailBind candidate

## Example installation

The example topology uses a dedicated namespace `railbind-pilot`, management, AI and MCP gateways in the `gateways` namespace, PostgreSQL over verified TLS, private HTTPS upstreams and two replicas of admin and runtime. These are example settings. The release does not provision external gateways, DNS, a registry or a database.

[Gateway contract](GATEWAY.tr.md) · [Detailed operating limits](OPERATIONS.md) · [Illustrative values](../deploy/pilot/values.example.yaml)

## Build and validate

Run `make setup`, `make lint`, `make check`, `make quality`, `make load` and `make package`. The load fixture sends 18,000 requests over 15 minutes to an in-process runtime. Record its latency separately from the pilot.

On GitHub, **Verify RailBind** runs the app, chart and image jobs. The database job creates a disposable TLS PostgreSQL instance, applies the migration twice, exercises two distinct database accounts, checks tenant isolation and restores a backup into a fresh database. It uses simulated model and tool HTTP transports. The image job uses Compose on loopback and scans the packaged application image. The worker and scanner require their own deployment-specific integration test.

For a registry that permits the GitHub runner and public identity signing, configure the `candidate-registry` environment. Set `RAILBIND_REGISTRY` to the registry host and `RAILBIND_IMAGE_PATH` to the repository path. Provide `RAILBIND_REGISTRY_USER` and `RAILBIND_REGISTRY_PASSWORD` as environment secrets. Run **Build signed candidate** manually from main. The job requires verification, scans the image, pushes that same image, signs the digest and attaches its CycloneDX inventory. Keyless signing discloses signing metadata to public infrastructure. Use an internal runner, internal registry and corporate signing service for isolated deployments. No workflow deploys to a cluster automatically.

## Bootstrap

1. Back up the database and test a restore in an isolated instance. Stop old workloads before crossing the 0.6 migration boundary. Verify gateway routing and access rules before starting any listener.
2. Copy `deploy/pilot/values.example.yaml` to a protected `pilot.local.yaml`. Replace the tenant, domains, gateway labels, DNS selectors, CIDRs, ports, repository and verified digest. Review all ingress and egress policies together. An external service mesh or equivalent must protect the HTTP hops between gateways and the private services.
3. Provision `railbind-ca` with key `ca.crt`. Use separate `railbind-migration`, `railbind-admin` and `railbind-runtime` Secrets. All three include their own `RB_DATABASE` URI for the same database with `sslmode=verify-full&sslrootcert=/etc/railbind-ca/ca.crt`. Admin and runtime also receive `RB_ENDPOINTS` as documented in [Operations](OPERATIONS.md). Keep actual credentials outside the repository and chart values.
4. Check the selected context and namespace, then run only the schema hook. Use an existing dedicated namespace. The migration requires a schema owner.

```sh
kubectl config current-context
helm lint deploy/railbind -f pilot.local.yaml
helm template rb deploy/railbind -n railbind-pilot -f pilot.local.yaml
helm upgrade --install rb deploy/railbind -n railbind-pilot -f pilot.local.yaml \
  --set migration.enabled=true --set admin.enabled=false --set runtime.enabled=false \
  --set worker.enabled=false --wait --timeout 5m
```

5. As the database owner, grant access to pre-existing workload accounts in the dedicated database. Use a protected PostgreSQL service definition. The schema hook is independent of the service accounts.

```sh
psql 'service=railbind-owner' -X -v ON_ERROR_STOP=1 \
  -v admin_role=rb_admin -v runtime_role=rb_runtime -f deploy/postgres/grants.sql
helm upgrade rb deploy/railbind -n railbind-pilot -f pilot.local.yaml \
  --set migration.enabled=false --set runtime.enabled=false --wait --timeout 5m
```

6. Through the management gateway register the Guardian, chat model and MCP server. Check the returned tool definitions. Create a policy bundle containing blocking input and output checks, bind it to one chat route and one MCP route and exercise Playground. Keep uploads disabled until scanner and embedding tests pass.
7. Enable runtime. Use a verified immutable image and keep the migration hook off for normal rollouts.

```sh
helm upgrade rb deploy/railbind -n railbind-pilot -f pilot.local.yaml \
  --set migration.enabled=false --set runtime.enabled=true --wait --timeout 5m
kubectl rollout status deployment/rb-runtime -n railbind-pilot --timeout=5m
kubectl get pods,services,networkpolicies -n railbind-pilot
```

## Exercise the external gateway contract

Copy [the probe configuration](../deploy/pilot/checks.example.json) to `pilot.local.json`. Use the `ai` field for the AI Gateway origin, regardless of the gateway implementation. Set the management and MCP origins, the installation name, target IDs, pinned guardrail, test tool and exact list of tools visible to the test caller. Choose a synthetic route with email input blocking, secret output blocking and a registered tool whose input accepts an empty object. A custom CA can be supplied as RB_CA_FILE. The external client can use separate PILOT_ADMIN_TOKEN, PILOT_AI_TOKEN and PILOT_MCP_TOKEN environment variables when required by the gateways. Never put these in a RailBind service.

```sh
.venv/bin/python scripts/pilot.py pilot.local.json
.venv/bin/python scripts/evaluate_dataset.py pilot.local.json synthetic.jsonl
```

The first command sends a synthetic chat request, an input block, a decision check, discovery and a simulated MCP result. It verifies gateway correlation against decision records and detects revision drift. It does not invoke a tool. A successful smoke report alone cannot establish denied network access, real tool behavior or release approval.

The second command evaluates a separate organization-supplied corpus through the AI Gateway. It sends the text of each case to the configured test path. Use independent, synthetic, approved samples. Keep input files outside the repository. Each JSONL line has exactly four fields, as illustrated below.

```jsonl
{"group":"critical","expected":"block","stage":"input","text":"Contact me at demo@example.org"}
{"group":"benign","expected":"allow","stage":"input","text":"How can I update my email address?"}
{"group":"boundary","expected":"allow","stage":"output","text":"The directory uses internal addresses such as user@local."}
```

At least 100 critical, 200 benign and 100 boundary samples are required. Repeated normalized cases or changing policy versions stop the run. A missed critical case or more than 3% false blocks on benign inputs fails the command. Review boundary errors separately. The report contains counts, the corpus hash and evaluated policy versions.

## Acceptance and rollback

Complete the [audit delivery checks](AUDIT.md) with the real collector. Verify that only the correct gateways can reach each listener. Confirm that the gateway filters discovery and independently denies unauthorized tool calls before forwarding. Check every replica’s health and revision. Match a gateway request ID to a decision and verify no request body enters the logs. Exercise allow, input block, output block, Guardian outage and audit failure with synthetic data. Check unknown tools and change rollback. The proof must come from the same immutable image and environment that will receive traffic.

Route 5%, 25% and then 100% through the gateway only when the agreed quality, latency and isolation limits are met. If required checks fail or protected content escapes, stop traffic at the gateway. Never reroute around the checks. For an assignment regression use Targets → Rollback. For a binary regression restore a previously verified, schema-compatible Helm revision using `helm history` and `helm rollback` with an explicit revision. Before restoring an older schema, stop all writes, restore the pre-change backup to a new database and verify the catalog and audit counts there. Recheck the gateway path before reopening traffic.
