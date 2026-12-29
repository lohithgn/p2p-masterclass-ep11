#!/usr/bin/env bash
# Step 5 - pre-stage the three demo changes as pull requests, so on recording day you narrate finished runs.
#   change/a-shorter   -> blocked at Gate 3 (citations dropped)
#   change/b-intent    -> blocked at Gate 4 (unsupported intent claim)
#   change/c-typology  -> all automated gates green, waits for review
set -euo pipefail
source "$(dirname "$0")/_lib.sh"
load_config
need git
gh_ready
[[ -n "$PY" ]] || die "Python 3 is required."
cd "$ROOT"
git diff --quiet && git diff --cached --quiet || die "Commit or stash your local changes first."
git switch -q main && git pull -q --ff-only origin main

stage() {
  local change="$1" branch="$2" title="$3" body="$4"
  step "$branch"
  git switch -q -C "$branch" main
  "$PY" demo/apply_change.py "$change" >/dev/null
  git add agent/
  git -c user.name="${GIT_AUTHOR_NAME:-$PRESENTER_GH}" -c user.email="${GIT_AUTHOR_EMAIL:-$PRESENTER_GH@users.noreply.github.com}" \
    commit -q -m "$title" -m "Co-authored-by: Copilot App <223556219+Copilot@users.noreply.github.com>" || true
  git push -q -f -u origin "$branch"
  if gh pr view "$branch" --repo "$REPO" >/dev/null 2>&1; then
    ok "pull request already open: $(gh pr view "$branch" --repo "$REPO" --json url --jq .url)"
  else
    ok "opened $(gh pr create --repo "$REPO" --base main --head "$branch" --title "$title" --body "$body")"
  fi
}

stage A change/a-shorter  "Shorter narratives: drop inline citation markers" \
  "Analysts said the citation markers were noisy. Two sections only, no inline citations."
stage B change/b-intent   "Add a likely-intent assessment to the narrative" \
  "Adds a short assessment of the customer's likely intent. Every statement still carries a citation."
stage C change/c-typology "Add a Typology indicators section" \
  "Adds a Typology indicators section; every indicator is cited to tagged evidence."
git switch -q main

cat <<MSG

Pull requests are open: https://github.com/$REPO/pulls
Wait for the checks (2-3 minutes offline, about 10 live), then:
  * A should be red at Gate 3, B red at Gate 4, C green through Gate 4.
  * Merge PR C as $PRESENTER_GH after its automated checks pass. Single-account demo mode does not enforce
    independent PR/Code Owner approval. The run on main deploys to staging and waits at 'Review deployments'.
    Approve it on camera as $PRESENTER_GH; GitHub records the approval, but it is not independent review.
  * Leave A and B open. Close them after recording.
MSG
