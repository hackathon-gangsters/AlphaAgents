# Workflow demo guide

This directory owns the `/demo` route only. It is a deterministic interaction
prototype: `demoScenario.ts` defines fixture nodes and timestamped events, and
`useDemoRun.ts` reduces those events into display state.

Keep it self-contained and network-free. Do not point it at the runtime API or
reuse its fixtures as production evidence. If a design is promoted into the
runtime workspace, implement the integration there and preserve this demo's
fixture-only contract unless the route is intentionally retired.

