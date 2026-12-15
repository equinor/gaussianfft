from __future__ import annotations

from dataclasses import dataclass
from itertools import product
from collections.abc import Iterator

import numpy as np
from scipy.spatial import cKDTree
from scipy.optimize import brentq

from gaussianfft._kriging.covariance import Covariance
from gaussianfft._kriging.grid_spec import GridSpec
from gaussianfft._kriging.observation_data import ObservationData


@dataclass
class GridChunk:
    """A block of cells located by its slices in the parent grid."""

    slices: tuple[slice, ...]
    shape: tuple[int, ...]
    observation_indices: np.ndarray


@dataclass(frozen=True)
class FixedNeighborhood:
    chunk_shape: tuple[int, ...]
    padding: tuple[float, ...]


@dataclass(frozen=True)
class AutoNeighborhood:
    padding_factor: float = 2.0
    corr_threshold: float = 0.05

    def __post_init__(self) -> None:
        if not np.isfinite(self.padding_factor) or self.padding_factor < 0:
            raise ValueError("neighborhood_padding_factor must be finite and non-negative")
        if not 0 < self.corr_threshold < 1:
            raise ValueError("corr_threshold must be between 0 and 1 (exclusive)")


class GridPartition:
    """
    Partition grid nodes; select observations in padded, axis-aligned cell bounds.
    """

    def __init__(
        self,
        neighborhood: FixedNeighborhood | AutoNeighborhood | None,
        obs: ObservationData,
        variogram: Covariance | None,
    ):
        self._neighborhood = neighborhood
        self._variogram = variogram
        self._locations = obs.locations
        self._tree = None
        if neighborhood is not None:
            self._tree = cKDTree(obs.locations)

    def partitions(self, grid: GridSpec) -> Iterator[GridChunk]:
        if self._locations.shape[1] != len(grid.shape):
            raise ValueError(f"obs_locations must have {len(grid.shape)} columns for this grid")

        # No neighborhood specified, use all observations
        if self._neighborhood is None:
            yield GridChunk(
                tuple(slice(0, size) for size in grid.shape),
                grid.shape,
                np.arange(len(self._locations)),
            )
            return

        assert self._tree is not None
        if isinstance(self._neighborhood, AutoNeighborhood):
            if self._variogram is None:
                raise ValueError("AutoNeighborhood requires a variogram")
            max_padding = self._find_max_padding(grid)
            padding = _find_padding(
                self._variogram,
                max_padding,
                corr_threshold=self._neighborhood.corr_threshold,
                padding_factor=self._neighborhood.padding_factor,
            )
            chunk_shape = _find_optimal_chunk_shape(
                padding=padding,
                grid=grid,
                observation_tree=self._tree,
            )
            # TODO: If the "optimal" chunk shape is close to the full grid shape,
            # we might skip chunking altogether
            yield from _construct_chunks(
                chunk_shape,
                padding,
                grid,
                self._tree,
            )
            return

        # Use the specified neighborhood for chunking and padding
        else:
            yield from _construct_chunks(
                self._neighborhood.chunk_shape,
                self._neighborhood.padding,
                grid,
                self._tree,
            )

    def _find_max_padding(self, grid: GridSpec) -> tuple[float, ...]:
        """Return per-axis padding search limits that account for off-grid observations."""
        assert self._tree is not None
        extent = np.asarray(grid.shape) * grid.spacing
        # Grid faces are at zero and extent on each axis.
        lag_from_lower_face = self._tree.maxes
        lag_from_upper_face = extent - self._tree.mins
        max_observation_lag = np.maximum(lag_from_lower_face, lag_from_upper_face)
        return tuple(np.maximum(extent, max_observation_lag))


def _construct_chunks(
        chunk_shape: tuple[int, ...],
        padding: tuple[float, ...],
        grid: GridSpec,
        observation_tree: cKDTree,
) -> Iterator[GridChunk]:
    starts = (range(0, size, chunk) for size, chunk in zip(grid.shape, chunk_shape))
    for start in product(*starts):
        shape = tuple(min(chunk, size - offset) for offset, chunk, size in zip(
            start, chunk_shape, grid.shape,
        ))
        slices = tuple(slice(offset, offset + size) for offset, size in zip(start, shape))

        chunk_start = np.asarray(start) * grid.spacing
        lower = chunk_start - padding
        upper = chunk_start + np.asarray(shape) * grid.spacing + padding
        center = (lower + upper) / 2
        radius = np.nextafter(np.max((upper - lower) / 2), np.inf)
        candidates = np.asarray(
            observation_tree.query_ball_point(center, radius, p=np.inf), dtype=int,
        )
        locations = observation_tree.data[candidates]  # May need observations? Is .data correct?
        # Why do we need this additional filter?
        inside = np.all((locations >= lower) & (locations <= upper), axis=1)
        indices = np.sort(candidates[inside])
        yield GridChunk(slices, shape, indices)


