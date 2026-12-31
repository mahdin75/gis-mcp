# variogram_analysis

Compute an empirical variogram from point samples and fit a model.

**Arguments:**

- `points_path` (str): Point vector file.
- `value_field` (str): Numeric attribute.
- `model` (str, default `spherical`): `spherical`, `exponential`, or `gaussian`.
- `n_lags` (int, default 12): Number of lag bins.
- `max_distance` (float, optional): Maximum lag distance.

**Returns:**

- Dictionary with empirical lags, gamma values, counts, and fitted nugget, sill, range, and RMSE.
