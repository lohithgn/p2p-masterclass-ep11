# Exit artifact -- Narrative agent release pipeline definition

**Episode 11 · AgentOps · CI/CD & Deployment** -- *Shipping a Change Without Breaking Evidence*
**Gate question:** Can a change to the narrative agent reach production without a human re-checking every case by hand afterward?
**Answer is YES when:** every change passes the seven gates below, in order, and each gate leaves evidence behind.

**In this recording (hybrid mode):** Gates 3-5 run in deterministic offline mode in GitHub Actions (offline stand-in model, word-overlap groundedness proxy; `DEMO_MODE=offline`). Gate 7 runs live (`PRODUCTION_MODE=live`): it deploys a real, immutable Foundry agent version to the production project, with the approval evidence (`approved_by`, `approval_comment`, `release_run`, prompt/schema hashes, `git_sha`) stamped as version metadata. The release record is kept as the run artifact `release-record` (90 days) and written to the immutable `release-records` container (version-level WORM) in `stp2pep11prod`; if a tenant policy forces storage public network access off, that upload is skipped and the target design is a private runner writing over a private endpoint. The record's `production_deployment` block shows what runs in production; its `change` stamp describes the evaluated offline run.

| # | Gate | Type | Enforced by | Pass condition | Evidence produced | Owner |
|---|---|---|---|---|---|---|
| 1 | Pull request review | Human (demo presenter) | Branch ruleset on `main`; CODEOWNERS is informational in single-account mode | PR required; no direct push; required status checks green. Independent review is disabled for this single-account demo. | PR, author, diff (GitHub) | Presenter plays the reviewer role for the recording |
| 2 | Build and unit tests | Automated | Workflow job `build` | Unit tests for the evidence contract pass | Job log | Platform Engineering |
| 3 | Evidence contract | Automated, deterministic | Job `evidence-contract` (`gates/evidence_contract.py`) | 100% schema-valid, 100% required sections, 100% citation coverage, 100% citation integrity, 0 decision-boundary violations on the golden set | `evidence_contract_report.json` | MLRO (owns the contract) |
| 4 | Evaluation | Automated, AI-assisted + code | Job `evaluation` (`gates/eval_gate.py`, Microsoft Foundry evaluations) | Absolute thresholds met **and** no metric regresses > 5% against production | `eval_report.json` + Foundry evaluation run | Model Risk Management (owns thresholds) |
| 5 | Deploy to staging + smoke | Automated | Job `deploy-staging`, `staging` environment identity | New agent version created; evidence contract holds on smoke cases | `deployment_staging.json`, smoke report | Platform Engineering |
| 6 | Recorded approval | Human (demo presenter) | `production` environment: required reviewer `lohithgn`, self-review allowed, `main` only | Presenter approves with a comment; the approval is recorded but not independent | GitHub approval history (who, when, comment) | Presenter demonstrates the approver role |
| 7 | Promote + release record | Automated | Job `promote-production`, production identity usable only from this environment | Agent version created in production; record written | `release_record.json` (retained, feeds the Episode 14 evidence bundle) | Platform Engineering |

## Why the gates cannot be bypassed
- `main` accepts changes only through a pull request with the required checks (Gates 2-4) passing.
- The production Azure identity trusts **only** the GitHub `production` environment (OIDC federated credential subjects `repo:<owner>/<repo>:environment:production` and, for repos created after 15 July 2026, the immutable `repo:<owner>@<owner-id>/<repo>@<repo-id>:environment:production`); no secret exists to copy.
- The `production` environment requires a reviewer and accepts deployments from `main` only. Self-review is allowed only for this single-account demo.
- Agent versions in Foundry are created, never edited in place; each production version carries the approver, comment and run link in its metadata, and the release record ties the running version to its commit, prompt hash, evaluation run and approver.
- Thresholds, the golden set and the schema are code. CODEOWNERS labels ownership in this demo; independent review is disabled.

## Recording caveat
This demo uses one GitHub account, `lohithgn`, for authoring, merging, and production approval. PR and Code Owner approval are not independent in this mode. Keep this explicit in the recording; a real release process should use separate authorized reviewers.

## What stays with the customer
- Curating and refreshing the golden set (new typologies, real-case patterns, synthetic or minimised data only).
- Setting and signing off the thresholds (Model Risk Management) and naming the approvers (MLRO).
- Accepting the residual risk: a golden set cannot cover every future case -- Episode 18 (drift) and Episode 16 (blind checks) cover what the pipeline cannot.
