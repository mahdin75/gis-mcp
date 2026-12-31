# contour_lines

Generate contour lines from an elevation raster.

**Arguments:**

- `raster_path` (str): DEM path.
- `output_path` (str): Output vector path.
- `interval` (float, optional): Contour interval.
- `levels` (list, optional): Explicit contour elevations.
- `base` (float, default 0): Base elevation used with `interval`.

**Returns:**

- Dictionary with status, feature count, CRS, preview, levels, and output path.
