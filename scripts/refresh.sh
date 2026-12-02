#!/usr/bin/env bash
# Manual refresh from a laptop: same as .github/workflows/refresh.yml, which
# runs this every 10 minutes on GitHub. Pulls both teams' WOM gains, writes
# snapshot.json, and pushes it to the "data" branch.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DATA="$ROOT/.data"   # git worktree checked out on the data branch
cd "$ROOT"

if [ ! -e "$DATA/.git" ]; then
  git fetch --quiet origin data
  git worktree add --quiet "$DATA" data
fi
git -C "$DATA" pull --quiet --ff-only origin data

uv run --quiet scout/bingo_scout.py --out "$DATA/snapshot.json" --state "$DATA/state"

cd "$DATA"
git add snapshot.json state
if git diff --cached --quiet; then
  echo "No change in snapshot."
  exit 0
fi
git commit --quiet -m "data: snapshot $(date -u +%Y-%m-%dT%H:%MZ)" \
  -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
git push --quiet origin data
echo "Pushed snapshot $(git rev-parse --short HEAD)."