def _find_optimal_chunk_shape(
        padding: tuple[float, ...],
        grid: GridSpec,
        observation_tree: cKDTree,
) -> tuple[int, ...]:
    """Choose among a small set of sizes without constructing candidate chunks."""
    shape = np.asarray(grid.shape)
    extent = shape * grid.spacing
    n_grid = float(np.prod(shape))
    padding_cells = np.maximum(np.asarray(padding) / grid.spacing, 1.0)
    ratios = padding_cells / padding_cells[0]

    # `c_overhead` represents the overhead related to constructing each chunk,
    # which in practice is dominated by the spatial query: query_ball_point.
    # The total overhead depends on the number of observations, but the cKDTree
    # ensures efficient spatial queries, so the overhead is sub-linear in nature,
    # most likely proportional to log(#observations) instead. For simplicity,
    # we use a fixed constant, determined by
    #   `examples/estimate_grid_partition_overhead.py`.
    C_OVERHEAD = 3.3e-05
    # Median seconds per unit of work, determined by `examples/estimate_kriging_timing.py`.
    C_COV_OBS = 7.415536e-09
    C_SOLVE = 9.126883e-12
    C_CROSS_COV = 8.381320e-09

    def _chunk_shape(cx: float) -> tuple[int, ...]:
        chunk_shape = (cx * ratios).round().astype(int)
        chunk_shape = np.clip(chunk_shape, 1, grid.shape)
        return tuple(int(size) for size in chunk_shape)

    def _estimate_time(chunk_shape: tuple[int, ...]) -> float:
        n_chunks = float(np.prod(np.ceil(shape / chunk_shape)))
        padded_extent = np.minimum(
            np.asarray(chunk_shape) * grid.spacing + 2 * np.asarray(padding), extent,
        )
        n_obs = observation_tree.n * float(np.prod(padded_extent / extent))
        return (
            n_chunks * (C_OVERHEAD + C_COV_OBS * n_obs**2 + C_SOLVE * n_obs**3)
            + C_CROSS_COV * n_obs * n_grid
        )

    max_x_size = float(np.max(shape / ratios))
    candidates = [grid.shape]
    for x_size in np.geomspace(1.0, max_x_size, 16):
        # Each axis can use the proposed chunk size or span the full grid.
        proposed_shape = _chunk_shape(x_size)
        sizes_by_axis = zip(proposed_shape, grid.shape)
        candidates.extend(product(*sizes_by_axis))

    # Preserve insertion order so the full grid wins ties.
    unique_shapes = dict.fromkeys(candidates)
    return min(unique_shapes, key=_estimate_time)


def _find_padding(
        variogram: Covariance,
        max_padding: tuple[float, ...],
        *,
        corr_threshold: float,
        padding_factor: float,
) -> tuple[float, ...]:
    ndim = len(max_padding)
    if padding_factor == 0:
        return (0.0,) * ndim
    origin = np.zeros((1, ndim))

    if variogram.corr_matrix(origin, origin)[0, 0] <= corr_threshold:
        return (0.0,) * ndim

    if ndim == 1:
        # In 1D, find the distance at which the correlation drops to the threshold.
        def corr_diff(distance: float) -> float:
            return float(variogram.corr_matrix(np.array([[distance]]), origin)[0, 0]) - corr_threshold

        limit, = max_padding
        width = limit if corr_diff(limit) >= 0 else brentq(corr_diff, 0.0, limit)
        return (min(padding_factor * width, limit),)

    # In 2D and 3D, sample progressively smaller meshes centered at the origin.
    # For each axis, keep the largest absolute offset whose correlation meets the threshold.
    #
    # This is not computationally efficient, but it is simple and can be extended to
    # non-stationary variograms without too much additional complexity.
    #
    # If this becomes a computational bottleneck, more sophisticated sampling strategies
    # can be employed.
    #
    # A narrow, rotated correlation contour can fall between sampled directions,
    # causing padding to be underestimated.
    nodes = np.linspace(-1., 1., 11)
    mesh = np.stack(np.meshgrid(*[nodes] * ndim, indexing='ij'), axis=-1).reshape(-1, ndim)
    widths = np.zeros(ndim)
    half_span = max(max_padding)
    while half_span > 0:
        points = mesh * half_span
        inside = variogram.corr_matrix(points, origin)[:, 0] >= corr_threshold
        widths = np.maximum(widths, np.abs(points[inside]).max(axis=0))
        # A smaller origin-centered mesh cannot improve a width beyond its half-span.
        if np.all(widths >= np.minimum(half_span, max_padding)) or half_span <= 1e-12:
            break
        half_span *= 0.98
    return tuple(np.minimum(padding_factor * widths, max_padding))
