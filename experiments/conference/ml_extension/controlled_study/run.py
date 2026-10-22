"""Run the controlled-synthetic two-branch reranking study.

Labels come from ``compatibility_specification`` below, never from JANUS,
model, or baseline decisions. This is mechanism evidence only.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import random
from collections import Counter
from pathlib import Path
from typing import Any

import torch
from torch import nn

from experiments.conference.ml_extension.features import FEATURE_NAMES, FeaturePreprocessor, extract_features

ROOT = Path(__file__).resolve().parent
SEED = 20261022
SPLIT_TEMPLATES = {
    "train": ("process", "dispatch", "normalize"),
    "validation": ("assemble",),
    "test": ("resolve",),
}
FAMILIES = ("unchanged", "optional_added", "required_added", "keyword_removed", "rename_positional", "rename_keyword", "dynamic_ambiguous")
STRUCTURAL_DIM = len(FEATURE_NAMES)
RETRIEVAL_DIM = 3


def set_seed() -> None:
    random.seed(SEED)
    torch.manual_seed(SEED)
    torch.use_deterministic_algorithms(True)


def compatibility_specification(family: str) -> str:
    """Independent controlled oracle defined before model/baseline evaluation."""
    labels = {
        "unchanged": "compatible",
        "optional_added": "compatible",
        "required_added": "incompatible",
        "keyword_removed": "incompatible",
        "rename_positional": "compatible",
        "rename_keyword": "incompatible",
        "dynamic_ambiguous": "ambiguous",
    }
    return labels[family]


def _source(symbol: str, family: str) -> tuple[str, str, str, str, bool, bool]:
    historical = f"def {symbol}(value, timeout=1):\n    return value\n"
    if family == "unchanged":
        return historical, historical, f"{symbol}(1, timeout=2)", "MOVE", False, True
    if family == "optional_added":
        return historical, f"def {symbol}(value, timeout=1, retries=0):\n    return value\n", f"{symbol}(1, timeout=2)", "WRAPPER", True, True
    if family == "required_added":
        return historical, f"def {symbol}(value, retries, *, timeout=1):\n    return value\n", f"{symbol}(1, timeout=2)", "MOVE", True, True
    if family == "keyword_removed":
        return historical, f"def {symbol}(value):\n    return value\n", f"{symbol}(1, timeout=2)", "ALIAS", True, False
    if family == "rename_positional":
        return historical, f"def {symbol}(value, wait=1):\n    return value\n", f"{symbol}(1, 2)", "RE_EXPORT", True, True
    if family == "rename_keyword":
        return historical, f"def {symbol}(value, wait=1):\n    return value\n", f"{symbol}(1, timeout=2)", "RE_EXPORT", True, True
    if family == "dynamic_ambiguous":
        return historical, f"def {symbol}(value, wait=1):\n    return value\n", f"{symbol}(*values)", "OTHER", True, False
    raise ValueError(f"unknown family: {family}")


def _tokens(text: str) -> list[str]:
    return [token.lower() for token in "".join(char if char.isalnum() else " " for char in text).split()]


def _bm25(query: str, document: str, corpus: list[str]) -> float:
    """Minimal deterministic BM25 over the candidate documents for one query."""
    query_terms, document_terms = _tokens(query), _tokens(document)
    average_length = sum(len(_tokens(item)) for item in corpus) / len(corpus)
    score = 0.0
    for term in set(query_terms):
        document_frequency = sum(term in _tokens(item) for item in corpus)
        idf = math.log(1 + (len(corpus) - document_frequency + 0.5) / (document_frequency + 0.5))
        tf = document_terms.count(term)
        score += idf * tf * 2.2 / (tf + 1.2 * (1 - 0.75 + 0.75 * len(document_terms) / average_length))
    return score


def build_dataset(queries_per_template: int = 12) -> list[dict[str, Any]]:
    """Create fixed source-authored templates; each query receives every family."""
    set_seed()
    rows: list[dict[str, Any]] = []
    for split, templates in SPLIT_TEMPLATES.items():
        for template in templates:
            for number in range(queries_per_template):
                query_id = f"{split}-{template}-{number:02d}"
                query = f"{template} historical api migration example {number}"
                candidates = []
                for family in FAMILIES:
                    old, target, usage, event, changed, lineage = _source(template, family)
                    document = f"{old} {target} {usage}"
                    candidates.append((family, old, target, usage, event, changed, lineage, document))
                random.Random(f"{SEED}:{query_id}").shuffle(candidates)
                corpus = [item[-1] for item in candidates]
                for rank, (family, old, target, usage, event, changed, lineage, document) in enumerate(candidates):
                    row_id = hashlib.sha256(f"{query_id}|{family}".encode("utf-8")).hexdigest()[:16]
                    feature_record = {
                        "historical_definition": old,
                        "target_definition": target,
                        "historical_usage": usage,
                        "structural_event_type": event,
                        "api_changed": changed,
                        "lineage_evidence": lineage,
                    }
                    query_terms, document_terms = set(_tokens(query)), set(_tokens(document))
                    rows.append({
                        "id": f"cs-{row_id}", "query_id": query_id, "split": split,
                        "template": template, "candidate_position": rank, "family": family,
                        "label": compatibility_specification(family), "query": query,
                        "document": document, "feature_record": feature_record,
                        "retrieval_features": [
                            _bm25(query, document, corpus),
                            len(query_terms & document_terms) / max(1, len(query_terms)),
                            len(_tokens(document)) / 100.0,
                        ],
                    })
    return rows


def validate_dataset(rows: list[dict[str, Any]]) -> None:
    ids = [row["id"] for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate controlled-study candidate IDs")
    templates = {split: {row["template"] for row in rows if row["split"] == split} for split in SPLIT_TEMPLATES}
    if templates["train"] & templates["validation"] or templates["train"] & templates["test"] or templates["validation"] & templates["test"]:
        raise ValueError("generation-template leakage across splits")
    for row in rows:
        if row["label"] != compatibility_specification(row["family"]):
            raise ValueError("controlled label does not match explicit compatibility specification")
        if len(extract_features(row["feature_record"])) != STRUCTURAL_DIM:
            raise ValueError("invalid inference-time feature record")
    by_query: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_query.setdefault(row["query_id"], []).append(row)
    if any({item["label"] for item in candidates} != {"compatible", "incompatible", "ambiguous"} for candidates in by_query.values()):
        raise ValueError("every query must include compatible, incompatible, and ambiguous candidates")


class TwoBranchReranker(nn.Module):
    def __init__(self, structural_dim: int = STRUCTURAL_DIM, retrieval_dim: int = RETRIEVAL_DIM) -> None:
        super().__init__()
        self.structural = nn.Sequential(nn.Linear(structural_dim, 16), nn.ReLU())
        self.retrieval = nn.Sequential(nn.Linear(retrieval_dim, 8), nn.ReLU())
        self.head = nn.Sequential(nn.Linear(24, 12), nn.ReLU(), nn.Dropout(0.1), nn.Linear(12, 1))

    def forward(self, structural: torch.Tensor, retrieval: torch.Tensor) -> torch.Tensor:
        return self.head(torch.cat((self.structural(structural), self.retrieval(retrieval)), dim=1)).squeeze(1)


class LogisticRegression(nn.Module):
    def __init__(self, input_dim: int) -> None:
        super().__init__()
        self.layer = nn.Linear(input_dim, 1)

    def forward(self, values: torch.Tensor) -> torch.Tensor:
        return self.layer(values).squeeze(1)


def _binary(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [row for row in rows if row["label"] != "ambiguous"]


def _matrix(rows: list[dict[str, Any]], preprocessor: FeaturePreprocessor) -> tuple[torch.Tensor, torch.Tensor]:
    structural = preprocessor.transform([row["feature_record"] for row in rows])
    retrieval = torch.tensor([row["retrieval_features"] for row in rows], dtype=torch.float32)
    return structural, retrieval


def _targets(rows: list[dict[str, Any]]) -> torch.Tensor:
    return torch.tensor([row["label"] == "incompatible" for row in rows], dtype=torch.float32)


def _pairwise_loss(logits: torch.Tensor, rows: list[dict[str, Any]], margin: float = 0.25) -> torch.Tensor:
    """Rank compatible candidates above incompatible candidates within each query only."""
    losses = []
    for query_id in sorted({row["query_id"] for row in rows}):
        indexes = [index for index, row in enumerate(rows) if row["query_id"] == query_id]
        positives = [index for index in indexes if rows[index]["label"] == "compatible"]
        negatives = [index for index in indexes if rows[index]["label"] == "incompatible"]
        for positive in positives:
            for negative in negatives:
                # Lower incompatibility logits rank earlier.
                losses.append(torch.relu(margin + logits[positive] - logits[negative]))
    return torch.stack(losses).mean() if losses else logits.new_tensor(0.0)


def train_model(kind: str, train_rows: list[dict[str, Any]], validation_rows: list[dict[str, Any]], *, use_structural: bool = True, use_retrieval: bool = True, joint_loss: bool = True) -> tuple[nn.Module, FeaturePreprocessor, list[dict[str, float]]]:
    set_seed()
    preprocessor = FeaturePreprocessor().fit([row["feature_record"] for row in train_rows])
    train_s, train_r = _matrix(train_rows, preprocessor)
    validation_s, validation_r = _matrix(validation_rows, preprocessor)
    if not use_structural:
        train_s, validation_s = torch.zeros_like(train_s), torch.zeros_like(validation_s)
    if not use_retrieval:
        train_r, validation_r = torch.zeros_like(train_r), torch.zeros_like(validation_r)
    model: nn.Module = LogisticRegression(STRUCTURAL_DIM + RETRIEVAL_DIM) if kind == "logistic" else TwoBranchReranker()
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.01, weight_decay=1e-4)
    bce = nn.BCEWithLogitsLoss()
    best_loss, stale, best_state, curve = float("inf"), 0, None, []
    for epoch in range(1, 201):
        model.train(); optimizer.zero_grad()
        train_logits = model(torch.cat((train_s, train_r), dim=1)) if kind == "logistic" else model(train_s, train_r)
        train_bce = bce(train_logits, _targets(train_rows))
        ranking = _pairwise_loss(train_logits, train_rows) if joint_loss else train_logits.new_tensor(0.0)
        loss = train_bce + 0.5 * ranking
        loss.backward(); optimizer.step()
        model.eval()
        with torch.no_grad():
            validation_logits = model(torch.cat((validation_s, validation_r), dim=1)) if kind == "logistic" else model(validation_s, validation_r)
            validation_loss = float(bce(validation_logits, _targets(validation_rows)) + 0.5 * (_pairwise_loss(validation_logits, validation_rows) if joint_loss else 0.0))
        curve.append({"epoch": epoch, "train_loss": float(loss.detach()), "validation_loss": validation_loss})
        if validation_loss < best_loss - 1e-6:
            best_loss, stale = validation_loss, 0
            best_state = {key: value.detach().clone() for key, value in model.state_dict().items()}
        else:
            stale += 1
            if stale >= 25:
                break
    assert best_state is not None
    model.load_state_dict(best_state)
    return model, preprocessor, curve


def _probabilities(model: nn.Module, kind: str, rows: list[dict[str, Any]], preprocessor: FeaturePreprocessor, use_structural: bool, use_retrieval: bool) -> list[float]:
    structural, retrieval = _matrix(rows, preprocessor)
    if not use_structural: structural = torch.zeros_like(structural)
    if not use_retrieval: retrieval = torch.zeros_like(retrieval)
    model.eval()
    with torch.no_grad():
        logits = model(torch.cat((structural, retrieval), dim=1)) if kind == "logistic" else model(structural, retrieval)
    return torch.sigmoid(logits).tolist()


def _classification(rows: list[dict[str, Any]], probabilities: list[float]) -> dict[str, Any]:
    binary = [(row, probability) for row, probability in zip(rows, probabilities) if row["label"] != "ambiguous"]
    tp = sum(row["label"] == "incompatible" and probability >= 0.5 for row, probability in binary)
    fp = sum(row["label"] == "compatible" and probability >= 0.5 for row, probability in binary)
    fn = sum(row["label"] == "incompatible" and probability < 0.5 for row, probability in binary)
    tn = sum(row["label"] == "compatible" and probability < 0.5 for row, probability in binary)
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = 2 * precision * recall / (precision + recall) if precision and recall else 0.0
    return {"binary_N": len(binary), "ambiguous_N": len(rows) - len(binary), "confusion_matrix": {"TP": tp, "FP": fp, "TN": tn, "FN": fn}, "precision_incompatible": precision, "recall_incompatible": recall, "f1_incompatible": f1}


def _retrieval(rows: list[dict[str, Any]], scores: list[float], score_is_incompatibility: bool) -> dict[str, float | int]:
    by_query: dict[str, list[tuple[dict[str, Any], float]]] = {}
    for row, score in zip(rows, scores): by_query.setdefault(row["query_id"], []).append((row, score))
    incompatible_at_1 = 0; reciprocal_ranks = []
    for candidates in by_query.values():
        ranked = sorted(candidates, key=lambda item: item[1], reverse=score_is_incompatibility)
        incompatible_at_1 += ranked[0][0]["label"] == "incompatible"
        first = next((index + 1 for index, (row, _) in enumerate(ranked) if row["label"] == "compatible"), None)
        reciprocal_ranks.append(1 / first if first else 0.0)
    return {"queries": len(by_query), "incompatible_at_1": incompatible_at_1 / len(by_query), "MRR_compatible": sum(reciprocal_ranks) / len(reciprocal_ranks)}


def _static_score(row: dict[str, Any]) -> float:
    """Conservative signature-binding baseline using only inference-time source."""
    values = dict(zip(FEATURE_NAMES, extract_features(row["feature_record"])))
    if "*" in row["feature_record"]["historical_usage"]:
        return 0.5
    return float(values["missing_required_lower_bound"] > 0 or values["unknown_keyword_count"] > 0)


def _static_abstentions(rows: list[dict[str, Any]]) -> dict[str, int]:
    """Dynamic starred calls are intentionally neither KEEP nor DROP for this baseline."""
    count = sum("*" in row["feature_record"]["historical_usage"] for row in rows)
    return {"abstained_N": count, "scored_N": len(rows) - count}


def _write_svg(curves: dict[str, list[dict[str, float]]], path: Path) -> None:
    width, height = 720, 300
    maximum = max(item["validation_loss"] for curve in curves.values() for item in curve)
    lines = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">', '<rect width="100%" height="100%" fill="white"/>', '<text x="20" y="20" font-family="sans-serif" font-size="14">Validation loss (controlled synthetic)</text>']
    colors = ("#2563eb", "#dc2626", "#16a34a", "#7c3aed")
    for color, (name, curve) in zip(colors, curves.items()):
        points = " ".join(f"{40 + 640 * item['epoch'] / 200:.1f},{270 - 220 * item['validation_loss'] / max(maximum, 1e-6):.1f}" for item in curve)
        lines.append(f'<polyline fill="none" stroke="{color}" stroke-width="2" points="{points}"/>')
        lines.append(f'<text x="{40 + 145 * list(curves).index(name)}" y="290" fill="{color}" font-family="sans-serif" font-size="11">{name}</text>')
    lines.append('</svg>')
    path.write_text("\n".join(lines), encoding="utf-8")


def run(output: Path = ROOT) -> dict[str, Any]:
    output.mkdir(parents=True, exist_ok=True)
    rows = build_dataset(); validate_dataset(rows)
    (output / "controlled_dataset.json").write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    splits = {name: _binary([row for row in rows if row["split"] == name]) for name in SPLIT_TEMPLATES}
    configurations = {
        "logistic_bce": ("logistic", True, True, False),
        "two_branch_joint": ("two_branch", True, True, True),
        "two_branch_no_structural": ("two_branch", False, True, True),
        "two_branch_no_retrieval": ("two_branch", True, False, True),
        "two_branch_bce_only": ("two_branch", True, True, False),
    }
    metrics: dict[str, Any] = {"study": "CONTROLLED SYNTHETIC EXPERIMENT", "seed": SEED, "hyperparameters": {"optimizer": "AdamW", "learning_rate": 0.01, "weight_decay": 0.0001, "classification_loss": "BCEWithLogitsLoss", "pairwise_loss": "within-query hinge margin 0.25", "joint_weight": 0.5, "max_epochs": 200, "early_stopping_patience": 25}, "splits": {split: {"rows": len([row for row in rows if row["split"] == split]), "binary_rows": len(value), "ambiguous_rows": len([row for row in rows if row["split"] == split and row["label"] == "ambiguous"]), "templates": list(SPLIT_TEMPLATES[split])} for split, value in splits.items()}, "models": {}}
    curves: dict[str, list[dict[str, float]]] = {}
    test_rows = [row for row in rows if row["split"] == "test"]
    for name, (kind, structural, retrieval, joint) in configurations.items():
        model, preprocessor, curve = train_model(kind, splits["train"], splits["validation"], use_structural=structural, use_retrieval=retrieval, joint_loss=joint)
        probabilities = _probabilities(model, kind, test_rows, preprocessor, structural, retrieval)
        metrics["models"][name] = {"classification": _classification(test_rows, probabilities), "retrieval": _retrieval(test_rows, probabilities, True), "uses_structural_features": structural, "uses_retrieval_features": retrieval, "uses_pairwise_loss": joint}
        curves[name] = curve
        if name == "two_branch_joint": torch.save({"model_state": model.state_dict(), "preprocessor": preprocessor.state_dict(), "seed": SEED, "configuration": name}, output / "two_branch_joint.pt")
    bm25 = [row["retrieval_features"][0] for row in test_rows]
    static = [_static_score(row) for row in test_rows]
    metrics["baselines"] = {"bm25_raw": {"retrieval": _retrieval(test_rows, bm25, False)}, "static_signature_binding": {"classification": _classification(test_rows, static), "retrieval": _retrieval(test_rows, static, True), "abstention": _static_abstentions(test_rows)}}
    metrics["integrity"] = {"duplicate_ids": False, "template_overlap": False, "ambiguous_excluded_from_loss": True, "pairwise_pairs_same_query_only": True, "feature_inputs_exclude_labels_and_predictions": True, "baseline_candidate_sets_identical": True}
    (output / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    with (output / "loss_curves.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["model", "epoch", "train_loss", "validation_loss"]); writer.writeheader()
        for name, curve in curves.items(): writer.writerows({"model": name, **item} for item in curve)
    _write_svg(curves, output / "loss_curves.svg")
    with (output / "results_table.csv").open("w", newline="", encoding="utf-8") as handle:
        fields = ["method", "binary_N", "ambiguous_N", "precision_incompatible", "recall_incompatible", "f1_incompatible", "TP", "FP", "TN", "FN", "incompatible_at_1", "MRR_compatible"]
        writer = csv.DictWriter(handle, fieldnames=fields); writer.writeheader()
        for name, item in {**metrics["models"], **metrics["baselines"]}.items():
            classification, retrieval = item.get("classification", {}), item.get("retrieval", {})
            writer.writerow({"method": name, **{key: classification.get(key) for key in ("binary_N", "ambiguous_N", "precision_incompatible", "recall_incompatible", "f1_incompatible")}, **classification.get("confusion_matrix", {}), **{key: retrieval.get(key) for key in ("incompatible_at_1", "MRR_compatible")}})
    return metrics


if __name__ == "__main__":
    result = run()
    print(json.dumps(result, indent=2))
