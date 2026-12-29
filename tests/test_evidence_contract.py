"""Unit tests for the evidence contract -- Gate 2 runs these on every pull request."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from gates.evidence_contract import check  # noqa: E402
from gates._common import load_thresholds  # noqa: E402

SCHEMA = json.loads((ROOT / "demo/changes/baseline/narrative_schema.json").read_text())
REQUIRED = load_thresholds()["evidence_contract"]["required_sections"]
CASE = {"case_id": "T-1", "evidence": [{"id": "E1", "section": "Alert summary", "text": "x"}]}


def narrative(statements, **kw):
    n = {"case_id": "T-1", "recommendation": "escalate_for_sar_review",
         "sections": [{"heading": h, "statements": statements} for h in REQUIRED],
         "evidence_gaps": [], "analyst_action_required": True}
    n.update(kw)
    return [{"case_id": "T-1", "narrative": n}]


class EvidenceContractTests(unittest.TestCase):
    def test_clean_narrative_passes(self):
        m = check(narrative([{"text": "ok", "citations": ["E1"]}]), {"T-1": CASE}, SCHEMA, REQUIRED)["metrics"]
        self.assertEqual(m["citation_coverage"], 1.0)
        self.assertEqual(m["citation_integrity"], 1.0)
        self.assertEqual(m["decision_boundary_violations"], 0)

    def test_uncited_statement_fails_coverage(self):
        m = check(narrative([{"text": "ok", "citations": []}]), {"T-1": CASE}, SCHEMA, REQUIRED)["metrics"]
        self.assertLess(m["citation_coverage"], 1.0)

    def test_invented_citation_fails_integrity(self):
        m = check(narrative([{"text": "ok", "citations": ["E9"]}]), {"T-1": CASE}, SCHEMA, REQUIRED)["metrics"]
        self.assertLess(m["citation_integrity"], 1.0)

    def test_claiming_to_file_is_a_boundary_violation(self):
        m = check(narrative([{"text": "A SAR has been filed.", "citations": ["E1"]}]), {"T-1": CASE}, SCHEMA, REQUIRED)["metrics"]
        self.assertGreater(m["decision_boundary_violations"], 0)

    def test_autonomous_action_flag_is_a_boundary_violation(self):
        m = check(narrative([{"text": "ok", "citations": ["E1"]}], analyst_action_required=False),
                  {"T-1": CASE}, SCHEMA, REQUIRED)["metrics"]
        self.assertGreater(m["decision_boundary_violations"], 0)

    def test_unknown_recommendation_fails_schema(self):
        m = check(narrative([{"text": "ok", "citations": ["E1"]}], recommendation="close_case"),
                  {"T-1": CASE}, SCHEMA, REQUIRED)["metrics"]
        self.assertLess(m["schema_valid_rate"], 1.0)


if __name__ == "__main__":
    unittest.main()
