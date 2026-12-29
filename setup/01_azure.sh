#!/usr/bin/env bash
# Step 1 (live production) - provision Azure for the release pipeline.
#
# Hybrid recording setup: Gates 3-5 run offline in GitHub Actions; only the production job reaches Azure.
# Creates, in one resource group:
#   * 1 Foundry resource + project for production (Entra ID only, no keys) with the agent model deployment
#   * 1 user-assigned identity federated to the GitHub 'production' environment only (OIDC, no secrets)
#   * Foundry User for that identity on the production resource; the presenter also gets it to view agent versions
#   * an immutable (version-level WORM) storage container for release records, writable only by production
#
# The federated credential must match the repository's OIDC subject exactly. Repositories created after
# 15 July 2026 use the immutable format (owner and repo IDs), so this step creates the empty GitHub repo
# first if needed and trusts both subject formats.
#
# Safe to re-run: the Bicep deployment is idempotent. Takes 5-10 minutes.
set -euo pipefail
source "$(dirname "$0")/_lib.sh"
load_config
require GH_OWNER GH_REPO AZ_LOCATION AZ_RESOURCE_GROUP AZ_PREFIX AGENT_MODEL_NAME AGENT_MODEL_VERSION DEPLOYMENT_SKU
[[ "$AZ_PREFIX" =~ ^[a-z0-9]{3,10}$ ]] || die "AZ_PREFIX must be 3-10 lowercase letters or digits."
[[ -n "$PY" ]] || die "Python 3 is required to read the deployment outputs."
az_ready
gh_ready

step "Signed in"
az account show --query "{subscription:name, id:id, user:user.name}" -o table

step "GitHub repository $REPO (needed for the OIDC subject)"
if ! gh repo view "$REPO" >/dev/null 2>&1; then
  gh repo create "$REPO" "--$REPO_VISIBILITY" \
     --description "P2P for Agents - Episode 11: shipping a change without breaking evidence (synthetic data)" >/dev/null
  ok "created (empty)"
fi
OWNER_ID="$(gh api "users/$GH_OWNER" --jq .id)"
REPO_ID="$(gh api "repos/$REPO" --jq .id)"
SUBJECT_LEGACY="repo:$REPO:environment:production"
SUBJECT_IMMUTABLE="repo:$GH_OWNER@$OWNER_ID/$GH_REPO@$REPO_ID:environment:production"
ok "$SUBJECT_LEGACY"
ok "$SUBJECT_IMMUTABLE"

step "Registering resource providers"
for ns in Microsoft.CognitiveServices Microsoft.ManagedIdentity Microsoft.Storage; do
  az provider register --namespace "$ns" --wait -o none && ok "$ns"
done

step "Checking model availability"
skus="$(az cognitiveservices model list -l "$AZ_LOCATION" \
        --query "[?model.name=='$AGENT_MODEL_NAME' && model.version=='$AGENT_MODEL_VERSION'].model.skus[].name" -o tsv 2>/dev/null | tr '\t\r\n' '   ')"
if [[ " $skus " == *" $DEPLOYMENT_SKU "* ]]; then
  ok "$AGENT_MODEL_NAME $AGENT_MODEL_VERSION is available as $DEPLOYMENT_SKU in $AZ_LOCATION"
else
  az cognitiveservices model list -l "$AZ_LOCATION" \
    --query "[?model.name=='$AGENT_MODEL_NAME'].{version:model.version, lifecycle:model.lifecycleStatus}" -o table || true
  [[ "${SKIP_MODEL_CHECK:-false}" == "true" ]] || die "Change the model, version, SKU or region in setup.env (or set SKIP_MODEL_CHECK=true)."
fi

step "Presenter identity (Foundry User on production, to show agent versions in the portal)"
PRESENTER_OID="$(az ad signed-in-user show --query id -o tsv 2>/dev/null | tr -d '\r' || true)"
if [[ -n "$PRESENTER_OID" ]]; then ok "object id $PRESENTER_OID"; else warn "Could not read your object id; skipping the portal role for you."; fi

step "Resource group $AZ_RESOURCE_GROUP"
az group create -n "$AZ_RESOURCE_GROUP" -l "$AZ_LOCATION" --tags workload=p2p-ep11-narrative-agent -o none
ok "ready"

step "Deploying infra/main.bicep (5-10 minutes)"
# Array parameter via a file: inline JSON does not survive az.cmd quoting on Windows.
PARAMS="$ROOT/setup/.deploy-params.json"
printf '{"$schema":"https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#","contentVersion":"1.0.0.0","parameters":{"githubSubjects":{"value":["%s","%s"]}}}\n' \
  "$SUBJECT_LEGACY" "$SUBJECT_IMMUTABLE" > "$PARAMS"
az deployment group create \
  -g "$AZ_RESOURCE_GROUP" -n ep11-release-pipeline \
  -f "$ROOT/infra/main.bicep" \
  -p "@$PARAMS" \
  -p prefix="$AZ_PREFIX" location="$AZ_LOCATION" \
     agentModelName="$AGENT_MODEL_NAME" agentModelVersion="$AGENT_MODEL_VERSION" \
     deploymentSku="$DEPLOYMENT_SKU" agentCapacity="${AGENT_CAPACITY:-30}" \
     presenterPrincipalId="$PRESENTER_OID" \
     deployReleaseRecordStore="${DEPLOY_RELEASE_RECORD_STORE:-true}" \
     releaseRecordRetentionDays="${RELEASE_RECORD_RETENTION_DAYS:-1}" \
  -o none
ok "deployment succeeded"

step "Saving outputs for the GitHub step"
az deployment group show -g "$AZ_RESOURCE_GROUP" -n ep11-release-pipeline --query properties.outputs -o json > "$DEPLOY_JSON"
TENANT_ID="$(az account show --query tenantId -o tsv | tr -d '\r')"
"$PY" - "$DEPLOY_JSON" "$OUTPUTS" "$TENANT_ID" "$AZ_SUBSCRIPTION_ID" <<'PY'
import json, sys
src, dst, tenant, sub = sys.argv[1:]
o = json.load(open(src))
lines = [f'AZURE_TENANT_ID="{tenant}"', f'AZURE_SUBSCRIPTION_ID="{sub}"',
         f'RELEASE_RECORD_ACCOUNT="{o["releaseRecordAccount"]["value"]}"']
for e in o["environments"]["value"]:
    p = e["name"].upper()
    lines += [f'{p}_ACCOUNT_NAME="{e["accountName"]}"',
              f'{p}_PROJECT_NAME="{e["projectName"]}"',
              f'{p}_AZURE_CLIENT_ID="{e["clientId"]}"',
              f'{p}_AZURE_OPENAI_ENDPOINT="{e["openAiEndpoint"]}"',
              f'{p}_AZURE_AI_PROJECT_ENDPOINT="{e["projectEndpoint"]}"',
              f'{p}_NARRATIVE_MODEL_DEPLOYMENT="{e["agentDeployment"]}"']
open(dst, "w", newline="\n").write("\n".join(lines) + "\n")
for l in lines:
    print("    " + l)
PY

cat <<MSG

Azure is ready. Role assignments can take 5-10 minutes to take effect.
Next: setup/02_github.sh --live
MSG
