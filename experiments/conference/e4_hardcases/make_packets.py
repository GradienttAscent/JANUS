"""
Blinded Packet Generator.
Exports historical usage and Git evidence into blinded packets without JANUS prediction fields.
"""
import json
from pathlib import Path

def generate_packets(input_path: str, output_dir: str):
    in_p = Path(input_path)
    if not in_p.exists():
        in_p = Path("experiments/conference/e4_hardcases/selected_cases.json")
        if not in_p.exists():
            in_p = Path("benchmark/controlled/structural_cases.json")

    with open(in_p, "r", encoding="utf-8") as f:
        cases = json.load(f)

    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    for case in cases:
        # Strip any predicted labels or verdicts to preserve blinding
        blinded_record = {
            "case_id": case.get("id") or case.get("case_id"),
            "repository": case.get("repository"),
            "old_commit": case.get("old_commit") or case.get("historical_commit"),
            "target_commit": case.get("target_commit"),
            "historical_snippet": case.get("historical_snippet"),
            "target_symbol": case.get("target_symbol"),
            "lineage_evidence": case.get("lineage_evidence", {}),
            "description": case.get("description", "")
        }
        
        packet_file = out_path / f"packet_{blinded_record['case_id']}.json"
        with open(packet_file, "w", encoding="utf-8") as pf:
            json.dump(blinded_record, pf, indent=2)

    print(f"Generated {len(cases)} blinded annotation packets in {output_dir}.")

if __name__ == "__main__":
    generate_packets("experiments/conference/e4_hardcases/selected_cases.json", 
                     "experiments/conference/e4_hardcases/annotation_packets")