# Shared helpers for the setup scripts. Sourced, not run.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONFIG="$ROOT/setup/setup.env"
OUTPUTS="$ROOT/setup/.azure-outputs.env"
DEPLOY_JSON="$ROOT/setup/.deploy-outputs.json"
# On Windows, python3 can be the Microsoft Store placeholder, so use the first interpreter that actually runs.
PY=""
for _py in python3 python; do
  if command -v "$_py" >/dev/null 2>&1 && "$_py" -c "import sys" >/dev/null 2>&1; then PY="$(command -v "$_py")"; break; fi
done

step() { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
ok()   { printf '    \033[32mOK\033[0m  %s\n' "$*"; }
warn() { printf '    \033[33m!!\033[0m  %s\n' "$*" >&2; }
die()  { printf '\n\033[31mSTOP:\033[0m %s\n' "$*" >&2; exit 1; }

need() { command -v "$1" >/dev/null 2>&1 || die "'$1' is not installed. ${2:-}"; }

load_config() {
  [[ -f "$CONFIG" ]] || die "Copy setup/setup.env.example to setup/setup.env and fill it in."
  set -a; # shellcheck disable=SC1090
  source "$CONFIG"; set +a
  REPO="$GH_OWNER/$GH_REPO"
}

require() { local v; for v in "$@"; do [[ -n "${!v:-}" && "${!v}" != your-* && "${!v}" != second-* ]] || die "Set $v in setup/setup.env"; done; }

load_outputs() {
  [[ -f "$OUTPUTS" ]] || die "No Azure outputs found. Run setup/01_azure.sh first (or use the GitHub-only path)."
  set -a; # shellcheck disable=SC1090
  source "$OUTPUTS"; set +a
}

gh_ready() {
  need gh "Install the GitHub CLI: https://cli.github.com"
  gh auth status >/dev/null 2>&1 || die "Run 'gh auth login' first (as $PRESENTER_GH)."
  local me; me="$(gh api user --jq .login)"
  [[ "$me" == "$PRESENTER_GH" ]] || die "gh is signed in as '$me', not PRESENTER_GH='$PRESENTER_GH'. Run 'gh auth switch --user $PRESENTER_GH'."
  # git pushes use the same verified gh account, not whatever another credential helper has cached.
  # Appended to GIT_CONFIG_PARAMETERS (read last), so it also overrides URL-specific helpers.
  export GIT_CONFIG_PARAMETERS="${GIT_CONFIG_PARAMETERS:+$GIT_CONFIG_PARAMETERS }'credential.helper=' 'credential.https://github.com.helper=' 'credential.helper=!gh auth git-credential'"
}

az_ready() {
  need az "Install the Azure CLI, or run this in Azure Cloud Shell (Bash)."
  local active
  active="$(az account show --query id -o tsv 2>/dev/null | tr -d '\r')" || die "Run 'az login' first."
  AZ_SUBSCRIPTION_ID="${AZ_SUBSCRIPTION_ID:-$active}"
  [[ "$active" == "$AZ_SUBSCRIPTION_ID" ]] || az account set --subscription "$AZ_SUBSCRIPTION_ID" || die "Could not select Azure subscription '$AZ_SUBSCRIPTION_ID'."
  az_ready_ok_name="$(az account show --query name -o tsv | tr -d '\r')"
  ok "Azure subscription: $az_ready_ok_name ($AZ_SUBSCRIPTION_ID)"
}
