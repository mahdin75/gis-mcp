"""Tests for show_map and create_map input handling."""

from __future__ import annotations

import json
import os

import geopandas as gpd
import numpy as np
import pytest
from fastmcp import Client
from shapely.geometry import LineString, Point, Polygon

from gis_mcp import storage_config
from gis_mcp.mcp import INSTRUCTIONS, gis_mcp
from gis_mcp.show_map import tool as show_map_tool
from gis_mcp.show_map.inputs import is_wkt
from gis_mcp.show_map.tool import META_KEY, MapLayer, build_map
from gis_mcp.show_map.viewer import BASEMAP_ORIGIN, VIEWER_MIME_TYPE, VIEWER_URI
from gis_mcp.tool_groups import VISUALIZE


def _write(tmp_path, name, gdf, driver=None):
    path = tmp_path / name
    gdf.to_file(path, driver=driver)
    return str(path)


@pytest.fixture
def line_gdf():
    return gpd.GeoDataFrame(
        {"name": ["route"], "note": ["<img src=x onerror=alert(1)>"]},
        geometry=[LineString([(51.39, 35.92), (51.32, 35.72)])],
        crs="EPSG:4326",
    )


async def _call(layers):
    async with Client(gis_mcp) as client:
        return await client.call_tool_mcp("show_map", {"layers": layers})


def _features(payload, index=0):
    return payload["layers"][index]["geojson"]["features"]


def _count_coords(geometry):
    if geometry["type"] == "GeometryCollection":
        return sum(_count_coords(g) for g in geometry["geometries"])

    def walk(coords):
        if coords and isinstance(coords[0], (int, float)):
            return 1
        return sum(walk(c) for c in coords)

    return walk(geometry["coordinates"])


@pytest.mark.parametrize(
    "value, expected",
    [
        ("LINESTRING (51.39 35.92, 51.32 35.72)", True),
        ("point(1 2)", True),
        ("POINT Z (1 2 3)", True),
        ("SRID=3857;POINT(1 2)", True),
        ("GEOMETRYCOLLECTION EMPTY", True),
        ("points.geojson", False),
        ("C:/data/polygon.shp", False),
    ],
)
def test_is_wkt(value, expected):
    assert is_wkt(value) is expected


@pytest.mark.asyncio
async def test_tool_and_resource_metadata():
    async with Client(gis_mcp) as client:
        tools = await client.list_tools()
        linked = [t for t in tools if t.meta and "ui" in t.meta]
        assert [t.name for t in linked] == ["show_map"]
        assert linked[0].meta["ui"]["resourceUri"] == VIEWER_URI

        resources = {str(r.uri): r for r in await client.list_resources()}
        assert resources[VIEWER_URI].mimeType == VIEWER_MIME_TYPE

        contents = await client.read_resource(VIEWER_URI)
        viewer = contents[0]
        assert viewer.mimeType == VIEWER_MIME_TYPE
        assert viewer.meta["ui"]["csp"] == {"resourceDomains": [BASEMAP_ORIGIN]}
        assert viewer.text.startswith("<!DOCTYPE html>")
        assert "__LEAFLET_" not in viewer.text
        assert "ui/initialize" in viewer.text
        assert "<script src" not in viewer.text
        assert "innerHTML" not in viewer.text.split("META_KEY")[1]

        other = await client.read_resource("gis://geopandas/io")
        assert other[0].meta is None

    assert "show_map" in VISUALIZE
    assert "visualize" in gis_mcp._tool_manager._tools["show_map"].tags
    assert "visualize" in gis_mcp._resource_manager._resources[VIEWER_URI].tags
    assert "show_map" in INSTRUCTIONS


@pytest.mark.asyncio
async def test_show_map_sends_geometry_only_in_meta(tmp_path, line_gdf):
    path = _write(tmp_path, "route.geojson", line_gdf, "GeoJSON")
    result = await _call([{"data": path, "name": "Route", "color": "#ff0000"}])

    summary = json.loads(result.content[0].text)
    assert summary["status"] == "success"
    assert summary["layers"] == [
        {"name": "Route", "features": 1, "bounds": [51.32, 35.72, 51.39, 35.92]}
    ]
    assert "coordinates" not in result.content[0].text
    assert "coordinates" not in json.dumps(result.structuredContent)

    layer = result.meta[META_KEY]["layers"][0]
    assert layer["color"] == "#ff0000"
    feature = layer["geojson"]["features"][0]
    assert feature["geometry"]["type"] == "LineString"
    assert feature["properties"]["note"] == "<img src=x onerror=alert(1)>"


@pytest.mark.asyncio
async def test_results_do_not_include_paths(tmp_path, line_gdf):
    folder = tmp_path / "private-folder"
    folder.mkdir()
    path = _write(folder, "route.geojson", line_gdf, "GeoJSON")
    broken = folder / "broken.geojson"
    broken.write_text("not geojson")

    for data in (path, str(broken), str(folder / "missing.geojson"), str(folder / "x.exe")):
        result = await _call([{"data": data}])
        dumped = result.model_dump_json()
        assert "private-folder" not in dumped
        assert str(tmp_path) not in dumped

    result = await _call([{"data": path}])
    assert result.structuredContent["layers"][0]["name"] == "route"


