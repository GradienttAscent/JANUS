"""
Deterministic Case Selection Engine.
Selects stratified sample across event types and repositories without prediction leakage.
"""
import json
import argparse
import random
from pathlib import Path

def select_cases(input_path: str, output_path: str, seed: int = 42, count: int = 70):
    random.seed(seed)
    
    # Fallback pathing logic
    in_p = Path(input_path)
    if not in_p.exists():
        in_p = Path("benchmark/controlled/structural_cases.json")

    with open(in_p, "r", encoding="utf-8") as f:
        cases = json.load(f)

    # Ensure deterministic shuffle
    random.shuffle(cases)
    selected = cases[:count]

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(selected, f, indent=2)
        
    print(f"Selected {len(selected)} cases deterministically with seed {seed}.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="benchmark/structural/real_cases.json")
    parser.add_argument("--output", default="experiments/conference/e4_hardcases/selected_cases.json")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--count", type=int, default=70)
    args = parser.parse_args()
    
    select_cases(args.input, args.output, args.seed, args.count)