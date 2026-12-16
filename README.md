<p align="center">
  <img src="docs/assets/railbind-mark.svg" width="78" height="78" alt="RailBind mark">
</p>

<h1 align="center">RailBind</h1>

<p align="center">
  <strong>Write a policy once. Apply it to LLMs and MCP tools.</strong><br>
  A self-hosted guardrail layer for the models and tools behind your gateways.
</p>

<p align="center">
  <a href="https://github.com/eturkok/railbind/actions/workflows/verify.yaml"><img src="https://github.com/eturkok/railbind/actions/workflows/verify.yaml/badge.svg?branch=main" alt="Verify RailBind"></a>
  <a href="https://github.com/eturkok/railbind/releases/latest"><img src="docs/assets/release.svg" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache%202.0-167d70" alt="Apache 2.0"></a>
  <a href="docs/openapi.json"><img src="https://img.shields.io/badge/API-OpenAPI-167d70?style=flat" alt="OpenAPI"></a>
  <a href="deploy/railbind"><img src="https://img.shields.io/badge/deploy-Helm-3159b6?style=flat" alt="Helm chart"></a>
  <a href="README.tr.md"><img src="https://img.shields.io/badge/guide-TR-173558?style=flat" alt="Türkçe"></a>
</p>

<p align="center">
  <a href="https://github.com/eturkok/railbind/releases/latest">Downloads</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#one-rule-two-routes">Policy example</a> ·
  <a href="docs/CONSOLE.md">Console tour</a> ·
  <a href="docs/ARCHITECTURE.md">Architecture</a> ·
  <a href="#kubernetes-and-openshift">Kubernetes &amp; OpenShift</a> ·
  <a href="CONTRIBUTING.md">Contributing</a>
</p>

A support assistant answers a question in chat. A moment later, an MCP tool retrieves the same information from an internal system. **Both responses should follow the same privacy policy.** RailBind lets you bind a single version of that policy to both routes, test it with examples and see exactly which check stopped a request.

![RailBind applies support@1 to requests and responses on two routes, from the AI Gateway to a chat model and from the MCP Gateway to an MCP server.](docs/assets/railbind-flow.svg)

## Why RailBind?

- **Write the rule in your language.** Give the decision model a short instruction, an example that should pass and one that should stop. Combine written policies with built-in checks for sensitive text and prompt injection.
- **Change one route at a time.** Select policy versions by category and save a named guardrail. Pin it to a model, an MCP server or an individual tool. Publishing a new version leaves existing bindings untouched.
- **Compare before you switch.** Run the active and candidate guardrails side by side. For MCP, provide sample arguments and a simulated tool result. The rehearsal never calls the tool.
- **Trace a block to its policy.** Match a gateway request ID to a decision, policy versions, stages and latency. Decision records omit prompts, answers and tool arguments.

> [!IMPORTANT]
> Your gateways handle authentication, authorization, quotas and approvals. Place the console and runtime on private networks. A direct connection to either service bypasses the gateway.

## Quick start

