# Repository and Azure settings that make the gates non-bypassable

All of this is automated by `setup/` (GitHub) and `infra/main.bicep` (Azure). See `setup/README.md`.
Repository: public `lohithgn/p2p-masterclass-ep11` (on GitHub Free, environment required reviewers need a public repo).

## GitHub -- branch ruleset on `main` (single-account recording mode)
- Require a pull request before merging; required approvals: 0 because the presenter cannot independently review their own PR.
- Do not require Code Owner approval or last-push approval in this demo mode.
- Dismiss stale approvals when new commits are pushed (no effect when there is no review).
- Require status checks: `Gate 2 - Build and unit tests`, `Gate 3 - Evidence contract`, `Gate 4 - Foundry evaluation`.
- Block force pushes; restrict deletions; no bypass list (or an emergency-only bypass that is itself audited).

## GitHub -- environments
| Environment | Protection rules | Variables |
|---|---|---|
| `dev` | Deployment branches: all (PRs run Gates 3-4 here) | None in hybrid mode (Gates 3-4 run offline) |
| `staging` | Deployment branches: `main` only | None in hybrid mode (Gate 5 runs offline) |
| `production` | Required reviewer `lohithgn`, **Prevent self-review off**, no administrator bypass, deployment branches: `main` only, optional wait timer | `AZURE_CLIENT_ID` (production identity), `AZURE_AI_PROJECT_ENDPOINT`, `AZURE_OPENAI_ENDPOINT`, `NARRATIVE_MODEL_DEPLOYMENT`; `RELEASE_RECORD_ACCOUNT` only when the storage account's public network access is `Enabled` (not set in this tenant) |

Repository variables: `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, `DEMO_MODE=offline` (Gates 3-5), `PRODUCTION_MODE=live` (Gates 6-7 only; if unset, the production job falls back to `DEMO_MODE`).

## Azure -- one workload identity (production)
- One user-assigned managed identity, `id-p2pep11-prod`, for the GitHub `production` environment only. Hybrid mode creates no dev or staging Azure resources.
- Two federated credential subjects, because repos created after 15 July 2026 use immutable subject claims: legacy `repo:lohithgn/p2p-masterclass-ep11:environment:production` and immutable `repo:lohithgn@2450336/p2p-masterclass-ep11@1516461185:environment:production`. Check the format with `gh api repos/OWNER/REPO/actions/oidc/customization/sub`.
- Role assignments: Foundry User (formerly Azure AI User, role id 53ca6127-db72-4b80-b1b0-d745d6d5456d) on `aif-p2pep11-prod` only, and Storage Blob Data Contributor on the `release-records` container only. The project's managed identity gets Foundry User on the account.
- Demo-only exception: the presenter's user account gets Foundry User on the production resource to show agent versions in the Foundry portal. In a real setup only the pipeline identity writes to production.
- Release-record container (`release-records` in `stp2pep11prod`): version-level immutability (time-based retention; 1 day, unlocked, for the demo) so records cannot be altered. In this tenant, Azure Policy (management-group 'modify') forces `publicNetworkAccess=Disabled`, so GitHub-hosted runners cannot write to it and the upload step is skipped; the record is kept as the run artifact `release-record` (90 days) plus the agent version metadata. Production pattern: WORM storage over a private endpoint from a self-hosted/private runner.

## Microsoft Foundry
- Hybrid mode provisions only production: resource `aif-p2pep11-prod`, project `proj-p2pep11-prod`, model deployment `gpt-5.4-mini` (GlobalStandard, 30K TPM), in resource group `rg-p2pmasterclass-demo` (southeastasia). Each approved release creates a new immutable version of `fincrime-narrative-agent` with metadata `prompt_version`, `prompt_sha256`, `schema_sha256`, `git_sha`, `approved_by`, `approval_comment`, `release_run` and `release_record`.
- No judge model deployment: Gate 4 uses the offline proxy. A fully live setup would add separate dev and staging projects (Episode 6 IaC), a judge model deployment separate from the agent's, and evaluation runs logged to the project.

## Single-account demo caveat
- `lohithgn` creates and merges PRs and approves the production deployment. GitHub records these actions, but neither PR approval nor production approval represents an independent reviewer.
- PRs and automated required checks remain enforced; production approval remains required.
