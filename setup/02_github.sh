#!/usr/bin/env bash
# Step 2 - create and configure the GitHub repo.
#
#   setup/02_github.sh           GitHub-only rehearsal: pipeline runs with DEMO_MODE=offline, no Azure needed
#   setup/02_github.sh --live    also writes the Azure identities and endpoints from step 1 into the environments
#
# Does: writes CODEOWNERS, creates the repo and pushes, optionally invites a separate reviewer,
# creates the dev / staging / production environments, and sets repository/environment variables.
# The branch ruleset on main is a separate, last step (setup/04_protect_main.sh) so step 3 can still push.
set -euo pipefail
source "$(dirname "$0")/_lib.sh"
load_config
require GH_OWNER GH_REPO PRESENTER_GH REVIEWER_GH PRODUCTION_REVIEWERS SINGLE_ACCOUNT_DEMO
LIVE=false; [[ "${1:-}" == "--live" ]] && LIVE=true
[[ "$SINGLE_ACCOUNT_DEMO" == "true" || "$SINGLE_ACCOUNT_DEMO" == "false" ]] || die "SINGLE_ACCOUNT_DEMO must be true or false."
if [[ "$SINGLE_ACCOUNT_DEMO" == "true" ]]; then
  [[ "$PRESENTER_GH" == "$REVIEWER_GH" ]] || die "For SINGLE_ACCOUNT_DEMO=true, PRESENTER_GH and REVIEWER_GH must match."
else
  [[ "$PRESENTER_GH" != "$REVIEWER_GH" ]] || die "For SINGLE_ACCOUNT_DEMO=false, use a separate REVIEWER_GH account."
fi
need git
gh_ready
$LIVE && load_outputs
cd "$ROOT"

step "Writing .github/CODEOWNERS (Gate 1)"
cat > .github/CODEOWNERS <<CO
# Gate 1 -- who must review a change before it can merge (enforced by the ruleset on main).
/agent/prompt.md               $OWNERS_PLATFORM $OWNERS_MLRO
/agent/narrative_schema.json   $OWNERS_MLRO $OWNERS_PLATFORM
/agent/agent.yaml              $OWNERS_PLATFORM_ENG
/data/golden_cases.jsonl       $OWNERS_QA $OWNERS_MODEL_RISK
/gates/thresholds.yaml         $OWNERS_MODEL_RISK
/gates/                        $OWNERS_PLATFORM_ENG
/.github/                      $OWNERS_PLATFORM_ENG
CO
ok "prompt + schema -> $OWNERS_MLRO; thresholds -> $OWNERS_MODEL_RISK"

step "Repository $REPO ($REPO_VISIBILITY)"
if gh repo view "$REPO" >/dev/null 2>&1; then
  ok "exists"
else
  # Created empty first, so environments and variables exist before the first push triggers the pipeline.
  gh repo create "$REPO" "--$REPO_VISIBILITY" \
     --description "P2P for Agents - Episode 11: shipping a change without breaking evidence (synthetic data)" >/dev/null
  ok "created"
fi
VIS="$(gh repo view "$REPO" --json visibility --jq .visibility)"
[[ "$VIS" == "PUBLIC" ]] || warn "Repo is $VIS: required reviewers need GitHub Enterprise on a private repo. Check Settings > Environments > production after this step."

step "Reviewer access"
if [[ "$REVIEWER_GH" == "$GH_OWNER" ]]; then
  ok "$REVIEWER_GH owns the repository; no collaborator invite needed"
elif [[ "$(gh api "repos/$REPO/collaborators/$REVIEWER_GH" -i 2>/dev/null | head -1)" == *204* ]]; then
  ok "$REVIEWER_GH already has access"
else
  gh api -X PUT "repos/$REPO/collaborators/$REVIEWER_GH" -f permission=push >/dev/null
  warn "Invited $REVIEWER_GH with write access. Sign in as that account and accept the invite before step 5."
fi

