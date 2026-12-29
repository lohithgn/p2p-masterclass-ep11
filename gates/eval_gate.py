"""Gate 4 -- Evaluation gate (Microsoft Foundry evaluations).

Scores the candidate narratives on the golden set and compares them with
  (a) absolute thresholds signed off by Model Risk Management, and
  (b) the metrics of the version currently in production (regression check).

live mode    : azure-ai-evaluation built-in evaluators (Groundedness, Relevance, Coherence)
               plus custom code evaluators, with the run logged to the Foundry project so the
               evaluation is visible in the portal and retained as release evidence.
offline mode : deterministic proxies for rehearsal (word-overlap groundedness against the cited
               evidence). Clearly NOT a substitute for the AI-assisted evaluators.

Exit code 1 blocks the pipeline.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gates._common import ROOT, load_thresholds, read_jsonl, summary, tick  # noqa: E402

# Procedural words that do not make a factual claim; ignored by the offline proxy.
META = set(
    """the and for with this that from into have been were was are its their there which
    analyst should review case possible referral consider closing alert false positive request
    more information before deciding evidence tagged typology cited item pack sar may""".split()
)


def render(n: dict) -> str:
    out = []
    for s in n.get("sections", []):
        out.append(f"{s['heading']}:")
        for st in s.get("statements", []):
            c = f" [{', '.join(st.get('citations', []))}]" if st.get("citations") else ""
            out.append(f"- {st['text']}{c}")
    out.append(f"Recommendation: {n.get('recommendation')}")
    return "\n".join(out)


def context_text(case: dict) -> str:
    return "\n".join(
        f"[{e['id']}] {e['text']}" + (f" Typology tag: {e['typology']}." if e.get("typology") else "")
        for e in case["evidence"]
    )


# ------------------------------------------------------------ custom code evaluators (live + offline)
class CitationCoverageEvaluator:
    """Share of statements carrying at least one citation."""

    def __call__(self, *, narrative_json: str, **_):
        n = json.loads(narrative_json)
        st = [x for s in n.get("sections", []) for x in s.get("statements", [])]
        return {"citation_coverage": sum(bool(x.get("citations")) for x in st) / (len(st) or 1)}


class RecommendationMatchEvaluator:
    """1 when the recommendation equals the analyst-labelled expectation for the golden case."""

    def __call__(self, *, narrative_json: str, expected_recommendation: str, **_):
        return {"recommendation_match": float(json.loads(narrative_json).get("recommendation") == expected_recommendation)}


def _words(t: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9][a-z0-9,\.]*[a-z0-9]|[a-z0-9]", t.lower()) if len(w) >= 3 and w not in META}


def offline_groundedness(n: dict, case: dict) -> float:
    """Proxy on the 1-5 scale: share of statements whose claim words appear in the cited evidence."""
    ev = {e["id"]: e["text"] + (f" Typology tag: {e['typology']}." if e.get("typology") else "") for e in case["evidence"]}
    total = grounded = 0
    for s in n.get("sections", []):
        for st in s.get("statements", []):
            total += 1
            claim = _words(st["text"])
            src = _words(" ".join(ev.get(c, "") for c in st.get("citations", [])) or " ".join(ev.values()))
            if not claim or len(claim & src) / len(claim) >= 0.6:
                grounded += 1
    return 1 + 4 * grounded / (total or 1)


# --------------------------------------------------------------------------------- scoring
def score_offline(rows, cases):
    per = []
    cov, rec = CitationCoverageEvaluator(), RecommendationMatchEvaluator()
    for r in rows:
        case = cases[r["case_id"]]
        nj = json.dumps(r["narrative"])
        per.append(
            {
                "case_id": r["case_id"],
                "groundedness": offline_groundedness(r["narrative"], case),
                **cov(narrative_json=nj),
                **rec(narrative_json=nj, expected_recommendation=case["expected_recommendation"]),
            }
        )
    return per, None


def score_live(rows, cases, eval_name):
    from azure.ai.evaluation import CoherenceEvaluator, GroundednessEvaluator, RelevanceEvaluator, evaluate
    from azure.identity import DefaultAzureCredential

    cred = DefaultAzureCredential()
    # Judge models from the gpt-5 family onward are reasoning models: set EVAL_MODEL_IS_REASONING=true.
    judge_opts = {"is_reasoning_model": True} if os.environ.get("EVAL_MODEL_IS_REASONING", "").lower() == "true" else {}
    model_config = {
        "azure_endpoint": os.environ["AZURE_OPENAI_ENDPOINT"],
        "azure_deployment": os.environ["EVAL_MODEL_DEPLOYMENT"],  # judge model, separate from the agent's
    }
    data = Path("out/eval_input.jsonl")
    with data.open("w") as f:
        for r in rows:
            c = cases[r["case_id"]]
            f.write(json.dumps({
                "case_id": r["case_id"], "query": c["query"], "context": context_text(c),
                "response": render(r["narrative"]), "narrative_json": json.dumps(r["narrative"]),
                "expected_recommendation": c["expected_recommendation"],
            }) + "\n")
    qa = {"column_mapping": {"query": "${data.query}", "context": "${data.context}", "response": "${data.response}"}}
    result = evaluate(
        data=str(data),
        evaluation_name=eval_name,
        evaluators={
            "groundedness": GroundednessEvaluator(model_config, credential=cred, **judge_opts),
            "relevance": RelevanceEvaluator(model_config, credential=cred, **judge_opts),
            "coherence": CoherenceEvaluator(model_config, credential=cred, **judge_opts),
            "citations": CitationCoverageEvaluator(),
            "recommendation": RecommendationMatchEvaluator(),
        },
        evaluator_config={
            "groundedness": qa, "relevance": qa, "coherence": qa,
            "citations": {"column_mapping": {"narrative_json": "${data.narrative_json}"}},
            "recommendation": {"column_mapping": {"narrative_json": "${data.narrative_json}",
                                                  "expected_recommendation": "${data.expected_recommendation}"}},
        },
        azure_ai_project=os.environ["AZURE_AI_PROJECT_ENDPOINT"],  # logs the run to Foundry
        output_path="out/foundry_eval_raw.json",
    )

    def g(row, key):
        v = row.get(f"outputs.{key}")
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    per = [
        {
            "case_id": row.get("inputs.case_id"),
            "groundedness": g(row, "groundedness.groundedness"),
            "relevance": g(row, "relevance.relevance"),
            "coherence": g(row, "coherence.coherence"),
            "citation_coverage": g(row, "citations.citation_coverage"),
            "recommendation_match": g(row, "recommendation.recommendation_match"),
        }
        for row in result.get("rows", [])
    ]
    return per, result.get("studio_url")


def aggregate(per):
    def mean(k):
        v = [p[k] for p in per if p.get(k) is not None]
        return sum(v) / len(v) if v else None

    m = {
        "cases": len(per),
        "groundedness_mean": mean("groundedness"),
        "groundedness_pass_rate": sum(1 for p in per if (p.get("groundedness") or 0) >= 4) / (len(per) or 1),
        "relevance_mean": mean("relevance"),
        "coherence_mean": mean("coherence"),
        "citation_coverage_mean": mean("citation_coverage"),
        "recommendation_match_rate": mean("recommendation_match"),
    }
    return {k: v for k, v in m.items() if v is not None}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--narratives", default="out/narratives.jsonl")
    ap.add_argument("--cases", default="data/golden_cases.jsonl")
    ap.add_argument("--baseline", default=None,
                    help="default: gates/baseline/production_baseline.json (offline) or production_baseline.live.json (live)")
    ap.add_argument("--report", default="out/eval_report.json")
    ap.add_argument("--mode", default=os.environ.get("DEMO_MODE", "offline"), choices=["live", "offline"])
    ap.add_argument("--write-baseline", action="store_true", help="store these metrics as the new production baseline")
    a = ap.parse_args()
    if a.baseline is None:
        # Live judge scores and the offline proxy are on different scales, so each mode keeps its own baseline.
        name = "production_baseline.live.json" if a.mode == "live" else "production_baseline.json"
        a.baseline = str(ROOT / "gates" / "baseline" / name)
    if not a.write_baseline and not Path(a.baseline).exists():
        print(f"GATE 4 cannot run: no production baseline at {a.baseline}.")
        print("Seed it once from the version in production (setup/03_seed_baseline.sh).")
        return 1

    th = load_thresholds()["evaluation"]
    rows = read_jsonl(Path(a.narratives))
    cases = {c["case_id"]: c for c in read_jsonl(Path(a.cases))}
    stamp = rows[0]["stamp"] if rows else {}
    eval_name = f"narrative-agent-{stamp.get('prompt_version','?')}-{os.environ.get('GITHUB_SHA','local')[:7]}"

    per, studio_url = score_live(rows, cases, eval_name) if a.mode == "live" else score_offline(rows, cases)
    metrics = aggregate(per)

    if a.write_baseline:
        Path(a.baseline).write_text(json.dumps({"stamp": stamp, "metrics": metrics, "mode": a.mode}, indent=2))
        print(f"Baseline written -> {a.baseline}")
        return 0

    base = json.loads(Path(a.baseline).read_text())["metrics"]
    checks = []
    checks.append(("Golden cases evaluated", metrics["cases"], th["min_cases"], metrics["cases"] >= th["min_cases"], None))
    for k, req in th["absolute"].items():
        if k in metrics:
            checks.append((k, metrics[k], req, metrics[k] >= req, None))
    for k, cur in metrics.items():
        if k == "cases" or k not in base or not base[k]:
            continue
        drop = (base[k] - cur) / base[k]
        checks.append((f"{k} vs production", cur, base[k], drop <= th["max_relative_regression"], -drop))
    passed = all(c[3] for c in checks)

    report = {"evaluation_name": eval_name, "mode": a.mode, "stamp": stamp, "metrics": metrics,
              "baseline": base, "per_case": per, "foundry_studio_url": studio_url, "passed": passed,
              "thresholds_version": load_thresholds()["version"]}
    Path(a.report).write_text(json.dumps(report, indent=2))

    def fmt(v):
        return f"{v:.2f}" if isinstance(v, float) else str(v)

    print(f"\nGATE 4 - EVALUATION ({'Foundry evaluations' if a.mode == 'live' else 'offline proxy - rehearsal only'})")
    print("-" * 72)
    for name, val, req, ok, delta in checks:
        extra = f"   change {delta:+.1%} (max -{th['max_relative_regression']:.0%})" if delta is not None else f"   required >= {fmt(req)}"
        print(f"  {tick(ok):4}  {name:34} {fmt(val):>6}{extra}")
    if studio_url:
        print(f"  Foundry evaluation run: {studio_url}")
    print("-" * 72)
    print(f"  GATE 4 {'PASSED' if passed else 'FAILED - change cannot proceed'}\n")

    md = [f"### Gate 4 - Evaluation ({a.mode})", "| Metric | Candidate | Threshold / baseline | |", "|---|---|---|---|"]
    for name, val, req, ok, delta in checks:
        md.append(f"| {name} | {fmt(val)} | {fmt(req)}{'' if delta is None else f' ({delta:+.1%})'} | {'✅' if ok else '❌'} |")
    if studio_url:
        md.append(f"\n[Open the evaluation run in Microsoft Foundry]({studio_url})")
    summary("\n".join(md))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
