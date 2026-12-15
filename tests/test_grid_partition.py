import platform

import numpy as np
import pytest

if platform.python_implementation() == 'PyPy':
    pytest.skip('Kriging requires SciPy, which is unavailable on PyPy', allow_module_level=True)

from gaussianfft._kriging.grid_partition import AutoNeighborhood, FixedNeighborhood, GridPartition, _find_padding
from gaussianfft._kriging.grid_spec import GridSpec
from gaussianfft._kriging.observation_data import ObservationData
from gaussianfft._kriging.variogram import Variogram


@pytest.fixture
def observations():
    locations = np.array([[0, 0], [4, 4], [5, 5], [9, 9], [-10, 0]]) + 0.5
    return ObservationData(locations, np.zeros(5), np.zeros(5))


def test_no_neighborhood_yields_full_grid(observations):
    grid = GridSpec((10, 10), (1.0, 1.0))
    chunks = list(GridPartition(None, observations, None).partitions(grid))

    assert len(chunks) == 1
    assert chunks[0].shape == grid.shape
    assert chunks[0].slices == (slice(0, 10), slice(0, 10))
    np.testing.assert_array_equal(chunks[0].observation_indices, np.arange(5))


def test_zero_padding_uses_only_observations_in_each_chunk(observations):
    grid = GridSpec((10, 10), (1.0, 1.0))
    neighborhood = FixedNeighborhood((5, 5), (0.0, 0.0))
    chunks = list(GridPartition(neighborhood, observations, None).partitions(grid))

    assert len(chunks) == 4
    assert all(chunk.shape == (5, 5) for chunk in chunks)
    for chunk, expected in zip(chunks, ([0, 1], [], [], [2, 3])):
        np.testing.assert_array_equal(chunk.observation_indices, expected)


def test_large_padding_uses_all_observations_in_each_chunk(observations):
    grid = GridSpec((10, 10), (1.0, 1.0))
    neighborhood = FixedNeighborhood((5, 5), (100.0, 100.0))
    chunks = list(GridPartition(neighborhood, observations, None).partitions(grid))

    assert len(chunks) == 4
    for chunk in chunks:
        np.testing.assert_array_equal(chunk.observation_indices, np.arange(5))


def test_geomspaced_observations_give_uneven_observation_indices():
    locations = np.geomspace(1.0, 100.0, 9)[:, None] + 0.5
    obs = ObservationData(locations, np.zeros(9), np.zeros(9))
    grid = GridSpec((101,), (1.0,))
    neighborhood = FixedNeighborhood((25,), (0.0,))
    chunks = list(GridPartition(neighborhood, obs, None).partitions(grid))

    assert len(chunks) == 5
    for chunk, expected in zip(chunks, ([0, 1, 2, 3, 4, 5], [6], [7], [], [8])):
        np.testing.assert_array_equal(chunk.observation_indices, expected)


def test_auto_yields_intermediate_sized_chunks():
    grid = GridSpec((100, 100), (10.0, 10.0))
    locations = np.random.default_rng(42).uniform(0.0, 990.0, size=(200, 2))
    obs = ObservationData(locations, np.zeros(200), np.zeros(200))
    variogram = Variogram.from_parameters('matern52', main_range=200.0, perp_range=100.0)
    chunks = list(GridPartition(AutoNeighborhood(), obs, variogram).partitions(grid))

    assert 1 < len(chunks) < 100
    assert all(np.prod(chunk.shape) > 1 for chunk in chunks)
    assert sum(np.prod(chunk.shape) for chunk in chunks) == np.prod(grid.shape)


def test_auto_spans_heavily_padded_axes_on_thin_rotated_grid():
    grid = GridSpec((1000, 1000, 2), (1., 1., 1.))
    locations = np.random.default_rng(42).uniform(0., grid.shape, size=(3000, 3))
    obs = ObservationData(locations, np.zeros(3000), np.full(3000, 0.01))
    variogram = Variogram.from_parameters('spherical', 500., 60., 5., azimuth=60.)
    chunks = list(GridPartition(AutoNeighborhood(), obs, variogram).partitions(grid))

    assert 1 < len(chunks) < 100
    assert all(chunk.shape[1:] == grid.shape[1:] for chunk in chunks)
    assert sum(chunk.shape[0] for chunk in chunks) == grid.shape[0]


@pytest.mark.parametrize('caps', [(500., 500.), (5., 500.)])
def test_padding_projects_rotated_correlation_contour(caps):
    model = Variogram.from_parameters('exponential', 100., 10., azimuth=17.)
    angle = np.deg2rad(17.)
    widths = (
        np.hypot(100 * np.cos(angle), 10 * np.sin(angle)),
        np.hypot(100 * np.sin(angle), 10 * np.cos(angle)),
    )
    actual = _find_padding(model, caps, corr_threshold=np.exp(-3.), padding_factor=1.5)
    np.testing.assert_allclose(actual, np.minimum(np.multiply(1.5, widths), caps), rtol=0.05)
    assert np.all(np.asarray(actual) <= caps)


def test_padding_projects_dipped_correlation_contour():
    model = Variogram.from_parameters('exponential', 100., 20., 5., dip=31.)
    angle = np.deg2rad(31.)
    widths = (
        np.hypot(100 * np.cos(angle), 5 * np.sin(angle)),
        20.,
        np.hypot(100 * np.sin(angle), 5 * np.cos(angle)),
    )

    actual = _find_padding(model, (500., 500., 500.), corr_threshold=np.exp(-3.), padding_factor=1.5)
    np.testing.assert_allclose(actual, np.multiply(1.5, widths), rtol=0.05)


def test_padding_refines_when_only_origin_passes_on_initial_mesh():
    model = Variogram.from_parameters('exponential', 1.)
    widths = _find_padding(model, (1e4, 1e4), corr_threshold=np.exp(-3.), padding_factor=1.5)
    np.testing.assert_allclose(widths, (1.5, 1.5), rtol=0.02)


@pytest.mark.parametrize(('limit', 'expected'), [(200., 150.), (120., 120.)])
def test_1d_padding_expands_correlation_width_up_to_extent(limit, expected):
    model = Variogram.from_parameters('exponential', 100.)
    actual = _find_padding(model, (limit,), corr_threshold=np.exp(-3.), padding_factor=1.5)
    np.testing.assert_allclose(actual, (expected,))


def test_grid_spec_uses_implicit_zero_origin():
    grid = GridSpec((2, 2), (2., 4.))
    np.testing.assert_array_equal(grid.coordinates(), [[1., 2.], [1., 6.], [3., 2.], [3., 6.]])
    assert not hasattr(grid, 'origin')
    with pytest.raises(TypeError, match='origin'):
        GridSpec((2, 2), (2., 4.), origin=np.ones(2))


def test_thin_3d_edge_chunk_uses_parent_cell_centers():
    grid = GridSpec((2, 3, 2), (1., 0.3, 3.))
    obs = ObservationData([[0.5, 0.75, 1.5]], [1.], [0.])
    neighborhood = FixedNeighborhood((2, 2, 2), (0., 0., 0.))
    _, edge = GridPartition(neighborhood, obs, None).partitions(grid)
    centers = grid.coordinates().reshape(*grid.shape, 3)
    np.testing.assert_array_equal(grid.coordinates(edge.slices), centers[edge.slices].reshape(-1, 3))
    np.testing.assert_array_equal(edge.observation_indices, [0])
