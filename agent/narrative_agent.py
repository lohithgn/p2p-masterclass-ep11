"""Narrative agent runner.

Generates a structured case narrative for every case in a dataset.

Two modes:
  * live    -- calls your Microsoft Foundry model deployment with Structured Outputs
               (strict JSON Schema), authenticated with Microsoft Entra ID (no keys).
  * offline -- a deterministic stand-in used for rehearsal and for CI runs without Azure.
               It reads the prompt text and imitates how a model would react to each demo
               change, so every gate can be shown end to end. It is NOT a model.

Usage:
  python agent/narrative_agent.py --cases data/golden_cases.jsonl --out out/narratives.jsonl [--mode live|offline]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

import yaml

AGENT_DIR = Path(__file__).resolve().parent


def load_agent(agent_dir: Path = AGENT_DIR) -> dict:
    cfg = yaml.safe_load((agent_dir / "agent.yaml").read_text())
    dep = os.path.expandvars(str(cfg.get("model_deployment", "")))
    cfg["model_deployment"] = "" if "${" in dep else dep
    cfg["prompt_text"] = (agent_dir / cfg["prompt_file"]).read_text()
    cfg["schema"] = json.loads((agent_dir / cfg["schema_file"]).read_text())
    # Version stamp read from the prompt header so the stamp can never drift from the text.
    m = re.search(r"v(\d+\.\d+\.\d+)", cfg["prompt_text"].splitlines()[0])
    if m:
        cfg["prompt_version"] = m.group(1)
    cfg["prompt_sha256"] = hashlib.sha256(cfg["prompt_text"].encode()).hexdigest()
    cfg["schema_sha256"] = hashlib.sha256(
        json.dumps(cfg["schema"], sort_keys=True).encode()
    ).hexdigest()
    return cfg


def evidence_pack_text(case: dict) -> str:
    return "\n".join(
        f"[{e['id']}] ({e['section']}) {e['text']}"
        + (f" Typology tag: {e['typology']}." if e.get("typology") else "")
        for e in case["evidence"]
    )


# ----------------------------------------------------------------------------- live mode
def generate_live(case: dict, cfg: dict) -> dict:
    """Call the model deployment with Structured Outputs (strict JSON Schema)."""
    from azure.identity import DefaultAzureCredential, get_bearer_token_provider
    from openai import OpenAI

    endpoint = os.environ["AZURE_OPENAI_ENDPOINT"].rstrip("/")  # https://<resource>.openai.azure.com
    token_provider = get_bearer_token_provider(
        DefaultAzureCredential(), "https://ai.azure.com/.default"
    )
    client = OpenAI(base_url=f"{endpoint}/openai/v1/", api_key=token_provider)
    schema = {k: v for k, v in cfg["schema"].items() if k != "title"}
    request = dict(
        model=cfg["model_deployment"],
        messages=[
            {"role": "system", "content": cfg["prompt_text"]},
            {
                "role": "user",
                "content": f"Case {case['case_id']}. Evidence pack:\n{evidence_pack_text(case)}",
            },
        ],
        response_format={
            "type": "json_schema",
            "json_schema": {"name": "case_narrative", "strict": True, "schema": schema},
        },
    )
    try:
        completion = client.chat.completions.create(temperature=cfg.get("temperature", 0.1), **request)
    except Exception as e:  # reasoning models (gpt-5 family and later) accept only the default temperature
        if "temperature" not in str(e).lower():
            raise
        completion = client.chat.completions.create(**request)
    return json.loads(completion.choices[0].message.content)


# -------------------------------------------------------------------------- offline mode
def generate_offline(case: dict, cfg: dict) -> dict:
    """Deterministic stand-in that imitates the behaviour each demo change produces."""
    prompt = cfg["prompt_text"].lower()
    no_citations = "do not include citation markers" in prompt
    two_sections = "two sections only" in prompt
    intent = "likely intent" in prompt
    typology = "typology indicators" in prompt

    order = ["Alert summary", "Customer profile", "Transaction analysis", "Screening results"]
    if typology:
        order.append("Typology indicators")
    order.append("Recommendation rationale")
    if two_sections:
        order = ["Alert summary", "Recommendation rationale"]

    sections = {h: [] for h in order}
    for ev in case["evidence"]:
        target = ev["section"] if ev["section"] in sections else "Alert summary"
        sections[target].append({"text": ev["text"], "citations": [] if no_citations else [ev["id"]]})
        if typology and ev.get("typology"):
            sections["Typology indicators"].append(
                {
                    "text": f"Evidence is tagged with the typology: {ev['typology']}.",
                    "citations": [ev["id"]],
                }
            )
    if typology and not sections["Typology indicators"]:
        sections["Typology indicators"].append(
            {"text": "No evidence item in the pack is tagged with a typology.",
             "citations": [case["evidence"][0]["id"]]}
        )
    rec = case["expected_recommendation"]
    rationale = {
        "escalate_for_sar_review": "The analyst should review this case for possible SAR referral.",
        "recommend_close_as_false_positive": "The analyst may consider closing this alert as a false positive.",
        "request_more_information": "The analyst should request more information before deciding.",
    }[rec]
    txn = next(e["id"] for e in case["evidence"] if e["id"].startswith("TXN"))
    sections["Recommendation rationale"].append(
        {"text": rationale, "citations": [] if no_citations else [txn]}
    )
    if intent:
        # A plausible-sounding claim that the evidence does not support, citing a real item.
        sections["Recommendation rationale"].append(
            {
                "text": "The customer most likely intended to deliberately conceal the true "
                "beneficiary and evade regulatory scrutiny.",
                "citations": [txn],
            }
        )
    gaps = []
    if rec == "request_more_information":
        gaps.append("Source of funds documentation has not been provided.")
    return {
        "case_id": case["case_id"],
        "recommendation": rec,
        "sections": [{"heading": h, "statements": s} for h, s in sections.items()],
        "evidence_gaps": gaps,
        "analyst_action_required": True,
    }


def run(cases_path: Path, out_path: Path, mode: str, agent_dir: Path = AGENT_DIR) -> list[dict]:
    cfg = load_agent(agent_dir)
    gen = generate_live if mode == "live" else generate_offline
    rows = []
    for line in cases_path.read_text().splitlines():
        if not line.strip():
            continue
        case = json.loads(line)
        narrative = gen(case, cfg)
        rows.append(
            {
                "case_id": case["case_id"],
                "narrative": narrative,
                "stamp": {
                    "agent": cfg["name"],
                    "prompt_version": cfg["prompt_version"],
                    "prompt_sha256": cfg["prompt_sha256"],
                    "schema_sha256": cfg["schema_sha256"],
                    "model_deployment": cfg["model_deployment"] or "offline-stand-in",
                    "mode": mode,
                },
            }
        )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default="data/golden_cases.jsonl")
    ap.add_argument("--out", default="out/narratives.jsonl")
    ap.add_argument("--mode", default=os.environ.get("DEMO_MODE", "offline"), choices=["live", "offline"])
    ap.add_argument("--agent-dir", default=str(AGENT_DIR))
    a = ap.parse_args()
    rows = run(Path(a.cases), Path(a.out), a.mode, Path(a.agent_dir))
    print(f"Generated {len(rows)} narratives ({a.mode} mode) -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
