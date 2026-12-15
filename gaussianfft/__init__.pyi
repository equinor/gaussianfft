from enum import Enum
from typing import Callable, Optional, Union, overload

from numpy import ndarray

from gaussianfft._kriging.api import AnyVariogram, KrigingType
from gaussianfft._kriging.nonstationary_variogram import NonstationaryVariogram

import advanced

Number = Union[int, float]

try:
    from typing import Literal

    # More precise type annotations is available in Python 3.8
    VARIOGRAM_TYPE = Literal[
        'gaussian', 'exponential', 'general_exponential',
        'spherical', 'matern32', 'matern52', 'matern72', 'constant'
    ]
except ImportError:
    # Fall back to generic string
    VARIOGRAM_TYPE = str


class VariogramType(Enum):
    GAUSSIAN = 'gaussian'
    EXPONENTIAL = 'exponential'
    GENERAL_EXPONENTIAL = 'general_exponential'
    SPHERICAL = 'spherical'
    MATERN_32 = 'matern32'
    MATERN_52 = 'matern52'
    MATERN_72 = 'matern72'
    CONSTANT = 'constant'


class Variogram(object):
    @overload
    def corr(self, dx: float, dy: float, dz: float) -> float:
        """Correlation function with distance as input for 1D, 2D, and 3D."""
        pass

    @overload
    def corr(self, dx: float, dy: float) -> float:...

    @overload
    def corr(self, dx: float) -> float:...

    def corr_array(self, points: ndarray, locations: ndarray) -> ndarray:
        """Return (N, M) float64 correlations for point sets of shapes (N, D) and (M, D)."""
        ...


"""
gaussianfft.variogram
"""


def variogram(
        type: Union[VARIOGRAM_TYPE, VariogramType],
        main_range: float,
        perp_range: Optional[float] = 0.0,
        depth_range: Optional[float] = 0.0,
        azimuth: Optional[float] = 0.0,
        dip: Optional[float] = 0.0,
        power: Optional[float] = 1.5,
) -> Variogram:
    """Factory function for creating a particular variogram. The variogram is always
defined in three directions, but for simulation in fewer dimensions than three,
only the corresponding number of directions are used.

Parameters
----------
type: string
    A string representing the type of variogram. The following types are supported:
    gaussian, exponential, general_exponential, spherical, matern32, matern52,
    matern72 and constant.
main_range: float
    Range of the variogram in the main direction.
perp_range, depth_range: floats, optional
    Parameters representing the range of the variogram in the two directions
    perpendicular to main_range. If any of these are zero, the default is to set
    the value to the same as main_range.
azimuth: float, optional
    Lateral orientation of the variogram in degrees. Default is 0.0.
dip: float, optional
    Dip direction of the variogram in degrees. Default is 0.0
power: float, optional
    Power of the exponent for the general_exponential variogram, which is the only
    variogram type this is used for. Default is 1.5.

Returns
-------
out: Variogram
    An instance of the class gaussianfft.Variogram.

Examples
--------
>>> import gaussianfft as grf
>>> grf.variogram('gaussian', 1000.0)

Specifying dip

>>> grf.variogram('matern52', 1000.0, dip=45.0)

Multiple directions

>>> grf.variogram('general_exponential', 1000.0, 500.0, 250.0, power=1.8)
"""
    pass


def nonstationary_variogram(
    type_: str,
    main_range: float,
    perp_range: float = -1.0,
    depth_range: float = -1.0,
    *,
    azimuth_callable: Optional[Callable[[ndarray], ndarray]] = None,
    gridded_azimuth_values: Optional[ndarray] = None,
    gridded_azimuth_spacing: Optional[tuple[float, ...]] = None,
    dip: float = 0.0,
    power: float = 1.5,
    n_bins: int = 100,
    shared_noise: bool = False,
) -> NonstationaryVariogram: ...


"""
gaussianfft.simulate
"""


