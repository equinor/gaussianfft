import platform

import numpy as np
import pytest

if platform.python_implementation() == 'PyPy':
    pytest.skip('Kriging requires SciPy, which is unavailable on PyPy', allow_module_level=True)

import gaussianfft as grf
from gaussianfft import predict
from gaussianfft._kriging import api


@pytest.mark.parametrize('x', [-10.5, 20.5])
def test_auto_prediction_uses_correlated_observation_outside_grid(x):
    args = (grf.variogram('exponential', main_range=15.0), (10,), (1.0,), [[x]], [1.0], [0.0])
    expected = predict(*args, calculate_stddev=True)
    actual = predict(*args, calculate_stddev=True, use_neighborhood=True)
    np.testing.assert_allclose(actual, expected)
    local, stddev = predict(*args, calculate_stddev=True, use_neighborhood=True,
                            neighborhood_padding_factor=0.25)
    np.testing.assert_array_equal(local, np.zeros(10))
    np.testing.assert_array_equal(stddev, np.ones(10))


@pytest.mark.parametrize('operation', [grf.predict, grf.conditional_simulate])
@pytest.mark.parametrize('factor', [-1., np.nan, np.inf])
def test_public_auto_neighborhood_rejects_invalid_padding_factor(operation, factor):
    with pytest.raises(ValueError, match='neighborhood_padding_factor'):
        operation(grf.variogram('exponential', 10.), (10,), (1.,), [[0.5]], [1.], [0.],
                  use_neighborhood=True, neighborhood_padding_factor=factor)


@pytest.mark.parametrize('use_neighborhood', [False, True])
@pytest.mark.parametrize('method', ['simple', 'ordinary'])
def test_public_neighborhood_toggle(use_neighborhood, method):
    args = (
        grf.variogram('exponential', main_range=15.0, perp_range=10.0),
        (12, 10), (5.0, 5.0), [[2.5, 2.5], [57.5, 47.5]], [1.0, -0.5], [0.1, 0.2],
    )
    chunk_shape = 'auto' if use_neighborhood else None
    expected = api.predict(*args, method=method, mean=0.5, calculate_stddev=True, chunk_shape=chunk_shape)
    actual = predict(*args, method=method, simple_kriging_mean=0.5, calculate_stddev=True,
                     use_neighborhood=use_neighborhood)
    np.testing.assert_allclose(actual, expected)

    grf.seed(42)
    expected_sims = api.simulate(*args, method=method, mean=0.5, n_sim=2, chunk_shape=chunk_shape)
    grf.seed(42)
    actual_sims = grf.conditional_simulate(*args, method=method, simple_kriging_mean=0.5, n=2,
                                           use_neighborhood=use_neighborhood)
    np.testing.assert_allclose(actual_sims, expected_sims)


@pytest.mark.parametrize(
    "variogram_type",
    [kind for kind in grf.VariogramType if kind is not grf.VariogramType.CONSTANT],
    ids=lambda kind: kind.value,
)
@pytest.mark.parametrize("method", ["simple", "ordinary"])
def test_conditional_simulation_variance_with_noisy_observation(variogram_type, method):
    """A simulation conditioned on a single noisy observation should have the expected variance."""
    obs_index = 0
    prior_variance = 1.0           # Prior variance of the field
    observation_variance = 3.14
    grf.seed(20261111)
    simulations = grf.conditional_simulate(
        grf.variogram(variogram_type, main_range=1.0),
        (41,), (1.0,),
        obs_locations=[[obs_index + 0.5]], obs_values=[0.0],
        obs_uncertainties=[np.sqrt(observation_variance)],
        n=1000, method=method,
    )
    # (below P=prior_variance, R=observation_variance)
    # For simple kriging, at a point X ~ N(0, P), with observation Y = X + noise ~ N(X, R), so by conjugate priors
    # N(X | Y=y) ~ N(post_mean, P*R/(P+R)), so the posterior variance at the observation is P*R/(P+R), and at a faraway point the observation tells us nothing, so it's still P.

    # For ordinary kriging, Y = mu + X' + noise with a flat prior on mu and X' ~ N(0, P), noise ~ N(0, R). Then at the observation location, Var(mu + X' | Y=y) = Var(y-noise) = Var(noise) = R.
    # Far away, we have no dependence between the observation noise and field variation, so instead Var(mu+X') = Var(mu) + Var(X') = 2*P + R.
    # (Here we use that p(mu|y) \propto p(y|mu) for a flat prior on mu, so that Var(mu|y) = Var(Y|mu) = Var(X' + noise|) = Var(X') + Var(noise) = P + R.)

    if method == "simple":
        far_variance = prior_variance
        observation_posterior_variance = (
            prior_variance * observation_variance
            / (prior_variance + observation_variance)
        )
    else:
        far_variance = 2 * prior_variance + observation_variance
        observation_posterior_variance = observation_variance

    for loc, var in [
        (obs_index + 20, far_variance),
        (obs_index, observation_posterior_variance),
    ]:
        obs = [field[loc] for field in simulations]
        variance = np.var(obs, ddof=1)
        assert variance == pytest.approx(var, rel=0.2, abs=0.06)


