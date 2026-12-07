"""Two-branch 1D CNN over global/local phase-folded Kepler views (v2).

U3 upgrades over the pilot architecture:
- Squeeze-and-Excitation attention on every conv block of both branches
- Deeper global trunk with 1D U-Net skip connections (encoder/decoder)
- Global average pooling heads (no flatten on long sequences)
- Compact MLP head with dropout

No-arg construction stays backward compatible with the serving layer and
existing checkpoints are retrained before registration.
"""

from __future__ import annotations

import torch
import torch.nn as nn
import torch.nn.functional as F


class SEBlock1d(nn.Module):
    """Squeeze-and-Excitation channel attention for (B, C, T) tensors."""

    def __init__(self, channels: int, reduction: int = 4) -> None:
        super().__init__()
        hidden = max(channels // reduction, 4)
        self.fc = nn.Sequential(
            nn.Linear(channels, hidden),
            nn.ReLU(inplace=True),
            nn.Linear(hidden, channels),
            nn.Sigmoid(),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        weight = self.fc(x.mean(dim=2)).unsqueeze(2)  # (B, C, 1)
        return x * weight


def _block(cin: int, cout: int, kernel: int, stride: int, pad: int, se: bool = True) -> list[nn.Module]:
    layers = [
        nn.Conv1d(cin, cout, kernel_size=kernel, stride=stride, padding=pad),
        nn.BatchNorm1d(cout),
        nn.ReLU(inplace=True),
    ]
    if se:
        layers.append(SEBlock1d(cout))
    return layers


class GlobalBranch(nn.Module):
    """1D U-Net style encoder/decoder over the 2001-bin global view."""

    def __init__(self, width: int = 16) -> None:
        super().__init__()
        w2, w3 = width * 2, width * 4
        # encoder
        self.stem = nn.Sequential(*_block(1, width, 7, 2, 3))     # 2001 -> 1001
        self.down1 = nn.Sequential(*_block(width, w2, 5, 2, 2))   # 1001 -> 501
        self.down2 = nn.Sequential(*_block(w2, w3, 3, 2, 1))      # 501 -> 251
        self.down3 = nn.Sequential(*_block(w3, w3, 3, 2, 1))      # 251 -> 126
        # bottleneck
        self.bottleneck = nn.Sequential(*_block(w3, w3, 3, 1, 1))
        # decoder with skip connections
        self.up3 = nn.Sequential(*_block(w3 + w3, w3, 3, 1, 1))
        self.up2 = nn.Sequential(*_block(w2 + w3, w2, 3, 1, 1))
        self.up1 = nn.Sequential(*_block(width + w2, width, 3, 1, 1))
        self.attn = SEBlock1d(width)
        self.pool = nn.AdaptiveAvgPool1d(1)
        self.out_channels = width

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        e1 = self.stem(x)                    # (B, w, 1001)
        e2 = self.down1(e1)                  # (B, 2w, 501)
        e3 = self.down2(e2)                  # (B, 4w, 251)
        e4 = self.down3(e3)                  # (B, 4w, 126)
        b = self.bottleneck(e4)
        d3 = self.up3(torch.cat([F.interpolate(b, size=e3.shape[2]), e3], dim=1))
        d2 = self.up2(torch.cat([F.interpolate(d3, size=e2.shape[2]), e2], dim=1))
        d1 = self.up1(torch.cat([F.interpolate(d2, size=e1.shape[2]), e1], dim=1))
        return self.pool(self.attn(d1)).flatten(1)


class LocalBranch(nn.Module):
    """SE-attention trunk over the 201-bin local transit view."""

    def __init__(self, width: int = 16) -> None:
        super().__init__()
        w2 = width * 2
        self.net = nn.Sequential(
            *_block(1, width, 5, 1, 2),        # 201
            nn.MaxPool1d(2),                   # -> 101
            *_block(width, w2, 3, 1, 1),       # 101
            nn.MaxPool1d(2),                   # -> 51
            *_block(w2, w2, 3, 1, 1),
            SEBlock1d(w2),
            nn.AdaptiveAvgPool1d(1),
        )
        self.out_channels = w2

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x).flatten(1)


class TceCNN(nn.Module):
    """Global U-Net branch + local SE branch -> MLP head with one logit."""

    def __init__(self, dropout: float = 0.5, width: int = 16) -> None:
        super().__init__()
        self.global_branch = GlobalBranch(width)
        self.local_branch = LocalBranch(width)
        fused = self.global_branch.out_channels + self.local_branch.out_channels
        self.head = nn.Sequential(
            nn.Dropout(dropout),
            nn.Linear(fused, 64),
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
