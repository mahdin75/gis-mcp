# slope

Compute slope from an elevation raster using Horn's method.

**Arguments:**

- `raster_path` (str): DEM path.
- `output_path` (str, optional): Output GeoTIFF path.
- `units` (str, default `degrees`): `degrees` or `percent`.

Geographic DEMs convert cell size to meters at the raster center latitude.

**Returns:**

- Dictionary with status, output path, units, and cell size in meters.