@pytest.mark.parametrize(("grid_shape", "grid_spacing"), [
    # Shape is a 1-3D tuple of positive integers
    ((), ()),
    ((2, 2, 2, 2), (1.0, 1.0, 1.0, 1.0)),
    ((None,), (1.0,)),
    ((np.bool_(True),), (1.0,)),

    # Spacing must be positive and finite
    ((2,), (0.0,)),
    ((2,), (-1.0,)),
    ((2,), (np.nan,)),
    ((2,), (np.inf,)),
])
def test_predict_rejects_invalid_grid(grid_shape, grid_spacing):
    with pytest.raises(ValueError):
        predict(
            grf.variogram("exponential", 1.0), grid_shape, grid_spacing,
            obs_locations=[[0.5]], obs_values=[1.0], obs_uncertainties=[0.0],
        )


@pytest.mark.parametrize(("obs_locations", "obs_values", "obs_uncertainties"), [
    # Locations must be a 2D array with 1-3 coordinates per observation
    ([[]], [1.0], [0.0]),
    ([[0.0, 0.0, 0.0, 0.0]], [1.0], [0.0]),

    # All observations must have the same number of coordinates
    ([[0.0], [1.0, 2.0]], [1.0, 2.0], [0.0, 0.0]),

    # At least one observation is required
    (np.empty((0, 1)), [], []),
])
def test_predict_rejects_invalid_observation_locations(obs_locations, obs_values, obs_uncertainties):
    with pytest.raises(ValueError):
        predict(
            grf.variogram("exponential", 1.0), (2,), (1.0,),
            obs_locations, obs_values, obs_uncertainties,
        )


@pytest.mark.parametrize(("obs_locations", "obs_values", "obs_uncertainties"), [
    ([[np.nan]], [1.0], [0.0]),
    ([[np.inf]], [1.0], [0.0]),
    ([[-np.inf]], [1.0], [0.0]),
    ([[0.5]], [np.nan], [0.0]),
    ([[0.5]], [np.inf], [0.0]),
    ([[0.5]], [-np.inf], [0.0]),
    ([[0.5]], [1.0], [np.nan]),
    ([[0.5]], [1.0], [np.inf]),
    ([[0.5]], [1.0], [-np.inf]),
])
def test_predict_rejects_nonfinite_observations(obs_locations, obs_values, obs_uncertainties):
    with pytest.raises(ValueError, match="finite"):
        predict(
            grf.variogram("exponential", 1.0), (2,), (1.0,),
            obs_locations, obs_values, obs_uncertainties,
        )


# ---------------------------------------------------------------------------
# Simple Kriging
# ---------------------------------------------------------------------------

def _explicit_sample(rng: np.random.Generator, locations: np.ndarray, variogram: grf.Variogram,n_samples: int) -> np.ndarray:
    """Build C_ij = rho(x_i - x_j), then sample F = mean + Z L^T for C = L L^T. Implementation is inefficient on purpose - the entire
    point of gaussianfft is that you should use the FFT-based methods instead - but this gives us a ground truth to compare against."""

    displacements = locations[:, None, :] - locations[None, :, :]
    covariance = np.array([
        [variogram.corr(dx, dy) for dx, dy in displacement_row]
        for displacement_row in displacements
    ])
    factor = np.linalg.cholesky(covariance)
    return rng.standard_normal((n_samples, len(covariance))) @ factor.T


