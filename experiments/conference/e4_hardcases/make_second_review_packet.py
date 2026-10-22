"""Generate the complete blinded second-review packet from E4 selection."""
import json
from pathlib import Path

from experiments.conference.e4_hardcases.workflow import blinded_record, load_selection, packet_has_forbidden_keys

def create_second_review_packet(input_cases: str, output_path: str) -> int:
    second_review_subset = [blinded_record(case) for case in load_selection(Path(input_cases))]
    if packet_has_forbidden_keys(second_review_subset):
        raise ValueError("attempted to write an outcome-bearing packet field")
    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(second_review_subset, indent=2) + "\n", encoding="utf-8")
    return len(second_review_subset)

if __name__ == "__main__":
    count = create_second_review_packet(
        "experiments/conference/e4_hardcases/selected_cases.json",
        "experiments/conference/e4_hardcases/shivha_second_review_packet.json"
    )
    print(f"Exported {count} blinded cases for second review.")
