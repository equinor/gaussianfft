"""Parameterized, headless companion to example_nonstationary.py."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import sys
import tempfile
from typing import Callable
import time
import numpy as np


VARIOGRAM_TYPES = (
    "spherical", "exponential", "gaussian", "general_exponential",
    "matern32", "matern52", "matern72",
)
OUTPUT_FILES = (
    "nonstationary_grid.roff",
    "nonstationary_uncond.roff",
    "nonstationary_pred.roff",
    "nonstationary_cond.roff",
    "obs_points.rms_attr",
    "plot.png",
)


@dataclass(frozen=True)
class SimulationConfig:
    variogram_type: str
    shape: tuple[int, int, int]
    field_size: tuple[float, float, float]
    dip: float
    power: float
    main_range: float
    perp_range: float
    depth_range: float
    use_obs_conditioning: int
    use_random_obs_locations: int
    n_observations: int
    obs_uncertainty: float
    use_kriging_neigbourhood: bool
    azimuth_map: str
    use_azimuth_function: bool
    azimuth_function_name: str
    azimuth_value: float
    output_directory: str
    n_bins: int = 36
    seed: int = 872627

    @property
    def spacing(self) -> tuple[float, ...]:
        return tuple(size / count for size, count in zip(self.field_size, self.shape))

    def validate(self) -> None:
        if self.variogram_type not in VARIOGRAM_TYPES:
            raise ValueError("Select a supported variogram type.")
        if len(self.shape) != 3 or any(
            not isinstance(n, int) or isinstance(n, bool) or n < 1 for n in self.shape
        ):
            raise ValueError("nx, ny and nz must be positive integers.")
        if self.shape[1] == 1 and self.shape[2] > 1:
            raise ValueError("x-z slices (ny = 1 and nz > 1) are not supported.")
        if len(self.field_size) != 3 or any(
            not np.isfinite(size) or size <= 0 for size in self.field_size
        ):
            raise ValueError("Field sizes must be positive finite numbers.")
        if not np.isfinite(self.dip) or not -90.0 <= self.dip <= 90.0:
            raise ValueError("Dip must be between -90 and 90 degrees.")
        if any(not np.isfinite(r) or r <= 0 for r in (
            self.main_range, self.perp_range, self.depth_range,
        )):
            raise ValueError("All three ranges must be positive finite numbers.")
        if (
            not isinstance(self.n_observations, int)
            or isinstance(self.n_observations, bool)
            or not 1 <= self.n_observations <= np.prod(self.shape)
        ):
            raise ValueError("Observation count must be between 1 and the number of cells.")
        if not isinstance(self.n_bins, int) or self.n_bins < 1:
            raise ValueError("n_bins must be a positive integer.")
        if not isinstance(self.seed, int) or not 0 <= self.seed < 2**32 - 987393:
            raise ValueError("Seed is outside the supported range.")
        if self.azimuth_map and not Path(self.azimuth_map).is_file():
            raise ValueError(f"Azimuth map does not exist: {self.azimuth_map}")
        if self.use_azimuth_function:
            valid_function_names = ["non_constant", "constant"]
            if not (self.azimuth_function_name.strip() in valid_function_names):
                raise ValueError(f"Azimuth function name must be one of these: {valid_function_names}")
        if not self.output_directory.strip():
            raise ValueError("Select an output directory.")
        output = Path(self.output_directory)
        if output.exists() and not output.is_dir():
            raise ValueError("The output path is not a directory.")


@dataclass
class SimulationResult:
    unconditional: np.ndarray
    prediction: np.ndarray
    conditioned: np.ndarray
    azimuth: np.ndarray
    obs_locations: np.ndarray
    obs_values: np.ndarray
    spacing: np.ndarray

    def save(self, path: Path) -> None:
        np.savez(
            path,
            unconditional=self.unconditional,
            prediction=self.prediction,
            conditioned=self.conditioned,
            azimuth=self.azimuth,
            obs_locations=self.obs_locations,
            obs_values=self.obs_values,
            spacing=self.spacing,
        )


    @classmethod
    def load(cls, path: Path) -> SimulationResult:
        if path.exists():
            with np.load(path, allow_pickle=False) as data:
                return cls(**{name: data[name] for name in cls.__dataclass_fields__})


def analytic_azimuth(locations: np.ndarray) -> np.ndarray:
    x, y = locations[:, 0], locations[:, 1]
    return (np.degrees(np.arctan2(y * y - x * x, 2 * x * y)) + 90.0) % 360.0

def constant_azimuth(locations: np.ndarray, azimuth_value: float=60.0) -> np.ndarray:
    angle = np.zeros(locations.shape[0], dtype=np.float32)
    angle[:] = azimuth_value
    return angle


def draw_observations(
    field: np.ndarray, spacing: tuple[float, ...], count: int, seed: int,
) -> tuple[np.ndarray, np.ndarray, int]:
    rng = np.random.default_rng(seed)
    flat_indices = rng.choice(field.size, size=count, replace=False)
    indices = np.column_stack(np.unravel_index(flat_indices, field.shape))
    return (indices + 0.5) * spacing, field[tuple(indices.T)].copy(), count

def draw_wells_and_observations(
        field:np.ndarray, spacing: tuple[float,...], nwells: int, seed: int,
)->tuple[np.ndarray, np.ndarray, int]:
    (dx, dy, dz) = spacing
    (nx, ny, nz) = field.shape
    rng = np.random.default_rng(seed)
    flat_indices = rng.choice(nx*ny, size=nwells, replace=False)
    nobs = flat_indices.size * nz
    well_index_j = (flat_indices/nx).astype(np.int32)
    well_index_i = flat_indices - well_index_j * nx 
    values = np.zeros(nobs, dtype=np.float32)
    nwells = len(well_index_i)
    assert nwells == len(well_index_j)
    locations = np.zeros((nobs,3), dtype=np.float32)
    obs_number = 0
    for well_number in range(nwells):
        i = well_index_i[well_number]
        j = well_index_j[well_number]
        for k in range(nz):
            values[obs_number] = field[i,j,k]
            locations[obs_number,0] = (i + 0.5 ) * dx
            locations[obs_number,1] = (j + 0.5 ) * dy
            locations[obs_number,2] = (k + 0.5 ) * dz
            obs_number += 1
    assert nobs == obs_number
    print(f"nobs: {nobs}")
    return locations, values.copy(), nobs

def draw_results(figure, result: SimulationResult,
        layer: int = 0,
        use_obs: int = 1,
        show_obs: int = 1
) -> None:
    figure.clear()
    nx, ny, nz = result.unconditional.shape
    dx, dy, dz = result.spacing
    extent = (0.0, nx * dx, 0.0, ny * dy)
    axes = figure.subplots(2, 3)
    azimuth_axes = axes[0, 0]
    image = azimuth_axes.imshow(
        result.azimuth.T, origin="lower", extent=extent,
        cmap='gist_rainbow', vmin=0.0, vmax=360.0,
    )
    mx, my = result.azimuth.shape
    sx, sy = max(1, mx // 16), max(1, my // 16)
    x, y = np.meshgrid(
        (np.arange(0, mx, sx) + 0.5) * extent[1] / mx,
        (np.arange(0, my, sy) + 0.5) * extent[3] / my,
        indexing="ij",
    )
    angle = np.radians(result.azimuth[::sx, ::sy])
    azimuth_axes.quiver(
        x, y, np.cos(angle), np.sin(angle), pivot="middle",
        headwidth=0, headlength=0, headaxislength=0, color="black",
    )
    azimuth_axes.set_title("Azimuth (degrees CCW from x)")
    figure.colorbar(image, ax=azimuth_axes)
    panels = (
        (axes[0, 1], result.unconditional, "Unconditional", layer),
        (axes[0, 2], result.prediction, "SK prediction", layer),
        (axes[1, 0], result.unconditional, "Unconditional", nz - 1),
        (axes[1, 1], result.conditioned, "Conditioned", layer),
        (axes[1, 2], result.prediction, "SK prediction", nz - 1),
    )
    for ax, field, title, k in panels:
        if field is not None:
            image = ax.imshow(
                field[:, :, k].T, origin="lower", extent=extent,
                cmap="RdBu_r", vmin=-3.0, vmax=3.0,
            )
            if use_obs and show_obs > 0:
                mask = np.isclose(
                    result.obs_locations[:, 2], (k + 0.5) * dz, rtol=0.0, atol=dz * 1e-8,
                )
                ax.plot(
                    result.obs_locations[mask, 0], result.obs_locations[mask, 1],
                    "ko", markersize=3,
                )
            ax.set_title(f"{title}, layer {k + 1}")
            figure.colorbar(image, ax=ax)
    for ax in axes.flat:
        ax.set_xlabel("x")
        ax.set_ylabel("y")
    figure.suptitle("Shared noise; simple kriging; dots = observations in this layer")
    figure.tight_layout()


def run_simulation(
    config: SimulationConfig, *, overwrite: bool = False,
    progress: Callable[[str], None] = print,
) -> SimulationResult:
    config.validate()
    output = Path(config.output_directory)
    existing = [name for name in OUTPUT_FILES if (output / name).exists()]
    if existing and not overwrite:
        raise FileExistsError("Output files already exist: " + ", ".join(existing))

    import gaussianfft as grf
    import xtgeo
    use_nonstationary_variogram = True
    if config.azimuth_map:
        progress(f"Reading azimuth map: {config.azimuth_map}")
        surface = xtgeo.surface_from_file(config.azimuth_map, fformat="irap_ascii")
        values = np.ma.asarray(surface.values)
        if np.any(np.ma.getmaskarray(values)) or not np.isfinite(values.data).all():
            raise ValueError("The azimuth map contains undefined or non-finite values.")
        # Match the example's RMS conversion and stretching over the requested field.
        azimuth = (90.0 - np.asarray(values) + 180.0) % 360.0
        model = grf.nonstationary_variogram(
            config.variogram_type,
            config.main_range, config.perp_range, config.depth_range,
            gridded_azimuth_values=azimuth,
            gridded_azimuth_spacing=(
                config.field_size[0] / azimuth.shape[0],
                config.field_size[1] / azimuth.shape[1],
            ),
            dip=config.dip, n_bins=config.n_bins, shared_noise=True, power=config.power,
        )
    elif config.use_azimuth_function:
        progress("Using the example's analytic azimuth function.")
        x, y = np.meshgrid(
            (np.arange(config.shape[0]) + 0.5) * config.spacing[0],
            (np.arange(config.shape[1]) + 0.5) * config.spacing[1],
            indexing="ij",
        )
        if config.azimuth_function_name == "non_constant":
            # Calculate the azimuth field for plotting
            azimuth = analytic_azimuth(np.column_stack((x.ravel(), y.ravel()))).reshape(
                config.shape[:2],
            )
            # Define nonstationary variogram
            model = grf.nonstationary_variogram(
                config.variogram_type,
                config.main_range, config.perp_range, config.depth_range,
                azimuth_callable=analytic_azimuth,
                dip=config.dip, n_bins=config.n_bins, shared_noise=True,power=config.power,
            )
        elif config.azimuth_function_name == "constant":
            # Calculate the azimuth field for plotting
            azimuth = constant_azimuth(np.column_stack((x.ravel(), y.ravel())),azimuth_value=config.azimuth_value).reshape(
                config.shape[:2],)
            # Define nonstationary variogram
            model = grf.nonstationary_variogram(
                config.variogram_type,
                config.main_range, config.perp_range, config.depth_range,
                azimuth_callable=constant_azimuth,
                dip=config.dip, n_bins=config.n_bins, shared_noise=True,power=config.power,
            )
        else:
            raise ValueError(f"Unknown azimuth function: {config.azimuth_function_name}")
        
    else:
        use_nonstationary_variogram=False
        # Calculate the azimuth field for plotting
        x, y = np.meshgrid(
            (np.arange(config.shape[0]) + 0.5) * config.spacing[0],
            (np.arange(config.shape[1]) + 0.5) * config.spacing[1],
            indexing="ij",
        )
        azimuth = constant_azimuth(np.column_stack((x.ravel(), y.ravel())),azimuth_value=config.azimuth_value).reshape(
            config.shape[:2],)

        # Use constant azimuth value and stationary variogram
        model = grf.variogram(
            config.variogram_type,
            config.main_range,
            config.perp_range,
            config.depth_range,
            azimuth=config.azimuth_value,
            dip=config.dip)

    unconditional= None
    prediction= None
    conditioned= None
    locations = None
    values = None
    progress(f"Simulating unconditional field: {config.shape}; spacing: {config.spacing}")
    grf.seed(config.seed)
    start = time.perf_counter()
    if not use_nonstationary_variogram:
        # Stationary variogram
        print(f"Use stationary variogram")

        # This simulate interface fails for stationary variograms
        #unconditional = grf.simulate(model,config.shape, config.spacing)

        # Use this interface for simulate for stationary variograms
        unconditional = grf.simulate(model,
            config.shape[0], config.spacing[0],
            config.shape[1], config.spacing[1],
            config.shape[2], config.spacing[2]).reshape(config.shape, order='F')
    else:
        # Non-stationary variogram
        print(f"Use non-stationary variogram")
        # This interface to simulate with nonstationary variogram fails
        #unconditional = grf.simulate(model, config.shape, config.spacing)

        # This interface (simulate from variogram object) should work
        unconditional = model.simulate(config.shape, config.spacing)
    print(f'Unconditional simulation time: {time.perf_counter() - start:.2f} s')

    if config.use_random_obs_locations:
        # Draw observation positions randomly for each individual observation
        locations, values, nobs = draw_observations(
            unconditional, config.spacing, config.n_observations, config.seed,
        )
    else:
        # Draw well location and define vertical synthetic wells with observations
        # extracted from an unconditional observation
        nwells = int(config.n_observations/config.shape[2])
        locations, values, nobs = draw_wells_and_observations(
            unconditional, config.spacing, nwells, config.seed,
        )

    if config.use_obs_conditioning:
        uncertainties = np.full(nobs, config.obs_uncertainty)
        progress(f"Predicting with {len(values)} observations (simple kriging).")
        start = time.perf_counter()
        prediction, _ = grf.predict(
            model, config.shape, config.spacing, locations, values,
            uncertainties,
            use_neighborhood=config.use_kriging_neigbourhood,
        )
        print(f'Prediction time: {time.perf_counter() - start:.2f} s')

        progress("Simulating conditioned field.")
        grf.seed(config.seed + 987393)
        start = time.perf_counter()
        if not use_nonstationary_variogram:
            # Use stationary variogram
            print(f"Use stationary variogram")
            conditioned, = grf.conditional_simulate(
                model, config.shape, config.spacing,
                locations, values, uncertainties,
                use_neighborhood=config.use_kriging_neigbourhood,
            )
        else:
            # Use non-stationary variogram
            print(f"Use non-stationary variogram")
            conditioned, = grf.conditional_simulate(
                model, config.shape, config.spacing,
                locations, values, uncertainties,
                use_neighborhood=config.use_kriging_neigbourhood,
            )
        print(f'Conditional simulation time: {time.perf_counter() - start:.2f} s')
    else:
        prediction = np.zeros(unconditional.shape, dtype=np.float32)
        conditioned = unconditional.copy()

    result = SimulationResult(
        unconditional, prediction, conditioned, azimuth,
        locations, values, np.asarray(config.spacing),
    )

    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".nonstationary-", dir=output) as temporary:
        staging = Path(temporary)
        progress("Writing grid, properties, observation points and plot.")
        grid = xtgeo.create_box_grid(config.shape, increment=config.spacing)
        grid.to_file(staging / OUTPUT_FILES[0], fformat="roff")
        for field, name, filename in (
            (unconditional, "nonstat_uncond", OUTPUT_FILES[1]),
            (prediction, "nonstat_pred", OUTPUT_FILES[2]),
            (conditioned, "nonstat_cond", OUTPUT_FILES[3]),
        ):
            if field is not None:
                prop = xtgeo.GridProperty(
                    ncol=config.shape[0], nrow=config.shape[1], nlay=config.shape[2],
                    name=name, values=field,
                )
                prop.to_file(staging / filename, fformat="roff")
        if config.use_obs_conditioning:
            points = xtgeo.Points(
                values=np.column_stack((locations, values)).tolist(),
                attributes={"Value": "float"},
            )
            points.to_file(staging / OUTPUT_FILES[4], fformat="rms_attr", attributes=True)
        figure = Figure(figsize=(14, 9))
        FigureCanvasAgg(figure)
        draw_results(figure, result, use_obs=config.use_obs_conditioning)
        figure.savefig(staging / OUTPUT_FILES[5], dpi=150)
        figure.clear()
        for filename in OUTPUT_FILES:
            if (staging / filename).exists():
                print(f"Write file: {output / filename}")
                (staging / filename).replace(output / filename)
    progress(f"Finished. Output directory: {output.resolve()}")
    return result


def main() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--result", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    data = json.loads(args.config.read_text())
    data["shape"] = tuple(data["shape"])
    data["field_size"] = tuple(data["field_size"])
    config = SimulationConfig(**data)
    result = run_simulation(
        config, overwrite=args.overwrite, progress=lambda message: print(message, flush=True),
    )
    result.save(args.result)


if __name__ == "__main__":
    main()
