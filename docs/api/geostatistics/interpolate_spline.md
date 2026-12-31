# interpolate_spline

Interpolate point values with a radial basis spline and save a GeoTIFF.

**Arguments:**

- `points_path` (str): Point vector file.
- `value_field` (str): Numeric attribute to interpolate.
- `output_path` (str): Output raster path.
- `kernel` (str, default `thin_plate_spline`): SciPy RBF kernel.
- `smoothing` (float, default 0): Smoothing factor.
- `neighbors` (int, optional): Neighbor count for local RBF.

**Returns:**

- Dictionary with status, output path, kernel, min/max, and metadata.
