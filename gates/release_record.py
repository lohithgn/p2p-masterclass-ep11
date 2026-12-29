"""Gate 7 -- Release record.

Writes one immutable JSON record per production promotion, tying together:
  what changed (commit, prompt and schema hashes, model deployment, agent version),
  what proved it safe (evidence-contract and evaluation reports, thresholds version),
  who approved it (GitHub environment approval history: approver, time, comment).

The record is uploaded as a workflow artifact and should be copied to retained storage
(for example an immutable blob container) -- it is an input to the Episode 14 evidence bundle.
The approver, comment and run link are also stamped as metadata on the immutable Foundry agent
version (deploy/deploy_agent.py), so the evidence travels with what runs in production.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import sys
from pathlib import Path


def sha(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--contract", default="out/evidence_contract_report.json")
    ap.add_argument("--eval", dest="eval_", default="out/eval_report.json")
    ap.add_argument("--approvals", default="out/approvals.json", help="output of GET /actions/runs/{id}/approvals")
    ap.add_argument("--deployment", default="out/deployment_production.json")
    ap.add_argument("--out", default="out/release_record.json")
    a = ap.parse_args()

    contract = json.loads(Path(a.contract).read_text())
    ev = json.loads(Path(a.eval_).read_text())
    approvals = json.loads(Path(a.approvals).read_text()) if Path(a.approvals).exists() else []
    deployment = json.loads(Path(a.deployment).read_text()) if Path(a.deployment).exists() else {}

    approved = [
        {
            "approver": x.get("user", {}).get("login"),
            "state": x.get("state"),
            "comment": x.get("comment"),
            "environments": [e.get("name") for e in x.get("environments", [])],
            **({"recorded_utc": x["recorded_utc"]} if x.get("recorded_utc") else {}),
        }
        for x in approvals
    ]
    if not any(x["state"] == "approved" for x in approved):
        print("No recorded approval found -- refusing to write a release record.")
        return 1

    record = {
        "record_type": "narrative-agent-release",
        "created_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "repository": os.environ.get("GITHUB_REPOSITORY", "local-rehearsal"),
        "commit": os.environ.get("GITHUB_SHA"),
        "workflow_run": (f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
                         if os.environ.get("GITHUB_RUN_ID") else "local-rehearsal"),
        "deployed_by_identity": os.environ.get("AZURE_CLIENT_ID"),
        "change": {**ev.get("stamp", {}), "agent_version": deployment.get("agent_version")},
        # What actually runs in production; the stamp above describes the run the gates evaluated.
        "production_deployment": {k: deployment.get(k) for k in ("agent", "agent_version", "model_deployment", "mode")},
        "gates": {
            "evidence_contract": {"passed": contract["passed"], "metrics": contract["metrics"],
                                  "report_sha256": sha(Path(a.contract))},
            "evaluation": {"passed": ev["passed"], "evaluation_name": ev["evaluation_name"],
                           "foundry_run": ev.get("foundry_studio_url"), "metrics": ev["metrics"],
                           "baseline": ev.get("baseline"), "thresholds_version": ev.get("thresholds_version"),
                           "report_sha256": sha(Path(a.eval_))},
            "human_approval": approved,
        },
    }
    Path(a.out).write_text(json.dumps(record, indent=2))
    print(f"Release record written -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
