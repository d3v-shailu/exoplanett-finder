"""Two-branch 1D CNN over global/local phase-folded Kepler views.

Small, heavily regularized network suited to pilot-scale data (~hundreds of
TCEs). Global branch sees the full period; local branch sees the transit.
"""

from __future__ import annotations

import torch
import torch.nn as nn


def _block(cin: int, cout: int, kernel: int, stride: int, pad: int) -> list[nn.Module]:
    return [
        nn.Conv1d(cin, cout, kernel_size=kernel, stride=stride, padding=pad),
        nn.BatchNorm1d(cout),
        nn.ReLU(inplace=True),
    ]


class GlobalBranch(nn.Module):
    """Downsample the 2001-bin global view."""

    def __init__(self) -> None:
        super().__init__()
        self.net = nn.Sequential(
            *_block(1, 16, 7, 2, 3),   # 2001 -> 1001
            nn.MaxPool1d(2),           # -> 500
            *_block(16, 32, 5, 2, 2),  # -> 250
            nn.MaxPool1d(2),           # -> 125
            *_block(32, 64, 3, 1, 1),
            nn.AdaptiveAvgPool1d(1),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x).flatten(1)


class LocalBranch(nn.Module):
    """Process the 201-bin local transit view."""

    def __init__(self) -> None:
        super().__init__()
        self.net = nn.Sequential(
            *_block(1, 16, 5, 1, 2),
            nn.MaxPool1d(2),           # -> 100
            *_block(16, 32, 3, 2, 1),  # -> 50
            nn.AdaptiveAvgPool1d(1),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x).flatten(1)


class TceCNN(nn.Module):
    """Global + local branches -> MLP head with one logit."""

    def __init__(self, dropout: float = 0.5) -> None:
        super().__init__()
        self.global_branch = GlobalBranch()
        self.local_branch = LocalBranch()
        self.head = nn.Sequential(
            nn.Dropout(dropout),
            nn.Linear(96, 64),
            nn.ReLU(inplace=True),
            nn.Dropout(dropout),
            nn.Linear(64, 1),
        )

    def forward(
        self,
        global_view: torch.Tensor,
        local_view: torch.Tensor,
        tab: torch.Tensor | None = None,
    ) -> torch.Tensor:
        merged = torch.cat([self.global_branch(global_view), self.local_branch(local_view)], dim=1)
        return self.head(merged).squeeze(1)


def count_parameters(model: nn.Module) -> int:
    """Total trainable parameters."""
    return sum(p.numel() for p in model.parameters() if p.requires_grad)