@pytest.mark.parametrize(
    "variogram_type",
    [grf.VariogramType.EXPONENTIAL, grf.VariogramType.GAUSSIAN],
    ids=lambda kind: kind.value,
)
@pytest.mark.parametrize("range_y", [12.0, 6.0], ids=["isotropic", "anisotropic"])
@pytest.mark.parametrize("method", ["simple", "ordinary"], ids=["simple", "ordinary"])
def test_kriging_calibrated_on_independent_gaussian_fields(variogram_type, range_y, method):
    """Simulate observations of a Gaussian field on a grid. For each of the samples, try predicting the field at all grid points using ordinary kriging.
    The prediction and its uncertainty should also be correct in expectation (i.e. the standardized errors should have mean 0 and variance 1).
    Further, at an unobserved grid point, sampling from the posterior predictive distribution should yield values consistent with the predicted uncertainty."""
    rng = np.random.default_rng(20261102)
    grid_shape = (6, 5)
    grid_spacing = (2.0, 3.0)
    grid_locations = np.array([
        [(ix + 0.5) * grid_spacing[0], (iy + 0.5) * grid_spacing[1]]
        for ix in range(grid_shape[0]) for iy in range(grid_shape[1])
    ])
    obs_indices = [0, 12, 24]
    obs_locations = grid_locations[obs_indices]
    obs_uncertainties = np.array([0.1, 0.3, 0.5])

    range_x = 12.0
    mean = 2.5
    n_samples = 2048
    variogram = grf.variogram(variogram_type, range_x, range_y)
    fields = mean + _explicit_sample(rng, grid_locations, variogram, n_samples)

    true_fields = fields.reshape((n_samples, *grid_shape))
    observations = fields[:, obs_indices] + rng.standard_normal(
        (n_samples, len(obs_locations)),
    ) * obs_uncertainties
    standardized_errors = np.empty_like(true_fields)

    for sample_idx in range(n_samples):
        prediction, stddev = predict(
            variogram, grid_shape, grid_spacing,
            obs_locations, observations[sample_idx], obs_uncertainties,
            simple_kriging_mean=mean, calculate_stddev=True, method=method
        )
        assert prediction.shape == stddev.shape == grid_shape
        assert np.all(stddev > 0)
        standardized_errors[sample_idx] = (prediction - true_fields[sample_idx]) / stddev

    mean_error = standardized_errors.mean(axis=0)
    error_variance = standardized_errors.var(axis=0, ddof=1)

    # At each point, correct predictions give independent N(0, 1) standardized
    # errors across fields. Their sample mean has SE 1/sqrt(n), and (n-1) times
    # their sample variance is chi-squared with n-1 degrees of freedom, giving
    # variance SE sqrt(2/(n-1)). Four SE should happen only 0.01% of the time.
    np.testing.assert_allclose(mean_error, 0.0, rtol=0, atol=5 / np.sqrt(n_samples))
    np.testing.assert_allclose(error_variance, 1.0, rtol=0, atol=4 * np.sqrt(2 / (n_samples - 1)))


    _, ordinary_stddev = predict(
        variogram, grid_shape, grid_spacing,
        obs_locations, observations[0], obs_uncertainties,
        method=method, calculate_stddev=True,
    )
    grf.seed(20261103)
    simulations = grf.conditional_simulate(
        variogram, grid_shape, grid_spacing,
        obs_locations, observations[0], obs_uncertainties,
        method=method, n=n_samples,
    )

    for point in [(0, 0), (2, 3)]:  # A point with and one without observations
        simulation_variance = np.var([field[point] for field in simulations], ddof=1)
        # Like above, four SE should happen only 0.01% of the time.
        assert simulation_variance == pytest.approx(
            ordinary_stddev[point] ** 2, rel=4 * np.sqrt(2 / (n_samples - 1)),
        )