@pytest.mark.parametrize(
    "name, driver",
    [
        ("a.geojson", "GeoJSON"),
        ("a.json", "GeoJSON"),
        ("a.gpkg", "GPKG"),
        ("a.shp", "ESRI Shapefile"),
        ("a.kml", "KML"),
        ("a.gml", "GML"),
    ],
)
def test_supported_vector_formats(tmp_path, line_gdf, name, driver):
    path = _write(tmp_path, name, line_gdf[["name", "geometry"]], driver)
    summary, payload = build_map([MapLayer(data=path)])
    assert summary["layers"][0]["features"] == 1
    assert _features(payload)[0]["geometry"]["type"] == "LineString"


def test_multiple_layers_and_reprojection(tmp_path, line_gdf):
    projected = line_gdf.to_crs(epsg=3857)
    path = _write(tmp_path, "projected.gpkg", projected, "GPKG")
    wkt = projected.geometry.iloc[0].wkt

    summary, payload = build_map(
        [
            MapLayer(data=path),
            MapLayer(data=wkt, crs="EPSG:3857", name="WKT"),
            MapLayer(data="SRID=4326;POINT (10 20)"),
        ]
    )
    assert [layer["name"] for layer in summary["layers"]] == ["projected", "WKT", "Layer 3"]
    assert len(payload["layers"]) == 3
    for index in (0, 1):
        coords = _features(payload, index)[0]["geometry"]["coordinates"]
        assert coords[0] == pytest.approx([51.39, 35.92], abs=1e-5)
    assert summary["bounds"] == [10.0, 20.0, 51.39, 35.92]


def test_relative_path_in_storage(tmp_path, line_gdf):
    previous = (storage_config._storage_adapter, storage_config._storage_path)
    try:
        storage_config.initialize_storage(str(tmp_path))
        _write(tmp_path, "stored-route.geojson", line_gdf, "GeoJSON")
        summary, _ = build_map([MapLayer(data="stored-route.geojson")])
        assert summary["status"] == "success"
    finally:
        storage_config._storage_adapter, storage_config._storage_path = previous


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "layers, message",
    [
        ([], "at least one layer"),
        ([{"data": "POINT (0 0)"}] * (show_map_tool.MAX_LAYERS + 1), "at most"),
        ([{"data": "POINT (500000 4000000)"}], "set crs"),
        ([{"data": "POINT (0 0)", "crs": "nope"}], "invalid crs"),
        ([{"data": "POINT (0"}], "could not parse WKT"),
        ([{"data": "POINT EMPTY"}], "no geometry"),
    ],
)
async def test_invalid_inputs(layers, message):
    result = await _call(layers)
    assert result.structuredContent["status"] == "error"
    assert message in result.structuredContent["message"]
    assert not result.meta


def test_feature_limit_is_shared(tmp_path, monkeypatch):
    monkeypatch.setattr(show_map_tool, "MAX_FEATURES", 10)
    many = gpd.GeoDataFrame(geometry=[Point(i * 0.01, 0) for i in range(50)], crs="EPSG:4326")
    path = _write(tmp_path, "many.geojson", many, "GeoJSON")

    summary, payload = build_map([MapLayer(data=path), MapLayer(data="POINT (1 1)")])
    assert summary["layers"][0]["features"] == 50
    assert summary["layers"][0]["shown"] == 9
    assert len(_features(payload, 0)) == 9
    assert len(_features(payload, 1)) == 1


def test_large_geometry_is_simplified(monkeypatch):
    monkeypatch.setattr(show_map_tool, "SIMPLIFY_ABOVE", 500)
    angles = np.linspace(0, 2 * np.pi, 5000, endpoint=False)
    circle = Polygon(np.column_stack([np.cos(angles), np.sin(angles)]))

    summary, payload = build_map([MapLayer(data=circle.wkt)])
    geometry = _features(payload)[0]["geometry"]
    assert summary["layers"][0]["simplified"] is True
    assert geometry["type"] == "Polygon"
    assert _count_coords(geometry) <= 500


def test_coordinate_limit_is_enforced(tmp_path, monkeypatch):
    monkeypatch.setattr(show_map_tool, "MAX_COORDINATES", 20)
    gdf = gpd.GeoDataFrame(
        geometry=[LineString([(i, 0), (i, 1)]) for i in range(30)], crs="EPSG:4326"
    )
    path = _write(tmp_path, "lines.geojson", gdf, "GeoJSON")
    summary, payload = build_map([MapLayer(data=path)])
    total = sum(_count_coords(f["geometry"]) for f in _features(payload))
    assert total <= 20
    assert summary["layers"][0]["shown"] == 10


def test_invalid_color_falls_back():
    _, payload = build_map([MapLayer(data="POINT (0 0)", color="red;background:url(x)")])
    assert payload["layers"][0]["color"] == show_map_tool.PALETTE[0]


@pytest.mark.asyncio
async def test_create_map_accepts_wkt_and_json(tmp_path, line_gdf):
    matplotlib = pytest.importorskip("matplotlib")
    matplotlib.use("Agg")
    from gis_mcp.catalog import finalize_catalog
    from gis_mcp.visualize import map_tool  # noqa: F401

    finalize_catalog(gis_mcp)

    json_path = _write(tmp_path, "route.json", line_gdf, "GeoJSON")
    gpkg_path = _write(tmp_path, "route.gpkg", line_gdf, "GPKG")
    for index, data in enumerate(
        ["LINESTRING (51.39 35.92, 51.32 35.72)", json_path, gpkg_path]
    ):
        async with Client(gis_mcp) as client:
            result = await client.call_tool_mcp(
                "create_map",
                {
                    "layers": [{"data": data}],
                    "filename": f"map{index}",
                    "output_dir": str(tmp_path / "out"),
                },
            )
        body = json.loads(result.content[0].text)
        assert body["status"] == "success", body
        assert os.path.exists(body["output_path"])
