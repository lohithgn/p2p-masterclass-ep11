# Setting up the Episode 11 demo

Two ways to run the demo. Both use the same repo and the same seven gates.

| Path | What you get | Needs | Time |
|---|---|---|---|
| **A. GitHub only** (`DEMO_MODE=offline`) | Real pull requests, required automated checks, production environment approval, and release record. In this single-account demo, PR and Code Owner approval are not independent; the presenter merges and approves. Model/judge stand-ins are labelled. | One GitHub account | 20 min |
| **B. Hybrid** (`DEMO_MODE=offline`, `PRODUCTION_MODE=live`) | Everything in A. Gates 3-5 stay offline and deterministic (same numbers as the slides); only the approved production job reaches Azure, creating a real, immutable agent version in the production Foundry project stamped with the approval evidence. The release record is kept as the run artifact `release-record`. | One GitHub account + an Azure subscription | 30-45 min |

Path A is enough to record the episode. Path B is the recording setup: it adds the Foundry agent version, with the approval in its metadata, on screen. A fully live pipeline (Foundry narratives and evaluations in Gates 3-5) would also need dev and staging Foundry projects and a judge model, which this setup does not provision.

## What gets created

| Where | What | Which gate it serves |
|---|---|---|
| GitHub | `CODEOWNERS` labels the presenter for all protected paths | Gate 1 remains visible, but independent approval is intentionally disabled for the single-account recording |
| GitHub | Ruleset on `main`: PR required, Gates 2-4 required, no force push, no bypass; independent approval is disabled for this demo | PR and automated gates remain enforced |
| GitHub | Environments `dev` (any branch), `staging` (main only), `production` (main only, presenter required reviewer, self-review allowed, no admin bypass) | Gate 6: the recorded approval |
| GitHub | Repo variables `DEMO_MODE=offline` and, for Path B, `PRODUCTION_MODE=live`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`; `production` environment variables `AZURE_CLIENT_ID`, endpoints, deployment name, and `RELEASE_RECORD_ACCOUNT` only if the storage account's public network access is `Enabled`. `dev` and `staging` have no Azure variables | Only the production job reaches Azure |
| Azure | Resource group `rg-p2pmasterclass-demo` (southeastasia) with one Foundry resource `aif-p2pep11-prod` and project `proj-p2pep11-prod`. Entra ID only (local auth off). No dev or staging Azure resources | Gate 7: production is the only Azure environment |
| Azure | Model deployment `gpt-5.4-mini` (GlobalStandard, 30K TPM); no judge model deployment | The model the production agent version uses |
| Azure | 1 user-assigned managed identity `id-p2pep11-prod`, federated to the GitHub `production` environment only (legacy and immutable OIDC subjects) | No secrets in GitHub; only the production job, after approval, can touch Azure |
| Azure | Foundry User for that identity on `aif-p2pep11-prod` only; Foundry User for the project's managed identity on the account. You also get Foundry User on production to show agent versions in the Foundry portal (demo-only exception; in a real setup only the pipeline identity writes to production) | Least privilege |
| Azure | Storage account `stp2pep11prod` with version-level immutability (1-day unlocked retention for the demo); container `release-records`, Storage Blob Data Contributor for the production identity on that container only. Public network access must be `Enabled` for GitHub-hosted runners to write (see "Release record storage" below) | Gate 7: the release record cannot be altered |

Cost: only the production job calls Azure, and creating an agent version does not call the model, so a recording costs essentially nothing. Foundry resources and standard deployments have no idle charge; storage is cents. Run `setup/99_teardown.sh` after recording.

## Before you start

1. **One GitHub account.** Use `lohithgn` for repository ownership, PR creation/merge, and production approval. This is a demo exception: the same presenter performs author, reviewer, and approver roles. The GitHub environment records the production approval, but it is not independent review.
2. **A public repo** (`lohithgn/p2p-masterclass-ep11`) under your personal account or a demo org. On GitHub Free, Pro and Team, required reviewers on an environment only work in public repos (private needs Enterprise). All data in this repo is synthetic. Do not create it under a Microsoft-owned GitHub org without that org's open-source release process.
3. **Tools.** Easiest is **Azure Cloud Shell (Bash)**: it already has `az`, `gh`, `git` and `python3`. Locally you need Azure CLI, GitHub CLI, git and Python 3.10+, in WSL, macOS, Linux or Git Bash. On Windows, run the scripts in Git Bash; `_lib.sh` skips the Microsoft Store `python3` placeholder and uses the first Python that actually runs.
4. **Azure (Path B only).** A subscription where you are Owner, or Contributor plus User Access Administrator, on the resource group (the template creates role assignments). Quota for `gpt-5.4-mini` (GlobalStandard, 30K TPM) in your region.
5. Sign in: `gh auth login` (as the presenter) and, for Path B, `az login`.

Unzip the repo, `cd` into it and create your configuration:

```bash
cp setup/setup.env.example setup/setup.env
# edit setup/setup.env if needed: GH_OWNER/GH_REPO and for Path B the AZ_* and model values
```

## Path A: GitHub only

```bash
bash setup/02_github.sh          # repo, CODEOWNERS, environments, variables, first push
bash setup/04_protect_main.sh    # ruleset on main
bash setup/05_stage_demo.sh      # PRs for changes A, B and C
```

Merge PR C as `lohithgn` after its checks pass. The run on `main` deploys to staging and stops at **Review deployments**. Approve it as `lohithgn` for the recording; GitHub records the approval, but it is not independent.

## Path B: hybrid (offline gates, live production)

```bash
bash setup/01_azure.sh           # creates the empty GitHub repo if missing, then Azure (5-10 min). Writes setup/.azure-outputs.env
bash setup/02_github.sh --live   # as Path A, plus production environment variables and PRODUCTION_MODE=live; DEMO_MODE stays offline
bash setup/04_protect_main.sh
bash setup/05_stage_demo.sh
```

Order matters: step 1 must come before step 2 because the federated credential names your repo. Repos created after 15 July 2026 use immutable OIDC subject claims (owner and repo IDs), so step 1 creates the empty repo first to read them. The production identity trusts both subjects: legacy `repo:lohithgn/p2p-masterclass-ep11:environment:production` and immutable `repo:lohithgn@2450336/p2p-masterclass-ep11@1516461185:environment:production`.

**What runs where.** Gates 3-5 install only `requirements.txt` (pyyaml, jsonschema) and run offline. The approved `promote-production` job installs `requirements-live.txt` (adds openai, azure-identity, azure-ai-evaluation, azure-ai-projects>=2.0,<3), logs in via OIDC as `id-p2pep11-prod`, fetches the recorded approval first, then creates an immutable version of `fincrime-narrative-agent` on `gpt-5.4-mini` in `proj-p2pep11-prod` with metadata `prompt_version`, `prompt_sha256`, `schema_sha256`, `git_sha`, `approved_by`, `approval_comment`, `release_run` (run URL) and `release_record` ("workflow artifact 'release-record' on release_run"). It then writes the release record and keeps it as the run artifact `release-record` (90 days). The record's `production_deployment` block (agent, agent_version, model_deployment, mode) is what runs in production; its `change` stamp describes the offline run the gates evaluated. If `PRODUCTION_MODE` is unset, the production job falls back to `DEMO_MODE`.

**Release record storage.** `stp2pep11prod` is created with the `release-records` container and version-level immutability. The production job uploads `narrative-agent/<commit>.json` there after the release record is written (`--overwrite false`), so each release has one record that cannot be altered. GitHub-hosted runners need the storage account's public network access `Enabled`; some managed tenants force it to `Disabled` with an Azure Policy 'modify' effect. `02_github.sh --live` therefore sets `RELEASE_RECORD_ACCOUNT` only when public network access is `Enabled`; otherwise it removes the variable, the workflow skips "Retain the release record (immutable storage)", and the run artifact plus the immutable agent version metadata remain the record. Production pattern in such tenants: write the record over a private endpoint from a self-hosted/private runner.

**Step 3 (`03_seed_baseline.sh`) is not used in the hybrid setup.** It seeds the live production baseline for a fully live Gate 4 (`gates/baseline/production_baseline.live.json`), which needs a dev Foundry project and a judge model that this setup does not create. Gate 4 here uses the offline baseline.

**Fully live mode (not provisioned here).** Rehearsing with `python demo/run_pipeline_local.py --change B --mode live` and recording change B from a live judge apply only to a fully live setup. There, change A still fails Gate 3 every time (the contract is deterministic), but change B depends on how the judge scores the intent statement. The hybrid setup avoids that: B is blocked at Gate 4 by the offline proxy every time (groundedness 4.43, -11.4%).

## Check it in the browser

| Page | What you should see |
|---|---|
| Settings > Rules > Rulesets | "main - release gates", active, PR required, three required checks, bypass list empty; independent review disabled |
| Settings > Environments > production | Required reviewer `lohithgn`, Prevent self-review off, Deployment branches: main |
| Settings > Secrets and variables > Actions > Variables | `DEMO_MODE=offline`; for Path B also `PRODUCTION_MODE=live`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, and environment variables under production only |
| Actions | One run per PR; the run on main waiting at "Gates 6-7" with a Review deployments button |
| Azure portal > `rg-p2pmasterclass-demo` (Path B) | 1 Foundry resource, 1 managed identity, 1 storage account |
| Foundry portal > `proj-p2pep11-prod` > Agents (Path B) | `fincrime-narrative-agent` with a new version per approved release |
| Foundry portal > `proj-p2pep11-prod` > Agents > `fincrime-narrative-agent` > version > metadata (Path B) | `approved_by`, `approval_comment`, `release_run` (plus prompt/schema hashes and `git_sha`) |
| Actions run > Artifacts (Path B) | `release-record` with `release_record.json` for the approved release |
| Azure portal > `stp2pep11prod` > Containers > `release-records` (Path B) | `narrative-agent/<commit>.json` per approved release, with an immutability policy on the version |

## Recording-day checklist

- PRs A and B red, PR C merged, run on `main` waiting at Review deployments.
- You are signed in as `lohithgn`; merge PR C after checks, then approve the production deployment with the same account and say on camera that this is a single-account demo exception.
- Local narration ready in VS Code: `python demo/run_pipeline_local.py --change A` (then B and C; reset with `python demo/apply_change.py baseline`).
- Foundry portal open on `proj-p2pep11-prod` > Agents to show the new agent version and its approval metadata after approval; the run's `release-record` artifact ready in another tab.
- After recording: approve or reject the waiting run, close PRs A and B, `bash setup/99_teardown.sh`.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `AADSTS70021: No matching federated identity record` | The subject must match exactly. Repos created after 15 July 2026 use the immutable format `repo:OWNER@OWNER_ID/REPO@REPO_ID:environment:production` (here `repo:lohithgn@2450336/p2p-masterclass-ep11@1516461185:environment:production`). Check the repo's format with `gh api repos/OWNER/REPO/actions/oidc/customization/sub`, check GH_OWNER and GH_REPO spelling and case, then re-run step 1 (it trusts both the legacy and immutable subjects). |
| 401/403 calling the model or project | Role assignments take 5-10 minutes to apply. For local runs, `az login` again after the role is granted. |
| Step 1 stops on model availability | Pick a version listed by the script, another SKU (`DataZoneStandard`, `Standard`) or another region. |
| `temperature` or `max_tokens` errors from the judge | Fully live setup only; the hybrid setup has no judge model. There, mark the judge as a reasoning model (`EVAL_MODEL_IS_REASONING=true`, gpt-5 family and later). The agent call already retries without temperature. |
| Deployment denied by Azure Policy (public network access, shared keys, tags) | Your subscription has guardrails. The template already turns off keys and shared-key storage; ask your subscription owner for an exemption on the demo resource group or use a sandbox subscription. |
| Storage publicNetworkAccess Disabled after deploy (Azure Policy modify) | Happens in some managed tenants. `02_github.sh --live` then leaves `RELEASE_RECORD_ACCOUNT` unset; the record stays as the run artifact `release-record` plus the agent version metadata. To keep blob retention, use a self-hosted/private runner and a private endpoint, or ask the subscription owner for an exemption. |
| No "Required reviewers" option on the environment | The repo is private on a plan without Enterprise. Make it public. |
| Step 3 cannot push to main (fully live setup only) | The ruleset is already on. The script opens a pull request instead; have the reviewer approve and merge it. |
| A pull request waits forever on required checks | It changed nothing under agent/, gates/, data/ or deploy/, so the workflow did not run. Expected for docs-only PRs. |
| Teardown fails on the storage account (only when the blob upload is wired) | A release record is still in its retention period. Wait `RELEASE_RECORD_RETENTION_DAYS` (1 day), or delete the (unlocked) immutability policy, then re-run. |
| `python3` opens the Microsoft Store or "Python 3 is required" (Windows) | Run the scripts in Git Bash and install Python 3.10+; `_lib.sh` skips the Store placeholder and uses the first Python that runs. |

## Doing it by hand instead

Every step is ordinary configuration; the scripts only save clicks. `infra/main.bicep` is the Azure side as Infrastructure as Code (the Episode 6 pattern). `docs/repo-settings.md` lists every GitHub setting the scripts apply.