class TestSimpleKriging1D:
    def setup_method(self):
        self.variogram = grf.variogram('exponential', 100.0)
        self.nx = 50
        self.dx = 5.0

    def test_exact_interpolation_zero_uncertainty(self):
        obs_locations = np.array([[52.5], [102.5], [152.5]])
        obs_values = np.array([1.0, -0.5, 0.8])
        obs_uncertainties = np.array([0.0, 0.0, 0.0])

        mean_field, _variance_field = predict(
            self.variogram, (self.nx,), (self.dx,),
            obs_locations, obs_values, obs_uncertainties,
        )

        assert mean_field.shape == (self.nx,)
        np.testing.assert_allclose(mean_field[[10, 20, 30]], obs_values, atol=1e-6)

    def test_stdev_near_zero_at_obs_no_uncertainty(self):
        obs_locations = np.array([[52.5], [102.5], [152.5]])
        obs_values = np.array([1.0, -0.5, 0.8])
        obs_uncertainties = np.array([0.0, 0.0, 0.0])

        _, stdev_field = predict(
            self.variogram, (self.nx,), (self.dx,),
            obs_locations, obs_values, obs_uncertainties,
            calculate_stddev=True,
        )

        # Numerical jitter in covariance regularization is 1e-10, so stdev is ~1e-5.
        assert np.all(stdev_field[[10, 20, 30]] < 2e-5)

    def test_stdev_increases_away_from_obs(self):
        obs_locations = np.array([[102.5]])
        obs_values = np.array([1.0])
        obs_uncertainties = np.array([0.0])

        _, stdev_field = predict(
            self.variogram, (self.nx,), (self.dx,),
            obs_locations, obs_values, obs_uncertainties,
            calculate_stddev=True,
        )

        idx_obs = 20
        # Stdev should be larger far from the observation.
        assert stdev_field[0] > stdev_field[idx_obs]
        assert stdev_field[-1] > stdev_field[idx_obs]

    def test_nonzero_mean(self):
        obs_locations = np.array([[52.5]])
        obs_values = np.array([5.0])
        obs_uncertainties = np.array([0.0])

        mean_field, _ = predict(
            self.variogram, (self.nx,), (self.dx,),
            obs_locations, obs_values, obs_uncertainties,
            simple_kriging_mean=3.0,
        )

        # At observation, should equal obs value
        assert abs(mean_field[10] - 5.0) < 1e-6
        # Far from observation, should tend toward the mean
        # (at distance >> range, kriging mean = prior mean)
        assert abs(mean_field[0] - 3.0) < abs(mean_field[0] - 5.0)

    def test_conditional_simulation_statistics(self):
        grf.seed(42)
        obs_locations = np.array([[52.5], [152.5]])
        obs_values = np.array([1.0, -0.5])
        obs_uncertainties = np.array([0.0, 0.0])

        n_sims = 100
        sims = grf.conditional_simulate(
            self.variogram, (self.nx,), (self.dx,),
            obs_locations, obs_values, obs_uncertainties,
            n=n_sims,
        )

        assert len(sims) == n_sims
        assert sims[0].shape == (self.nx,)

        # At observation locations, all simulations should match obs values
        for sim in sims:
            np.testing.assert_allclose(sim[[10, 30]], obs_values, atol=1e-4)

    def test_conditional_simulation_stdev(self):
        grf.seed(123)
        obs_locations = np.array([[100.0]])
        obs_values = np.array([0.0])
        obs_uncertainties = np.array([0.0])

        _, kriging_std = predict(
            self.variogram, (self.nx,), (self.dx,),
            obs_locations, obs_values, obs_uncertainties,
            calculate_stddev=True,
        )

        n_sims = 200
        sims = grf.conditional_simulate(
            self.variogram, (self.nx,), (self.dx,),
            obs_locations, obs_values, obs_uncertainties,
            n=n_sims,
        )

        sim_stack = np.array(sims)
        empirical_var = np.var(sim_stack, axis=0)

        empirical_std = np.sqrt(empirical_var)

        # Empirical std should approximate kriging std
        # (statistical test, use generous tolerance)
        rel_error = np.abs(empirical_std - kriging_std) / np.maximum(kriging_std, 0.1)
        # Most points should have reasonable agreement
        assert np.median(rel_error) < 0.5


