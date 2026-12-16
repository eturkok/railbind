# A five-minute console tour

Start a new development workspace with [Quick start](../README.md#quick-start). The registered example models run locally. For the offline walkthrough, build the standalone HTML after setup with `npm --prefix web run demo`.

1. **Playground**. Choose Employee assistant. Run the standard, email and output block examples. Compare the stages. In the email case the protected model never runs. In the output case generation finishes but the response is withheld.
2. **Policies**. Select New policy, then One-time codes. Inspect the category, instruction, examples and action. Save a version. A draft is shared across the workspace and cannot affect running routes.
3. **Guardrails**. Combine the new version with Base protection. Call the guardrail Support. Compare it with the active route using the exact examples from the written policy. A local fixture only knows its examples. A structured Guardian can judge unseen text.
4. **Targets**. Bind Support to the employee chat route. Preview and apply. The existing route keeps its previous assignment in history.
5. **MCP servers**. Inspect the two discovered sample tools. In Guardrails, bind the same version to Operations tools. Leave both tool selectors at their route default. You can replace one tool’s guardrail later.
6. **Playground**. Select Operations tools. Supply a single JSON argument whose string value matches a saved example. Use a sample result. Confirm the tool was never invoked in this simulation.
7. **Decision logs**. Open an event to see policy versions, stage timing and the request ID. Use **Find in journal** to look up an exact gateway UUID or trace ID across retained records. The connected console also shows unresolved tool outcomes. In production, inspect delivery attempts and receipt times in the [audit panel](AUDIT.md). Use Targets to roll the assignment back and Release history to inspect revisions.

The [verification workflow](https://github.com/eturkok/railbind/actions/workflows/verify.yaml) captures chat and MCP rehearsal screens at 320, 390 and 1440 pixels. Open a successful run and download the railbind-application artifact for the screenshots. It uses a disposable workspace with synthetic content.

A production installation starts without models, tools or routes. Follow the [pilot guide](PILOT.md) to provision it. Always place the management console behind its own gateway.

[Policy examples in Turkish](POLICIES.tr.md) · [MCP examples](MCP.tr.md) · [Architecture](ARCHITECTURE.md)
