"""Compare ordinary-kriging predictions and standard deviations across a data gap.

Run: python examples/compare_ordinary_neighborhoods.py
The zero-padding case deliberately excludes a nearby observation at the gap edge.
"""

from time import perf_counter

import numpy as np

import gaussianfft as grf
from gaussianfft._kriging.api import predict


def main():
    nx = 1024
    variogram = grf.variogram('exponential', main_range=24.0)
    grf.seed(42)
    field = np.asarray(grf.simulate(variogram, nx, 1.0)).reshape(-1)
    observed = np.arange(3, nx, 4)
    observed = observed[(observed < 384) | (observed >= 640)]
    locations = (observed + 0.5)[:, None]
    uncertainties = np.zeros(len(observed))

    cases = [('Global', None, None), ('Auto', 'auto', None), ('Small', (8,), (0.0,))]
    results = {}
    print('Case      Wall (s)   Prediction RMSE vs global   Stddev RMSE vs global')
    for name, chunk_shape, padding in cases:
        start = perf_counter()
        prediction, stddev = predict(
            variogram, (nx,), (1.0,), locations, field[observed], uncertainties,
            method='ordinary', calculate_stddev=True, chunk_shape=chunk_shape, padding_range=padding,
        )
        elapsed = perf_counter() - start
        results[name] = prediction, stddev
        global_prediction, global_stddev = results['Global']
        prediction_rmse = np.sqrt(np.mean((prediction - global_prediction)**2))
        stddev_rmse = np.sqrt(np.mean((stddev - global_stddev)**2))
        print(f'{name:8} {elapsed:9.4f} {prediction_rmse:27.6f} {stddev_rmse:23.6f}')

    # Both cells are in empty small neighborhoods; only the edge is close to data.
    for cell in (384, 512):
        x = cell + 0.5
        print(f'\nx={x}, distance to nearest observation={np.min(np.abs(locations - x)):g}')
        for name, (prediction, stddev) in results.items():
            print(f'  {name:8} prediction={prediction[cell]:9.5f}  stddev={stddev[cell]:9.5f}')


if __name__ == '__main__':
    main()
