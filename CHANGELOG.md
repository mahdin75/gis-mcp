# Changelog

## 0.18.0 — Priority 1 GIS Algorithms

This release adds Priority 1 analysis tools for interpolation, vector split, raster mosaic/calculator, and terrain products. Existing overlay, clip, dissolve, join, reclassify, resample, clip-raster, focal, hillshade, and band-math tools were reused instead of duplicated.

### Added

- Vector: `split_vector`
- Raster: `mosaic_rasters`, `raster_calculator`
- Terrain: `slope`, `aspect`, `contour_lines`, `viewshed`, `terrain_ruggedness_index`, `topographic_position_index`
- Geostatistics: `interpolate_idw`, `interpolate_spline`, `interpolate_kriging`, `variogram_analysis`
- Catalog groups: `terrain`, `geostatistics`
- Optional extra: `gis-mcp[geostatistics]` (`pykrige`) for Ordinary and Universal Kriging
- Empty extras `vector-analysis`, `raster-analysis`, and `terrain` for documented install names; those tools use core GeoPandas/Rasterio/NumPy/SciPy

### Improved

- `overlay_gpd` and `clip_vector` validate CRS, repair invalid geometries, and return empty results cleanly
- `dissolve_gpd` restores the dissolve column as a normal attribute
- `reclassify_raster` supports exact values and inclusive ranges, preserves NoData, and writes by window
- `focal_statistics` ignores NoData and requires an odd window size
- SciPy is now a core dependency because focal statistics already imported it

### Compatibility

- Existing tool names and default catalog behavior are unchanged
- `GIS_MCP_MODULES` / `GIS_MCP_EXCLUDE` accept the new `terrain` and `geostatistics` groups
- Default install still exposes every installed core tool

### Deferred

- Duplicate standalone tools for dissolve, clip, erase, union, symmetrical difference, identity, spatial join, and nearest spatial join
- Duplicate raster tools for reclassify, resample, clip/mask, focal statistics, and simple band math
- Hydrology, network analysis, remote sensing, GeoAI, LiDAR, wildfire, agriculture, climate, ecology, geocoding, and other later roadmap categories
