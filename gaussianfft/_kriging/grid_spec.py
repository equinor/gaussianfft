from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class GridSpec:
    """Regular grid with cell counts in x, y, z order and lower faces at zero."""

    shape: tuple[int, ...]
    spacing: tuple[float, ...]

    def __post_init__(self):
        self.shape = tuple(self.shape)
        self.spacing = tuple(self.spacing)
        if not 1 <= len(self.shape) <= 3:
            raise ValueError("grid_shape must contain 1, 2, or 3 dimensions")
        if len(self.spacing) != len(self.shape):
            raise ValueError("grid_spacing must have the same length as grid_shape")
        if not all(
            isinstance(size, (int, np.integer))
            and size > 0
            for size in self.shape
        ):
            raise ValueError("grid_shape must contain positive integers")
        if len(self.shape) == 3 and self.shape[1] == 1 and self.shape[2] > 1:
            raise NotImplementedError("Kriging does not currently support x-z slices (ny == 1 and nz > 1)")
        if not np.all(np.isfinite(self.spacing)) or np.any(np.asarray(self.spacing) <= 0):
            raise ValueError("grid_spacing must contain positive finite values")

    def coordinates(self, slices: tuple[slice, ...] | None = None) -> np.ndarray:
        """Return cell centers in C-order, optionally restricted to a slice per axis."""
        if slices is None:
            slices = (slice(None),) * len(self.shape)
        elif len(slices) != len(self.shape):
            raise ValueError("slices must contain one slice per grid dimension")
        axes = [
            (np.arange(*axis_slice.indices(size)) + 0.5) * spacing
            for size, spacing, axis_slice in zip(self.shape, self.spacing, slices)
        ]
        return np.stack(np.meshgrid(*axes, indexing='ij'), axis=-1).reshape(-1, len(self.shape))
