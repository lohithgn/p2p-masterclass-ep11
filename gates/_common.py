"""Shared helpers for the release gates."""
from __future__ import annotations

import json
import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_thresholds(path: Path | None = None) -> dict:
    return yaml.safe_load((path or ROOT / "gates" / "thresholds.yaml").read_text())


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(l) for l in Path(path).read_text().splitlines() if l.strip()]


def validate_schema(instance, schema) -> list[str]:
    """Validate with jsonschema when installed; otherwise a strict subset validator
    (object/array/string/boolean, required, additionalProperties:false, enum)."""
    try:
        import jsonschema  # type: ignore

        v = jsonschema.Draft202012Validator(schema)
        return [f"{'/'.join(map(str, e.path)) or '<root>'}: {e.message}" for e in v.iter_errors(instance)]
    except ImportError:
        return _mini_validate(instance, schema, "")


def _mini_validate(x, s, path) -> list[str]:
    errs: list[str] = []
    t = s.get("type")
    types = {"object": dict, "array": list, "string": str, "boolean": bool}
    if t and not isinstance(x, types[t]):
        return [f"{path or '<root>'}: expected {t}"]
    if "enum" in s and x not in s["enum"]:
        errs.append(f"{path or '<root>'}: {x!r} is not one of {s['enum']}")
    if t == "object":
        for r in s.get("required", []):
            if r not in x:
                errs.append(f"{path or '<root>'}: missing required property '{r}'")
        props = s.get("properties", {})
        if s.get("additionalProperties") is False:
            for k in x:
                if k not in props:
                    errs.append(f"{path or '<root>'}: unexpected property '{k}'")
        for k, sub in props.items():
            if k in x:
                errs += _mini_validate(x[k], sub, f"{path}/{k}")
    if t == "array":
        for i, item in enumerate(x):
            errs += _mini_validate(item, s.get("items", {}), f"{path}/{i}")
    return errs


def summary(md: str) -> None:
    """Append markdown to the GitHub job summary when running in Actions."""
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a", encoding="utf-8") as f:
            f.write(md + "\n")


def tick(ok: bool) -> str:
    return "PASS" if ok else "FAIL"
