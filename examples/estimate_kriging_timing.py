"""
Estimate the three simple kriging costs used by the auto partitioner.
See `grid_partition.py` for how/where these costs are used.
"""

from time import perf_counter

import numpy as np
import scipy.linalg

from gaussianfft._kriging.kriging_utils import (
    _build_obs_cov_matrix,
    _cholesky_factor,
    build_cross_cov_matrix,
)
from gaussianfft._kriging.variogram import Variogram


def measure_costs(
    variogram: Variogram,
    obs_locations: np.ndarray,
    grid_coords: np.ndarray,
    obs_uncertainties: np.ndarray,
    residuals: np.ndarray,
) -> tuple[float, float, float]:
    """Time one uncached simple kriging prediction without standard deviations."""

    # Costs depend on the runtime environment. If OPENBLAS_NUM_THREADS,
    # OMP_NUM_THREADS or MKL_NUM_THREADS are set during kriging, then these
    # environment variables should ideally also be set before executing this
    # script.

    n_obs = len(obs_locations)
    start = perf_counter()
    cov = _build_obs_cov_matrix(variogram, obs_locations, obs_uncertainties)
    after_cov = perf_counter()
    factor = _cholesky_factor(cov)
    weights = scipy.linalg.cho_solve(factor, residuals)
    after_solve = perf_counter()
    cross_cov = build_cross_cov_matrix(variogram, grid_coords, obs_locations)
    prediction = cross_cov @ weights
    end = perf_counter()

    return (
        (after_cov - start) / n_obs**2,
        (after_solve - after_cov) / n_obs**3,
        (end - after_solve) / (n_obs * len(prediction)),
    )


def main() -> None:
    observation_counts = (500, 1000, 1500, 2000, 3000)
    n_grid = 4000
    repeats = 5
    rng = np.random.default_rng(42)
    variogram = Variogram.from_parameters("matern52", 300.0, 100.0, 50.0)
    medians = []

    print(f"{'N_obs':>6} {'C_COV_OBS':>14} {'C_SOLVE':>14} {'C_CROSS_COV':>14}")
    for n_obs in observation_counts:
        obs_locations = rng.uniform(0.0, 900.0, size=(n_obs, 3))
        grid_coords = rng.uniform(0.0, 900.0, size=(n_grid, 3))
        obs_uncertainties = np.full(n_obs, 0.1)
        residuals = rng.standard_normal(n_obs)
        args = variogram, obs_locations, grid_coords, obs_uncertainties, residuals

        measure_costs(*args)  # Warm up at each problem size.
        costs = np.median([measure_costs(*args) for _ in range(repeats)], axis=0)
        medians.append(costs)
        print(f"{n_obs:6d} {costs[0]:14.6e} {costs[1]:14.6e} {costs[2]:14.6e}")

    c_cov_obs, c_solve, c_cross_cov = np.median(medians, axis=0)
    print("\nMedian costs for grid_partition.py:")
    print(f"C_COV_OBS = {c_cov_obs:.6e}")
    print(f"C_SOLVE = {c_solve:.6e}")
    print(f"C_CROSS_COV = {c_cross_cov:.6e}")


if __name__ == "__main__":
    main()
