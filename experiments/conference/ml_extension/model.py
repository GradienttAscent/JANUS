"""Small CPU-compatible MLP for binary incompatibility classification."""

from __future__ import annotations

import torch
from torch import nn


class CompatibilityMLP(nn.Module):
    """Two-layer MLP returning an incompatibility logit."""

    def __init__(self, input_dim: int, hidden_dim: int = 16, dropout: float = 0.1) -> None:
        super().__init__()
        self.network = nn.Sequential(
            nn.Linear(input_dim, hidden_dim),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(hidden_dim, 1),
        )

    def forward(self, features: torch.Tensor) -> torch.Tensor:
        return self.network(features).squeeze(-1)
