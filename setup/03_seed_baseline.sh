#!/usr/bin/env bash
# Step 3 (live mode only) - seed the live production baseline, then switch the pipeline to live.
#
# Gate 4 compares every change with the version in production. Live judge scores are on a different
# scale from the offline proxy, so live mode keeps its own baseline: gates/baseline/production_baseline.live.json.
# This runs the CURRENT production prompt against your dev Foundry project, checks it passes the evidence
# contract, scores it with the judge model, commits the baseline and sets DEMO_MODE=live.
# Run it before step 4 (the ruleset blocks direct pushes to main afterwards).
set -euo pipefail
source "$(dirname "$0")/_lib.sh"
load_config
load_outputs
[[ -n "$PY" ]] || die "Python 3.10+ is required."
need git
az_ready
gh_ready
cd "$ROOT"

step "Python environment"
[[ -d .venv ]] || "$PY" -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate 2>/dev/null || source .venv/Scripts/activate
python -m pip install -q --upgrade pip
python -m pip install -q -r requirements.txt
ok "dependencies installed"

export DEMO_MODE=live
export AZURE_OPENAI_ENDPOINT="$DEV_AZURE_OPENAI_ENDPOINT"
export AZURE_AI_PROJECT_ENDPOINT="$DEV_AZURE_AI_PROJECT_ENDPOINT"
export NARRATIVE_MODEL_DEPLOYMENT="$DEV_NARRATIVE_MODEL_DEPLOYMENT"
export EVAL_MODEL_DEPLOYMENT="$DEV_EVAL_MODEL_DEPLOYMENT"
export EVAL_MODEL_IS_REASONING="$EVAL_MODEL_IS_REASONING"

step "Production version of the agent"
python demo/apply_change.py baseline >/dev/null
git diff --quiet -- agent/ || die "agent/ differs from the committed production version. Commit or reset it first."
ok "agent/ is the production version"

step "Generating narratives for the 12 golden cases (live model, dev project)"
python agent/narrative_agent.py --mode live

step "Gate 3 on the production version"
python gates/evidence_contract.py || die "The production prompt fails the evidence contract with the live model. Tune agent/prompt.md (or the model) before recording; the demo assumes production passes."

step "Scoring with the judge model (a few minutes)"
python gates/eval_gate.py --mode live --write-baseline
cat gates/baseline/production_baseline.live.json

step "Committing the baseline"
git add gates/baseline/production_baseline.live.json
git -c user.name="${GIT_AUTHOR_NAME:-$PRESENTER_GH}" -c user.email="${GIT_AUTHOR_EMAIL:-$PRESENTER_GH@users.noreply.github.com}" \
  commit -q -m "Seed live production baseline for Gate 4" \
  -m "Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>" || true
gh variable set DEMO_MODE --repo "$REPO" --body live >/dev/null
ok "DEMO_MODE=live"
if git push -q origin main 2>/dev/null; then
  ok "pushed to main (this run is live: it should stop at 'Review deployments')"
else
  warn "main is protected; opening a pull request instead."
  git switch -q -c chore/live-baseline && git push -q -u origin chore/live-baseline
  gh pr create --base main --head chore/live-baseline --title "Seed live production baseline for Gate 4" \
     --body "Live judge scores for the production prompt, used by Gate 4 as the regression baseline." >/dev/null
  git switch -q main
fi

cat <<MSG

Baseline seeded. Optional dry run of the whole pipeline locally against dev:
  source .venv/bin/activate && python demo/run_pipeline_local.py --change C --mode live
Next: setup/04_protect_main.sh
MSG
