# FieldNode Dashboard (Mistral Studio app)

Live admin dashboard for the `fieldnode-loop` agent workflow: run log, status
counts, loops-used sparkline, validator scores, and router control buttons
(pause / resume / status / abort) posted to `/api/commands`.

The workflow pushes every run to `POST /api/runs` when the `DASHBOARD_URL`
secret is set on the `fieldnode-prod` deployment.

## Deploy (run on your machine, from a clone of myAgriFlow)

```bash
git clone https://github.com/ferd-aboubakr/myAgriFlow.git
cd myAgriFlow/apps/dashboard

# 1. scaffold the Studio app: web + api only (do NOT combine --preset with --caps,
#    the CLI rejects it; --caps alone is enough, "apps" is added automatically)
mistral init fieldnode-dashboard --caps tanstack-start,fastapi -y

# 2. overwrite the scaffold files with the drop-in files from this repo
cp apps/api/main.py apps/api/runs.json <scaffold>/apps/api/
mkdir -p <scaffold>/apps/web/src/pages <scaffold>/apps/web/src/routes
cp apps/web/src/pages/Dashboard.tsx <scaffold>/apps/web/src/pages/
cp apps/web/src/routes/index.tsx    <scaffold>/apps/web/src/routes/   # serves Dashboard at /

# 3. point the scaffold at a new empty public repo and push
git remote add origin https://github.com/ferd-aboubakr/fieldnode-dashboard.git
git add -A && git commit -m "fieldnode dashboard app" && git push -u origin main

# 4. deploy + publish
mistral login && mistral context show
mistral deploy
mistral apps publish
```

Or simply run the one-shot script from the Vibe chat (`deploy-dashboard.sh`),
which does all of the above.

Then set `DASHBOARD_URL=<printed app URL>` as a secret on the `fieldnode-prod`
workflow deployment in Mistral Studio and redeploy it once.

Fallback if the Apps product is unavailable on your plan: the Notion run-log page
in the research hub is the dashboard of record.
