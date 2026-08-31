# Admin console guide

`/admin/*` is a low-level operational and test console for the durable runtime;
it is not the product workflow UI.

- `AdminJobs.tsx` and `AdminJobDetail.tsx` inspect runtime jobs and traces.
- `AdminChat.tsx` submits Analyst or full-flow console jobs.
- `ValidationSubmission.tsx` and `ResearchSubmission.tsx` submit typed jobs.
- Result views preserve raw, typed runtime output for inspection.

Use `runtimeClient.ts` and `runtimeTypes.ts` directly here. Keep product-facing
workflow presentation in `components/runtime/`. When adding an admin route,
also add it to `App.tsx`, document its purpose in `frontend/README.md`, and
validate the submission/result shape against the runtime API.

