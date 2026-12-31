# interpolate_kriging

Interpolate points with Ordinary or Universal Kriging.

Requires `pip install gis-mcp[geostatistics]`.

**Arguments:**

- `points_path` (str): Point vector file.
- `value_field` (str): Numeric attribute to interpolate.
- `output_path` (str): Output raster path.
- `method` (str, default `ordinary`): `ordinary` or `universal`.
- `variogram_model` (str, default `spherical`): Variogram model name used by PyKrige.
- `drift` (str, default `regional_linear`): Universal Kriging drift.

The tool also writes a variance raster next to the prediction raster.

**Returns:**

- Dictionary with status, output path, variance path, min/max, and metadata.
