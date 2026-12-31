# topographic_position_index

Compute TPI as elevation minus the neighborhood mean.

**Arguments:**

- `raster_path` (str): DEM path.
- `output_path` (str, optional): Output GeoTIFF path.
- `size` (int, default 3): Odd neighborhood size.

**Returns:**

- Dictionary with status, output path, window size, and metadata.
