"""Train a CPU-only compatibility classifier from independently labelled data."""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path
from typing import Any

import torch
from torch import nn

from experiments.conference.ml_extension.features import FEATURE_NAMES, FeaturePreprocessor
from experiments.conference.ml_extension.model import CompatibilityMLP

SEED = 20261022
LABEL_FIELD = "compatibility_label"
FORBIDDEN_TRAINING_KEYS = {"janus_prediction", "janus_pseudo_label", "pseudo_label", "ground_truth_compatible", "static_only_outcome", "janus_lineage_outcome", "runtime_label"}


def set_seed(seed: int = SEED) -> None:
    random.seed(seed)
    torch.manual_seed(seed)
    torch.use_deterministic_algorithms(True)


def load_labelled_records(path: Path) -> list[dict[str, Any]]:
    """Load explicit independent labels, refusing pseudo-label-bearing records."""
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = data["records"] if isinstance(data, dict) else data
    if not isinstance(rows, list) or not rows:
        raise ValueError("dataset must be a non-empty list or an object with records")
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("each dataset row must be an object")
        forbidden = FORBIDDEN_TRAINING_KEYS & set(row)
        if forbidden:
            raise ValueError(f"dataset includes forbidden pseudo-label fields: {sorted(forbidden)}")
        if row.get(LABEL_FIELD) not in {"compatible", "incompatible"}:
            raise ValueError("compatibility_label must be independently supplied compatible/incompatible")
        if not row.get("synthetic") and not row.get("independent_label_provenance"):
            raise ValueError("non-synthetic records require independent_label_provenance")
        if not row.get("split_group"):
            raise ValueError("every record requires split_group for leakage checks")
    return rows


def labels(rows: list[dict[str, Any]]) -> torch.Tensor:
    return torch.tensor([row[LABEL_FIELD] == "incompatible" for row in rows], dtype=torch.float32)


def assert_disjoint_groups(train_rows: list[dict[str, Any]], validation_rows: list[dict[str, Any]]) -> None:
    overlap = {row["split_group"] for row in train_rows} & {row["split_group"] for row in validation_rows}
    if overlap:
        raise ValueError(f"train/validation split_group leakage: {sorted(overlap)}")


def train(train_rows: list[dict[str, Any]], validation_rows: list[dict[str, Any]], *, epochs: int = 200, patience: int = 20, learning_rate: float = 1e-3) -> tuple[CompatibilityMLP, FeaturePreprocessor, dict[str, float | int]]:
    """Fit an MLP; validation is used only for early stopping, never test tuning."""
    if not train_rows or not validation_rows:
        raise ValueError("training and validation sets must both be non-empty")
    assert_disjoint_groups(train_rows, validation_rows)
    set_seed()
    preprocessor = FeaturePreprocessor().fit([{key: value for key, value in row.items() if key != LABEL_FIELD} for row in train_rows])
    train_x = preprocessor.transform([{key: value for key, value in row.items() if key != LABEL_FIELD} for row in train_rows])
    validation_x = preprocessor.transform([{key: value for key, value in row.items() if key != LABEL_FIELD} for row in validation_rows])
    train_y, validation_y = labels(train_rows), labels(validation_rows)
    model = CompatibilityMLP(len(FEATURE_NAMES))
    optimizer = torch.optim.AdamW(model.parameters(), lr=learning_rate, weight_decay=1e-4)
    loss_function = nn.BCEWithLogitsLoss()
    best_state, best_loss, stale_epochs, best_epoch = None, float("inf"), 0, 0
    for epoch in range(1, epochs + 1):
        model.train()
        optimizer.zero_grad()
        loss = loss_function(model(train_x), train_y)
        loss.backward()
        optimizer.step()
        model.eval()
        with torch.no_grad():
            validation_loss = float(loss_function(model(validation_x), validation_y))
        if validation_loss < best_loss - 1e-7:
            best_loss, best_epoch, stale_epochs = validation_loss, epoch, 0
            best_state = {key: value.detach().clone() for key, value in model.state_dict().items()}
        else:
            stale_epochs += 1
            if stale_epochs >= patience:
                break
    assert best_state is not None
    model.load_state_dict(best_state)
    return model, preprocessor, {"best_validation_loss": best_loss, "best_epoch": best_epoch, "epochs_ran": epoch}


def predict_incompatible_probability(model: CompatibilityMLP, preprocessor: FeaturePreprocessor, records: list[dict[str, Any]]) -> torch.Tensor:
    """Run inference from feature-only records; labels are rejected by the extractor."""
    model.eval()
    with torch.no_grad():
        return torch.sigmoid(model(preprocessor.transform(records)))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train", type=Path, required=True)
    parser.add_argument("--validation", type=Path, required=True)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=200)
    parser.add_argument("--patience", type=int, default=20)
    args = parser.parse_args()
    train_rows, validation_rows = load_labelled_records(args.train), load_labelled_records(args.validation)
    model, preprocessor, summary = train(train_rows, validation_rows, epochs=args.epochs, patience=args.patience)
    args.checkpoint.parent.mkdir(parents=True, exist_ok=True)
    torch.save({"model_state": model.state_dict(), "input_dim": len(FEATURE_NAMES), "preprocessor": preprocessor.state_dict(), "seed": SEED}, args.checkpoint)
    synthetic = all(row.get("synthetic") for row in [*train_rows, *validation_rows])
    print(json.dumps({"checkpoint": str(args.checkpoint), "synthetic_smoke_test": synthetic, **summary}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
