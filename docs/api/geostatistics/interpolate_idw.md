# interpolate_idw

Interpolate point values with Inverse Distance Weighting and save a GeoTIFF.

**Arguments:**

- `points_path` (str): Point vector file.
- `value_field` (str): Numeric attribute to interpolate.
- `output_path` (str): Output raster path.
- `power` (float, default 2): IDW power.
- `neighborhood` (int, default 12): Neighbor count.
- `radius` (float, optional): Search radius in distance units.
- `resolution` (float, optional): Output cell size.
- `width` / `height` (int, optional): Grid size when resolution is omitted.
- `bounds` (list, optional): `[minx, miny, maxx, maxy]`.

Geographic samples are interpolated in a local meter system.

**Returns:**

- Dictionary with status, output path, sample count, min/max, and metadata.
