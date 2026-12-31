# viewshed

Compute a binary viewshed from an observer location on a DEM.

**Arguments:**

- `raster_path` (str): DEM path.
- `observer_x` (float): Observer X in the raster CRS.
- `observer_y` (float): Observer Y in the raster CRS.
- `output_path` (str, optional): Output GeoTIFF path. Visible cells are `1`.
- `observer_height` (float, default 1.7): Observer height above the DEM.
- `target_height` (float, default 0): Target height above the DEM.
- `max_distance` (float, optional): Maximum analysis distance in meters.

Rasters larger than 1500 by 1500 cells must be resampled first.

**Returns:**

- Dictionary with status, output path, visible cell count, and metadata.
