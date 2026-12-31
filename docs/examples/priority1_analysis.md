# Priority 1 analysis examples

These examples use GIS-MCP 0.18.0 tools directly from Python and through MCP.

Install the kriging extra when you need Ordinary or Universal Kriging:

```bash
pip install gis-mcp[geostatistics]
```

## Interpolate sample points with IDW

Python:

```python
from gis_mcp.geostatistics_functions import interpolate_idw

result = interpolate_idw(
    points_path="samples.gpkg",
    value_field="zinc",
    output_path="zinc_idw.tif",
    power=2.0,
    neighborhood=12,
    resolution=25.0,
)
print(result["output_path"], result["min"], result["max"])
```

MCP client prompt:

> Interpolate the zinc field from samples.gpkg with interpolate_idw, power 2, neighborhood 12, resolution 25, and save zinc_idw.tif.

## Split parcels with a road line

```python
from gis_mcp.vector_analysis import split_vector

result = split_vector(
    gdf_path="parcels.gpkg",
    splitter_path="roads.gpkg",
    output_path="parcels_split.gpkg",
)
print(result["num_features"])
```

Erase, union, identity, and symmetrical difference remain available through `overlay_gpd`:

```python
from gis_mcp.geopandas_functions import overlay_gpd

erased = overlay_gpd("parcels.gpkg", "flood.gpkg", how="difference", output_path="parcels_erased.gpkg")
```

## Mosaic and calculate a raster

```python
from gis_mcp.raster_analysis import mosaic_rasters, raster_calculator

mosaic_rasters(["dem_west.tif", "dem_east.tif"], "dem_mosaic.tif", method="first")
raster_calculator(
    expression="(nir-red)/(nir+red)",
    rasters={"nir": "nir.tif", "red": "red.tif"},
    output_path="ndvi_calc.tif",
)
```

## Terrain products from a DEM

```python
from gis_mcp.terrain_functions import slope, aspect, contour_lines, viewshed

slope("dem.tif", output_path="slope.tif", units="degrees")
aspect("dem.tif", output_path="aspect.tif")
contour_lines("dem.tif", output_path="contours.gpkg", interval=10)
viewshed("dem.tif", observer_x=500100, observer_y=4500200, output_path="viewshed.tif")
```

Use a projected DEM when slope units must be meters. Geographic DEMs are converted with a local meters-per-degree estimate at the raster center latitude.
