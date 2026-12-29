"""Apply one of the demo changes to agent/ (or restore the baseline).

  python demo/apply_change.py A          # shorter narratives, no citations   -> blocked at Gate 3
  python demo/apply_change.py B          # adds 'likely intent' assessment     -> blocked at Gate 4
  python demo/apply_change.py C          # adds Typology indicators section    -> passes, needs approval
  python demo/apply_change.py baseline   # restore production version
"""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHANGES = {
    "A": "A_shorter_no_citations",
    "B": "B_intent_assessment",
    "C": "C_typology_section",
    "baseline": "baseline",
}

if len(sys.argv) != 2 or sys.argv[1] not in CHANGES:
    print(__doc__)
    sys.exit(2)
src = ROOT / "demo" / "changes" / CHANGES[sys.argv[1]]
for name in ("prompt.md", "narrative_schema.json"):
    f = src / name
    if not f.exists():
        f = ROOT / "demo" / "changes" / "baseline" / name
    shutil.copy(f, ROOT / "agent" / name)
    print(f"agent/{name}  <-  {f.relative_to(ROOT)}")
print("Change applied. Commit it on a branch and open a pull request to start the pipeline.")
