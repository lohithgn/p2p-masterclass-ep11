"""Rehearse the whole release pipeline on your laptop, gate by gate.

Mirrors .github/workflows/narrative-agent-release.yml so you can practise the story
(or fall back to it if the live GitHub run is slow during recording).

  python demo/run_pipeline_local.py                       # current agent/ files, offline mode
  python demo/run_pipeline_local.py --change C --approver "mlro.delegate@contoso.com"
  python demo/run_pipeline_local.py --mode live           # uses your Foundry project (az login first)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import functools
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
print = functools.partial(print, flush=True)  # keep gate banners in order with child output


def banner(n, title, kind):
    print("\n" + "=" * 72)
    print(f"  GATE {n}  {title}   [{kind}]")
    print("=" * 72)


def run(cmd, env):
    return subprocess.run([PY, *cmd], cwd=ROOT, env=env).returncode


def stop(n):
    print(f"\n>>> Pipeline stopped at Gate {n}. Nothing was deployed. Fix the change and push again.\n")
    sys.exit(1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--change", choices=["A", "B", "C", "baseline"])
    ap.add_argument("--mode", default="offline", choices=["offline", "live"])
    ap.add_argument("--approver", help="record this identity as the approver (skips the prompt)")
    a = ap.parse_args()
    env = {**os.environ, "DEMO_MODE": a.mode}
    (ROOT / "out").mkdir(exist_ok=True)

    if a.change:
        run(["demo/apply_change.py", a.change], env)

    banner(1, "Pull request review (CODEOWNERS)", "HUMAN")
    print("  In GitHub: a code owner for agent/ and gates/ must approve the PR; direct pushes to main are blocked.")

    banner(2, "Build and unit tests", "AUTOMATED")
    if run(["-m", "unittest", "discover", "-s", "tests", "-q"], env):
        stop(2)

    banner(3, "Evidence contract on the golden set", "AUTOMATED")
    run(["agent/narrative_agent.py", "--mode", a.mode], env)
    if run(["gates/evidence_contract.py"], env):
        stop(3)

    banner(4, "Evaluation gate (Foundry evaluations + regression vs production)", "AUTOMATED")
    if run(["gates/eval_gate.py", "--mode", a.mode], env):
        stop(4)

    banner(5, "Deploy to staging + smoke check", "AUTOMATED")
    if run(["deploy/deploy_agent.py", "--environment", "staging", "--mode", a.mode], env):
        stop(5)
    cases = (ROOT / "data/golden_cases.jsonl").read_text().splitlines(keepends=True)
    (ROOT / "out/smoke_cases.jsonl").write_text("".join(cases[:3]))
    quiet = {"cwd": ROOT, "env": env, "capture_output": True, "text": True}
    subprocess.run([PY, "agent/narrative_agent.py", "--mode", a.mode, "--cases", "out/smoke_cases.jsonl",
                    "--out", "out/smoke_narratives.jsonl"], **quiet)
    smoke = subprocess.run([PY, "gates/evidence_contract.py", "--cases", "out/smoke_cases.jsonl",
                            "--narratives", "out/smoke_narratives.jsonl", "--report", "out/smoke_report.json"], **quiet)
    print(f"  Smoke check in staging: evidence contract on 3 cases -> {'PASS' if smoke.returncode == 0 else 'FAIL'}")
    if smoke.returncode:
        stop(5)

    banner(6, "Recorded approval to promote to production", "HUMAN")
    ev = json.loads((ROOT / "out/eval_report.json").read_text())
    print(f"  Change: prompt {ev['stamp'].get('prompt_version')}  |  evaluation {ev['evaluation_name']}")
    for k, v in ev["metrics"].items():
        b = ev["baseline"].get(k)
        if k == "cases":
            continue
        print(f"    {k:28} {v:6.2f}" + (f"   (production {b:.2f})" if isinstance(b, float) else ""))
    approver = a.approver or input("\n  Approver identity (blank = reject): ").strip()
    if not approver:
        print("  Rejected - no approval recorded.")
        stop(6)
    comment = "Reviewed evaluation diff and sample narratives; approved for production." if a.approver else (
        input("  Approval comment: ").strip() or "Approved")
    (ROOT / "out/approvals.json").write_text(json.dumps([{
        "state": "approved", "comment": comment, "user": {"login": approver},
        "environments": [{"name": "production"}],
        "recorded_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "note": "local rehearsal - in GitHub this comes from the environment approval history",
    }], indent=2))

    banner(7, "Promote to production + release record", "AUTOMATED")
    if run(["deploy/deploy_agent.py", "--environment", "production", "--mode", a.mode], env):
        stop(7)
    if run(["gates/release_record.py"], env):
        stop(7)
    print("\n>>> Change is live. Release record: out/release_record.json\n")


if __name__ == "__main__":
    main()
