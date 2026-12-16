# Developing RailBind

[One-page Turkish guide](docs/DEVELOPMENT.tr.md) · [Architecture](docs/ARCHITECTURE.md) · [HTTP contract](docs/openapi.json) · [Operations](docs/OPERATIONS.md)

## First run

Use Python 3.14, Node.js 26, npm and Make on macOS or Linux. Run commands at the repository root. The first setup uses your configured Python and npm registries. The standard test run uses synthetic data and disposable databases.

```sh
make setup
make check
make dev
```

Open [the console](http://127.0.0.1:8080). Uvicorn reloads Python changes. The esbuild watcher rebuilds the console on save. Refresh the page to see the latest bundle. Stop both processes with Control+C. Set a different port with `make dev PORT=8090`. Keep the local development server on loopback. For a packaged release with no JS toolchain use `./run.sh`.

A first smoke test takes five example prompts. Go to **Playground → Employee assistant → Run examples**. The local fixture should allow Standard and With source, stop Email and Injection at input, and block Output block after generation. Enable **Compare with a candidate**, replace Base protection with Data privacy and run the examples again. Two decisions should change. The live assignment remains untouched.

See the [gateway operating contract](docs/OPERATIONS.md) and [Turkish migration checklist](docs/GATEWAY.tr.md) before modifying ingress, routing or MCP tools.

## Find the right file

| Task | Start here | Nearest check |
| --- | --- | --- |
| Change a policy without changing code | Policies → New version → Test → Targets | Playground, then Decision logs |
| Add a signal or change a valid stage | [rules.py](backend/railbind/rules.py) | [test_contracts.py](backend/tests/test_contracts.py) |
| Add a model provider | [models.py](backend/railbind/models.py), [contracts.py](backend/railbind/contracts.py) | [test_engine.py](backend/tests/test_engine.py) |
| Change precedence or publication | [catalog.py](backend/railbind/catalog.py) | [test_operations.py](backend/tests/test_operations.py) |
| Add a management operation | [management.py](backend/railbind/management.py), [actions.ts](web/src/actions.ts) | Gateway correlation and stale revision tests |
| Add an inference endpoint | [inference.py](backend/railbind/inference.py) | Runtime-only and admin-only app tests |
| Change a screen | [features](web/src/features), [components](web/src/components), [styles](web/src/styles) | [console tests](web/tests/console.test.mjs) |
| Modify the self-contained edition | [offline.ts](web/src/offline.ts), [demo.mjs](web/demo.mjs) | [offline tests](web/tests/offline.test.mjs) |

## Add a rule

1. Add a stable code to the `Code` literal and a `RuleDefinition` to `RULES` in one file, [rules.py](backend/railbind/rules.py). The definition owns both labels, supported stages and an optional compiled pattern. Keep patterns bounded. Retain existing identifiers because persisted policies refer to them.
2. For a rule requiring evidence, implement its signal in `Run.check` in [engine.py](backend/railbind/engine.py). For an upstream classifier, adapt the label map in the model profile. The engine decides whether a hit blocks or only records a signal.
3. Add allowed and blocked cases, a monitor case and an invalid-stage case. Test input blocks without generation and output blocks without a returned answer. Update offline fixtures for any new behavior demonstrated in the browser.
4. Run `make contracts` and inspect the changes in `web/src/rules.generated.ts` and `docs/openapi.json`. Commit both generated files with the source. The application builds without running Python inside the frontend build stage.
5. Run `make check` and `make quality`. Create a new policy version and test it in the Playground. A new rule is inactive until assigned. Review and rollback follow the target's release workflow.

## Working agreements

- Keep HTTP validation at the boundary. Gateways own every access decision, including management, testing and MCP tool visibility. Never forward caller credentials. Add business rules to the engine or catalog and model wire formats to adapters. Avoid embedding decisions inside React components.
- Keep reusable UI in `components` and feature-specific state with its page. Use `L(en, tr)` for interface text and palette variables from `styles/tokens.css`. Preserve user-entered names.
- Never commit local credentials, databases, uploaded documents, real prompts or generated answers. Use example.org and synthetic fixtures. Tests clear inherited RB_ settings.
- Changes to stored data need an upgrade path, a rollback plan and a test against the prior shape. Existing IDs and published versions are stable.
- Keep Python dependency pins and the npm lockfile under review. A version bump needs a clean install, regenerated contract review, tests and any relevant deployment checks. The compatibility workflow runs in isolation. It does not rewrite release pins.

## Commands

| Command | Result |
| --- | --- |
| `make doctor` | Check Python, Node, npm and installed dependencies locally |
| `make test-api` | Run backend tests using the built console |
| `make test-web` | Type-check, build both web editions and test components and behavior |
| `make lint` | Install the pinned Ruff version, lint Python and run strict TypeScript checks |
| `make check` | Validate dependencies and generated files, rebuild both editions and run all unit tests |
| `make quality` | Evaluate the bilingual fixture corpus and write the JSON result |
| `make load` | Run local ASGI requests at 20/s for 15 minutes and record timing |
| `make package` | Rebuild and test before writing the release ZIP to dist |

Stop the watcher before producing a release. The CI workflow also defines browser, Helm, Docker and PostgreSQL checks. Follow the deployment gates in the operations guide before handling real traffic.
