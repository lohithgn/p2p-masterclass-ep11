#!/usr/bin/env bash
# Step 4 - make the gates non-bypassable: branch ruleset on main.
#   * pull request required; approvals and Code Owner review are disabled only in single-account demo mode
#   * multi-account mode requires 1 approval, Code Owner review, and approval of the last push
#   * Gates 2, 3 and 4 are required status checks
#   * no force pushes, no deletion, nobody on the bypass list
# Re-running updates the existing ruleset.
set -euo pipefail
source "$(dirname "$0")/_lib.sh"
load_config
require GH_OWNER GH_REPO
gh_ready

SINGLE_ACCOUNT_DEMO="${SINGLE_ACCOUNT_DEMO:-false}"
if [[ "$SINGLE_ACCOUNT_DEMO" == "true" ]]; then
  REQUIRED_APPROVALS=0
  REQUIRE_CODE_OWNER_REVIEW=false
  REQUIRE_LAST_PUSH_APPROVAL=false
else
  REQUIRED_APPROVALS=1
  REQUIRE_CODE_OWNER_REVIEW=true
  REQUIRE_LAST_PUSH_APPROVAL=true
fi

NAME="main - release gates"
BODY="$(cat <<JSON
{
  "name": "$NAME",
  "target": "branch",
  "enforcement": "active",
  "bypass_actors": [],
  "conditions": { "ref_name": { "include": ["~DEFAULT_BRANCH"], "exclude": [] } },
  "rules": [
    { "type": "deletion" },
    { "type": "non_fast_forward" },
    { "type": "pull_request", "parameters": {
        "required_approving_review_count": $REQUIRED_APPROVALS,
        "require_code_owner_review": $REQUIRE_CODE_OWNER_REVIEW,
        "dismiss_stale_reviews_on_push": true,
        "require_last_push_approval": $REQUIRE_LAST_PUSH_APPROVAL,
        "required_review_thread_resolution": false } },
    { "type": "required_status_checks", "parameters": {
        "strict_required_status_checks_policy": false,
        "required_status_checks": [
          { "context": "Gate 2 - Build and unit tests" },
          { "context": "Gate 3 - Evidence contract" },
          { "context": "Gate 4 - Foundry evaluation" } ] } }
  ]
}
JSON
)"

step "Branch ruleset on main"
ID="$(gh api "repos/$REPO/rulesets" --jq ".[] | select(.name==\"$NAME\") | .id" 2>/dev/null || true)"
if [[ -n "$ID" ]]; then
  gh api -X PUT "repos/$REPO/rulesets/$ID" --input - >/dev/null <<< "$BODY" && ok "updated ruleset $ID"
else
  gh api -X POST "repos/$REPO/rulesets" --input - >/dev/null <<< "$BODY" && ok "created"
fi

cat <<MSG

main is protected. PRs and automated checks remain required.
Note: the three required checks only run when a pull request touches agent/, gates/, data/ or deploy/
(the workflow's path filter). A pull request that changes nothing in those folders will wait on them.
Next: setup/05_stage_demo.sh
MSG
if [[ "$SINGLE_ACCOUNT_DEMO" == "true" ]]; then
  echo "Single-account demo mode: independent PR and Code Owner approval are intentionally not required."
fi
echo "Check it: https://github.com/$REPO/settings/rules"
