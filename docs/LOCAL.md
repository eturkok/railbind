# Local development and the offline demo

**Offline edition** — Open `dist/RailBind_Demo.html` directly in a modern browser. It bundles the same screens with a separate in-memory adapter. The decision data and model responses are examples. TXT search matches words locally. The demo never connects to a server. Refreshing resets changes and test history while browser preferences are retained when storage is available.

## Start locally

From the extracted railbind directory on macOS or Linux, use Python 3.14 and run

```sh
./run.sh
```

Open [RailBind](http://127.0.0.1:8080) when Uvicorn is ready. On macOS, double-clicking `RailBind.command` starts the same command. Keep the terminal open. Press Control+C to stop. Use `PORT=8090 ./run.sh` to change the local port. The first launch installs Python dependencies from your configured package index into .venv. This archive includes the compiled UI. Building from a source checkout also requires Node.js 26 and npm. The service console needs the API and must be served over HTTP.

This launcher is for one local developer. It binds to loopback, stores the workspace in railbind.db and allows local requests without a token. Keep it off shared networks and out of reverse proxies. Development starts with deterministic model fixtures, example targets and no generated traffic. The fixtures and token counts are synthetic. Production starts with policy templates and no targets or model profiles.

1. Open **Playground** with the Employee assistant target. Run **Standard**, **Email** and **Output block**. Inspect the input and output steps and the decision log.
2. Open **Policies**. Save a shared draft or a new version. Existing targets keep their assigned versions. Compare with a candidate in Playground before applying it in **Targets**.
3. Review actual decisions in **Overview**. Playground calls count as events. **Decision logs** lists the latest 2,000 events, supports filtering and exports metadata. Period metrics use all retained events in the selected window.
4. Use the top toolbar or **Settings** to switch between English and Türkçe, and between Light and Dark. The defaults are English and Light even on a Turkish OS. The browser keeps these choices separately. User-entered names and model answers stay unchanged.

## Two services and PostgreSQL

Use Docker Compose v2 with optional env_file support. The generator creates a private .env once. Run it only for a new development environment.

```sh
python3 scripts/dev_env.py
docker compose up -d --build --wait
```

Open the console on loopback port 8080. Runtime listens on loopback port 8081. Compose stores only a database password in .env. Use `RB_URL=http://127.0.0.1:8081 .venv/bin/python scripts/smoke.py` for a fresh development stack.

To include the isolated document worker and ClamAV, use `docker compose -f compose.yaml -f compose.files.yaml up -d --build --wait`. Allow time for signature updates. For remote connections supply the endpoint map and secret references through a private .models.env before starting Compose. Upload tests need a working scanner and a verified remote embedding model. See the [operations guide](OPERATIONS.md).

## Runtime contract

With the loopback launcher, try

```sh
curl -sS http://127.0.0.1:8080/v1/evaluate \
  -H 'Content-Type: application/json' \
  -d '{"target":"staff-chat","stage":"input","text":"test@example.org"}'

curl -sS http://127.0.0.1:8080/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"staff-chat","messages":[{"role":"user","content":"Hello"}],"stream":false}'
```

For the local split runtime change the port to 8081. In a deployment, use the corresponding gateway base URL. The gateway authenticates the caller, checks the selected target and forwards the request without caller credentials.

- **Decision API** returns HTTP 200 with decision, reason_codes, policy_versions and trace_id. The gateway submits each required stage and must enforce the result. Stop processing on errors or missing decisions.
- **Chat proxy** selects the target by model ID. It accepts at most 32 plain-text messages, with a final user message, plus temperature and max_tokens. It supports a single complete response. Streaming, tools, images and arbitrary upstream parameters are excluded. An input block prevents generation. An output block withholds the completion. HTTP 403 indicates a content block (POLICY_BLOCKED) or an origin mismatch (ORIGIN_DENIED), 422 a rejected request, 429 capacity exhaustion and 503 an unavailable required dependency.
- **Documents** are limited to Playground tests. The public proxy does not accept attachments or external evidence. A target requiring evidence blocks when no source is present.

## Build and verify

```sh
make setup
make lint
make quality
make package
```

Packaging runs the checks, builds both consoles and includes optional local JSON results from reports. The workspace database, credentials and dependency caches are excluded. Run `make load` for a separate 15-minute local ASGI check. See THIRD_PARTY_NOTICES.txt for bundled browser code.

## Release status

This is a deployment candidate. Local tests cover the policy engine, API, components, palette and storage. The CI workflow also defines browser, chart, and split-service checks. Running the workflow, measuring the real upstreams and passing the two-environment pilot remain release gates. See [Operations](OPERATIONS.md) for the exact limits of the included evidence.
