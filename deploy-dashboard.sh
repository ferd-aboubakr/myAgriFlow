#!/usr/bin/env bash
# deploy-dashboard.sh - one-shot setup for the FieldNode dashboard/admin app.
# Run on YOUR machine (needs internet, git, and the Mistral CLI):
#   curl -fsSL https://mistral.ai/cli/install.sh | MISTRAL_INSTALL_BUN=1 bash
#   bash deploy-dashboard.sh
set -euo pipefail

DASH_REPO="https://github.com/ferd-aboubakr/fieldnode-dashboard.git"
SRC_REPO="https://github.com/ferd-aboubakr/myAgriFlow.git"
WORK="${1:-$HOME/fieldnode-dashboard}"

echo "== 1. scaffold the Studio app (web + api, no db/worker needed) =="
rm -rf "$WORK"
mistral init "$WORK" --preset app --caps tanstack-start,fastapi -y
cd "$WORK"

echo "== 2. drop in the FieldNode dashboard files from myAgriFlow =="
TMP=$(mktemp -d)
git clone --depth 1 "$SRC_REPO" "$TMP/myagriflow"
cp "$TMP/myagriflow/apps/dashboard/apps/api/main.py"     apps/api/main.py
cp "$TMP/myagriflow/apps/dashboard/apps/api/runs.json"  apps/api/runs.json
mkdir -p apps/web/src/pages
cp "$TMP/myagriflow/apps/dashboard/apps/web/src/pages/Dashboard.tsx" apps/web/src/pages/Dashboard.tsx
cp "$TMP/myagriflow/apps/dashboard/LICENSE" LICENSE 2>/dev/null || true
cat "$TMP/myagriflow/apps/dashboard/.gitignore" >> .gitignore 2>/dev/null || true
rm -rf "$TMP"

echo "== 3. push to GitHub (create the empty repo first if it does not exist) =="
if git remote get-url origin >/dev/null 2>&1; then
  :
else
  if gh auth status >/dev/null 2>&1; then
    gh repo create fieldnode-dashboard --public --source . --remote origin --push
  else
    echo "Create an EMPTY public repo named fieldnode-dashboard at github.com/new,"
    echo "then re-run this script (it will attach it as origin and push)."
    git remote add origin "$DASH_REPO"
    git add -A && git commit -m "fieldnode dashboard app" && git push -u origin HEAD
  fi
fi
git add -A && git commit -m "fieldnode dashboard app" --allow-empty || true
git push -u origin HEAD 2>/dev/null || git push -u origin main

echo "== 4. deploy to Mistral Studio and publish to the catalog =="
mistral login
mistral context show
mistral deploy
mistral apps publish

echo
echo "DONE. Copy the printed app URL, then set it as DASHBOARD_URL in the"
echo "Secrets of the fieldnode-prod workflow deployment in Studio and redeploy it once."
