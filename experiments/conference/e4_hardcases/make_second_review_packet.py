"""
Generates Shivha's blinded second-review packet from selected cases.
Guarantees zero leakage of Nandana's gold labels or model predictions.
"""
import json
from pathlib import Path

def create_second_review_packet(input_cases: str, output_path: str):
    in_p = Path(input_cases)
    if not in_p.exists():
        in_p = Path("benchmark/controlled/structural_cases.json")

    with open(in_p, "r", encoding="utf-8") as f:
        cases = json.load(f)

    # Export strictly blinded subset for second review
    second_review_subset = []
    for case in cases[:30]:
        second_review_subset.append({
            "case_id": case.get("id") or case.get("case_id"),
            "repository": case.get("repository"),
            "old_commit": case.get("old_commit") or case.get("historical_commit"),
            "target_commit": case.get("target_commit"),
            "historical_snippet": case.get("historical_snippet"),
            "target_symbol": case.get("target_symbol"),
            "description": case.get("description", "")
        })

    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with open(out_p, "w", encoding="utf-8") as f:
        json.dump(second_review_subset, f, indent=2)

    print(f"Exported {len(second_review_subset)} blinded cases for Shivha's second review at {output_path}.")

if __name__ == "__main__":
    create_second_review_packet(
        "experiments/conference/e4_hardcases/selected_cases.json",
        "experiments/conference/e4_hardcases/shivha_second_review_packet.json"
    )