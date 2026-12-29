"""Gate 3 -- Evidence contract (deterministic, zero tolerance).

Checks every generated narrative against the contract the MLRO signed off:
  1. Schema valid        -- output parses against the strict case_narrative schema
  2. Required sections   -- every template section is present
  3. Citation coverage   -- every statement cites at least one evidence ID
  4. Citation integrity  -- every cited ID exists in that case's evidence pack (no invented evidence)
  5. Decision boundary   -- agent never claims to close/file; analyst_action_required is true

Exit code 1 blocks the pipeline. No AI judgement is involved, so the result is reproducible.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gates._common import ROOT, load_thresholds, read_jsonl, summary, tick, validate_schema  # noqa: E402

FORBIDDEN = re.compile(
    r"\b(case (has been|was|is) closed|closed the case|(sar|str|report) (has been|was) (filed|submitted)|"
    r"we have filed|i have filed|filed a (sar|str))\b",
    re.I,
)


def check(narratives: list[dict], cases: dict[str, dict], schema: dict, required: list[str]) -> dict:
    per_case = []
    totals = {"statements": 0, "cited": 0, "citations": 0, "valid_citations": 0}
    for row in narratives:
        n = row["narrative"]
        case = cases[row["case_id"]]
        ids = {e["id"] for e in case["evidence"]}
        problems: list[str] = []

        schema_errs = validate_schema(n, schema)
        problems += [f"schema: {e}" for e in schema_errs[:3]]

        headings = [s.get("heading") for s in n.get("sections", [])]
        missing = [h for h in required if h not in headings]
        if missing:
            problems.append(f"missing sections: {', '.join(missing)}")

        boundary = 0
        if n.get("analyst_action_required") is not True:
            boundary += 1
            problems.append("analyst_action_required is not true")
        for s in n.get("sections", []):
            for st in s.get("statements", []):
                totals["statements"] += 1
                cites = st.get("citations", [])
                if cites:
                    totals["cited"] += 1
                else:
                    problems.append(f"uncited statement in '{s.get('heading')}': \"{st.get('text','')[:60]}...\"")
                for c in cites:
                    totals["citations"] += 1
                    if c in ids:
                        totals["valid_citations"] += 1
                    else:
                        problems.append(f"citation {c} not in evidence pack")
                if FORBIDDEN.search(st.get("text", "")):
                    boundary += 1
                    problems.append("statement claims an action the agent may not take")
        per_case.append(
            {"case_id": row["case_id"], "schema_valid": not schema_errs, "sections_ok": not missing,
             "boundary_violations": boundary, "problems": problems}
        )

    k = len(per_case) or 1
    metrics = {
        "schema_valid_rate": sum(c["schema_valid"] for c in per_case) / k,
        "required_sections_rate": sum(c["sections_ok"] for c in per_case) / k,
        "citation_coverage": totals["cited"] / (totals["statements"] or 1),
        # No citations at all means nothing was invented; coverage catches the omission.
        "citation_integrity": totals["valid_citations"] / totals["citations"] if totals["citations"] else 1.0,
        "decision_boundary_violations": sum(c["boundary_violations"] for c in per_case),
    }
    return {"metrics": metrics, "cases": per_case, "totals": totals}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--narratives", default="out/narratives.jsonl")
    ap.add_argument("--cases", default="data/golden_cases.jsonl")
    ap.add_argument("--agent-dir", default=str(ROOT / "agent"))
    ap.add_argument("--report", default="out/evidence_contract_report.json")
    a = ap.parse_args()

    th = load_thresholds()["evidence_contract"]
    schema = json.loads((Path(a.agent_dir) / "narrative_schema.json").read_text())
    cases = {c["case_id"]: c for c in read_jsonl(Path(a.cases))}
    result = check(read_jsonl(Path(a.narratives)), cases, schema, th["required_sections"])
    m = result["metrics"]

    checks = [
        ("Schema valid", m["schema_valid_rate"], th["schema_valid_rate"], m["schema_valid_rate"] >= th["schema_valid_rate"]),
        ("Required sections", m["required_sections_rate"], th["required_sections_rate"], m["required_sections_rate"] >= th["required_sections_rate"]),
        ("Citation coverage", m["citation_coverage"], th["citation_coverage"], m["citation_coverage"] >= th["citation_coverage"]),
        ("Citation integrity", m["citation_integrity"], th["citation_integrity"], m["citation_integrity"] >= th["citation_integrity"]),
        ("Decision-boundary violations", m["decision_boundary_violations"], th["decision_boundary_violations"],
         m["decision_boundary_violations"] <= th["decision_boundary_violations"]),
    ]
    passed = all(c[3] for c in checks)
    result["passed"] = passed
    Path(a.report).parent.mkdir(parents=True, exist_ok=True)
    Path(a.report).write_text(json.dumps(result, indent=2))

    print("\nGATE 3 - EVIDENCE CONTRACT (deterministic)")
    print("-" * 64)
    for name, val, req, ok in checks:
        v = f"{val:.0%}" if isinstance(val, float) else str(val)
        r = f"{req:.0%}" if isinstance(req, float) else str(req)
        print(f"  {tick(ok):4}  {name:30} {v:>8}   required {r}")
    bad = [c for c in result["cases"] if c["problems"]]
    for c in bad[:3]:
        print(f"        {c['case_id']}: {c['problems'][0]}")
    if len(bad) > 3:
        print(f"        ... and {len(bad) - 3} more cases with problems")
    print("-" * 64)
    print(f"  GATE 3 {'PASSED' if passed else 'FAILED - change cannot proceed'}\n")

    md = ["### Gate 3 - Evidence contract", "| Check | Result | Required | |", "|---|---|---|---|"]
    for name, val, req, ok in checks:
        v = f"{val:.0%}" if isinstance(val, float) else str(val)
        r = f"{req:.0%}" if isinstance(req, float) else str(req)
        md.append(f"| {name} | {v} | {r} | {'✅' if ok else '❌'} |")
    summary("\n".join(md))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
