#!/usr/bin/env bash
# Remove the Azure resources after recording. The GitHub repo is left alone (delete it yourself if you want:
# gh repo delete OWNER/REPO). Foundry resources are soft-deleted, so they are purged to free the names.
set -euo pipefail
source "$(dirname "$0")/_lib.sh"
load_config
require AZ_RESOURCE_GROUP AZ_LOCATION
az_ready
read -r -p "Delete resource group '$AZ_RESOURCE_GROUP' and everything in it? Type the name to confirm: " ans
[[ "$ans" == "$AZ_RESOURCE_GROUP" ]] || die "Cancelled."

step "Deleting $AZ_RESOURCE_GROUP (a few minutes)"
if ! az group delete -n "$AZ_RESOURCE_GROUP" --yes; then
  warn "Deletion failed. If a release record is still inside its retention period, wait until it expires"
  warn "(RELEASE_RECORD_RETENTION_DAYS) or delete the unlocked policy on the storage account, then re-run."
  exit 1
fi
ok "deleted"

if [[ -f "$OUTPUTS" ]]; then
  load_outputs
  step "Purging soft-deleted Foundry resources"
  for n in "${DEV_ACCOUNT_NAME:-}" "${STAGING_ACCOUNT_NAME:-}" "${PRODUCTION_ACCOUNT_NAME:-}"; do
    [[ -n "$n" ]] || continue
    az cognitiveservices account purge -l "$AZ_LOCATION" -g "$AZ_RESOURCE_GROUP" -n "$n" -o none 2>/dev/null && ok "$n" || warn "$n not found"
  done
  rm -f "$OUTPUTS" "$DEPLOY_JSON"
fi
echo; echo "Done. Set DEMO_MODE=offline in the repo if you keep using it without Azure."