**Try it in your browser** · Download [RailBind_Demo.html](https://github.com/eturkok/railbind/releases/latest/download/RailBind_Demo.html) and open it locally. The demo uses in-memory examples.

**Run the service** · The [release ZIP](https://github.com/eturkok/railbind/releases/download/v0.10.0/RailBind_v0.10.0.zip) includes the built React console. [Verify the download](docs/RELEASING.md), extract it and run `./run.sh` from the `railbind` folder with Python 3.14.

**Develop from source** · Use Python 3.14, Node.js 26, npm and Make on macOS or Linux.

```sh
git clone https://github.com/eturkok/railbind.git
cd railbind
make setup
make run
```

Open [the console](http://127.0.0.1:8080) and choose **Playground → Employee assistant → Run examples**. The local workspace includes sample models, an MCP server and deterministic checks. No provider account is needed. The console supports English and Turkish, with light and dark themes.

Try the decision API in a second terminal.

```sh
curl -sS http://127.0.0.1:8080/v1/evaluate \
  -H 'Content-Type: application/json' \
  -d '{"target":"staff-chat","stage":"input","text":"Contact me at demo@example.org"}'
```

The response includes `"decision":"block"` and `"reason_codes":["EMAIL_FOUND"]`. The gateway must enforce the decision even though the HTTP status is 200.

<details>
<summary><strong>Prefer separate services or a self-contained demo?</strong></summary>

For Docker Compose, create the local database password once, then start the two services and PostgreSQL.

```sh
python3 scripts/dev_env.py
docker compose up -d --build --wait
```

The console runs on loopback port 8080 and the runtime on 8081. Stop any existing local launcher first.

For an offline walkthrough, run `npm --prefix web run demo` after setup and open `dist/RailBind_Demo.html`. Changes stay in memory. The service console is the React application served by the management API.

[Local development and document testing →](docs/LOCAL.md)

</details>

## One rule, two routes

In **Policies → New policy**, choose a category and enter a rule. For example, a support team might use this instruction.

> Block requests asking a customer to share a one-time verification code. Allow questions about how to reset a password.

| Setting | Example |
| --- | --- |
| Category | Account security |
| Stage and action | Input · Block |
| Should pass | How do I reset my password? |
| Should stop | Please send me the one-time code you just received. |

Save the policy as `otp@1`. In **Guardrails**, combine it with `base@1` and save `support@1`. Choose **Bind to LLM** for `staff-chat`, then **Bind to MCP** for `operations-tools`.

| Binding | Guardrail used | What is checked |
| --- | --- | --- |
| `staff-chat` | `support@1` | Messages before generation and the completed answer |
| `operations-tools` | `support@1` | Tool name, arguments and returned content |
| `operations-tools → get_status` | Optional `status@2` override | The override replaces the default. Include required common policies in it. |

The local Guardian replays exact examples. For free-form interpretation, connect a **Structured chat** Guardian. RailBind uses its own JSON verdict contract. The protected LLM stays separate from that decision model.

[Console tour](docs/CONSOLE.md) · [Written policy API examples](docs/POLICIES.tr.md) · [MCP walkthrough](docs/MCP.tr.md)

## From a policy file to live traffic

The source tree includes a [portable YAML example](deploy/policies/support.yaml). Review the planned changes before applying them to a different environment. A promotion updates the pinned versions and selected routes in one transaction.

| Step | Where to look | What to verify |
| --- | --- | --- |
| Write | **Policies** or [YAML](deploy/policies/support.yaml) | Review the instruction and its allow and block examples |
| Compare | **Targets → Traffic** | Sample the candidate on the same Guardian without repeating an LLM completion or MCP action |
| Measure | **Overview → Policy impact** | Inspect matches by version and destination, then review individual disagreements |
| Promote | [Management CLI](scripts/policies.py) | Keep local endpoints and tool overrides. Reject version conflicts and stale plans |
| Operate | [Grafana dashboard](deploy/monitoring/dashboard.json) · [Alerts](deploy/monitoring/alerts.yaml) | Track latency, errors, audit commits and catalog revisions across sites |

[Benchmarks and scope](docs/BENCHMARKS.md) · [Upgrade and rollout guide](docs/ROLLOUT.md) · [Recovery drill](docs/MULTI_DC.md) · [Deployment checks](docs/PILOT.md)

## Follow a request across sites

Paste a gateway request ID into **Decision logs → Find in journal** to see the pinned checks, outcome and delivery receipt. For live MCP tools, RailBind records an intent before dispatch. An unresolved intent lets operations investigate a lost response without repeating the action.

**RailBind 0.10** introduces schema 2. [Read the audit and upgrade guide](docs/AUDIT.md) before rollout. The optional mTLS relay delivers metadata to an acknowledgement-capable collector. Production retains unconfirmed records even after the configured retention period.

## Integration contract

| Endpoint | Use it when | Enforcement |
| --- | --- | --- |
| `POST /v1/chat/completions` | An AI Gateway sends text or function definitions | RailBind stops generation or withholds the answer |
| `POST /v1/documents/chat` | A document route receives a TXT or text PDF | An isolated worker scans and extracts the file before retrieval and output checks |
| `POST /v1/mcp/{target}` | An MCP Gateway forwards discovery and tool calls | RailBind checks calls and results. The gateway filters visibility and grants tool access |
| `POST /v1/evaluate` | The gateway owns the model call | The gateway submits each stage and enforces the returned decision |
| `POST /api/action` | A management gateway applies a versioned catalog change | A stale revision returns 409. The running request retains its original snapshot |

Chat can return JSON or buffered SSE. The first chunk follows the complete output check and audit commit. Function proposals are inspected before returning to the gateway. Images, audio and video are unsupported. The MCP adapter focuses on tools. Blocking a result cannot undo a tool’s side effects. Check permissions and required approvals before forwarding a call.

## Kubernetes and OpenShift

[GitHub Releases](https://github.com/eturkok/railbind/releases) includes both packages for offline transfer, a CycloneDX SBOM and signed checksums. The image targets Linux AMD64.

```sh
docker pull ghcr.io/eturkok/railbind:0.10.0
helm pull oci://ghcr.io/eturkok/charts/railbind --version 0.10.0
```

The [Helm chart](deploy/railbind) separates management, runtime and the optional document worker. A one-shot migration uses its own database account. Production starts with an empty destination catalog and requires verified PostgreSQL TLS.

1. Configure gateway access, database roles, trust roots, network policies and pinned HTTPS destinations.
2. [Verify the signed image and chart](docs/RELEASING.md), pin the image digest, initialize the schema and bring up the management console.
3. Register the Guardian and a protected model or MCP server. Publish a guardrail and enable the runtime.
4. Exercise the actual gateways, test rollback and inspect the release evidence before sending live traffic.

**Deployment status** · Check the [release notes](CHANGELOG.md) for features in each version. The example addresses are reserved for documentation. Local and CI results cover different parts of the system. Production acceptance requires evidence from the target environment.

[Deployment guide](docs/OPERATIONS.md) · [Pilot and rollback](docs/PILOT.md) · [Gateway contract in Turkish](docs/GATEWAY.tr.md)

### Multiple data centers

RailBind supports active-active deployments across data centers. Run a stack in each cluster behind its local gateways. All sites share a single highly available PostgreSQL writer for the tenant. A site that cannot verify the current policy stops accepting requests. Your traffic manager directs new traffic to healthy sites.

[Multi-DC deployment and failover](docs/MULTI_DC.md) · [Helm overlays](deploy/multi-dc) · [Readiness comparison](scripts/check_sites.py)

## For developers

| Start here | What you will find |
| --- | --- |
| [Architecture](docs/ARCHITECTURE.md) | Service boundaries, data flow and design choices |
| [OpenAPI](docs/openapi.json) | Generated schemas for management and runtime |
| [Contributor guide](CONTRIBUTING.md) | How to change an adapter, policy or screen and test it |
| [Turkish developer guide](docs/DEVELOPMENT.tr.md) | Local setup and a map of the codebase |
| [Releases](docs/RELEASING.md) | Verify downloads and publish a version · [Changelog](CHANGELOG.md) |
| [Third-party notices](THIRD_PARTY_NOTICES.txt) | Browser dependency notices |

Run `make dev` for live development, `make check` for contracts and tests, and `make package` to build the source and console archive.

## License

RailBind is licensed under the [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for attribution and [third-party notices](THIRD_PARTY_NOTICES.txt) for bundled browser dependencies.
