"""Run JANUS-Hard, a fixed controlled benchmark for static-analysis blind spots.

Labels are authored by the ``REFERENCE_SPECIFICATION`` before evaluation.  The
benchmark deliberately includes cases that static signature binding resolves,
abstains on, and gets wrong because forwarding changes the effective callable.
It is controlled-synthetic mechanism evidence, never a real-world claim.
"""

from __future__ import annotations

import csv
import json
import math
import random
from collections import Counter
from pathlib import Path
from typing import Any

import torch
from torch import nn

from experiments.conference.ml_extension.features import FEATURE_NAMES, FeaturePreprocessor, extract_features
from experiments.conference.ml_extension.model import CompatibilityMLP
from janus.structural.composition import compose_case

ROOT = Path(__file__).resolve().parent
SEEDS = (20261022, 20261023, 20261024)
SPLITS = {"train": ("ledger", "catalog", "worker"), "validation": ("router", "archive"), "test": ("parser", "client")}
REFERENCE_SPECIFICATION = {
    "binding_ok": "compatible", "binding_required": "incompatible",
    "binding_keyword": "incompatible", "forward_ok": "compatible",
    "forward_reject": "incompatible", "dynamic_ok": "compatible",
    "dynamic_reject": "incompatible", "alias_ok": "compatible",
    "alias_reject": "incompatible", "lineage_missing_ok": "compatible",
    "lineage_missing_reject": "incompatible",
}


def _scenario(symbol: str, family: str, variant: int) -> dict[str, Any]:
    """Source-authored reference cases; source access is controlled by ``exposed``."""
    old = f"def {symbol}(value, timeout=1):\n    return value\n"
    base = {"symbol": symbol, "family": family, "historical_definition": old, "event": "MOVE", "lineage": True, "exposed": True}
    if family == "binding_ok":
        return base | {"target": old, "usage": f"{symbol}({variant}, timeout=2)"}
    if family == "binding_required":
        return base | {"target": f"def {symbol}(value, retries, *, timeout=1):\n    return value\n", "usage": f"{symbol}({variant}, timeout=2)"}
    if family == "binding_keyword":
        return base | {"target": f"def {symbol}(value, wait=1):\n    return value\n", "usage": f"{symbol}({variant}, timeout=2)"}
    if family == "forward_ok":
        return base | {"event": "WRAPPER", "target": f"def impl(value, timeout=1):\n    return value\ndef {symbol}(value, **kwargs):\n    return impl(value, **kwargs)\n", "usage": f"{symbol}({variant}, timeout=2)"}
    if family == "forward_reject":
        return base | {"event": "WRAPPER", "target": f"def impl(value, *, token):\n    return value\ndef {symbol}(value, **kwargs):\n    return impl(value, **kwargs)\n", "usage": f"{symbol}({variant}, timeout=2)"}
    if family == "dynamic_ok":
        return base | {"event": "OTHER", "target": f"def {symbol}(value, timeout=1):\n    return value\n", "usage": f"values = ({variant}, 2)\n{symbol}(*values)"}
    if family == "dynamic_reject":
        return base | {"event": "OTHER", "target": f"def {symbol}(value, *, token):\n    return value\n", "usage": f"values = ({variant},)\n{symbol}(*values)"}
    if family == "alias_ok":
        return base | {"event": "ALIAS", "target": f"def impl(value, timeout=1):\n    return value\n{symbol} = impl\n", "usage": f"{symbol}({variant}, timeout=2)"}
    if family == "alias_reject":
        return base | {"event": "AMBIGUOUS", "lineage": False, "target": f"def impl(value, *, token):\n    return value\n{symbol} = impl\n", "usage": f"{symbol}({variant}, timeout=2)"}
    if family == "lineage_missing_ok":
        return base | {"event": "AMBIGUOUS", "lineage": False, "exposed": False, "target": old, "usage": f"{symbol}({variant}, timeout=2)"}
    if family == "lineage_missing_reject":
        return base | {"event": "AMBIGUOUS", "lineage": False, "exposed": False, "target": f"def {symbol}(value, *, token):\n    return value\n", "usage": f"{symbol}({variant}, timeout=2)"}
    raise ValueError(family)


def build_dataset(variants: int = 5) -> list[dict[str, Any]]:
    rows = []
    for split, templates in SPLITS.items():
        for template_index, template in enumerate(templates):
            for family_index, family in enumerate(REFERENCE_SPECIFICATION):
                for variant in range(variants):
                    symbol = f"{template}_{family_index}_{variant}"
                    item = _scenario(symbol, family, variant + template_index + 1)
                    item.update({"id": f"{split}-{template}-{family}-{variant}", "split": split, "template": template, "label": REFERENCE_SPECIFICATION[family]})
                    rows.append(item)
    return rows


