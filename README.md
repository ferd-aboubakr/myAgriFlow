# myAgriFlow - fieldnode-loop worker

Mistral Workflows worker that runs the FieldNode agent loop: a router step, then a
validator step in a bounded loop (default max 2, then escalate). Every run is appended
to a Notion run log and pushed to a dashboard `/api/runs` endpoint.

## Layout

- `apps/worker/src/worker/workflows/` - workflow + activities + prompts
- `apps/worker/src/worker/entrypoints/worker.py` - worker entrypoint (auto-discovers workflows)
- `apps/worker/tests/` - local tests (all side effects mocked)
- `deploy/docker/Dockerfile.worker` - image built by the managed deployment
- `apps/dashboard/` - drop-in source for the dashboard/admin app (Mistral Studio app)
- `docs/visuals/` - analysis charts (SVG) showcased below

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

A weekly schedule (Mondays 08:00 Africa/Casablanca) fires the same loop automatically.

## Dashboard / admin app

`apps/dashboard/` contains the full source of the admin dashboard (run log, status
charts, loops sparkline, router control buttons). Deploy it as a Mistral Studio app
and set its URL as `DASHBOARD_URL` on the workflow deployment. See
`apps/dashboard/README.md` for the 4-command deploy.

## Visual analysis (validated dataset, 2026-12-16)

Per-node BOM composition (full value, MAD, midpoints):

![Per-node BOM composition](docs/visuals/bom-pie.svg)

Year-1 price per hectare vs market benchmarks:

![Price positioning](docs/visuals/price-positioning.svg)

Year-1 unit economics per node (revenue 3,900 + 1,440 service = 5,340 MAD):

![Unit economics](docs/visuals/unit-economics.svg)

Cash required vs fablab-covered value per pilot node:

![Cash vs fablab](docs/visuals/cash-vs-fablab.svg)

Key validated numbers: pilot cash BOM 2,030-3,500 MAD/node (fablab stock covers
460-800 MAD of value per node), 5-node batch 10,150-17,500 MAD vs 11,700 MAD from
10 preorder deposits; year-1 margin 23-50% cash pilot, 55% at V1 (BOM 1,800).
Price sits below international benchmarks (2,670 vs 3,300-6,600 MAD/ha/yr),
supporting the low-entry land-coverage strategy.
