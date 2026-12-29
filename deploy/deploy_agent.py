"""Create a new, immutable version of the narrative agent in a Foundry project.

Each environment (dev / staging / production) is a separate Foundry project reached with its
own workload identity (GitHub OIDC federated credential), so only the production job --
which sits behind the recorded approval -- can write to production.

live mode    : uses the Foundry SDK (azure-ai-projects) to create an agent version.
offline mode : writes what would have been deployed, for rehearsal.

Verify the SDK call against the azure-ai-projects version you pin; agent APIs evolve.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))
from narrative_agent import load_agent  # noqa: E402


def release_evidence(approvals_path: Path) -> dict[str, str]:
    """Approval evidence stamped on the (immutable) agent version, so it travels with what runs in production.
    Foundry metadata values are strings of at most 512 characters."""
    if not approvals_path.exists():
        return {}
    approved = [x for x in json.loads(approvals_path.read_text()) if x.get("state") == "approved"]
    if not approved:
        return {}
    ev = {
        "approved_by": ",".join(sorted({x.get("user", {}).get("login", "") for x in approved}))[:512],
        "approval_comment": (approved[0].get("comment") or "")[:512],
    }
    if os.environ.get("GITHUB_RUN_ID"):
        ev["release_run"] = (f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/"
                             f"{os.environ.get('GITHUB_REPOSITORY')}/actions/runs/{os.environ['GITHUB_RUN_ID']}")[:512]
        ev["release_record"] = "workflow artifact 'release-record' on release_run"
    return ev


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--environment", required=True, choices=["dev", "staging", "production"])
    ap.add_argument("--mode", default=os.environ.get("DEMO_MODE", "offline"), choices=["live", "offline"])
    ap.add_argument("--approvals", default="out/approvals.json", help="output of GET /actions/runs/{id}/approvals")
    a = ap.parse_args()
    cfg = load_agent()
    meta = {
        "prompt_version": cfg["prompt_version"],
        "prompt_sha256": cfg["prompt_sha256"][:16],
        "schema_sha256": cfg["schema_sha256"][:16],
        "git_sha": os.environ.get("GITHUB_SHA", "local")[:12],
        **(release_evidence(Path(a.approvals)) if a.environment == "production" else {}),
    }
    if a.mode == "live":
        from azure.ai.projects import AIProjectClient
        from azure.ai.projects.models import PromptAgentDefinition
        from azure.identity import DefaultAzureCredential

        client = AIProjectClient(endpoint=os.environ["AZURE_AI_PROJECT_ENDPOINT"], credential=DefaultAzureCredential())
        agent = client.agents.create_version(
            agent_name=cfg["name"],
            definition=PromptAgentDefinition(model=cfg["model_deployment"], instructions=cfg["prompt_text"]),
            description=f"prompt {cfg['prompt_version']} / commit {meta['git_sha']}",
            metadata=meta,
        )
        version = getattr(agent, "version", None)
    else:
        version = f"offline-{cfg['prompt_version']}"

    out = {"environment": a.environment, "agent": cfg["name"], "agent_version": version,
           "model_deployment": cfg["model_deployment"] if a.mode == "live" else "offline-stand-in",
           "mode": a.mode, **meta}
    Path("out").mkdir(exist_ok=True)
    Path(f"out/deployment_{a.environment}.json").write_text(json.dumps(out, indent=2))
    print(f"Deployed {cfg['name']} version {version} to {a.environment}")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"agent_version={version}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