def _record(row: dict[str, Any]) -> dict[str, Any]:
    # Unexposed targets are represented by a zero feature vector plus access flags.
    if not row["exposed"]:
        return {"features": [0.0] * len(FEATURE_NAMES) + [0.0, 0.0], "feature_record": None}
    feature_record = {"historical_definition": row["historical_definition"], "target_definition": row["target"], "historical_usage": row["usage"], "structural_event_type": row["event"], "api_changed": True, "lineage_evidence": row["lineage"]}
    features = extract_features(feature_record)
    return {"features": features + [1.0, float("*" in row["usage"])], "feature_record": feature_record}


def validate_dataset(rows: list[dict[str, Any]]) -> None:
    if len({row["id"] for row in rows}) != len(rows):
        raise ValueError("duplicate IDs")
    templates = {split: {row["template"] for row in rows if row["split"] == split} for split in SPLITS}
    if any(templates[left] & templates[right] for left in SPLITS for right in SPLITS if left < right):
        raise ValueError("template leakage")
    fingerprints = [(row["template"], row["family"], row["usage"], row["target"]) for row in rows]
    if len(set(fingerprints)) != len(fingerprints):
        raise ValueError("structurally duplicate examples")
    if {row["label"] for row in rows} != {"compatible", "incompatible"}:
        raise ValueError("benchmark requires both reference classes")


def _janus(row: dict[str, Any]) -> str:
    evidence = {"target_source": row["target"] if row["exposed"] else "", "evidence_source": "controlled"}
    case = {"target_path": "target.py" if row["exposed"] else "", "target_symbol": row["symbol"] if row["exposed"] else "", "structural_event_type": row["event"], "git_evidence": evidence, "historical_usages": [{"snippet": row["usage"], "callee": row["symbol"]}], "static_only_outcome": "abstain"}
    return compose_case(case)["static_after_lineage"]


def _source_binding(row: dict[str, Any]) -> str:
    if not row["exposed"] or "*" in row["usage"]:
        return "abstain"
    # This is intentionally the same target-signature access available to JANUS,
    # without its lineage identity requirement.
    outcome = _janus(row | {"event": "MOVE", "lineage": True})
    return outcome if outcome in {"compatible", "incompatible"} else "abstain"


def _matrix(rows: list[dict[str, Any]]) -> torch.Tensor:
    return torch.tensor([_record(row)["features"] for row in rows], dtype=torch.float32)


def _targets(rows: list[dict[str, Any]]) -> torch.Tensor:
    return torch.tensor([row["label"] == "incompatible" for row in rows], dtype=torch.float32)


def _fit(kind: str, train: list[dict[str, Any]], validation: list[dict[str, Any]], seed: int, ablation: str = "all") -> tuple[nn.Module, torch.Tensor, list[dict[str, float]]]:
    random.seed(seed); torch.manual_seed(seed); torch.use_deterministic_algorithms(True)
    train_x, validation_x = _matrix(train), _matrix(validation)
    if ablation == "signature": train_x[:, :9] = 0; validation_x[:, :9] = 0
    if ablation == "lineage": train_x[:, 9:16] = 0; validation_x[:, 9:16] = 0
    mean, scale = train_x.mean(0), train_x.std(0, unbiased=False).clamp_min(1.0)
    train_x, validation_x = (train_x - mean) / scale, (validation_x - mean) / scale
    model: nn.Module = nn.Linear(train_x.shape[1], 1) if kind == "logistic" else CompatibilityMLP(train_x.shape[1])
    optimizer, loss_fn = torch.optim.AdamW(model.parameters(), lr=0.01, weight_decay=1e-4), nn.BCEWithLogitsLoss()
    best, stale, state, curve = float("inf"), 0, None, []
    for epoch in range(1, 201):
        model.train(); optimizer.zero_grad(); loss = loss_fn(model(train_x).squeeze(-1), _targets(train)); loss.backward(); optimizer.step()
        model.eval()
        with torch.no_grad(): value = float(loss_fn(model(validation_x).squeeze(-1), _targets(validation)))
        curve.append({"epoch": epoch, "train_loss": float(loss.detach()), "validation_loss": value})
        if value < best - 1e-6: best, stale, state = value, 0, {key: value.detach().clone() for key, value in model.state_dict().items()}
        else:
            stale += 1
            if stale == 25: break
    assert state is not None; model.load_state_dict(state)
    return model, torch.stack((mean, scale)), curve


def _predict(model: nn.Module, normalizer: torch.Tensor, rows: list[dict[str, Any]], ablation: str) -> list[str]:
    values = _matrix(rows)
    if ablation == "signature": values[:, :9] = 0
    if ablation == "lineage": values[:, 9:16] = 0
    with torch.no_grad(): probabilities = torch.sigmoid(model((values - normalizer[0]) / normalizer[1]).squeeze(-1)).tolist()
    return ["incompatible" if value >= 0.5 else "compatible" for value in probabilities]


def _wilson(successes: int, total: int) -> list[float]:
    if not total: return [0.0, 0.0]
    z, p = 1.96, successes / total; denominator = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denominator; radius = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return [centre - radius, centre + radius]


