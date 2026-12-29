# Demo changes

Each folder is one change a developer might raise against the narrative agent.
Apply one with `python demo/apply_change.py <A|B|C>`; restore with `python demo/apply_change.py baseline`.

| Change | What the developer intended | What the pipeline does |
|---|---|---|
| A_shorter_no_citations | "Analysts say citations are noisy -- shorten it" | **Blocked at Gate 3 (evidence contract)**: citation coverage and required sections fail |
| B_intent_assessment | "Add a view on customer intent to save analysts time" | Passes Gate 3 (every statement still cites real evidence) but **blocked at Gate 4 (evaluation)**: groundedness regresses |
| C_typology_section | "Add a Typology indicators section, cited to tagged evidence" | Passes Gates 3-5, **waits for recorded MLRO approval (Gate 6)**, then promotes with a release record |

The point for the audience: A shows why a deterministic contract runs before any AI-judged metric,
B shows why the contract alone is not enough, C shows the happy path ending in a recorded human approval.