@overload
def simulate(variogram: Variogram, nx: int, ny: int, nz: int, dx: float, dy: float, dz: float) -> ndarray:
    """
Simulates a Gaussian random field with the corresponding variogram in one, two or
three dimensions. The random generator seed may be set by using gaussianfft.seed.

Parameters
----------
variogram: Variogram
    An instance of gaussianfft.Variogram (see gaussianfft.variogram).
nx, ny, nz: int
    Grid size of the simulated field. Only nx is required. Setting ny and/or nz to
    a value less than or equal to 1 reduces the dimension. Default is ny = 1 and
    nz = 1.
dx, dy, dz: float
    Grid resolution in x, y and z directions. dx is always required. dy and dz are
    required if respectively ny and nz are greater than 1.

Returns
-------
out: numpy.ndarray
    One-dimensional array with the simulation result. Uses Fortran ordering if the
    simulation is multi-dimensional.

Examples
--------
>>> import gaussianfft as grf
>>> v = grf.variogram('gaussian', 250.0, 125.0)
>>> nx, dx = 10, 100.0
>>> z = grf.simulate(v, nx, dx)
>>> z
array([-1.29924289, -1.51172913, -1.2935657 , -0.80779427,  0.22217236,
        1.26740091,  0.66094991, -0.77396656,  0.01523847,  0.44392584])

Multi-dimensional simulation

>>> nx, ny = 100, 200
>>> dx, dy = 10.0, 5.0
>>> z = grf.simulate(v, nx, dx, ny, dy)
>>> z_np = z.reshape((nx, ny), order='F')
>>> z_np.shape
(100,200)
"""
    pass


@overload
def simulate(variogram: Variogram, nx: int, dx: float, ny: int, dy: float, nz: int, dz: float) -> ndarray:...


@overload
def simulate(variogram: Variogram, nx: int, dx: float, ny: int, dy: float) -> ndarray:...


@overload
def simulate(variogram: Variogram, nx: int, dx: float) -> ndarray:...


"""
gaussianfft.seed
"""


@overload
def seed(seed: int) -> None:
    """
Sets the field random generators' seed. If the field seed has not been set when calling
gaussianfft.simulate, it is set to the current time with second precision. Be wary of
the latter, in particular if gaussianfft is used in a parallel-processing context.

Examples
--------
>>> import gaussianfft
>>> gaussianfft.seed(123)
    """
    pass


@overload
def seed() -> int:
    """
Gets the starting simulation seed, unless NonstationaryVariogram.simulate() has been called with shared noise.
Throws RunTimeError if the seed has not been set yet.

Examples
--------
>>> import gaussianfft
>>> gaussianfft.seed(123)
>>> gaussianfft.seed()
123
    """
    pass


"""
gaussianfft.simulation_size
"""


@overload
def simulation_size(variogram: Variogram, nx: int, dx: float, ny: int, dy: float, nz: int, dz: float) -> tuple[int, int, int]: ...


@overload
def simulation_size(variogram: Variogram, nx: int, dx: float, ny: int, dy: float) -> tuple[int, int]:
    """
Function for determining the grid size after padding in order to assess the
complexity of the problem. Returns bindings to a vector with up to three elements
with the requested number of grid cells after padding. The actual FFT grid may be
larger for computational efficiency. Signature is the same as gaussianfft.simulate.

Examples
--------
>>> import gaussianfft as grf

>>> v = grf.variogram('spherical', 250.0, 125.0)
>>> nx, ny, dx, dy = 100, 100, 10.0, 10.0
>>> list(grf.simulation_size(v, nx, dx, ny, dy))
>>>[126, 113]
"""
    pass


@overload
def simulation_size(variogram: Variogram, nx: int, dx: float) -> tuple[int]: ...

"""
gaussianfft.quote
"""

def quote() -> str: ...


"""
gaussianfft.conditional_simulate
"""