reviewers_json() {
  local r out="" id
  for r in $PRODUCTION_REVIEWERS; do
    r="${r#@}"
    if [[ "$r" == */* ]]; then
      id="$(gh api "orgs/${r%%/*}/teams/${r##*/}" --jq .id)"; out+="{\"type\":\"Team\",\"id\":$id},"
    else
      id="$(gh api "users/$r" --jq .id)"; out+="{\"type\":\"User\",\"id\":$id},"
    fi
  done
  printf '[%s]' "${out%,}"
}

main_only() {
  local env="$1"
  gh api "repos/$REPO/environments/$env/deployment-branch-policies" --jq '.branch_policies[].name' 2>/dev/null | grep -qx main \
    || gh api -X POST "repos/$REPO/environments/$env/deployment-branch-policies" -f name=main -f type=branch >/dev/null
}

step "Environments"
gh api -X PUT "repos/$REPO/environments/dev" --input - >/dev/null <<< '{"deployment_branch_policy": null}'
ok "dev         - any branch (pull requests run Gates 3-4 here)"
gh api -X PUT "repos/$REPO/environments/staging" --input - >/dev/null <<< \
  '{"deployment_branch_policy": {"protected_branches": false, "custom_branch_policies": true}}'
main_only staging
ok "staging     - main only"
PREVENT_SELF_REVIEW=true
if [[ "$SINGLE_ACCOUNT_DEMO" == "true" ]]; then PREVENT_SELF_REVIEW=false; fi
gh api -X PUT "repos/$REPO/environments/production" --input - >/dev/null <<JSON
{"wait_timer": 0, "prevent_self_review": $PREVENT_SELF_REVIEW, "can_admins_bypass": false,
 "reviewers": $(reviewers_json),
 "deployment_branch_policy": {"protected_branches": false, "custom_branch_policies": true}}
JSON
main_only production
ok "production  - main only, required reviewers: $PRODUCTION_REVIEWERS, prevent_self_review=$PREVENT_SELF_REVIEW, no admin bypass"

step "Variables"
setvar() { gh variable set "$1" --repo "$REPO" ${3:+--env "$3"} --body "$2" >/dev/null && ok "${3:-repo}: $1"; }
gh variable list --repo "$REPO" --json name --jq '.[].name' | grep -x DEMO_MODE >/dev/null || setvar DEMO_MODE offline
if $LIVE; then
  setvar AZURE_TENANT_ID "$AZURE_TENANT_ID"
  setvar AZURE_SUBSCRIPTION_ID "$AZURE_SUBSCRIPTION_ID"
  for name in AZURE_CLIENT_ID AZURE_OPENAI_ENDPOINT AZURE_AI_PROJECT_ENDPOINT NARRATIVE_MODEL_DEPLOYMENT; do
    v="PRODUCTION_${name}"; setvar "$name" "${!v}" production
  done
  # The blob upload needs the storage account reachable from GitHub-hosted runners. Tenants that force storage
  # publicNetworkAccess=Disabled (Azure Policy 'modify') need a private/self-hosted runner instead; skip it there.
  if [[ -n "${RELEASE_RECORD_ACCOUNT:-}" ]]; then
    PNA="$(az storage account show -n "$RELEASE_RECORD_ACCOUNT" --query publicNetworkAccess -o tsv 2>/dev/null | tr -d '\r' || true)"
    if [[ "$PNA" == "Enabled" ]]; then
      setvar RELEASE_RECORD_ACCOUNT "$RELEASE_RECORD_ACCOUNT" production
    else
      gh variable delete RELEASE_RECORD_ACCOUNT --repo "$REPO" --env production >/dev/null 2>&1 || true
      warn "$RELEASE_RECORD_ACCOUNT has public network access '$PNA' (tenant policy): release record stays a run artifact + agent version metadata."
    fi
  fi
  setvar PRODUCTION_MODE live
  ok "Hybrid: Gates 3-5 stay offline (DEMO_MODE=offline); the approved production job deploys to Azure (PRODUCTION_MODE=live)."
fi

step "Pushing the code"
[[ -d .git ]] || git init -q -b main
git remote get-url origin >/dev/null 2>&1 || git remote add origin "https://github.com/$REPO.git"
git add -A
git -c user.name="${GIT_AUTHOR_NAME:-$PRESENTER_GH}" -c user.email="${GIT_AUTHOR_EMAIL:-$PRESENTER_GH@users.noreply.github.com}" \
  commit -q -m "Episode 11: narrative agent release pipeline" \
  -m "Co-authored-by: Copilot App <223556219+Copilot@users.noreply.github.com>" || true
git push -q -u origin main
ok "pushed to main. This first push runs the pipeline once; it should stop at 'Review deployments' (Gate 6)."

cat <<MSG

GitHub is configured: https://github.com/$REPO
Next: setup/04_protect_main.sh
MSG
