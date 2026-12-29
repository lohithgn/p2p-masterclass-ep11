# Episode 11 demo -- Shipping a Change Without Breaking Evidence

Path to Production for Agents masterclass · AgentOps pillar · CI/CD & Deployment gate.

The narrative agent drafts the case note / SAR narrative for the bank's financial crime analysts,
with a citation to evidence on every statement. Platform Engineering and the MLRO ask:
**how does a change to it reach production without a human re-checking every case by hand afterward?**

This repo is the answer as working code: a release pipeline in which structured output and citation
rules are a contract the pipeline enforces, evaluation is an automated gate, and promotion needs a
recorded approval.

**Recording mode:** this setup uses one GitHub account (`lohithgn`) and the public repo `lohithgn/p2p-masterclass-ep11`
for PR creation/merge and production approval. Independent PR/Code Owner review is disabled, and the production
approval is recorded but not independent. The automated checks and production approval gate remain active.

**Hybrid setup:** Gates 3, 4 and 5 run offline and deterministic in GitHub Actions (repository variable
`DEMO_MODE=offline`), so changes A, B and C give the same numbers as the slides. Only the approved production
job (Gates 6-7, `PRODUCTION_MODE=live`) reaches Azure: it creates a real, immutable agent version in the production
Foundry project, stamped with the approval evidence (approver, comment, run link) as metadata. The release record is
kept as the run artifact `release-record` and written to the immutable (version-level WORM) container `release-records`
in `stp2pep11prod`. If a tenant policy forces storage public network access off, `02_github.sh --live` skips the blob
upload and the run artifact plus the agent version metadata remain the record (production pattern there: a private
runner writing over a private endpoint).

```
PR ─► Build/tests ─► Evidence contract ─► Foundry evaluation ─► Staging ─► Recorded approval ─► Production + release record
(presenter) (auto)       (auto, 0-tolerance)   (auto, vs prod)      (auto)     (presenter)          (auto)
```

All data is synthetic. No real customer data is used anywhere.

## Repo map
| Path | What it is |
|---|---|
| `agent/` | The unit being released: `prompt.md`, `narrative_schema.json` (strict structured-output contract), `agent.yaml`, runner |
| `data/golden_cases.jsonl` | 12 synthetic alerts with evidence packs and analyst-labelled expected recommendations |
| `gates/evidence_contract.py` | Gate 3 -- deterministic contract: schema, sections, citation coverage, citation integrity, decision boundary |
| `gates/eval_gate.py` | Gate 4 -- Foundry evaluations (Groundedness, Relevance, Coherence + custom code evaluators) vs thresholds and production baseline |
| `gates/thresholds.yaml` | MRM-owned thresholds |
| `gates/release_record.py` | Gate 7 -- release record: change + evidence + approver + what runs in production (`production_deployment`) |
| `deploy/deploy_agent.py` | Creates a new agent version in the Foundry project for an environment |
| `.github/workflows/narrative-agent-release.yml` | **The pipeline definition (exit artifact)** |
| `.github/CODEOWNERS`, `docs/repo-settings.md` | What makes the gates non-bypassable |
| `docs/pipeline-definition.md` | Exit artifact as a one-page table for the MLRO / audit |
| `demo/` | Three prepared changes (A, B, C) and a local runner for rehearsal |
| `setup/`, `infra/` | Setup scripts (GitHub + Azure) and the Bicep for the production Foundry resource, its identity and the release-record store |
| `requirements.txt`, `requirements-live.txt` | Core packages for offline runs; the live file adds the Azure packages, installed only for live jobs |

## 1. Rehearse offline (no Azure needed, 2 minutes)
```bash
pip install -r requirements.txt                                  # core only: pyyaml, jsonschema
python demo/run_pipeline_local.py --change A                     # blocked at Gate 3
python demo/run_pipeline_local.py --change B                     # blocked at Gate 4 (groundedness 4.43, -11.4%)
python demo/run_pipeline_local.py --change C                     # passes Gates 3-5 (incl. smoke check), asks for approver, writes release record
python demo/apply_change.py baseline                             # reset
```
Offline mode uses a deterministic stand-in for the model and a word-overlap proxy for groundedness,
so the story is repeatable on camera. It is labelled as such in every output.

