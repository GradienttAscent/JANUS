import csv
import json
import random
from pathlib import Path

import pytest

from experiments.conference.e4_hardcases.annotation_schema import (
    validate_annotation_record,
    validate_selection,
)
from experiments.conference.e4_hardcases.make_packets import generate_packets
from experiments.conference.e4_hardcases.make_second_review_packet import create_second_review_packet
from experiments.conference.e4_hardcases.prepare_review_subset import prepare
from experiments.conference.e4_hardcases.select_cases import select_cases
from experiments.conference.e4_hardcases.workflow import FORBIDDEN_PACKET_KEYS, packet_has_forbidden_keys


ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "benchmark" / "structural" / "real_cases.json"


def test_selection_is_deterministic_stratified_and_valid(tmp_path: Path):
    first = select_cases(str(SOURCE), str(tmp_path / "first.json"), seed=42, count=70)
    source = json.loads(SOURCE.read_text(encoding="utf-8"))
    shuffled = list(source["cases"])
    random.Random(909).shuffle(shuffled)
    shuffled_path = tmp_path / "shuffled.json"
    shuffled_path.write_text(json.dumps({"cases": shuffled}), encoding="utf-8")
    second = select_cases(str(shuffled_path), str(tmp_path / "second.json"), seed=42, count=70)

    assert first["cases"] == second["cases"]
    assert first["metadata"]["selected_count"] == 70
    assert first["metadata"]["event_type_distribution"] == {"ALIAS": 2, "MOVE": 33, "RE_EXPORT": 1, "WRAPPER": 34}
    assert not validate_selection(first["cases"])


def test_packets_are_blinded_and_opaque(tmp_path: Path):
    selection_path = tmp_path / "selection.json"
    select_cases(str(SOURCE), str(selection_path))
    packet_dir = tmp_path / "packets"
    assert generate_packets(str(selection_path), str(packet_dir)) == 70
    assert create_second_review_packet(str(selection_path), str(tmp_path / "second.json")) == 70

    packets = [json.loads(path.read_text(encoding="utf-8")) for path in sorted(packet_dir.glob("*.json"))]
    packets.append(json.loads((tmp_path / "second.json").read_text(encoding="utf-8")))
    assert [path.name for path in sorted(packet_dir.glob("*.json"))] == [f"case_{i:03d}.json" for i in range(1, 71)]
    assert all(not packet_has_forbidden_keys(packet) for packet in packets)
    assert not FORBIDDEN_PACKET_KEYS.intersection(set().union(*(packet.keys() for packet in packets[:-1])))


def test_annotation_schema_rejects_unaligned_or_invalid_records():
    record = {
        "case_id": "e4-case",
        "reviewer_id": "reviewer-a",
        "identity_label": "MATCH",
        "compatibility_label": "COMPATIBLE",
        "evidence_reference": "abcdef1:path.py",
        "rationale": "Reviewed source and target definitions.",
        "confidence": 0.75,
    }
    assert not validate_annotation_record(record, {"e4-case"})
    assert validate_annotation_record({**record, "confidence": 1.2}, {"e4-case"})
    assert validate_annotation_record({**record, "case_id": "other"}, {"e4-case"})


def test_review_subset_has_two_blank_templates_and_event_diversity(tmp_path: Path):
    selection_path = tmp_path / "selection.json"
    select_cases(str(SOURCE), str(selection_path))
    review_cases = prepare(selection_path, tmp_path / "review")
    assert len(review_cases) == 24
    assert {case["structural_event_type"] for case in review_cases} == {"MOVE", "WRAPPER", "ALIAS", "RE_EXPORT"}
    for reviewer in ("gowri_annotation_template.csv", "shivha_annotation_template.csv"):
        rows = list(csv.DictReader((tmp_path / "review" / reviewer).open(encoding="utf-8")))
        assert len(rows) == 24
        assert all(not row["identity_label"] and not row["compatibility_label"] for row in rows)
