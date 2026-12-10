import gaussianfft as grf
import numpy as np
import pytest

def test_simulation_size_1d():
    v = grf.variogram('spherical', 100.0)
    a = grf.simulation_size(v, 100, 1.0)
    assert len(a) == 1
    assert a[0] == 201

def test_simulation_size_2d():
    v = grf.variogram('spherical', 2113.0, 997.0)
    a = grf.simulation_size(v, 132, 10.0, 657, 12.0)
    assert len(a) == 2
    assert a[0] == 406
    assert a[1] == 741

def test_simulation_size_3d_equal():
    v = grf.variogram('spherical', 1000.0, 1000.0, 1000.0)
    a = grf.simulation_size(v, 100, 10.0, 100, 10.0, 100, 10.0)
    assert len(a) == 3
    assert a[0] == 201
    assert a[1] == 201
    assert a[2] == 201

def test_simulation_size_3d_uneven():
    v = grf.variogram('spherical', 1000.0, 250.0, 125.0)
    a = grf.simulation_size(v, 507, 50.0, 305, 17.0, 103, 4.0)
    assert len(a) == 3
    assert a[0] == 528
    assert a[1] == 320
    assert a[2] == 135


@pytest.mark.parametrize(
    ("variogram_args", "grid_args", "expected"),
    [
        ((10.0, 2.0, 1.0, 45.0, 0.0), (100, 1.0), [111]),
        ((10.0, 2.0, 1.0, 45.0, 0.0), (100, 1.0, 100, 1.0), [111, 111]),
        ((10.0, 2.0, 1.0, 45.0, 0.0), (2, 1.0, 2, 1.0), [20, 20]),
        ((100.0, 20.0, 10.0, 0.0, 45.0), (100, 1.0, 100, 1.0), [201, 121]),
        ((100.0, 20.0, 10.0, 0.0, 45.0), (100, 1.0, 100, 1.0, 100, 1.0),
         [201, 121, 172]),
        ((2.0, 10.0, 1.0, 0.0, 0.0), (100, 1.0, 100, 1.0), [111, 111]),
    ],
)
def test_simulation_size_uses_axis_aligned_extents(variogram_args, grid_args, expected):
    v = grf.variogram('spherical', *variogram_args)
    assert list(grf.simulation_size(v, *grid_args)) == expected


def test_explicit_padding_matches_automatic_padding():
    v = grf.variogram('spherical', 10.0, 2.0, 1.0, 45.0)
    grid_args = (20, 1.0, 20, 1.0)
    size = grf.simulation_size(v, *grid_args)
    grf.seed(123)
    automatic = grf.simulate(v, *grid_args)
    grf.seed(123)
    explicit = grf.advanced.simulate(
        v, *grid_args, padx=size[0] - grid_args[0], pady=size[1] - grid_args[2],
    )
    np.testing.assert_array_equal(automatic, explicit)


def _simulate_3d_cube(dip):
    n = 33
    v = grf.variogram('gaussian', 60.0, 12.0, 8.0, 0.0, dip)
    grf.seed(123)
    return grf.simulate(v, *((n, 1.0) * 3)).reshape((n, n, n), order='F')


@pytest.mark.parametrize(
    ('dip', 'expected'),
    [(0.0, -1.5926693958179066), (30.0, -0.9524895500788801)],
    ids=['zero-dip', 'dip-30'],
)
def test_simulate_3d_center(dip, expected):
    cube = _simulate_3d_cube(dip)
    center = tuple(n // 2 for n in cube.shape)
    assert cube[center] == pytest.approx(expected, abs=1e-7)


def test_simulate_3d_with_dip_has_no_striping():
    cube = _simulate_3d_cube(30.0)
    dz = np.diff(cube, axis=2)
    # The stripes add high-frequency vertical variation. Normalize the
    # second-difference energy by the first to account for realization amplitude.
    roughness = np.mean(np.diff(dz, axis=2)**2) / np.mean(dz**2)
    assert roughness < 0.4