class TestSimpleKriging2D:
    def setup_method(self):
        self.variogram = grf.variogram('exponential', 50.0, 50.0)
        self.nx = 20
        self.dx = 5.0
        self.ny = 20
        self.dy = 5.0

    def test_exact_interpolation(self):
        obs_locations = np.array([[27.5, 52.5], [52.5, 27.5]])
        obs_values = np.array([1.5, -1.0])
        obs_uncertainties = np.array([0.0, 0.0])

        mean_field, _ = predict(
            self.variogram, (self.nx, self.ny), (self.dx, self.dy),
            obs_locations, obs_values, obs_uncertainties,
            calculate_stddev=False,
        )

        assert mean_field.shape == (self.nx, self.ny)

        np.testing.assert_allclose(mean_field[[5, 10], [10, 5]], obs_values, atol=1e-6)

    def test_stdev_at_obs(self):
        obs_locations = np.array([[27.5, 27.5]])
        obs_values = np.array([1.0])
        obs_uncertainties = np.array([0.0])

        _, stddev_field = predict(
            self.variogram, (self.nx, self.ny), (self.dx, self.dy),
            obs_locations, obs_values, obs_uncertainties,
            calculate_stddev=True,
        )

        ix, iy = 5, 5
        assert stddev_field[ix, iy] < 2e-5
        # Corner should have higher stdev
        assert stddev_field[0, 0] > stddev_field[ix, iy]

    def test_conditional_simulation_with_scalar_mean(self):
        grf.seed(123)
        obs_locations = np.array([[27.5, 52.5], [52.5, 27.5]])
        obs_values = np.array([1.5, -1.0])
        obs_uncertainties = np.array([0.0, 0.0])
        mean = 2.0

        sims = grf.conditional_simulate(
            self.variogram, (self.nx, self.ny), (self.dx, self.dy),
            obs_locations, obs_values, obs_uncertainties,
            simple_kriging_mean=mean, n=1,
        )

        assert len(sims) == 1
        assert sims[0].shape == (self.nx, self.ny)
        np.testing.assert_allclose(sims[0][[5, 10], [10, 5]], obs_values, atol=1e-4)


class TestSimpleKriging3D:
    def setup_method(self):
        self.variogram = grf.variogram('exponential', 30.0, 30.0, 30.0)
        self.nx, self.dx = 10, 5.0
        self.ny, self.dy = 10, 5.0
        self.nz, self.dz = 10, 5.0

    def test_exact_interpolation(self):
        obs_locations = np.array([[22.5, 12.5, 7.5]])
        obs_values = np.array([2.0])
        obs_uncertainties = np.array([0.0])

        mean_field, _ = predict(
            self.variogram, (self.nx, self.ny, self.nz), (self.dx, self.dy, self.dz),
            obs_locations, obs_values, obs_uncertainties,
        )

        assert mean_field.shape == (self.nx, self.ny, self.nz)
        assert abs(mean_field[4, 2, 1] - 2.0) < 1e-6


class TestInputValidation:
    """Input validation applies to both methods; tested via SimpleKriging (default)."""
    def setup_method(self):
        self.variogram = grf.variogram('exponential', 100.0)

    def test_shape_mismatch_values(self):
        obs_locations = np.array([[10.0], [20.0]])
        obs_values = np.array([1.0, 2.0, 3.0])  # Wrong shape
        obs_uncertainties = np.array([0.0, 0.0])

        with pytest.raises(ValueError, match="obs_values"):
            predict(self.variogram, (50,), (5.0,), obs_locations, obs_values, obs_uncertainties)

    def test_shape_mismatch_uncertainties(self):
        obs_locations = np.array([[10.0], [20.0]])
        obs_values = np.array([1.0, 2.0])
        obs_uncertainties = np.array([0.0])  # Wrong shape

        with pytest.raises(ValueError, match="obs_uncertainties"):
            predict(self.variogram, (50,), (5.0,), obs_locations, obs_values, obs_uncertainties)

    def test_negative_uncertainties(self):
        obs_locations = np.array([[10.0], [20.0]])
        obs_values = np.array([1.0, 2.0])
        obs_uncertainties = np.array([0.1, -0.1])  # Negative

        with pytest.raises(ValueError, match="non-negative"):
            predict(self.variogram, (50,), (5.0,), obs_locations, obs_values, obs_uncertainties)

    def test_simulation_obs_out_of_bounds(self):
        obs_locations = np.array([[250.01]])
        obs_values = np.array([1.0])
        obs_uncertainties = np.array([0.0])

        with pytest.raises(ValueError, match="outside grid bounds"):
            grf.conditional_simulate(
                self.variogram, (50,), (5.0,), obs_locations, obs_values, obs_uncertainties,
            )

    def test_unexpected_keyword_argument(self):
        obs_locations = np.array([[10.0]])
        obs_values = np.array([1.0])
        obs_uncertainties = np.array([0.0])

        with pytest.raises(TypeError, match="unexpected keyword argument"):
            # Intentional invalid-keyword call to verify runtime validation.
            predict(self.variogram, (50,), (5.0,), obs_locations, obs_values, obs_uncertainties, typo=True)  # type: ignore[reportCallIssue]

    def test_mismatched_grid_spacing_rejected(self):
        obs_locations = np.array([[10.0]])
        obs_values = np.array([1.0])
        obs_uncertainties = np.array([0.0])

        with pytest.raises(ValueError, match="same length"):
            predict(self.variogram, (50, 20), (5.0,), obs_locations, obs_values, obs_uncertainties)

    def test_wrong_ndims_in_locations(self):
        # 1D grid but 2D observation locations
        obs_locations = np.array([[10.0, 20.0]])
        obs_values = np.array([1.0])
        obs_uncertainties = np.array([0.0])

        with pytest.raises(ValueError, match="columns"):
            predict(self.variogram, (50,), (5.0,), obs_locations, obs_values, obs_uncertainties)

    def test_1d_obs_locations_rejected(self):
        obs_locations = np.array([10.0, 20.0])  # 1D array, needs to be 2D
        obs_values = np.array([1.0, 2.0])
        obs_uncertainties = np.array([0.0, 0.0])

        with pytest.raises(ValueError, match="2D"):
            predict(self.variogram, (50,), (5.0,), obs_locations, obs_values, obs_uncertainties)


