# raster_calculator

Evaluate a restricted raster expression and save a single-band GeoTIFF.

**Arguments:**

- `expression` (str): Expression using raster names, for example `(nir-red)/(nir+red)`.
- `rasters` (dict): Mapping of expression names to raster paths.
- `output_path` (str): Output GeoTIFF path.
- `band` (int, default 1): Band index to read from each input.
- `nodata` (float, optional): Output NoData value.

Supported operators include `+ - * / **`, comparisons, and functions `abs`, `sqrt`, `log`, `log10`, `exp`, `sin`, `cos`, `tan`, `minimum`, `maximum`, and `where`.

**Returns:**

- Dictionary with status, output path, and raster metadata.
