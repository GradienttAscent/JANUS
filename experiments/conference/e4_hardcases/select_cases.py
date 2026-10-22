"""Create the prediction-blind E4 selection from frozen structural cases."""

import argparse
import json
from pathlib import Path

from experiments.conference.e4_hardcases.workflow import build_selection_document


def select_cases(input_path: str, output_path: str, seed: int = 42, count: int = 70) -> dict:
    source = Path(input_path)
    data = json.loads(source.read_text(encoding="utf-8"))
    cases = data.get("cases") if isinstance(data, dict) else data
    if not isinstance(cases, list):
        raise ValueError("input must be a list or an object containing a cases list")
    document = build_selection_document(cases, source, seed=seed, count=count)
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    return document

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="benchmark/structural/real_cases.json")
    parser.add_argument("--output", default="experiments/conference/e4_hardcases/selected_cases.json")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--count", type=int, default=70)
    args = parser.parse_args()
    
    result = select_cases(args.input, args.output, args.seed, args.count)
    print(f"Selected {result['metadata']['selected_count']} unannotated cases with seed {args.seed}.")
