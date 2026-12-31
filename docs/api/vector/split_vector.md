# split_vector

Split polygons or lines with a line or polygon layer. Original attributes are preserved.

**Arguments:**

- `gdf_path` (str): Input vector file.
- `splitter_path` (str): Line or polygon splitter file.
- `output_path` (str, optional): Path to save the result.

**Returns:**

- Dictionary with status, feature count, CRS, preview, and output path if saved.