# ---------------------------------------------------------------------------
# Ordinary Kriging
# ---------------------------------------------------------------------------

class TestOrdinaryKriging1D:
    def setup_method(self):
        self.variogram = grf.variogram('exponential', 100.0)
        self.nx = 50
        self.dx = 5.0

    def _predict(self, obs_locations, obs_values, obs_uncertainties, **kwargs):
        return predict(
            self.variogram, (self.nx,), (self.dx,),
            obs_locations, obs_values, obs_uncertainties,
            method='ordinary', **kwargs,
        )

    def test_exact_interpolation_zero_uncertainty(self):
        obs_locations = np.array([[52.5], [102.5], [152.5]])
        obs_values = np.array([1.0, -0.5, 0.8])
        obs_uncertainties = np.array([0.0, 0.0, 0.0])

        mean_field, _ = self._predict(obs_locations, obs_values, obs_uncertainties)

        assert mean_field.shape == (self.nx,)
        np.testing.assert_allclose(mean_field[[10, 20, 30]], obs_values, atol=1e-6)

    def test_stdev_near_zero_at_obs(self):
        obs_locations = np.array([[52.5], [102.5], [152.5]])
        obs_values = np.array([1.0, -0.5, 0.8])
        obs_uncertainties = np.array([0.0, 0.0, 0.0])

        _, stdev_field = self._predict(obs_locations, obs_values, obs_uncertainties, calculate_stddev=True)

        assert np.all(stdev_field[[10, 20, 30]] < 2e-5)

    def test_constant_observations_mean_converges_to_constant(self):
        # With all obs = same value and range << grid, OK mean should equal that value
        obs_locations = np.array([[50.0], [100.0], [150.0], [200.0]])
        obs_values = np.full(4, 3.0)
        obs_uncertainties = np.zeros(4)

        mean_field, _ = self._predict(obs_locations, obs_values, obs_uncertainties)

        # Within the data neighbourhood the estimate should stay close to 3.0
        np.testing.assert_allclose(mean_field[10:40], 3.0, atol=0.05)

    def test_stdev_increases_away_from_obs(self):
        obs_locations = np.array([[102.5]])
        obs_values = np.array([1.0])
        obs_uncertainties = np.array([0.0])

        _, stdev_field = self._predict(obs_locations, obs_values, obs_uncertainties, calculate_stddev=True)

        idx_obs = 20
        assert stdev_field[0] > stdev_field[idx_obs]
        assert stdev_field[-1] > stdev_field[idx_obs]

    def test_conditional_simulation_honors_observations(self):
        grf.seed(42)
        obs_locations = np.array([[52.5], [152.5]])
        obs_values = np.array([1.0, -0.5])
        obs_uncertainties = np.array([0.0, 0.0])

        sims = grf.conditional_simulate(
            self.variogram, (self.nx,), (self.dx,),
            obs_locations, obs_values, obs_uncertainties,
            n=50, method='ordinary',
        )

        assert len(sims) == 50
        assert sims[0].shape == (self.nx,)
        for sim in sims:
            np.testing.assert_allclose(sim[[10, 30]], obs_values, atol=1e-4)

    def test_constant_observations_predict_constant_across_grid(self):
        obs_locations = np.array([[50.0], [100.0], [150.0]])
        obs_values = np.full(3, 4.0)
        obs_uncertainties = np.zeros(3)

        mean_field, _ = self._predict(obs_locations, obs_values, obs_uncertainties)

        np.testing.assert_allclose(mean_field, 4.0, rtol=0, atol=1e-6)

