from __future__ import annotations

from typing import Literal, Union

import gaussianfft
from gaussianfft._kriging.covariance import Covariance
from gaussianfft._kriging.grid_spec import GridSpec
from gaussianfft._kriging.kriging_toolkit import OrdinaryKriging, SimpleKriging
from gaussianfft._kriging.observation_data import ObservationData
from gaussianfft._kriging.variogram import Variogram
from gaussianfft._kriging.grid_partition import AutoNeighborhood, FixedNeighborhood


KrigingType = Literal["simple", "ordinary"]
AnyVariogram = Union[gaussianfft.Variogram, Covariance]


def _as_covariance(variogram: AnyVariogram) -> Covariance:
    """Pass a Covariance through; wrap a ``gaussianfft.Variogram`` in Variogram."""
    if isinstance(variogram, Covariance):
        return variogram
    return Variogram(variogram)


def _build_kriging(
    method: KrigingType, mean: float,
    chunk_shape: tuple[int, ...] | None | Literal['auto'],
    padding_range: tuple[float, ...] | None,
    max_obs_gls: int,
    neighborhood_padding_factor: float | None,
):
    if chunk_shape == 'auto':
        neighborhood = (AutoNeighborhood() if neighborhood_padding_factor is None
                        else AutoNeighborhood(padding_factor=neighborhood_padding_factor))
    elif chunk_shape is None:
        neighborhood = None
    else:
        if padding_range is None:
            raise ValueError(
                "padding_range must be specified when chunk_shape is not None or 'auto'"
            )
        neighborhood = FixedNeighborhood(chunk_shape, padding_range)
    if method == 'simple':
        return SimpleKriging(mean=mean, neighborhood=neighborhood)
    if method == 'ordinary':
        return OrdinaryKriging(neighborhood=neighborhood, max_obs_gls=max_obs_gls)
    raise ValueError(
        f"Unknown kriging method: {method!r}. Choose from 'simple' or 'ordinary'"
    )


def predict(
        variogram: AnyVariogram,
        grid_shape: tuple[int, ...],
        grid_spacing: tuple[float, ...],
        obs_locations,
        obs_values,
        obs_uncertainties,
        *,
        method: KrigingType = 'simple',
        mean: float = 0.0,
        calculate_stddev=False,
        chunk_shape: tuple[int, ...] | None | Literal['auto'] = None,
        padding_range: tuple[float, ...] | None = None,
        max_obs_gls: int = 2000,
        neighborhood_padding_factor: float | None = None,
):
    """Predict at cell centers of a grid with lower faces at zero, in x, y, z order."""
    grid = GridSpec(grid_shape, grid_spacing)
    obs = ObservationData(obs_locations, obs_values, obs_uncertainties)
    estimator = _build_kriging(method, mean, chunk_shape, padding_range, max_obs_gls, neighborhood_padding_factor)
    return estimator.predict(grid, obs, _as_covariance(variogram), calculate_stddev=calculate_stddev)


def simulate(
        variogram: AnyVariogram,
        grid_shape: tuple[int, ...],
        grid_spacing: tuple[float, ...],
        obs_locations,
        obs_values,
        obs_uncertainties,
        *,
        method: KrigingType = 'simple',
        mean: float = 0.0,
        n_sim=1,
        chunk_shape: tuple[int, ...] | None | Literal['auto'] = None,
        padding_range: tuple[float, ...] | None = None,
        max_obs_gls: int = 2000,
        neighborhood_padding_factor: float | None = None,
):
    """Simulate at cell centers of a grid with lower faces at zero, in x, y, z order."""
    grid = GridSpec(grid_shape, grid_spacing)
    obs = ObservationData(obs_locations, obs_values, obs_uncertainties)
    estimator = _build_kriging(
        method, mean, chunk_shape, padding_range, max_obs_gls, neighborhood_padding_factor
    )
    return estimator.simulate(grid, obs, _as_covariance(variogram), n_sim=n_sim)
