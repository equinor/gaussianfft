from __future__ import annotations
from collections.abc import Callable

from ._version import __version__
from enum import Enum
from importlib.util import find_spec
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from gaussianfft._kriging.api import KrigingType

if find_spec("numpy") is None:
    raise ImportError("gaussianfft requires NumPy to be installed")

import gaussianfft._platform  # noqa: F401  (sets up DLL paths before loading C extension)

from _gaussianfft import Variogram, advanced, quote, simulate, simulation_size
from _gaussianfft import variogram as _c_variogram

from ._rng import seed


class VariogramType(Enum):
    GAUSSIAN = 'gaussian'
    EXPONENTIAL = 'exponential'
    GENERAL_EXPONENTIAL = 'general_exponential'
    SPHERICAL = 'spherical'
    MATERN_32 = 'matern32'
    MATERN_52 = 'matern52'
    MATERN_72 = 'matern72'
    CONSTANT = 'constant'


def variogram(type, *args, **kwargs):
    if isinstance(type, Enum):
        type = type.value
    return _c_variogram(type, *args, **kwargs)


def nonstationary_variogram(
    type_: str,
    main_range: float,
    perp_range: float = -1.0,
    depth_range: float = -1.0,
    *,
    azimuth_callable: Callable[[np.ndarray], np.ndarray] | None = None,
    gridded_azimuth_values: np.ndarray | None = None,
    gridded_azimuth_spacing: tuple[float, ...] | None = None,
    dip: float = 0.0,
    power: float = 1.5,
    # Advanced settings. Should perhaps hide if good defaults are found
    n_bins: int = 100,
    shared_noise: bool = False,
):
    from gaussianfft._kriging.nonstationary_variogram import (
        create_nonstationary_variogram,
    )
    return create_nonstationary_variogram(
        type_, main_range, perp_range, depth_range,
        azimuth_callable=azimuth_callable,
        gridded_azimuth_values=gridded_azimuth_values,
        gridded_azimuth_spacing=gridded_azimuth_spacing,
        dip=dip,
        power=power,
        n_bins=n_bins,
        shared_noise=shared_noise,
    )


__all__ = [
    'variogram', 'nonstationary_variogram', 'simulate', 'seed', 'advanced', 'simulation_size',
    'quote', 'Variogram', 'VariogramType', 'util',
    'conditional_simulate', 'predict',
    '__version__',
]


def conditional_simulate(
        variogram,
        grid_shape: tuple[int, ...],
        grid_spacing: tuple[float, ...],
        obs_locations: np.ndarray,
        obs_values: np.ndarray,
        obs_uncertainties: np.ndarray,
        *,
        simple_kriging_mean: float = 0.0,
        n: int = 1,
        method: 'KrigingType' = 'simple',
        use_neighborhood: bool = False,
        neighborhood_padding_factor: float | None = None,
        ord_kriging_max_obs_gls: int = 2000,
) -> list[np.ndarray]:
    """Simulate Gaussian fields conditioned on observations.

    Args:
        variogram: Stationary or nonstationary covariance model, created via ``variogram``
            or ``nonstationary_variogram``.
        grid_shape: Cell counts along the active axes in x, y, z order (1 to 3 axes).
        grid_spacing: Cell width along each axis; the first center is half a cell from zero.
        obs_locations: (N, D) physical coordinates for N observations in D dimensions.
            Locations must lie within the grid, including its outer faces.
        obs_values: (N,) observed field values, in the same order as the locations.
        obs_uncertainties: (N,) observation error standard deviations; zero means exact.
        simple_kriging_mean: Known constant field mean; ignored for ordinary kriging.
        n: Number of realizations to generate.
        method: ``'simple'`` for a known mean or ``'ordinary'`` for an estimated mean.
        use_neighborhood: Use automatic local neighborhoods for the kriging correction
            instead of all observations. Required if the problem size is too large to
            handle globally.
        neighborhood_padding_factor: Multiplier for the estimated per-axis correlation
            widths. None uses 2.0; zero adds no padding. Ignored unless use_neighborhood is true.
        ord_kriging_max_obs_gls: Maximum observation count for generalized least-squares
            mean estimation in ordinary kriging. Above it (or if zero), use weighted least squares.

    Returns:
        A list of ``n`` arrays, each with shape ``grid_shape``.
    """
    if len(grid_shape) != len(grid_spacing):
        raise ValueError("grid_spacing must have the same length as grid_shape")
    from gaussianfft._kriging import api
    return api.simulate(
        variogram, grid_shape, grid_spacing, obs_locations, obs_values, obs_uncertainties,
        mean=simple_kriging_mean, n_sim=n, method=method,
        chunk_shape='auto' if use_neighborhood else None, max_obs_gls=ord_kriging_max_obs_gls,
        neighborhood_padding_factor=neighborhood_padding_factor,
    )


def predict(
        variogram,
        grid_shape: tuple[int, ...],
        grid_spacing: tuple[float, ...],
        obs_locations: np.ndarray,
        obs_values: np.ndarray,
        obs_uncertainties: np.ndarray,
        *,
        simple_kriging_mean: float = 0.0,
        method: 'KrigingType' = 'simple',
        calculate_stddev: bool = False,
        use_neighborhood: bool = False,
        neighborhood_padding_factor: float | None = None,
        ord_kriging_max_obs_gls: int = 2000,
) -> tuple[np.ndarray, np.ndarray | None]:
    """Predict the field at grid cell centers by kriging.

    Args:
        variogram: Stationary or nonstationary covariance model, created via ``variogram``
            or ``nonstationary_variogram``.
        grid_shape: Cell counts along the active axes in x, y, z order (1 to 3 axes).
        grid_spacing: Cell width along each axis; the first center is half a cell from zero.
        obs_locations: (N, D) physical coordinates for N observations in D dimensions.
            Locations may lie outside the prediction grid.
        obs_values: (N,) observed field values, in the same order as the locations.
        obs_uncertainties: (N,) observation error standard deviations; zero means exact.
        simple_kriging_mean: Known constant field mean; ignored for ordinary kriging.
        method: ``'simple'`` for a known mean or ``'ordinary'`` for an estimated mean.
        calculate_stddev: Also compute the prediction standard deviation at each cell.
        use_neighborhood: Use automatic local neighborhoods instead of all observations.
        neighborhood_padding_factor: Multiplier for the estimated per-axis correlation
            widths. None uses 2.0; zero adds no padding. Ignored unless use_neighborhood is true.
        ord_kriging_max_obs_gls: Maximum observation count for generalized least-squares
            mean estimation in ordinary kriging. Above it (or if zero), use weighted least squares.

    Returns:
        A ``(mean, stddev)`` pair with arrays of shape ``grid_shape``.
        ``stddev`` is ``None`` unless ``calculate_stddev`` is true.
    """
    if len(grid_shape) != len(grid_spacing):
        raise ValueError("grid_spacing must have the same length as grid_shape")
    from gaussianfft._kriging import api
    return api.predict(
        variogram, grid_shape, grid_spacing, obs_locations, obs_values, obs_uncertainties,
        mean=simple_kriging_mean, method=method, calculate_stddev=calculate_stddev,
        chunk_shape='auto' if use_neighborhood else None, max_obs_gls=ord_kriging_max_obs_gls,
        neighborhood_padding_factor=neighborhood_padding_factor,
    )