class TestOrdinaryKriging2D:
    def setup_method(self):
        self.variogram = grf.variogram('exponential', 50.0, 50.0)
        self.nx, self.dx = 20, 5.0
        self.ny, self.dy = 20, 5.0

    def test_exact_interpolation(self):
        obs_locations = np.array([[27.5, 52.5], [52.5, 27.5]])
        obs_values = np.array([1.5, -1.0])
        obs_uncertainties = np.array([0.0, 0.0])

        mean_field, _ = predict(
            self.variogram, (self.nx, self.ny), (self.dx, self.dy),
            obs_locations, obs_values, obs_uncertainties,
            method='ordinary',
        )

        assert mean_field.shape == (self.nx, self.ny)
        np.testing.assert_allclose(mean_field[[5, 10], [10, 5]], obs_values, atol=1e-6)


# ---------------------------------------------------------------------------
# Method dispatch
# ---------------------------------------------------------------------------

class TestMethodDispatch:
    def setup_method(self):
        self.variogram = grf.variogram('exponential', 100.0)
        self.nx, self.dx = 20, 5.0
        self.obs_locations = np.array([[25.0], [75.0]])
        self.obs_values = np.array([1.0, 3.0])   # non-zero mean → SK(mean=0) ≠ OK
        self.obs_uncertainties = np.array([0.0, 0.0])

    def _args(self):
        return (self.variogram, (self.nx,), (self.dx,),
                self.obs_locations, self.obs_values, self.obs_uncertainties)

    @pytest.mark.parametrize("predict_fn", [predict, grf.predict])
    def test_default_is_simple_kriging(self, predict_fn):
        mean_default, _ = predict_fn(*self._args())
        mean_sk, _ = predict_fn(*self._args(), method='simple')
        np.testing.assert_array_equal(mean_default, mean_sk)

    @pytest.mark.parametrize("predict_fn", [predict, grf.predict])
    def test_ok_and_sk_differ(self, predict_fn):
        mean_sk, _ = predict_fn(*self._args(), method='simple')
        mean_ok, _ = predict_fn(*self._args(), method='ordinary')
        # SK and OK should generally differ (different assumptions about the mean)
        assert not np.allclose(mean_sk, mean_ok)

    @pytest.mark.parametrize("method", ['UnknownMethod', 'SimpleKriging', 'OrdinaryKriging'])
    @pytest.mark.parametrize("kriging_fn", [predict, grf.predict, grf.conditional_simulate])
    def test_invalid_method_raises(self, method, kriging_fn):
        with pytest.raises(ValueError, match="Unknown kriging method"):
            kriging_fn(*self._args(), method=method)

    def test_conditional_simulate_default_is_simple_kriging(self):
        grf.seed(0)
        sims_default = grf.conditional_simulate(*self._args(), n=5)
        grf.seed(0)
        sims_sk = grf.conditional_simulate(*self._args(), n=5, method='simple')
        np.testing.assert_array_equal(sims_default, sims_sk)

    @pytest.mark.parametrize("method", ["simple", "ordinary"])
    def test_noisy_conditional_simulation_seeding(self, method):
        args = (*self._args()[:-1], np.array([0.3, 0.5]))
        grf.seed(42)
        explicit = grf.conditional_simulate(*args, n=2, method=method)
        grf.seed(42)
        repeated = grf.conditional_simulate(*args, n=2, method=method)
        grf.seed(42)
        first = grf.conditional_simulate(*args, method=method)
        second = grf.conditional_simulate(*args, method=method)
        np.testing.assert_array_equal(explicit, repeated)
        np.testing.assert_array_equal(explicit, first + second)
        assert not np.array_equal(first, second)

    def test_conditional_simulate_method_dispatch(self):
        grf.seed(0)
        sims_sk = grf.conditional_simulate(*self._args(), n=5, method='simple')
        grf.seed(0)
        sims_ok = grf.conditional_simulate(*self._args(), n=5, method='ordinary')
        # Results from different methods should differ
        assert not np.allclose(sims_sk[0], sims_ok[0])
