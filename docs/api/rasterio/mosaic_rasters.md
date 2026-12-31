# mosaic_rasters

Mosaic rasters onto one grid. Processing is windowed.

**Arguments:**

- `raster_paths` (list): Input raster paths.
- `output_path` (str): Output GeoTIFF path.
- `method` (str, default `first`): `first`, `last`, `min`, `max`, or `mean`.
- `nodata` (float, optional): Output NoData value.
- `resolution` (float, optional): Output cell size in CRS units.

**Returns:**

- Dictionary with status, output path, and raster metadata.
