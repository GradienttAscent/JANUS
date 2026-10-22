"""Generate opaque-name annotation packets without prediction-bearing fields."""
import json
from pathlib import Path

from experiments.conference.e4_hardcases.workflow import blinded_record, load_selection, packet_has_forbidden_keys

def generate_packets(input_path: str, output_dir: str) -> int:
    cases = load_selection(Path(input_path))
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    for number, case in enumerate(cases, start=1):
        record = blinded_record(case)
        if packet_has_forbidden_keys(record):
            raise ValueError("attempted to write an outcome-bearing packet field")
        (out_path / f"case_{number:03d}.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return len(cases)

if __name__ == "__main__":
    count = generate_packets("experiments/conference/e4_hardcases/selected_cases.json",
                             "experiments/conference/e4_hardcases/blinded_packets")
    print(f"Generated {count} blinded packets.")