## 2. Set it up in GitHub and Azure
Scripts and Bicep for every setting are in `setup/` and `infra/`. Start with **`setup/README.md`**.

| Path | Command sequence |
|---|---|
| GitHub only (offline model, real gates and approval) | `02_github.sh` -> `04_protect_main.sh` -> `05_stage_demo.sh` |
| Hybrid (recording): offline gates, live production | `01_azure.sh` -> `02_github.sh --live` -> `04_protect_main.sh` -> `05_stage_demo.sh` |

`03_seed_baseline.sh` is not used in the hybrid setup: it seeds a fully live Gate 4, which needs a dev Foundry
project and a judge model that this setup does not create.

Optional: the Microsoft Foundry evaluation GitHub Action (`microsoft/ai-agent-evals`, preview) can replace
or complement Gate 4 when you evaluate the deployed agent version directly; it adds confidence intervals and
significance tests across agent versions.

## 3. Recording runbook (about 10 minutes of the episode)
Pre-stage before recording: three branches (`change/a-shorter`, `change/b-intent`, `change/c-typology`) with their PRs already run,
so you narrate finished runs instead of waiting on runners. Keep one live run (change C) to show the approval click.

Flow: narrate changes A, B and C locally in VS Code (deterministic), then switch to GitHub to show the same gates as
real PR checks, the waiting production approval (approve as `lohithgn` on camera and say this is a single-account demo
exception), and then the Foundry agent version with the approval in its metadata, and the release record artifact on the run.

| Min | Show | Say (one line) |
|---|---|---|
| 0:00 | `agent/prompt.md`, `narrative_schema.json` | "This is everything that defines the narrative agent -- and it lives in Git, so every change is a pull request." |
| 1:00 | PR for change A (diff: "do not include citation markers") | "A well-meant change: analysts said citations were noisy." |
| 2:00 | Gate 3 summary: coverage 0%, sections missing -- red | "The narrative still reads fine. An AI judge might even like it. The contract does not care -- no citation, no release." |
| 3:30 | PR for change B (adds 'likely intent') | "This one keeps every citation. Gate 3 passes." |
| 4:30 | Gate 4 summary: groundedness 4.43, -11.4% vs production (offline proxy; live judge not used) -- red | "It cites a real transaction for a claim that transaction does not support. The evaluation gate catches what the contract cannot." |
| 6:00 | PR for change C (Typology indicators) merged -> run on `main` | "A real improvement: every typology cited to tagged evidence." |
| 7:00 | Gates 3-5 green; run paused at `production` -- 'Review deployments' | "Automation has done the re-checking. What is left is a decision, and that belongs to a named human." |
| 8:00 | Approve as `lohithgn` with a comment (single-account demo exception); then Foundry portal > `proj-p2pep11-prod` > Agents: new `fincrime-narrative-agent` version, metadata `approved_by` / `approval_comment` / `release_run` | "GitHub records this approval and its comment, and the same approval is stamped on the immutable agent version; because this is a demo, I am both the presenter and approver. Only now does the pipeline touch production." |
| 9:00 | Storage `stp2pep11prod` > `release-records` > `narrative-agent/<commit>.json` (immutable), or Actions run > Artifacts > `release-record` | "Commit, prompt hash, model, evaluation run, approver, production agent version -- one record per release, in immutable storage. This is what Episode 14's evidence bundle points to." |
| 9:30 | Try to push to `main` directly / run prod job from a branch -- blocked | "And there is no side door." |

Cost: only the production job calls Azure, and creating an agent version does not call the model, so the cost is
essentially nil. Run `setup/99_teardown.sh` after recording.

Recording hygiene (from the series best-practices guide): 1920x1080 at 125% scale, VS Code in Light+ theme,
Microsoft Edge for GitHub and Foundry, notifications off, refer to UI elements by name rather than pointing with the mouse.
