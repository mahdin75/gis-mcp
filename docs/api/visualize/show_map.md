# show_map

Display one or more vector layers on an interactive map inside an MCP Apps client.

## Description

`show_map` reprojects each layer to EPSG:4326 and sends the geometry to an embedded map viewer. The viewer draws points, lines, and polygons on an OpenStreetMap basemap, fits the view to the data, and provides a legend, feature popups, and a fullscreen toggle.

The model receives only a short summary. Clients without MCP Apps support still receive that summary.

`show_map` is part of the default install and does not need the `[visualize]` extra.

## Parameters

| Parameter | Type | Default | Description |
| --------- | ---- | ------- | ----------- |
| `layers` | `List[MapLayer]` | **Required** | Layers to display |

Each layer has these fields:

| Field | Type | Default | Description |
| ----- | ---- | ------- | ----------- |
| `data` | `str` | **Required** | Path to a vector file, or a WKT geometry |
| `name` | `str` | File name or `Layer N` | Name shown in the legend and summary |
| `color` | `str` | Automatic | Hex color such as `#2563eb` or a CSS color name |
| `crs` | `str` | `EPSG:4326` | Source CRS for WKT input, or for a file that has no CRS |

Supported files include GeoJSON (`.geojson`, `.json`), GeoPackage (`.gpkg`), Shapefile (`.shp`), KML, GML, GPX, and FlatGeobuf. Relative paths are looked up in the working directory and then in the storage folder.

## Example

```json
{
  "layers": [
    {
      "data": "districts.geojson",
      "name": "Districts",
      "color": "#2563eb"
    },
    {
      "data": "LINESTRING (51.39 35.92, 51.32 35.72)",
      "name": "Route",
      "color": "red"
    },
    {
      "data": "POINT (5720000 4260000)",
      "name": "Projected point",
      "crs": "EPSG:3857"
    }
  ]
}
```

## Return Value

```json
{
  "status": "success",
  "layers": [
    {
      "name": "Route",
      "features": 1,
      "bounds": [51.32, 35.72, 51.39, 35.92]
    }
  ],
  "bounds": [51.32, 35.72, 51.39, 35.92]
}
```

Bounds are `[min_lon, min_lat, max_lon, max_lat]` in EPSG:4326. A layer also includes `shown` when only some features are drawn and `simplified` when its geometry was simplified.

The geometry itself is sent in the tool result `_meta` under `gis-mcp/map`.

## Limits

- Up to 10 layers per call
- Up to 2,000 features and 50,000 coordinates per response
- Large geometries are simplified, and large layers are sampled
- Popups show up to 20 attributes per feature

## Viewer

The viewer is served as the MCP Apps resource `ui://gis-mcp/map/v1.html`. Leaflet is bundled in the viewer, and the only network access it requests is for OpenStreetMap tiles.
