# myAgriFlow - fieldnode-loop worker

Mistral Workflows worker that runs the FieldNode agent loop: a router step, then a
validator step in a bounded loop (default max 2, then escalate). Every run is appended
to a Notion run log and pushed to a dashboard `/api/runs` endpoint.

## Layout

- `apps/worker/src/worker/workflows/` - workflow + activities + prompts
- `apps/worker/src/worker/entrypoints/worker.py` - worker entrypoint (auto-discovers workflows)
- `apps/worker/tests/` - local tests (all side effects mocked)
- `deploy/docker/Dockerfile.worker` - image built by the managed deployment

## Run locally

    cd apps/worker
    uv sync
    printf 'MISTRAL_API_KEY=<key>\n' > .env   # local only, gitignored
    cd ../.. && mistral dev

## Test

    cd apps/worker && uv run pytest -q

## Deploy (managed)

Push to GitHub, install the Mistral GitHub App on the repo, then create a managed
deployment with build directory `.` and Dockerfile path `deploy/docker/Dockerfile.worker`.
Runtime configuration is injected as environment variables (workspace secrets):
`NOTION_TOKEN`, `NOTION_CONTEXT_PAGE_ID`, `NOTION_LOG_PAGE_ID`, `DASHBOARD_URL`, `LOOP_MODEL`.

## Trigger one run

    curl -X POST https://api.mistral.ai/v1/workflows/fieldnode-loop/execute \
      -H "Authorization: Bearer $MISTRAL_API_KEY" \
      -H "Content-Type: application/json" \
      -d '{"input": {"cmd": "run-loop", "run_label": "manual"}, "wait_for_result": false}'