def conditional_simulate(
        variogram: AnyVariogram,
        grid_shape: tuple[int, ...],
        grid_spacing: tuple[float, ...],
        obs_locations: ndarray,
        obs_values: ndarray,
        obs_uncertainties: ndarray,
        *,
        simple_kriging_mean: float = 0.0,
        n: int = 1,
        method: KrigingType = 'simple',
        use_neighborhood: bool = False,
        neighborhood_padding_factor: float | None = None,
        ord_kriging_max_obs_gls: int = 2000,
) -> list[ndarray]:
    """
Generates conditional Gaussian random field realizations using the selected kriging method.

Parameters
----------
variogram: Variogram
    Stationary or nonstationary covariance model for the field.
grid_shape: tuple of int
    Cell counts in x, y, z order, with 1 to 3 entries. Singleton axes are retained.
grid_spacing: tuple of float
    Cell widths along each axis. Cell i is centered at (i + 0.5) times its axis spacing.
obs_locations: ndarray
    Array of shape (N, ndims) with physical coordinates from zero to cell count
    times spacing, inclusive. When sampling the unconditional field, the nearest
    center value extends to the outer face along each axis.
obs_values: ndarray
    Array of shape (N,) with observed values.
obs_uncertainties: ndarray
    Array of shape (N,) with observation uncertainties (standard deviations).
simple_kriging_mean: float, optional
    Constant prior mean of the field (simple kriging only). Default is 0.0.
n: int, optional
    Number of realizations to generate. Default is 1.
method: {'simple', 'ordinary'}, optional
    Kriging method. Default is 'simple'.
use_neighborhood: bool, optional
    Approximate the kriging correction using common data neighborhoods with
    automatically chosen sizes and padding. Default is False (use all observations).
    Unconditional simulation remains global; only its correction is localized.
neighborhood_padding_factor: float, optional
    Non-negative, finite multiplier for the estimated per-axis correlation widths.
    None uses 2.0; zero adds no padding. Ignored unless use_neighborhood is True.
ord_kriging_max_obs_gls: int, optional
    Maximum observation count for ordinary-kriging GLS mean estimation.
    Default is 2000. Larger sets use diagonal-covariance WLS; zero forces WLS.
    Ignored for simple kriging.

Returns
-------
out: list of numpy.ndarray
    List of n conditional simulation arrays, each shaped (nx,), (nx, ny),
    or (nx, ny, nz) depending on dimensionality.
"""
    ...


"""
gaussianfft.predict
"""


def predict(
        variogram: AnyVariogram,
        grid_shape: tuple[int, ...],
        grid_spacing: tuple[float, ...],
        obs_locations: ndarray,
        obs_values: ndarray,
        obs_uncertainties: ndarray,
        *,
        simple_kriging_mean: float = 0.0,
        method: KrigingType = 'simple',
        calculate_stddev: bool = False,
        use_neighborhood: bool = False,
        neighborhood_padding_factor: float | None = None,
        ord_kriging_max_obs_gls: int = 2000,
) -> tuple[ndarray, Optional[ndarray]]:
    """
Returns the kriging mean and standard deviation over the grid.

Parameters
----------
variogram: Variogram
    Stationary or nonstationary covariance model for the field.
grid_shape: tuple of int
    Cell counts in x, y, z order, with 1 to 3 entries. Singleton axes are retained.
grid_spacing: tuple of float
    Cell widths along each axis. Cell i is centered at (i + 0.5) times its axis spacing.
obs_locations: ndarray
    Array of shape (N, ndims) with observation coordinates, which may lie outside the grid.
obs_values: ndarray
    Array of shape (N,) with observed values.
obs_uncertainties: ndarray
    Array of shape (N,) with observation uncertainties (standard deviations).
simple_kriging_mean: float, optional
    Constant prior mean of the field (simple kriging only). Default is 0.0.
method: {'simple', 'ordinary'}, optional
    Kriging method. Default is 'simple'.
calculate_stddev: bool, optional
    Whether to calculate the standard deviation. Default is False.
use_neighborhood: bool, optional
    Approximate kriging using common data neighborhoods with automatically chosen
    sizes and padding. Default is False (use all observations).
neighborhood_padding_factor: float, optional
    Non-negative, finite multiplier for the estimated per-axis correlation widths.
    None uses 2.0; zero adds no padding. Ignored unless use_neighborhood is True.
ord_kriging_max_obs_gls: int, optional
    Maximum observation count for ordinary-kriging GLS mean estimation.
    Default is 2000. Larger sets use diagonal-covariance WLS; zero forces WLS.
    Ignored for simple kriging. Ordinary standard deviations include global mean
    uncertainty under the full covariance model, also when WLS estimates the mean.

Returns
-------
out: tuple of (mean_field, stdev_field)
    Arrays shaped (nx,), (nx, ny), or (nx, ny, nz). stdev_field is None
    when calculate_stddev is False.
"""
    ...
