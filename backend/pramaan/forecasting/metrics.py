"""Calibration and scoring metrics for probabilistic forecasts."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class ReliabilityBin:
    """Single bin of a reliability (calibration) diagram."""

    bin_index: int
    lower: float
    upper: float
    mean_predicted: float | None
    empirical_rate: float | None
    count: int


def brier_score(y_true: np.ndarray | list[int], y_prob: np.ndarray | list[float]) -> float:
    """Compute mean squared probability error (lower is better)."""
    yt = np.asarray(y_true, dtype=float)
    yp = np.asarray(y_prob, dtype=float)
    if yt.size == 0:
        raise ValueError("Cannot compute Brier score on empty inputs.")
    if yt.shape != yp.shape:
        raise ValueError(f"Shape mismatch: y_true={yt.shape}, y_prob={yp.shape}")
    return float(np.mean((yp - yt) ** 2))


def log_loss_score(
    y_true: np.ndarray | list[int], y_prob: np.ndarray | list[float], eps: float = 1e-6
) -> float:
    """Compute binary cross-entropy with safe probability clipping."""
    yt = np.asarray(y_true, dtype=float)
    yp = np.clip(np.asarray(y_prob, dtype=float), eps, 1.0 - eps)
    return float(-np.mean(yt * np.log(yp) + (1.0 - yt) * np.log(1.0 - yp)))


def reliability_diagram(
    y_true: np.ndarray | list[int],
    y_prob: np.ndarray | list[float],
    n_bins: int = 5,
) -> list[ReliabilityBin]:
    """Compute equal-width reliability diagram bins in [0, 1]."""
    yt = np.asarray(y_true, dtype=float)
    yp = np.asarray(y_prob, dtype=float)
    if yt.shape != yp.shape:
        raise ValueError("y_true and y_prob must have identical shapes.")

    edges = np.linspace(0.0, 1.0, n_bins + 1)
    bins: list[ReliabilityBin] = []
    for idx in range(n_bins):
        lo, hi = float(edges[idx]), float(edges[idx + 1])
        if idx == n_bins - 1:
            mask = (yp >= lo) & (yp <= hi)
        else:
            mask = (yp >= lo) & (yp < hi)
        cnt = int(np.sum(mask))
        bins.append(
            ReliabilityBin(
                bin_index=idx,
                lower=round(lo, 4),
                upper=round(hi, 4),
                mean_predicted=round(float(np.mean(yp[mask])), 4) if cnt > 0 else None,
                empirical_rate=round(float(np.mean(yt[mask])), 4) if cnt > 0 else None,
                count=cnt,
            )
        )
    return bins


def expected_calibration_error(
    y_true: np.ndarray | list[int],
    y_prob: np.ndarray | list[float],
    n_bins: int = 5,
) -> float:
    """Weighted average absolute gap between predicted probability and empirical frequency."""
    yt = np.asarray(y_true, dtype=float)
    total = len(yt)
    if total == 0:
        raise ValueError("Cannot compute ECE on empty inputs.")
    bins = reliability_diagram(yt, y_prob, n_bins=n_bins)
    ece = 0.0
    for b in bins:
        if b.count > 0 and b.mean_predicted is not None and b.empirical_rate is not None:
            ece += (b.count / total) * abs(b.mean_predicted - b.empirical_rate)
    return float(ece)