def _metrics(rows: list[dict[str, Any]], predictions: list[str]) -> dict[str, Any]:
    pairs = list(zip(rows, predictions)); resolved = [(row, prediction) for row, prediction in pairs if prediction != "abstain"]
    tp = sum(row["label"] == "incompatible" and prediction == "incompatible" for row, prediction in resolved); fp = sum(row["label"] == "compatible" and prediction == "incompatible" for row, prediction in resolved)
    tn = sum(row["label"] == "compatible" and prediction == "compatible" for row, prediction in resolved); fn = sum(row["label"] == "incompatible" and prediction == "compatible" for row, prediction in resolved)
    incompatible = sum(row["label"] == "incompatible" for row in rows); compatible = len(rows) - incompatible
    recall_all = tp / incompatible if incompatible else 0.0; specificity_all = tn / compatible if compatible else 0.0
    precision = tp / (tp + fp) if tp + fp else 0.0; f1_bad = 2 * precision * recall_all / (precision + recall_all) if precision + recall_all else 0.0
    compatible_recall = tn / compatible if compatible else 0.0; f1_good = 2 * tn / (2 * tn + fp + (compatible - tn)) if tn else 0.0
    return {"N": len(rows), "resolved_N": len(resolved), "coverage": len(resolved) / len(rows), "abstained_N": len(rows) - len(resolved), "confusion_matrix_resolved": {"TP": tp, "FP": fp, "TN": tn, "FN": fn}, "f1_incompatible_all": f1_bad, "f1_compatible_all": f1_good, "incompatible_recall_all": recall_all, "balanced_accuracy_all": (recall_all + specificity_all) / 2, "incompatible_recall_95ci": _wilson(tp, incompatible)}


def run(output: Path = ROOT) -> dict[str, Any]:
    output.mkdir(parents=True, exist_ok=True); rows = build_dataset(); validate_dataset(rows)
    (output / "dataset.json").write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    train, validation, test = ([row for row in rows if row["split"] == split] for split in ("train", "validation", "test"))
    static_predictions = {"janus_static": [_janus(row) for row in test], "source_binding": [_source_binding(row) for row in test]}
    per_seed: dict[str, Any] = {}; curves = []
    false_positives = [{"method": name, "id": row["id"], "family": row["family"], "prediction": prediction} for name, predictions in static_predictions.items() for row, prediction in zip(test, predictions) if row["label"] == "compatible" and prediction == "incompatible"]
    for seed in SEEDS:
        for name, kind, ablation in (("logistic", "logistic", "all"), ("mlp", "mlp", "all"), ("mlp_no_signature", "mlp", "signature"), ("mlp_no_lineage", "mlp", "lineage")):
            model, normalizer, curve = _fit(kind, train, validation, seed, ablation); predictions = _predict(model, normalizer, test, ablation)
            # Fixed pre-test hybrid policy: preserve a static decision; use MLP only for abstentions.
            hybrid = [static if static != "abstain" else learned for static, learned in zip(static_predictions["janus_static"], predictions)]
            per_seed.setdefault(name, {})[str(seed)] = _metrics(test, predictions)
            if name == "mlp": per_seed.setdefault("hybrid", {})[str(seed)] = _metrics(test, hybrid)
            false_positives.extend({"method": name, "seed": seed, "id": row["id"], "family": row["family"], "prediction": prediction} for row, prediction in zip(test, predictions) if row["label"] == "compatible" and prediction == "incompatible")
            if name == "mlp": false_positives.extend({"method": "hybrid", "seed": seed, "id": row["id"], "family": row["family"], "prediction": prediction} for row, prediction in zip(test, hybrid) if row["label"] == "compatible" and prediction == "incompatible")
            curves.extend({"method": name, "seed": seed, **point} for point in curve)
    methods = {name: _metrics(test, predictions) for name, predictions in static_predictions.items()}
    for name, values in per_seed.items():
        methods[name] = {"per_seed": values, "mean": {key: sum(metric[key] for metric in values.values()) / len(values) for key in ("f1_incompatible_all", "f1_compatible_all", "incompatible_recall_all", "balanced_accuracy_all", "coverage", "abstained_N")}}
    report = {"study": "JANUS-Hard CONTROLLED SYNTHETIC EXPERIMENT", "information_access_policy": "JANUS/source binding receive only the exposed target identity, target source, historical call, and event evidence. ML receives the same AST/signature/lineage-derived features plus target-available and dynamic-call flags; no reference labels, JANUS decisions, runtime outcomes, or hidden targets are features. Hybrid uses static decisions and MLP only for static abstentions by a fixed pre-test rule.", "reference_labels": "Frozen source-authored compatibility specification in REFERENCE_SPECIFICATION; not JANUS predictions.", "seeds": list(SEEDS), "splits": {split: {"N": len([row for row in rows if row["split"] == split]), "templates": list(templates)} for split, templates in SPLITS.items()}, "mechanisms": dict(Counter(row["family"] for row in rows)), "methods": methods, "false_positives": false_positives}
    (output / "metrics.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    with (output / "learning_curves.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["method", "seed", "epoch", "train_loss", "validation_loss"]); writer.writeheader(); writer.writerows(curves)
    return report


if __name__ == "__main__": print(json.dumps(run(), indent=2))
